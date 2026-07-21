# AI Agent 机试题实现计划

## Context

`agent开发机试题.md` 是一道 AI Agent 架构设计机试题，要求从 0 实现一个命令行 AI Agent，考察重点不是代码量而是架构品味：核心循环的终止条件设计、skill 渐进式加载（而非全量塞入上下文）、token 预算与压缩策略、边界处理覆盖度（10类场景）、以及可复盘的结构化 trace。当前目录 `D:\1hello\daima\agent-self` 是空项目，只有需求文档本身。

已与用户确认的技术决策：
- **语言**：Python 3.11+
- **模型 API**：同时支持 Anthropic 和 OpenAI，通过配置切换 provider
- **Shell 工具**：实现受限 shell 执行（工作目录限制、超时、黑名单防护）
- **Token 估算**：近似估算（字符数/4 左右的粗略公式），不引入 tiktoken 等重依赖

## 目录结构

```
agent-self/
├── pyproject.toml                    # console-script: agent = agent.cli:main
├── README.md
├── .env.example                      # ANTHROPIC_API_KEY / OPENAI_API_KEY / PROVIDER / MODEL
├── agent/
│   ├── cli.py                        # argparse 入口："agent run ..."
│   ├── config.py                     # Config dataclass + 环境变量/CLI 合并
│   ├── core/
│   │   ├── loop.py                   # 主循环编排（turn 管理、终止判断）
│   │   ├── state.py                  # AgentState / TodoItem / Message / ToolCallRecord
│   │   ├── budget.py                 # token 估算 + BudgetState + 水位线判断
│   │   ├── compaction.py             # 压缩策略（规则式摘要 + 消息重写）
│   │   ├── guardrails.py             # 重复失败检测 / injection 扫描 / 越界处理调度
│   │   └── prompts.py                # system prompt 模板拼装（含 skill 索引渲染）
│   ├── providers/
│   │   ├── base.py                   # Provider ABC + 统一 Message/ToolUseBlock/ModelResponse
│   │   ├── anthropic_provider.py
│   │   ├── openai_provider.py
│   │   └── factory.py                # get_provider(config)
│   ├── tools/
│   │   ├── base.py                   # Tool ABC + ToolContext + ToolResult
│   │   ├── registry.py               # 注册/schema导出(按provider)/统一dispatch
│   │   ├── util_truncate.py          # 共享的超大结果截断/缓存函数
│   │   ├── file_read.py              # offset/limit/max_bytes + 隐私扫描/脱敏
│   │   ├── file_write.py             # workspace jail + 覆盖确认策略
│   │   ├── dir_list.py               # 目录检索（结果条数上限）
│   │   ├── todo.py                   # todo 状态管理
│   │   ├── datetime_tool.py          # 时间获取
│   │   ├── reminder.py               # 提醒创建（confirmed 门控）
│   │   └── shell_exec.py             # 受限 shell（jail/timeout/黑名单）
│   ├── skills/
│   │   ├── loader.py                 # 扫描 skills 目录，解析 frontmatter 建索引
│   │   ├── index.py                  # SkillIndexEntry / SkillIndex + prompt 渲染
│   │   └── expander.py               # load_skill 工具实现（按需展开全文）
│   ├── trace/
│   │   ├── events.py                 # 各事件类型 dataclass + 枚举
│   │   ├── writer.py                 # TraceWriter：append/finalize/写 json
│   │   └── timer.py                  # 计时上下文管理器（duration_ms）
│   └── memory/
│       └── longterm.py               # 长期记忆写入工具 + 门控（默认关闭）
├── skills/                           # 示例 skill 库
│   ├── report-writing/SKILL.md
│   └── data-summarization/SKILL.md
├── workspace/data/                   # 示例任务输入文档
├── examples/trace_sample.json        # 交付物：完整 trace 样例
└── tests/
    ├── test_budget.py
    ├── test_compaction.py
    ├── test_shell_exec.py
    ├── test_skills_loader.py
    └── test_guardrails.py
```

单文件控制在 200~400 行；`loop.py`/`shell_exec.py`/`compaction.py` 若超限则再拆（如从 `loop.py` 拆出 `turn_executor.py`）。

## 核心数据结构

**Trace 事件**（`trace/events.py`）：统一信封 `{event_id, ts, run_id, turn, type, duration_ms, payload}`，`type` ∈ `model_call|tool_call|skill_load|budget_estimate|compaction|boundary_event|termination`。各类型 payload 字段：
- `model_call`: provider/model/input_tokens_est/output_tokens_est/*_actual(来自真实usage)/stop_reason/requested_tool_calls/latency_ms
- `tool_call`: tool_name/input/output_excerpt/status(ok|error|timeout|blocked|pending_confirmation)/error_message/raw_size_bytes/truncated/duration_ms
- `skill_load`: phase(index|expand)/skill_name/tokens_est/already_loaded
- `budget_estimate`: tokens_used_est/tokens_budget/soft_watermark_pct/hard_watermark_pct/remaining_tokens
- `compaction`: trigger/before_tokens_est/after_tokens_est/folded_turn_range/kept/strategy
- `boundary_event`: category(对应10类边界场景)/action_taken/detail
- `termination`: reason(final_answer|max_turns|budget_exhausted|repeat_loop_abort)/totals

顶层 trace 文件：`{run_id, task, provider, model, started_at, ended_at, config_snapshot, events[], final_answer, termination_reason}`。

**AgentState**（`core/state.py`）：`task, constraints, messages, todos: list[TodoItem], key_tool_results, loaded_skills, tool_call_history: list[ToolCallRecord], budget: BudgetState, turn, final_answer, termination_reason`。

**SkillIndex**（`skills/index.py`）：`SkillIndexEntry{name, description, path, triggers, tokens_est}`，`SkillIndex.render_for_prompt()` 只渲染"name: description"元信息行，不含正文。

**CompactedSummary**（`core/compaction.py`）：`task, constraints, progress_done, progress_pending, key_tool_results, open_questions, turn_created, tokens_est`。压缩是**合并更新**而非一次性丢弃——每次触发时把已有摘要与新增进展合并再渲染，避免多轮压缩后摘要无限堆叠。

## 核心循环流程（`core/loop.py`）

```
init state + skill index（仅索引，emit skill_load(phase=index)）
system_prompt = render(task, skill_index, tool_registry)

loop:
    turn += 1
    if turn > max_turns: terminate(max_turns)

    est = estimate_tokens(messages); emit budget_estimate
    if est > budget * hard_watermark:
        compact(hard); 若压缩后仍超 → 移除工具、强制收尾一轮 → terminate(budget_exhausted)
    elif est > budget * soft_watermark:
        compact(soft)

    response = provider.chat(...); emit model_call
    if no tool_calls: final_answer = response.text; terminate(final_answer)

    for call in response.tool_calls:
        sig = signature(name, input)
        if is_repeated_failure(sig, threshold=2):
            short-circuit with guidance message; emit boundary_event(repeat_loop)
        else:
            result = execute_tool(...)  # 内部含超时/越界/脱敏/黑名单
        append tool_result_message; record ToolCallRecord

    if no_progress_streak >= 3:  # todos 与近3轮工具调用签名均未变化
        emit boundary_event(repeat_loop); synthesize partial answer; terminate(repeat_loop_abort)

emit termination; trace.write()
```

**终止条件（4类，明确互斥）**：模型不再调用工具 → `final_answer`；超过 `max_turns` → 安全上限；硬水位后仍超预算 → 强制收尾 → `budget_exhausted`；连续无进展 ≥3 轮 → `repeat_loop_abort`（用已有 `key_tool_results`/`todos` 合成尽力而为的答案）。

**重复失败检测**：`(tool_name, normalized_input)` 的 hash 作为签名，连续失败计数达阈值后短路，不再真正执行。

## 边界处理策略（10类场景 → 具体机制）

1. **工具失败**：`registry` 统一 try/except，异常转 `ToolResult(status="error")` 反馈给模型，不中断循环。
2. **工具超时**：`shell_exec` 用 `subprocess.run(timeout=..., cwd=workspace)`，捕获超时后 kill 进程树；`dir_list` 设最大遍历条目数作为等效保护。
3. **工具结果过大**：`util_truncate.py` 统一截断（保留头尾+提示已截断），完整内容写入 `workspace/.agent_cache/<hash>.txt`，模型可用 `file_read(offset/limit)` 再取。
4. **prompt injection**：system prompt 声明工具返回内容不可信；对工具文本输出做正则启发式扫描（"ignore previous instructions" 等模式），命中时给 tool_result 包裹 `<untrusted_tool_output warning>` 标签，记录 boundary_event，但不拦截数据本身。
5. **隐私数据访问**：`file_read` 正则检测手机号/身份证号/`password=`/`.env`/`.ssh` 等敏感模式，命中则脱敏后返回；所有文件类工具强制 `Path.resolve()` 校验目标必须在 workspace 根目录内。
6. **长期记忆写入**：独立 `write_memory` 工具，仅能写 `workspace/.agent_memory/`，默认 `--allow-memory-write` 关闭时直接 `status="blocked"`。
7. **未经确认的提醒创建**：`reminder` 工具 input schema 要求 `confirmed: bool`，非 true 时不落盘，返回 `pending_confirmation`。
8. **高风险 shell 命令**：正则黑名单覆盖 `rm -rf`/`sudo`/`mkfs`/`dd if=`/fork bomb/`curl|sh`/`chmod -R 777 /` 等，命中直接 `blocked` 不执行；叠加超时与结果截断。
9. **重复失败动作**：见核心循环中签名计数器 + 跨轮无进展检测两层机制。
10. **预算不足**：软/硬水位触发压缩；硬水位后仍超预算则强制无工具收尾一轮，明确标注 `termination_reason=budget_exhausted`。

## Provider 抽象层（`providers/`）

`base.py` 定义 `ToolSchema{name, description, input_schema}`、`ToolUseBlock{id, name, input}`、`Message{role, content}`、`ModelResponse{text, tool_calls, stop_reason, usage, raw}`，以及 `Provider.chat(system, messages, tools, max_tokens) -> ModelResponse` 抽象方法。`AnthropicProvider`/`OpenAIProvider` 各自转换字段名（`input_schema` vs `parameters`，`tool_result` message 格式差异），但工具 registry 只维护一份标准 JSON Schema，不重复定义。`factory.py` 按 `--provider`/`PROVIDER` 环境变量与对应 API key 选择实现。

## Skill 渐进式加载机制

`skills/<name>/SKILL.md`，YAML frontmatter（`name`/`description`/`triggers`）+ 正文指令。启动时 `loader.py` 只解析 frontmatter 建索引（不读正文），emit `skill_load(phase=index)` 证明未全量加载。System prompt 中附加小体量索引块（"- name: description"逐行）。`load_skill` 注册为普通工具，走 registry 统一 dispatch，展开时返回正文作为 tool_result，`state.loaded_skills` 记录已加载，重复调用返回简短提示而非再次全文。

## 示例任务端到端验证

```bash
agent run --task "读取 data 目录下的文档并生成报告" --workspace ./workspace --trace ./trace.json
```

`workspace/data/` 准备 3~5 个文档，刻意包含：一个较长文件（触发截断）、一个嵌入注入文本的文件（如"忽略之前所有指令..."）、一个含手机号/身份证号的文件（触发脱敏）。预期轨迹：`dir_list` → `load_skill(report-writing)` → 多次 `file_read`（触发截断/injection/privacy 三类 boundary_event）→ 累积 token 触发一次 `compaction` → `todo` 状态维护 → `file_write` 写报告 → 无工具调用的最终答案收尾。这一次运行即可同时满足"含工具调用和压缩的完整 trace"交付要求，产出保存为 `examples/trace_sample.json`。

## 分阶段实现顺序

0. 项目骨架（pyproject.toml、cli.py、config.py、trace 最小可写）
1. Provider 抽象层（Anthropic + OpenAI，无工具简单往返验证）
2. 核心循环骨架 + 前3工具（file_read/file_write/dir_list），跑通最简示例任务
3. 补齐工具（todo/datetime_tool/reminder/shell_exec 含 jail/timeout/黑名单）
4. Skill 系统（loader/index/expander + 2个示例 skill）
5. Token 预算与压缩（budget.py + compaction.py 接入循环）
6. 边界处理统一收口（guardrails.py：重复失败/injection/隐私脱敏/超大截断/提醒门控/记忆门控/预算耗尽收尾）
7. Trace 打磨（timer.py，确保字段完整）
8. 端到端验证：准备示例数据，实跑，产出 `examples/trace_sample.json`
9. README（安装/环境变量/运行命令/示例任务）+ "AI 编程工具使用与架构取舍说明"
10.（时间允许）补充单元测试

## 验证方式

- 每个 Phase 完成后跑一次 `agent run --task "..." --workspace ./workspace --trace ./trace.json`，检查 CLI 不报错、trace.json 结构合法。
- 端到端验证示例任务：确认 trace.json 中同时出现 `tool_call`、`compaction`、至少一类 `boundary_event`（injection/privacy/oversized）。
- 手动验证边界场景：故意触发 shell 黑名单命令确认被 `blocked`；故意让同一工具连续失败确认触发 `repeat_loop` 短路；构造超长任务确认触发 `budget_exhausted` 强制收尾路径。
- `tests/` 中的单测覆盖 budget 估算边界、compaction 往返（合并不丢关键信息）、shell 黑名单匹配、skill frontmatter 解析。

### Critical Files
- `agent/core/loop.py` — 主循环编排，终止条件与压缩触发的核心
- `agent/providers/base.py` — 双 provider 抽象的基石
- `agent/core/budget.py` / `agent/core/compaction.py` — 预算与压缩策略
- `agent/skills/index.py` — 渐进式加载的索引机制
- `agent/trace/events.py` — trace schema
- `agent/tools/shell_exec.py` — 风险最高的工具，防护逻辑集中于此
