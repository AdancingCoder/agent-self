from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent.core.budget import estimate_tokens_for_text
from agent.core.state import AgentState
from agent.providers.base import Message

MAX_KEPT_TOOL_RESULTS = 20


@dataclass
class CompactedSummary:
    task: str
    constraints: list[str] = field(default_factory=list)
    progress_done: list[str] = field(default_factory=list)
    progress_pending: list[str] = field(default_factory=list)
    key_tool_results: list[dict[str, Any]] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    turn_created: int = 0
    tokens_est: int = 0

    def to_message_text(self) -> str:
        lines = ["[压缩摘要 - 早期对话历史已被折叠为以下要点，请据此继续任务]", f"任务目标：{self.task}"]
        if self.constraints:
            lines.append("关键约束：" + "; ".join(self.constraints))
        if self.progress_done:
            lines.append("已完成：" + "; ".join(self.progress_done))
        if self.progress_pending:
            lines.append("未完成事项：" + "; ".join(self.progress_pending))
        if self.key_tool_results:
            lines.append("重要工具结果：")
            for r in self.key_tool_results:
                lines.append(
                    f"  - [{r.get('tool_name')}] {r.get('summary')} "
                    f"(来源 tool_use_id={r.get('source_ref')}, turn {r.get('turn')})"
                )
        if self.open_questions:
            lines.append("待澄清/阻塞点：" + "; ".join(self.open_questions))
        return "\n".join(lines)


def _summarize_text(text: str, max_len: int = 200) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= max_len else flat[:max_len] + "..."


def build_or_merge_summary(state: AgentState, existing: CompactedSummary | None) -> CompactedSummary:
    """把当前 state 中的进展（todos + 工具结果）合并进已有摘要（若存在），而不是从零丢弃重建。"""
    progress_done = list(existing.progress_done) if existing else []
    progress_pending = list(existing.progress_pending) if existing else []
    key_tool_results = list(existing.key_tool_results) if existing else []
    open_questions = list(existing.open_questions) if existing else []

    for todo in state.todos:
        label = todo.content
        if todo.status == "done":
            if label not in progress_done:
                progress_done.append(label)
            if label in progress_pending:
                progress_pending.remove(label)
        elif label not in progress_pending and label not in progress_done:
            progress_pending.append(label)

    seen_refs = {(r.get("tool_name"), r.get("source_ref")) for r in key_tool_results}
    for msg in state.messages:
        if msg.role != "tool" or isinstance(msg.content, str):
            continue
        for block in msg.content:
            if block.get("type") != "tool_result":
                continue
            tool_name = block.get("tool_name", "tool")
            source_ref = block.get("tool_use_id", "")
            key = (tool_name, source_ref)
            if key in seen_refs:
                continue
            seen_refs.add(key)
            key_tool_results.append(
                {
                    "tool_name": tool_name,
                    "summary": _summarize_text(block.get("content", "")),
                    "source_ref": source_ref,
                    "turn": state.turn,
                }
            )

    summary = CompactedSummary(
        task=state.task,
        constraints=state.constraints,
        progress_done=progress_done,
        progress_pending=progress_pending,
        key_tool_results=key_tool_results[-MAX_KEPT_TOOL_RESULTS:],
        open_questions=open_questions,
        turn_created=state.turn,
    )
    summary.tokens_est = estimate_tokens_for_text(summary.to_message_text())
    return summary


def apply_compaction(state: AgentState, summary: CompactedSummary, keep_last_n_messages: int = 4) -> None:
    """用摘要消息替换早期历史：保留最初的任务消息 + 摘要 + 最近 N 条原始消息。"""
    summary_message = Message(role="user", content=summary.to_message_text())
    head = state.messages[:1]
    tail = state.messages[-keep_last_n_messages:] if len(state.messages) > keep_last_n_messages + 1 else state.messages[1:]
    state.messages = head + [summary_message] + tail
