"""Small shared helpers."""

from __future__ import annotations


def cap(text: str, limit: int) -> str:
    """Truncate *text* to roughly *limit* characters, keeping head and tail."""
    if text is None:
        return ""
    text = str(text)
    if len(text) <= limit:
        return text
    head_len = max(1, limit * 2 // 3)
    tail_len = max(1, limit - head_len)
    omitted = len(text) - head_len - tail_len
    return (
        text[:head_len]
        + f"\n… [{omitted} characters truncated] …\n"
        + text[-tail_len:]
    )
