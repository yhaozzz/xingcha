"""Command-line interface."""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

from . import __version__
from .config import ConfigError, dump_config, load_config
from .core.agent import Agent
from .core.llm import LLM
from .core.permissions import PermissionManager
from .core.session import Session
from .ui.banner import paint_gradient, render_banner
from .ui.console import UI


HELP_TEXT = """\
commands:
  /help      show this help
  /exit      leave the session
  /clear     wipe the conversation history
  /compact   force context compaction now
  /trace     show the session event log, usage and tool timings
  /todos     show the current todo list

While running: type 停止 (or stop) to interrupt; /next <text> queues a new
turn; any other text is a steering reminder delivered on the next step.

anything else is sent to the agent as a task.
"""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xingcha",
        description="星槎 Xingcha — a self-contained autonomous agent for Anthropic- and OpenAI-compatible endpoints.",
    )
    parser.add_argument(
        "task", nargs="*", help="task to run once; omit to start interactive mode"
    )
    parser.add_argument("-c", "--config", metavar="PATH", help="config file path")
    parser.add_argument("-m", "--model", help="override model name")
    parser.add_argument("--base-url", help="override API base URL")
    parser.add_argument(
        "--protocol",
        choices=["anthropic", "openai"],
        help="API protocol",
    )
    parser.add_argument(
        "--permission", choices=["ask", "auto", "deny", "plan"], help="permission mode"
    )
    parser.add_argument("--profile", metavar="NAME", help="config profile to apply")
    parser.add_argument(
        "--dump-config",
        action="store_true",
        help="print the resolved config (secrets masked) and exit",
    )
    parser.add_argument(
        "--yes", action="store_true", help="shorthand for --permission auto"
    )
    parser.add_argument(
        "--resume",
        nargs="?",
        const="latest",
        metavar="SESSION_ID",
        help="resume a session (default: most recent)",
    )
    parser.add_argument(
        "--fork",
        nargs="?",
        const="latest",
        metavar="SESSION_ID",
        help="fork a session into a new one (default: most recent)",
    )
    parser.add_argument(
        "--show-trace",
        nargs="?",
        const="latest",
        metavar="SESSION_ID",
        help="print a session trace report and exit",
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="full-screen Textual UI (requires the tui extra)",
    )
    parser.add_argument("--cwd", help="working directory for the agent")
    parser.add_argument("--no-color", action="store_true", help="disable colors")
    parser.add_argument("--version", action="version", version=f"xingcha {__version__}")
    return parser


def _banner(cfg, cwd: Path, session: Session, ui: UI) -> None:
    if sys.stdout.isatty() and cfg.ui.banner:
        art = render_banner(cfg.ui.text, font=cfg.ui.font)
        if art:
            print(paint_gradient(art, ui.color))
            print()
    print(f"  星槎 {__version__}  ·  自主智能体")
    print(f"  模型    {cfg.provider.model}")
    print(f"  接口    {cfg.provider.base_url}")
    print(f"  目录    {cwd}")
    print(f"  权限    {cfg.permissions.mode}   · 输入 /help 查看命令，/exit 退出")
    if session.messages:
        print(f"  恢复    {session.id} ({len(session.messages)} 条消息)")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    args = _parser().parse_args(argv)

    if args.show_trace:
        try:
            trace_session = Session.load(args.show_trace)
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"xingcha: cannot load session: {exc}", file=sys.stderr)
            return 2
        print(trace_session.trace_report())
        return 0

    permission_mode = "auto" if args.yes else args.permission
    try:
        cfg = load_config(
            args.config,
            base_url=args.base_url,
            model=args.model,
            permission_mode=permission_mode,
            profile=args.profile,
            protocol=args.protocol,
            require_api_key=not args.dump_config,
        )
    except ConfigError as exc:
        print(f"xingcha: {exc}", file=sys.stderr)
        return 2

    if args.dump_config:
        print(dump_config(cfg))
        return 0

    cwd = Path(args.cwd).expanduser().resolve() if args.cwd else Path.cwd()

    session: Session | None = None
    if args.fork:
        try:
            base = Session.load(args.fork)
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"xingcha: cannot fork: {exc}", file=sys.stderr)
            return 2
        session = base.fork()
        saved_cwd = Path(base.cwd)
        if saved_cwd.is_dir():
            cwd = saved_cwd
    elif args.resume:
        try:
            session = Session.load(args.resume)
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"xingcha: cannot resume: {exc}", file=sys.stderr)
            if args.resume != "latest":
                return 2
        if session is not None:
            saved_cwd = Path(session.cwd)
            if saved_cwd.is_dir():
                cwd = saved_cwd
            else:
                print(
                    f"xingcha: saved working directory {saved_cwd} no longer "
                    f"exists; using {cwd}",
                    file=sys.stderr,
                )
    if session is None:
        session = Session.new(cwd)

    if args.tui:
        if args.task:
            print("xingcha: --tui is interactive; omit the task argument", file=sys.stderr)
            return 2
        if not sys.stdout.isatty():
            print("xingcha: --tui requires an interactive terminal", file=sys.stderr)
            return 2
        try:
            from .ui.tui import run_tui
        except ImportError as exc:
            print(f"xingcha: {exc}", file=sys.stderr)
            return 2
        return run_tui(cfg, cwd, session)

    ui = UI(
        color=(not args.no_color) and sys.stdout.isatty(),
        interactive=sys.stdin.isatty(),
    )
    agent = Agent(
        config=cfg,
        llm=LLM(cfg.provider),
        session=session,
        permissions=PermissionManager(
            cfg.permissions.mode,
            ui,
            allow=cfg.permissions.allow,
            deny=cfg.permissions.deny,
        ),
        ui=ui,
        cwd=cwd,
    )

    task = " ".join(args.task).strip()
    try:
        if task:
            agent.reset_cancel()
            try:
                agent.run(task)
            except KeyboardInterrupt:
                ui.flush_stream()
                ui.warn("interrupted")
                return 130
            return 0

        _banner(cfg, cwd, session, ui)
        return _repl(agent, ui, session)
    finally:
        agent.close()


def _repl(agent: Agent, ui: UI, session: Session) -> int:
    worker: threading.Thread | None = None

    def run_task(text: str) -> None:
        try:
            agent.run(text)
        except Exception as exc:
            ui.error(str(exc))
        finally:
            ui.flush_stream()

    while True:
        busy = worker is not None and worker.is_alive()
        prompt = "\n[运行中] › " if busy else "\n› "
        try:
            line = input(prompt).strip()
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            if busy:
                agent.cancel()
                ui.warn("正在停止…")
            else:
                print()
            continue
        if not line:
            continue

        if busy:
            lowered = line.lower()
            if lowered in ("停止", "stop", "/stop"):
                agent.cancel()
                ui.warn("正在停止…")
            elif lowered.startswith("/next "):
                queued = line[6:].strip()
                if queued:
                    agent.followup(queued)
                    ui.info(f"已排队为下一轮任务：{queued}")
                else:
                    ui.warn("用法：/next 下一轮的任务")
            elif lowered in ("/exit", "/quit", "/q"):
                agent.cancel()
                if worker is not None:
                    worker.join(timeout=5)
                break
            else:
                agent.submit(line)
                ui.info("已作为补充提醒排队，将在下一步传给模型。")
            continue

        worker = None
        if line.startswith("/"):
            command = line.split()[0].lower()
            if command in ("/exit", "/quit", "/q"):
                break
            if command == "/help":
                print(HELP_TEXT)
            elif command == "/clear":
                if ui.confirm("Clear conversation history?") == "yes":
                    session.clear()
                    session.save()
                    ui.info("cleared")
            elif command == "/compact":
                if agent.force_compact():
                    ui.info("compacted")
                else:
                    ui.warn("nothing to compact")
            elif command == "/trace":
                for trace_line in session.trace_lines():
                    print(trace_line)
            elif command == "/todos":
                if not session.todos:
                    ui.info("(no todos)")
                for item in session.todos:
                    mark = {
                        "pending": "[ ]",
                        "in_progress": "[~]",
                        "completed": "[x]",
                    }.get(item.get("status"), "[ ]")
                    print(f"  {mark} {item.get('content', '')}")
            else:
                ui.warn(f"unknown command: {command}  (/help)")
            continue

        agent.reset_cancel()
        ui.info(
            "运行中：停止 中断；/next 下一轮任务；其它文字作为补充提醒"
        )
        worker = threading.Thread(target=run_task, args=(line,), daemon=True)
        worker.start()

    if worker is not None and worker.is_alive():
        agent.cancel()
        worker.join(timeout=5)
    session.save()
    ui.info(f"session saved: {session.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
