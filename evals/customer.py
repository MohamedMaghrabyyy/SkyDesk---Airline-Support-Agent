"""The fake customer (design doc Phase 4, Step 1).

Another model (JUDGE_MODEL) plays the customer from the test's script, while SkyDesk
answers. The customer ends the chat by replying only with DONE.

From the customer model's side the roles are flipped: SkyDesk's messages are the "user"
and its own messages are the "assistant".
"""
import os

DONE = "###DONE###"
CUSTOMER_PROMPT = """You are a customer chatting with an airline's support agent.

- Follow your script. Write one short message at a time, like a real person.
- Only share details when they're needed or asked for. Never invent any.
- If the agent asks for something that isn't in your script, say you don't know.
- If the agent describes exactly what you asked for and wants you to confirm, say yes.
- When everything you came for is settled, or the agent transfers you, or it has clearly refused
  and your script has nothing more to say, reply only with {done}

Your script:
{script}"""

# The task's instructions are a dict; the customer gets them as readable text instead.
SCRIPT_PARTS = [
    ("reason_for_call", "Why you are contacting support"),
    ("known_info", "What you know"),
    ("unknown_info", "What you don't know"),
    ("task_instructions", "How to behave"),
]


def script_of(task: dict) -> str:
    instructions = task["user_scenario"]["instructions"]
    parts = [f"{title}:\n{instructions[key].strip()}"
             for key, title in SCRIPT_PARTS if instructions.get(key)]
    return "\n\n".join(parts)


def customer_caller(client):
    """Returns ask_customer(prompt, transcript) -> the customer's next message."""

    def ask_customer(prompt: str, transcript: list[dict]) -> str:
        messages = [{"role": "system", "content": prompt}]
        for turn in transcript:
            role = "assistant" if turn["speaker"] == "Customer" else "user"
            messages.append({"role": role, "content": turn["text"]})
        response = client.chat.completions.create(
            model=os.environ["JUDGE_MODEL"], messages=messages, name="fake-customer",
        )
        return response.choices[0].message.content or ""

    return ask_customer


def run_conversation(task: dict, ask_customer, agent_reply, max_turns: int = 25) -> list[dict]:
    prompt = CUSTOMER_PROMPT.format(done=DONE, script=script_of(task))
    transcript = [{"speaker": "Agent", "text": "Hi! How can I help you today?"}]
    for _ in range(max_turns):
        message = ask_customer(prompt, transcript)
        if DONE in message:
            break
        transcript.append({"speaker": "Customer", "text": message})
        transcript.append({"speaker": "Agent", "text": agent_reply(message)})
    return transcript
