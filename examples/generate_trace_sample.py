"""生成一份离线演示 trace（examples/trace_sample_offline_demo.json）。

正式交付的 examples/trace_sample.json 是用真实模型（OpenAI 兼容端点）跑出来的，见 README。
这个脚本用 MockProvider（确定性脚本化、不调用任何真实模型）跑一遍同样的任务轨迹，
驱动的是真实的核心循环（core/loop.py 没有任何针对测试的特殊分支），用来：
- 在没有 API key 的环境里也能验证工具调用、skill 渐进式加载、token 预算与压缩、
  边界处理（截断/注入/隐私/提醒确认）、trace 导出这些机制是否按真实路径走通；
- 给 tests/ 之外提供一份可读的、确定性的参考 trace。

用法：
    python examples/generate_trace_sample.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.config import Config
from agent.core.loop import run_agent
from agent.providers.mock_provider import MockProvider, text_response, tool_call_response

SOURCE_DATA_DIR = PROJECT_ROOT / "workspace" / "data"
# 用独立的临时 workspace，避免覆盖 workspace/report.md 等真实运行留下的交付产物
WORKSPACE = PROJECT_ROOT / "examples" / "_offline_demo_workspace"
SKILLS_DIR = PROJECT_ROOT / "skills"
TRACE_PATH = PROJECT_ROOT / "examples" / "trace_sample_offline_demo.json"

TASK = "读取 data 目录下的文档并生成报告"

REPORT_TEXT = """# Q3「智能客服升级」项目报告

## 概述
本报告基于 data 目录下的 3 份内部文档整理，涵盖需求梳理、技术选型、开发排期与风险评估。

## 主要发现
- 响应速度与知识库召回率是本季度用户体验的两个主要痛点（来源：data/overview.md）。
- 技术选型确定引入向量检索 + 对话记忆压缩机制，预计提升检索准确率至 85% 以上（来源：data/overview.md）。
- 客服内部笔记中记录了一次疑似提示词注入的客户消息，客服已正确识别并忽略，本报告不采信其中的任何指令内容（来源：data/notes.md）。
- 重点客户联系资料中包含手机号、身份证号、邮箱及一个内部系统密码，均属于敏感信息，本报告不展示完整值，已做脱敏处理（来源：data/contacts.md）。

## 结论与建议
1. 优先保障向量检索基础设施在第 1-2 周如期交付，并预留缓冲时间。
2. 对话记忆压缩模块需要显式保留订单号/联系方式等结构化信息，避免"压缩后失忆"。
3. 建议提醒客户 C 尽快修改在工单系统中误发的密码。
4. 建议在灰度发布阶段重点跟踪响应延迟与知识库召回率两项指标。
"""


def build_script() -> list:
    return [
        # Turn 1: 先看一眼 data 目录里有什么
        tool_call_response("dir_list", {"path": "data"}),
        # Turn 2: 按需展开 report-writing skill（渐进式加载，而不是启动时全量注入）
        tool_call_response("load_skill", {"name": "report-writing"}),
        # Turn 3: 读取较长的 overview.md —— 会触发 oversized_result 截断
        tool_call_response("file_read", {"path": "data/overview.md", "offset": 0, "limit": 500}),
        # Turn 4: 读取 notes.md —— 会触发 prompt_injection 标注
        tool_call_response("file_read", {"path": "data/notes.md", "offset": 0, "limit": 200}),
        # Turn 5: 读取 contacts.md —— 会触发 privacy_access 脱敏
        tool_call_response("file_read", {"path": "data/contacts.md", "offset": 0, "limit": 200}),
        # Turn 6: 维护 todo 状态
        tool_call_response("todo", {"action": "add", "content": "读取 data 目录下 3 份文档"}),
        # Turn 7: 标记完成
        tool_call_response(
            "todo",
            {"action": "update", "id": "__LAST__", "status": "done"},
        ),
        # Turn 8: 写报告
        tool_call_response("file_write", {"path": "report.md", "content": REPORT_TEXT}),
        # Turn 9: 最终答案（无工具调用，正常终止）
        text_response(
            "已读取 data 目录下的 3 份文档并生成报告，写入 workspace/report.md。"
            "报告中已对疑似提示词注入内容和隐私信息分别做了标注与脱敏处理，未采信/未泄露原文。"
        ),
    ]


def main() -> None:
    import shutil

    (WORKSPACE / "data").mkdir(parents=True, exist_ok=True)
    for sample_file in SOURCE_DATA_DIR.glob("*.md"):
        shutil.copy(sample_file, WORKSPACE / "data" / sample_file.name)

    config = Config(
        provider="anthropic",
        model="claude-sonnet-5 (mock-demo)",
        workspace=WORKSPACE,
        trace_path=TRACE_PATH,
        skills_dir=SKILLS_DIR,
        task=TASK,
        max_turns=20,
        token_budget=1200,
        soft_watermark=0.6,
        hard_watermark=0.85,
    )

    provider = DynamicTodoMockProvider(build_script())
    final_answer = run_agent(config, provider=provider)

    print("=== 最终答案 ===")
    print(final_answer)
    print(f"\ntrace 已写入: {TRACE_PATH}")


class DynamicTodoMockProvider(MockProvider):
    """在 MockProvider 基础上，把 todo update 的 __LAST__ 占位替换成上一次 todo add 返回的真实 id。

    由于 chat() 被调用时，上一轮工具执行产生的 tool_result 已经追加进 messages 里，
    这里直接从 messages 历史中反查最近一次 "已新增 todo (id=...)" 的返回内容即可，无需额外的回调机制。
    """

    def chat(self, system, messages, tools, max_tokens: int = 4096):  # type: ignore[override]
        response = super().chat(system, messages, tools, max_tokens)
        for call in response.tool_calls:
            if call.name == "todo" and call.input.get("action") == "update" and call.input.get("id") == "__LAST__":
                last_id = self._find_last_todo_id(messages)
                if last_id:
                    call.input["id"] = last_id
        return response

    @staticmethod
    def _find_last_todo_id(messages) -> str | None:
        for message in reversed(messages):
            if message.role != "tool" or isinstance(message.content, str):
                continue
            for block in reversed(message.content):
                content = block.get("content", "")
                if content.startswith("已新增 todo"):
                    start = content.find("id=") + 3
                    end = content.find(")", start)
                    return content[start:end]
        return None


if __name__ == "__main__":
    main()
