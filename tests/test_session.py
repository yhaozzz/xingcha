from __future__ import annotations

import json

import pytest

from xingcha.core import session as session_module
from xingcha.core.session import Session, derive_messages, derive_todos


@pytest.fixture
def sessions_dir(tmp_path, monkeypatch):
    directory = tmp_path / "sessions"
    monkeypatch.setattr(session_module, "SESSIONS_DIR", directory)
    return directory


def test_event_projection(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hello")
    session.append_assistant_message(
        [{"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "a"}}],
        usage={"input_tokens": 10, "output_tokens": 5},
        model="m",
    )
    session.append_tool_result("t1", "read_file", "contents", False, 12)

    messages = session.messages
    assert messages[0] == {"role": "user", "content": "hello"}
    assert messages[1]["role"] == "assistant"
    assert messages[2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "contents"}
        ],
    }


def test_failed_attempt_is_not_model_history(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hi")
    session.append_attempt("boom", code="LLM_ERROR")
    assert session.messages == [{"role": "user", "content": "hi"}]
    assert any(event["type"] == "assistant/attempt" for event in session.events)


def test_replace_messages_is_a_view(sessions_dir):
    session = Session.new(".")
    session.append_user_message("old")
    session.append_assistant_message([{"type": "text", "text": "old reply"}])
    session.replace_messages([{"role": "user", "content": "summary"}], reason="compact")
    session.append_user_message("new")

    assert session.messages == [
        {"role": "user", "content": "summary"},
        {"role": "user", "content": "new"},
    ]
    # The original events are still in the log.
    assert any(
        event["type"] == "user/message" and event.get("content") == "old"
        for event in session.events
    )


def test_save_and_load_jsonl(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hello")
    session.set_todos([{"content": "do it", "status": "pending"}])
    session.save()

    assert session.path.suffix == ".jsonl"
    loaded = Session.load(session.id)
    assert loaded.messages == session.messages
    assert loaded.todos == session.todos
    assert loaded.id == session.id


def test_resume_appends_instead_of_rewriting(sessions_dir):
    session = Session.new(".")
    session.append_user_message("first")
    session.save()
    loaded = Session.load(session.id)
    loaded.append_user_message("second")
    loaded.save()

    lines = loaded.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(session.events) + 1
    assert Session.load(session.id).messages[-1] == {
        "role": "user",
        "content": "second",
    }


def test_legacy_json_is_migrated(sessions_dir):
    sessions_dir.mkdir(parents=True, exist_ok=True)
    legacy = sessions_dir / "abc123.json"
    legacy.write_text(
        json.dumps(
            {
                "id": "abc123",
                "cwd": ".",
                "created": "2026-01-01T00:00:00",
                "messages": [{"role": "user", "content": "old"}],
                "todos": [{"content": "x", "status": "pending"}],
            }
        ),
        encoding="utf-8",
    )

    session = Session.load("abc123")
    assert session.messages == [{"role": "user", "content": "old"}]
    assert derive_todos(session.events) == [{"content": "x", "status": "pending"}]

    session.append_user_message("new")
    session.save()
    assert (sessions_dir / "abc123.jsonl").is_file()


def test_fork_copies_history_without_sharing(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hi")
    session.append_assistant_message([{"type": "text", "text": "hello"}])

    child = session.fork()
    assert child.id != session.id
    assert child.messages == session.messages

    child.append_user_message("continue")
    assert len(child.messages) == 3
    assert len(session.messages) == 2
    assert any(event["type"] == "session/fork" for event in child.events)


def test_clear_is_a_view(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hi")
    session.set_todos([{"content": "x", "status": "pending"}])
    session.clear()
    assert session.messages == []
    assert session.todos == []
    assert session.title == ""


def test_trace_includes_usage_and_tool_timing(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hi")
    session.append_assistant_message(
        [{"type": "text", "text": "ok"}],
        usage={"input_tokens": 7, "output_tokens": 3},
        model="m",
    )
    session.append_tool_result("t1", "read_file", "x", False, 9)

    text = "\n".join(session.trace_lines())
    assert "in=7" in text
    assert "read_file ok 9ms" in text


def test_trace_report_has_summary(sessions_dir):
    session = Session.new(".")
    session.append_user_message("hi")
    report = session.trace_report()
    assert session.id in report
    assert "event(s)" in report
    assert "message(s)" in report


def test_steer_merges_into_current_user_message(sessions_dir):
    session = Session.new(".")
    session.append_user_message("first")
    session.append_steer("second")
    assert session.messages == [{"role": "user", "content": "first\n\nsecond"}]


def test_steer_merges_with_pending_tool_results(sessions_dir):
    session = Session.new(".")
    session.append_user_message("go")
    session.append_assistant_message(
        [{"type": "tool_use", "id": "t1", "name": "read_file", "input": {}}]
    )
    session.append_tool_result("t1", "read_file", "data", False, 1)
    session.append_steer("also check X")

    last = session.messages[-1]
    assert last["role"] == "user"
    assert last["content"][0]["type"] == "tool_result"
    assert last["content"][1] == {"type": "text", "text": "also check X"}


def test_steer_after_assistant_is_new_user_message(sessions_dir):
    session = Session.new(".")
    session.append_user_message("go")
    session.append_assistant_message([{"type": "text", "text": "done"}])
    session.append_steer("next thing")
    assert session.messages[-1] == {"role": "user", "content": "next thing"}


def test_cli_show_trace(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(session_module, "SESSIONS_DIR", tmp_path)
    session = Session.new(".")
    session.append_user_message("hi")
    session.save()

    from xingcha.cli import main

    assert main(["--show-trace", session.id]) == 0
    output = capsys.readouterr().out
    assert session.id in output
    assert "user/message" in output
