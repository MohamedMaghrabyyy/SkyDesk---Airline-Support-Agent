import json

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

tool = {
    "type": "function",
    "function": {
        "name": "search_flights",
        "description": "Find flights.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Airport code."},
                "destination": {"type": "string", "description": "Airport code."},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["origin", "destination", "date"],
            "additionalProperties": False,
        },
    },
}

response = OpenAI().chat.completions.create(
    model="gpt-6-luna",
    messages=[{"role": "user", "content": "flights from JFK to SEA on May 20, 2024"}],
    tools=[tool],
    reasoning_effort="none",
)
for call in response.choices[0].message.tool_calls or []:
    print(call.function.name, json.loads(call.function.arguments))
