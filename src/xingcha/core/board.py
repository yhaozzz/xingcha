"""Shared task board for agent teams.

The board is in-memory and ephemeral: the main agent and all subagents of a run
share one ``TaskBoard`` so a workflow can coordinate work items. Operations are
thread-safe, which makes the board safe to use from parallel workflows.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from uuid import uuid4


STATUSES = ("pending", "in_progress", "done")
_MARKS = {"pending": "[ ]", "in_progress": "[~]", "done": "[x]"}


@dataclass
class BoardItem:
    id: str
    title: str
    status: str = "pending"
    owner: str = ""
    note: str = ""

    def render(self) -> str:
        parts = [f"{self.id} {_MARKS.get(self.status, '[ ]')} {self.title}"]
        if self.owner:
            parts.append(f"({self.owner})")
        if self.note:
            parts.append(f"— {self.note}")
        return " ".join(parts)


class TaskBoard:
    """Thread-safe board shared by the main agent and its subagents."""

    def __init__(self):
        self._lock = threading.RLock()
        self._items: dict[str, BoardItem] = {}

    def add(self, title: str) -> BoardItem:
        with self._lock:
            item_id = uuid4().hex[:4]
            while item_id in self._items:
                item_id = uuid4().hex[:4]
            item = BoardItem(id=item_id, title=title)
            self._items[item_id] = item
            return item

    def update(
        self,
        item_id: str,
        *,
        status: str | None = None,
        owner: str | None = None,
        note: str | None = None,
    ) -> BoardItem | None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return None
            if status is not None:
                item.status = status
            if owner is not None:
                item.owner = owner
            if note is not None:
                item.note = note
            return item

    def items(self) -> list[BoardItem]:
        with self._lock:
            return list(self._items.values())

    def render(self) -> str:
        return "\n".join(item.render() for item in self.items())
