from __future__ import annotations

from pathlib import Path

from agent.skills.loader import load_skill_index, parse_skill_md


def _write_skill(skills_dir: Path, name: str, description: str, body: str) -> None:
    skill_dir = skills_dir / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\ntriggers: [\"foo\", \"bar\"]\n---\n\n{body}\n",
        encoding="utf-8",
    )


def test_parse_skill_md_splits_frontmatter_and_body(tmp_path):
    _write_skill(tmp_path, "demo-skill", "一个演示用的 skill", "这是正文内容")
    frontmatter, body = parse_skill_md(tmp_path / "demo-skill" / "SKILL.md")

    assert frontmatter["name"] == "demo-skill"
    assert frontmatter["description"] == "一个演示用的 skill"
    assert frontmatter["triggers"] == ["foo", "bar"]
    assert body == "这是正文内容"


def test_load_skill_index_only_reads_frontmatter_metadata(tmp_path):
    _write_skill(tmp_path, "skill-a", "描述A", "正文A" * 50)
    _write_skill(tmp_path, "skill-b", "描述B", "正文B" * 10)

    index = load_skill_index(tmp_path)

    assert {e.name for e in index.entries} == {"skill-a", "skill-b"}
    entry_a = index.get("skill-a")
    entry_b = index.get("skill-b")
    assert entry_a.tokens_est > entry_b.tokens_est  # 正文更长 -> 估算 token 更多

    rendered = index.render_for_prompt()
    assert "描述A" in rendered
    assert "正文A" not in rendered  # 索引阶段不应该出现正文内容


def test_load_skill_index_handles_missing_dir(tmp_path):
    index = load_skill_index(tmp_path / "does-not-exist")
    assert index.entries == []
    assert index.render_for_prompt() == "(当前没有可用的 skill)"
