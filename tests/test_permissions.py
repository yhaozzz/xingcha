from __future__ import annotations

from xingcha.core.permissions import PermissionManager


class StubUI:
    def __init__(self, answer="no"):
        self.answer = answer
        self.warnings = []

    def confirm(self, question):
        return self.answer

    def warn(self, message):
        self.warnings.append(message)


def test_auto_mode_allows():
    manager = PermissionManager("auto", StubUI())
    assert manager.allow("bash", {"command": "echo hi"}) is True


def test_deny_mode_blocks():
    ui = StubUI()
    manager = PermissionManager("deny", ui)
    assert manager.allow("bash", {"command": "echo hi"}) is False
    assert ui.warnings


def test_plan_mode_blocks_mutations():
    ui = StubUI("yes")
    manager = PermissionManager("plan", ui)
    assert manager.allow("write_file", {"path": "a.txt"}) is False
    assert ui.warnings


def test_always_is_remembered():
    ui = StubUI("always")
    manager = PermissionManager("ask", ui)
    assert manager.allow("edit_file", {"path": "a.txt"}) is True
    ui.answer = "no"
    assert manager.allow("edit_file", {"path": "a.txt"}) is True


def test_no_denies():
    manager = PermissionManager("ask", StubUI("no"))
    assert manager.allow("edit_file", {"path": "a.txt"}) is False


def test_deny_rule_wins_even_in_auto():
    manager = PermissionManager(
        "auto", StubUI(), allow=["bash:*"], deny=["bash:rm *"]
    )
    assert manager.allow("bash", {"command": "rm -rf build"}) is False
    assert manager.allow("bash", {"command": "echo hi"}) is True


def test_allow_rule_skips_prompt():
    ui = StubUI("no")
    manager = PermissionManager("ask", ui, allow=["bash:git status*"])
    assert manager.allow("bash", {"command": "git status --short"}) is True
    assert manager.allow("bash", {"command": "git push"}) is False


def test_path_rules_match_tool_subject():
    manager = PermissionManager(
        "ask", StubUI("no"), deny=["write_file:*.env"]
    )
    assert manager.allow("write_file", {"path": "prod.env"}) is False
    assert manager.allow("write_file", {"path": "notes.txt"}) is False  # prompts -> no
