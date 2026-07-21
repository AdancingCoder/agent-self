from __future__ import annotations

import json
from typing import Any

from agent.providers.base import Message, ModelResponse, Provider, ToolSchema, ToolUseBlock


class OpenAIProvider(Provider):
    def __init__(self, api_key: str, model: str, base_url: str | None = None) -> None:
        import openai

        # base_url 支持指向任意 OpenAI 兼容端点（如阿里云百炼 DashScope 的 compatible-mode）
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self._model = model

    def chat(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSchema],
        max_tokens: int = 4096,
    ) -> ModelResponse:
        openai_messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            openai_messages.extend(self._to_openai_messages(m))

        openai_tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
            }
            for t in tools
        ]

        response = self._client.chat.completions.create(
            model=self._model,
            messages=openai_messages,
            tools=openai_tools or None,
            max_tokens=max_tokens,
        )

        choice = response.choices[0]
        text = choice.message.content
        tool_calls: list[ToolUseBlock] = []
        for call in choice.message.tool_calls or []:
            tool_calls.append(
                ToolUseBlock(
                    id=call.id,
                    name=call.function.name,
                    input=json.loads(call.function.arguments or "{}"),
                )
            )

        if choice.finish_reason == "tool_calls":
            stop_reason = "tool_use"
        elif choice.finish_reason == "length":
            stop_reason = "max_tokens"
        else:
            stop_reason = "end_turn"

        usage = None
        if response.usage:
            usage = {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            }

        return ModelResponse(text=text, tool_calls=tool_calls, stop_reason=stop_reason, usage=usage, raw=response)

    @staticmethod
    def _to_openai_messages(message: Message) -> list[dict[str, Any]]:
        if isinstance(message.content, str):
            return [{"role": message.role, "content": message.content}]

        if message.role == "assistant":
            text_parts = [b["text"] for b in message.content if b["type"] == "text"]
            tool_use_blocks = [b for b in message.content if b["type"] == "tool_use"]
            msg: dict[str, Any] = {"role": "assistant", "content": "\n".join(text_parts) or None}
            if tool_use_blocks:
                msg["tool_calls"] = [
                    {
                        "id": b["id"],
                        "type": "function",
                        "function": {
                            "name": b["name"],
                            "arguments": json.dumps(b["input"], ensure_ascii=False),
                        },
                    }
                    for b in tool_use_blocks
                ]
            return [msg]

        # role == "tool": 每个 tool_result block 拆成一条独立的 role="tool" 消息
        return [
            {"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]}
            for b in message.content
            if b["type"] == "tool_result"
        ]
