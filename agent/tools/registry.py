from __future__ import annotations

from typing import Any

from agent.providers.base import ToolSchema
from agent.tools.base import Tool, ToolContext, ToolResult


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def schemas(self) -> list[ToolSchema]:
        return [
            ToolSchema(name=t.name, description=t.description, input_schema=t.input_schema)
            for t in self._tools.values()
        ]

    def dispatch(self, name: str, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(status="error", content=f"未知工具: {name}", error_message="unknown_tool")
        try:
            return tool.run(tool_input, ctx)
        except Exception as exc:  # noqa: BLE001 - 工具异常必须转成 ToolResult，不能中断主循环
            return ToolResult(status="error", content=f"工具执行异常: {exc}", error_message=str(exc))
