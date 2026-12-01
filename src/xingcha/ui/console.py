"""Terminal UI: streaming output, tool rendering, permission prompts."""

from __future__ import annotations

import json
import sys
import threading


def _short(text: str, limit: int = 120) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def describe(name: str, args: dict) -> str:
    """One-line human summary of a tool call."""
    try:
        if name in ("read_file", "write_file", "edit_file", "list_dir"):
            return _short(args.get("path", ""))
        if name == "bash":
            return _short(args.get("command", ""), 160)
        if name in ("grep", "glob"):
            target = args.get("path", ".")
            return _short(f"{args.get('pattern', '')}  in {target}", 160)
        if name == "web_fetch":
            return _short(args.get("url", ""), 160)
        if name == "task":
            return _short(args.get("description", ""))
        if name == "workflow":
            return _short(args.get("name", ""))
        if name == "skill":
            return _short(args.get("name", ""))
        if name == "board":
            detail = args.get("title") or args.get("item_id") or ""
            return _short(f"{args.get('action', '')} {detail}".strip())
        if name == "todo_write":
            return f"{len(args.get('todos') or [])} item(s)"
        return _short(json.dumps(args, ensure_ascii=False))
    except Exception:
        return ""


class UI:
    def __init__(self, color: bool = True, interactive: bool = True):
        self.color = color
        self.interactive = interactive
        self._streamed = False
        self._lock = threading.RLock()

    # -- styling ---------------------------------------------------------
    def _paint(self, code: str, text: str) -> str:
        if not self.color:
            return text
        return f"\033[{code}m{text}\033[0m"

    def dim(self, text: str) -> str:
        return self._paint("90", text)

    # -- streaming -------------------------------------------------------
    def stream_text(self, text: str) -> None:
        with self._lock:
            self._streamed = True
            sys.stdout.write(text)
            sys.stdout.flush()

    def flush_stream(self) -> None:
        with self._lock:
            if self._streamed:
                sys.stdout.write("\n")
                sys.stdout.flush()
                self._streamed = False

    # -- messages --------------------------------------------------------
    def info(self, text: str) -> None:
        with self._lock:
            self.flush_stream()
            print(self.dim(text))

    def warn(self, text: str) -> None:
        with self._lock:
            self.flush_stream()
            print(self._paint("33", text))

    def error(self, text: str) -> None:
        with self._lock:
            self.flush_stream()
            print(self._paint("31", text), file=sys.stderr)

    # -- tool rendering --------------------------------------------------
    def tool_start(self, name: str, args: dict) -> None:
        with self._lock:
            self.flush_stream()
            badge = self._paint("36", f"⏺ {name}")
            detail = describe(name, args)
            print(f"\n{badge}{('  ' + detail) if detail else ''}")

    def tool_end(self, result: str, is_error: bool) -> None:
        with self._lock:
            text = str(result).rstrip("\n")
            lines = text.splitlines() or [""]
            style = "31" if is_error else "90"
            for line in lines[:8]:
                if len(line) > 160:
                    line = line[:159] + "…"
                print("  " + self._paint(style, line))
            if len(lines) > 8:
                print("  " + self.dim(f"… (+{len(lines) - 8} lines)"))

    # -- permission prompt -----------------------------------------------
    def confirm(self, question: str) -> str:
        """Return 'yes', 'no' or 'always'."""
        with self._lock:
            self.flush_stream()
            if not self.interactive:
                self.warn("(non-interactive input: denied — rerun with --yes to allow)")
                return "no"
            prompt = (
                f"\n{self._paint('33', '? ' + question)}"
                "  [y]es / [n]o / [a]lways for this tool: "
            )
            try:
                answer = input(prompt).strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                return "no"
            if answer in ("", "y", "yes"):
                return "yes"
            if answer in ("a", "always"):
                return "always"
            return "no"
