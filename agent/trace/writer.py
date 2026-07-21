from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from agent.trace.events import EventType, TraceEvent, now_iso


class TraceWriter:
    """收集一次 run 中的所有结构化事件，最终导出为单个 trace JSON 文件。"""

    def __init__(self, task: str, provider: str, model: str, config_snapshot: dict[str, Any]) -> None:
        self.run_id = uuid.uuid4().hex
        self.task = task
        self.provider = provider
        self.model = model
        self.config_snapshot = config_snapshot
        self.started_at = now_iso()
        self.ended_at: str | None = None
        self.events: list[TraceEvent] = []
        self.final_answer: str | None = None
        self.termination_reason: str | None = None

    def emit(
        self,
        type: EventType,
        turn: int,
        payload: dict[str, Any],
        duration_ms: float | None = None,
    ) -> TraceEvent:
        event = TraceEvent(type=type, run_id=self.run_id, turn=turn, payload=payload, duration_ms=duration_ms)
        self.events.append(event)
        return event

    def finalize(self, final_answer: str | None, termination_reason: str | None) -> None:
        self.ended_at = now_iso()
        self.final_answer = final_answer
        self.termination_reason = termination_reason

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task": self.task,
            "provider": self.provider,
            "model": self.model,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "config_snapshot": self.config_snapshot,
            "events": [e.to_dict() for e in self.events],
            "final_answer": self.final_answer,
            "termination_reason": self.termination_reason,
        }

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
