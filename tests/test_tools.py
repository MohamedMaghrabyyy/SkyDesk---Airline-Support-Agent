"""Tests for the confirmation guard and the tool schemas in tools.py.

The guard tests cancel a real booking (daiki_li_5039's 0BMOWC, insured, reason "health")
through make_tools, then look in the database to see whether it really changed.
"""
import inspect

import pytest
from sqlalchemy import text

from skydesk import bookings
from skydesk.tools import TOOLS, WRITE_TOOLS, Confirmations, make_tools

USER, BOOKING = "daiki_li_5039", "0BMOWC"


def status(engine) -> str:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT status FROM reservations WHERE reservation_id = :rid"), {"rid": BOOKING}
        ).scalar()


@pytest.fixture
def chat(engine):
    """A customer conversation: its confirmations and tools. The customer sends message 1."""
    confirmations = Confirmations()
    tools = make_tools(engine, USER, confirmations)
    confirmations.start_turn()
    return confirmations, tools


def test_calling_twice_in_one_turn_changes_nothing(engine, chat):
    confirmations, tools = chat
    first = tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    second = tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    assert first["needs_confirmation"] and second["needs_confirmation"]
    assert first["refund_total"] > 0  # the preview shows the refund
    assert status(engine) == "active"


def test_calling_again_after_the_next_message_works(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    confirmations.start_turn()  # customer: "yes"
    result = tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    assert result["done"]
    assert status(engine) == "cancelled"


def test_waiting_two_messages_asks_again(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    confirmations.start_turn()  # customer talks about something else
    confirmations.start_turn()  # customer: "ok"
    result = tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    assert result["needs_confirmation"]
    assert status(engine) == "active"


def test_different_arguments_ask_again(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](reservation_id=BOOKING, reason="health")
    confirmations.start_turn()
    result = tools["cancel_reservation"](reservation_id=BOOKING, reason="weather")
    assert result["needs_confirmation"]
    assert status(engine) == "active"


def test_a_refused_change_is_not_kept_as_pending(engine, chat):
    confirmations, tools = chat
    with pytest.raises(ValueError):
        tools["cancel_reservation"](reservation_id=BOOKING, reason="change_of_plan")
    assert confirmations.pending == {}


def test_every_schema_matches_a_handler_with_the_same_arguments(engine):
    handlers = make_tools(engine, USER, Confirmations())
    assert {tool["function"]["name"] for tool in TOOLS} == set(handlers)
    for tool in TOOLS:
        name = tool["function"]["name"]
        schema_arguments = set(tool["function"]["parameters"]["properties"])
        if name == "transfer_to_human":
            continue
        code_arguments = set(inspect.signature(getattr(bookings, name)).parameters)
        assert schema_arguments == code_arguments - {"engine", "user_id", "save"}, name
    assert set(WRITE_TOOLS) <= set(handlers)
