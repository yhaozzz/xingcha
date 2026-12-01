from __future__ import annotations


def test_builtin_tools_registered():
    import xingcha.tools  # noqa: F401
    from xingcha.tools import schemas

    names = {item["name"] for item in schemas()}
    assert {
        "read_file",
        "write_file",
        "edit_file",
        "list_dir",
        "glob",
        "grep",
        "bash",
        "web_fetch",
        "todo_write",
        "task",
        "skill",
        "workflow",
        "board",
    } <= names
