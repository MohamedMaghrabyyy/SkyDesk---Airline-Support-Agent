"""Tests for the agent loop, with a fake client instead of OpenAI: free and the same every time.

The fake plays back a script of model replies, one per call, and records what it was sent.
The tools are fakes too, so these tests need no database.
"""
import json
import re
from types import SimpleNamespace

import pytest

from skydesk.agent import INSTRUCTIONS, MAX_TOOL_ROUNDS, run_agent, run_tool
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
    result_fields = {"cheapest_option_per_cabin", "fastest_option", "free_bags", "paid_bags"}
    assert named <= {tool["function"]["name"] for tool in TOOLS} | result_fields
