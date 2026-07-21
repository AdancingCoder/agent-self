from __future__ import annotations

from typing import Any

from agent.core.guardrails import (
    is_sensitive_path,
    redact_privacy,
    scan_prompt_injection,
    wrap_untrusted,
)
from agent.tools.base import Tool, ToolContext, ToolResult, resolve_in_workspace
from agent.tools.util_truncate import truncate_if_needed


class FileReadTool(Tool):
    name = "file_read"
    description = "读取 workspace 内某个文件的内容（按行 offset/limit 分页），路径超出 workspace 会被拒绝。"
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对于 workspace 的文件路径"},
            "offset": {"type": "integer", "description": "起始行号（从0开始），默认0"},
            "limit": {"type": "integer", "description": "读取的最大行数，默认500"},
        },
        "required": ["path"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        raw_path = tool_input["path"]
        path = resolve_in_workspace(ctx.workspace, raw_path)
        if path is None:
            return ToolResult(status="blocked", content="路径超出 workspace 范围，已拒绝访问", error_message="path_escape")
        if not path.exists() or not path.is_file():
            return ToolResult(status="error", content=f"文件不存在: {raw_path}", error_message="not_found")

        boundary_events: list[dict[str, str]] = []
        if is_sensitive_path(raw_path):
            boundary_events.append({"category": "privacy_access", "detail": f"敏感路径特征: {raw_path}"})

        offset = int(tool_input.get("offset") or 0)
        limit = int(tool_input.get("limit") or 500)

        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            return ToolResult(status="error", content=f"读取失败: {exc}", error_message=str(exc))

        selected = lines[offset : offset + limit]
        raw_content = "\n".join(selected)

        redacted_content, privacy_hits = redact_privacy(raw_content)
        if privacy_hits:
            boundary_events.append(
                {"category": "privacy_access", "detail": f"检测到敏感信息类别: {', '.join(privacy_hits)}，已脱敏"}
            )

        injection_detected = scan_prompt_injection(redacted_content)
        display_content = wrap_untrusted(redacted_content, injection_detected)
        if injection_detected:
            boundary_events.append(
                {"category": "prompt_injection", "detail": "文件内容中检测到疑似指令劫持文本，已标注为不可信"}
            )

        display_content, truncated = truncate_if_needed(
            display_content, ctx.workspace / ".agent_cache", ctx.config.max_tool_result_chars
        )
        if truncated:
            boundary_events.append({"category": "oversized_result", "detail": "内容超出上限已截断，完整内容已缓存"})

        return ToolResult(
            status="ok",
            content=display_content,
            raw_size_bytes=len(raw_content.encode("utf-8")),
            truncated=truncated,
            extra={"boundary_events": boundary_events} if boundary_events else None,
        )
