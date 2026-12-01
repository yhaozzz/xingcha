"""Project instruction files (XINGCHA.md / AGENTS.md).

Collected from the working directory and up to four ancestors. The nearest
files are appended last so they take precedence in the system prompt.
"""

from __future__ import annotations

from pathlib import Path


NAMES = ("XINGCHA.md", "AGENTS.md")
MAX_CHARS = 32_000


def load_project_instructions(
    cwd: Path, *, max_dirs: int = 5
) -> tuple[str, list[Path]]:
    collected: list[tuple[Path, str]] = []
    current = Path(cwd).resolve()
    for _ in range(max_dirs):
        for name in NAMES:
            path = current / name
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if text:
                collected.append((path, text))
        parent = current.parent
        if parent == current:
            break
        current = parent

    if not collected:
        return "", []
    collected.reverse()  # ancestors first, nearest cwd last

    chunks: list[str] = []
    used: list[Path] = []
    total = 0
    for path, text in collected:
        if total >= MAX_CHARS:
            break
        remaining = MAX_CHARS - total
        if len(text) > remaining:
            text = text[:remaining].rstrip() + "\n\n… [truncated]"
        chunks.append(f"### {path}\n\n{text}")
        used.append(path)
        total += len(text)
    return "\n\n".join(chunks), used
