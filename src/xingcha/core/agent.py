"""The agent loop: call the model, execute tools, feed results back."""

from __future__ import annotations

import json
from pathlib import Path

from ..config import Config
from ..errors import LLMError
from ..tools import REGISTRY, schemas
from ..ui.console import UI
from ..util import cap
from .compact import compact_now, maybe_compact
from .llm import LLM
from .permissions import PermissionManager
from .prompt import build_system_prompt
from .session import Session

MAX_TOOL_RESULT_CHARS = 50_000
MAX_SUBAGENT_RESULT_CHARS = 20_000


class Agent:
    """One agent instance. Owns its message history and runs the tool loop.

    It doubles as the execution context passed to tool handlers: tools use
    ``ctx.cwd``, ``ctx.config``, ``ctx.ui``, ``ctx.session``, ``ctx.llm``,
    ``ctx.depth`` and ``ctx.spawn_subagent(...)``.
    """

    def __init__(
        self,
        config: Config,
        llm: LLM,
        session: Session,
        permissions: PermissionManager,
        ui: UI,
        cwd: Path | None = None,
        depth: int = 0,
        persist: bool = True,
        stream_ui: bool = True,
    ):
        self.config = config
        self.llm = llm
        self.session = session
        self.permissions = permissions
        self.ui = ui
        self.cwd = Path(cwd) if cwd is not None else Path(session.cwd)
        self.depth = depth
        self.persist = persist
        self.stream_ui = stream_ui
        self.system = build_system_prompt(
            self.cwd, config.agent.system_prompt_extra, subagent=depth > 0
        )
        self.tools = schemas(exclude={"task"} if depth >= 2 else None)

    # -- main loop -------------------------------------------------------
    def run(self, user_input: str) -> str:
        self.session.messages.append({"role": "user", "content": user_input})
        if not self.session.title:
            self.session.title = " ".join(user_input.split())[:80]

        final_text = ""
        for _turn in range(1, self.config.agent.max_turns + 1):
            if maybe_compact(self):
                self._save()

            try:
                message = self.llm.stream(
                    self.system,
                    self.session.messages,
                    self.tools,
                    on_text=self.ui.stream_text if self.stream_ui else None,
                )
            except LLMError as exc:
                self.ui.flush_stream()
                self.ui.error(str(exc))
                if "Content Exists Risk" in str(exc):
                    self.ui.warn(
                        "服务端内容风控拦截了这次请求。若会话历史里有敏感/新闻类内容，"
                        "输入 /clear 清空历史后再试，或开一个新会话。"
                    )
                if self.session.messages and self.session.messages[-1].get("role") == "user":
                    self.session.messages.append(
                        {"role": "assistant", "content": "[request failed]"}
                    )
                self._save()
                return final_text or str(exc)
            finally:
                self.ui.flush_stream()

            content = self._serialize(message.content)
            self.session.messages.append({"role": "assistant", "content": content})

            tool_uses = [
                block
                for block in message.content
                if getattr(block, "type", None) == "tool_use"
            ]
            texts = [
                block.text
                for block in message.content
                if getattr(block, "type", None) == "text" and block.text.strip()
            ]
            if texts:
                final_text = "\n".join(texts)

            if not tool_uses:
                break

            results = [self._execute_tool(block) for block in tool_uses]
            self.session.messages.append({"role": "user", "content": results})
            self._save()
        else:
            self.ui.warn(
                f"stopped after max_turns={self.config.agent.max_turns}; "
                "raise agent.max_turns in config.toml to go further"
            )

        self._save()
        return final_text

    # -- tool execution --------------------------------------------------
    def _execute_tool(self, block) -> dict:
        name = getattr(block, "name", "")
        args = block.input if isinstance(getattr(block, "input", None), dict) else {}
        tool = REGISTRY.get(name)
        is_error = False

        if tool is None:
            out = f"Error: unknown tool '{name}'."
            is_error = True
            self.ui.tool_end(out, True)
        else:
            self.ui.tool_start(name, args)
            if not tool.read_only and not self.permissions.allow(name, args):
                out = (
                    "Permission denied by the user. Do not retry; ask the user "
                    "how to proceed."
                )
                is_error = True
            else:
                try:
                    out = tool.handler(self, **args)
                except TypeError as exc:
                    out = f"Error: bad arguments for {name}: {exc}"
                    is_error = True
                except Exception as exc:  # a broken tool must not kill the run
                    out = f"Error: {type(exc).__name__}: {exc}"
                    is_error = True
            if not isinstance(out, str):
                out = json.dumps(out, ensure_ascii=False, indent=1)
            self.ui.tool_end(out, is_error)

        result: dict = {
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": cap(out, MAX_TOOL_RESULT_CHARS),
        }
        if is_error:
            result["is_error"] = True
        return result

    @staticmethod
    def _serialize(blocks) -> list[dict]:
        """Convert API blocks to plain dicts for replaying as history."""
        serialized: list[dict] = []
        for block in blocks:
            kind = getattr(block, "type", None)
            if kind == "text":
                serialized.append({"type": "text", "text": block.text})
            elif kind == "tool_use":
                serialized.append(
                    {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                )
            elif kind == "thinking":
                signature = getattr(block, "signature", "")
                if signature and getattr(block, "thinking", ""):
                    serialized.append(
                        {
                            "type": "thinking",
                            "thinking": block.thinking,
                            "signature": signature,
                        }
                    )
            # redacted_thinking and unknown block types are dropped
        if not serialized:
            serialized.append({"type": "text", "text": "(no content)"})
        return serialized

    # -- subagents -------------------------------------------------------
    def spawn_subagent(self, description: str, prompt: str) -> str:
        if self.depth >= 2:
            return "Error: subagent depth limit reached."
        self.ui.info(f"↳ subagent: {description}")
        sub_session = Session.new(self.cwd)
        sub_session.title = description
        sub_agent = Agent(
            config=self.config,
            llm=self.llm,
            session=sub_session,
            permissions=self.permissions,
            ui=self.ui,
            cwd=self.cwd,
            depth=self.depth + 1,
            persist=False,
            stream_ui=False,
        )
        try:
            result = sub_agent.run(prompt)
        except Exception as exc:
            return f"Subagent failed: {type(exc).__name__}: {exc}"
        self.ui.info(f"↰ subagent done: {description}")
        return (
            f"Subagent '{description}' finished.\n\n"
            + cap(result.strip() or "(no output)", MAX_SUBAGENT_RESULT_CHARS)
        )

    # -- persistence -----------------------------------------------------
    def _save(self) -> None:
        if not self.persist:
            return
        try:
            self.session.save()
        except OSError as exc:
            self.ui.warn(f"could not save session: {exc}")

    # -- misc ------------------------------------------------------------
    def force_compact(self) -> bool:
        return compact_now(self)
