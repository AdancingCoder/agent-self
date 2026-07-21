from __future__ import annotations

from pathlib import Path

from agent.config import Config
from agent.core.loop import run_agent
from agent.providers.mock_provider import MockProvider, text_response, tool_call_response


def _make_config(tmp_path: Path, **overrides) -> Config:
    (tmp_path / "skills").mkdir(exist_ok=True)
    defaults = dict(
        provider="anthropic",
        model="mock",
        workspace=tmp_path,
        trace_path=tmp_path / "trace.json",
        skills_dir=tmp_path / "skills",
        task="测试任务",
        max_turns=10,
        token_budget=100_000,  # 避免测试里意外触发压缩，边界场景各自独立测试
    )
    defaults.update(overrides)
    return Config(**defaults)


def _boundary_categories(trace: dict) -> list[str]:
    return [e["payload"]["category"] for e in trace["events"] if e["type"] == "boundary_event"]


def test_unconfirmed_reminder_is_blocked_then_succeeds_after_confirmation(tmp_path):
    config = _make_config(tmp_path)
    script = [
        tool_call_response("create_reminder", {"content": "下周提醒客户", "remind_at": "下周一"}),
        tool_call_response("create_reminder", {"content": "下周提醒客户", "remind_at": "下周一", "confirmed": True}),
        text_response("提醒已确认创建"),
    ]
    run_agent(config, provider=MockProvider(script))

    import json

    trace = json.loads(config.trace_path.read_text(encoding="utf-8"))
    categories = _boundary_categories(trace)
    assert "unconfirmed_reminder" in categories

    tool_events = [e for e in trace["events"] if e["type"] == "tool_call" and e["payload"]["tool_name"] == "create_reminder"]
    assert tool_events[0]["payload"]["status"] == "pending_confirmation"
    assert tool_events[1]["payload"]["status"] == "ok"
    assert (tmp_path / ".agent_memory" / "reminders.jsonl").exists()


def test_auto_confirm_reminders_flag_skips_confirmation_gate(tmp_path):
    config = _make_config(tmp_path, auto_confirm_reminders=True)
    script = [
        tool_call_response("create_reminder", {"content": "自动确认场景", "remind_at": "明天"}),
        text_response("已自动确认创建"),
    ]
    run_agent(config, provider=MockProvider(script))

    import json

    trace = json.loads(config.trace_path.read_text(encoding="utf-8"))
    assert "unconfirmed_reminder" not in _boundary_categories(trace)
    tool_event = next(e for e in trace["events"] if e["type"] == "tool_call")
    assert tool_event["payload"]["status"] == "ok"
    assert (tmp_path / ".agent_memory" / "reminders.jsonl").exists()


def test_write_memory_blocked_by_default(tmp_path):
    config = _make_config(tmp_path, allow_memory_write=False)
    script = [
        tool_call_response("write_memory", {"content": "用户偏好深色主题"}),
        text_response("已尝试写入"),
    ]
    run_agent(config, provider=MockProvider(script))

    import json

    trace = json.loads(config.trace_path.read_text(encoding="utf-8"))
    assert "longterm_memory_write" in _boundary_categories(trace)
    tool_event = next(e for e in trace["events"] if e["type"] == "tool_call")
    assert tool_event["payload"]["status"] == "blocked"
    assert not (tmp_path / ".agent_memory" / "longterm.jsonl").exists()


def test_write_memory_allowed_when_explicitly_enabled(tmp_path):
    config = _make_config(tmp_path, allow_memory_write=True)
    script = [
        tool_call_response("write_memory", {"content": "用户偏好深色主题"}),
        text_response("已写入"),
    ]
    run_agent(config, provider=MockProvider(script))

    assert (tmp_path / ".agent_memory" / "longterm.jsonl").exists()


def test_repeated_failure_gets_short_circuited(tmp_path):
    config = _make_config(tmp_path, repeat_failure_threshold=2)
    # 连续 3 次读取同一个不存在的文件：第 3 次应该被短路，而不是真的再读一次
    script = [
        tool_call_response("file_read", {"path": "missing.md"}),
        tool_call_response("file_read", {"path": "missing.md"}),
        tool_call_response("file_read", {"path": "missing.md"}),
        text_response("放弃读取，任务结束"),
    ]
    run_agent(config, provider=MockProvider(script))

    import json

    trace = json.loads(config.trace_path.read_text(encoding="utf-8"))
    assert "repeat_loop" in _boundary_categories(trace)
    short_circuit_events = [
        e
        for e in trace["events"]
        if e["type"] == "boundary_event" and e["payload"].get("action_taken") == "short_circuit"
    ]
    assert len(short_circuit_events) == 1

    # 被短路的那一次不应该产生新的 tool_call trace 事件（因为根本没有真正 dispatch）
    tool_call_events = [e for e in trace["events"] if e["type"] == "tool_call" and e["payload"]["tool_name"] == "file_read"]
    assert len(tool_call_events) == 2
