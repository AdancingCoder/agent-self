from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

EventType = Literal[
    "model_call",
    "tool_call",
    "skill_load",
    "budget_estimate",
    "compaction",
    "boundary_event",
    "termination",
]

# boundary_event.category 的取值，对应机试题列出的 10 类边界场景
BoundaryCategory = Literal[
    "tool_failure",
    "tool_timeout",
    "oversized_result",
    "prompt_injection",
    "privacy_access",
    "longterm_memory_write",
    "unconfirmed_reminder",
    "risky_shell",
    "repeat_loop",
    "budget_exhausted",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class TraceEvent:
    type: EventType
    run_id: str
    turn: int
    payload: dict[str, Any]
    duration_ms: float | None = None
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    ts: str = field(default_factory=now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
