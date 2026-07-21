from __future__ import annotations

import sys
from pathlib import Path

import pytest

from agent.config import Config
from agent.core.state import AgentState
from agent.tools.base import ToolContext
from agent.tools.shell_exec import ShellExecTool


def _make_ctx(tmp_path: Path, shell_timeout_s: int = 5) -> ToolContext:
    config = Config(
        provider="anthropic",
        model="m",
        workspace=tmp_path,
        trace_path=tmp_path / "trace.json",
        skills_dir=tmp_path / "skills",
        task="t",
        shell_timeout_s=shell_timeout_s,
    )
    return ToolContext(workspace=tmp_path, config=config, state=AgentState(task="t"))


def test_shell_exec_blocks_blacklisted_command(tmp_path):
    tool = ShellExecTool()
    ctx = _make_ctx(tmp_path)
    result = tool.run({"command": "rm -rf /"}, ctx)

    assert result.status == "blocked"
    assert result.extra is not None
    categories = [e["category"] for e in result.extra["boundary_events"]]
    assert "risky_shell" in categories


def test_shell_exec_runs_allowed_command(tmp_path):
    tool = ShellExecTool()
    ctx = _make_ctx(tmp_path)
    result = tool.run({"command": f'"{sys.executable}" -c "print(1+1)"'}, ctx)

    assert result.status == "ok"
    assert "2" in result.content


def test_shell_exec_times_out_long_running_command(tmp_path):
    tool = ShellExecTool()
    ctx = _make_ctx(tmp_path, shell_timeout_s=1)
    result = tool.run({"command": f'"{sys.executable}" -c "import time; time.sleep(5)"'}, ctx)

    assert result.status == "timeout"
    assert result.extra is not None
    categories = [e["category"] for e in result.extra["boundary_events"]]
    assert "tool_timeout" in categories
