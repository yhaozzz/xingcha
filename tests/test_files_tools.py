from __future__ import annotations

from xingcha.tools.files import edit_file, read_file, write_file


def test_write_then_read(ctx):
    out = write_file(ctx, "note.txt", "hello\nworld\n")
    assert out.startswith("Wrote")
    text = read_file(ctx, "note.txt")
    assert "1\thello" in text
    assert "2\tworld" in text


def test_read_missing_file(ctx):
    assert read_file(ctx, "missing.txt").startswith("Error: file not found")


def test_edit_requires_unique_match(ctx):
    (ctx.cwd / "a.txt").write_text("x x\n", encoding="utf-8")
    out = edit_file(ctx, "a.txt", "x", "y")
    assert out.startswith("Error: old_string appears 2 times")


def test_edit_replace_all(ctx):
    (ctx.cwd / "a.txt").write_text("x x\n", encoding="utf-8")
    out = edit_file(ctx, "a.txt", "x", "y", replace_all=True)
    assert "2 occurrence" in out
    assert (ctx.cwd / "a.txt").read_text(encoding="utf-8") == "y y\n"


def test_edit_preserves_crlf(ctx):
    (ctx.cwd / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    out = edit_file(ctx, "a.txt", "two", "three")
    assert out.startswith("Edited")
    assert (ctx.cwd / "a.txt").read_bytes() == b"one\r\nthree\r\n"
