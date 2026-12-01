"""Permission decisions for non-read-only tool calls.

Rules are ``tool`` or ``tool:pattern`` entries. Patterns are matched with
shell-style globs against the tool's "subject": the command for ``bash``, the
URL for ``web_fetch`` and the path for filesystem tools. Deny rules always win,
even in ``auto`` mode; ``plan`` mode blocks every mutating call.
"""

from __future__ import annotations

import fnmatch

from ..ui.console import UI, describe


def _subject(name: str, args: dict) -> str:
    if name == "bash":
        return str(args.get("command", ""))
    if name == "web_fetch":
        return str(args.get("url", ""))
    for key in ("path", "cwd"):
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _matches(rule: str, name: str, args: dict) -> bool:
    tool_name, _, pattern = rule.partition(":")
    if tool_name.strip() != name:
        return False
    pattern = pattern.strip()
    if not pattern:
        return True
    return fnmatch.fnmatch(_subject(name, args), pattern)


class PermissionManager:
    """Modes: ask (default), auto, deny, plan. Rule lists refine every mode."""

    def __init__(
        self,
        mode: str,
        ui: UI,
        *,
        allow: list[str] | None = None,
        deny: list[str] | None = None,
    ):
        self.mode = mode
        self.ui = ui
        self.allow_rules = tuple(allow or ())
        self.deny_rules = tuple(deny or ())
        self.session_allowed: set[str] = set()

    def allow(self, name: str, args: dict) -> bool:
        for rule in self.deny_rules:
            if _matches(rule, name, args):
                self.ui.warn(f"denied by rule {rule!r}: {describe(name, args)}")
                return False
        if self.mode == "deny":
            self.ui.warn(f"blocked by permissions.mode=deny: {name}")
            return False
        if self.mode == "plan":
            self.ui.warn(
                f"plan mode is read-only; {name} was not executed. "
                "Switch permissions.mode to ask/auto to apply changes."
            )
            return False
        if any(_matches(rule, name, args) for rule in self.allow_rules):
            return True
        if self.mode == "auto":
            return True
        if name in self.session_allowed:
            return True
        choice = self.ui.confirm(f"Allow tool {name}?  {describe(name, args)}")
        if choice == "always":
            self.session_allowed.add(name)
            return True
        return choice == "yes"
