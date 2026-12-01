"""File tools: read_file, write_file and edit_file."""

from __future__ import annotations

from pathlib import Path

from ..util import cap
from .paths import resolve
from .registry import tool

MAX_READ_CHARS = 60_000


def _read_raw(path: Path) -> str:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read()


def _write_raw(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(text)


@tool(
    "read_file",
    "Read a file from disk. Returns numbered lines. Use offset/limit for large "
    "files. Always read a file before editing it.",
    {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path (absolute, or relative to the working directory).",
            },
            "offset": {
                "type": "integer",
                "description": "0-based line offset to start from. Default 0.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of lines to return. Default 2000.",
            },
        },
        "required": ["path"],
    },
    read_only=True,
    concurrency_safe=True,
)
def read_file(ctx, path: str, offset: int = 0, limit: int = 2000) -> str:
    target = resolve(ctx, path)
    if not target.exists():
        return f"Error: file not found: {target}"
    if target.is_dir():
        return f"Error: {target} is a directory; use list_dir or glob."
    if target.stat().st_size > 20_000_000:
        return f"Error: file is larger than 20 MB: {target}"

    try:
        text = _read_raw(target)
    except OSError as exc:
        return f"Error: cannot read {target}: {exc}"

    lines = text.splitlines()
    total = len(lines)
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), 10_000))
    chunk = lines[offset: offset + limit]

    if not chunk:
        if total == 0:
            return f"{target} (0 bytes)"
        return f"Error: offset {offset} is beyond end of file ({total} lines)."

    rendered = "\n".join(
        f"{offset + index + 1}\t{line[:2000]}"
        for index, line in enumerate(chunk)
    )
    header = (
        f"{target}  (lines {offset + 1}-{offset + len(chunk)} of {total}"
        f"{', CRLF' if chr(13) in text[:2000] else ''})"
    )
    if offset + len(chunk) < total:
        rendered += f"\n... [{total - offset - len(chunk)} more lines; use offset]"
    return cap(f"{header}\n{rendered}", MAX_READ_CHARS)


@tool(
    "write_file",
    "Write (create or overwrite) a whole file. Parent directories are created. "
    "Prefer edit_file for small changes to existing files.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path."},
            "content": {"type": "string", "description": "Full file content."},
        },
        "required": ["path", "content"],
    },
)
def write_file(ctx, path: str, content: str) -> str:
    target = resolve(ctx, path)
    if target.is_dir():
        return f"Error: {target} is a directory."
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_raw(target, content)
    except OSError as exc:
        return f"Error: cannot write {target}: {exc}"
    return f"Wrote {len(content.encode('utf-8'))} bytes to {target}"


@tool(
    "edit_file",
    "Replace an exact substring in a file. old_string must match the file "
    "content exactly (indentation included) and must be unique unless "
    "replace_all is true. Preserves the file's line endings.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path."},
            "old_string": {
                "type": "string",
                "description": "Exact text to replace (must occur in the file).",
            },
            "new_string": {
                "type": "string",
                "description": "Replacement text.",
            },
            "replace_all": {
                "type": "boolean",
                "description": "Replace every occurrence. Default false.",
            },
        },
        "required": ["path", "old_string", "new_string"],
    },
)
def edit_file(
    ctx, path: str, old_string: str, new_string: str, replace_all: bool = False
) -> str:
    target = resolve(ctx, path)
    if not target.is_file():
        return f"Error: file not found: {target}"
    if old_string == "":
        return "Error: old_string must not be empty."

    try:
        raw = _read_raw(target)
    except OSError as exc:
        return f"Error: cannot read {target}: {exc}"

    crlf = "\r\n" in raw
    newline = "\r\n" if crlf else "\n"
    text = raw.replace("\r\n", "\n") if crlf else raw
    old = old_string.replace("\r\n", "\n") if crlf else old_string
    new = new_string.replace("\r\n", "\n") if crlf else new_string

    occurrences = text.count(old)
    if occurrences == 0:
        return (
            "Error: old_string not found in the file. Read the file and copy "
            "the exact text, including indentation."
        )
    if occurrences > 1 and not replace_all:
        return (
            f"Error: old_string appears {occurrences} times. Add more "
            "surrounding context to make it unique, or pass replace_all=true."
        )

    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    if crlf:
        updated = updated.replace("\n", newline)
    try:
        _write_raw(target, updated)
    except OSError as exc:
        return f"Error: cannot write {target}: {exc}"

    count = occurrences if replace_all else 1
    return f"Edited {target}: replaced {count} occurrence(s)."
