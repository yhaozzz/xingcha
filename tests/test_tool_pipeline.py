from __future__ import annotations

import types

import pytest

from xingcha.errors import ToolError
from xingcha.tools import REGISTRY, validate_args
from xingcha.tools.guards import guard_dangerous_shell, guard_workspace


def test_read_only_tools_are_concurrency_safe():
    for name in ("read_file", "list_dir", "glob", "grep", "web_fetch", "skill"):
        tool = REGISTRY[name]
        assert tool.read_only is True
        assert tool.concurrency_safe is True


def test_mutation_tools_are_not_concurrency_safe():
    for name in ("write_file", "edit_file", "bash", "todo_write", "task"):
        assert REGISTRY[name].concurrency_safe is False


def test_validate_args_rejects_missing_required():
    with pytest.raises(ToolError) as info:
        validate_args(REGISTRY["read_file"], {})
    assert info.value.code == "INVALID_ARGS"


def test_validate_args_rejects_wrong_type():
    with pytest.raises(ToolError) as info:
        validate_args(REGISTRY["read_file"], {"path": 123})
    assert info.value.code == "INVALID_ARGS"


def test_guard_blocks_destructive_shell():
    bash = REGISTRY["bash"]
    assert guard_dangerous_shell(None, bash, {"command": "rm -rf /"})
    assert guard_dangerous_shell(None, bash, {"command": "echo hi"}) is None


def test_guard_only_targets_bash():
    read_file = REGISTRY["read_file"]
    assert guard_dangerous_shell(None, read_file, {"command": "rm -rf /"}) is None


def _workspace_ctx(tmp_path, workspace):
    return types.SimpleNamespace(
        cwd=tmp_path,
        config=types.SimpleNamespace(
            permissions=types.SimpleNamespace(workspace=workspace)
        ),
    )


def test_workspace_guard_blocks_outside_paths(tmp_path):
    ctx = _workspace_ctx(tmp_path, str(tmp_path))
    tool = REGISTRY["read_file"]
    assert guard_workspace(ctx, tool, {"path": "inside.txt"}) is None
    assert guard_workspace(ctx, tool, {"path": "../outside.txt"})
    assert guard_workspace(
        ctx, tool, {"path": str(tmp_path.parent / "elsewhere.txt")}
    )


def test_workspace_guard_disabled_without_setting(tmp_path):
    ctx = _workspace_ctx(tmp_path, "")
    tool = REGISTRY["read_file"]
    assert guard_workspace(ctx, tool, {"path": "../outside.txt"}) is None


def test_bash_cancel_before_start(tmp_path):
    from xingcha.tools.shell import bash

    ctx = types.SimpleNamespace(
        cwd=tmp_path,
        config=types.SimpleNamespace(
            shell=types.SimpleNamespace(program="powershell", timeout=5)
        ),
        cancel_requested=lambda: True,
    )
    with pytest.raises(ToolError) as info:
        bash(ctx, "echo hi")
    assert info.value.code == "CANCELLED"
