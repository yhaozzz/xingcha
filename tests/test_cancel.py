from __future__ import annotations

import json
import threading
import types

from xingcha.core.agent import Agent
from xingcha.core.permissions import PermissionManager
from xingcha.core.session import Session
from xingcha.errors import Cancelled


class StubUI:
    color = False
    interactive = False

    def __init__(self):
        self.messages = []

    def stream_text(self, text):
        pass

    def flush_stream(self):
        pass

    def info(self, text):
        self.messages.append(text)

    def warn(self, text):
        self.messages.append(text)

    def error(self, text):
        self.messages.append(text)

    def tool_start(self, *args, **kwargs):
        pass

    def tool_end(self, *args, **kwargs):
        pass

    def confirm(self, question):
        return "no"


class FakeLLM:
    model = "fake"

    def __init__(self, cancel_event=None, cancel_during_stream=False):
        self.calls = 0
        self.seen_messages = []
        self.cancel_event = cancel_event
        self.cancel_during_stream = cancel_during_stream

    def stream(self, system, messages, tools=None, on_text=None):
        self.calls += 1
        self.seen_messages = json.loads(
            json.dumps(messages, ensure_ascii=False)
        )
        if on_text is not None:
            on_text("partial ")
        if self.cancel_during_stream and self.cancel_event is not None:
            self.cancel_event.set()
            raise Cancelled()
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(type="text", text="done")],
            usage=types.SimpleNamespace(input_tokens=1, output_tokens=1),
        )

    def complete(self, *args, **kwargs):
        return ""


def _agent(tmp_path, cancel_event=None, cancel_during_stream=False):
    ui = StubUI()
    config = types.SimpleNamespace(
        agent=types.SimpleNamespace(
            system_prompt_extra="",
            max_turns=3,
            max_context_tokens=100_000,
            compact_ratio=0.85,
        ),
        permissions=types.SimpleNamespace(
            mode="auto", allow=[], deny=[], workspace=""
        ),
    )
    event = cancel_event or threading.Event()
    llm = FakeLLM(event, cancel_during_stream)
    agent = Agent(
        config=config,
        llm=llm,
        session=Session.new(tmp_path),
        permissions=PermissionManager("auto", ui),
        ui=ui,
        cwd=tmp_path,
        persist=False,
        cancel_event=event,
    )
    return agent, ui


def test_cancel_before_run(tmp_path):
    agent, _ui = _agent(tmp_path)
    agent.cancel()
    result = agent.run("hello")
    assert result == "已停止。"
    assert agent.session.messages == []
    assert any(event["type"] == "run/cancelled" for event in agent.session.events)


def test_cancel_during_stream_adds_stop_message(tmp_path):
    agent, _ui = _agent(tmp_path, cancel_during_stream=True)
    result = agent.run("hello")
    assert result == "已停止。"
    messages = agent.session.messages
    assert messages[0] == {"role": "user", "content": "hello"}
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["content"][0]["text"] == "[stopped by user]"
    assert any(event["type"] == "run/cancelled" for event in agent.session.events)


def test_steering_message_reaches_model(tmp_path):
    agent, _ui = _agent(tmp_path)
    agent.submit("也检查一下 X")
    agent.run("hello")

    dump = json.dumps(agent.llm.seen_messages, ensure_ascii=False)
    assert "也检查一下 X" in dump
    assert "hello" in dump
    assert any(event["type"] == "user/steer" for event in agent.session.events)
    assert agent.llm.calls == 1


def test_reminder_after_final_message_continues(tmp_path):
    agent, _ui = _agent(tmp_path)
    original_stream = agent.llm.stream

    def stream_with_reminder(*args, **kwargs):
        result = original_stream(*args, **kwargs)
        if agent.llm.calls == 1:
            agent.submit("记得再检查一下")
        return result

    agent.llm.stream = stream_with_reminder
    agent.run("hello")

    assert agent.llm.calls == 2
    dump = json.dumps(agent.llm.seen_messages, ensure_ascii=False)
    assert "记得再检查一下" in dump
    assert len(agent.session.messages) == 4


def test_followup_starts_new_turn(tmp_path):
    agent, _ui = _agent(tmp_path)
    original_stream = agent.llm.stream

    def stream_with_followup(*args, **kwargs):
        result = original_stream(*args, **kwargs)
        if agent.llm.calls == 1:
            agent.followup("下一个任务")
        return result

    agent.llm.stream = stream_with_followup
    agent.run("hello")

    assert agent.llm.calls == 2
    roles = [message["role"] for message in agent.session.messages]
    assert roles == ["user", "assistant", "user", "assistant"]
    dump = json.dumps(agent.llm.seen_messages, ensure_ascii=False)
    assert "下一个任务" in dump
    assert any(
        event["type"] == "inbox/claimed" and event.get("target") == "turn"
        for event in agent.session.events
    )

