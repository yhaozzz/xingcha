from __future__ import annotations

import types
from pathlib import Path

from xingcha.core.skills import discover_skills, format_skill_list
from xingcha.tools.skills import skill as load_skill


def _write_skill(root: Path, name: str, description: str, body: str) -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    path = directory / "SKILL.md"
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def test_discover_skills_from_project(tmp_path):
    project_skills = tmp_path / ".xingcha" / "skills"
    _write_skill(project_skills, "pdf-report", "Build PDF reports", "# Steps\nDo it.")
    skills = discover_skills(tmp_path, user_dir=tmp_path / "home-skills")

    assert [item.name for item in skills] == ["pdf-report"]
    assert skills[0].description == "Build PDF reports"
    listing = format_skill_list(skills)
    assert "`pdf-report`" in listing
    assert "Build PDF reports" in listing


def test_project_overrides_user_skill(tmp_path):
    user_dir = tmp_path / "home-skills"
    _write_skill(user_dir, "demo", "user version", "user body")
    project_skills = tmp_path / ".xingcha" / "skills"
    _write_skill(project_skills, "demo", "project version", "project body")

    skills = discover_skills(tmp_path, user_dir=user_dir)
    assert len(skills) == 1
    assert skills[0].body == "project body"


def test_skill_tool_loads_body(tmp_path):
    project_skills = tmp_path / ".xingcha" / "skills"
    _write_skill(project_skills, "demo", "desc", "the body")
    skills = discover_skills(tmp_path, user_dir=tmp_path / "nope")
    ctx = types.SimpleNamespace(skills=skills)

    assert load_skill(ctx, "demo").strip() == "the body"
    assert "unknown skill" in load_skill(ctx, "missing")


def test_plain_markdown_skill(tmp_path):
    directory = tmp_path / ".xingcha" / "skills"
    directory.mkdir(parents=True)
    (directory / "quick.md").write_text("# Quick\n\nJust do it.\n", encoding="utf-8")
    skills = discover_skills(tmp_path, user_dir=tmp_path / "nope")
    assert [item.name for item in skills] == ["quick"]
    assert skills[0].description == "Just do it."
