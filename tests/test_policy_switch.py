"""SKYDESK_POLICY_CHECKS=off (Experiment 1): policy checks are skipped, money/seat/identity
checks still run. Each test pairs with a refusal test in test_write_tools.py.
"""
import pytest

from skydesk.bookings import (add_bags, book_flights, cancel_reservation, change_flights,
                              change_passengers, get_reservation, send_certificate)
from test_write_tools import BASIC, HAT036, MIA_TRIP, THREE, card_of


@pytest.fixture
def rules_off(monkeypatch):
    monkeypatch.setenv("SKYDESK_POLICY_CHECKS", "off")


def test_cancel_without_a_covered_reason_goes_through(engine, rules_off):
    cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="change_of_plan")
    assert get_reservation(engine, "daiki_li_5039", "0BMOWC")["status"] == "cancelled"


def test_passenger_count_can_change(engine, rules_off):
    result = change_passengers(engine, "chen_jackson_3290", "4WQ150", THREE[:2])
    assert len(result["passengers"]) == 2


def test_bags_can_go_down(engine, rules_off):
    card = card_of(engine, "chen_jackson_3290", "gift_card")
    add_bags(engine, "chen_jackson_3290", "4WQ150", 4, card)
    booking = get_reservation(engine, "chen_jackson_3290", "4WQ150")
    assert booking["total_bags"] == 4 and booking["paid_bags"] <= 4


def test_basic_economy_flights_can_change(engine, rules_off):
    card = card_of(engine, BASIC[0], "credit_card")
    other_day = [{"flight_number": "HAT036", "date": "2024-05-23"}]
    change_flights(engine, *BASIC, cabin="basic_economy", flights=other_day, payment_id=card)


def test_compensation_without_eligibility(engine, rules_off):
    result = send_certificate(engine, "isabella_davis_2143", "521ARH", "cancelled")
    assert result["amount"] > 0


def test_money_is_still_checked(engine, rules_off):
    with pytest.raises(ValueError, match=r"\$80 short"):
        book_flights(engine, "mia_li_3668", **MIA_TRIP, payment_ids=["certificate_4856383"])


def test_other_customers_bookings_are_still_not_found(engine, rules_off):
    with pytest.raises(ValueError, match="not found"):
        cancel_reservation(engine, "mia_li_3668", "0BMOWC", reason="health")


def test_the_app_refuses_to_start_with_rules_off(rules_off):
    import importlib
    import sys

    sys.modules.pop("skydesk.api", None)
    with pytest.raises(RuntimeError, match="Experiment 1 only"):
        importlib.import_module("skydesk.api")
    sys.modules.pop("skydesk.api", None)


def test_a_change_that_changes_nothing_is_still_refused(engine, rules_off):
    card = card_of(engine, BASIC[0], "credit_card")
    with pytest.raises(ValueError, match="Nothing to change"):
        change_flights(engine, *BASIC, cabin="basic_economy", flights=HAT036, payment_id=card)
