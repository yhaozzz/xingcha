"""Filesystem discovery tools: list_dir, glob and grep."""

from __future__ import annotations

import glob as globmod
import os
import re
from pathlib import Path

from ..util import cap
from .paths import display, resolve
from .registry import tool

MAX_GREP_CHARS = 50_000
MAX_GREP_FILE_BYTES = 2_000_000
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".eggs",
    "dist", "build",
}


def _iter_files(root: Path):
    if root.is_file():
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        for filename in sorted(filenames):
            yield Path(dirpath) / filename


@tool(
    "list_dir",
    "List the entries of a directory (directories end with '/').",
    {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Directory path. Default '.'.",
            }
        },
    },
    read_only=True,
    concurrency_safe=True,
)
def list_dir(ctx, path: str = ".") -> str:
    target = resolve(ctx, path)
    if not target.exists():
        return f"Error: directory not found: {target}"
    if not target.is_dir():
        return f"Error: {target} is not a directory."
    try:
        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except OSError as exc:
        return f"Error: cannot list {target}: {exc}"

    lines = []
    for entry in entries[:500]:
        try:
            if entry.is_dir():
                lines.append(f"{entry.name}/")
            else:
                lines.append(f"{entry.name}  ({entry.stat().st_size} bytes)")
        except OSError:
            lines.append(entry.name)
    if len(entries) > 500:
        lines.append(f"... ({len(entries) - 500} more entries)")
    return "\n".join(lines) if lines else f"{target} is empty."


@tool(
    "glob",
    "Find files by glob pattern, e.g. '**/*.py'. Returns matching paths.",
    {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "Glob pattern, e.g. '**/*.py' or 'src/*.ts'.",
            },
            "path": {
                "type": "string",
                "description": "Base directory. Default '.'.",
            },
        },
        "required": ["pattern"],
    },
    read_only=True,
    concurrency_safe=True,
)
def glob_tool(ctx, pattern: str, path: str = ".") -> str:
    base = resolve(ctx, path)
    if not base.is_dir():
        return f"Error: base directory not found: {base}"
    try:
        matches = [
            Path(match)
            for match in globmod.glob(str(base / pattern), recursive=True)
        ]
    except OSError as exc:
        return f"Error: bad glob pattern: {exc}"

    files = sorted(match for match in matches if match.is_file())
    if not files:
        return "No files matched."
    lines = [display(item, ctx.cwd) for item in files[:300]]
    if len(files) > 300:
        lines.append(f"... ({len(files) - 300} more files)")
    return cap("\n".join(lines), 30_000)


@tool(
    "grep",
    "Search file contents with a regular expression. Returns file:line matches. "
    "Skips heavy directories (.git, node_modules, .venv, ...) and binary files.",
    {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "Python regular expression.",
            },
            "path": {
                "type": "string",
                "description": "File or directory to search. Default '.'.",
            },
            "glob_filter": {
                "type": "string",
                "description": "Only search files whose name matches this glob, e.g. '*.py'.",
            },
            "case_insensitive": {
                "type": "boolean",
                "description": "Case-insensitive matching. Default false.",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum matching lines to return. Default 100.",
            },
        },
        "required": ["pattern"],
    },
    read_only=True,
    concurrency_safe=True,
)
def grep(
    ctx,
    pattern: str,
    path: str = ".",
    glob_filter: str | None = None,
    case_insensitive: bool = False,
    max_results: int = 100,
) -> str:
    root = resolve(ctx, path)
    if not root.exists():
        return f"Error: path not found: {root}"
    try:
        regex = re.compile(pattern, re.IGNORECASE if case_insensitive else 0)
    except re.error as exc:
        return f"Error: bad regex: {exc}"

    limit = max(1, min(int(max_results or 100), 500))
    hits: list[str] = []
    for file_path in _iter_files(root):
        if glob_filter and not file_path.match(glob_filter):
            continue
        try:
            if file_path.stat().st_size > MAX_GREP_FILE_BYTES:
                continue
            with file_path.open("rb") as fh:
                head = fh.read(2048)
            if b"\x00" in head:
                continue
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                shown = line.strip()
                if len(shown) > 300:
                    shown = shown[:299] + "…"
                hits.append(f"{display(file_path, ctx.cwd)}:{number}: {shown}")
                if len(hits) >= limit:
                    break
        if len(hits) >= limit:
            break

    if not hits:
        return "No matches."
    body = "\n".join(hits)
    if len(hits) >= limit:
        body += f"\n... [stopped at max_results={limit}]"
    return cap(body, MAX_GREP_CHARS)
