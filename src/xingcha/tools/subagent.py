"""Subagent delegation tool."""

from __future__ import annotations

from .registry import tool


@tool(
    "task",
    "Delegate a self-contained subtask to a subagent. The subagent has the same "
    "tools, runs in its own fresh context, and returns only its final report. "
    "Use it for focused investigation that would otherwise flood your context.",
    {
        "type": "object",
        "properties": {
            "description": {
                "type": "string",
                "description": "Short (3-5 word) description of the subtask.",
            },
            "prompt": {
                "type": "string",
                "description": "Complete, self-contained instructions for the subagent.",
            },
        },
        "required": ["description", "prompt"],
    },
    read_only=True,
)
def task(ctx, description: str, prompt: str) -> str:
    return ctx.spawn_subagent(description, prompt)
