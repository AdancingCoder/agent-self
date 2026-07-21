from __future__ import annotations

from pathlib import Path

import yaml

from agent.core.budget import estimate_tokens_for_text
from agent.skills.index import SkillIndex, SkillIndexEntry

FRONTMATTER_DELIM = "---"


def parse_skill_md(path: Path) -> tuple[dict, str]:
    """解析 SKILL.md 的 YAML frontmatter 和正文。"""
    text = path.read_text(encoding="utf-8")
    if text.startswith(FRONTMATTER_DELIM):
        parts = text.split(FRONTMATTER_DELIM, 2)
        if len(parts) >= 3:
            frontmatter = yaml.safe_load(parts[1]) or {}
            body = parts[2].strip()
            return frontmatter, body
    return {}, text


def load_skill_index(skills_dir: Path) -> SkillIndex:
    """只解析每个 SKILL.md 的 frontmatter 建立索引；索引本身不进入 system prompt 的正文部分。"""
    entries: list[SkillIndexEntry] = []
    if not skills_dir.exists():
        return SkillIndex(entries=entries)

    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        frontmatter, body = parse_skill_md(skill_md)
        name = frontmatter.get("name", skill_md.parent.name)
        description = frontmatter.get("description", "(无描述)")
        triggers = frontmatter.get("triggers", []) or []
        entries.append(
            SkillIndexEntry(
                name=name,
                description=description,
                path=str(skill_md),
                triggers=list(triggers),
                tokens_est=estimate_tokens_for_text(body),
            )
        )

    return SkillIndex(entries=entries)
