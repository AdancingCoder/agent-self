from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from agent.providers.base import Message

TodoStatus = Literal["pending", "in_progress", "done", "blocked"]
ToolCallStatus = Literal["ok", "error", "timeout", "blocked", "pending_confirmation"]


@dataclass
class TodoItem:
    id: str
    content: str
    status: TodoStatus = "pending"


@dataclass
class ToolCallRecord:
    turn: int
    tool_name: str
    input_signature: str
    status: ToolCallStatus


@dataclass
class BudgetState:
    max_tokens: int
    soft_watermark: float = 0.7
    hard_watermark: float = 0.9
    used_tokens_est: int = 0
    per_turn_log: list[int] = field(default_factory=list)


@dataclass
class AgentState:
    task: str
    constraints: list[str] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)
    todos: list[TodoItem] = field(default_factory=list)
    key_tool_results: list[dict[str, Any]] = field(default_factory=list)
    loaded_skills: set[str] = field(default_factory=set)
    tool_call_history: list[ToolCallRecord] = field(default_factory=list)
    budget: BudgetState = field(default_factory=lambda: BudgetState(max_tokens=100_000))
    turn: int = 0
    final_answer: str | None = None
    termination_reason: str | None = None
