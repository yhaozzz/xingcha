"""Pre-execute guards: monotonic policy checks shared by every tool.

Guards run before permission prompts, so they apply even in ``--yes`` mode.
A guard denies by returning a message; it can never turn a denial into an
allow.
"""

from __future__ import annotations

import re
from pathlib import Path

from .registry import pre_execute_hook

_DANGEROUS = [
    (re.compile(r"\brm\s+(-[A-Za-z]*[rR][A-Za-z]*\s+)+/(?:\s|$|\*)"), "recursive delete of /"),
    (re.compile(r"\brm\s+(-[A-Za-z]*[rR][A-Za-z]*\s+)+~(?:\s|$|\*)"), "recursive delete of home"),
    (re.compile(r"\bmkfs(?:\.[a-z0-9]+)?\b", re.I), "filesystem format"),
    (re.compile(r"\bdd\b[^\n]*\bof=/dev/", re.I), "raw disk write"),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:", re.I), "fork bomb"),
    (re.compile(r"(?:^|[;&|]\s*)format\s+[A-Za-z]:", re.I), "drive format"),
    (re.compile(r"(?:^|[;&|]\s*)Format-Volume\b", re.I), "volume format"),
    (
        re.compile(
            r"(?:^|[;&|]\s*)(?:shutdown|stop-computer|restart-computer)\b", re.I
        ),
        "system power state change",
    ),
    (re.compile(r"(?:^|[;&|]\s*)diskpart\b", re.I), "disk partitioning"),
    (re.compile(r"\bdel\s+/[sqf]+\s+[A-Za-z]:\\(?:\s|$|\*)", re.I), "delete of drive root"),
    (re.compile(r"\b(?:rd|rmdir)\s+/s\s+/q\s+[A-Za-z]:\\\s*$", re.I), "recursive delete of drive root"),
    (re.compile(r"Remove-Item[^\n]*-Recurse[^\n]*(?:[A-Za-z]:\\|~|\$HOME|\$\{HOME\})", re.I), "recursive delete of root/home"),
]


def _dangerous(command: str) -> str | None:
    for pattern, label in _DANGEROUS:
        if pattern.search(command):
            return label
    return None


@pre_execute_hook
def guard_dangerous_shell(ctx, tool, args):
    """Block clearly destructive shell commands regardless of permission mode."""
    if getattr(tool, "name", "") != "bash":
        return None
    command = str(args.get("command", ""))
    reason = _dangerous(command)
    if reason:
        return (
            f"refusing to run a potentially destructive command ({reason}); "
            "ask the user to run it manually if it is intended"
        )
    return None


@pre_execute_hook
def guard_workspace(ctx, tool, args):
    """Keep path arguments inside ``permissions.workspace`` when configured.

    This is an advisory constraint for tool arguments, not an OS sandbox:
    shell commands can still reach outside paths unless the OS isolates them.
    """
    permissions = getattr(getattr(ctx, "config", None), "permissions", None)
    workspace = getattr(permissions, "workspace", "") if permissions else ""
    if not workspace:
        return None
    root = Path(workspace).expanduser()
    if not root.is_absolute():
        root = ctx.cwd / root
    root = root.resolve()
    for key in ("path", "cwd"):
        value = args.get(key)
        if not isinstance(value, str) or not value:
            continue
        target = Path(value).expanduser()
        if not target.is_absolute():
            target = ctx.cwd / target
        target = target.resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return (
                f"path '{value}' is outside the agent workspace ({root}); "
                "change permissions.workspace or ask the user"
            )
    return None
