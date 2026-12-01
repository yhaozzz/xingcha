"""Session persistence.

Every session is a JSON file under ~/.xingcha/sessions/<id>.json holding the
full message history plus todos, so a run can be resumed later.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4


SESSIONS_DIR = Path.home() / ".xingcha" / "sessions"


@dataclass
class Session:
    id: str
    cwd: str
    created: str
    title: str = ""
    messages: list = field(default_factory=list)
    todos: list = field(default_factory=list)

    @classmethod
    def new(cls, cwd: Path | str) -> "Session":
        return cls(
            id=uuid4().hex[:12],
            cwd=str(Path(cwd).resolve()),
            created=datetime.now().isoformat(timespec="seconds"),
        )

    @property
    def path(self) -> Path:
        return SESSIONS_DIR / f"{self.id}.json"

    def save(self) -> None:
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    @classmethod
    def load(cls, ref: str) -> "Session":
        if ref in ("", "latest"):
            path = _latest_path()
        else:
            candidate = Path(ref).expanduser()
            path = candidate if candidate.is_file() else SESSIONS_DIR / f"{ref}.json"
        if not path.is_file():
            raise FileNotFoundError(f"no session found for {ref!r} ({path})")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read session {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"malformed session file: {path}")
        return cls(
            id=str(data.get("id") or path.stem),
            cwd=str(data.get("cwd") or Path.cwd()),
            created=str(data.get("created") or ""),
            title=str(data.get("title") or ""),
            messages=list(data.get("messages") or []),
            todos=list(data.get("todos") or []),
        )


def _latest_path() -> Path:
    if not SESSIONS_DIR.is_dir():
        raise FileNotFoundError(f"no sessions yet ({SESSIONS_DIR})")
    files = sorted(
        (p for p in SESSIONS_DIR.glob("*.json") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not files:
        raise FileNotFoundError(f"no sessions yet ({SESSIONS_DIR})")
    return files[0]
