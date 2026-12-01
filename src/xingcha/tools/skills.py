"""Skill loading tool."""

from __future__ import annotations

from ..util import cap
from .registry import tool

MAX_SKILL_RESULT_CHARS = 20_000


@tool(
    "skill",
    "Load a project skill (a Markdown instruction file) by name. Skill names "
    "and descriptions are listed in the system prompt.",
    {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Skill name to load."}
        },
        "required": ["name"],
    },
    read_only=True,
    concurrency_safe=True,
)
def skill(ctx, name: str) -> str:
    skills = getattr(ctx, "skills", []) or []
    for item in skills:
        if item.name == name:
            return cap(item.body, MAX_SKILL_RESULT_CHARS)
    available = ", ".join(item.name for item in skills) or "none"
    return f"Error: unknown skill {name!r}; available: {available}"
