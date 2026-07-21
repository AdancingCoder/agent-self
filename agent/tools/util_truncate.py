from __future__ import annotations

import hashlib
from pathlib import Path

HEAD_CHARS = 4000
TAIL_CHARS = 2000


def truncate_if_needed(content: str, cache_dir: Path, max_chars: int) -> tuple[str, bool]:
    """若 content 超过 max_chars，截断展示内容并把完整内容写入 cache_dir 供后续按需读取。

    返回 (展示内容, 是否发生截断)。
    """
    if len(content) <= max_chars:
        return content, False

    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()[:16]
    cache_path = cache_dir / f"{digest}.txt"
    cache_path.write_text(content, encoding="utf-8")

    head = content[:HEAD_CHARS]
    tail = content[-TAIL_CHARS:] if len(content) > HEAD_CHARS + TAIL_CHARS else ""
    notice = (
        f"\n...[已截断，原始长度 {len(content)} 字符，完整内容已缓存到 {cache_path}，"
        f"可用 file_read 对该缓存文件按 offset/limit 继续读取]...\n"
    )
    return head + notice + tail, True
