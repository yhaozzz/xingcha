"""Shared task board tool (agent teams)."""

from __future__ import annotations

from .registry import tool


@tool(
    "board",
    "Shared task board for the current run. Use it to coordinate subagents: "
    "add items, list them, or update status/owner/note. The board is ephemeral "
    "and not saved to the session.",
    {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "list", "update"],
                "description": "Board operation.",
            },
            "title": {
                "type": "string",
                "description": "Item title for action=add.",
            },
            "item_id": {
                "type": "string",
                "description": "Item id for action=update.",
            },
            "status": {
                "type": "string",
                "enum": ["pending", "in_progress", "done"],
                "description": "New status for action=update.",
            },
            "owner": {
                "type": "string",
                "description": "Who owns the item (for action=update).",
            },
            "note": {
                "type": "string",
                "description": "Free-form note (for action=update).",
            },
        },
        "required": ["action"],
    },
    read_only=True,
    concurrency_safe=True,
)
def board(
    ctx,
    action: str,
    title: str = "",
    item_id: str = "",
    status: str = "",
    owner: str = "",
    note: str = "",
) -> str:
    task_board = ctx.board
    if action == "list":
        rendered = task_board.render()
        return rendered or "(board is empty)"
    if action == "add":
        title = title.strip()
        if not title:
            return "Error: title is required for add."
        item = task_board.add(title)
        return f"Added {item.id}: {item.title}"
    if action == "update":
        if not item_id:
            return "Error: item_id is required for update."
        if status and status not in ("pending", "in_progress", "done"):
            return f"Error: unknown status {status!r}."
        item = task_board.update(
            item_id,
            status=status or None,
            owner=owner or None,
            note=note or None,
        )
        if item is None:
            return f"Error: no board item {item_id!r}."
        return f"Updated {item.id}: {item.render()}"
    return f"Error: unknown action {action!r}."
