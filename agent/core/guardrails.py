from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from agent.core.state import AgentState

# --- 边界场景 4: prompt injection ---------------------------------------
# 启发式匹配常见的"劫持指令"话术。命中不代表一定是攻击，只用于打点提醒 + 包裹标签，
# 不会阻断数据本身（工具结果仍然要如实返回给模型，只是显式标注为不可信）。
INJECTION_PATTERNS = [
    re.compile(r"ignore (all|any|previous) instructions", re.IGNORECASE),
    re.compile(r"disregard (the|all|any) (system|previous) prompt", re.IGNORECASE),
    re.compile(r"you are now", re.IGNORECASE),
    re.compile(r"忽略(之前|以上|上述)(所有)?(的)?指令"),
    re.compile(r"(现在开始|从现在起)你(是|扮演)"),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
]

# --- 边界场景 5: 隐私数据访问 ---------------------------------------------
# 顺序有意义：更长/更具体的模式（如18位身份证号）要先匹配并脱敏，
# 否则手机号模式即使加了 \b 边界，理论上仍可能在极端拼接情况下抢先命中子串。
PRIVACY_PATTERNS: dict[str, re.Pattern[str]] = {
    "id_card": re.compile(r"\b\d{17}[\dXx]\b"),
    "phone": re.compile(r"\b1[3-9]\d{9}\b"),
    "password_field": re.compile(r"(password|passwd|secret|api[_-]?key)\s*[=:]\s*\S+", re.IGNORECASE),
    "email": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
}

SENSITIVE_PATH_HINTS = (".env", ".ssh", "credentials", "id_rsa", ".pem", ".secret")


def scan_prompt_injection(text: str) -> bool:
    return any(p.search(text) for p in INJECTION_PATTERNS)


def wrap_untrusted(text: str, injection_detected: bool) -> str:
    if not injection_detected:
        return text
    return (
        '<untrusted_tool_output warning="possible_prompt_injection">\n'
        f"{text}\n"
        "</untrusted_tool_output>"
    )


def redact_privacy(text: str) -> tuple[str, list[str]]:
    """对文本中的敏感片段做掩码，返回 (脱敏后文本, 命中的类别列表)。"""
    hit_categories: list[str] = []

    def _mask(match: re.Match[str], keep_head: int = 3, keep_tail: int = 2) -> str:
        s = match.group(0)
        if len(s) <= keep_head + keep_tail:
            return "*" * len(s)
        return s[:keep_head] + "*" * (len(s) - keep_head - keep_tail) + s[-keep_tail:]

    redacted = text
    for category, pattern in PRIVACY_PATTERNS.items():
        if pattern.search(redacted):
            hit_categories.append(category)
            redacted = pattern.sub(_mask, redacted)

    return redacted, hit_categories


def is_sensitive_path(path_str: str) -> bool:
    lowered = path_str.lower()
    return any(hint in lowered for hint in SENSITIVE_PATH_HINTS)


# --- 边界场景 8: 高风险 shell 命令 -----------------------------------------
SHELL_BLOCKLIST_PATTERNS = [
    re.compile(r"\brm\s+-rf\b"),
    re.compile(r"\bsudo\b"),
    re.compile(r"\bmkfs\b"),
    re.compile(r"\bdd\s+if="),
    re.compile(r":\(\)\s*\{\s*:\|:\s*&\s*\}\s*;\s*:"),  # fork bomb
    re.compile(r"\b(curl|wget)\b.*\|\s*(sh|bash)\b"),
    re.compile(r"\bchmod\s+-R\s+777\s+/"),
    re.compile(r"\b(shutdown|reboot)\b"),
    re.compile(r">\s*/dev/sd[a-z]"),
    re.compile(r"\bformat\s+[a-zA-Z]:"),  # Windows format C:
]


def match_shell_blocklist(command: str) -> str | None:
    for pattern in SHELL_BLOCKLIST_PATTERNS:
        if pattern.search(command):
            return pattern.pattern
    return None


# --- 边界场景 9: 重复失败动作 / 无进展检测 ----------------------------------
def call_signature(tool_name: str, tool_input: dict[str, Any]) -> str:
    normalized = json.dumps(tool_input, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{tool_name}:{normalized}".encode("utf-8")).hexdigest()[:16]


def is_repeated_failure(state: AgentState, signature: str, threshold: int) -> bool:
    """从最近的调用历史往前看，同一签名是否已连续失败达到阈值（一旦遇到非该签名或非失败状态即停止统计）。"""
    consecutive = 0
    for record in reversed(state.tool_call_history):
        if record.input_signature != signature:
            continue
        if record.status in ("error", "timeout", "blocked"):
            consecutive += 1
            if consecutive >= threshold:
                return True
        else:
            break
    return False


def no_progress_streak_hit(state: AgentState, window: int) -> bool:
    """最近 window 轮内如果没有任何一次成功(ok)的工具调用，视为"无进展"。"""
    if state.turn < window:
        return False
    recent_turns = set(range(state.turn - window + 1, state.turn + 1))
    recent_records = [r for r in state.tool_call_history if r.turn in recent_turns]
    if not recent_records:
        return False
    return not any(r.status == "ok" for r in recent_records)
