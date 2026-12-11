"""Remembering each chat (design doc Phase 3, Step 5).

The model remembers nothing between calls, so every customer message resends the
conversation so far. trim() keeps it from growing forever.

Chats are kept in memory, keyed by (user_id, conversation_id): a customer can only ever
reach their own chats, even if they guess someone else's conversation_id. They are lost
when the server restarts, which is fine for v1.
"""
from skydesk.agent import INSTRUCTIONS, run_agent
from skydesk.tools import Confirmations, make_tools


def trim(messages: list[dict], max_turns: int = 30) -> list[dict]:
    """Keep the last `max_turns` customer messages and everything after them.

    It always cuts right before a customer message, so a tool call is never separated from
    its result (the API rejects a tool result without the call that asked for it).
    """
    starts = [i for i, message in enumerate(messages) if message["role"] == "user"]
    return messages[starts[-max_turns]:] if len(starts) > max_turns else messages


class Conversation:
    """One chat: its messages, its confirmations, and tools locked to this customer."""

    def __init__(self, engine, user_id: str):
        self.messages = []
        self.confirmations = Confirmations()
        self.handlers = make_tools(engine, user_id, self.confirmations)

    def start_turn(self, text: str) -> None:
        self.messages = trim([*self.messages, {"role": "user", "content": text}])
        self.confirmations.start_turn()


def answer_message(conversations: dict, engine, client, user_id: str,
                   conversation_id: str, text: str) -> dict:
    """Answer one customer message in one chat, and remember what happened."""
    key = (user_id, conversation_id)
    if key not in conversations:
        conversations[key] = Conversation(engine, user_id)
    conversation = conversations[key]

    before, turn = conversation.messages, conversation.confirmations.turn
    conversation.start_turn(text)
    try:
        answer, messages = run_agent(client, conversation.handlers, INSTRUCTIONS,
                                     conversation.messages)
    except Exception:
        # e.g. the model call timed out: forget this message, so sending it again works
        # exactly like the first try (same turn, so a "yes" still confirms the preview).
        conversation.messages, conversation.confirmations.turn = before, turn
        raise
    conversation.messages = messages  # includes the tool calls, so SkyDesk sees them next time
    return {"answer": answer["answer"]}
