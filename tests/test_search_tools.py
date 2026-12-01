from __future__ import annotations

from xingcha.tools.search import glob_tool, grep, list_dir


def test_grep_reports_file_and_line(ctx):
    (ctx.cwd / "a.py").write_text("def hello():\n    pass\n", encoding="utf-8")
    out = grep(ctx, "hello", ".")
    assert "a.py:1:" in out


def test_grep_no_match(ctx):
    (ctx.cwd / "a.py").write_text("nothing\n", encoding="utf-8")
    assert grep(ctx, "absent", ".") == "No matches."


def test_glob_filters_by_extension(ctx):
    (ctx.cwd / "a.py").write_text("", encoding="utf-8")
    (ctx.cwd / "b.txt").write_text("", encoding="utf-8")
    out = glob_tool(ctx, "*.py")
    assert "a.py" in out
    assert "b.txt" not in out


def test_list_dir_marks_directories(ctx):
    (ctx.cwd / "sub").mkdir()
    (ctx.cwd / "f.txt").write_text("", encoding="utf-8")
    out = list_dir(ctx, ".")
    assert "sub/" in out
    assert "f.txt" in out
