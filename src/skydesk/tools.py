"""What SkyDesk sees of the tools: their schemas (TOOLS), and the handlers it can call.

make_tools(engine, user_id, confirmations) builds the handlers for ONE logged-in customer.
engine and user_id are locked in here, so SkyDesk only passes the other arguments and can
never choose whose data it sees.

The six write tools are wrapped in the confirmation guard (design doc 6.2): a change only
happens when SkyDesk makes the exact same call again in the turn right after the customer's
next message. Every other call returns a preview. The plain functions in bookings.py stay
guard-free, so tests and evals/official.py can call them directly.
"""
import json
from functools import partial

from skydesk import bookings

# ---------- the confirmation guard ----------


class Confirmations:
    """Remembers which changes were previewed, and in which turn.

    A turn = one customer message. start_turn() is called on every customer message.
    """

    def __init__(self):
        self.turn = 0
        self.pending = {}  # action -> turn it was previewed in

    def start_turn(self) -> None:
        self.turn += 1

    def is_confirmed(self, action: tuple) -> bool:
        # Previewed in the turn just before this one -> the customer has replied once since.
        if self.pending.get(action) == self.turn - 1:
            del self.pending[action]
            return True
        # Otherwise (new, same turn, or too old): note it down as previewed now.
        self.pending[action] = self.turn
        return False


WRITE_TOOLS = ("book_flights", "change_flights", "add_bags", "change_passengers",
               "cancel_reservation", "send_certificate")

# IDs that a preview makes up and then throws away. The real call creates different ones,
# so showing them would mislead the customer.
NOT_REAL_YET = {"book_flights": "reservation_id", "send_certificate": "certificate_id"}


def guarded(name: str, function, engine, user_id: str, confirmations: Confirmations):
    def handler(**arguments) -> dict:
        # 1. Always run the preview first: every rule check and every number, then roll back.
        #    If it isn't allowed this raises ValueError, and nothing is noted as pending.
        preview = function(engine, user_id, **arguments, save=False)

        # 2. Same tool + same arguments = same action. Any change means a new preview.
        action = (name, json.dumps(arguments, sort_keys=True))
        if not confirmations.is_confirmed(action):
            preview.pop(NOT_REAL_YET.get(name), None)
            return {"needs_confirmation": True, **preview}

        # 3. Confirmed: do it for real (the rules are checked again inside).
        return {"done": True, **function(engine, user_id, **arguments, save=True)}

    return handler


def transfer_to_human(summary: str) -> dict:
    return {"transferred": True, "summary": summary}


def make_tools(engine, user_id: str, confirmations: Confirmations) -> dict:
    handlers = {
        name: partial(getattr(bookings, name), engine, user_id)
        for name in ("get_my_profile", "get_reservation", "search_flights",
                     "get_flight_status", "add_numbers")
    }
    for name in WRITE_TOOLS:
        handlers[name] = guarded(name, getattr(bookings, name), engine, user_id, confirmations)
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
    " The first call only returns a preview with the cost or refund. Show it and ask the customer "
    "to confirm. Call again with the same arguments only after they say yes."
)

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
        "search_flights",
        "Find bookable direct and one-stop flights on a date, with seats and price per cabin.",
        {
            "origin": text("Airport code, such as 'JFK'."),
            "destination": text("Airport code, such as 'SEA'."),
            "date": text("YYYY-MM-DD."),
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
