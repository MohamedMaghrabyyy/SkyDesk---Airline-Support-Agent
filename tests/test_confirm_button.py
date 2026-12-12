"""The Confirm button (website chats, button=True): SkyDesk can only preview; a click on the
card makes exactly the previewed changes. Uses daiki_li_5039's insured booking 0BMOWC."""
import json
from types import SimpleNamespace

import httpx
import openai
import pytest
from sqlalchemy import text

from skydesk.conversation import CardExpired, Conversation, confirm_card

USER, BOOKING = "daiki_li_5039", "0BMOWC"
CANCEL = {"reservation_id": BOOKING, "reason": "health"}


class QuietClient:
    """A fake model that just answers "OK", and remembers what it was sent last."""

    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        self.last = None

    def create(self, messages, **kwargs):
        self.last = messages
        content = json.dumps({"analysis": "-", "answer": "OK"})
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=None))])


@pytest.fixture(autouse=True)
def model(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "fake-model")


def status(engine) -> str:
    with engine.connect() as connection:
        return connection.execute(text("SELECT status FROM reservations WHERE reservation_id = :r"),
                                  {"r": BOOKING}).scalar()


def previewed(engine) -> Conversation:
    """A website chat where SkyDesk just previewed cancelling the booking."""
    conversation = Conversation(engine, USER, button=True)
    conversation.start_turn("Please cancel 0BMOWC, I'm ill.")
    conversation.handlers["cancel_reservation"](confirm=False, **CANCEL)
    return conversation


def test_skydesk_cannot_confirm_on_the_website(engine):
    conversation = previewed(engine)
    conversation.start_turn("yes")
    with pytest.raises(ValueError, match="Confirm button"):
        conversation.handlers["cancel_reservation"](confirm=True, **CANCEL)
    assert status(engine) == "active"


def test_the_card_shows_the_previews_numbers(engine):
    card = previewed(engine).card()
    (item,) = card["items"]
    assert item["title"] == "Cancel booking 0BMOWC"
    assert any(line.startswith("Refund: $") for line in item["lines"])
    assert status(engine) == "active"  # showing the card changes nothing


def test_pressing_confirm_makes_the_change_and_tells_skydesk(engine):
    conversation, client = previewed(engine), QuietClient()
    reply = confirm_card(conversation, client, conversation.card()["id"])
    assert status(engine) == "cancelled"
    assert reply == {"answer": "OK", "confirmation": None}
    note = client.last[-1]["content"]
    assert note.startswith("(Website: the customer pressed the Confirm button")
    assert '"done": true' in note
    with pytest.raises(CardExpired):  # one click, one run
        confirm_card(conversation, client, "any")


def test_a_new_message_makes_the_card_expire(engine):
    conversation = previewed(engine)
    old = conversation.card()["id"]
    conversation.start_turn("Actually, wait.")
    with pytest.raises(CardExpired):
        confirm_card(conversation, QuietClient(), old)
    assert status(engine) == "active"


def test_only_the_latest_preview_per_booking_is_on_the_card(engine):
    conversation = previewed(engine)
    conversation.handlers["cancel_reservation"](confirm=False, **{**CANCEL, "reason": "weather"})
    (item,) = conversation.card()["items"]
    assert conversation.confirmations.card[("cancel_reservation", BOOKING)][1]["reason"] == "weather"
    assert item["title"] == "Cancel booking 0BMOWC"


def test_if_skydesk_cannot_reply_the_change_still_counts(engine):
    def stuck(**kwargs):
        raise openai.APITimeoutError(request=httpx.Request("POST", "https://api.openai.com"))

    conversation = previewed(engine)
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=stuck)))
    reply = confirm_card(conversation, client, conversation.card()["id"])
    assert status(engine) == "cancelled" and reply["answer"].startswith("Done")
    assert conversation.messages[-1]["content"].startswith("(Website:")  # SkyDesk will know


def test_evals_keep_the_typed_yes(engine):
    conversation = Conversation(engine, USER)  # button=False, like evals/run.py
    conversation.start_turn("cancel please")
    conversation.handlers["cancel_reservation"](confirm=False, **CANCEL)
    assert conversation.card() is None
    conversation.start_turn("yes")
    conversation.handlers["cancel_reservation"](confirm=True, **CANCEL)
    assert status(engine) == "cancelled"
