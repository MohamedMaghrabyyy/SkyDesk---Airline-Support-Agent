"""The Confirm card on the website: what a previewed change will do, written by code.

The card shows the preview's own numbers (not SkyDesk's description of them), so what the
customer confirms is exactly what will run. Example for a cancellation:
    {"title": "Cancel booking FDZ0T5",
     "lines": ["Refund: $3,778 to Visa ending in 1907", "Refunds arrive in 5 to 7 business days."]}
"""
from datetime import date

from skydesk import bookings


def money(amount) -> str:
    return f"${amount:,.0f}" if float(amount).is_integer() else f"${amount:,.2f}"


def day(text: str) -> str:
    when = date.fromisoformat(text)
    return f"{when:%B} {when.day}"


def payment_names(engine, user_id: str) -> dict:
    """payment_id -> 'Visa ending in 1907', 'Gift card', 'Travel certificate'."""
    names = {}
    for method in bookings.get_my_profile(engine, user_id)["payment_methods"]:
        if method["source"] == "credit_card":
            brand = (method["brand"] or "card").title()
            names[method["payment_id"]] = f"{brand} ending in {method['last_four']}"
        else:
            names[method["payment_id"]] = method["source"].replace("_", " ").capitalize()
    return names


def describe(engine, user_id: str, name: str, arguments: dict, preview: dict) -> dict:
    with engine.connect() as connection:
        cities = {code: a["city"] for code, a in bookings.airports(connection).items()}
    paid_with = payment_names(engine, user_id)
    pay = lambda payment_id: paid_with.get(payment_id, payment_id)  # noqa: E731
    flights = lambda trip: [f"Flight {f['flight_number']}, {day(f['date'])}"  # noqa: E731
                            for f in trip]
    cabin = lambda value: value.replace("_", " ")  # noqa: E731
    booking = arguments.get("reservation_id")

    if name == "book_flights":
        trip = "round trip" if arguments["trip_type"] == "round_trip" else "one way"
        route = (f"{cities.get(arguments['origin'], arguments['origin'])} to "
                 f"{cities.get(arguments['destination'], arguments['destination'])}")
        people = ", ".join(f"{p['first_name']} {p['last_name']}" for p in arguments["passengers"])
        return {"title": f"Book {route}, {cabin(arguments['cabin'])}, {trip}",
                "lines": [*flights(preview["flights"]), f"Passengers: {people}",
                          f"Checked bags: {preview['total_bags']} ({preview['paid_bags']} paid)",
                          f"Insurance: {'yes' if preview['insurance'] else 'no'}",
                          f"Total: {money(preview['total'])}",
                          *[f"Paid with {pay(p['payment_id'])}: {money(p['amount'])}"
                            for p in preview["payments"]]]}
    if name == "change_flights":
        difference = preview["price_difference"]
        cost = ("No price difference" if not difference else
                f"You pay {money(difference)} with {pay(preview['payment_id'])}" if difference > 0
                else f"Refund: {money(-difference)} to {pay(preview['payment_id'])}")
        return {"title": f"Change booking {booking} ({cabin(preview['cabin'])})",
                "lines": [*flights(preview["flights"]), cost]}
    if name == "add_bags":
        fee = (f"Fee: {money(preview['fee'])} with {pay(preview['payment_id'])}"
               if preview["fee"] else "No fee")
        return {"title": f"Checked bags on booking {booking}",
                "lines": [f"Checked bags in total: {preview['total_bags']}", fee]}
    if name == "change_passengers":
        return {"title": f"Change passengers on booking {booking}",
                "lines": [f"{p['first_name']} {p['last_name']}, born {day(p['dob'])}, "
                          f"{p['dob'][:4]}" for p in arguments["passengers"]]}
    if name == "cancel_reservation":
        return {"title": f"Cancel booking {booking}",
                "lines": [*[f"Refund: {money(r['amount'])} to {pay(r['payment_id'])}"
                            for r in preview["refunds"]],
                          "Refunds arrive in 5 to 7 business days."]}
    if name == "send_certificate":
        return {"title": f"Travel certificate for booking {booking}",
                "lines": [f"Amount: {money(preview['amount'])}"]}
    raise ValueError(f"No card for {name}")
