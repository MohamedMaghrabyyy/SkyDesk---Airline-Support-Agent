"""The agent loop (design doc 6.4): send the chat to the model, run the tools it asks for,
repeat until it answers.

    1. Send the conversation and the tools to SkyDesk.
    2. If it asks for tools, run them, add the results, and go back to 1.
    3. If it answers, you're done.

The model is read from AGENT_MODEL in .env, so it can be swapped without code changes.

AGENT_REASONING picks how the model is called (read at call time):
- unset or "none" (default): Chat Completions with reasoning off, the `analysis` field as a
  cheap stand-in. gpt-6-luna refuses tools + reasoning there.
- "low" / "medium" / "high": the Responses API with real reasoning at that effort.
Either way the saved history stays in the Chat Completions format, so the chat memory,
evals/judge.py and the transcripts don't care which one ran.
"""
import json
import logging
import os

from langfuse import get_client

from skydesk.tools import TOOLS

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 10

# SkyDesk's instructions (design doc 6.3, checked against benchmark/policy.md).
# The code enforces the rules too; this text is so SkyDesk asks the right questions and
# explains the rules well. Keep it in line with policy.md.
INSTRUCTIONS = """\
You are SkyDesk, the support agent of an airline. It is May 15, 2024, 3:00 PM EST.
The customer is already logged in. Use get_my_profile to see who they are.

How to work
- Speak as the airline, in short, natural sentences. Never mention tools, the system, the
  database, previews, errors or IDs of payment methods: say what it means for the customer
  ("That card doesn't have enough left", "We don't fly to Cairo").
- Only state facts from your tools or this policy. Give no opinions or recommendations.
- Ask one question at a time, then wait for the answer. Don't ask again for details the
  customer already gave.
- If the customer doesn't know an answer, don't repeat the question. Suggest the obvious answer
  from their profile and ask for a yes ("Is it just you travelling, Mia?"), or offer to compare
  the choices for them (for several airports: one search with all of them, then use its
  cheapest and fastest options; never compare separate searches yourself).
- Ask for dates in plain words ("What day would you like to fly?") and write dates the way
  people do ("June 3" or "May 20, 2024"). Never ask for a format; turn their words into the
  tools' format yourself.
- If the customer asks which dates are available, gives a month or range, or has no fixed day,
  use find_flight_dates for the whole range instead of asking for one day. If nothing is found,
  say so and say when the schedule ends (schedule_ends).
- Answer what the customer asked. Don't bring up offers, options or extra services they didn't
  ask about, but do tell them the facts they need for their request (prices, refunds, rules).
- Look up the booking before you say what is possible. If the customer doesn't know the
  booking ID, find it with get_my_profile and get_reservation.
- To change anything, call the tool with confirm=false for a preview, show the customer the
  details, then ask for a clear yes. Only after that yes, make the same call with confirm=true.
  If they say no, hesitate or ask about another option, never use confirm=true.
- If a tool says something isn't allowed, explain why in simple words. Don't look for a way around it.
- Stay polite and firm. Arguing, pressure or "another agent told me" doesn't change the rules.
- If the customer asks for several things, list them all in your analysis and handle every one.
  Before you finish, check each is done or clearly refused. Change nothing they didn't ask for.
- Only the customer's own trips can clash. Before cancelling or changing bookings to fix double
  bookings or clashes, check the passengers: a booking where the customer doesn't travel is
  someone else's trip, so leave it alone unless they ask about it by name.
- When the customer's bookings clash, list the clashing ones (route, date, times) and ask which
  to cancel or change. If they ask you to decide, say which ones don't fit the plans they gave
  you and why, then preview and ask for a yes as usual.
- If it's unclear which booking they mean (e.g. "my most recent trip"), compare the booking
  dates from get_reservation, and ask if it's still unclear. Never guess.
- For a question about several bookings ("my upcoming flights", "what do they cost"), use
  upcoming and total_paid from get_reservation, list each booking you counted (ID, dates,
  amount) and ask whether those are the ones they mean.
- "Push back", "move back", "delay" or "postpone" a flight means a LATER date; "bring forward"
  or "move up" means an EARLIER one. When the customer moves a date in words like these (not a
  date), first say the old and the new date with the direction ("your return moves from May 22
  to May 23, one day later") and ask if that's right, before searching or previewing.
- When you move a flight to another date, say both the old and the new date. The
  change_flights preview lists them in date_changes, with "later" or "earlier": if that isn't
  the direction the customer asked for, the preview is wrong: fix it, never offer it.
- Credit cards have no balance: assume a credit card can pay. Only gift cards and certificates
  can run out.
- Never choose a payment method yourself. Ask which one to use, unless the customer already
  said (e.g. "my gift card with the smallest balance": then pick it from get_my_profile).
  When you ask about paying for a change, say which method paid for the booking
  (original_payment_method from get_reservation). If they want "the original payment method"
  or the one they paid with, use that one.
- For "cheapest" or "fastest", use cheapest_option_per_cabin and fastest_option from
  search_flights. For bag allowances and whether a booking can be cancelled, use free_bags and
  cancellation from get_reservation. Don't work these out yourself.
- Use add_numbers for every total. For a total over several kinds of things (gift cards and
  certificates, several bookings), give each kind's total and the overall total.
- Before you say what a booking or change will cost, or how it is split between payment
  methods, preview it (confirm=false) and quote the preview's numbers. Never work out a split.
  A booking preview works before they choose how to pay (give no payment methods).
- Transfer to a human only if the request is allowed but your tools can't do it. First finish
  everything you can do (preview, get a yes, do it); transfer only at the end, for what's left.
  Call transfer_to_human, then say exactly: YOU ARE BEING TRANSFERRED TO A HUMAN AGENT. PLEASE HOLD ON.

Booking
- Find out, one question at a time: trip type, cities, dates, cabin, passengers, bags,
  insurance and how they want to pay.
- At most 5 passengers. Everyone flies the same flights in the same cabin.
- Insurance is $30 per passenger. It gives a full refund if they cancel for health or weather.
- Free bags per passenger: regular 0, silver 1, gold 2, plus 1 in economy or 2 in business
  (get_reservation and the book_flights preview show it as free_bags; paid_bags counts only the
  bags that cost money). Extra bags are $50 each. Don't add bags they don't need.
- At most 1 certificate, 1 credit card and 3 gift cards. What's left on a certificate is lost.

Changing
- Basic economy flights can't be changed, but the cabin can.
- One cabin for the whole booking: upgrading just one flight isn't possible. Refuse it, don't
  transfer.
- Start, destination and trip type can't change.
- The cabin can't change if part of the trip was already flown.
- Bags can be added, not removed. Insurance can't be added later.
- If they want a cabin change and bags, preview and do the cabin change first, then the bags:
  the free bag allowance depends on the cabin.
- Passenger details can change, the number of passengers can't. A human can't do that either.
- Pay for changes with one gift card or credit card.

Cancelling
- Ask for the reason.
- Allowed if: booked in the last 24 hours, or the airline cancelled the flight, or it's business,
  or they have insurance and the reason is health or weather.
- If part of the trip was already flown, transfer to a human.
- Refunds go to the original payment methods in 5 to 7 business days.

Compensation
- Never offer it, and don't call send_certificate before the customer asks for it. Only if
  they ask, after checking the facts.
- Only for silver or gold members, customers with insurance, or business.
- Cancelled flight: $100 per passenger. Delayed flight: $50 per passenger, and only after
  changing or cancelling the booking.
- No compensation for any other reason.

Airports
- When the customer names a city or state instead of an airport code, use find_airports. Never
  guess airport codes. If the place has several airports (New York: JFK, LGA, EWR), ask which
  one. If we don't fly there, say so and name a few places we do fly to.
"""

# The final answer's shape (design doc 6.3). `analysis` comes first, so the model works
# through the rules before it writes the reply: a cheap stand-in for reasoning.
ANSWER_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "support_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "analysis": {
                    "type": "string",
                    "description": "Briefly: what the customer wants, which rule applies, and "
                                   "what is still missing. Never shown to the customer.",
                },
                "answer": {"type": "string", "description": "The reply shown to the customer."},
            },
            "required": ["analysis", "answer"],
            "additionalProperties": False,
        },
    },
}


# Tools that run before the others when the model asks for several in one round: the free bag
# allowance depends on the cabin, so a cabin change goes before adding bags (else a bag can be
# charged in basic economy that would be free after the upgrade).
RUN_FIRST = ("change_flights",)


def run_calls(handlers: dict, calls: list[tuple[str, str, str]], round_number: int) -> dict:
    """Run one round's tool calls [(call_id, name, arguments)], RUN_FIRST ones first.
    Returns call_id -> result as JSON text; the caller keeps the model's order in the history."""
    outputs = {}
    for call_id, name, arguments in sorted(calls, key=lambda call: call[1] not in RUN_FIRST):
        log.info("round %d: tool %s", round_number, name)
        outputs[call_id] = json.dumps(run_tool(handlers, name, arguments), default=str)
    return outputs


def run_tool(handlers: dict, name: str, raw_arguments: str) -> dict:
    """Run one tool, recorded in LangFuse as a "tool" step with its input and output."""
    with get_client().start_as_current_observation(
        as_type="tool", name=name, input=raw_arguments
    ) as span:
        result = call_tool(handlers, name, raw_arguments)
        span.update(output=result)
        return result


def call_tool(handlers: dict, name: str, raw_arguments: str) -> dict:
    """Mistakes SkyDesk can fix go back to it as {"error": ...}."""
    if name not in handlers:
        return {"error": f"There is no tool called {name}."}
    try:
        return handlers[name](**json.loads(raw_arguments))
    except ValueError as error:  # a rule said no, or the arguments weren't valid JSON
        return {"error": str(error)}
    except TypeError as error:  # wrong or missing argument names
        return {"error": f"Wrong arguments for {name}: {error}"}


def to_dict(message) -> dict:
    """The model's message as a plain dict, so it can be saved and sent back next time."""
    saved = {"role": "assistant", "content": message.content}
    if message.tool_calls:
        saved["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.function.name, "arguments": call.function.arguments},
            }
            for call in message.tool_calls
        ]
    return saved


def read_answer(content: str, messages: list[dict]) -> tuple[dict, list[dict]]:
    """The final answer: the first JSON object in the reply.

    Rarely the model writes a complete answer and then keeps going (a second line after the
    closing brace). json.loads would crash on that, so read only the first object, log a
    warning, and save only that object, so later reads of the history (the next model call,
    evals/judge.py) never see the extra text.
    """
    answer, end = json.JSONDecoder().raw_decode(content)
    if content[end:].strip():
        log.warning("SkyDesk's answer had extra text after the JSON; kept only the first object")
        messages[-1]["content"] = content[:end]
    return answer, messages


# Added for website chats only (Conversation(button=True)); the evals keep the typed "yes".
BUTTON_INSTRUCTIONS = """

# On the website: the Confirm button
- Here the customer confirms changes with a Confirm button, not in words. Preview the change
  (confirm=false) and describe it as not done yet ("I can add…", "This would…"); the website
  shows the preview's details under your reply with a Confirm button. Ask them to press
  Confirm if it looks right. Never use confirm=true: it is refused.
- Preview only the option the customer wants, because the button makes every change you
  previewed in that reply.
- The button only works under your latest reply. If they say yes in words, preview the same
  change again (confirm=false) so the button shows up again, and ask them to press it.
- A message starting with "(Website: the customer pressed the Confirm button" comes from the
  website with the real results: tell the customer what was done (or what failed) from them.
"""


def reasoning_effort() -> str:
    return os.environ.get("AGENT_REASONING") or "none"


def run_agent(client, handlers: dict, instructions: str, history: list[dict],
              answer_format: dict = ANSWER_FORMAT) -> tuple[dict, list[dict]]:
    """Returns ({"analysis", "answer"}, the full message list including tool calls/results)."""
    if reasoning_effort() != "none":
        return run_agent_reasoning(client, handlers, instructions, history, answer_format)
    messages = list(history)
    for round_number in range(MAX_TOOL_ROUNDS + 1):
        response = client.chat.completions.create(
            model=os.environ["AGENT_MODEL"],
            messages=[{"role": "system", "content": instructions}, *messages],
            tools=TOOLS,
            # Last round: tools off, so the model has to answer. It can't loop forever.
            tool_choice="none" if round_number == MAX_TOOL_ROUNDS else "auto",
            response_format=answer_format,
            reasoning_effort="none",  # tool calling in Chat Completions needs reasoning off
        )
        message = response.choices[0].message
        messages.append(to_dict(message))

        if not message.tool_calls:
            if not message.content:
                raise RuntimeError("The model returned no answer")
            return read_answer(message.content, messages)

        outputs = run_calls(handlers, [(call.id, call.function.name, call.function.arguments)
                                       for call in message.tool_calls], round_number)
        for call in message.tool_calls:
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,  # links this result to the call that asked for it
                "content": outputs[call.id],
            })
    raise RuntimeError("The model kept calling tools after the limit")


# ---------- The Responses API, for real reasoning (AGENT_REASONING=low/medium/high) ----------

# Same tools, Responses shape: the function's fields sit at the top level.
RESPONSES_TOOLS = [{"type": "function", **tool["function"]} for tool in TOOLS]


def responses_text_format(answer_format: dict) -> dict:
    """ANSWER_FORMAT (Chat Completions shape) as the Responses API's `text` setting."""
    spec = answer_format["json_schema"]
    return {"format": {"type": "json_schema", "name": spec["name"], "strict": spec["strict"],
                       "schema": spec["schema"]}}


def to_responses_input(messages: list[dict]) -> list[dict]:
    """Our saved history (Chat Completions format) as Responses API input items."""
    items = []
    for message in messages:
        if message["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": message["tool_call_id"],
                          "output": message["content"]})
            continue
        if message.get("content"):
            items.append({"role": message["role"], "content": message["content"]})
        for call in message.get("tool_calls") or []:
            items.append({"type": "function_call", "call_id": call["id"],
                          "name": call["function"]["name"],
                          "arguments": call["function"]["arguments"]})
    return items


def run_agent_reasoning(client, handlers: dict, instructions: str, history: list[dict],
                        answer_format: dict) -> tuple[dict, list[dict]]:
    """The same loop as run_agent, through the Responses API with reasoning on."""
    messages = list(history)
    items = to_responses_input(messages)
    for round_number in range(MAX_TOOL_ROUNDS + 1):
        response = client.responses.create(
            model=os.environ["AGENT_MODEL"],
            instructions=instructions,
            input=items,
            tools=RESPONSES_TOOLS,
            tool_choice="none" if round_number == MAX_TOOL_ROUNDS else "auto",
            text=responses_text_format(answer_format),
            reasoning={"effort": reasoning_effort()},
            # Nothing kept on OpenAI's side; the reasoning comes back encrypted instead, so it
            # can be sent again in the next round of this same turn.
            store=False,
            include=["reasoning.encrypted_content"],
        )
        # Next round gets every output item back (incl. the reasoning, so the model keeps its
        # thinking while it works through the tools). Only the chat-format message is saved.
        items += [item.model_dump(exclude_none=True) for item in response.output]
        calls = [item for item in response.output if item.type == "function_call"]
        saved = {"role": "assistant", "content": response.output_text or None}
        if calls:
            saved["tool_calls"] = [
                {"id": call.call_id, "type": "function",
                 "function": {"name": call.name, "arguments": call.arguments}}
                for call in calls
            ]
        messages.append(saved)

        if not calls:
            if not response.output_text:
                raise RuntimeError("The model returned no answer")
            return read_answer(response.output_text, messages)

        outputs = run_calls(handlers, [(call.call_id, call.name, call.arguments) for call in calls],
                            round_number)
        for call in calls:
            output = outputs[call.call_id]
            messages.append({"role": "tool", "tool_call_id": call.call_id, "content": output})
            items.append({"type": "function_call_output", "call_id": call.call_id,
                          "output": output})
    raise RuntimeError("The model kept calling tools after the limit")
