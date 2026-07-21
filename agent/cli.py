from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent.config import Config

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5",
    "openai": "gpt-5",
}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run the agent on a single task")
    run.add_argument("--task", required=True, help="任务描述")
    run.add_argument("--workspace", default="./workspace", help="Agent 可读写的沙箱目录")
    run.add_argument("--trace", default="./trace.json", help="trace 输出路径")
    run.add_argument("--skills-dir", default="./skills", help="skill 目录")
    run.add_argument("--provider", default=None, choices=["anthropic", "openai"])
    run.add_argument("--model", default=None)
    run.add_argument("--base-url", default=None, help="自定义 OpenAI 兼容端点（如阿里云百炼 DashScope）")
    run.add_argument("--max-turns", type=int, default=20)
    run.add_argument("--token-budget", type=int, default=100_000)
    run.add_argument("--soft-watermark", type=float, default=0.7)
    run.add_argument("--hard-watermark", type=float, default=0.9)
    run.add_argument("--shell-timeout", type=int, default=15)
    run.add_argument("--allow-memory-write", action="store_true")
    run.add_argument("--auto-confirm-reminders", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass  # 部分终端/重定向场景不支持 reconfigure，忽略即可

    load_dotenv()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        provider = args.provider or os.environ.get("PROVIDER", "anthropic")
        model = args.model or os.environ.get("MODEL") or DEFAULT_MODELS.get(provider, "")
        base_url = args.base_url or os.environ.get("OPENAI_BASE_URL") or os.environ.get("BASE_URL")

        workspace = Path(args.workspace).resolve()
        workspace.mkdir(parents=True, exist_ok=True)

        config = Config(
            provider=provider,
            model=model,
            base_url=base_url,
            workspace=workspace,
            trace_path=Path(args.trace).resolve(),
            skills_dir=Path(args.skills_dir).resolve(),
            task=args.task,
            max_turns=args.max_turns,
            token_budget=args.token_budget,
            soft_watermark=args.soft_watermark,
            hard_watermark=args.hard_watermark,
            shell_timeout_s=args.shell_timeout,
            allow_memory_write=args.allow_memory_write,
            auto_confirm_reminders=args.auto_confirm_reminders,
        )

        from agent.core.loop import run_agent

        try:
            final_answer = run_agent(config)
        except Exception as exc:  # noqa: BLE001 - CLI 顶层需要把任何异常转成友好退出
            print(f"[agent] 运行失败: {exc}", file=sys.stderr)
            sys.exit(1)

        print(final_answer)


if __name__ == "__main__":
    main()
