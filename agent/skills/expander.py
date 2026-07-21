from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.skills.index import SkillIndex
from agent.skills.loader import parse_skill_md
from agent.tools.base import Tool, ToolContext, ToolResult


class LoadSkillTool(Tool):
    name = "load_skill"
    description = "按名称展开某个 skill 的完整指令正文（仅在任务确实需要该 skill 时调用，避免不必要的 token 消耗）。"
    input_schema = {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "skill 名称（见系统提示中的 skill 索引）"}},
        "required": ["name"],
    }

    def __init__(self, skill_index: SkillIndex) -> None:
        self._skill_index = skill_index

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        name = tool_input["name"]
        entry = self._skill_index.get(name)
        if entry is None:
            return ToolResult(status="error", content=f"未找到 skill: {name}", error_message="not_found")

        already_loaded = name in ctx.state.loaded_skills
        if already_loaded:
            return ToolResult(
                status="ok",
                content=f"skill '{name}' 已经加载过，无需重复展开。",
                extra={"skill_load": {"skill_name": name, "already_loaded": True, "tokens_est": 0}},
            )

        _, body = parse_skill_md(Path(entry.path))
        ctx.state.loaded_skills.add(name)
        return ToolResult(
            status="ok",
            content=body,
            extra={"skill_load": {"skill_name": name, "already_loaded": False, "tokens_est": entry.tokens_est}},
        )
