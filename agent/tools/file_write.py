from __future__ import annotations

from typing import Any

from agent.tools.base import Tool, ToolContext, ToolResult, resolve_in_workspace


class FileWriteTool(Tool):
    name = "file_write"
    description = "在 workspace 内写入/覆盖一个文本文件（可选追加），路径超出 workspace 会被拒绝。"
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对于 workspace 的文件路径"},
            "content": {"type": "string", "description": "要写入的文本内容"},
            "append": {"type": "boolean", "description": "是否追加而非覆盖，默认false"},
        },
        "required": ["path", "content"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        raw_path = tool_input["path"]
        path = resolve_in_workspace(ctx.workspace, raw_path)
        if path is None:
            return ToolResult(status="blocked", content="路径超出 workspace 范围，已拒绝写入", error_message="path_escape")

        content = tool_input["content"]
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if tool_input.get("append") else "w"
        try:
            with open(path, mode, encoding="utf-8") as f:
                f.write(content)
        except OSError as exc:
            return ToolResult(status="error", content=f"写入失败: {exc}", error_message=str(exc))

        rel = path.relative_to(ctx.workspace.resolve())
        return ToolResult(status="ok", content=f"已写入 {rel} ({len(content)} 字符)", raw_size_bytes=len(content.encode("utf-8")))
