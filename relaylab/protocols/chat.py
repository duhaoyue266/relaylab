"""OpenAI Chat Completions 协议适配。

终态：
  stop / length / content_filter / tool_calls / function_call / null(流式无 finish)
用量：prompt_tokens / completion_tokens / total_tokens；
      缓存与推理明细不重复相加；额外同义字段冲突单列。
"""
from __future__ import annotations

import json
from typing import Any

from .common import parse_sse_stream, strip_fences


def build_request(model: str, messages: list[dict], *, stream: bool = False,
                  temperature: float | None = None, top_p: float | None = None,
                  max_tokens: int | None = None, tools: list[dict] | None = None,
                  response_format: dict | None = None,
                  stream_options: dict | None = None) -> dict:
    body: dict[str, Any] = {"model": model, "messages": messages}
    if stream:
        body["stream"] = True
        body["stream_options"] = stream_options or {"include_usage": True}
    if temperature is not None:
        body["temperature"] = temperature
    if top_p is not None:
        body["top_p"] = top_p
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if tools:
        body["tools"] = tools
    if response_format:
        body["response_format"] = response_format
    return body


def normalize_usage(raw: dict | None) -> dict:
    """保留协议路径与是否缺失；缓存/推理明细单独字段。"""
    if not raw or not isinstance(raw, dict):
        return {"present": False, "path": "usage", "conflicts": []}
    conflicts = []
    pt = raw.get("prompt_tokens")
    ct = raw.get("completion_tokens")
    tt = raw.get("total_tokens")
    if raw.get("input_tokens") not in (None, 0) and pt is not None and raw.get("input_tokens") != pt:
        conflicts.append({
            "field": "input_tokens",
            "value": raw.get("input_tokens"),
            "primary": pt,
            "note": "额外同义字段与 prompt_tokens 冲突",
        })
    cached = None
    reasoning = None
    if isinstance(raw.get("prompt_tokens_details"), dict):
        cached = raw["prompt_tokens_details"].get("cached_tokens")
    if isinstance(raw.get("completion_tokens_details"), dict):
        reasoning = raw["completion_tokens_details"].get("reasoning_tokens")
    out = {
        "present": True,
        "path": "usage.prompt_tokens / usage.completion_tokens / usage.total_tokens",
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": tt,
        "cached_tokens": cached,
        "reasoning_tokens": reasoning,
        "input_tokens_extra": raw.get("input_tokens"),
        "output_tokens_extra": raw.get("output_tokens"),
        "conflicts": conflicts,
    }
    return out


def parse_response(status: int, body: dict | None, raw_text: str | None = None) -> dict:
    """解析非流式响应。"""
    out = {
        "protocol": "chat",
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
        return out
    choices = body.get("choices") or []
    if choices:
        ch = choices[0] or {}
        out["finish_reason"] = ch.get("finish_reason")
        msg = ch.get("message") or {}
        out["content"] = msg.get("content")
        out["tool_calls"] = msg.get("tool_calls")
        out["terminal_state"] = ch.get("finish_reason") or "no_finish_reason"
    out["usage"] = normalize_usage(body.get("usage"))
    out["model_returned"] = body.get("model")
    out["id"] = body.get("id")
    return out


def parse_stream(chunks: list[str]) -> dict:
    """流式解析，重建文本/工具参数，判定终态。
    终态判定依据 Chat 协议自身：finish_reason 存在 + （无 [DONE] 亦可，但必须结束）
    """
    events = parse_sse_stream(chunks)
    content_parts: list[str] = []
    tool_calls: dict[int, dict] = {}
    finish_reason = None
    usage = None
    role_seen = False
    first_event = None
    first_content = None
    done_seen = False
    error = None
    idx = 0
    for ev in events:
        idx += 1
        data = ev["data"].strip()
        if first_event is None:
            first_event = idx
        if data == "[DONE]":
            done_seen = True
            break
        try:
            obj = json.loads(data)
        except Exception:
            continue
        if obj.get("error"):
            error = str(obj["error"])[:200]
            continue
        if isinstance(obj.get("usage"), dict):
            usage = normalize_usage(obj["usage"])
        for ch in (obj.get("choices") or []):
            delta = ch.get("delta") or {}
            if delta.get("role"):
                role_seen = True
            c = delta.get("content")
            if isinstance(c, str) and c:
                if first_content is None:
                    first_content = idx
                content_parts.append(c)
            for tc in (delta.get("tool_calls") or []):
                tid = tc.get("index", 0)
                cur = tool_calls.setdefault(tid, {"id": None, "name": None, "arguments": ""})
                if tc.get("id"):
                    cur["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    cur["name"] = fn["name"]
                if fn.get("arguments"):
                    cur["arguments"] += fn["arguments"]
            if ch.get("finish_reason"):
                finish_reason = ch["finish_reason"]
    if error:
        terminal = "stream_error"
    elif finish_reason:
        terminal = finish_reason
    elif done_seen:
        terminal = "done_no_finish"
    else:
        terminal = "truncated"
    return {
        "protocol": "chat",
        "terminal_state": terminal,
        "finish_reason": finish_reason,
        "content": "".join(content_parts) if content_parts else None,
        "tool_calls": [v for _, v in sorted(tool_calls.items())] or None,
        "usage": usage,
        "role_seen": role_seen,
        "first_event_index": first_event,
        "first_content_index": first_content,
        "done_seen": done_seen,
        "event_count": idx,
        "error": error,
    }
