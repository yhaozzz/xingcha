"""Lightweight skills.

A skill is a Markdown file with an optional YAML-ish frontmatter::

    ---
    name: pdf-report
    description: Build a PDF report from markdown sources.
    ---

    # Instructions
    ...

Skills are discovered from ``~/.xingcha/skills`` and ``<cwd>/.xingcha/skills``
(``<name>/SKILL.md`` or ``<name>.md``). The project directory overrides the
user directory when names collide. The model loads one with the ``skill`` tool.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


MAX_BODY_CHARS = 20_000


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path


def _parse(path: Path) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    name = path.parent.name if path.name == "SKILL.md" else path.stem
    description = ""
    body = text.strip()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            front, body = parts[1], parts[2].strip()
            for line in front.splitlines():
                key, separator, value = line.partition(":")
                if not separator:
                    continue
                key = key.strip().lower()
                value = value.strip().strip('"').strip("'")
                if key == "name" and value:
                    name = value
                elif key == "description":
                    description = value
    if not body:
        return None
    if not description:
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                description = line[:160]
                break
    return Skill(
        name=name.strip(),
        description=description.strip(),
        body=body[:MAX_BODY_CHARS],
        path=path,
    )


def discover_skills(
    cwd: Path, *, user_dir: Path | None = None
) -> list[Skill]:
    user_root = user_dir if user_dir is not None else Path.home() / ".xingcha" / "skills"
    directories = [user_root, Path(cwd) / ".xingcha" / "skills"]
    skills: dict[str, Skill] = {}
    for directory in directories:
        if not directory.is_dir():
            continue
        paths = sorted(directory.glob("*/SKILL.md")) + sorted(directory.glob("*.md"))
        for path in paths:
            skill = _parse(path)
            if skill and skill.name:
                skills[skill.name] = skill  # project layer wins
    return list(skills.values())


def format_skill_list(skills: list[Skill]) -> str:
    if not skills:
        return ""
    lines = [
        "## Skills",
        "The project provides skills. Load the relevant one with the `skill`",
        "tool before doing the task:",
        "",
    ]
    for skill in skills:
        lines.append(f"- `{skill.name}`: {skill.description}")
    return "\n".join(lines)
