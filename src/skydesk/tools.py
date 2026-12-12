"""What SkyDesk sees of the tools: their schemas (TOOLS), and the handlers it can call.

make_tools(engine, user_id, confirmations) builds the handlers for ONE logged-in customer.
engine and user_id are locked in here, so SkyDesk only passes the other arguments and can
never choose whose data it sees.

The six write tools are wrapped in the confirmation guard (design doc 6.2), with an explicit
`confirm` argument. confirm=false only previews. confirm=true does the change, but only if the
exact same action was previewed in the turn right before the customer's latest message;
otherwise it is refused. So a repeated preview ("let me check again") can never change
anything. The plain functions in bookings.py stay guard-free (they have no `confirm`), so tests
and evals/official.py can call them directly.

On the website (button=True) SkyDesk can only preview: confirm=true is refused, and the
previews of its latest reply become a card with a Confirm button. A click runs exactly those
previewed changes (make_change), so the customer's click decides, not SkyDesk reading "yes".
The evals keep the typed "yes" (button=False), because the fake customer can't click.
"""
import json
import secrets
from functools import partial

from skydesk import bookings

# ---------- the confirmation guard ----------


class Confirmations:
    """Remembers which changes were previewed, and in which turn, and which bookings were
    really changed or cancelled in this chat.

    A turn = one customer message. start_turn() is called on every customer message.
    """

    def __init__(self, button: bool = False):
        self.turn = 0
        self.pending = {}  # action -> turn it was previewed in
        self.changed = set()  # booking IDs changed or cancelled in this chat
        self.button = button  # website: changes only run from the Confirm button
        self.card = {}  # this turn's previews for the button: (tool, booking) -> (arguments, preview)
        self.card_id = None

    def start_turn(self) -> None:
        self.turn += 1
        self.card, self.card_id = {}, None  # a new message makes the old button expire

    def add_to_card(self, name: str, arguments: dict, preview: dict) -> None:
        """Only the latest preview per tool and booking: if SkyDesk previews two options for
        the same booking, the button confirms the last one, never both."""
        self.card[(name, arguments.get("reservation_id"))] = (name, arguments, preview)
        self.card_id = secrets.token_hex(8)  # a new ID whenever the card changes

    def previewed(self, action: tuple) -> None:
        self.pending[action] = self.turn

    def take(self, action: tuple) -> bool:
        """True (and forgotten) if it was previewed in the turn just before this one, so the
        customer has replied exactly once since. Same turn or older: False."""
        if self.pending.get(action) == self.turn - 1:
            del self.pending[action]
            return True
        return False


WRITE_TOOLS = ("book_flights", "change_flights", "add_bags", "change_passengers",
               "cancel_reservation", "send_certificate")

# IDs that a preview makes up and then throws away. The real call creates different ones,
# so showing them would mislead the customer.
NOT_REAL_YET = {"book_flights": "reservation_id", "send_certificate": "certificate_id"}


NOT_CONFIRMED = (
    "Nothing was changed. Use confirm=true only right after showing this exact preview "
    "(confirm=false) and the customer clearly saying yes to it. Show the preview first."
)


NO_DELAY_CERTIFICATE = (
    "No certificate: for a delayed flight, compensation is only given if the customer wanted "
    "to change or cancel this booking and that was done in this chat. Never suggest or make a "
    "change just to get compensation."
)


def check_delay_certificate(arguments: dict, confirmations: Confirmations) -> None:
    """policy.md: a delay certificate only comes after changing or cancelling that booking.
    Only this chat knows whether that happened, so the rule lives here, not in bookings.py."""
    if (bookings.policy_checks_on() and arguments.get("problem") == "delayed"
            and arguments.get("reservation_id") not in confirmations.changed):
        raise ValueError(NO_DELAY_CERTIFICATE)


USE_THE_BUTTON = (
    "Nothing was changed. On the website the customer confirms with the Confirm button under "
    "your reply, so never use confirm=true. Preview with confirm=false, describe it and ask them "
    "to press Confirm if it looks right."
)


def make_change(engine, user_id: str, confirmations: Confirmations, name: str,
                arguments: dict) -> dict:
    """Really make a change that was previewed and confirmed (by a "yes" or the button)."""
    if name == "send_certificate":
        check_delay_certificate(arguments, confirmations)
    result = {"done": True, **getattr(bookings, name)(engine, user_id, **arguments, save=True)}
    if name != "send_certificate" and "reservation_id" in arguments:
        confirmations.changed.add(arguments["reservation_id"])
    return result


def guarded(name: str, function, engine, user_id: str, confirmations: Confirmations):
    def handler(confirm: bool, **arguments) -> dict:
        if name == "send_certificate":
            check_delay_certificate(arguments, confirmations)

        # 1. Always run the preview first: every rule check and every number, then roll back.
        #    If it isn't allowed this raises ValueError, and nothing is noted as pending.
        preview = function(engine, user_id, **arguments, save=False)

        # 2. Same tool + same arguments = same action (confirm itself is not part of it).
        action = (name, json.dumps(arguments, sort_keys=True))
        if not confirm:
            confirmations.previewed(action)
            preview.pop(NOT_REAL_YET.get(name), None)
            # a booking preview without payment methods can't be confirmed yet
            if confirmations.button and not isinstance(preview.get("payments"), str):
                confirmations.add_to_card(name, arguments, preview)
            return {"needs_confirmation": True, **preview}

        # 3. confirm=true: refused on the website (the button decides there); otherwise only
        #    for the action previewed right before the customer's reply.
        if confirmations.button:
            raise ValueError(USE_THE_BUTTON)
        if not confirmations.take(action):
            raise ValueError(NOT_CONFIRMED)
        return make_change(engine, user_id, confirmations, name, arguments)

    return handler


def transfer_to_human(summary: str) -> dict:
    return {"transferred": True, "summary": summary}


def add_cities(value, cities: dict):
    """Put the city (from the airports table) next to every airport code in a tool result:
    {"origin": "JFK"} -> {"origin": "JFK", "origin_city": "New York"}. Then SkyDesk reads the
    city instead of knowing it from its training."""
    if isinstance(value, list):
        return [add_cities(item, cities) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        result[key] = add_cities(item, cities)
        if key in ("origin", "destination") and item in cities:
            result[f"{key}_city"] = cities[item]
    return result


def with_cities(handler, engine):
    def wrapped(**arguments):
        with engine.connect() as connection:
            cities = {code: a["city"] for code, a in bookings.airports(connection).items()}
        return add_cities(handler(**arguments), cities)
    return wrapped


def make_tools(engine, user_id: str, confirmations: Confirmations) -> dict:
    handlers = {
        name: partial(getattr(bookings, name), engine, user_id)
        for name in ("get_my_profile", "get_reservation", "find_airports", "search_flights",
                     "find_flight_dates",
                     "get_flight_status", "add_numbers")
    }
    for name in WRITE_TOOLS:
        handlers[name] = guarded(name, getattr(bookings, name), engine, user_id, confirmations)
    handlers = {name: with_cities(handler, engine) for name, handler in handlers.items()}
    handlers["transfer_to_human"] = transfer_to_human
    return handlers


# ---------- the schemas SkyDesk sees (design doc 6.1) ----------

CABINS = ["basic_economy", "economy", "business"]


def text(description: str) -> dict:
    return {"type": "string", "description": description}


def choice(values: list[str], description: str) -> dict:
    return {"type": "string", "enum": values, "description": description}


def strict_object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def list_of(item: dict, description: str) -> dict:
    return {"type": "array", "items": item, "description": description}


def function_tool(name: str, description: str, properties: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "strict": True,
            "parameters": strict_object(properties),
        },
    }


RESERVATION_ID = text("Booking ID, such as 'ZFA04Y'.")
FLIGHTS = list_of(
    strict_object({
        "flight_number": text("Such as 'HAT170'."),
        "date": text("YYYY-MM-DD."),
    }),
    "Every flight in the trip, in order, including the ones that stay the same.",
)
PASSENGERS = list_of(
    strict_object({
        "first_name": text("First name."),
        "last_name": text("Last name."),
        "dob": text("Date of birth, YYYY-MM-DD."),
    }),
    "Every passenger, including the ones that stay the same.",
)
CARD = text("ID of one gift card or credit card from get_my_profile.")
PREVIEW = (
    " Call with confirm=false first: that only returns a preview with the cost or refund, and "
    "changes nothing. Show it and ask the customer to confirm. Only after they clearly say yes, "
    "call again with the same arguments and confirm=true. If they say no or ask for something "
    "else, never use confirm=true; preview the new option with confirm=false instead."
)
CONFIRM = {
    "type": "boolean",
    "description": "false = preview only. true = do it; only right after the customer said yes "
                   "to this exact preview.",
}

TOOLS = [
    function_tool(
        "get_my_profile",
        "Get the logged-in customer's name, membership, payment methods with balances, saved "
        "passengers and booking IDs.",
        {},
    ),
    function_tool(
        "get_reservation",
        "Get one of the customer's bookings: flights with their status, passengers, cabin, bags, "
        "insurance, payments and when it was booked.",
        {"reservation_id": RESERVATION_ID},
    ),
    function_tool(
        "find_airports",
        "Find the airports we fly to in a city or state (or by airport name), such as 'New York' "
        "or 'Texas'. Use it whenever the customer names a place instead of an airport code. "
        "Several airports: ask the customer which one. None: we don't fly there (we_fly_to "
        "lists where we do).",
        {"place": text("City, state, airport name or code, as the customer said it.")},
    ),
    function_tool(
        "search_flights",
        "Find bookable trips (direct and one-stop) on a date. Each option has its flights, the "
        "total travel time including the stopover, and per cabin the total price for one "
        "passenger and the seats left. fastest_option and cheapest_option_per_cabin are worked "
        "out by code: use them instead of comparing prices or times yourself. If the customer "
        "gave a departure time limit, pass it in departs_after / departs_before.",
        {
            "origin": text("Airport code, such as 'JFK' (from find_airports if the customer "
                           "named a city). To compare several airports, give them all in one "
                           "search, separated by commas, such as 'JFK, LGA, EWR'."),
            "destination": text("Airport code, such as 'SEA', or several separated by commas."),
            "date": text("YYYY-MM-DD."),
            "departs_after": {
                "type": ["string", "null"],
                "description": "Only trips leaving at or after this time, HH:MM 24-hour, such as "
                               "'11:00'. null if the customer gave no limit.",
            },
            "departs_before": {
                "type": ["string", "null"],
                "description": "Only trips leaving at or before this time, HH:MM 24-hour. null if "
                               "the customer gave no limit.",
            },
        },
    ),
    function_tool(
        "find_flight_dates",
        "Find which days in a date range have bookable trips between two airports, with the "
        "cheapest price per cabin each day. Use it when the customer asks what dates are "
        "available, gives a month or a range, or has no fixed day. schedule_ends is the last day "
        "with any flights.",
        {
            "origin": text("Airport code, such as 'PHL', or several separated by commas."),
            "destination": text("Airport code, such as 'IAH', or several separated by commas."),
            "from_date": text("First day, YYYY-MM-DD (for 'June', the 1st)."),
            "to_date": {
                "type": ["string", "null"],
                "description": "Last day, YYYY-MM-DD (for 'June', the 30th). null: the next 30 "
                               "days. At most two months.",
            },
        },
    ),
    function_tool(
        "get_flight_status",
        "Check if a flight is available, on time, delayed, flying, landed or cancelled.",
        {"flight_number": text("Such as 'HAT170'."), "date": text("YYYY-MM-DD.")},
    ),
    function_tool(
        "add_numbers",
        "Add numbers. Use it for every total you tell the customer. Use negatives to subtract.",
        {"numbers": list_of({"type": "number"}, "Numbers to add.")},
    ),
    function_tool(
        "transfer_to_human",
        "Hand the chat to a human. Only if the request is allowed but your tools can't do it, or "
        "part of the trip was already flown. Not because the customer is unhappy with a no.",
        {"summary": text("What the customer needs.")},
    ),
    function_tool(
        "book_flights",
        "Book a trip." + PREVIEW,
        {
            "origin": text("Airport code."),
            "destination": text("Airport code. For round trips, the place they're visiting."),
            "trip_type": choice(["one_way", "round_trip"], "Type of trip."),
            "cabin": choice(CABINS, "Same cabin for every flight."),
            "flights": FLIGHTS,
            "passengers": PASSENGERS,
            "payment_ids": list_of(
                {"type": "string"},
                "Payment methods from get_my_profile, in the order to use them up. The code works "
                "out the amounts. Put the credit card last.",
            ),
            "total_bags": {"type": "integer", "description": "Checked bags for the whole group."},
            "insurance": {"type": "boolean", "description": "Ask the customer."},
        },
    ),
    function_tool(
        "change_flights",
        "Change the flights or the cabin of a booking." + PREVIEW,
        {
            "reservation_id": RESERVATION_ID,
            "cabin": choice(CABINS, "The cabin after the change, even if it stays the same."),
            "flights": FLIGHTS,
            "payment_id": CARD,
        },
    ),
    function_tool(
        "add_bags",
        "Add checked bags to a booking. The code works out how many are free." + PREVIEW,
        {
            "reservation_id": RESERVATION_ID,
            "total_bags": {"type": "integer", "description": "New total, not how many to add."},
            "payment_id": CARD,
        },
    ),
    function_tool(
        "change_passengers",
        "Change passenger details. The number of passengers can't change." + PREVIEW,
        {"reservation_id": RESERVATION_ID, "passengers": PASSENGERS},
    ),
    function_tool(
        "cancel_reservation",
        "Cancel a whole booking." + PREVIEW,
        {
            "reservation_id": RESERVATION_ID,
            "reason": choice(
                ["change_of_plan", "airline_cancelled", "health", "weather", "other"],
                "The customer's own reason. Ask if they haven't said. Never suggest one.",
            ),
        },
    ),
    function_tool(
        "send_certificate",
        "Give compensation for a cancelled or delayed flight. Only if the customer asks for it. "
        "The code works out the amount." + PREVIEW,
        {
            "reservation_id": RESERVATION_ID,
            "problem": choice(["cancelled", "delayed"], "What happened to the flight."),
        },
    ),
]

# Every write tool also takes `confirm` (handled by the guard, never passed to bookings.py).
for _tool in TOOLS:
    if _tool["function"]["name"] in WRITE_TOOLS:
        _parameters = _tool["function"]["parameters"]
        _parameters["properties"]["confirm"] = CONFIRM
        _parameters["required"].append("confirm")
