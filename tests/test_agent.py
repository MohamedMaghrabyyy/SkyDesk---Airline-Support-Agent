"""Tests for the agent loop, with a fake client instead of OpenAI: free and the same every time.

The fake plays back a script of model replies, one per call, and records what it was sent.
The tools are fakes too, so these tests need no database.
"""
import json
import re
from types import SimpleNamespace

import pytest

from skydesk.agent import INSTRUCTIONS, MAX_TOOL_ROUNDS, run_agent, run_tool, to_responses_input
from skydesk.tools import TOOLS


def tool_call(call_id: str, name: str, **arguments):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(
        name=name, arguments=json.dumps(arguments)))


def asks_for(*calls):
    """A model reply that asks for tools."""
    return SimpleNamespace(content=None, tool_calls=list(calls))


def answers(text: str):
    """A model reply that is the final answer."""
    return SimpleNamespace(content=json.dumps({"analysis": "-", "answer": text}), tool_calls=None)


class FakeClient:
    def __init__(self, script):
        self.script = list(script)
        self.sent = []  # the keyword arguments of every call
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.sent.append(kwargs)
        reply = self.script.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=reply)])


def get_reservation(reservation_id):
    if reservation_id != "ABC123":
        raise ValueError("I can't find that booking.")
    return {"reservation_id": reservation_id, "cabin": "economy"}


def get_flight_status(flight_number, date):
    return {"flight_number": flight_number, "status": "on time"}


HANDLERS = {"get_reservation": get_reservation, "get_flight_status": get_flight_status}
HELLO = [{"role": "user", "content": "Hi"}]


@pytest.fixture(autouse=True)
def model(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "fake-model")


def tool_results(messages):
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


def test_answer_without_tools():
    client = FakeClient([answers("Hello!")])
    answer, messages = run_agent(client, HANDLERS, "instructions", HELLO)
    assert answer["answer"] == "Hello!"
    assert len(client.sent) == 1
    assert client.sent[0]["messages"][0] == {"role": "system", "content": "instructions"}
    assert client.sent[0]["model"] == "fake-model"


def test_extra_text_after_the_answer_is_ignored(caplog):
    # Seen in a real eval run: a complete JSON answer, then a second line.
    first = json.dumps({"analysis": "-", "answer": "Hello!"})
    reply = SimpleNamespace(content=first + '\n{"analysis": "again"}', tool_calls=None)
    answer, messages = run_agent(FakeClient([reply]), HANDLERS, "instructions", HELLO)
    assert answer == {"analysis": "-", "answer": "Hello!"}
    assert messages[-1]["content"] == first  # the saved history holds only the first object
    assert "extra text" in caplog.text


def test_one_tool_call():
    client = FakeClient([
        asks_for(tool_call("c1", "get_reservation", reservation_id="ABC123")),
        answers("Your booking is in economy."),
    ])
    answer, messages = run_agent(client, HANDLERS, "instructions", HELLO)
    assert answer["answer"] == "Your booking is in economy."
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "assistant"]
    assert messages[2]["tool_call_id"] == "c1"
    assert tool_results(messages) == [{"reservation_id": "ABC123", "cabin": "economy"}]
    # The second call to the model included the tool result.
    assert client.sent[1]["messages"][-1]["role"] == "tool"


def test_two_tool_calls_at_once():
    client = FakeClient([
        asks_for(tool_call("c1", "get_reservation", reservation_id="ABC123"),
                 tool_call("c2", "get_flight_status", flight_number="HAT001", date="2024-05-16")),
        answers("Done."),
    ])
    _, messages = run_agent(client, HANDLERS, "instructions", HELLO)
    tool_messages = [m for m in messages if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["c1", "c2"]
    assert len(client.sent) == 2  # both ran in one round


def test_tool_error_goes_back_to_the_model():
    client = FakeClient([
        asks_for(tool_call("c1", "get_reservation", reservation_id="NOPE00")),
        answers("I can't find that booking."),
    ])
    answer, messages = run_agent(client, HANDLERS, "instructions", HELLO)
    assert tool_results(messages) == [{"error": "I can't find that booking."}]
    assert answer["answer"] == "I can't find that booking."


def test_unknown_tool_and_wrong_arguments_are_errors_not_crashes():
    assert "error" in run_tool(HANDLERS, "delete_everything", "{}")
    assert "error" in run_tool(HANDLERS, "get_reservation", '{"booking": "ABC123"}')
    assert "error" in run_tool(HANDLERS, "get_reservation", "not json")


def test_hitting_the_limit_turns_tools_off():
    looping = [asks_for(tool_call(f"c{i}", "get_reservation", reservation_id="ABC123"))
               for i in range(MAX_TOOL_ROUNDS)]
    client = FakeClient([*looping, answers("Here is what I found.")])
    answer, _ = run_agent(client, HANDLERS, "instructions", HELLO)
    assert answer["answer"] == "Here is what I found."
    assert len(client.sent) == MAX_TOOL_ROUNDS + 1
    assert [s["tool_choice"] for s in client.sent] == ["auto"] * MAX_TOOL_ROUNDS + ["none"]


def test_still_calling_tools_after_the_limit_raises():
    looping = [asks_for(tool_call(f"c{i}", "get_reservation", reservation_id="ABC123"))
               for i in range(MAX_TOOL_ROUNDS + 1)]
    with pytest.raises(RuntimeError, match="after the limit"):
        run_agent(FakeClient(looping), HANDLERS, "instructions", HELLO)


def test_the_history_passed_in_is_not_changed():
    history = list(HELLO)
    run_agent(FakeClient([answers("Hi!")]), HANDLERS, "instructions", history)
    assert history == HELLO


def test_every_tool_named_in_the_instructions_exists():
    named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", INSTRUCTIONS))
    assert named, "expected the instructions to name some tools"
    # Fields of tool results the instructions point to (search_flights, get_reservation).
    result_fields = {"cheapest_option_per_cabin", "fastest_option", "free_bags", "paid_bags",
                     "date_changes", "original_payment_method", "total_paid", "schedule_ends"}
    assert named <= {tool["function"]["name"] for tool in TOOLS} | result_fields


# ---------- AGENT_REASONING=low: the same loop through the Responses API ----------

class Item(SimpleNamespace):
    """An output item of a fake Responses reply (the real ones are SDK objects)."""
    def model_dump(self, **kwargs):
        return dict(vars(self))


def responds(*items, text=""):
    return SimpleNamespace(output=list(items), output_text=text)


def function_call(call_id, name, **arguments):
    return Item(type="function_call", call_id=call_id, name=name, arguments=json.dumps(arguments))


class FakeResponsesClient:
    def __init__(self, script):
        self.script = list(script)
        self.sent = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.sent.append({**kwargs, "input": list(kwargs["input"])})  # a copy: the loop adds to it
        return self.script.pop(0)


def test_reasoning_uses_the_responses_api_and_saves_chat_format(monkeypatch):
    monkeypatch.setenv("AGENT_REASONING", "low")
    final = json.dumps({"analysis": "-", "answer": "It's on time."})
    client = FakeResponsesClient([
        responds(Item(type="reasoning", id="rs_1", encrypted_content="secret"),
                 function_call("call_1", "get_flight_status", flight_number="HAT001",
                               date="2024-05-20")),
        responds(Item(type="message", content="..."), text=final),
    ])
    answer, messages = run_agent(client, HANDLERS, "instructions", HELLO)

    assert answer["answer"] == "It's on time."
    first, second = client.sent
    assert first["reasoning"] == {"effort": "low"} and first["instructions"] == "instructions"
    assert first["input"] == HELLO
    assert first["tools"][0]["type"] == "function" and "name" in first["tools"][0]
    assert first["text"]["format"]["name"] == "support_answer"
    # Round 2 gets the reasoning back, plus the call and its result.
    assert [item.get("type") for item in second["input"][1:]] == [
        "reasoning", "function_call", "function_call_output"]
    # Saved history: plain Chat Completions format, no reasoning in it.
    assert messages[1]["tool_calls"][0]["function"]["name"] == "get_flight_status"
    assert messages[2] == {"role": "tool", "tool_call_id": "call_1",
                           "content": json.dumps(get_flight_status("HAT001", "2024-05-20"))}
    assert messages[3] == {"role": "assistant", "content": final}


def test_saved_history_converts_to_responses_input():
    history = [
        {"role": "user", "content": "Status of HAT001?"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "get_flight_status", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "{}"},
        {"role": "assistant", "content": "{\"analysis\": \"-\", \"answer\": \"On time.\"}"},
    ]
    assert to_responses_input(history) == [
        {"role": "user", "content": "Status of HAT001?"},
        {"type": "function_call", "call_id": "c1", "name": "get_flight_status", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": "{}"},
        {"role": "assistant", "content": "{\"analysis\": \"-\", \"answer\": \"On time.\"}"},
    ]


def test_reasoning_off_by_default_uses_chat_completions():
    client = FakeClient([answers("Hi!")])
    run_agent(client, HANDLERS, "instructions", HELLO)
    assert client.sent[0]["reasoning_effort"] == "none"


def test_a_cabin_change_runs_before_bags_but_history_keeps_the_order():
    ran = []
    handlers = {"add_bags": lambda **kw: ran.append("add_bags") or {"done": True},
                "change_flights": lambda **kw: ran.append("change_flights") or {"done": True}}
    client = FakeClient([asks_for(tool_call("c1", "add_bags"), tool_call("c2", "change_flights")),
                         answers("Done.")])
    _, messages = run_agent(client, handlers, "instructions", HELLO)
    assert ran == ["change_flights", "add_bags"]
    assert [m["tool_call_id"] for m in messages if m["role"] == "tool"] == ["c1", "c2"]
