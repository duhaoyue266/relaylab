"""协议注册表。"""
from __future__ import annotations

from . import chat, gemini, messages, responses

ADAPTERS = {
    "chat": chat,
    "gemini": gemini,
    "responses": responses,
    "messages": messages,
}

# 各协议“完整结束”的终态集合
COMPLETE_TERMINALS = {
    "chat": {"stop", "length", "content_filter", "tool_calls", "function_call"},
    "gemini": {"STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "BLOCKLIST",
               "PROHIBITED_CONTENT", "OTHER", "SPII", "MALFORMED_FUNCTION_CALL",
               "UNEXPECTED_TOOL_CALL"},
    "responses": {"completed", "incomplete"},
    "messages": {"end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn"},
}

# “内容受限”终态（报告受限结果，不把截断当完整回答）
RESTRICTED_TERMINALS = {
    "chat": {"content_filter"},
    "gemini": {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"},
    "responses": {"incomplete"},
    "messages": {"refusal"},
}


def is_complete(protocol: str, terminal: str | None) -> bool:
    if not terminal:
        return False
    return terminal in COMPLETE_TERMINALS.get(protocol, set())


def is_restricted(protocol: str, terminal: str | None) -> bool:
    return bool(terminal) and terminal in RESTRICTED_TERMINALS.get(protocol, set())
