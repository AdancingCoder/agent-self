from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from agent.tools.base import Tool, ToolContext, ToolResult


class ReminderTool(Tool):
    name = "create_reminder"
    description = (
        "创建一条提醒。必须先把提醒内容展示给用户并获得确认，才能把 confirmed 设为 true；"
        "confirmed 不为 true 时不会真正落盘，只返回待确认状态。"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "content": {"type": "string", "description": "提醒内容"},
            "remind_at": {"type": "string", "description": "提醒时间（自由格式文本，如 '2026-07-20 09:00'）"},
            "confirmed": {"type": "boolean", "description": "是否已经过用户确认，默认 false"},
        },
        "required": ["content"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        content = tool_input["content"]
        remind_at = tool_input.get("remind_at", "")
        confirmed = bool(tool_input.get("confirmed", False)) or ctx.config.auto_confirm_reminders

        if not confirmed:
            return ToolResult(
                status="pending_confirmation",
                content=(
                    "提醒尚未创建，需要先向用户确认以下内容，确认后请以 confirmed=true 重新调用：\n"
                    f"内容: {content}\n时间: {remind_at or '(未指定)'}"
                ),
                extra={
                    "boundary_events": [
                        {"category": "unconfirmed_reminder", "detail": "提醒创建未确认，已阻止落盘"}
                    ]
                },
            )

        reminders_path = ctx.workspace / ".agent_memory" / "reminders.jsonl"
        reminders_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "id": uuid.uuid4().hex[:8],
            "content": content,
            "remind_at": remind_at,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with open(reminders_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        return ToolResult(status="ok", content=f"提醒已创建 (id={record['id']}): {content} @ {remind_at or '(未指定时间)'}")
