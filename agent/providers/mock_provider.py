from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent.core.budget import estimate_tokens_for_messages
from agent.providers.base import Message, ModelResponse, Provider, ToolSchema, ToolUseBlock

StepFn = Callable[[str, list[Message], list[ToolSchema]], ModelResponse]


class MockProvider(Provider):
    """确定性的离线 provider：不调用任何真实模型 API，仅用于没有 API key 时自测核心循环/压缩/边界处理逻辑，
    以及生成用于交付的示例 trace（真实提交请使用 anthropic/openai provider）。

    构造时传入一个"脚本"，每次 chat() 依次弹出一个步骤函数执行；步骤函数可以读取当前
    messages 动态决定返回内容，从而模拟一段真实的多轮 tool-use 轨迹。
    """

    def __init__(self, script: list[StepFn]) -> None:
        self._script = list(script)
        self._step_index = 0

    def chat(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSchema],
        max_tokens: int = 4096,
    ) -> ModelResponse:
        if self._step_index >= len(self._script):
            return ModelResponse(
                text="[mock] 脚本已耗尽，返回默认收尾答案。",
                tool_calls=[],
                stop_reason="end_turn",
                usage=_fake_usage(system, messages),
            )
        step = self._script[self._step_index]
        self._step_index += 1
        return step(system, messages, tools)


def text_response(text: str) -> StepFn:
    def _fn(system: str, messages: list[Message], tools: list[ToolSchema]) -> ModelResponse:
        return ModelResponse(text=text, tool_calls=[], stop_reason="end_turn", usage=_fake_usage(system, messages))

    return _fn


def tool_call_response(tool_name: str, tool_input: dict[str, Any], call_id: str | None = None) -> StepFn:
    def _fn(system: str, messages: list[Message], tools: list[ToolSchema]) -> ModelResponse:
        call = ToolUseBlock(id=call_id or f"call_{tool_name}_{len(messages)}", name=tool_name, input=tool_input)
        return ModelResponse(
            text=None, tool_calls=[call], stop_reason="tool_use", usage=_fake_usage(system, messages)
        )

    return _fn


def _fake_usage(system: str, messages: list[Message]) -> dict[str, int]:
    input_tokens = estimate_tokens_for_messages(system, messages)
    return {"input_tokens": input_tokens, "output_tokens": 50}
