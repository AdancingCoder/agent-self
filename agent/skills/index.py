from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SkillIndexEntry:
    name: str
    description: str
    path: str
    triggers: list[str] = field(default_factory=list)
    tokens_est: int = 0


@dataclass
class SkillIndex:
    entries: list[SkillIndexEntry] = field(default_factory=list)

    def render_for_prompt(self) -> str:
        if not self.entries:
            return "(当前没有可用的 skill)"
        return "\n".join(f"- {e.name}: {e.description}" for e in self.entries)

    def get(self, name: str) -> SkillIndexEntry | None:
        for entry in self.entries:
            if entry.name == name:
                return entry
        return None

    def total_tokens_est(self) -> int:
        return sum(e.tokens_est for e in self.entries)
