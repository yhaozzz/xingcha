"""Shell execution tool."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

from .registry import tool
from ..errors import ToolError
from ..util import cap

MAX_OUTPUT_CHARS = 30_000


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


def _kill_tree(proc) -> None:
    """Kill the shell and its children (a plain kill can orphan the child)."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except OSError:
            pass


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

    if getattr(ctx, "cancel_requested", lambda: False)():
        raise ToolError("canceled by user", code="CANCELLED")

    popen_kwargs = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(workdir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **popen_kwargs,
        )
    except FileNotFoundError as exc:
        return f"Error: shell executable not found: {exc}"
    except OSError as exc:
        return f"Error: cannot run command: {exc}"

    deadline = time.time() + seconds
    cancelled = False
    timed_out = False
    while True:
        try:
            stdout_bytes, stderr_bytes = proc.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if getattr(ctx, "cancel_requested", lambda: False)():
                cancelled = True
                _kill_tree(proc)
                try:
                    stdout_bytes, stderr_bytes = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    stdout_bytes, stderr_bytes = b"", b""
                break
            if time.time() >= deadline:
                timed_out = True
                _kill_tree(proc)
                try:
                    stdout_bytes, stderr_bytes = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    stdout_bytes, stderr_bytes = b"", b""
                break

    if cancelled:
        raise ToolError("canceled by user", code="CANCELLED")
    if timed_out:
        return f"Error: command timed out after {seconds}s and was killed."

    stdout = _decode(stdout_bytes)
    stderr = _decode(stderr_bytes)
    parts: list[str] = []
    if stdout.strip():
        parts.append(stdout.rstrip())
    if stderr.strip():
        parts.append("[stderr]\n" + stderr.rstrip())
    body = "\n".join(parts) if parts else "(no output)"
    return f"exit code: {proc.returncode}\n{cap(body, MAX_OUTPUT_CHARS)}"
