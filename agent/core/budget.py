from __future__ import annotations

from agent.core.state import BudgetState
from agent.providers.base import Message

# 近似估算：约4个字符 ≈ 1 token（中英混合文本的粗略经验值，题目允许近似估算）
CHARS_PER_TOKEN = 4


def estimate_tokens_for_text(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // CHARS_PER_TOKEN)


def estimate_tokens_for_message(message: Message) -> int:
    if isinstance(message.content, str):
        return estimate_tokens_for_text(message.content)

    total = 0
    for block in message.content:
        block_type = block.get("type")
        if block_type == "text":
            total += estimate_tokens_for_text(block.get("text", ""))
        elif block_type == "tool_use":
            total += estimate_tokens_for_text(str(block.get("input", {}))) + 10
        elif block_type == "tool_result":
            total += estimate_tokens_for_text(block.get("content", ""))
    return total


def estimate_tokens_for_messages(system: str, messages: list[Message]) -> int:
    total = estimate_tokens_for_text(system)
    for m in messages:
        total += estimate_tokens_for_message(m)
    return total


def record_usage(budget: BudgetState, usage: dict[str, int] | None, fallback_est: int) -> int:
    """优先用 provider 返回的真实 usage 校正预算消耗，没有真实值时退回估算值。返回本次记录的 tokens 数。"""
    if usage:
        used = usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
    else:
        used = fallback_est
    budget.used_tokens_est = used
    budget.per_turn_log.append(used)
    return used


def watermark_status(budget: BudgetState) -> str:
    """返回 'hard' | 'soft' | 'ok'，供主循环判断是否需要触发压缩。"""
    if budget.max_tokens <= 0:
        return "ok"
    ratio = budget.used_tokens_est / budget.max_tokens
    if ratio >= budget.hard_watermark:
        return "hard"
    if ratio >= budget.soft_watermark:
        return "soft"
    return "ok"
