from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from agent.tools.base import Tool, ToolContext, ToolResult


class DatetimeTool(Tool):
    name = "get_current_time"
    description = "获取当前的 UTC 时间（ISO8601 格式）。"
    input_schema = {"type": "object", "properties": {}, "required": []}

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        return ToolResult(status="ok", content=datetime.now(timezone.utc).isoformat())
