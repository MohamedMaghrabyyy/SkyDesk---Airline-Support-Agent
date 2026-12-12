"""Tests for conversation.py: trim, and that a chat remembers its messages and confirmations.

No database or OpenAI: the engine is never touched because the fake client only answers.
"""
import json
from types import SimpleNamespace

import pytest

from skydesk.conversation import Conversation, answer_message, trim


def chat_of(turns: int) -> list[dict]:
    messages = []
    for n in range(1, turns + 1):
        messages += [
            {"role": "user", "content": f"message {n}"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{n}"}]},
            {"role": "tool", "tool_call_id": f"c{n}", "content": "{}"},
            {"role": "assistant", "content": f"reply {n}"},
        ]
    return messages


def test_short_chats_are_kept_whole():
    messages = chat_of(30)
    assert trim(messages) == messages


def test_long_chats_keep_the_last_30_customer_messages():
    trimmed = trim(chat_of(35))
    users = [m["content"] for m in trimmed if m["role"] == "user"]
    assert users == [f"message {n}" for n in range(6, 36)]
    assert trimmed[0]["role"] == "user"  # never starts with a tool result cut off from its call


def test_start_turn_adds_the_message_and_counts_the_turn():
    conversation = Conversation(engine=None, user_id="mia_li_3668")
    conversation.start_turn("Hi")
    conversation.start_turn("Are you there?")
    assert [m["content"] for m in conversation.messages] == ["Hi", "Are you there?"]
    assert conversation.confirmations.turn == 2


class EchoClient:
    """Answers with how many customer messages it was sent."""

    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, messages, **kwargs):
        seen = sum(1 for m in messages if m["role"] == "user")
        content = json.dumps({"analysis": "-", "answer": f"I have seen {seen} messages"})
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=None))])


@pytest.fixture(autouse=True)
def model(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "fake-model")


def test_a_chat_remembers_earlier_messages():
    conversations, client = {}, EchoClient()
    answer_message(conversations, None, client, "mia_li_3668", "chat-1", "Hi")
    reply = answer_message(conversations, None, client, "mia_li_3668", "chat-1", "Again")
    assert reply == {"answer": "I have seen 2 messages", "confirmation": None}


def test_chats_are_kept_apart_by_customer_and_chat_id():
    conversations, client = {}, EchoClient()
    answer_message(conversations, None, client, "mia_li_3668", "chat-1", "Hi")
    # Someone else using the same conversation_id gets their own, empty chat.
    reply = answer_message(conversations, None, client, "chen_jackson_3290", "chat-1", "Hi")
    assert reply == {"answer": "I have seen 1 messages", "confirmation": None}
    assert set(conversations) == {("mia_li_3668", "chat-1"), ("chen_jackson_3290", "chat-1")}
