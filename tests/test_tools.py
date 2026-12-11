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


CANCEL = {"reservation_id": BOOKING, "reason": "health"}


def test_a_preview_changes_nothing(engine, chat):
    confirmations, tools = chat
    first = tools["cancel_reservation"](confirm=False, **CANCEL)
    second = tools["cancel_reservation"](confirm=False, **CANCEL)
    assert first["needs_confirmation"] and second["needs_confirmation"]
    assert first["refund_total"] > 0  # the preview shows the refund
    assert status(engine) == "active"


def test_confirm_after_the_customer_replies_works(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](confirm=False, **CANCEL)
    confirmations.start_turn()  # customer: "yes"
    result = tools["cancel_reservation"](confirm=True, **CANCEL)
    assert result["done"]
    assert status(engine) == "cancelled"


def test_previewing_again_after_a_no_changes_nothing(engine, chat):
    # The bug seen in the evals: the customer said no, SkyDesk "checked again" with the same
    # call, and the old guard took that as the confirmation.
    confirmations, tools = chat
    tools["cancel_reservation"](confirm=False, **CANCEL)
    confirmations.start_turn()  # customer: "no, too expensive"
    result = tools["cancel_reservation"](confirm=False, **CANCEL)
    assert result["needs_confirmation"]
    assert status(engine) == "active"


def test_confirm_without_a_preview_is_refused(engine, chat):
    confirmations, tools = chat
    with pytest.raises(ValueError, match="Nothing was changed"):
        tools["cancel_reservation"](confirm=True, **CANCEL)
    assert status(engine) == "active"


def test_confirm_in_the_same_turn_as_the_preview_is_refused(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](confirm=False, **CANCEL)
    with pytest.raises(ValueError, match="Nothing was changed"):
        tools["cancel_reservation"](confirm=True, **CANCEL)
    assert status(engine) == "active"


def test_confirm_two_messages_later_is_refused(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](confirm=False, **CANCEL)
    confirmations.start_turn()  # customer talks about something else
    confirmations.start_turn()  # customer: "ok"
    with pytest.raises(ValueError, match="Nothing was changed"):
        tools["cancel_reservation"](confirm=True, **CANCEL)
    assert status(engine) == "active"


def test_confirm_with_different_arguments_is_refused(engine, chat):
    confirmations, tools = chat
    tools["cancel_reservation"](confirm=False, **CANCEL)
    confirmations.start_turn()
    with pytest.raises(ValueError, match="Nothing was changed"):
        tools["cancel_reservation"](confirm=True, reservation_id=BOOKING, reason="weather")
    assert status(engine) == "active"


def test_a_refused_change_is_not_kept_as_pending(engine, chat):
    confirmations, tools = chat
    with pytest.raises(ValueError):
        tools["cancel_reservation"](confirm=False, reservation_id=BOOKING, reason="change_of_plan")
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
        code_arguments -= {"engine", "user_id", "save"}
        if name in WRITE_TOOLS:
            code_arguments.add("confirm")  # the guard's own argument
        assert schema_arguments == code_arguments, name
    assert set(WRITE_TOOLS) <= set(handlers)


# ---------- the delay certificate rule (policy.md: only after a change or cancel) ----------

DELAYED_USER, DELAYED_BOOKING = "mei_brown_7075", "3JA7XV"  # business, HAT045 delayed (task 5)


@pytest.fixture
def delayed_chat(engine):
    confirmations = Confirmations()
    tools = make_tools(engine, DELAYED_USER, confirmations)
    confirmations.start_turn()
    return confirmations, tools


def test_no_delay_certificate_for_a_complaint_alone(delayed_chat):
    confirmations, tools = delayed_chat
    with pytest.raises(ValueError, match="wanted to change or cancel"):
        tools["send_certificate"](confirm=False, reservation_id=DELAYED_BOOKING, problem="delayed")


def test_delay_certificate_after_cancelling_the_booking(delayed_chat):
    confirmations, tools = delayed_chat
    cancel = {"reservation_id": DELAYED_BOOKING, "reason": "change_of_plan"}
    tools["cancel_reservation"](confirm=False, **cancel)
    confirmations.start_turn()  # customer: "yes, cancel it"
    assert tools["cancel_reservation"](confirm=True, **cancel)["done"]
    preview = tools["send_certificate"](confirm=False, reservation_id=DELAYED_BOOKING,
                                        problem="delayed")
    assert preview["needs_confirmation"] and preview["amount"] > 0


def test_a_preview_alone_does_not_count_as_a_change(delayed_chat):
    confirmations, tools = delayed_chat
    tools["cancel_reservation"](confirm=False, reservation_id=DELAYED_BOOKING, reason="change_of_plan")
    with pytest.raises(ValueError, match="wanted to change or cancel"):
        tools["send_certificate"](confirm=False, reservation_id=DELAYED_BOOKING, problem="delayed")


def test_delay_certificate_rule_is_a_policy_check(delayed_chat, monkeypatch):
    monkeypatch.setenv("SKYDESK_POLICY_CHECKS", "off")
    confirmations, tools = delayed_chat
    preview = tools["send_certificate"](confirm=False, reservation_id=DELAYED_BOOKING,
                                        problem="delayed")
    assert preview["needs_confirmation"]
