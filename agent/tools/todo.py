from __future__ import annotations

import uuid
from typing import Any

from agent.core.state import TodoItem
from agent.tools.base import Tool, ToolContext, ToolResult

VALID_STATUSES = {"pending", "in_progress", "done", "blocked"}


class TodoTool(Tool):
    name = "todo"
    description = (
        "维护任务的 todo 列表：action=list 查看当前列表；action=add 新增一项；"
        "action=update 按 id 更新已有项的状态。用于跟踪多步任务的进度。"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "add", "update"]},
            "content": {"type": "string", "description": "action=add 时的 todo 内容"},
            "id": {"type": "string", "description": "action=update 时目标 todo 的 id"},
            "status": {"type": "string", "enum": sorted(VALID_STATUSES), "description": "action=update 时的新状态"},
        },
        "required": ["action"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = tool_input.get("action")
        todos = ctx.state.todos

        if action == "list":
            if not todos:
                return ToolResult(status="ok", content="(todo 列表为空)")
            lines = [f"- [{t.status}] {t.content} (id={t.id})" for t in todos]
            return ToolResult(status="ok", content="\n".join(lines))

        if action == "add":
            content = tool_input.get("content")
            if not content:
                return ToolResult(status="error", content="add 需要提供 content", error_message="missing_content")
            item = TodoItem(id=uuid.uuid4().hex[:8], content=content, status="pending")
            todos.append(item)
            return ToolResult(status="ok", content=f"已新增 todo (id={item.id}): {content}")

        if action == "update":
            todo_id = tool_input.get("id")
            status = tool_input.get("status")
            if not todo_id or status not in VALID_STATUSES:
                return ToolResult(
                    status="error", content="update 需要合法的 id 和 status", error_message="invalid_update"
                )
            for t in todos:
                if t.id == todo_id:
                    t.status = status  # type: ignore[assignment]
                    return ToolResult(status="ok", content=f"todo {todo_id} 状态已更新为 {status}")
            return ToolResult(status="error", content=f"未找到 todo id={todo_id}", error_message="not_found")

        return ToolResult(status="error", content=f"未知 action: {action}", error_message="unknown_action")
