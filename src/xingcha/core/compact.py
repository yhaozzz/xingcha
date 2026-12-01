"""Context compaction.

When the estimated token count approaches max_context_tokens, older turns are
summarized by the model and replaced with that summary, keeping the original
task and the most recent turns intact. Cuts always land on a plain user
message so tool_use / tool_result pairs are never split.
"""

from __future__ import annotations

import json
import re

from ..errors import LLMError


SUMMARY_SYSTEM = """\
You compress an agent conversation so it can continue after context truncation.
Produce a dense summary that preserves: the user's goal and constraints, key
decisions, files and paths touched, commands run and their important results,
open problems, and pending next steps. Write plain prose or bullets, without
commentary about the act of summarizing.
"""


_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def estimate_tokens(messages: list[dict]) -> int:
    try:
        data = json.dumps(messages, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        data = str(messages)
    # CJK text is roughly 1 token per character; Latin text ~3.5 chars/token.
    cjk = len(_CJK.findall(data))
    other = len(data) - cjk
    return int(cjk + other * 0.28) + 1


def maybe_compact(agent) -> bool:
    cfg = agent.config.agent
    estimated = estimate_tokens(agent.session.messages)
    if estimated < int(cfg.max_context_tokens * cfg.compact_ratio):
        return False
    agent.ui.info(f"context ≈ {estimated} tokens; compacting…")
    return compact_now(agent)


def compact_now(agent) -> bool:
    messages = agent.session.messages
    if len(messages) < 6:
        return False

    candidates = [
        i
        for i, message in enumerate(messages)
        if i >= 1
        and message.get("role") == "user"
        and isinstance(message.get("content"), str)
    ]
    if not candidates:
        return False
    preferred = [i for i in candidates if len(messages) - i >= 4]
    cut = (preferred or candidates)[-1]
    middle = messages[1:cut]
    if not middle:
        return False

    try:
        payload = json.dumps(middle, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        payload = str(middle)
    payload = payload[:300_000]

    try:
        summary = agent.llm.complete(
            SUMMARY_SYSTEM,
            [{"role": "user", "content": "Conversation to summarize:\n" + payload}],
            max_tokens=2000,
        ).strip()
    except LLMError as exc:
        agent.ui.warn(f"compaction failed: {exc}")
        return False
    if not summary:
        return False

    new_messages = (
        [messages[0]]
        + [{"role": "user", "content": "[Earlier conversation summary]\n" + summary}]
        + [{"role": "assistant", "content": "Understood — continuing from the summary above."}]
        + messages[cut:]
    )
    agent.session.replace_messages(new_messages, reason="compact", summary=summary)
    return True
