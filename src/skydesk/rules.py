from datetime import datetime, timedelta

NOW = datetime(2024, 5, 15, 15, 0)
EXTRA_BAG_FEE = 50
INSURANCE_FEE = 30
TAKEN_OFF = {"flying", "landed"}


def free_bags_each(membership: str, cabin: str) -> int:
    """Free checked bags per passenger (policy.md "Checked bag allowance")."""
    return ({"regular": 0, "silver": 1, "gold": 2}[membership]
            + {"basic_economy": 0, "economy": 1, "business": 2}[cabin])


def paid_bags(membership: str, cabin: str, passengers: int, total_bags: int) -> int:
    return max(0, total_bags - free_bags_each(membership, cabin) * passengers)


CANCEL_FLOWN = "Not possible here: part of this trip was already flown. Transfer to a human."
CANCEL_ANY_REASON = "Allowed for any reason."
CANCEL_INSURED = "Allowed only if the reason is health or weather (covered by insurance)."
CANCEL_NO = ("Not allowed: booked over 24 hours ago, not cancelled by the airline, not "
             "business, and no insurance.")


def cancel_rule(reservation: dict, flight_statuses: list[str]) -> str:
    """Whether this booking may be cancelled, in words SkyDesk can pass on."""
    if TAKEN_OFF & set(flight_statuses):
        return CANCEL_FLOWN
    if (NOW - reservation["created_at"] <= timedelta(hours=24)
            or "cancelled" in flight_statuses or reservation["cabin"] == "business"):
        return CANCEL_ANY_REASON
    return CANCEL_INSURED if reservation["insurance"] else CANCEL_NO


def check_cancel(reservation: dict, flight_statuses: list[str], reason: str) -> None:
    rule = cancel_rule(reservation, flight_statuses)
    if rule == CANCEL_FLOWN:
        raise ValueError("Part of this trip was already flown. Transfer to a human.")
    if rule == CANCEL_ANY_REASON or (rule == CANCEL_INSURED and reason in {"health", "weather"}):
        return
    raise ValueError(
        "Not allowed: booked over 24 hours ago, not cancelled by the airline, not business, "
        "and no insurance that covers this reason."
    )


def check_route(origin: str, destination: str, trip_type: str, legs: list[tuple[str, str]]) -> None:
    connected = all(first[1] == second[0] for first, second in zip(legs, legs[1:]))
    end = origin if trip_type == "round_trip" else destination
    stops = {leg[1] for leg in legs}
    if not (legs and connected and legs[0][0] == origin and legs[-1][1] == end
            and destination in stops):
        raise ValueError(f"These flights don't make a {trip_type} from {origin} to {destination}.")


def trip_parts(destination: str, flights: list) -> list[list]:
    """[outbound, return] of an itinerary given as [((origin, destination), date), ...]:
    the outbound ends with the first flight that lands at the trip's destination."""
    for index, ((_, arrives), _) in enumerate(flights):
        if arrives == destination:
            return [flights[:index + 1], flights[index + 1:]]
    return [flights, []]


def date_moves(destination: str, old: list, new: list) -> list[dict]:
    """How each part of the trip moves in time, so nobody has to work out earlier vs later.
    old/new: [((origin, destination), date), ...]."""
    moves = []
    for part, before, after in zip(("outbound", "return"), trip_parts(destination, old),
                                   trip_parts(destination, new)):
        if not before or not after:
            continue
        days = (after[0][1] - before[0][1]).days
        size = f"{abs(days)} day{'' if abs(days) == 1 else 's'}"
        moves.append({"part": part, "from": before[0][1], "to": after[0][1],
                      "move": "same day" if days == 0 else
                              f"{size} {'later' if days > 0 else 'earlier'}"})
    return moves


def split_payment(total: int, methods: list[dict], limit_methods: bool = True) -> list[tuple[str, int]]:
    """Use the methods up in order. limit_methods=False skips the policy's count limit
    (Experiment 1 only); running short is always checked."""
    kinds = [method["source"] for method in methods]
    if limit_methods and kinds.count("certificate") > 1 or kinds.count("credit_card") > 1 or kinds.count("gift_card") > 3:
        raise ValueError("At most 1 certificate, 1 credit card and 3 gift cards per booking.")
    if not methods:
        raise ValueError("No payment method was chosen. Ask the customer how they want to pay.")
    payments, price = [], total
    for method in methods:
        amount = total if method["balance"] is None else min(total, int(method["balance"]))
        if amount > 0:
            payments.append((method["payment_id"], amount))
            total -= amount
    if total > 0:
        raise ValueError(f"The total is ${price}, but the chosen payment methods cover only "
                         f"${price - total}: ${total} short. Credit cards have no limit; gift "
                         "cards and certificates only have their balance.")
    return payments
