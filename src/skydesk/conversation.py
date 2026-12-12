"""Remembering each chat (design doc Phase 3, Step 5).

The model remembers nothing between calls, so every customer message resends the
conversation so far. trim() keeps it from growing forever.

Chats are kept in memory, keyed by (user_id, conversation_id): a customer can only ever
reach their own chats, even if they guess someone else's conversation_id. They are lost
when the server restarts, which is fine for v1.

Website chats use the Confirm button (button=True): SkyDesk only previews, and the previews
in its latest reply come back as a card; confirm_card() makes those changes when it's clicked.
"""
import json

import openai

from skydesk.agent import BUTTON_INSTRUCTIONS, INSTRUCTIONS, run_agent
from skydesk.cards import describe
from skydesk.tools import Confirmations, make_change, make_tools


def trim(messages: list[dict], max_turns: int = 30) -> list[dict]:
    """Keep the last `max_turns` customer messages and everything after them.

    It always cuts right before a customer message, so a tool call is never separated from
    its result (the API rejects a tool result without the call that asked for it).
    """
    starts = [i for i, message in enumerate(messages) if message["role"] == "user"]
    return messages[starts[-max_turns]:] if len(starts) > max_turns else messages


class Conversation:
    """One chat: its messages, its confirmations, and tools locked to this customer."""

    def __init__(self, engine, user_id: str, button: bool = False):
        self.engine, self.user_id = engine, user_id
        self.messages = []
        self.confirmations = Confirmations(button=button)
        self.handlers = make_tools(engine, user_id, self.confirmations)
        self.instructions = INSTRUCTIONS + BUTTON_INSTRUCTIONS if button else INSTRUCTIONS

    def start_turn(self, text: str) -> None:
        self.messages = trim([*self.messages, {"role": "user", "content": text}])
        self.confirmations.start_turn()

    def card(self) -> dict | None:
        """This turn's previews as the Confirm card, or None if there are none."""
        if not self.confirmations.card:
            return None
        items = [describe(self.engine, self.user_id, name, arguments, preview)
                 for name, arguments, preview in self.confirmations.card.values()]
        return {"id": self.confirmations.card_id, "items": items}


def take_turn(conversation: Conversation, client, text: str) -> dict:
    """One message in, one reply out. If the model call fails, the chat forgets the message,
    so sending it again works exactly like the first try (a "yes" still confirms the preview)."""
    before, turn = conversation.messages, conversation.confirmations.turn
    conversation.start_turn(text)
    try:
        answer, messages = run_agent(client, conversation.handlers, conversation.instructions,
                                     conversation.messages)
    except Exception:
        conversation.messages, conversation.confirmations.turn = before, turn
        raise
    conversation.messages = messages  # includes the tool calls, so SkyDesk sees them next time
    return {"answer": answer["answer"], "confirmation": conversation.card()}


def get_conversation(conversations: dict, engine, user_id: str, conversation_id: str,
                     button: bool = False) -> Conversation:
    key = (user_id, conversation_id)
    if key not in conversations:
        conversations[key] = Conversation(engine, user_id, button=button)
    return conversations[key]


def answer_message(conversations: dict, engine, client, user_id: str,
                   conversation_id: str, text: str, button: bool = False) -> dict:
    """Answer one customer message in one chat, and remember what happened."""
    conversation = get_conversation(conversations, engine, user_id, conversation_id, button)
    return take_turn(conversation, client, text)


class CardExpired(Exception):
    pass


def confirm_card(conversation: Conversation, client, card_id: str) -> dict:
    """The customer pressed Confirm on the card with this ID: make exactly those changes, in
    order (each in its own transaction), then let SkyDesk tell them what happened.
    Only the card of SkyDesk's latest reply works; a new message makes it expire."""
    confirmations = conversation.confirmations
    if not card_id or card_id != confirmations.card_id:
        raise CardExpired("This confirmation has expired. Please ask SkyDesk again.")
    changes = list(confirmations.card.values())
    confirmations.card, confirmations.card_id = {}, None  # one click, one run
    results = []
    for name, arguments, _ in changes:
        try:
            result = make_change(conversation.engine, conversation.user_id, confirmations,
                                 name, arguments)
        except ValueError as refused:  # e.g. the last seat went in the meantime
            results.append({"action": name, **arguments, "error": str(refused)})
            break
        results.append({"action": name, **result})
    # The website writes this message, not the customer: SkyDesk reads the real results.
    note = ("(Website: the customer pressed the Confirm button. Results of the changes, "
            f"made by the system:)\n{json.dumps(results)}")
    try:
        return take_turn(conversation, client, note)
    except openai.APIError:
        # The changes are made already: keep them in the chat so SkyDesk knows next time,
        # and answer with plain words instead of an error.
        conversation.messages = [*conversation.messages, {"role": "user", "content": note}]
        done = all("error" not in result for result in results)
        return {"answer": ("Done: your change went through. Your bookings on the right show it."
                           if done else "Some of the changes couldn't be made. Please check "
                           "your bookings on the right and ask SkyDesk again."),
                "confirmation": None}
