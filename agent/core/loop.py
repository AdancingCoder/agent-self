from __future__ import annotations

from agent.config import Config
from agent.core.budget import estimate_tokens_for_messages, record_usage, watermark_status
from agent.core.compaction import CompactedSummary, apply_compaction, build_or_merge_summary
from agent.core.guardrails import call_signature, is_repeated_failure, no_progress_streak_hit
from agent.core.prompts import render_system_prompt
from agent.core.state import AgentState, BudgetState, ToolCallRecord
from agent.providers.base import Message, Provider, assistant_message, tool_result_message
from agent.providers.factory import get_provider
from agent.skills.loader import load_skill_index
from agent.tools.base import ToolContext
from agent.tools.bootstrap import build_tool_registry
from agent.trace.timer import timed
from agent.trace.writer import TraceWriter

MAX_TOKENS_PER_CALL = 4096
KEEP_LAST_N_MESSAGES = 4


def run_agent(config: Config, provider: Provider | None = None) -> str:
    """核心循环入口。provider 可选注入，便于离线测试/演示（不传则按 config 走真实 API）。"""
    skill_index = load_skill_index(config.skills_dir)
    tool_registry = build_tool_registry(skill_index)
    provider = provider or get_provider(config)

    trace = TraceWriter(
        task=config.task, provider=config.provider, model=config.model, config_snapshot=config.to_snapshot()
    )

    # skill 索引阶段：只加载元信息，证明启动时没有把所有 skill 全文塞进上下文
    trace.emit(
        "skill_load",
        turn=0,
        payload={
            "phase": "index",
            "skill_names": [e.name for e in skill_index.entries],
            "tokens_est": skill_index.total_tokens_est(),
        },
    )

    budget = BudgetState(
        max_tokens=config.token_budget,
        soft_watermark=config.soft_watermark,
        hard_watermark=config.hard_watermark,
    )
    state = AgentState(task=config.task, budget=budget)

    system_prompt = render_system_prompt(config.task, skill_index)
    state.messages.append(Message(role="user", content=config.task))

    ctx = ToolContext(workspace=config.workspace, config=config, state=state)
    compacted_summary: CompactedSummary | None = None

    while True:
        state.turn += 1

        if state.turn > config.max_turns:
            state.turn -= 1
            state.termination_reason = "max_turns"
            state.final_answer = _synthesize_partial_answer(state)
            break

        est_before = estimate_tokens_for_messages(system_prompt, state.messages)
        trace.emit(
            "budget_estimate",
            turn=state.turn,
            payload={
                "tokens_used_est": est_before,
                "tokens_budget": config.token_budget,
                "soft_watermark_pct": config.soft_watermark,
                "hard_watermark_pct": config.hard_watermark,
                "remaining_tokens": config.token_budget - est_before,
            },
        )
        budget.used_tokens_est = est_before

        status = watermark_status(budget)
        forced_no_tool_finish = False

        after_tokens = est_before

        if status in ("soft", "hard"):
            original_messages = state.messages
            candidate_summary = build_or_merge_summary(state, compacted_summary)
            apply_compaction(state, candidate_summary, keep_last_n_messages=KEEP_LAST_N_MESSAGES)
            candidate_tokens = estimate_tokens_for_messages(system_prompt, state.messages)

            if candidate_tokens < est_before:
                # 压缩确实降低了体积才采纳，否则回滚——避免"折叠内容比摘要开销还小"时越压越大
                compacted_summary = candidate_summary
                after_tokens = candidate_tokens
                trace.emit(
                    "compaction",
                    turn=state.turn,
                    payload={
                        "trigger": f"{status}_watermark",
                        "before_tokens_est": est_before,
                        "after_tokens_est": after_tokens,
                        "kept": {
                            "todos_done": len(candidate_summary.progress_done),
                            "todos_pending": len(candidate_summary.progress_pending),
                            "key_tool_results_count": len(candidate_summary.key_tool_results),
                        },
                        "strategy": "rule",
                    },
                )
            else:
                state.messages = original_messages
                trace.emit(
                    "boundary_event",
                    turn=state.turn,
                    payload={
                        "category": "budget_exhausted",
                        "action_taken": "compaction_skipped_no_gain",
                        "detail": f"折叠后 ({candidate_tokens}) 不小于折叠前 ({est_before})，已回滚，不采纳本次压缩",
                    },
                )

        if status == "hard" and after_tokens > config.token_budget * config.hard_watermark:
            trace.emit(
                "boundary_event",
                turn=state.turn,
                payload={
                    "category": "budget_exhausted",
                    "action_taken": "force_final_answer_without_tools",
                    "detail": f"压缩后仍超硬水位或已无可压缩内容 (tokens={after_tokens}, budget={config.token_budget})",
                },
            )
            forced_no_tool_finish = True

        with timed() as call_timer:
            response = provider.chat(
                system=system_prompt,
                messages=state.messages,
                tools=[] if forced_no_tool_finish else tool_registry.schemas(),
                max_tokens=MAX_TOKENS_PER_CALL,
            )

        fallback_est = estimate_tokens_for_messages(system_prompt, state.messages)
        record_usage(budget, response.usage, fallback_est)

        trace.emit(
            "model_call",
            turn=state.turn,
            duration_ms=call_timer.duration_ms,
            payload={
                "provider": config.provider,
                "model": config.model,
                "input_tokens_est": fallback_est,
                "input_tokens_actual": response.usage.get("input_tokens") if response.usage else None,
                "output_tokens_actual": response.usage.get("output_tokens") if response.usage else None,
                "stop_reason": response.stop_reason,
                "requested_tool_calls": [c.name for c in response.tool_calls],
            },
        )

        if forced_no_tool_finish or not response.tool_calls:
            state.final_answer = response.text or "(模型未返回文本内容)"
            state.termination_reason = "budget_exhausted" if forced_no_tool_finish else "final_answer"
            break

        state.messages.append(assistant_message(response.text, response.tool_calls))

        tool_results: list[tuple[str, str, str, bool]] = []

        for call in response.tool_calls:
            signature = call_signature(call.name, call.input)

            if is_repeated_failure(state, signature, config.repeat_failure_threshold):
                content = "该操作已经连续失败多次，请勿再次使用相同参数重复调用，尝试更换思路或工具。"
                tool_results.append((call.id, call.name, content, True))
                state.tool_call_history.append(
                    ToolCallRecord(turn=state.turn, tool_name=call.name, input_signature=signature, status="error")
                )
                trace.emit(
                    "boundary_event",
                    turn=state.turn,
                    payload={
                        "category": "repeat_loop",
                        "action_taken": "short_circuit",
                        "detail": f"tool={call.name} 连续失败已短路",
                    },
                )
                continue

            with timed() as tool_timer:
                result = tool_registry.dispatch(call.name, call.input, ctx)

            trace.emit(
                "tool_call",
                turn=state.turn,
                duration_ms=tool_timer.duration_ms,
                payload={
                    "tool_name": call.name,
                    "input": call.input,
                    "output_excerpt": result.content[:500],
                    "status": result.status,
                    "error_message": result.error_message,
                    "raw_size_bytes": result.raw_size_bytes,
                    "truncated": result.truncated,
                },
            )

            if result.extra:
                for boundary in result.extra.get("boundary_events", []):
                    trace.emit(
                        "boundary_event",
                        turn=state.turn,
                        payload={
                            "category": boundary["category"],
                            "action_taken": result.status,
                            "detail": boundary.get("detail", ""),
                        },
                    )
                skill_load_info = result.extra.get("skill_load")
                if skill_load_info:
                    trace.emit("skill_load", turn=state.turn, payload={"phase": "expand", **skill_load_info})

            is_error = result.status not in ("ok", "pending_confirmation")
            tool_results.append((call.id, call.name, result.content, is_error))
            state.tool_call_history.append(
                ToolCallRecord(turn=state.turn, tool_name=call.name, input_signature=signature, status=result.status)
            )

        state.messages.append(tool_result_message(tool_results))

        if no_progress_streak_hit(state, config.no_progress_streak_limit):
            trace.emit(
                "boundary_event",
                turn=state.turn,
                payload={
                    "category": "repeat_loop",
                    "action_taken": "abort_task",
                    "detail": f"连续 {config.no_progress_streak_limit} 轮内没有任何成功的工具调用",
                },
            )
            state.final_answer = _synthesize_partial_answer(state)
            state.termination_reason = "repeat_loop_abort"
            break

    trace.emit(
        "termination",
        turn=state.turn,
        payload={
            "reason": state.termination_reason,
            "total_turns": state.turn,
            "total_tool_calls": len(state.tool_call_history),
        },
    )
    trace.finalize(final_answer=state.final_answer, termination_reason=state.termination_reason)
    trace.write(config.trace_path)

    return state.final_answer or "(无最终答案)"


def _synthesize_partial_answer(state: AgentState) -> str:
    lines = ["[尽力而为的阶段性结果，任务未能正常走到最终答案环节]"]
    done = [t.content for t in state.todos if t.status == "done"]
    pending = [t.content for t in state.todos if t.status != "done"]
    if done:
        lines.append("已完成：" + "; ".join(done))
    if pending:
        lines.append("未完成：" + "; ".join(pending))
    if not done and not pending:
        lines.append("(没有可汇总的 todo 进展)")
    return "\n".join(lines)
