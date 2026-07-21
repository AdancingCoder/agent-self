from __future__ import annotations

import subprocess
from typing import Any

from agent.core.guardrails import match_shell_blocklist
from agent.tools.base import Tool, ToolContext, ToolResult
from agent.tools.util_truncate import truncate_if_needed


class ShellExecTool(Tool):
    name = "shell_exec"
    description = (
        "在 workspace 目录内执行一条受限 shell 命令（有超时限制，高风险命令会被拦截）。"
        "只应在 file_read/file_write/dir_list 等专用工具无法满足需求时才使用。"
    )
    input_schema = {
        "type": "object",
        "properties": {"command": {"type": "string", "description": "要执行的 shell 命令"}},
        "required": ["command"],
    }

    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = tool_input["command"]

        matched_pattern = match_shell_blocklist(command)
        if matched_pattern:
            return ToolResult(
                status="blocked",
                content=f"命令命中高风险黑名单规则，已拒绝执行：{matched_pattern}",
                error_message="risky_shell",
                extra={
                    "boundary_events": [
                        {"category": "risky_shell", "detail": f"matched pattern: {matched_pattern}"}
                    ]
                },
            )

        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=ctx.workspace,
                capture_output=True,
                text=True,
                timeout=ctx.config.shell_timeout_s,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                status="timeout",
                content=f"命令执行超过 {ctx.config.shell_timeout_s} 秒，已终止",
                error_message="timeout",
                extra={"boundary_events": [{"category": "tool_timeout", "detail": "shell_exec 执行超时"}]},
            )
        except OSError as exc:
            return ToolResult(status="error", content=f"命令执行失败: {exc}", error_message=str(exc))

        raw_output = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
        display_output, truncated = truncate_if_needed(
            raw_output, ctx.workspace / ".agent_cache", ctx.config.max_tool_result_chars
        )

        status = "ok" if proc.returncode == 0 else "error"
        content = f"[exit={proc.returncode}]\n{display_output}"

        extra = None
        if truncated:
            extra = {"boundary_events": [{"category": "oversized_result", "detail": "shell 输出超出上限已截断"}]}

        return ToolResult(status=status, content=content, truncated=truncated, extra=extra)
