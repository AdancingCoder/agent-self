from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["user", "assistant", "tool"]
StopReason = Literal["end_turn", "tool_use", "max_tokens", "error"]


@dataclass
class ToolSchema:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Message:
    """Provider 无关的消息表示。

    content 要么是纯文本字符串，要么是一组 block 字典，block 的 "type" 取值:
    - {"type": "text", "text": str}
    - {"type": "tool_use", "id": str, "name": str, "input": dict}         (assistant 消息)
    - {"type": "tool_result", "tool_use_id": str, "content": str, "is_error": bool}  (tool 消息)
    """

    role: Role
    content: str | list[dict[str, Any]]


@dataclass
class ModelResponse:
    text: str | None
    tool_calls: list[ToolUseBlock]
    stop_reason: StopReason
    usage: dict[str, int] | None
    raw: Any = None


class Provider(ABC):
    @abstractmethod
    def chat(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSchema],
        max_tokens: int = 4096,
    ) -> ModelResponse:
        ...


def assistant_message(text: str | None, tool_calls: list[ToolUseBlock]) -> Message:
    blocks: list[dict[str, Any]] = []
    if text:
        blocks.append({"type": "text", "text": text})
    for call in tool_calls:
        blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.input})
    return Message(role="assistant", content=blocks)


def tool_result_message(results: list[tuple[str, str, str, bool]]) -> Message:
    """results: list of (tool_use_id, tool_name, content, is_error).

    tool_name 不是 Anthropic/OpenAI 协议要求的字段，只是附加在 block 字典里，
    供 core.compaction 在压缩时按工具名归类关键结果使用；provider 适配层转换时会忽略这个多余字段。
    """
    blocks = [
        {"type": "tool_result", "tool_use_id": tid, "tool_name": tool_name, "content": content, "is_error": is_error}
        for tid, tool_name, content, is_error in results
    ]
    return Message(role="tool", content=blocks)
