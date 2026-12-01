"""The agent loop: call the model, execute tools, feed results back."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..config import Config
from ..errors import LLMError, ToolError
from ..tools import (
    POST_EXECUTE_HOOKS,
    PRE_EXECUTE_HOOKS,
    REGISTRY,
    Tool,
    validate_args,
)
from ..ui.console import UI
from ..util import cap
from .board import TaskBoard
from .compact import compact_now, maybe_compact
from .instructions import load_project_instructions
from .llm import LLM
from .mcp import MCPManager
from .permissions import PermissionManager
from .prompt import build_system_prompt
from .session import Session
from .skills import discover_skills, format_skill_list

MAX_TOOL_RESULT_CHARS = 50_000
MAX_SUBAGENT_RESULT_CHARS = 20_000
MAX_STEP_RESULT_CHARS = 12_000
MAX_WORKFLOW_STEPS = 8
MAX_PARALLEL_TOOLS = 4


class Agent:
    """One agent instance. Owns its session and runs the tool loop.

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
        board: TaskBoard | None = None,
        mcp: MCPManager | None = None,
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
        self.board = board if board is not None else TaskBoard()
        self.skills = discover_skills(self.cwd)
        instructions, _instruction_paths = load_project_instructions(self.cwd)
        self.system = build_system_prompt(
            self.cwd,
            config.agent.system_prompt_extra,
            subagent=depth > 0,
            project_notes=instructions,
            skills=format_skill_list(self.skills),
        )
        self._owns_mcp = False
        if mcp is not None:
            self.mcp = mcp
        elif depth == 0:
            mcp_config = getattr(config, "mcp", None)
            servers = getattr(mcp_config, "servers", {}) if mcp_config else {}
            if servers:
                self.mcp = MCPManager(servers, warn=ui.warn)
                self._owns_mcp = True
            else:
                self.mcp = None
        else:
            self.mcp = None

        self.tool_table: dict[str, Tool] = dict(REGISTRY)
        if self.mcp is not None:
            self.tool_table.update(self.mcp.tools)
        excluded = {"task", "workflow"} if depth >= 2 else set()
        self.tools = [
            {
                "name": item.name,
                "description": item.description,
                "input_schema": item.schema,
            }
            for name, item in self.tool_table.items()
            if name not in excluded
        ]
    # -- main loop -------------------------------------------------------
    def run(self, user_input: str) -> str:
        self.session.append_user_message(user_input)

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
                self.session.append_attempt(
                    str(exc), code="LLM_ERROR", model=self.llm.model
                )
                # Keep the message history alternating for the endpoint; the
                # attempt event above remains the auditable record.
                self.session.append_assistant_message(
                    [{"type": "text", "text": "[request failed]"}],
                    model=self.llm.model,
                )
                self._save()
                return final_text or str(exc)
            finally:
                self.ui.flush_stream()

            content = self._serialize(message.content)
            self.session.append_assistant_message(
                content,
                usage=self._usage_dict(message),
                model=self.llm.model,
            )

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

            self._execute_batch(tool_uses)
            self._save()
        else:
            self.ui.warn(
                f"stopped after max_turns={self.config.agent.max_turns}; "
                "raise agent.max_turns in config.toml to go further"
            )

        self._save()
        return final_text

    # -- tool execution --------------------------------------------------
    def _execute_batch(self, tool_uses) -> None:
        tools = [self.tool_table.get(block.name) for block in tool_uses]
        can_parallelize = (
            len(tool_uses) > 1
            and all(
                tool is not None and tool.read_only and tool.concurrency_safe
                for tool in tools
            )
        )
        if can_parallelize:
            self._execute_parallel(tool_uses)
            return
        for block in tool_uses:
            self._execute_one(block)

    def _execute_one(self, block) -> dict:
        name = getattr(block, "name", "")
        args = block.input if isinstance(getattr(block, "input", None), dict) else {}
        tool = self.tool_table.get(name)
        self.ui.tool_start(name, args)
        started = time.perf_counter()
        out, is_error, _code = self._invoke(tool, name, args, ask_permission=True)
        duration_ms = int((time.perf_counter() - started) * 1000)
        self.ui.tool_end(out, is_error)
        return self._record_tool_result(block, name, out, is_error, duration_ms)

    def _execute_parallel(self, tool_uses) -> None:
        outcomes: list[tuple[str, bool, int] | None] = [None] * len(tool_uses)

        def work(index: int, block) -> None:
            tool = self.tool_table.get(block.name)
            args = block.input if isinstance(block.input, dict) else {}
            started = time.perf_counter()
            out, is_error, _code = self._invoke(
                tool, block.name, args, ask_permission=False
            )
            outcomes[index] = (
                out,
                is_error,
                int((time.perf_counter() - started) * 1000),
            )

        with ThreadPoolExecutor(
            max_workers=min(MAX_PARALLEL_TOOLS, len(tool_uses))
        ) as pool:
            futures = [
                pool.submit(work, index, block)
                for index, block in enumerate(tool_uses)
            ]
            for future in futures:
                future.result()

        for block, outcome in zip(tool_uses, outcomes):
            if outcome is None:
                outcome = ("Error [TOOL_ERROR]: no result", True, 0)
            out, is_error, duration_ms = outcome
            args = block.input if isinstance(block.input, dict) else {}
            self.ui.tool_start(block.name, args)
            self.ui.tool_end(out, is_error)
            self._record_tool_result(
                block, block.name, out, is_error, duration_ms
            )

    def _invoke(
        self, tool, name: str, args: dict, *, ask_permission: bool
    ) -> tuple[str, bool, str]:
        """Validate and run one tool; UI-free so it is safe in worker threads."""
        if tool is None:
            return f"Error [UNKNOWN_TOOL]: unknown tool '{name}'.", True, "UNKNOWN_TOOL"
        try:
            validate_args(tool, args)
            for hook in PRE_EXECUTE_HOOKS:
                denial = hook(self, tool, args)
                if denial:
                    raise ToolError(str(denial), code="POLICY_DENIED")
            if (
                ask_permission
                and not tool.read_only
                and not self.permissions.allow(name, args)
            ):
                raise ToolError(
                    "Permission denied by the user. Do not retry; ask the user "
                    "how to proceed.",
                    code="APPROVAL_REJECTED",
                )
            out = tool.handler(self, **args)
            if not isinstance(out, str):
                out = json.dumps(out, ensure_ascii=False, indent=1)
            for hook in POST_EXECUTE_HOOKS:
                replacement = hook(self, tool, args, out, False)
                if isinstance(replacement, str):
                    out = replacement
            return out, False, ""
        except ToolError as exc:
            return f"Error [{exc.code}]: {exc}", True, exc.code
        except TypeError as exc:
            return (
                f"Error [INVALID_ARGS]: bad arguments for {name}: {exc}",
                True,
                "INVALID_ARGS",
            )
        except Exception as exc:  # a broken tool must not kill the run
            return (
                f"Error [TOOL_ERROR]: {type(exc).__name__}: {exc}",
                True,
                "TOOL_ERROR",
            )

    def _record_tool_result(
        self,
        block,
        name: str,
        out: str,
        is_error: bool,
        duration_ms: int,
    ) -> dict:
        capped = cap(out, MAX_TOOL_RESULT_CHARS)
        self.session.append_tool_result(
            block.id, name, capped, is_error, duration_ms
        )
        result: dict = {
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": capped,
        }
        if is_error:
            result["is_error"] = True
        return result

    @staticmethod
    def _usage_dict(message) -> dict:
        usage = getattr(message, "usage", None)
        if usage is None:
            return {}
        data: dict = {}
        for key in (
            "input_tokens",
            "output_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
        ):
            value = getattr(usage, key, None)
            if isinstance(value, int):
                data[key] = value
        return data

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
    def _run_subagent(self, prompt: str) -> str:
        sub_session = Session.new(self.cwd)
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
            board=self.board,
            mcp=self.mcp,
        )
        return sub_agent.run(prompt)

    def spawn_subagent(self, description: str, prompt: str) -> str:
        if self.depth >= 2:
            return "Error: subagent depth limit reached."
        self.ui.info(f"↳ subagent: {description}")
        try:
            result = self._run_subagent(prompt)
        except Exception as exc:
            return f"Subagent failed: {type(exc).__name__}: {exc}"
        self.ui.info(f"↰ subagent done: {description}")
        return (
            f"Subagent '{description}' finished.\n\n"
            + cap(result.strip() or "(no output)", MAX_SUBAGENT_RESULT_CHARS)
        )

    def run_workflow(
        self, name: str, steps: list, parallel: bool = False
    ) -> str:
        """Run ordered subagent steps and return a combined report."""
        if self.depth >= 2:
            return "Error: workflow depth limit reached."
        if not isinstance(steps, list) or not steps:
            return "Error: workflow needs at least one step."
        if len(steps) > MAX_WORKFLOW_STEPS:
            return f"Error: at most {MAX_WORKFLOW_STEPS} steps per workflow."
        cleaned: list[tuple[str, str]] = []
        for index, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                return f"Error: step {index} must be an object."
            title = str(step.get("title", "")).strip() or f"step {index}"
            prompt = str(step.get("prompt", "")).strip()
            if not prompt:
                return f"Error: step {index} has an empty prompt."
            cleaned.append((title, prompt))
        if parallel and len(cleaned) > 1 and self.permissions.mode == "ask":
            self.ui.warn(
                "parallel workflow needs non-interactive permissions; "
                "running sequentially"
            )
            parallel = False
        parallel = bool(parallel and len(cleaned) > 1)

        workflow_name = str(name or "workflow").strip() or "workflow"
        self.session.append_event(
            "workflow/start",
            name=workflow_name,
            steps=[title for title, _prompt in cleaned],
            parallel=parallel,
        )
        mode_label = "parallel" if parallel else "sequential"
        self.ui.info(
            f"⚙ workflow: {workflow_name} "
            f"({len(cleaned)} step(s), {mode_label})"
        )

        if parallel:
            outcomes = self._run_steps_parallel(cleaned)
        else:
            outcomes = self._run_steps_sequential(cleaned)

        reports: list[str] = []
        ok = True
        for index, (title, status, result) in enumerate(outcomes, 1):
            if status != "ok":
                ok = False
            self.session.append_event(
                "workflow/step",
                index=index,
                title=title,
                status=status,
                chars=len(result),
            )
            reports.append(
                f"### {index}. {title} [{status}]\n"
                + cap(result.strip() or "(no output)", MAX_STEP_RESULT_CHARS)
            )

        status = "completed" if ok else "error"
        self.session.append_event(
            "workflow/end",
            name=workflow_name,
            status=status,
            steps=len(cleaned),
        )
        self.ui.info(f"⚙ workflow {status}: {workflow_name}")
        return (
            f"Workflow '{workflow_name}' {status} ({len(cleaned)} step(s)).\n\n"
            + "\n\n".join(reports)
        )

    def _run_steps_sequential(self, steps: list[tuple[str, str]]):
        outcomes: list[tuple[str, str, str]] = []
        for index, (title, prompt) in enumerate(steps, 1):
            self.ui.info(f"  step {index}/{len(steps)}: {title}")
            try:
                outcomes.append((title, "ok", self._run_subagent(prompt)))
            except Exception as exc:
                outcomes.append(
                    (title, "error", f"Subagent failed: {type(exc).__name__}: {exc}")
                )
        return outcomes

    def _run_steps_parallel(self, steps: list[tuple[str, str]]):
        def work(index: int, title: str, prompt: str):
            try:
                return index, title, "ok", self._run_subagent(prompt)
            except Exception as exc:
                return (
                    index,
                    title,
                    "error",
                    f"Subagent failed: {type(exc).__name__}: {exc}",
                )

        for index, (title, _prompt) in enumerate(steps, 1):
            self.ui.info(f"  step {index}/{len(steps)}: {title} (parallel)")
        outcomes = []
        with ThreadPoolExecutor(
            max_workers=min(MAX_PARALLEL_TOOLS, len(steps))
        ) as pool:
            futures = [
                pool.submit(work, index, title, prompt)
                for index, (title, prompt) in enumerate(steps, 1)
            ]
            for future in futures:
                outcomes.append(future.result())
        outcomes.sort(key=lambda item: item[0])
        return [
            (title, status, result)
            for _index, title, status, result in outcomes
        ]

    # -- persistence -----------------------------------------------------
    def _save(self) -> None:
        if not self.persist:
            return
        try:
            self.session.save()
        except OSError as exc:
            self.ui.warn(f"could not save session: {exc}")

    def close(self) -> None:
        """Stop MCP servers owned by this agent."""
        if self._owns_mcp and self.mcp is not None:
            self.mcp.close()
            self.mcp = None
            self._owns_mcp = False

    # -- misc ------------------------------------------------------------
    def force_compact(self) -> bool:
        return compact_now(self)
