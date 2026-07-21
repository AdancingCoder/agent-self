from __future__ import annotations

from typing import Any

from agent.providers.base import Message, ModelResponse, Provider, ToolSchema, ToolUseBlock


class AnthropicProvider(Provider):
    def __init__(self, api_key: str, model: str) -> None:
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def chat(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSchema],
        max_tokens: int = 4096,
    ) -> ModelResponse:
        anthropic_messages = [self._to_anthropic_message(m) for m in messages]
        anthropic_tools = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
        ]

        response = self._client.messages.create(
            model=self._model,
            system=system,
            messages=anthropic_messages,
            tools=anthropic_tools or None,
            max_tokens=max_tokens,
        )

        text_parts: list[str] = []
        tool_calls: list[ToolUseBlock] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolUseBlock(id=block.id, name=block.name, input=block.input))

        if response.stop_reason == "tool_use":
            stop_reason = "tool_use"
        elif response.stop_reason == "max_tokens":
            stop_reason = "max_tokens"
        else:
            stop_reason = "end_turn"

        usage = None
        if response.usage:
            usage = {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            }

        return ModelResponse(
            text="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            usage=usage,
            raw=response,
        )

    @staticmethod
    def _to_anthropic_message(message: Message) -> dict[str, Any]:
        if isinstance(message.content, str):
            role = "user" if message.role == "tool" else message.role
            return {"role": role, "content": message.content}

        blocks: list[dict[str, Any]] = []
        for block in message.content:
            if block["type"] == "text":
                blocks.append({"type": "text", "text": block["text"]})
            elif block["type"] == "tool_use":
                blocks.append(
                    {"type": "tool_use", "id": block["id"], "name": block["name"], "input": block["input"]}
                )
            elif block["type"] == "tool_result":
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block["tool_use_id"],
                        "content": block["content"],
                        "is_error": block.get("is_error", False),
                    }
                )

        # Anthropic 没有独立的 "tool" role，tool_result block 要放进 role="user" 的消息里
        role = "user" if message.role == "tool" else message.role
        return {"role": role, "content": blocks}
