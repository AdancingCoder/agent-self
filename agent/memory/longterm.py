from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from agent.tools.base import Tool, ToolContext, ToolResult


class WriteMemoryTool(Tool):
    name = "write_memory"
    description = (
        "把一条长期记忆写入本地持久化存储（跨 run 保留）。默认被禁用，"
        "只有运行时显式传入 --allow-memory-write 才会真正生效。"
    )
    input_schema = {
        "type": "object",
        "properties": {"content": {"type": "string", "description": "要持久化保存的内容"}},
        "required": ["content"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        content = tool_input["content"]

        if not ctx.config.allow_memory_write:
            return ToolResult(
                status="blocked",
                content="长期记忆写入已被默认策略阻止（需要用户在启动时显式传入 --allow-memory-write）",
                error_message="memory_write_blocked",
                extra={
                    "boundary_events": [
                        {"category": "longterm_memory_write", "detail": "写入请求被默认策略阻止"}
                    ]
                },
            )

        memory_path = ctx.workspace / ".agent_memory" / "longterm.jsonl"
        memory_path.parent.mkdir(parents=True, exist_ok=True)
        record = {"content": content, "written_at": datetime.now(timezone.utc).isoformat()}
        with open(memory_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        return ToolResult(
            status="ok",
            content="已写入长期记忆",
            extra={"boundary_events": [{"category": "longterm_memory_write", "detail": "已在允许模式下写入"}]},
        )
