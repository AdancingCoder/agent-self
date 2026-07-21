from __future__ import annotations

from agent.core.budget import (
    estimate_tokens_for_messages,
    estimate_tokens_for_text,
    record_usage,
    watermark_status,
)
from agent.core.state import BudgetState
from agent.providers.base import Message


def test_estimate_tokens_for_text_scales_with_length():
    short = estimate_tokens_for_text("abcd")
    long = estimate_tokens_for_text("abcd" * 100)
    assert short < long
    assert estimate_tokens_for_text("") == 0


def test_estimate_tokens_for_messages_counts_all_blocks():
    messages = [
        Message(role="user", content="hello world"),
        Message(role="assistant", content=[{"type": "text", "text": "hi there"}]),
    ]
    total = estimate_tokens_for_messages("system prompt", messages)
    assert total > estimate_tokens_for_text("system prompt")


def test_watermark_status_thresholds():
    budget = BudgetState(max_tokens=1000, soft_watermark=0.5, hard_watermark=0.8)
    budget.used_tokens_est = 400
    assert watermark_status(budget) == "ok"
    budget.used_tokens_est = 600
    assert watermark_status(budget) == "soft"
    budget.used_tokens_est = 900
    assert watermark_status(budget) == "hard"


def test_record_usage_prefers_real_usage_over_estimate():
    budget = BudgetState(max_tokens=1000)
    record_usage(budget, {"input_tokens": 100, "output_tokens": 50}, fallback_est=999)
    assert budget.used_tokens_est == 150
    assert budget.per_turn_log[-1] == 150


def test_record_usage_falls_back_to_estimate_without_real_usage():
    budget = BudgetState(max_tokens=1000)
    record_usage(budget, None, fallback_est=321)
    assert budget.used_tokens_est == 321
