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


def test_always_is_remembered():
    ui = StubUI("always")
    manager = PermissionManager("ask", ui)
    assert manager.allow("edit_file", {"path": "a.txt"}) is True
    ui.answer = "no"
    assert manager.allow("edit_file", {"path": "a.txt"}) is True


def test_no_denies():
    manager = PermissionManager("ask", StubUI("no"))
    assert manager.allow("edit_file", {"path": "a.txt"}) is False
