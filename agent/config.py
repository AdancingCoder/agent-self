from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    provider: str
    model: str
    workspace: Path
    trace_path: Path
    skills_dir: Path
    task: str
    base_url: str | None = None
    max_turns: int = 20
    token_budget: int = 100_000
    soft_watermark: float = 0.7
    hard_watermark: float = 0.9
    shell_timeout_s: int = 15
    max_tool_result_chars: int = 8000
    max_dir_list_entries: int = 2000
    repeat_failure_threshold: int = 2
    no_progress_streak_limit: int = 3
    allow_memory_write: bool = False
    auto_confirm_reminders: bool = False

    def to_snapshot(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "max_turns": self.max_turns,
            "token_budget": self.token_budget,
            "soft_watermark": self.soft_watermark,
            "hard_watermark": self.hard_watermark,
            "shell_timeout_s": self.shell_timeout_s,
            "max_tool_result_chars": self.max_tool_result_chars,
            "repeat_failure_threshold": self.repeat_failure_threshold,
            "no_progress_streak_limit": self.no_progress_streak_limit,
            "allow_memory_write": self.allow_memory_write,
            "auto_confirm_reminders": self.auto_confirm_reminders,
        }
