"""Permission decisions for non-read-only tool calls."""

from __future__ import annotations

from ..ui.console import UI, describe


class PermissionManager:
    """Modes: ask (default), auto (allow everything), deny (block writes)."""

    def __init__(self, mode: str, ui: UI):
        self.mode = mode
        self.ui = ui
        self.session_allowed: set[str] = set()

    def allow(self, name: str, args: dict) -> bool:
        if self.mode == "auto":
            return True
        if self.mode == "deny":
            self.ui.warn(f"blocked by permissions.mode=deny: {name}")
            return False
        if name in self.session_allowed:
            return True
        choice = self.ui.confirm(f"Allow tool {name}?  {describe(name, args)}")
        if choice == "always":
            self.session_allowed.add(name)
            return True
        return choice == "yes"
