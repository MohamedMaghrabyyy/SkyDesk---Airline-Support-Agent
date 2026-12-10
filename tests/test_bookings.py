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
    numbers = {flight["flight_number"] for flight in result["direct"]}
    assert numbers == {"HAT069", "HAT083"}
    assert set(result["direct"][0]["cabins"]) == {"basic_economy", "economy", "business"}


def test_one_stop_flights_connect_properly(engine):
    result = search_flights(engine, MIA, "JFK", "SEA", "2024-05-20")
    assert result["one_stop"], "expected at least one one-stop trip"
    for first, second in result["one_stop"]:
        assert first["origin"] == "JFK" and second["destination"] == "SEA"
        assert first["destination"] == second["origin"]
        if first["arrives_next_day"]:
            assert second["date"] == "2024-05-21"
        else:
            assert second["date"] == "2024-05-20"
            assert second["departs_at"] > first["arrives_at"]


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
