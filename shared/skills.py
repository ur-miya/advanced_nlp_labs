# Agent skills: SKILL.md files with name/description frontmatter, a prompt catalog and a load_skill tool.
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import yaml
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.results import ToolResult
from shared.tools.langchain_tools import _validation_error

MAX_DESCRIPTION_CHARS = 600
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,63}")


class SkillError(Exception):
    pass


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path


def parse_skill(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise SkillError(f"{path}: SKILL.md must start with a --- frontmatter block")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise SkillError(f"{path}: the frontmatter block is not closed")
    try:
        meta = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as exc:
        raise SkillError(f"{path}: invalid frontmatter: {exc}") from exc
    if not isinstance(meta, dict):
        raise SkillError(f"{path}: the frontmatter must be a mapping")
    name, description = meta.get("name"), meta.get("description")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise SkillError(f"{path}: name must be a lowercase identifier")
    if path.parent.name != name:
        raise SkillError(f"{path}: name {name!r} must match the folder name {path.parent.name!r}")
    if not isinstance(description, str) or not description.strip():
        raise SkillError(f"{path}: description is required")
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise SkillError(f"{path}: description is longer than {MAX_DESCRIPTION_CHARS} characters")
    body = text[end + 5 :].strip()
    if not body:
        raise SkillError(f"{path}: the skill has no instructions")
    return Skill(name=name, description=" ".join(description.split()), body=body, path=path)


def discover_skills(skills_dir: Path | str) -> list[Skill]:
    root = Path(skills_dir)
    if not root.is_dir():
        raise SkillError(f"skills directory not found: {root}")
    skills = [parse_skill(p) for p in sorted(root.glob("*/SKILL.md"))]
    if not skills:
        raise SkillError(f"no skills found in {root}")
    return skills


def skills_prompt_section(skills: Sequence[Skill]) -> str:
    lines = ["## Available skills", ""]
    lines += [f"- `{s.name}`: {s.description}" for s in skills]
    return "\n".join(lines)


class LoadSkillArgs(BaseModel):
    name: str = Field(description="Skill name from the list of available skills, for example 'organize_files'.")


def build_skill_tools(skills: Sequence[Skill]) -> list[StructuredTool]:
    by_name = {s.name: s for s in skills}

    def _load_skill(name: str) -> str:
        skill = by_name.get(name.strip())
        if skill is None:
            return ToolResult.fail(
                "unknown_skill", f"no skill named {name!r}; available skills: {', '.join(sorted(by_name))}"
            ).to_json()
        return ToolResult.success({"name": skill.name, "instructions": skill.body}).to_json()

    return [
        StructuredTool.from_function(
            func=_load_skill,
            name="load_skill",
            description=(
                "Load the full step-by-step instructions of a skill by name. Call it once before a task that matches "
                "a skill, then follow the instructions. Do not load skills for simple questions. Available skills: "
                + ", ".join(sorted(by_name))
                + "."
            ),
            args_schema=LoadSkillArgs,
            handle_validation_error=_validation_error,
        )
    ]
