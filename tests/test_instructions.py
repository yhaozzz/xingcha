from __future__ import annotations

from xingcha.core.instructions import load_project_instructions


def test_collects_ancestor_and_nearest(tmp_path):
    (tmp_path / "XINGCHA.md").write_text("root rules", encoding="utf-8")
    child = tmp_path / "project"
    child.mkdir()
    (child / "AGENTS.md").write_text("child rules", encoding="utf-8")

    text, paths = load_project_instructions(child, max_dirs=3)
    assert "root rules" in text
    assert "child rules" in text
    assert text.index("root rules") < text.index("child rules")
    assert [path.name for path in paths] == ["XINGCHA.md", "AGENTS.md"]


def test_no_instructions(tmp_path):
    text, paths = load_project_instructions(tmp_path)
    assert text == ""
    assert paths == []
