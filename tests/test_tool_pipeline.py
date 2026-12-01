from __future__ import annotations

import pytest

from xingcha.errors import ToolError
from xingcha.tools import REGISTRY, validate_args
from xingcha.tools.guards import guard_dangerous_shell


def test_read_only_tools_are_concurrency_safe():
    for name in ("read_file", "list_dir", "glob", "grep", "web_fetch"):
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
