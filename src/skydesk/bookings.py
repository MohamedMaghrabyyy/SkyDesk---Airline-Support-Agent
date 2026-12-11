"""The tools: everything the airline can do, as plain Python functions.

Every tool takes (engine, user_id, ...) first. In Phase 3, make_tools() fills those two in
for the logged-in customer, so SkyDesk only ever passes the remaining arguments and can never
choose whose data she sees. Another customer's booking simply looks like "not found".

A disallowed request raises ValueError("<plain reason>"); run_tool turns that into
{"error": ...} for SkyDesk to explain.

The six write tools also take save=True. With save=False they do every check and every
calculation inside a transaction, then roll it back: that's the preview the customer
confirms in Phase 3. SkyDesk never sees `save`; it isn't in the tool schemas.

Experiment 1 only: SKYDESK_POLICY_CHECKS=off skips the checks that come from policy.md
(who may cancel, what may change, payment limits, who gets compensation), leaving those
rules to the prompt. Checks on money, seats, identity and valid data always run. The app
refuses to start with it off.
"""
import os
import secrets
import string
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import bindparam, text

from skydesk.rules import (
    EXTRA_BAG_FEE,
    INSURANCE_FEE,
    NOW,
    TAKEN_OFF,
    cancel_rule,
    check_cancel,
    check_route,
    date_moves,
    free_bags_each,
    paid_bags,
    split_payment,
)


# ---------- helpers ----------

def policy_checks_on() -> bool:
    return os.environ.get("SKYDESK_POLICY_CHECKS", "on") != "off"


def plain(value):
    """Turn database values into JSON-friendly ones: Decimal -> number, dates -> text."""
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    return value


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"'{value}' is not a date. Use YYYY-MM-DD.") from None


def find_reservation(connection, user_id: str, reservation_id: str) -> tuple[dict, list[str]]:
    """One of this customer's bookings, plus the status of each of its flights.

    Returns raw database values (datetime, Decimal) so rules.py can use them.
    The write tools in Step 3 reuse this.
    """
    row = connection.execute(
        text("SELECT * FROM reservations WHERE reservation_id = :rid AND user_id = :uid"),
        {"rid": reservation_id, "uid": user_id},
    ).mappings().first()
    if row is None:  # also when it exists but belongs to someone else
        raise ValueError(f"Booking {reservation_id} not found.")
    reservation = dict(row)
    reservation["flights"] = [dict(flight) for flight in connection.execute(text("""
        SELECT rf.position, rf.flight_number, f.origin, f.destination, rf.date,
               f.departs_at, f.arrives_at, f.arrives_next_day, rf.price, fd.status
        FROM reservation_flights rf
        JOIN flights f USING (flight_number)
        JOIN flight_dates fd USING (flight_number, date)
        WHERE rf.reservation_id = :rid
        ORDER BY rf.position
    """), {"rid": reservation_id}).mappings()]
    reservation["passengers"] = [dict(person) for person in connection.execute(text(
        "SELECT first_name, last_name, dob FROM passengers "
        "WHERE reservation_id = :rid ORDER BY position"
    ), {"rid": reservation_id}).mappings()]
    reservation["payments"] = [dict(payment) for payment in connection.execute(text(
        "SELECT payment_id, amount FROM payments WHERE reservation_id = :rid ORDER BY position"
    ), {"rid": reservation_id}).mappings()]
    statuses = [flight["status"] for flight in reservation["flights"]]
    return reservation, statuses


# ---------- for the website (not a SkyDesk tool) ----------

def my_bookings(engine, user_id: str) -> dict:
    """Everything the bookings panel next to the chat shows: the customer's bookings (upcoming
    first, then by first flight date) and their payment methods with balances.
    Read-only, and only this customer's rows, like every tool."""
    with engine.connect() as connection:
        cities = {code: airport["city"] for code, airport in airports(connection).items()}
        ids = connection.execute(
            text("SELECT reservation_id FROM reservations WHERE user_id = :uid"),
            {"uid": user_id},
        ).scalars().all()
        bookings = []
        for reservation_id in ids:
            reservation, statuses = find_reservation(connection, user_id, reservation_id)
            bookings.append({
                "reservation_id": reservation_id,
                "origin": reservation["origin"],
                "destination": reservation["destination"],
                "origin_city": cities.get(reservation["origin"]),
                "destination_city": cities.get(reservation["destination"]),
                "trip_type": reservation["trip_type"],
                "cabin": reservation["cabin"],
                "status": reservation["status"],
                "upcoming": is_upcoming(reservation, statuses),
                "insurance": reservation["insurance"],
                "total_bags": reservation["total_bags"],
                "passengers": [f"{p['first_name']} {p['last_name']}"
                               for p in reservation["passengers"]],
                "flights": [{key: flight[key] for key in
                             ("flight_number", "origin", "destination", "date", "status")}
                            for flight in reservation["flights"]],
                "total_paid": sum(payment["amount"] for payment in reservation["payments"]),
            })
        methods = connection.execute(
            text("SELECT payment_id, source, balance, last_four, brand FROM payment_methods "
                 "WHERE user_id = :uid ORDER BY payment_id"),
            {"uid": user_id},
        ).mappings()
        payment_methods = [dict(method) for method in methods]
    first_date = lambda b: min((f["date"] for f in b["flights"]), default=date.max)  # noqa: E731
    bookings.sort(key=lambda b: (not b["upcoming"], first_date(b)))
    return plain({"reservations": bookings, "payment_methods": payment_methods})


# ---------- the read-only tools ----------

def get_my_profile(engine, user_id: str) -> dict:
    with engine.connect() as connection:
        user = connection.execute(
            text("SELECT user_id, first_name, last_name, email, dob, membership, saved_passengers "
                 "FROM users WHERE user_id = :uid"),
            {"uid": user_id},
        ).mappings().first()
        if user is None:
            raise ValueError("Customer not found.")
        methods = connection.execute(
            text("SELECT payment_id, source, balance, last_four, brand FROM payment_methods "
                 "WHERE user_id = :uid ORDER BY payment_id"),
            {"uid": user_id},
        ).mappings()
        bookings = connection.execute(
            text("SELECT reservation_id FROM reservations WHERE user_id = :uid "
                 "ORDER BY created_at"),
            {"uid": user_id},
        ).scalars()
        return plain({
            **user,
            "payment_methods": [dict(method) for method in methods],
            "reservation_ids": list(bookings),
        })


def bag_allowance(membership: str, cabin: str, passengers: int) -> dict:
    """Free checked bags, as get_reservation and the book_flights preview show them."""
    each = free_bags_each(membership, cabin)
    return {"membership": membership, "per_passenger": each, "total": each * passengers}


def original_payment_method(connection, user_id: str, payments: list[dict]) -> str | None:
    """What "the original payment method" means for a change: the one gift card or credit card
    that paid for the booking and is still in the profile. None if there isn't exactly one."""
    paid_with = sorted({p["payment_id"] for p in payments if p["amount"] > 0})
    if not paid_with:
        return None
    usable = connection.execute(text(
        "SELECT payment_id FROM payment_methods WHERE user_id = :uid "
        "AND source IN ('gift_card', 'credit_card') AND payment_id IN :ids"
    ).bindparams(bindparam("ids", expanding=True)), {"uid": user_id, "ids": paid_with}).scalars().all()
    return usable[0] if len(usable) == 1 else None


def is_upcoming(reservation: dict, statuses: list[str]) -> bool:
    """Still active, with a flight that hasn't left yet."""
    return reservation["status"] == "active" and any(
        status not in TAKEN_OFF | {"cancelled"} for status in statuses)


def get_reservation(engine, user_id: str, reservation_id: str) -> dict:
    """The booking, plus things worked out by code so SkyDesk never does them in its head:
    the free bag allowance, the original payment method, and whether (and for which reasons)
    it may be cancelled."""
    with engine.connect() as connection:
        reservation, statuses = find_reservation(connection, user_id, reservation_id)
        membership = membership_of(connection, user_id)
        reservation["original_payment_method"] = original_payment_method(
            connection, user_id, reservation["payments"])
    reservation["free_bags"] = bag_allowance(membership, reservation["cabin"],
                                             len(reservation["passengers"]))
    # For questions about several bookings ("my upcoming flights, and their total"):
    # still active with a flight that hasn't left, and what was paid (refunds taken off).
    reservation["upcoming"] = is_upcoming(reservation, statuses)
    reservation["total_paid"] = sum(payment["amount"] for payment in reservation["payments"])
    if policy_checks_on():  # a policy.md rule, so not shown in the rules-in-prompt setup
        reservation["cancellation"] = (
            "Already cancelled." if reservation["status"] == "cancelled"
            else cancel_rule(reservation, statuses)
        )
    return plain(reservation)


# ---------- airports (the airports table, sql/airports.sql) ----------

def airports(connection) -> dict:
    """code -> {code, city, state, name} for every airport we fly to."""
    rows = connection.execute(
        text("SELECT code, city, state, name FROM airports ORDER BY code")).mappings()
    return {row["code"]: dict(row) for row in rows}


def check_airport(connection, code: str) -> None:
    if code not in airports(connection):
        raise ValueError(f"We don't fly to or from {code}. Use find_airports with the city or "
                         "state to get the airport codes we fly to.")


def find_airports(engine, user_id: str, place: str) -> dict:
    """The airports matching a city, state, airport name or code, such as 'New York' or 'Texas'.
    Several matches means the customer must choose one; none means we don't fly there."""
    wanted = place.strip().lower()
    with engine.connect() as connection:
        every = list(airports(connection).values())
    found = [a for a in every
             if wanted and (wanted == a["code"].lower()
                            or any(wanted in a[key].lower() for key in ("city", "state", "name")))]
    if found:
        return {"airports": found}
    return {"airports": [], "we_fly_to": [f"{a['city']} ({a['code']})" for a in every]}


BOOKABLE = text("""
    SELECT f.flight_number, f.origin, f.destination, fd.date,
           f.departs_at, f.arrives_at, f.arrives_next_day,
           s.cabin, s.available, s.price
    FROM flights f
    JOIN flight_dates fd USING (flight_number)
    JOIN seats s USING (flight_number, date)
    WHERE fd.status = 'available'
      AND fd.date IN (:day, :next_day)
      AND (f.origin = :origin OR f.destination = :destination)
    ORDER BY f.departs_at, f.flight_number, s.cabin
""")


def parse_clock(value: str | None) -> time | None:
    if value is None:
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ValueError(f"'{value}' is not a time. Use HH:MM, 24-hour, such as '11:00'.") from None


def airport_codes(connection, value: str) -> list[str]:
    """'JFK' or several codes 'JFK, LGA, EWR' -> checked, upper-case codes."""
    codes = [code.strip().upper() for code in value.split(",") if code.strip()]
    if not codes:
        raise ValueError("Give at least one airport code.")
    for code in codes:
        check_airport(connection, code)
    return codes


def route_trips(connection, origin: str, destination: str, day: date) -> list[list[dict]]:
    """Every direct or one-stop trip from origin to destination leaving on `day`."""
    rows = connection.execute(BOOKABLE, {
        "day": day, "next_day": day + timedelta(days=1),
        "origin": origin, "destination": destination,
    }).mappings()
    flights = {}  # (flight_number, date) -> one flight with its cabins
    for row in rows:
        flight = flights.setdefault((row["flight_number"], row["date"]), {
            "flight_number": row["flight_number"],
            "origin": row["origin"],
            "destination": row["destination"],
            "date": row["date"],
            "departs_at": row["departs_at"],
            "arrives_at": row["arrives_at"],
            "arrives_next_day": row["arrives_next_day"],
            "cabins": {},
        })
        flight["cabins"][row["cabin"]] = {"seats_left": row["available"], "price": row["price"]}

    trips = [
        [flight] for flight in flights.values()
        if flight["origin"] == origin and flight["destination"] == destination
        and flight["date"] == day
    ]
    for first in flights.values():
        if first["origin"] != origin or first["date"] != day or first["destination"] == destination:
            continue
        # if the first flight lands after midnight, the second one leaves the next day
        second_day = day + timedelta(days=1) if first["arrives_next_day"] else day
        for second in flights.values():
            if (second["origin"] == first["destination"] and second["destination"] == destination
                    and second["date"] == second_day and second["departs_at"] > first["arrives_at"]):
                trips.append([first, second])
    return trips


def search_flights(engine, user_id: str, origin: str, destination: str, date: str,
                   departs_after: str | None = None, departs_before: str | None = None) -> dict:
    """origin / destination: one airport code, or several separated by commas ('JFK, LGA, EWR').
    All trips between all of them are collected first, then code ranks them together, so the
    cheapest and fastest across several airports are worked out by code, not by SkyDesk.
    departs_after / departs_before (HH:MM, optional) keep only trips whose first flight
    leaves in that window, so "cheapest after 11am" is worked out by code too."""
    day = parse_date(date)
    earliest, latest = parse_clock(departs_after), parse_clock(departs_before)
    with engine.connect() as connection:
        origins = airport_codes(connection, origin)
        destinations = airport_codes(connection, destination)
        trips = [trip for start in origins for end in destinations if start != end
                 for trip in route_trips(connection, start, end, day)]
    trips = [trip for trip in trips
             if (earliest is None or trip[0]["departs_at"] >= earliest)
             and (latest is None or trip[0]["departs_at"] <= latest)]
    return plain(compare_trips([trip_summary(trip) for trip in trips]))


def trip_summary(trip: list[dict]) -> dict:
    """One way to get there: its flights, total travel time (stopover included) and, for every
    cabin that all its flights have, the total price and the seats left. Code does this math
    so SkyDesk never adds up prices or times in its head."""
    first, last = trip[0], trip[-1]
    leaves = datetime.combine(first["date"], first["departs_at"])
    lands = datetime.combine(last["date"], last["arrives_at"])
    if last["arrives_next_day"]:
        lands += timedelta(days=1)
    minutes = int((lands - leaves).total_seconds() // 60)
    cabins = {}
    for cabin in CABINS:
        if not all(cabin in flight["cabins"] for flight in trip):
            continue
        seats = min(flight["cabins"][cabin]["seats_left"] for flight in trip)
        if seats > 0:  # a cabin that's full on any flight of the trip can't be booked
            cabins[cabin] = {
                "total_price": sum(flight["cabins"][cabin]["price"] for flight in trip),
                "seats_left": seats,
            }
    return {
        "stops": len(trip) - 1,
        "departs_at": first["departs_at"],
        "arrives_at": last["arrives_at"],
        "arrives_next_day": lands.date() > first["date"],
        "travel_time": f"{minutes // 60}h {minutes % 60:02d}m",
        "travel_minutes": minutes,
        "cabins": cabins,
        "flights": [{key: flight[key] for key in ("flight_number", "origin", "destination",
                                                   "date", "departs_at", "arrives_at")}
                    for flight in trip],
    }


def compare_trips(trips: list[dict]) -> dict:
    """The options, fastest first, numbered, plus which one is cheapest in each cabin and which
    is fastest (ties: the earlier one in the list)."""
    trips.sort(key=lambda trip: (trip["travel_minutes"], trip["departs_at"]))
    for number, trip in enumerate(trips, start=1):
        trip["option"] = number
    cheapest = {}
    for cabin in CABINS:
        priced = [trip for trip in trips if cabin in trip["cabins"]]
        if priced:
            best = min(priced, key=lambda trip: trip["cabins"][cabin]["total_price"])
            cheapest[cabin] = best["option"]
    return {
        "options": trips,
        "fastest_option": trips[0]["option"] if trips else None,
        "cheapest_option_per_cabin": cheapest,
    }


def find_flight_dates(engine, user_id: str, origin: str, destination: str, from_date: str,
                      to_date: str | None = None) -> dict:
    """Which days in a range have bookable trips (direct or one stop), with the cheapest price
    per cabin on each day: for "what dates are available in June?". No to_date: 30 days.
    schedule_ends is the last day with any flights, so SkyDesk can say when the schedule stops."""
    start = max(parse_date(from_date), NOW.date())  # past days can't be booked
    end = parse_date(to_date) if to_date else start + timedelta(days=29)
    if end < start:
        raise ValueError("The end date is before the start date (or both are in the past).")
    if (end - start).days > 61:
        raise ValueError("Search at most two months at a time.")
    with engine.connect() as connection:
        schedule_ends = connection.execute(text("SELECT max(date) FROM flight_dates")).scalar()
    days = []
    day = start
    while day <= min(end, schedule_ends):
        found = search_flights(engine, user_id, origin, destination, day.isoformat())
        if found["options"]:
            by_number = {option["option"]: option for option in found["options"]}
            days.append({
                "date": day,
                "options": len(found["options"]),
                "cheapest_price_per_cabin": {
                    cabin: by_number[number]["cabins"][cabin]["total_price"]
                    for cabin, number in found["cheapest_option_per_cabin"].items()},
            })
        day += timedelta(days=1)
    return plain({"origin": origin.upper(), "destination": destination.upper(),
                  "searched": {"from": start, "to": end}, "dates_with_flights": days,
                  "schedule_ends": schedule_ends})


def get_flight_status(engine, user_id: str, flight_number: str, date: str) -> dict:
    with engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM flight_dates WHERE flight_number = :number AND date = :day"),
            {"number": flight_number.upper(), "day": parse_date(date)},
        ).scalar()
    if status is None:
        raise ValueError(f"Flight {flight_number} doesn't fly on {date}.")
    return {"flight_number": flight_number.upper(), "date": date, "status": status}


def add_numbers(engine, user_id: str, numbers: list[float]) -> dict:
    total = round(sum(Decimal(str(number)) for number in numbers), 2)
    return {"total": plain(total)}


# ---------- helpers for the write tools ----------

CABINS = ("basic_economy", "economy", "business")


@contextmanager
def transaction(engine, save: bool):
    """One database transaction: kept if save is True, rolled back (a preview) if not."""
    with engine.connect() as connection:
        trans = connection.begin()
        try:
            yield connection
        except Exception:
            trans.rollback()
            raise
        if save:
            trans.commit()
        else:
            trans.rollback()


def active_reservation(connection, user_id: str, reservation_id: str) -> tuple[dict, list[str]]:
    reservation, statuses = find_reservation(connection, user_id, reservation_id)
    if reservation["status"] == "cancelled":
        raise ValueError(f"Booking {reservation_id} is already cancelled.")
    return reservation, statuses


def membership_of(connection, user_id: str) -> str:
    return connection.execute(
        text("SELECT membership FROM users WHERE user_id = :uid"), {"uid": user_id}
    ).scalar_one()


def payment_method(connection, user_id: str, payment_id: str) -> dict:
    """One of this customer's payment methods, locked until the transaction ends."""
    row = connection.execute(
        text("SELECT payment_id, source, balance FROM payment_methods "
             "WHERE payment_id = :pid AND user_id = :uid FOR UPDATE"),
        {"pid": payment_id, "uid": user_id},
    ).mappings().first()
    if row is None:
        raise ValueError(f"Payment method {payment_id} not found.")
    return dict(row)


def add_payment(connection, reservation_id: str, payment_id: str, amount: int) -> None:
    """Append a payment (or a refund, if negative). Payments are never edited."""
    connection.execute(text("""
        INSERT INTO payments (reservation_id, position, payment_id, amount)
        SELECT :rid, COALESCE(MAX(position), 0) + 1, :pid, :amount
        FROM payments WHERE reservation_id = :rid
    """), {"rid": reservation_id, "pid": payment_id, "amount": amount})


def change_balance(connection, payment_id: str, change) -> None:
    """Add to (or take from) a gift card or certificate. Credit cards have no balance."""
    connection.execute(
        text("UPDATE payment_methods SET balance = balance + :change "
             "WHERE payment_id = :pid AND balance IS NOT NULL"),
        {"pid": payment_id, "change": change},
    )


def charge_for_change(connection, user_id: str, reservation_id: str, payment_id: str,
                      amount: int) -> None:
    """Pay for (amount > 0) or refund (amount < 0) a change: one gift card or credit card."""
    method = payment_method(connection, user_id, payment_id)
    if policy_checks_on() and method["source"] == "certificate":
        raise ValueError("A certificate can't pay for changes. Use a gift card or credit card.")
    if method["source"] != "credit_card" and amount > method["balance"]:
        raise ValueError(f"{method['source'].replace('_', ' ').capitalize()} {payment_id} "
                         f"has only ${plain(method['balance'])}.")
    if amount != 0:
        change_balance(connection, payment_id, -amount)
        add_payment(connection, reservation_id, payment_id, amount)


def flight_legs(connection, flights: list[dict]) -> list[tuple[str, str]]:
    """(origin, destination) of each flight, to check the route."""
    legs = []
    for flight in flights:
        leg = connection.execute(
            text("SELECT origin, destination FROM flights WHERE flight_number = :number"),
            {"number": flight["flight_number"]},
        ).first()
        if leg is None:
            raise ValueError(f"Flight {flight['flight_number']} doesn't exist.")
        legs.append(tuple(leg))
    return legs


def seat_price(connection, flight_number: str, day: date, cabin: str, passengers: int) -> int:
    """Today's price of one seat. Seats rows only exist for flights that can still be booked."""
    row = connection.execute(
        text("SELECT available, price FROM seats "
             "WHERE flight_number = :number AND date = :day AND cabin = :cabin"),
        {"number": flight_number, "day": day, "cabin": cabin},
    ).first()
    if row is None:
        raise ValueError(f"Flight {flight_number} on {day} can't be booked.")
    if row.available < passengers:
        raise ValueError(f"Only {row.available} {cabin} seats left on {flight_number} on {day}.")
    return row.price


def move_seats(connection, old: set, new: set, passengers: int) -> None:
    """Give back seats the booking no longer uses, take the ones it now needs.

    old/new are sets of (flight_number, date, cabin). Flights that already left have
    no seats row, so nothing happens for them.
    """
    for flight_number, day, cabin in old - new:
        connection.execute(text(
            "UPDATE seats SET available = available + :n "
            "WHERE flight_number = :number AND date = :day AND cabin = :cabin"
        ), {"n": passengers, "number": flight_number, "day": day, "cabin": cabin})
    for flight_number, day, cabin in new - old:
        connection.execute(text(
            "UPDATE seats SET available = available - :n "
            "WHERE flight_number = :number AND date = :day AND cabin = :cabin"
        ), {"n": passengers, "number": flight_number, "day": day, "cabin": cabin})


def check_passengers(passengers: list[dict]) -> list[dict]:
    if not 1 <= len(passengers) <= 5:
        raise ValueError("A booking has 1 to 5 passengers.")
    return [
        {"first_name": p["first_name"].strip(), "last_name": p["last_name"].strip(),
         "dob": parse_date(p["dob"])}
        for p in passengers
    ]


def new_id(connection, query: str, make) -> str:
    """A random ID that isn't used yet."""
    while True:
        candidate = make()
        if connection.execute(text(query), {"id": candidate}).first() is None:
            return candidate


def add_certificate(connection, user_id: str, amount: int) -> str:
    """Create a travel certificate for the customer. Also used by evals/official.py."""
    payment_id = new_id(
        connection, "SELECT 1 FROM payment_methods WHERE payment_id = :id",
        lambda: "certificate_" + "".join(secrets.choice(string.digits) for _ in range(7)),
    )
    connection.execute(text(
        "INSERT INTO payment_methods (payment_id, user_id, source, balance) "
        "VALUES (:pid, :uid, 'certificate', :amount)"
    ), {"pid": payment_id, "uid": user_id, "amount": amount})
    return payment_id


# ---------- the write tools ----------

def cancel_reservation(engine, user_id: str, reservation_id: str, reason: str,
                       save: bool = True) -> dict:
    with transaction(engine, save) as connection:
        reservation, statuses = active_reservation(connection, user_id, reservation_id)
        if policy_checks_on():
            check_cancel(reservation, statuses, reason)

        # Refund = a new negative row for every payment, to the same method. Balances don't
        # change now: the policy says refunds arrive "within 5 to 7 business days".
        refunds = [(p["payment_id"], -p["amount"]) for p in reservation["payments"]]
        for payment_id, amount in refunds:
            add_payment(connection, reservation_id, payment_id, amount)

        seats = {(f["flight_number"], f["date"], reservation["cabin"]) for f in reservation["flights"]}
        move_seats(connection, old=seats, new=set(), passengers=len(reservation["passengers"]))
        connection.execute(
            text("UPDATE reservations SET status = 'cancelled' WHERE reservation_id = :rid"),
            {"rid": reservation_id},
        )
    return plain({
        "reservation_id": reservation_id,
        "refund_total": -sum(amount for _, amount in refunds),
        "refunds": [{"payment_id": pid, "amount": -amount} for pid, amount in refunds],
    })


def change_passengers(engine, user_id: str, reservation_id: str, passengers: list[dict],
                      save: bool = True) -> dict:
    with transaction(engine, save) as connection:
        reservation, _ = active_reservation(connection, user_id, reservation_id)
        people = check_passengers(passengers)
        if policy_checks_on() and len(people) != len(reservation["passengers"]):
            raise ValueError(
                f"The number of passengers can't change: this booking has "
                f"{len(reservation['passengers'])}."
            )
        connection.execute(text("DELETE FROM passengers WHERE reservation_id = :rid"),
                           {"rid": reservation_id})
        for position, person in enumerate(people, start=1):
            connection.execute(text(
                "INSERT INTO passengers VALUES (:rid, :position, :first_name, :last_name, :dob)"
            ), {"rid": reservation_id, "position": position, **person})
    return plain({"reservation_id": reservation_id, "passengers": people})


def add_bags(engine, user_id: str, reservation_id: str, total_bags: int, payment_id: str,
             save: bool = True) -> dict:
    with transaction(engine, save) as connection:
        reservation, _ = active_reservation(connection, user_id, reservation_id)
        if total_bags < 0:
            raise ValueError("Bags can't be negative.")
        if policy_checks_on() and total_bags < reservation["total_bags"]:
            raise ValueError(
                f"Bags can only be added. This booking already has {reservation['total_bags']}."
            )
        should_pay = paid_bags(membership_of(connection, user_id), reservation["cabin"],
                               len(reservation["passengers"]), total_bags)
        extra_paid = max(0, should_pay - reservation["paid_bags"])
        fee = extra_paid * EXTRA_BAG_FEE
        charge_for_change(connection, user_id, reservation_id, payment_id, fee)
        connection.execute(text(
            # LEAST only matters with policy checks off, when bags can go down.
            "UPDATE reservations SET total_bags = :total, paid_bags = LEAST(paid_bags + :extra, :total) "
            "WHERE reservation_id = :rid"
        ), {"total": total_bags, "extra": extra_paid, "rid": reservation_id})
    return {"reservation_id": reservation_id, "total_bags": total_bags,
            "new_paid_bags": extra_paid, "fee": fee, "payment_id": payment_id}


def change_flights(engine, user_id: str, reservation_id: str, cabin: str, flights: list[dict],
                   payment_id: str, save: bool = True) -> dict:
    if cabin not in CABINS:
        raise ValueError(f"Unknown cabin {cabin}.")
    with transaction(engine, save) as connection:
        reservation, _ = active_reservation(connection, user_id, reservation_id)
        passengers = len(reservation["passengers"])
        old = {(f["flight_number"], f["date"]): f for f in reservation["flights"]}
        wanted = [(f["flight_number"].upper(), parse_date(f["date"])) for f in flights]

        flights_changed = wanted != list(old)
        cabin_changed = cabin != reservation["cabin"]
        if not flights_changed and not cabin_changed:
            # Not a policy rule: a "change" that changes nothing must not count as one
            # (e.g. to unlock a delay certificate, which needs a real change in the chat).
            raise ValueError("Nothing to change: these are the flights and cabin the booking "
                             "already has.")
        flown = [key for key, f in old.items() if f["status"] in TAKEN_OFF]
        legs = flight_legs(connection, [{"flight_number": n} for n, _ in wanted])
        old_legs = flight_legs(connection, [{"flight_number": n} for n, _ in old])
        old_trip = list(zip(old_legs, [day for _, day in old]))
        new_trip = list(zip(legs, [day for _, day in wanted]))
        if policy_checks_on():
            if flights_changed and reservation["cabin"] == "basic_economy":
                raise ValueError("Basic economy flights can't be changed. The cabin can be.")
            if cabin_changed and flown:
                raise ValueError("The cabin can't change: part of this trip was already flown.")
            if any(key not in wanted for key in flown):
                raise ValueError("A flight that already left can't be changed.")
            check_route(reservation["origin"], reservation["destination"],
                        reservation["trip_type"], legs)

        # Flights kept in the same cabin keep what was paid; everything else costs today's price.
        new_prices = []
        for key in wanted:
            if key in old and not cabin_changed:
                new_prices.append(old[key]["price"])
            else:
                new_prices.append(seat_price(connection, *key, cabin, passengers))
        difference = (sum(new_prices) - sum(f["price"] for f in old.values())) * passengers
        charge_for_change(connection, user_id, reservation_id, payment_id, difference)

        move_seats(connection,
                   old={(n, d, reservation["cabin"]) for n, d in old},
                   new={(n, d, cabin) for n, d in wanted}, passengers=passengers)
        connection.execute(text("DELETE FROM reservation_flights WHERE reservation_id = :rid"),
                           {"rid": reservation_id})
        for position, ((number, day), price) in enumerate(zip(wanted, new_prices), start=1):
            connection.execute(text(
                "INSERT INTO reservation_flights VALUES (:rid, :position, :number, :day, :price)"
            ), {"rid": reservation_id, "position": position, "number": number, "day": day,
                "price": price})
        connection.execute(text("UPDATE reservations SET cabin = :cabin WHERE reservation_id = :rid"),
                           {"cabin": cabin, "rid": reservation_id})
    return plain({
        "reservation_id": reservation_id, "cabin": cabin,
        "flights": [{"flight_number": n, "date": d, "price": p}
                    for (n, d), p in zip(wanted, new_prices)],
        "price_difference": difference, "payment_id": payment_id,
        "date_changes": date_moves(reservation["destination"], old_trip, new_trip),
    })


def book_flights(engine, user_id: str, origin: str, destination: str, trip_type: str,
                 cabin: str, flights: list[dict], passengers: list[dict],
                 payment_ids: list[str], total_bags: int, insurance: bool,
                 save: bool = True) -> dict:
    if cabin not in CABINS:
        raise ValueError(f"Unknown cabin {cabin}.")
    if trip_type not in ("one_way", "round_trip"):
        raise ValueError(f"Unknown trip type {trip_type}.")
    if total_bags < 0:
        raise ValueError("Bags can't be negative.")
    people = check_passengers(passengers)
    origin, destination = origin.upper(), destination.upper()
    wanted = [(f["flight_number"].upper(), parse_date(f["date"])) for f in flights]
    with transaction(engine, save) as connection:
        check_route(origin, destination, trip_type,
                    flight_legs(connection, [{"flight_number": n} for n, _ in wanted]))
        prices = [seat_price(connection, number, day, cabin, len(people)) for number, day in wanted]
        membership = membership_of(connection, user_id)
        bags_to_pay = paid_bags(membership, cabin, len(people), total_bags)
        total = (sum(prices) * len(people)
                 + (INSURANCE_FEE * len(people) if insurance else 0)
                 + bags_to_pay * EXTRA_BAG_FEE)
        methods = [payment_method(connection, user_id, pid) for pid in payment_ids]
        # A preview without a payment method still shows the price ("how much is it?");
        # booking for real always needs enough payment.
        payments = (split_payment(total, methods, limit_methods=policy_checks_on())
                    if methods or save else [])

        reservation_id = new_id(
            connection, "SELECT 1 FROM reservations WHERE reservation_id = :id",
            lambda: "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6)),
        )
        connection.execute(text("""
            INSERT INTO reservations VALUES (:rid, :uid, :origin, :destination, :trip_type,
                :cabin, :insurance, :total_bags, :paid_bags, 'active', :created_at)
        """), {"rid": reservation_id, "uid": user_id, "origin": origin,
               "destination": destination, "trip_type": trip_type, "cabin": cabin,
               "insurance": insurance, "total_bags": total_bags, "paid_bags": bags_to_pay,
               "created_at": NOW})
        for position, ((number, day), price) in enumerate(zip(wanted, prices), start=1):
            connection.execute(text(
                "INSERT INTO reservation_flights VALUES (:rid, :position, :number, :day, :price)"
            ), {"rid": reservation_id, "position": position, "number": number, "day": day,
                "price": price})
        for position, person in enumerate(people, start=1):
            connection.execute(text(
                "INSERT INTO passengers VALUES (:rid, :position, :first_name, :last_name, :dob)"
            ), {"rid": reservation_id, "position": position, **person})
        sources = {m["payment_id"]: m["source"] for m in methods}
        for payment_id, amount in payments:
            add_payment(connection, reservation_id, payment_id, amount)
            if sources[payment_id] == "certificate":  # what's left on a certificate is lost
                connection.execute(text("DELETE FROM payment_methods WHERE payment_id = :pid"),
                                   {"pid": payment_id})
            else:
                change_balance(connection, payment_id, -amount)
        move_seats(connection, old=set(), new={(n, d, cabin) for n, d in wanted},
                   passengers=len(people))
    return plain({
        "reservation_id": reservation_id, "total": total,
        "flights": [{"flight_number": n, "date": d, "price": p}
                    for (n, d), p in zip(wanted, prices)],
        "total_bags": total_bags, "free_bags": bag_allowance(membership, cabin, len(people)),
        "paid_bags": bags_to_pay, "insurance": insurance,
        "payments": [{"payment_id": pid, "amount": amount} for pid, amount in payments]
                    or "not chosen yet: ask the customer how they want to pay",
    })


def send_certificate(engine, user_id: str, reservation_id: str, problem: str,
                     save: bool = True) -> dict:
    with transaction(engine, save) as connection:
        reservation, statuses = find_reservation(connection, user_id, reservation_id)
        membership = membership_of(connection, user_id)
        if policy_checks_on() and not (membership in ("silver", "gold") or reservation["insurance"]
                                       or reservation["cabin"] == "business"):
            raise ValueError(
                "No compensation: only silver or gold members, insured bookings or business "
                "class can get a certificate."
            )
        passengers = len(reservation["passengers"])
        if problem == "cancelled":
            if policy_checks_on() and "cancelled" not in statuses:
                raise ValueError("No flight in this booking was cancelled.")
            amount = 100 * passengers
        elif problem == "delayed":
            if (policy_checks_on() and "delayed" not in statuses
                    and reservation["status"] != "cancelled"):
                raise ValueError("No flight in this booking is delayed.")
            amount = 50 * passengers
        else:
            raise ValueError(f"Unknown problem {problem}.")
        certificate_id = add_certificate(connection, user_id, amount)
    return {"certificate_id": certificate_id, "amount": amount, "reservation_id": reservation_id}
