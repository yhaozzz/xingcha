"""Path helpers shared by filesystem tools."""

from __future__ import annotations

from pathlib import Path


def resolve(ctx, path: str) -> Path:
    """Resolve *path* against the agent's working directory."""
    candidate = Path(str(path)).expanduser()
    if not candidate.is_absolute():
        candidate = ctx.cwd / candidate
    return candidate.resolve()


def display(path: Path, cwd: Path) -> str:
    """Show *path* relative to *cwd* when possible."""
    try:
        return str(path.relative_to(cwd))
    except ValueError:
        return str(path)
