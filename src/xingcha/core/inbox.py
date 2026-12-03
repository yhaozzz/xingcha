"""Two-queue inbox, modeled on DeepSeek Harness.

- ``steer``: delivered at the next step boundary of the running turn.
- ``followup``: delivered when the current turn ends (a new turn).

The model sees a steer as a supplemental reminder; ``STEER_NOTE`` in the agent
keeps it from being treated as a replacement task (dsh's task-anchor idea).
"""

from __future__ import annotations

import queue
from dataclasses import dataclass


@dataclass(frozen=True)
class InboxItem:
    text: str
    target: str  # "step" | "turn"


class Inbox:
    def __init__(self):
        self._step: queue.Queue[InboxItem] = queue.Queue()
        self._turn: queue.Queue[InboxItem] = queue.Queue()

    def steer(self, text: str) -> None:
        self._step.put(InboxItem(text, "step"))

    def followup(self, text: str) -> None:
        self._turn.put(InboxItem(text, "turn"))

    def claim_step(self) -> list[InboxItem]:
        """All next-step items (consumed between steps)."""
        items: list[InboxItem] = []
        while True:
            try:
                items.append(self._step.get_nowait())
            except queue.Empty:
                break
        return items

    def claim_turn_start(self) -> list[InboxItem]:
        """All next-step items plus one next-turn item (turn boundary)."""
        items = self.claim_step()
        try:
            items.append(self._turn.get_nowait())
        except queue.Empty:
            pass
        return items

    def pending(self) -> int:
        return self._step.qsize() + self._turn.qsize()
