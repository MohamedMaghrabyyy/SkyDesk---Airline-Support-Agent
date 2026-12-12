"""A scripted stand-in for the OpenAI model, for the browser tests (Phase 6 Step 4).

Turned on with SKYDESK_SCRIPTED_MODEL=on; api.py refuses to start with it when
SKYDESK_ENV=production. It speaks the Chat Completions format, so the real agent loop, the
real tools, the rules and the confirmation guard all run as usual: only the model's choices
are fixed. That makes the browser tests free and the same every time.

What it does with the customer's latest message (booking IDs are 6 capital letters/digits):
    "cancel ABC123"   -> cancel_reservation preview (reason change_of_plan) -> the Confirm card
    "bag ABC123"      -> add_bags preview, one more bag than now, first card in the profile
    "show ABC123"     -> get_reservation, then says what it found (or "not found")
    "my bookings"     -> get_my_profile, then lists the booking IDs
    "(Website: ..."   -> after the Confirm button: reports the results it was given
    anything else     -> asks how it can help
After a tool runs, it answers from the tool's result: a refusal is passed on in plain words.
"""
import json
import re
from types import SimpleNamespace

BOOKING = re.compile(r"\b[A-Z0-9]{6}\b")


def reply(content: str = None, calls: list = None):
    message = SimpleNamespace(content=content, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def answer(text: str):
    return reply(json.dumps({"analysis": "scripted", "answer": text}))


def call(name: str, arguments: dict, number: int = 1):
    return SimpleNamespace(id=f"call_{number}", type="function", function=SimpleNamespace(
        name=name, arguments=json.dumps(arguments)))


class ScriptedClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, messages: list[dict], **kwargs):
        last = messages[-1]
        if last["role"] == "tool":
            return self.after_tool(messages)
        text = last["content"]
        if text.startswith("(Website:"):
            results = json.loads(text.split("\n", 1)[1])
            failed = [r for r in results if "error" in r]
            if failed:
                return answer(f"That didn't go through: {failed[0]['error']}")
            done = ", ".join(f"{r['action']} {r.get('reservation_id', '')}".strip()
                             for r in results)
            return answer(f"Done: {done}.")
        booking = BOOKING.search(text)
        lowered = text.lower()
        if booking and "cancel" in lowered:
            return reply(calls=[call("cancel_reservation", {
                "reservation_id": booking.group(), "reason": "change_of_plan", "confirm": False})])
        if booking and "bag" in lowered:
            return reply(calls=[call("get_reservation", {"reservation_id": booking.group()}),
                                call("get_my_profile", {}, 2)])
        if booking:
            return reply(calls=[call("get_reservation", {"reservation_id": booking.group()})])
        if "booking" in lowered:
            return reply(calls=[call("get_my_profile", {})])
        return answer("How can I help with your flights today?")

    def after_tool(self, messages: list[dict]):
        """Answer from the results of the latest round of tool calls."""
        results = {}
        for message in reversed(messages):
            if message["role"] != "tool":
                break
            results[message["tool_call_id"]] = json.loads(message["content"])
        asked = next(m for m in reversed(messages) if m["role"] == "assistant")
        names = {c["id"]: c["function"]["name"] for c in asked["tool_calls"]}
        by_name = {names[call_id]: result for call_id, result in results.items()}
        refused = next((r["error"] for r in by_name.values() if "error" in r), None)
        if refused:
            return answer(f"Sorry, I can't do that: {refused}")
        if "cancel_reservation" in by_name:
            preview = by_name["cancel_reservation"]
            return answer(f"I can cancel {preview['reservation_id']} for a refund of "
                          f"${preview['refund_total']}. Press Confirm if that's right.")
        if "add_bags" in by_name:
            preview = by_name["add_bags"]
            return answer(f"I can make it {preview['total_bags']} checked bags on "
                          f"{preview['reservation_id']}. Press Confirm if that's right.")
        if "get_my_profile" in by_name and "get_reservation" in by_name:  # "bag ABC123"
            booking = by_name["get_reservation"]
            card = next(m["payment_id"] for m in by_name["get_my_profile"]["payment_methods"]
                        if m["source"] == "credit_card")
            return reply(calls=[call("add_bags", {
                "reservation_id": booking["reservation_id"],
                "total_bags": booking["total_bags"] + 1, "payment_id": card, "confirm": False},
                3)])
        if "get_reservation" in by_name:
            booking = by_name["get_reservation"]
            return answer(f"Booking {booking['reservation_id']}: {booking['origin_city']} to "
                          f"{booking['destination_city']}, {booking['status']}.")
        profile = by_name["get_my_profile"]
        return answer("Your bookings: " + ", ".join(profile["reservation_ids"]) + ".")
