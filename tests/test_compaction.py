from __future__ import annotations

from agent.core.compaction import apply_compaction, build_or_merge_summary
from agent.core.state import AgentState, TodoItem
from agent.providers.base import Message


def _make_state_with_history() -> AgentState:
    state = AgentState(task="生成报告", constraints=["不要泄露隐私信息"])
    state.turn = 3
    state.todos = [
        TodoItem(id="t1", content="读取 data 目录", status="done"),
        TodoItem(id="t2", content="撰写报告", status="in_progress"),
    ]
    state.messages = [
        Message(role="user", content="生成报告"),
        Message(role="assistant", content=[{"type": "tool_use", "id": "c1", "name": "dir_list", "input": {}}]),
        Message(
            role="tool",
            content=[{"type": "tool_result", "tool_use_id": "c1", "tool_name": "dir_list", "content": "a.md\nb.md", "is_error": False}],
        ),
        Message(role="assistant", content=[{"type": "tool_use", "id": "c2", "name": "file_read", "input": {"path": "a.md"}}]),
        Message(
            role="tool",
            content=[
                {
                    "type": "tool_result",
                    "tool_use_id": "c2",
                    "tool_name": "file_read",
                    "content": "文件 a.md 的内容 " * 50,
                    "is_error": False,
                }
            ],
        ),
    ]
    return state


def test_build_or_merge_summary_captures_progress_and_tool_results():
    state = _make_state_with_history()
    summary = build_or_merge_summary(state, existing=None)

    assert "读取 data 目录" in summary.progress_done
    assert "撰写报告" in summary.progress_pending
    assert len(summary.key_tool_results) == 2
    tool_names = {r["tool_name"] for r in summary.key_tool_results}
    assert tool_names == {"dir_list", "file_read"}


def test_build_or_merge_summary_merges_with_existing_without_duplicating():
    state = _make_state_with_history()
    first = build_or_merge_summary(state, existing=None)

    # 第二次压缩时，历史里追加了一条新的工具结果，同时旧结果的 tool_use_id 不变
    state.messages.append(Message(role="assistant", content=[{"type": "tool_use", "id": "c3", "name": "todo", "input": {}}]))
    state.messages.append(
        Message(
            role="tool",
            content=[{"type": "tool_result", "tool_use_id": "c3", "tool_name": "todo", "content": "已更新", "is_error": False}],
        )
    )
    second = build_or_merge_summary(state, existing=first)

    # 旧的两条 + 新的一条，且没有重复
    assert len(second.key_tool_results) == 3
    refs = [(r["tool_name"], r["source_ref"]) for r in second.key_tool_results]
    assert len(refs) == len(set(refs))


def test_apply_compaction_keeps_task_message_and_recent_tail():
    state = _make_state_with_history()
    summary = build_or_merge_summary(state, existing=None)
    original_first_message = state.messages[0]

    apply_compaction(state, summary, keep_last_n_messages=2)

    assert state.messages[0] is original_first_message  # 任务消息必须保留
    assert state.messages[1].content == summary.to_message_text()
    assert len(state.messages) == 1 + 1 + 2  # 头 + 摘要 + 尾部2条


def test_summary_text_contains_key_sections():
    state = _make_state_with_history()
    summary = build_or_merge_summary(state, existing=None)
    text = summary.to_message_text()
    assert "生成报告" in text
    assert "已完成" in text
    assert "未完成事项" in text
    assert "重要工具结果" in text
