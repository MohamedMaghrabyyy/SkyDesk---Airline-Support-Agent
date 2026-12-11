"""Tests for the tools in bookings.py, on a fresh copy of the data (see conftest.py)."""
import pytest

from skydesk.bookings import (
    add_numbers,
    get_flight_status,
    get_my_profile,
    get_reservation,
    search_flights,
)

MIA = "mia_li_3668"     # gold member, owns NO6JO3, AIXC49, HKEG34
CHEN = "chen_jackson_3290"  # owns 4WQ150


# ---------- get_my_profile ----------

def test_profile_shows_membership_payments_and_bookings(engine):
    profile = get_my_profile(engine, MIA)
    assert profile["membership"] == "gold"
    assert sorted(profile["reservation_ids"]) == ["AIXC49", "HKEG34", "NO6JO3"]
    certificate = next(m for m in profile["payment_methods"] if m["payment_id"] == "certificate_4856383")
    assert certificate["balance"] == 100


# ---------- get_reservation ----------

def test_own_booking_is_found(engine):
    booking = get_reservation(engine, CHEN, "4WQ150")
    assert booking["cabin"] == "business"
    assert [f["flight_number"] for f in booking["flights"]] == ["HAT170", "HAT022"]
    assert [f["price"] for f in booking["flights"]] == [883, 779]
    assert len(booking["passengers"]) == 3
    assert booking["payments"] == [{"payment_id": "gift_card_3576581", "amount": 4986}]
    assert all("status" in flight for flight in booking["flights"])


def test_someone_elses_booking_is_not_found(engine):
    # the Step 2 check: 4WQ150 is Chen's, so for Mia it must not exist
    with pytest.raises(ValueError, match="not found"):
        get_reservation(engine, MIA, "4WQ150")


def test_made_up_booking_is_not_found(engine):
    with pytest.raises(ValueError, match="not found"):
        get_reservation(engine, MIA, "ZZZZZZ")


# ---------- search_flights ----------

def test_direct_flights_jfk_to_sea(engine):
    result = search_flights(engine, MIA, "JFK", "SEA", "2024-05-20")
    direct = [option for option in result["options"] if option["stops"] == 0]
    assert {option["flights"][0]["flight_number"] for option in direct} == {"HAT069", "HAT083"}
    assert set(direct[0]["cabins"]) == {"basic_economy", "economy", "business"}


def test_one_stop_flights_connect_properly(engine):
    result = search_flights(engine, MIA, "JFK", "SEA", "2024-05-20")
    one_stop = [option["flights"] for option in result["options"] if option["stops"] == 1]
    assert one_stop, "expected at least one one-stop trip"
    for first, second in one_stop:
        assert first["origin"] == "JFK" and second["destination"] == "SEA"
        assert first["destination"] == second["origin"]
        assert (second["date"], second["departs_at"]) > (first["date"], first["arrives_at"])


def test_code_works_out_totals_fastest_and_cheapest(engine):
    result = search_flights(engine, MIA, "JFK", "SEA", "2024-05-20")
    options = result["options"]
    minutes = [option["travel_minutes"] for option in options]
    assert minutes == sorted(minutes)  # fastest first
    assert result["fastest_option"] == options[0]["option"] == 1
    for cabin, number in result["cheapest_option_per_cabin"].items():
        prices = [o["cabins"][cabin]["total_price"] for o in options if cabin in o["cabins"]]
        assert options[number - 1]["cabins"][cabin]["total_price"] == min(prices)
    for option in options:  # the total is the sum of the flights' prices, done by code
        assert option["travel_time"].endswith("m")
        assert all(details["seats_left"] > 0 for details in option["cabins"].values())


def test_departure_window_is_applied_before_picking_the_cheapest(engine):
    # task 20: New York -> Seattle, economy, not before 11am. Without the limit the cheapest
    # JFK trip leaves early; with it, the cheapest is the official answer HAT136/HAT039.
    result = search_flights(engine, MIA, "JFK", "SEA", "2024-05-20", departs_after="11:00")
    assert all(option["departs_at"] >= "11:00:00" for option in result["options"])
    cheapest = result["options"][result["cheapest_option_per_cabin"]["economy"] - 1]
    assert [f["flight_number"] for f in cheapest["flights"]] == ["HAT136", "HAT039"]


def test_bad_time_is_explained(engine):
    with pytest.raises(ValueError, match="HH:MM"):
        search_flights(engine, MIA, "JFK", "SEA", "2024-05-20", departs_after="11am")


def test_bad_date_is_explained(engine):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        search_flights(engine, MIA, "JFK", "SEA", "May 20")


# ---------- get_flight_status ----------

def test_flight_status_cancelled(engine):
    assert get_flight_status(engine, MIA, "HAT001", "2024-05-03")["status"] == "cancelled"


def test_flight_that_doesnt_fly_that_day(engine):
    with pytest.raises(ValueError, match="doesn't fly"):
        get_flight_status(engine, MIA, "HAT001", "2030-01-01")


# ---------- add_numbers ----------

def test_add_numbers_without_float_errors(engine):
    assert add_numbers(engine, MIA, [0.1, 0.2])["total"] == 0.3
    assert add_numbers(engine, MIA, [883, 779, -100])["total"] == 1562


# ---------- get_reservation: what code works out for SkyDesk ----------

def test_reservation_shows_the_free_bag_allowance(engine):
    # task 3: a silver member, 2 passengers in economy -> 1 + 1 = 2 each, 4 in total
    booking = get_reservation(engine, "anya_garcia_5901", "JMO1MG")
    assert booking["free_bags"] == {"membership": "silver", "per_passenger": 2, "total": 4}


@pytest.mark.parametrize("user_id, reservation_id, rule", [
    ("sophia_martin_4574", "FDZ0T5", "Allowed for any reason."),         # business
    ("amelia_davis_8890", "MSJ4OA", "Allowed only if the reason is health or weather"),
    ("amelia_davis_8890", "XAZ3C0", "Not allowed"),                       # basic economy, old
])
def test_reservation_says_whether_it_can_be_cancelled(engine, user_id, reservation_id, rule):
    assert get_reservation(engine, user_id, reservation_id)["cancellation"].startswith(rule)


def test_cancel_rule_is_hidden_when_policy_checks_are_off(engine, monkeypatch):
    monkeypatch.setenv("SKYDESK_POLICY_CHECKS", "off")
    booking = get_reservation(engine, "sophia_martin_4574", "FDZ0T5")
    assert "cancellation" not in booking
    assert "free_bags" in booking  # bag math is not a policy check


def test_flight_dates_for_a_range(engine):
    from skydesk.bookings import find_flight_dates
    result = find_flight_dates(engine, MIA, "JFK", "SEA", "2024-05-16", "2024-05-30")
    days = {d["date"]: d for d in result["dates_with_flights"]}
    assert "2024-05-20" in days and days["2024-05-20"]["cheapest_price_per_cabin"]
    assert result["schedule_ends"] == "2024-05-30"


def test_flight_dates_after_the_schedule_ends(engine):
    from skydesk.bookings import find_flight_dates
    june = find_flight_dates(engine, MIA, "PHL", "IAH", "2024-06-01", "2024-06-30")
    assert june["dates_with_flights"] == [] and june["schedule_ends"] == "2024-05-30"


def test_flight_dates_skip_the_past_and_default_to_30_days(engine):
    from skydesk.bookings import find_flight_dates
    result = find_flight_dates(engine, MIA, "JFK", "SEA", "2024-05-01")
    assert result["searched"] == {"from": "2024-05-15", "to": "2024-06-13"}
    assert all(d["date"] >= "2024-05-15" for d in result["dates_with_flights"])


def test_search_several_airports_ranks_them_together(engine):
    every = search_flights(engine, MIA, "JFK, LGA, EWR", "SEA", "2024-05-20", departs_after="11:00")
    starts = {option["flights"][0]["origin"] for option in every["options"]}
    assert starts == {"JFK", "LGA", "EWR"}
    cheapest = {o["option"]: o for o in every["options"]}[every["cheapest_option_per_cabin"]["economy"]]
    # the cheapest economy trip across all three airports, worked out by code
    singles = [search_flights(engine, MIA, code, "SEA", "2024-05-20", departs_after="11:00")
               for code in ("JFK", "LGA", "EWR")]
    lowest = min(o["cabins"]["economy"]["total_price"] for result in singles
                 for o in result["options"] if "economy" in o["cabins"])
    assert cheapest["cabins"]["economy"]["total_price"] == lowest == 255
    assert [f["flight_number"] for f in cheapest["flights"]] == ["HAT136", "HAT039"]


def test_search_with_an_unknown_airport_in_the_list_is_refused(engine):
    with pytest.raises(ValueError, match="We don't fly to or from XYZ"):
        search_flights(engine, MIA, "JFK, XYZ", "SEA", "2024-05-20")
