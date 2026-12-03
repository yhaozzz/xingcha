"""Event-sourced session persistence.

A session is an append-only JSONL event log under
``~/.xingcha/sessions/<id>.jsonl``. Model-visible messages and the todo list are
projections of the log; the log is the source of truth. Failed model attempts
are recorded as ``assistant/attempt`` events but never enter model history.
Old JSON snapshots remain readable and are migrated to JSONL on the next save.
"""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4


SESSIONS_DIR = Path.home() / ".xingcha" / "sessions"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Session:
    """A session event log plus its message and todo projections."""

    def __init__(
        self,
        id: str,
        cwd: str,
        created: str,
        events: list[dict] | None = None,
        *,
        flushed: int = 0,
    ):
        self.id = id
        self.cwd = cwd
        self.created = created
        self.events: list[dict] = list(events or [])
        self._flushed = flushed
        self._messages: list[dict] | None = None
        self._todos: list[dict] | None = None

    # -- lifecycle -------------------------------------------------------
    @classmethod
    def new(cls, cwd: Path | str) -> "Session":
        session = cls(
            id=uuid4().hex[:12],
            cwd=str(Path(cwd).resolve()),
            created=_now(),
        )
        session._append(
            "session/start",
            id=session.id,
            cwd=session.cwd,
            created=session.created,
        )
        return session

    def fork(self) -> "Session":
        """Copy this session's history into a new session with a new id."""
        child = Session(id=uuid4().hex[:12], cwd=self.cwd, created=_now())
        child._append(
            "session/start",
            id=child.id,
            cwd=child.cwd,
            created=child.created,
        )
        child._append("session/fork", source=self.id, inherited_events=len(self.events))
        for event in self.events:
            if event.get("type") == "session/start":
                continue
            copied = {
                key: copy.deepcopy(value)
                for key, value in event.items()
                if key != "seq"
            }
            copied["seq"] = len(child.events) + 1
            child.events.append(copied)
        child._invalidate()
        return child

    # -- projections -----------------------------------------------------
    @property
    def messages(self) -> list[dict]:
        if self._messages is None:
            self._messages = derive_messages(self.events)
        return self._messages

    @property
    def todos(self) -> list[dict]:
        if self._todos is None:
            self._todos = derive_todos(self.events)
        return self._todos

    @property
    def title(self) -> str:
        for message in self.messages:
            if message.get("role") == "user" and isinstance(message.get("content"), str):
                return " ".join(message["content"].split())[:80]
        return ""

    # -- appends ---------------------------------------------------------
    def _invalidate(self) -> None:
        self._messages = None
        self._todos = None

    def _append(self, type_: str, **payload) -> dict:
        event = {
            "seq": len(self.events) + 1,
            "time": _now(),
            "type": type_,
            **payload,
        }
        self.events.append(event)
        self._invalidate()
        return event

    def append_user_message(self, content: str) -> None:
        self._append("user/message", content=content)

    def append_steer(self, content: str) -> None:
        """A message the user sent while the agent was already running."""
        self._append("user/steer", content=content)

    def append_assistant_message(
        self,
        content: list[dict],
        usage: dict | None = None,
        model: str = "",
    ) -> None:
        self._append(
            "assistant/message",
            content=copy.deepcopy(content),
            usage=usage or {},
            model=model,
        )

    def append_tool_result(
        self,
        tool_use_id: str,
        name: str,
        content: str,
        is_error: bool,
        duration_ms: int,
    ) -> None:
        self._append(
            "tool/result",
            tool_use_id=tool_use_id,
            name=name,
            content=content,
            is_error=is_error,
            duration_ms=duration_ms,
        )

    def append_attempt(
        self, error: str, code: str = "LLM_ERROR", model: str = ""
    ) -> None:
        self._append("assistant/attempt", error=error, code=code, model=model)

    def append_event(self, type_: str, **payload) -> dict:
        """Append a custom event for extensions such as workflows."""
        return self._append(type_, **payload)

    def replace_messages(
        self, messages: list[dict], reason: str = "replace", **extra
    ) -> None:
        self._append(
            "messages/replace",
            messages=copy.deepcopy(messages),
            reason=reason,
            **extra,
        )

    def set_todos(self, todos: list[dict]) -> None:
        self._append("todos/replace", todos=copy.deepcopy(todos))

    def clear(self) -> None:
        self._append("messages/replace", messages=[], reason="clear")
        self._append("todos/replace", todos=[])

    # -- persistence -----------------------------------------------------
    @property
    def path(self) -> Path:
        return SESSIONS_DIR / f"{self.id}.jsonl"

    def save(self) -> None:
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        if self._flushed >= len(self.events):
            return
        path = self.path
        needs_newline = False
        if path.exists() and path.stat().st_size:
            with path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                needs_newline = fh.read(1) != b"\n"
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            if needs_newline:
                fh.write("\n")
            for event in self.events[self._flushed:]:
                line = json.dumps(event, ensure_ascii=False)
                line = line.encode("utf-8", "replace").decode("utf-8")
                fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._flushed = len(self.events)

    @classmethod
    def load(cls, ref: str) -> "Session":
        if ref in ("", "latest"):
            path = _latest_path()
        else:
            candidate = Path(ref).expanduser()
            if candidate.is_file():
                path = candidate
            else:
                path = SESSIONS_DIR / f"{ref}.jsonl"
                if not path.is_file():
                    legacy = SESSIONS_DIR / f"{ref}.json"
                    if legacy.is_file():
                        path = legacy
        if not path.is_file():
            raise FileNotFoundError(f"no session found for {ref!r} ({path})")
        if path.suffix == ".jsonl":
            return cls._load_jsonl(path)
        return cls._load_legacy_json(path)

    @classmethod
    def _load_jsonl(cls, path: Path) -> "Session":
        events: list[dict] = []
        try:
            with path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict) and event.get("type"):
                        events.append(event)
        except OSError as exc:
            raise ValueError(f"cannot read session {path}: {exc}") from exc
        if not events:
            raise ValueError(f"malformed session file: {path}")
        for index, event in enumerate(events, 1):
            event["seq"] = index
        start = next(
            (event for event in events if event.get("type") == "session/start"),
            {},
        )
        return cls(
            id=str(start.get("id") or path.stem),
            cwd=str(start.get("cwd") or Path.cwd()),
            created=str(start.get("created") or ""),
            events=events,
            flushed=len(events),
        )

    @classmethod
    def _load_legacy_json(cls, path: Path) -> "Session":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read session {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"malformed session file: {path}")
        session = cls(
            id=str(data.get("id") or path.stem),
            cwd=str(data.get("cwd") or Path.cwd()),
            created=str(data.get("created") or ""),
        )
        session._append(
            "session/start", id=session.id, cwd=session.cwd, created=session.created
        )
        messages = list(data.get("messages") or [])
        if messages:
            session._append("messages/replace", messages=messages, reason="legacy")
        todos = list(data.get("todos") or [])
        if todos:
            session._append("todos/replace", todos=todos)
        session._flushed = 0  # write a fresh .jsonl on the next save
        return session

    # -- diagnostics -----------------------------------------------------
    def trace_lines(self) -> list[str]:
        lines = []
        for event in self.events:
            kind = event.get("type", "?")
            seq = event.get("seq", 0)
            clock = str(event.get("time", ""))[11:19]
            if kind == "user/message":
                detail = f"user: {str(event.get('content', ''))[:70]}"
            elif kind == "assistant/message":
                usage = event.get("usage") or {}
                detail = f"assistant: {len(event.get('content') or [])} block(s)"
                if usage:
                    detail += (
                        f" · in={usage.get('input_tokens', '?')}"
                        f" out={usage.get('output_tokens', '?')}"
                    )
                    cache = usage.get("cache_read_input_tokens")
                    if cache:
                        detail += f" cache_read={cache}"
                if event.get("model"):
                    detail += f" · {event['model']}"
            elif kind == "tool/result":
                status = "error" if event.get("is_error") else "ok"
                detail = (
                    f"{event.get('name', '?')} {status} "
                    f"{event.get('duration_ms', 0)}ms"
                )
            elif kind == "user/steer":
                detail = f"steer: {str(event.get('content', ''))[:70]}"
            elif kind == "inbox/claimed":
                items = ", ".join(str(item) for item in event.get("items") or [])
                detail = (
                    f"inbox claimed ({event.get('target', '?')}): {items[:70]}"
                )
            elif kind == "run/cancelled":
                detail = "run cancelled by user"
            elif kind == "assistant/attempt":
                detail = (
                    f"failed [{event.get('code', '?')}] "
                    f"{str(event.get('error', ''))[:70]}"
                )
            elif kind == "messages/replace":
                detail = (
                    f"view replaced ({event.get('reason', '?')}), "
                    f"{len(event.get('messages') or [])} message(s)"
                )
            elif kind == "todos/replace":
                detail = f"todos updated ({len(event.get('todos') or [])})"
            elif kind == "workflow/start":
                detail = (
                    f"workflow {event.get('name', '?')!r} "
                    f"({len(event.get('steps') or [])} step(s))"
                )
            elif kind == "workflow/step":
                detail = (
                    f"step {event.get('index', '?')} {event.get('title', '?')!r} "
                    f"{event.get('status', '?')} ({event.get('chars', 0)} chars)"
                )
            elif kind == "workflow/end":
                detail = (
                    f"workflow {event.get('name', '?')!r} "
                    f"{event.get('status', '?')}"
                )
            elif kind == "session/start":
                detail = f"session {event.get('id', '?')} cwd={event.get('cwd', '?')}"
            elif kind == "session/fork":
                detail = f"forked from {event.get('source', '?')}"
            else:
                detail = json.dumps(
                    {
                        key: value
                        for key, value in event.items()
                        if key not in ("seq", "time", "type")
                    },
                    ensure_ascii=False,
                )[:70]
            lines.append(f"{seq:>3} {clock} {kind:<18} {detail}")
        return lines

    def trace_report(self) -> str:
        """Human-readable trace including a one-line session summary."""
        header = (
            f"session {self.id} · {len(self.events)} event(s) · "
            f"{len(self.messages)} message(s) · cwd {self.cwd}"
        )
        return "\n".join([header, *self.trace_lines()])


def derive_messages(events: list[dict]) -> list[dict]:
    """Project model-visible messages from the event log."""
    messages: list[dict] = []
    pending: list[dict] = []

    def flush_results() -> None:
        if pending:
            messages.append({"role": "user", "content": list(pending)})
            pending.clear()

    for event in events:
        kind = event.get("type")
        if kind == "user/message":
            flush_results()
            messages.append({"role": "user", "content": event.get("content", "")})
        elif kind == "assistant/message":
            flush_results()
            messages.append(
                {
                    "role": "assistant",
                    "content": copy.deepcopy(event.get("content") or []),
                }
            )
        elif kind == "tool/result":
            result = {
                "type": "tool_result",
                "tool_use_id": event.get("tool_use_id", ""),
                "content": event.get("content", ""),
            }
            if event.get("is_error"):
                result["is_error"] = True
            pending.append(result)
        elif kind == "user/steer":
            text = str(event.get("content", ""))
            if pending:
                pending.append({"type": "text", "text": text})
            elif messages and messages[-1].get("role") == "user":
                last = messages[-1]
                content = last.get("content")
                if isinstance(content, str):
                    last["content"] = content + "\n\n" + text
                elif isinstance(content, list):
                    content.append({"type": "text", "text": text})
                else:
                    messages.append({"role": "user", "content": text})
            else:
                messages.append({"role": "user", "content": text})
        elif kind == "messages/replace":
            flush_results()
            messages = copy.deepcopy(event.get("messages") or [])
    flush_results()
    return messages


def derive_todos(events: list[dict]) -> list[dict]:
    todos: list[dict] = []
    for event in events:
        if event.get("type") == "todos/replace":
            todos = copy.deepcopy(event.get("todos") or [])
    return todos


def _latest_path() -> Path:
    if not SESSIONS_DIR.is_dir():
        raise FileNotFoundError(f"no sessions yet ({SESSIONS_DIR})")
    files = [
        path
        for path in SESSIONS_DIR.iterdir()
        if path.is_file() and path.suffix in (".jsonl", ".json")
    ]
    if not files:
        raise FileNotFoundError(f"no sessions yet ({SESSIONS_DIR})")
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0]
