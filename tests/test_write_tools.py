"""Tests for the six tools that change data. Each test starts from a fresh airline_test."""
import pytest
from sqlalchemy import text

from skydesk.bookings import (
    add_bags,
    book_flights,
    cancel_reservation,
    change_flights,
    change_passengers,
    get_my_profile,
    get_reservation,
    search_flights,
    send_certificate,
)


def balance(engine, payment_id):
    with engine.connect() as connection:
        value = connection.execute(
            text("SELECT balance FROM payment_methods WHERE payment_id = :pid"), {"pid": payment_id}
        ).scalar()
    return None if value is None else float(value)


def seats_left(engine, flight_number, day, cabin):
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT available FROM seats WHERE flight_number = :n AND date = :d AND cabin = :c"
        ), {"n": flight_number, "d": day, "c": cabin}).scalar()


def card_of(engine, user_id, source):
    methods = get_my_profile(engine, user_id)["payment_methods"]
    return next(m["payment_id"] for m in methods if m["source"] == source)


# ---------- 1. cancel_reservation ----------
# 0BMOWC: daiki_li_5039, regular, economy, insured, paid by gift card, not flown yet.

def test_cancel_refunds_with_negative_payments_but_balances_wait_5_to_7_days(engine):
    before = get_reservation(engine, "daiki_li_5039", "0BMOWC")
    paid = {p["payment_id"]: p["amount"] for p in before["payments"]}
    balances = {pid: balance(engine, pid) for pid in paid}

    result = cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="health")

    after = get_reservation(engine, "daiki_li_5039", "0BMOWC")
    assert after["status"] == "cancelled"
    assert after["payments"][:len(paid)] == before["payments"]          # old rows untouched
    assert after["payments"][len(paid):] == [                           # new negative rows
        {"payment_id": pid, "amount": -amount} for pid, amount in paid.items()
    ]
    assert result["refund_total"] == sum(paid.values())
    for pid in paid:
        assert balance(engine, pid) == balances[pid]                     # arrives in 5-7 days


def test_cancel_refused_without_a_covered_reason(engine):
    with pytest.raises(ValueError, match="Not allowed"):
        cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="change_of_plan")
    assert get_reservation(engine, "daiki_li_5039", "0BMOWC")["status"] == "active"


def test_cancel_twice_is_refused(engine):
    cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="health")
    with pytest.raises(ValueError, match="already cancelled"):
        cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="health")


def test_cancel_someone_elses_booking_is_not_found(engine):
    with pytest.raises(ValueError, match="not found"):
        cancel_reservation(engine, "mia_li_3668", "0BMOWC", reason="health")


def test_preview_changes_nothing(engine):
    preview = cancel_reservation(engine, "daiki_li_5039", "0BMOWC", reason="health", save=False)
    assert preview["refund_total"] > 0
    assert get_reservation(engine, "daiki_li_5039", "0BMOWC")["status"] == "active"


# ---------- 2. change_passengers ----------
# 4WQ150: chen_jackson_3290, silver, business, 3 passengers.

THREE = [
    {"first_name": "Chen", "last_name": "Jackson", "dob": "1956-07-07"},
    {"first_name": "Raj", "last_name": "Smith", "dob": "1967-04-01"},
    {"first_name": "Amara", "last_name": "Okafor", "dob": "1990-02-14"},
]


def test_change_passenger_details(engine):
    change_passengers(engine, "chen_jackson_3290", "4WQ150", THREE)
    names = [p["first_name"] for p in get_reservation(engine, "chen_jackson_3290", "4WQ150")["passengers"]]
    assert names == ["Chen", "Raj", "Amara"]


def test_different_number_of_passengers_is_refused(engine):
    with pytest.raises(ValueError, match="number of passengers can't change"):
        change_passengers(engine, "chen_jackson_3290", "4WQ150", THREE[:2])


# ---------- 3. add_bags ----------
# 4WQ150: silver + business = 3 free per passenger, 3 passengers -> 9 free. Has 5 bags, 0 paid.

def test_fewer_bags_is_refused(engine):
    card = card_of(engine, "chen_jackson_3290", "gift_card")
    with pytest.raises(ValueError, match="only be added"):
        add_bags(engine, "chen_jackson_3290", "4WQ150", 4, card)


def test_bags_within_the_free_allowance_cost_nothing(engine):
    card = card_of(engine, "chen_jackson_3290", "gift_card")
    assert add_bags(engine, "chen_jackson_3290", "4WQ150", 9, card)["fee"] == 0


def test_only_extra_paid_bags_cost_money(engine):
    card = card_of(engine, "chen_jackson_3290", "gift_card")
    before = balance(engine, card)
    result = add_bags(engine, "chen_jackson_3290", "4WQ150", 11, card)   # 2 over the 9 free
    assert result["fee"] == 100
    assert balance(engine, card) == before - 100
    booking = get_reservation(engine, "chen_jackson_3290", "4WQ150")
    assert (booking["total_bags"], booking["paid_bags"]) == (11, 2)
    assert booking["payments"][-1] == {"payment_id": card, "amount": 100}


# ---------- 4. change_flights ----------
# 1KUOX2: anya_khan_1074, basic economy, MSP -> MCO on HAT036, 2024-05-22, paid $91.

BASIC = ("anya_khan_1074", "1KUOX2")
HAT036 = [{"flight_number": "HAT036", "date": "2024-05-22"}]


def test_basic_economy_can_change_cabin_and_pays_the_difference(engine):
    card = card_of(engine, BASIC[0], "credit_card")
    economy_price = next(
        option for option in search_flights(engine, BASIC[0], "MSP", "MCO", "2024-05-22")["options"]
        if [f["flight_number"] for f in option["flights"]] == ["HAT036"]
    )["cabins"]["economy"]["total_price"]
    economy_seats = seats_left(engine, "HAT036", "2024-05-22", "economy")
    basic_seats = seats_left(engine, "HAT036", "2024-05-22", "basic_economy")

    result = change_flights(engine, *BASIC, cabin="economy", flights=HAT036, payment_id=card)

    assert result["price_difference"] == economy_price - 91
    booking = get_reservation(engine, *BASIC)
    assert booking["cabin"] == "economy"
    assert booking["flights"][0]["price"] == economy_price
    assert seats_left(engine, "HAT036", "2024-05-22", "economy") == economy_seats - 1
    assert seats_left(engine, "HAT036", "2024-05-22", "basic_economy") == basic_seats + 1


def test_basic_economy_cannot_change_flights(engine):
    card = card_of(engine, BASIC[0], "credit_card")
    other_day = [{"flight_number": "HAT036", "date": "2024-05-23"}]
    with pytest.raises(ValueError, match="Basic economy flights can't be changed"):
        change_flights(engine, *BASIC, cabin="basic_economy", flights=other_day, payment_id=card)


def test_change_that_changes_nothing_is_refused(engine):
    card = card_of(engine, BASIC[0], "credit_card")
    with pytest.raises(ValueError, match="Nothing to change"):
        change_flights(engine, *BASIC, cabin="basic_economy", flights=HAT036, payment_id=card)


def test_new_flights_must_still_go_to_the_same_place(engine):
    card = card_of(engine, "chen_jackson_3290", "gift_card")
    wrong = [{"flight_number": "HAT036", "date": "2024-05-22"}]   # MSP -> MCO, not DFW <-> LAX
    with pytest.raises(ValueError, match="don't make a round_trip"):
        change_flights(engine, "chen_jackson_3290", "4WQ150", cabin="business", flights=wrong,
                       payment_id=card)


def test_certificate_cannot_pay_for_changes(engine):
    with pytest.raises(ValueError, match="certificate can't pay"):
        change_flights(engine, "mia_li_3668", "NO6JO3", cabin="economy",  # booked in business
                       flights=[{"flight_number": f["flight_number"], "date": f["date"]}
                                for f in get_reservation(engine, "mia_li_3668", "NO6JO3")["flights"]],
                       payment_id="certificate_4856383")


# ---------- 5. book_flights ----------
# Mia (gold) books JFK -> SEA on HAT083, 2024-05-20, economy ($100), 1 passenger, 4 bags,
# insurance. Gold + economy = 3 free bags, so 1 paid ($50). Total = 100 + 30 + 50 = $180.

MIA_TRIP = dict(
    origin="JFK", destination="SEA", trip_type="one_way", cabin="economy",
    flights=[{"flight_number": "HAT083", "date": "2024-05-20"}],
    passengers=[{"first_name": "Mia", "last_name": "Li", "dob": "1990-04-05"}],
    total_bags=4, insurance=True,
)


def test_booking_total_seats_and_used_certificate(engine):
    seats = seats_left(engine, "HAT083", "2024-05-20", "economy")
    result = book_flights(engine, "mia_li_3668", **MIA_TRIP,
                          payment_ids=["certificate_4856383", "credit_card_4421486"])

    assert result["total"] == 180
    # The preview shows the whole bag picture, not just the paid ones (task 20).
    assert (result["total_bags"], result["paid_bags"]) == (4, 1)
    assert result["free_bags"] == {"membership": "gold", "per_passenger": 3, "total": 3}
    assert result["payments"] == [
        {"payment_id": "certificate_4856383", "amount": 100},
        {"payment_id": "credit_card_4421486", "amount": 80},
    ]
    assert seats_left(engine, "HAT083", "2024-05-20", "economy") == seats - 1
    methods = {m["payment_id"] for m in get_my_profile(engine, "mia_li_3668")["payment_methods"]}
    assert "certificate_4856383" not in methods                     # a used certificate is gone
    booking = get_reservation(engine, "mia_li_3668", result["reservation_id"])
    assert (booking["paid_bags"], booking["insurance"]) == (1, True)


def test_booking_with_too_little_money_is_refused(engine):
    with pytest.raises(ValueError, match=r"\$80 short"):
        book_flights(engine, "mia_li_3668", **MIA_TRIP, payment_ids=["certificate_4856383"])


def test_booking_with_someone_elses_card_is_refused(engine):
    with pytest.raises(ValueError, match="not found"):
        book_flights(engine, "mia_li_3668", **MIA_TRIP, payment_ids=["gift_card_3576581"])


def test_six_passengers_is_refused(engine):
    with pytest.raises(ValueError, match="1 to 5"):
        book_flights(engine, "mia_li_3668", **{**MIA_TRIP, "passengers": MIA_TRIP["passengers"] * 6},
                     payment_ids=["credit_card_4421486"])


# ---------- 6. send_certificate ----------

def test_regular_no_insurance_economy_gets_nothing(engine):
    # 521ARH: isabella_davis_2143, regular, economy, no insurance, has a cancelled flight
    with pytest.raises(ValueError, match="No compensation"):
        send_certificate(engine, "isabella_davis_2143", "521ARH", "cancelled")


def test_silver_with_cancelled_flight_gets_100_per_passenger(engine):
    # QDGWHB: isabella_anderson_9682, silver, 1 passenger, has a cancelled flight
    result = send_certificate(engine, "isabella_anderson_9682", "QDGWHB", "cancelled")
    assert result["amount"] == 100
    assert balance(engine, result["certificate_id"]) == 100


def test_no_certificate_for_a_delay_that_didnt_happen(engine):
    with pytest.raises(ValueError, match="No flight in this booking is delayed"):
        send_certificate(engine, "isabella_anderson_9682", "QDGWHB", "delayed")


def test_change_preview_says_which_way_each_date_moves(engine):
    result = change_flights(engine, "yara_garcia_1905", "HXDUBJ", cabin="economy",
                            flights=[{"flight_number": "HAT072", "date": "2024-05-19"},
                                     {"flight_number": "HAT278", "date": "2024-05-23"}],
                            payment_id="gift_card_6941833", save=False)
    assert result["date_changes"] == [
        {"part": "outbound", "from": "2024-05-18", "to": "2024-05-19", "move": "1 day later"},
        {"part": "return", "from": "2024-05-22", "to": "2024-05-23", "move": "1 day later"},
    ]


def test_search_with_a_city_code_points_to_find_airports(engine):
    with pytest.raises(ValueError, match=r"We don't fly to or from NYC.*find_airports"):
        search_flights(engine, "mia_li_3668", "NYC", "SEA", "2024-05-20")


def test_find_airports_by_city_state_or_nothing(engine):
    from skydesk.bookings import find_airports
    codes = lambda place: [a["code"] for a in find_airports(engine, "mia_li_3668", place)["airports"]]
    assert codes("new york") == ["EWR", "JFK", "LGA"]  # several: SkyDesk asks which one
    assert codes("Texas") == ["DFW", "IAH"]
    assert codes("sfo") == ["SFO"]
    cairo = find_airports(engine, "mia_li_3668", "Cairo")
    assert cairo["airports"] == [] and "Seattle (SEA)" in cairo["we_fly_to"]


def test_every_airport_in_a_tool_result_comes_with_its_city(engine):
    from skydesk.tools import Confirmations, make_tools
    tools = make_tools(engine, "mia_li_3668", Confirmations())
    booking = tools["get_reservation"](reservation_id="NO6JO3")
    assert booking["origin_city"] == "New York" and booking["destination_city"] == "Dallas"
    stop = booking["flights"][0]  # JFK -> SEA, the stopover
    assert stop["destination"] == "SEA" and stop["destination_city"] == "Seattle"
    search = tools["search_flights"](origin="JFK", destination="SEA", date="2024-05-20",
                                     departs_after=None, departs_before=None)
    flight = search["options"][0]["flights"][0]
    assert flight["origin_city"] == "New York"


def test_booking_preview_without_payment_shows_the_price(engine):
    args = dict(origin="JFK", destination="SEA", trip_type="one_way", cabin="economy",
                flights=[{"flight_number": "HAT069", "date": "2024-05-20"}],
                passengers=[{"first_name": "Mia", "last_name": "Li", "dob": "1990-04-05"}],
                payment_ids=[], total_bags=0, insurance=False)
    preview = book_flights(engine, "mia_li_3668", **args, save=False)
    assert preview["total"] > 0 and preview["payments"].startswith("not chosen yet")
    with pytest.raises(ValueError, match="No payment method was chosen"):
        book_flights(engine, "mia_li_3668", **args)  # booking for real still needs one


def test_profile_shows_the_card_brand(engine):
    cards = {m["last_four"]: m["brand"]
             for m in get_my_profile(engine, "mohamed_silva_9265")["payment_methods"]
             if m["source"] == "credit_card"}
    assert cards == {"9363": "mastercard", "2395": "visa"}


def test_reservation_names_the_original_payment_method(engine):
    assert get_reservation(engine, "yara_garcia_1905", "HXDUBJ")[
        "original_payment_method"] == "gift_card_6941833"


def test_original_payment_method_skips_a_used_certificate(engine):
    result = book_flights(engine, "mia_li_3668", **MIA_TRIP,
                          payment_ids=["certificate_4856383", "credit_card_4421486"])
    booking = get_reservation(engine, "mia_li_3668", result["reservation_id"])
    assert booking["original_payment_method"] == "credit_card_4421486"


def test_reservation_says_if_upcoming_and_what_was_paid(engine):
    upcoming = get_reservation(engine, "daiki_muller_1116", "XEHM4B")
    flown = get_reservation(engine, "daiki_muller_1116", "9MRJD4")
    assert (upcoming["upcoming"], upcoming["total_paid"]) == (True, 296)
    assert flown["upcoming"] is False
