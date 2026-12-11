"""The Phase 3 Step 6 checks, through the real API, on airline_test with a fake model.

The fake model looks up the booking ID in the customer's message with get_reservation and
answers with whatever the tool returned, so we can see what the customer would see.
The demo password comes from .env and is never printed.
"""
import json
import os
import re
from types import SimpleNamespace

import jwt
import pytest
from fastapi.testclient import TestClient

from skydesk import api
from skydesk.bookings import get_my_profile

MIA = "mia.li3818@example.com"


class LookupClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, messages, **kwargs):
        last = messages[-1]
        if last["role"] == "user":
            booking = re.search(r"\b[A-Z0-9]{6}\b", last["content"]).group()
            call = SimpleNamespace(id="c1", function=SimpleNamespace(
                name="get_reservation", arguments=json.dumps({"reservation_id": booking})))
            message = SimpleNamespace(content=None, tool_calls=[call])
        else:
            content = json.dumps({"analysis": "-", "answer": last["content"]})
            message = SimpleNamespace(content=content, tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def web(engine, monkeypatch):
    monkeypatch.setattr(api, "engine", engine)
    monkeypatch.setattr(api, "client", LookupClient())
    monkeypatch.setattr(api, "conversations", {})
    monkeypatch.setenv("AGENT_MODEL", "fake-model")
    return TestClient(api.app)


def login(web, email=MIA, password=None):
    return web.post("/login", json={"email": email,
                                    "password": password or os.environ["DEMO_PASSWORD"]})


def chat(web, token, message):
    return web.post("/chat", json={"conversation_id": "c-1", "message": message},
                    headers={"Authorization": f"Bearer {token}"})


def signup(web, email="new.person@example.com"):
    return web.post("/signup", json={"first_name": "New", "last_name": "Person", "email": email,
                                     "dob": "1990-01-01", "password": "a long password"})


def test_right_password_gives_a_token(web):
    response = login(web, email="  Mia.Li3818@Example.com ")  # spaces and capitals are fine
    assert response.status_code == 200
    assert response.json()["token"] and response.json()["name"] == "Mia"


def test_wrong_password_and_unknown_email_look_the_same(web):
    wrong_password = login(web, password="not the password")
    unknown_email = login(web, email="nobody@example.com")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "Wrong email or password"}


def test_signup_gives_a_token_and_no_bookings(web, engine):
    response = signup(web)
    assert response.status_code == 200
    token = response.json()["token"]
    user_id = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])["sub"]
    profile = get_my_profile(engine, user_id)
    assert profile["reservation_ids"] == []
    assert len(profile["payment_methods"]) == 2  # the fake credit card and the $500 gift card


def test_signup_with_a_taken_email_is_refused(web):
    assert signup(web, email=MIA).status_code == 409
    assert signup(web, email=MIA).json() == {"detail": "This email already has an account"}


def test_chat_without_a_token_is_refused(web):
    response = web.post("/chat", json={"conversation_id": "c-1", "message": "Hi NO6JO3"})
    assert response.status_code in (401, 403)


def test_chat_with_an_edited_token_is_refused(web):
    token = login(web).json()["token"]
    edited = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
    assert chat(web, edited, "What about NO6JO3?").status_code == 401


def test_mia_sees_her_own_booking(web):
    token = login(web).json()["token"]
    answer = chat(web, token, "What about my booking NO6JO3?").json()["answer"]
    assert '"reservation_id": "NO6JO3"' in answer


def test_mia_cannot_see_chens_booking(web):
    token = login(web).json()["token"]
    answer = chat(web, token, "What about booking 4WQ150?").json()["answer"]
    # Exactly the same answer as a booking that doesn't exist: nothing of Chen's leaks.
    assert json.loads(answer) == {"error": "Booking 4WQ150 not found."}
    made_up = chat(web, token, "What about booking ZZZZZZ?").json()["answer"]
    assert json.loads(made_up) == {"error": "Booking ZZZZZZ not found."}


def test_demo_customers_exist_and_can_log_in(web, engine):
    for demo in web.get("/demo-customers").json():
        response = web.post("/demo-login", json={"user_id": demo["user_id"]})
        assert response.status_code == 200
        token = response.json()["token"]
        user_id = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])["sub"]
        assert user_id == demo["user_id"]
        assert get_my_profile(engine, user_id)["reservation_ids"]  # they have bookings to try


def test_demo_login_refuses_other_customers(web):
    # Chen is a benchmark customer but not a demo one: no token without his password.
    response = web.post("/demo-login", json={"user_id": "chen_lee_6825"})
    assert response.status_code == 404
    assert "token" not in response.json()


def test_the_website_may_call_the_api(web):
    response = web.options("/login", headers={"Origin": "http://localhost:5173",
                                              "Access-Control-Request-Method": "POST"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def bookings(web, token):
    return web.get("/reservations", headers={"Authorization": f"Bearer {token}"})


def test_bookings_panel_shows_only_my_bookings(web, engine):
    token = login(web).json()["token"]
    panel = bookings(web, token).json()
    ids = {booking["reservation_id"] for booking in panel["reservations"]}
    assert ids == set(get_my_profile(engine, "mia_li_3668")["reservation_ids"])
    assert "4WQ150" not in ids  # Chen's booking
    assert all(method["payment_id"] for method in panel["payment_methods"])
    upcoming = [booking["upcoming"] for booking in panel["reservations"]]
    assert upcoming == sorted(upcoming, reverse=True)  # upcoming ones first


def test_bookings_panel_needs_a_login(web):
    assert web.get("/reservations").status_code in (401, 403)
    assert bookings(web, "not a token").status_code == 401


def test_bookings_panel_shows_a_change(web, engine):
    from skydesk.bookings import cancel_reservation
    token = login(web).json()["token"]
    before = {b["reservation_id"]: b for b in bookings(web, token).json()["reservations"]}
    assert before["NO6JO3"]["status"] == "active"
    cancel_reservation(engine, "mia_li_3668", "NO6JO3", "change_of_plan")
    after = {b["reservation_id"]: b for b in bookings(web, token).json()["reservations"]}
    assert after["NO6JO3"]["status"] == "cancelled" and not after["NO6JO3"]["upcoming"]
