"""Shell execution tool."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .registry import tool
from ..util import cap

MAX_OUTPUT_CHARS = 30_000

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


def _shell_program(ctx) -> str:
    program = ctx.config.shell.program
    if program == "auto":
        return "powershell" if os.name == "nt" else "bash"
    return program


def _wrap(program: str, command: str) -> list[str]:
    if program == "powershell":
        prefix = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            "$OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
        )
        body = f"{prefix}{command}\nif ($LASTEXITCODE -ne $null) {{ exit $LASTEXITCODE }}"
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", body]
    return ["bash", "-lc", command]


def _decode(data: bytes) -> str:
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("gbk", errors="replace")


@tool(
    "bash",
    "Execute a shell command and return its output and exit code. Windows uses "
    "PowerShell by default. Prefer non-interactive commands; do not start "
    "long-running servers or interactive programs.",
    {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Command to execute."},
            "timeout": {
                "type": "integer",
                "description": "Timeout in seconds. Default from config (120).",
            },
            "cwd": {
                "type": "string",
                "description": "Working directory. Default: the agent's working directory.",
            },
        },
        "required": ["command"],
    },
)
def bash(
    ctx, command: str, timeout: int | None = None, cwd: str | None = None
) -> str:
    if not command.strip():
        return "Error: empty command."

    danger = _dangerous(command)
    if danger:
        return (
            f"Error: refusing to run a potentially destructive command "
            f"({danger}). If this is intended, ask the user to run it manually."
        )

    program = _shell_program(ctx)
    argv = _wrap(program, command)

    workdir = ctx.cwd
    if cwd:
        candidate = Path(cwd).expanduser()
        if not candidate.is_absolute():
            candidate = ctx.cwd / candidate
        workdir = candidate.resolve()
    if not Path(workdir).is_dir():
        return f"Error: working directory does not exist: {workdir}"

    seconds = int(timeout or ctx.config.shell.timeout)
    seconds = max(1, min(seconds, 3600))

    try:
        proc = subprocess.run(
            argv,
            cwd=str(workdir),
            capture_output=True,
            timeout=seconds,
        )
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {seconds}s and was killed."
    except FileNotFoundError as exc:
        return f"Error: shell executable not found: {exc}"
    except OSError as exc:
        return f"Error: cannot run command: {exc}"

    stdout = _decode(proc.stdout)
    stderr = _decode(proc.stderr)
    parts: list[str] = []
    if stdout.strip():
        parts.append(stdout.rstrip())
    if stderr.strip():
        parts.append("[stderr]\n" + stderr.rstrip())
    body = "\n".join(parts) if parts else "(no output)"
    return f"exit code: {proc.returncode}\n{cap(body, MAX_OUTPUT_CHARS)}"
