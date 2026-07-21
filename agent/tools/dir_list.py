from __future__ import annotations

from typing import Any

from agent.tools.base import Tool, ToolContext, ToolResult, resolve_in_workspace


class DirListTool(Tool):
    name = "dir_list"
    description = "递归列出 workspace 内某个目录下的文件（相对路径 + 大小），超出 workspace 会被拒绝，超过条数上限会截断。"
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对于 workspace 的目录路径，默认为 workspace 根目录"},
        },
        "required": [],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        rel_path = tool_input.get("path") or "."
        path = resolve_in_workspace(ctx.workspace, rel_path)
        if path is None:
            return ToolResult(status="blocked", content="路径超出 workspace 范围，已拒绝访问", error_message="path_escape")
        if not path.exists() or not path.is_dir():
            return ToolResult(status="error", content=f"目录不存在: {rel_path}", error_message="not_found")

        workspace_root = ctx.workspace.resolve()
        max_entries = ctx.config.max_dir_list_entries
        entries: list[str] = []
        truncated = False

        for i, p in enumerate(sorted(path.rglob("*"))):
            if ".agent_cache" in p.parts or ".agent_memory" in p.parts:
                continue
            if len(entries) >= max_entries:
                truncated = True
                break
            rel = p.relative_to(workspace_root)
            entries.append(f"{rel}/" if p.is_dir() else f"{rel}  ({p.stat().st_size} bytes)")

        content = "\n".join(entries) if entries else "(空目录)"
        if truncated:
            content += f"\n...[已截断，仅展示前 {max_entries} 条，超过上限的目录建议进一步用 path 参数缩小范围]"

        return ToolResult(
            status="ok",
            content=content,
            truncated=truncated,
            extra={"boundary_events": [{"category": "oversized_result", "detail": "目录条目超过上限"}]}
            if truncated
            else None,
        )
