from __future__ import annotations

import types

import pytest


class FakeUI:
    color = False
    interactive = False

    def flush_stream(self):
        pass

    def info(self, *args, **kwargs):
        pass

    def warn(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass

    def tool_start(self, *args, **kwargs):
        pass

    def tool_end(self, *args, **kwargs):
        pass

    def confirm(self, question):
        return "no"


class Obj:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeSession:
    def __init__(self):
        self.id = "test"
        self.cwd = "."
        self.created = ""
        self.title = ""
        self.messages = []
        self.todos = []

    def set_todos(self, todos):
        self.todos = todos

    def save(self):
        pass


class FakeConfig:
    def __init__(self):
        self.shell = Obj(program="auto", timeout=5)
        self.agent = Obj(max_turns=3, max_context_tokens=100_000, compact_ratio=0.85)
        self.provider = Obj(
            model="test",
            base_url="http://localhost",
            api_key="sk-test",
            max_tokens=1024,
            temperature=None,
            auth_scheme="auto",
        )
        self.permissions = Obj(mode="ask", allow=[], deny=[], workspace="")
        self.ui = Obj(banner=False, text="星槎", font="slant")


@pytest.fixture
def ctx(tmp_path):
    """Minimal execution context for tool handlers."""
    return types.SimpleNamespace(
        cwd=tmp_path,
        config=FakeConfig(),
        ui=FakeUI(),
        session=FakeSession(),
        llm=None,
        depth=0,
        spawn_subagent=lambda description, prompt: "subagent result",
    )
