"""Tests for rules.py. No database, no SkyDesk: just inputs and expected answers."""
from datetime import date, timedelta

import pytest

from skydesk.rules import NOW, check_cancel, check_route, date_moves, paid_bags, split_payment


# ---------- paid_bags: how many bags cost extra ----------

def test_gold_business_one_passenger_five_bags_pays_one():
    # gold +2, business +2 -> 4 free per passenger -> 5 - 4 = 1 paid
    assert paid_bags("gold", "business", passengers=1, total_bags=5) == 1


def test_regular_basic_economy_one_bag_pays_one():
    # regular 0, basic economy 0 -> no free bags
    assert paid_bags("regular", "basic_economy", passengers=1, total_bags=1) == 1


def test_silver_economy_two_passengers_four_bags_is_free():
    # task 3's case: silver +1, economy +1 -> 2 free each, 2 passengers -> 4 free
    assert paid_bags("silver", "economy", passengers=2, total_bags=4) == 0


def test_fewer_bags_than_allowance_never_negative():
    assert paid_bags("gold", "business", passengers=3, total_bags=1) == 0


# ---------- check_cancel: may this booking be cancelled? ----------

def booking(cabin="economy", insurance=False, age=timedelta(weeks=2)):
    return {"cabin": cabin, "insurance": insurance, "created_at": NOW - age}


def test_economy_two_weeks_old_no_insurance_is_refused():
    with pytest.raises(ValueError, match="Not allowed"):
        check_cancel(booking(), ["available"], "change_of_plan")


def test_with_insurance_and_health_reason_is_allowed():
    check_cancel(booking(insurance=True), ["available"], "health")  # no error = allowed


def test_with_insurance_but_change_of_plan_is_refused():
    with pytest.raises(ValueError, match="Not allowed"):
        check_cancel(booking(insurance=True), ["available"], "change_of_plan")


def test_business_already_flown_is_refused_with_transfer():
    with pytest.raises(ValueError, match="Transfer to a human"):
        check_cancel(booking(cabin="business"), ["landed", "available"], "change_of_plan")


def test_booked_within_24_hours_is_allowed():
    check_cancel(booking(age=timedelta(hours=5)), ["available"], "change_of_plan")


def test_flight_cancelled_by_airline_is_allowed():
    check_cancel(booking(), ["cancelled", "available"], "change_of_plan")


# ---------- check_route: do these flights make the trip? ----------

def test_one_stop_one_way_is_valid():
    check_route("JFK", "SEA", "one_way", [("JFK", "ORD"), ("ORD", "SEA")])


def test_round_trip_must_come_back():
    check_route("JFK", "SEA", "round_trip", [("JFK", "SEA"), ("SEA", "JFK")])
    with pytest.raises(ValueError):
        check_route("JFK", "SEA", "round_trip", [("JFK", "SEA")])


def test_flights_that_dont_connect_are_refused():
    with pytest.raises(ValueError):
        check_route("JFK", "SEA", "one_way", [("JFK", "ORD"), ("DFW", "SEA")])


# ---------- split_payment: who pays how much ----------

GIFT_100 = {"payment_id": "gift_card_1", "source": "gift_card", "balance": 100}
CARD = {"payment_id": "credit_card_1", "source": "credit_card", "balance": None}


def test_gift_card_then_credit_card():
    assert split_payment(300, [GIFT_100, CARD]) == [("gift_card_1", 100), ("credit_card_1", 200)]


def test_only_a_small_gift_card_is_200_short():
    with pytest.raises(ValueError, match=r"\$200 short"):
        split_payment(300, [GIFT_100])


def test_four_gift_cards_is_too_many():
    cards = [{**GIFT_100, "payment_id": f"gift_card_{i}"} for i in range(4)]
    with pytest.raises(ValueError, match="At most"):
        split_payment(300, cards)


def test_date_moves_say_earlier_or_later_per_part():
    there, back = ("IAH", "SFO"), ("SFO", "IAH")
    old = [(there, date(2024, 5, 18)), (back, date(2024, 5, 22))]
    new = [(there, date(2024, 5, 19)), (back, date(2024, 5, 21))]
    assert [(m["part"], m["move"]) for m in date_moves("SFO", old, new)] == [
        ("outbound", "1 day later"), ("return", "1 day earlier")]


def test_date_moves_with_a_stopover_use_the_first_flight_of_each_part():
    old = [(("JFK", "ATL"), date(2024, 5, 20)), (("ATL", "SEA"), date(2024, 5, 20))]
    new = [(("JFK", "SEA"), date(2024, 5, 20))]
    assert date_moves("SEA", old, new) == [
        {"part": "outbound", "from": date(2024, 5, 20), "to": date(2024, 5, 20), "move": "same day"}]


def test_a_refusal_names_the_cabin():
    with pytest.raises(ValueError, match="a basic economy booking.*Only business bookings"):
        check_cancel(booking(cabin="basic_economy"), ["available"], "health")
