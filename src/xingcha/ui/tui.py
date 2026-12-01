"""Full-screen Textual UI (optional dependency).

Install with ``uv sync --extra tui``. The agent runs in a worker thread while
the UI renders a scrollable transcript, a status bar and a permission modal.
"""

from __future__ import annotations

import threading
from pathlib import Path

try:
    from rich.text import Text
    from textual import work
    from textual.app import App, ComposeResult
    from textual.containers import Horizontal, Vertical
    from textual.screen import ModalScreen
    from textual.widgets import Button, Footer, Header, Input, RichLog, Static
except ImportError as exc:  # pragma: no cover - depends on optional extra
    raise ImportError(
        "TUI requires the optional dependency: uv sync --extra tui "
        "(or pip install 'xingcha[tui]')"
    ) from exc

from ..config import Config
from ..core.agent import Agent
from ..core.llm import LLM
from ..core.permissions import PermissionManager
from ..core.session import Session
from .console import describe


class TuiUI:
    """UI implementation that forwards agent output to the Textual app."""

    color = False
    interactive = True

    def __init__(self, app: "XingchaTUI"):
        self.app = app
        self._buffer: list[str] = []

    def _write(self, text: str, style: str | None = None) -> None:
        try:
            self.app.call_from_thread(self.app.write_log, text, style)
        except RuntimeError:
            try:
                self.app.write_log(text, style)
            except Exception:
                pass

    def stream_text(self, text: str) -> None:
        self._buffer.append(text)

    def flush_stream(self) -> None:
        if not self._buffer:
            return
        text = "".join(self._buffer)
        self._buffer.clear()
        self._write(text)

    def info(self, text: str) -> None:
        self.flush_stream()
        self._write(text, "dim")

    def warn(self, text: str) -> None:
        self.flush_stream()
        self._write(text, "yellow")

    def error(self, text: str) -> None:
        self.flush_stream()
        self._write(text, "red")

    def tool_start(self, name: str, args: dict) -> None:
        self.flush_stream()
        detail = describe(name, args)
        self._write(f"\n⏺ {name}{('  ' + detail) if detail else ''}")

    def tool_end(self, result: str, is_error: bool) -> None:
        text = str(result).rstrip("\n")
        lines = text.splitlines() or [""]
        style = "red" if is_error else "dim"
        for line in lines[:8]:
            self._write("  " + line[:160], style)
        if len(lines) > 8:
            self._write(f"  … (+{len(lines) - 8} lines)", "dim")

    def confirm(self, question: str) -> str:
        holder: dict = {}
        done = threading.Event()
        try:
            self.app.call_from_thread(
                self.app.ask_confirm, question, holder, done
            )
            done.wait(timeout=600)
        except RuntimeError:
            return "no"
        return holder.get("answer", "no")


class ConfirmScreen(ModalScreen[str]):
    BINDINGS = [
        ("y", "answer('yes')", "Yes"),
        ("n", "answer('no')", "No"),
        ("a", "answer('always')", "Always"),
        ("escape", "answer('no')", "No"),
    ]

    def __init__(self, question: str):
        super().__init__()
        self.question = question

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Static(self.question, id="confirm-question")
            with Horizontal(id="confirm-buttons"):
                yield Button("Yes", id="yes", variant="success")
                yield Button("No", id="no", variant="error")
                yield Button("Always", id="always", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id or "no")

    def action_answer(self, answer: str) -> None:
        self.dismiss(answer)


class XingchaTUI(App):
    TITLE = "星槎 · Xingcha"
    CSS = """
    #log {
        height: 1fr;
        border: round $accent;
        padding: 0 1;
    }
    #input { dock: bottom; }
    ConfirmScreen {
        align: center middle;
        background: $background 60%;
    }
    #confirm-dialog {
        width: 70%;
        height: auto;
        padding: 1 2;
        background: $surface;
        border: round $accent;
    }
    #confirm-buttons { height: auto; }
    #confirm-buttons Button { margin: 0 1 0 0; }
    """

    def __init__(self, cfg: Config, cwd: Path, session: Session):
        super().__init__()
        self.cfg = cfg
        self.cwd = Path(cwd)
        self.session = session
        self.ui: TuiUI | None = None
        self.agent: Agent | None = None
        self._busy = False
        self._confirm_waiters: list[tuple[dict, threading.Event]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield RichLog(id="log", markup=False, wrap=True)
        yield Input(placeholder="输入任务，/exit 退出", id="input")
        yield Footer()

    def on_mount(self) -> None:
        self.ui = TuiUI(self)
        self.agent = Agent(
            config=self.cfg,
            llm=LLM(self.cfg.provider),
            session=self.session,
            permissions=PermissionManager(
                self.cfg.permissions.mode,
                self.ui,
                allow=self.cfg.permissions.allow,
                deny=self.cfg.permissions.deny,
            ),
            ui=self.ui,
            cwd=self.cwd,
        )
        self.write_log(
            f"星槎 · {self.cfg.provider.protocol} · {self.cfg.provider.model}"
        )
        self.write_log(f"cwd {self.cwd} · 权限 {self.cfg.permissions.mode}")
        self.write_log("输入任务；/help 帮助，/exit 退出")
        self.query_one("#input", Input).focus()

    def write_log(self, text: str, style: str | None = None) -> None:
        log = self.query_one("#log", RichLog)
        if style:
            log.write(Text(str(text), style=style))
        else:
            log.write(str(text))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        if text in ("/exit", "/quit", "/q"):
            self.exit()
            return
        if text == "/help":
            self.write_log("/exit  /clear  /trace  /help")
            return
        if text == "/clear":
            self.session.clear()
            self.session.save()
            self.write_log("cleared")
            return
        if text == "/trace":
            for line in self.session.trace_lines():
                self.write_log(line)
            return
        if self._busy:
            self.write_log("busy: wait for the current task", "yellow")
            return
        self._busy = True
        self.write_log(f"\n› {text}")
        self.run_task(text)

    @work(thread=True, exclusive=True)
    def run_task(self, text: str) -> None:
        try:
            if self.agent is not None:
                self.agent.run(text)
        except Exception as exc:
            try:
                self.call_from_thread(self.write_log, f"error: {exc}", "red")
            except RuntimeError:
                pass
        finally:
            self._busy = False

    def ask_confirm(self, question: str, holder: dict, done: threading.Event) -> None:
        waiter = (holder, done)
        self._confirm_waiters.append(waiter)

        def finish(answer) -> None:
            holder["answer"] = answer or "no"
            if waiter in self._confirm_waiters:
                self._confirm_waiters.remove(waiter)
            done.set()

        self.push_screen(ConfirmScreen(question), finish)

    def on_unmount(self) -> None:
        for holder, done in list(self._confirm_waiters):
            holder["answer"] = "no"
            done.set()
        self._confirm_waiters.clear()
        if self.agent is not None:
            self.agent.close()


def run_tui(cfg: Config, cwd: Path, session: Session) -> int:
    XingchaTUI(cfg, cwd, session).run()
    return 0
