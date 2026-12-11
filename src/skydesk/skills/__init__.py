"""SkyDesk's skills: one folder per kind of change, each with a standard SKILL.md
(YAML frontmatter with name + description, then the steps in Markdown).

SkyDesk sees every skill's name and description in the get_skill tool (tools.py) and loads a
skill's steps with it. Each write tool needs its skill loaded in the same chat first
(SKILL_FOR, checked by the guard in tools.py), so no preview or change can happen without the
steps. The rules themselves stay in INSTRUCTIONS (agent.py) and in code; a skill gives the
order of the steps and what to tell the customer. Keep both in line with benchmark/policy.md.
"""
from pathlib import Path

import yaml

FOLDER = Path(__file__).parent


def read_skill(path: Path) -> dict:
    """{"name", "description", "steps"} from one SKILL.md."""
    _, frontmatter, body = path.read_text(encoding="utf-8").split("---\n", 2)
    meta = yaml.safe_load(frontmatter)
    if meta["name"] != path.parent.name:
        raise ValueError(f"{path}: name {meta['name']!r} must match its folder")
    return {"name": meta["name"], "description": meta["description"], "steps": body.strip()}


# name -> {"name", "description", "steps"}, in a fixed order.
SKILLS = {skill["name"]: skill
          for skill in (read_skill(path) for path in sorted(FOLDER.glob("*/SKILL.md")))}

# The skill each write tool needs, loaded in the same chat before it can be used.
SKILL_FOR = {
    "book_flights": "book-trip",
    "change_flights": "change-flights",
    "add_bags": "add-bags",
    "change_passengers": "change-passengers",
    "cancel_reservation": "cancel-booking",
    "send_certificate": "compensation",
}
