"""The scripted model the browser tests use, through the real API (on airline_test).

Mia (mia_li_3668): HKEG34 is business (may be cancelled for any reason), AIXC49 is basic
economy with no insurance (may not), 4WQ150 belongs to someone else.
"""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from skydesk import api
from skydesk.scripted import ScriptedClient


@pytest.fixture
def web(engine, monkeypatch):
    monkeypatch.setattr(api, "engine", engine)
    monkeypatch.setattr(api, "client", ScriptedClient())
    monkeypatch.setattr(api, "conversations", {})
    monkeypatch.setattr(api, "limiter", api.Limits())
    monkeypatch.setenv("AGENT_MODEL", "scripted")
    client = TestClient(api.app)
    token = client.post("/demo-login", json={"user_id": "mia_li_3668"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def say(web, text: str, chat: str = "e2e") -> dict:
    response = web.post("/chat", json={"conversation_id": chat, "message": text})
    assert response.status_code == 200, response.text
    return response.json()


def status(web, booking: str) -> str:
    bookings = web.get("/reservations").json()["reservations"]
    return next(b["status"] for b in bookings if b["reservation_id"] == booking)


def test_cancel_shows_a_card_and_confirm_cancels(web):
    reply = say(web, "Please cancel HKEG34")
    assert "Press Confirm" in reply["answer"]
    (item,) = reply["confirmation"]["items"]
    assert item["title"] == "Cancel booking HKEG34"
    assert status(web, "HKEG34") == "active"  # nothing changes before the click
    done = web.post("/confirm", json={"conversation_id": "e2e",
                                      "confirmation_id": reply["confirmation"]["id"]}).json()
    assert done["answer"] == "Done: cancel_reservation HKEG34."
    assert status(web, "HKEG34") == "cancelled"


def test_a_refused_cancel_has_no_card(web):
    reply = say(web, "cancel AIXC49")
    assert reply["answer"].startswith("Sorry, I can't do that: Not allowed")
    assert reply["confirmation"] is None
    assert status(web, "AIXC49") == "active"


def test_bags_preview_and_someone_elses_booking(web):
    reply = say(web, "one more bag on HKEG34 please")
    assert reply["confirmation"]["items"][0]["title"] == "Checked bags on booking HKEG34"
    assert say(web, "show 4WQ150")["answer"] == "Sorry, I can't do that: Booking 4WQ150 not found."
    assert say(web, "my bookings")["answer"].startswith("Your bookings: ")


def test_test_switches_are_refused_in_production():
    for switch in ({"SKYDESK_SCRIPTED_MODEL": "on"}, {"SKYDESK_RATE_LIMITS": "off"}):
        env = {**os.environ, "SKYDESK_ENV": "production", **switch}
        started = subprocess.run([sys.executable, "-c", "import skydesk.api"], env=env,
                                 capture_output=True, text=True)
        assert started.returncode != 0
        assert "for tests only" in started.stderr
