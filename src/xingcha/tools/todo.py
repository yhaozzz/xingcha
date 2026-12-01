"""Todo list tool."""

from __future__ import annotations

from .registry import tool

_STATUS_MARKS = {"pending": "[ ]", "in_progress": "[~]", "completed": "[x]"}
_STATUSES = tuple(_STATUS_MARKS)


@tool(
    "todo_write",
    "Create or update the task checklist. Pass the complete list every time. "
    "Keep exactly one item in_progress; use this for tasks with 3+ steps.",
    {
        "type": "object",
        "properties": {
            "todos": {
                "type": "array",
                "description": "The full todo list (replaces the previous one).",
                "items": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": "What needs to be done.",
                        },
                        "status": {
                            "type": "string",
                            "enum": list(_STATUSES),
                            "description": "Item status.",
                        },
                    },
                    "required": ["content", "status"],
                },
            }
        },
        "required": ["todos"],
    },
    read_only=True,
)
def todo_write(ctx, todos: list) -> str:
    if not isinstance(todos, list):
        return "Error: todos must be an array."

    cleaned: list[dict] = []
    for index, item in enumerate(todos):
        if not isinstance(item, dict):
            return f"Error: todo #{index + 1} must be an object."
        content = str(item.get("content", "")).strip()
        status = str(item.get("status", "pending")).strip()
        if not content:
            return f"Error: todo #{index + 1} has empty content."
        if status not in _STATUSES:
            return (
                f"Error: todo #{index + 1} has invalid status {status!r}; "
                f"use one of {list(_STATUSES)}."
            )
        cleaned.append({"content": content, "status": status})

    ctx.session.set_todos(cleaned)
    if not cleaned:
        return "(todo list cleared)"
    lines = [
        f"{_STATUS_MARKS[item['status']]} {item['content']}" for item in cleaned
    ]
    return "\n".join(lines)
