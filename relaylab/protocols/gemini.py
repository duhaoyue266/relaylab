"""Gemini GenerateContent 原生协议适配。

- 请求：POST /v1beta/models/{model}:generateContent 或 :streamGenerateContent?alt=sse
- 终态：finishReason STOP / MAX_TOKENS / SAFETY / RECITATION / BLOCKLIST / PROHIBITED_CONTENT / OTHER
  （不强制 Gemini 使用 Chat 的尾标）
- 用量：usageMetadata.promptTokenCount 已含 cachedContentTokenCount；
        totalTokenCount 兼顾 candidates / toolUsePrompt / thoughtsTokenCount
"""
from __future__ import annotations

import json
from typing import Any

from .common import parse_sse_stream


def build_request_contents(messages: list[dict]) -> tuple[list[dict], str | None]:
    """OpenAI 风格 messages -> Gemini contents + systemInstruction。"""
    contents: list[dict] = []
    system: str | None = None
    for m in messages:
        role = m.get("role")
        content = m.get("content")
        if role == "system":
            system = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
            continue
        if isinstance(content, list):
            parts = []
            for part in content:
                if part.get("type") == "text":
                    parts.append({"text": part.get("text", "")})
            contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})
        else:
            contents.append({
                "role": "model" if role == "assistant" else "user",
                "parts": [{"text": content or ""}],
            })
    return contents, system


def build_request(model: str, messages: list[dict], *, stream: bool = False,
                  generation_config: dict | None = None,
                  tools: list[dict] | None = None,
                  system_instruction: str | None = None) -> dict:
    contents, sys_text = build_request_contents(messages)
    body: dict[str, Any] = {"contents": contents}
    if system_instruction or sys_text:
        body["systemInstruction"] = {"parts": [{"text": system_instruction or sys_text}]}
    if generation_config:
        body["generationConfig"] = generation_config
    if tools:
        body["tools"] = tools
    return body


def normalize_usage(meta: dict | None) -> dict:
    if not isinstance(meta, dict):
        return {"present": False, "path": "usageMetadata", "conflicts": []}
    prompt = meta.get("promptTokenCount")
    cached = meta.get("cachedContentTokenCount")
    candidates = meta.get("candidatesTokenCount")
    thoughts = meta.get("thoughtsTokenCount")
    tool_use = meta.get("toolUsePromptTokenCount")
    total = meta.get("totalTokenCount")
    conflicts = []
    if prompt is not None and cached is not None and cached > prompt:
        conflicts.append({
            "field": "cachedContentTokenCount",
            "value": cached,
            "primary": prompt,
            "note": "缓存量大于输入量",
        })
    return {
        "present": True,
        "path": "usageMetadata.promptTokenCount / candidatesTokenCount / totalTokenCount",
        "prompt_tokens": prompt,
        "cached_tokens": cached,
        "completion_tokens": candidates,
        "thoughts_tokens": thoughts,
        "tool_use_prompt_tokens": tool_use,
        "total_tokens": total,
        "input_tokens_extra": None,
        "output_tokens_extra": None,
        "conflicts": conflicts,
    }


def parse_response(status: int, body: dict | None, raw_text: str | None = None) -> dict:
    out = {
        "protocol": "gemini",
        "http_status": status,
        "terminal_state": None,
        "finish_reason": None,
        "content": None,
        "tool_calls": None,
        "usage": None,
        "error": None,
    }
    if not isinstance(body, dict):
        out["error"] = "响应非 JSON"
        return out
    if body.get("error"):
        e = body["error"]
        out["error"] = e.get("message") if isinstance(e, dict) else str(e)[:200]
        out["terminal_state"] = "error"
        return out
    cands = body.get("candidates") or []
    if cands:
        c = cands[0] or {}
        out["finish_reason"] = c.get("finishReason")
        parts = ((c.get("content") or {}).get("parts") or [])
        texts = []
        calls = []
        for p in parts:
            if not p.get("thought") and "text" in p:
                texts.append(p["text"])
            if "functionCall" in p:
                calls.append(p["functionCall"])
        out["content"] = "".join(texts) or None
        out["tool_calls"] = calls or None
        out["terminal_state"] = c.get("finishReason") or "no_finish_reason"
    else:
        # promptFeedback.blockReason 等
        fb = body.get("promptFeedback") or {}
        if fb.get("blockReason"):
            out["terminal_state"] = "BLOCKED:" + str(fb.get("blockReason"))
            out["finish_reason"] = fb.get("blockReason")
        else:
            out["terminal_state"] = "no_candidates"
    out["usage"] = normalize_usage(body.get("usageMetadata"))
    out["model_returned"] = body.get("modelVersion")
    out["id"] = body.get("responseId")
    return out


def parse_stream(chunks: list[str]) -> dict:
    """SSE 流式（alt=sse）。每个 event 是一条 GenerateContentResponse JSON。"""
    events = parse_sse_stream(chunks)
    texts: list[str] = []
    calls: list = []
    finish_reason = None
    usage = None
    first_event = None
    first_content = None
    error = None
    idx = 0
    for ev in events:
        idx += 1
        data = ev["data"].strip()
        if not data:
            continue
        if first_event is None:
            first_event = idx
        try:
            obj = json.loads(data)
        except Exception:
            continue
        if obj.get("error"):
            error = str(obj["error"])[:200]
            continue
        if isinstance(obj.get("usageMetadata"), dict):
            usage = normalize_usage(obj["usageMetadata"])
        for c in (obj.get("candidates") or []):
            parts = ((c.get("content") or {}).get("parts") or [])
            for p in parts:
                if not p.get("thought") and "text" in p and p["text"]:
                    if first_content is None:
                        first_content = idx
                    texts.append(p["text"])
                if "functionCall" in p:
                    calls.append(p["functionCall"])
            if c.get("finishReason"):
                finish_reason = c["finishReason"]
        fb = obj.get("promptFeedback") or {}
        if fb.get("blockReason"):
            finish_reason = fb["blockReason"]
    if error:
        terminal = "stream_error"
    elif finish_reason:
        terminal = finish_reason
    else:
        terminal = "truncated"
    return {
        "protocol": "gemini",
        "terminal_state": terminal,
        "finish_reason": finish_reason,
        "content": "".join(texts) if texts else None,
        "tool_calls": calls or None,
        "usage": usage,
        "first_event_index": first_event,
        "first_content_index": first_content,
        "event_count": idx,
        "error": error,
    }
