from __future__ import annotations

import types

from xingcha.core.board import TaskBoard
from xingcha.tools.board import board as board_tool


def test_board_add_update_list():
    board = TaskBoard()
    item = board.add("write tests")
    assert item.status == "pending"
    assert "[ ]" in board.render()

    updated = board.update(item.id, status="done", note="ok")
    assert updated is not None
    assert updated.status == "done"
    rendered = board.render()
    assert "[x]" in rendered
    assert "write tests" in rendered
    assert item.id in rendered


def test_board_update_missing_item():
    board = TaskBoard()
    assert board.update("nope", status="done") is None


def test_board_tool_actions():
    ctx = types.SimpleNamespace(board=TaskBoard())

    added = board_tool(ctx, "add", title="task one")
    assert added.startswith("Added")
    item_id = added.split()[1].rstrip(":")

    listed = board_tool(ctx, "list")
    assert "task one" in listed

    updated = board_tool(
        ctx, "update", item_id=item_id, status="in_progress", owner="me"
    )
    assert "Updated" in updated
    assert "[~]" in updated
    assert "(me)" in updated


def test_board_tool_validation():
    ctx = types.SimpleNamespace(board=TaskBoard())
    assert board_tool(ctx, "add").startswith("Error")
    assert board_tool(ctx, "update").startswith("Error")
    assert board_tool(ctx, "update", item_id="zzzz", status="done").startswith(
        "Error"
    )
    assert board_tool(ctx, "update", item_id="zzzz", status="bad").startswith(
        "Error"
    )
    assert board_tool(ctx, "nope").startswith("Error")


def test_board_is_shared_by_subagents(tmp_path):
    from xingcha.core.agent import Agent
    from xingcha.core.permissions import PermissionManager

    class UI:
        color = False
        interactive = False

        def info(self, text):
            pass

        def warn(self, text):
            pass

        def error(self, text):
            pass

        def flush_stream(self):
            pass

        def tool_start(self, *args, **kwargs):
            pass

        def tool_end(self, *args, **kwargs):
            pass

        def confirm(self, question):
            return "no"

    ui = UI()
    config = types.SimpleNamespace(
        agent=types.SimpleNamespace(system_prompt_extra="", max_turns=3),
        permissions=types.SimpleNamespace(
            mode="auto", allow=[], deny=[], workspace=""
        ),
    )
    board = TaskBoard()
    agent = Agent(
        config=config,
        llm=None,
        session=None,
        permissions=PermissionManager("auto", ui),
        ui=ui,
        cwd=tmp_path,
        board=board,
    )
    assert agent.board is board
    board.add("shared")
    assert "shared" in board.render()
