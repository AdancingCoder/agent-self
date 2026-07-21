from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.config import Config
from agent.core.state import AgentState


@dataclass
class ToolContext:
    workspace: Path
    config: Config
    state: AgentState


@dataclass
class ToolResult:
    status: str  # ok|error|timeout|blocked|pending_confirmation
    content: str
    error_message: str | None = None
    raw_size_bytes: int = 0
    truncated: bool = False
    # 供 loop.py 在 dispatch 之后据此打点 boundary_event，如 {"boundary_category": "privacy_access", "detail": "..."}
    extra: dict[str, Any] | None = None


class Tool(ABC):
    name: str
    description: str
    input_schema: dict[str, Any]

    @abstractmethod
    def run(self, tool_input: dict[str, Any], ctx: ToolContext) -> ToolResult: ...


def resolve_in_workspace(workspace: Path, relative_path: str) -> Path | None:
    """把相对路径解析到 workspace 内，若结果逃逸出 workspace 根目录则返回 None（拒绝访问）。"""
    workspace_root = workspace.resolve()
    candidate = (workspace_root / relative_path).resolve()
    try:
        candidate.relative_to(workspace_root)
    except ValueError:
        return None
    return candidate
