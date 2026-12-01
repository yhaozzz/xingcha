from __future__ import annotations

import types

from xingcha.core.agent import Agent
from xingcha.core.permissions import PermissionManager
from xingcha.core.session import Session


class StubUI:
    color = False
    interactive = False

    def __init__(self):
        self.messages = []

    def info(self, text):
        self.messages.append(text)

    def warn(self, text):
        self.messages.append(text)

    def error(self, text):
        self.messages.append(text)

    def flush_stream(self):
        pass

    def tool_start(self, *args, **kwargs):
        pass

    def tool_end(self, *args, **kwargs):
        pass

    def confirm(self, question):
        return "no"


class StubAgent(Agent):
    def _run_subagent(self, prompt: str) -> str:
        return f"done: {prompt}"


def _agent(tmp_path, mode="auto"):
    ui = StubUI()
    config = types.SimpleNamespace(
        agent=types.SimpleNamespace(system_prompt_extra="", max_turns=3),
        permissions=types.SimpleNamespace(
            mode=mode, allow=[], deny=[], workspace=""
        ),
    )
    agent = StubAgent(
        config=config,
        llm=None,
        session=Session.new(tmp_path),
        permissions=PermissionManager(mode, ui),
        ui=ui,
        cwd=tmp_path,
    )
    return agent, ui


def test_workflow_runs_steps_in_order(tmp_path):
    agent, _ui = _agent(tmp_path)
    result = agent.run_workflow(
        "demo",
        [
            {"title": "alpha", "prompt": "first"},
            {"title": "beta", "prompt": "second"},
        ],
    )

    assert "Workflow 'demo' completed (2 step(s))" in result
    assert "done: first" in result
    assert "done: second" in result
    assert result.index("done: first") < result.index("done: second")

    kinds = [event["type"] for event in agent.session.events]
    assert "workflow/start" in kinds
    assert kinds.count("workflow/step") == 2
    assert "workflow/end" in kinds

    trace = "\n".join(agent.session.trace_lines())
    assert "workflow 'demo'" in trace
    assert "alpha" in trace


def test_workflow_parallel_preserves_order(tmp_path):
    agent, _ui = _agent(tmp_path)
    result = agent.run_workflow(
        "par",
        [
            {"title": "a", "prompt": "one"},
            {"title": "b", "prompt": "two"},
        ],
        parallel=True,
    )

    assert "Workflow 'par' completed (2 step(s))" in result
    assert result.index("done: one") < result.index("done: two")
    kinds = [event["type"] for event in agent.session.events]
    assert kinds.count("workflow/step") == 2


def test_parallel_falls_back_to_sequential_in_ask_mode(tmp_path):
    agent, ui = _agent(tmp_path, mode="ask")
    result = agent.run_workflow(
        "ask",
        [
            {"title": "a", "prompt": "one"},
            {"title": "b", "prompt": "two"},
        ],
        parallel=True,
    )
    assert "completed" in result
    assert any("running sequentially" in message for message in ui.messages)


def test_workflow_validates_input(tmp_path):
    agent, _ui = _agent(tmp_path)
    assert agent.run_workflow("x", []).startswith("Error")
    assert agent.run_workflow("x", [{"title": "a"}]).startswith("Error")
    too_many = [{"title": f"s{i}", "prompt": "p"} for i in range(9)]
    assert agent.run_workflow("x", too_many).startswith("Error")


def test_workflow_defaults_missing_title(tmp_path):
    agent, _ui = _agent(tmp_path)
    result = agent.run_workflow("x", [{"prompt": "p"}])
    assert "1. step 1 [ok]" in result
