"""Full-screen Textual UI (optional dependency).

Install with ``uv sync --extra tui``. The agent runs in a worker thread while
the UI renders a styled transcript, a live status bar and a permission modal.
"""

from __future__ import annotations

import datetime as _dt
import threading
from pathlib import Path

try:
    from rich.rule import Rule
    from rich.text import Text
    from rich.theme import Theme
    from textual import events, work
    from textual.app import App, ComposeResult
    from textual.containers import Horizontal, Vertical
    from textual.screen import ModalScreen
    from textual.widgets import Button, Footer, Header, RichLog, Static, TextArea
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
from .banner import render_ascii
from .clipboard import copy_to_system_clipboard
from .console import describe
from .markdown import render_assistant


TEXT = "#334155"
DIM = "#94a3b8"
MUTED = "#94a3b8"
ACCENT = "#a78bfa"
CYAN = "#0ea5e9"
LAVENDER = "#8b5cf6"
MINT = "#2dd4bf"
AMBER = "#f59e0b"
RED = "#f43f5e"
PINK = "#a78bfa"
USER_COLOR = "#6366f1"

ASSISTANT_STYLE = TEXT
USER_STYLE = f"bold {USER_COLOR}"
TOOL_STYLE = f"bold {CYAN}"
RESULT_STYLE = DIM
ERROR_STYLE = f"bold {RED}"
INFO_STYLE = f"italic {DIM}"

_GRADIENT_STOPS = ((139, 92, 246), (56, 189, 248), (45, 212, 191))

_MARKDOWN_THEME = Theme(
    {
        "markdown.code": "bold #0f766e on #e6f0ee",
        "markdown.code_block": "#1f2937 on #f0f6f4",
        "markdown.block_quote": "italic #64748b",
        "markdown.link": "underline #6366f1",
        "markdown.h1": "bold #0f766e",
        "markdown.h2": "bold #0f766e",
        "markdown.h3": "bold #334155",
        "markdown.item.bullet": "bold #a78bfa",
        "markdown.item.number": "bold #a78bfa",
        "markdown.hr": "#cbd5e1",
    },
    inherit=True,
)


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _gradient(count: int) -> list[str]:
    if count <= 1:
        return [LAVENDER]
    colors = []
    for index in range(count):
        t = index / (count - 1)
        if t <= 0.5:
            rgb = _lerp(_GRADIENT_STOPS[0], _GRADIENT_STOPS[1], t * 2)
        else:
            rgb = _lerp(_GRADIENT_STOPS[1], _GRADIENT_STOPS[2], (t - 0.5) * 2)
        colors.append("#%02x%02x%02x" % rgb)
    return colors


class TuiUI:
    """UI implementation that forwards agent output to the Textual app."""

    color = False
    interactive = True

    def __init__(self, app: "XingchaTUI"):
        self.app = app
        self._buffer: list[str] = []

    def _write(self, content, style: str | None = None) -> None:
        try:
            self.app.call_from_thread(self.app.write_log, content, style)
        except RuntimeError:
            try:
                self.app.write_log(content, style)
            except Exception:
                pass

    def stream_text(self, text: str) -> None:
        self._buffer.append(text)

    def flush_stream(self) -> None:
        if not self._buffer:
            return
        text = "".join(self._buffer)
        self._buffer.clear()
        self.app._last_assistant_text = text
        self._write(render_assistant(text))

    def info(self, text: str) -> None:
        self.flush_stream()
        self._write(Text(str(text), style=INFO_STYLE))

    def warn(self, text: str) -> None:
        self.flush_stream()
        self._write(Text(str(text), style=f"italic {AMBER}"))

    def error(self, text: str) -> None:
        self.flush_stream()
        self._write(Text(str(text), style=ERROR_STYLE))

    def tool_start(self, name: str, args: dict) -> None:
        self.flush_stream()
        detail = describe(name, args)
        line = Text()
        line.append("⏺ ", style=TOOL_STYLE)
        line.append(name, style=TOOL_STYLE)
        if detail:
            line.append("  " + detail, style=DIM)
        self._write(line)

    def tool_end(self, result: str, is_error: bool) -> None:
        text = str(result).rstrip("\n")
        lines = text.splitlines() or [""]
        style = ERROR_STYLE if is_error else RESULT_STYLE
        for line in lines[:8]:
            self._write(Text("  " + line[:160], style=style))
        if len(lines) > 8:
            self._write(Text(f"  … (+{len(lines) - 8} lines)", style=INFO_STYLE))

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


class PromptArea(TextArea):
    """Multiline prompt: Enter submits, Shift+Enter / Ctrl+J inserts a newline."""

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            self.app.submit_input()
            return
        if event.key in ("shift+enter", "ctrl+j"):
            event.stop()
            event.prevent_default()
            self.insert("\n")
            return
        await super()._on_key(event)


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
            yield Static("权限确认", id="confirm-title")
            yield Static(self.question, id="confirm-question")
            with Horizontal(id="confirm-buttons"):
                yield Button("允许", id="yes", variant="success")
                yield Button("拒绝", id="no", variant="error")
                yield Button("总是允许", id="always", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id or "no")

    def action_answer(self, answer: str) -> None:
        self.dismiss(answer)


class XingchaTUI(App):
    TITLE = "星槎 · Xingcha"
    SUB_TITLE = "autonomous agent"
    BINDINGS = [
        ("ctrl+q", "quit", "Quit"),
        ("ctrl+l", "clear_log", "Clear"),
        ("ctrl+up", "previous_question", "Prev Q"),
        ("ctrl+down", "next_question", "Next Q"),
        ("f2", "copy_selection", "Copy"),
        ("f3", "toggle_native_selection", "Native select"),
    ]
    CSS = """
    Screen {
        background: #f8fafc;
        color: #334155;
    }
    Header {
        background: #f1f5f9;
        color: #6366f1;
        text-style: bold;
    }
    Footer {
        background: #f1f5f9;
        color: #94a3b8;
    }
    #log {
        height: 1fr;
        min-height: 0;
        margin: 1 2 0 2;
        padding: 1 3;
        background: #ffffff;
        border: round #e2e8f0;
    }
    #bottom-panel {
        height: auto;
        background: #fbfdfc;
        border-top: solid #e2e8f0;
        padding: 0 2;
    }
    #status {
        height: 1;
        padding: 0 1;
        background: #fbfdfc;
        color: #64748b;
    }
    #input-hint {
        height: 1;
        padding: 0 1;
        color: #94a3b8;
    }
    #input-row {
        height: 4;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #ffffff;
        border: round #e2e8f0;
    }
    #prompt {
        width: 3;
        content-align: center middle;
        color: #a78bfa;
    }
    #input {
        border: none;
        background: #ffffff;
        color: #334155;
        width: 1fr;
        height: 1fr;
    }
    ConfirmScreen {
        align: center middle;
        background: #0f172a 30%;
    }
    #confirm-dialog {
        width: 64;
        height: auto;
        padding: 2 3;
        background: #ffffff;
        border: round #ddd6fe;
    }
    #confirm-title {
        color: #7c3aed;
        text-style: bold;
        padding-bottom: 1;
    }
    #confirm-question {
        color: #475569;
        padding-bottom: 1;
    }
    #confirm-buttons {
        height: auto;
    }
    #confirm-buttons Button {
        margin-right: 1;
    }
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
        self._question_marks: list[int] = []
        self._last_assistant_text = ""
        self._native_selection = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield RichLog(id="log", markup=False, wrap=True)
        with Vertical(id="bottom-panel"):
            yield Static("", id="status")
            yield Static(
                "Enter 发送 · Shift+Enter/Ctrl+J 换行 · "
                "F2 复制 · F3 终端选区 · 停止 /next",
                id="input-hint",
            )
            with Horizontal(id="input-row"):
                yield Static("›", id="prompt")
                yield PromptArea(
                    id="input",
                    placeholder="输入任务，/help 查看命令，/exit 退出",
                    show_line_numbers=False,
                )
        yield Footer()

    def on_mount(self) -> None:
        try:
            self.console.push_theme(_MARKDOWN_THEME)
        except Exception:
            pass
        try:
            self.theme = "textual-light"
        except Exception:
            pass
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
        self._write_banner()
        self._refresh_status(busy=False)
        self.query_one("#input", PromptArea).focus()

    def _write_banner(self) -> None:
        art = render_ascii("XINGCHA", "slant")
        if art:
            lines = art.splitlines()
            for line, color in zip(lines, _gradient(len(lines))):
                self.write_log(Text(line, style=color))
        title = Text()
        title.append("  星槎 ", style=f"bold {LAVENDER}")
        title.append("· ", style=MUTED)
        title.append(self.cfg.provider.protocol, style=CYAN)
        title.append(" · ", style=MUTED)
        title.append(self.cfg.provider.model, style=MINT)
        title.append(f"   cwd {self.cwd}", style=MUTED)
        self.write_log(title)
        self.write_log(
            Text(
                "  输入任务，/help 帮助，/exit 退出",
                style=INFO_STYLE,
            )
        )

    def _refresh_status(self, busy: bool) -> None:
        status = Text()
        status.append("● ", style=AMBER if busy else MINT)
        status.append("working…" if busy else "idle", style=DIM)
        status.append("   ·   ", style=MUTED)
        status.append(
            f"{self.cfg.provider.protocol} · {self.cfg.provider.model}",
            style=CYAN,
        )
        status.append("   ·   ", style=MUTED)
        status.append(f"perm {self.cfg.permissions.mode}", style=LAVENDER)
        status.append("   ·   ", style=MUTED)
        status.append(str(self.cwd), style=MUTED)
        if self._native_selection:
            status.append("   ·   终端选区", style=f"bold {AMBER}")
        try:
            self.query_one("#status", Static).update(status)
        except Exception:
            pass

    def write_log(self, content, style: str | None = None) -> None:
        log = self.query_one("#log", RichLog)
        if isinstance(content, str):
            log.write(Text(content, style=style) if style else content)
        else:
            log.write(content)

    def action_clear_log(self) -> None:
        self.query_one("#log", RichLog).clear()

    def action_toggle_native_selection(self) -> None:
        self._native_selection = not self._native_selection
        driver = self._driver
        try:
            if driver is None:
                return
            if self._native_selection:
                driver._disable_mouse_support()
                self.notify(
                    "终端选区模式：正常拖选，点击取消；Ctrl+Shift+C 复制；F3 返回"
                )
            else:
                driver._enable_mouse_support()
                self.notify("已返回应用鼠标模式")
        except Exception:
            self.notify("该终端不支持切换鼠标模式")
        self._refresh_status(busy=self._busy)

    def on_click(self, event: events.Click) -> None:
        # Textual only clears on an exact down/up match; a tiny pointer jitter
        # would otherwise leave the selection behind. Single clicks clear;
        # double/triple clicks are left alone (they select words/lines).
        if event.chain == 1:
            self.clear_selection()

    def action_copy_selection(self) -> None:
        selected = ""
        try:
            selected = self.screen.get_selected_text() or ""
        except Exception:
            selected = ""
        text = selected.strip()
        if not text:
            text = self._last_assistant_text.strip()
        if not text:
            self.notify("没有可复制的内容")
            return
        self.copy_to_clipboard(text)
        copy_to_system_clipboard(text)
        self.notify("已复制")

    def _transcript_text(self) -> str:
        parts = []
        for message in self.session.messages:
            role = message.get("role")
            content = message.get("content")
            if role == "user" and isinstance(content, str):
                parts.append("你: " + content)
            elif role == "assistant":
                for block in content or []:
                    if isinstance(block, dict) and block.get("type") == "text":
                        text = str(block.get("text", "")).strip()
                        if text:
                            parts.append(text)
        return "\n\n".join(parts)

    def submit_input(self) -> None:
        area = self.query_one("#input", PromptArea)
        text = area.text.strip()
        area.text = ""
        if not text:
            return
        self._handle_input(text)

    def _handle_input(self, text: str) -> None:
        if self._busy:
            lowered = text.lower()
            if lowered in ("停止", "stop", "/stop"):
                if self.agent is not None:
                    self.agent.cancel()
                self.write_log(Text("正在停止…", style=f"italic {AMBER}"))
            elif lowered.startswith("/next "):
                queued = text[6:].strip()
                if queued:
                    if self.agent is not None:
                        self.agent.followup(queued)
                    self.write_log(
                        Text("已排队为下一轮任务：" + queued, style=INFO_STYLE)
                    )
                else:
                    self.write_log(
                        Text("用法：/next 下一轮的任务", style=INFO_STYLE)
                    )
            elif lowered in ("/exit", "/quit", "/q"):
                if self.agent is not None:
                    self.agent.cancel()
                self.exit()
            else:
                if self.agent is not None:
                    self.agent.submit(text)
                self.write_log(
                    Text(
                        "已作为补充提醒排队，将在下一步传给模型：" + text,
                        style=INFO_STYLE,
                    )
                )
            return

        if text in ("/exit", "/quit", "/q"):
            self.exit()
            return
        if text == "/help":
            self.write_log(
                Text(
                    "/exit 退出   /clear 清空会话   /trace 轨迹   "
                    "/copy 复制最近回复   /copy all 复制全文   "
                    "ctrl+↑/↓ 提问跳转   F3 终端选区   Esc 取消选区   "
                    "运行中：停止 中断，/next 排到下一轮，其它文字作为补充提醒",
                    style=INFO_STYLE,
                )
            )
            return
        if text == "/clear":
            self.session.clear()
            self.session.save()
            self.write_log(Text("会话已清空", style=INFO_STYLE))
            return
        if text == "/trace":
            for line in self.session.trace_lines():
                self.write_log(Text(line, style=RESULT_STYLE))
            return
        if text.lower().startswith("/copy"):
            if text.lower() == "/copy all":
                all_text = self._transcript_text()
                if all_text.strip():
                    self.copy_to_clipboard(all_text)
                    copy_to_system_clipboard(all_text)
                    self.notify("已复制全文")
                else:
                    self.notify("没有可复制的内容")
            else:
                self.action_copy_selection()
            return
        if self.agent is not None:
            self.agent.reset_cancel()
        self._busy = True
        self._write_question(text)
        self._refresh_status(busy=True)
        self.run_task(text)

    def _write_question(self, text: str) -> None:
        log = self.query_one("#log", RichLog)
        self.write_log(Text(""))
        self._question_marks.append(len(log.lines))
        number = len(self._question_marks)
        clock = _dt.datetime.now().strftime("%H:%M")
        self.write_log(
            Rule(
                Text(f" Q{number} · {clock} ", style=f"bold {USER_COLOR}"),
                characters="─",
                style="#cbd5e1",
                align="left",
            )
        )
        line = Text()
        line.append("▍ ", style=ACCENT)
        line.append("› ", style=LAVENDER)
        line.append(text, style=USER_STYLE)
        self.write_log(line)

    def _jump_question(self, direction: int) -> None:
        if not self._question_marks:
            return
        log = self.query_one("#log", RichLog)
        current = float(log.scroll_y)
        marks = self._question_marks
        if direction < 0:
            earlier = [mark for mark in marks if mark < current - 1]
            target = earlier[-1] if earlier else marks[0]
        else:
            later = [mark for mark in marks if mark > current + 1]
            target = later[0] if later else marks[-1]
        log.scroll_to(y=max(0, target), animate=True)

    def action_previous_question(self) -> None:
        self._jump_question(-1)

    def action_next_question(self) -> None:
        self._jump_question(1)

    @work(thread=True, exclusive=True)
    def run_task(self, text: str) -> None:
        try:
            if self.agent is not None:
                self.agent.run(text)
        except Exception as exc:
            try:
                self.call_from_thread(
                    self.write_log, f"error: {exc}", ERROR_STYLE
                )
            except RuntimeError:
                pass
        finally:
            self._busy = False
            try:
                self.call_from_thread(self._refresh_status, False)
            except RuntimeError:
                pass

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
