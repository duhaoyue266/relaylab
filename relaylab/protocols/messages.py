"""Anthropic Messages 协议适配（保留扩展位，第二阶段协议）。

- 请求：POST /v1/messages
- 流事件：message_start / content_block_start / content_block_delta /
          message_delta / message_stop / error / ping
- 用量：input_tokens（已含 cache_creation_input_tokens 与 cache_read_input_tokens）
        全部输入 = 普通输入 + 缓存写入 + 缓存读取
"""
from __future__ import annotations

import json
from typing import Any

from .common import parse_sse_stream


def build_request(model: str, messages: list[dict], *, system: str | None = None,
                  max_tokens: int = 1024, stream: bool = False,
                  temperature: float | None = None,
                  tools: list[dict] | None = None) -> dict:
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if system:
        body["system"] = system
    if stream:
        body["stream"] = True
    if temperature is not None:
        body["temperature"] = temperature
    if tools:
        body["tools"] = tools
    return body


def normalize_usage(raw: dict | None) -> dict:
    if not isinstance(raw, dict):
        return {"present": False, "path": "usage", "conflicts": []}
    inp = raw.get("input_tokens")
    cache_write = raw.get("cache_creation_input_tokens")
    cache_read = raw.get("cache_read_input_tokens")
    out_tokens = raw.get("output_tokens")
    total_input = None
    if inp is not None:
        total_input = (inp or 0) + (cache_write or 0) + (cache_read or 0)
    conflicts = []
    if raw.get("prompt_tokens") not in (None, 0) and inp is not None \
            and raw.get("prompt_tokens") != inp:
        conflicts.append({
            "field": "prompt_tokens",
            "value": raw.get("prompt_tokens"),
            "primary": inp,
            "note": "Chat 字段与 Messages 字段冲突",
        })
    return {
        "present": True,
        "path": "usage.input_tokens / cache_creation_input_tokens / cache_read_input_tokens / output_tokens",
        "prompt_tokens": total_input,
        "completion_tokens": out_tokens,
        "total_tokens": (total_input or 0) + (out_tokens or 0) if inp is not None else None,
        "cached_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "reasoning_tokens": None,
        "input_tokens_extra": inp,
        "output_tokens_extra": None,
        "conflicts": conflicts,
    }


def parse_response(status: int, body: dict | None, raw_text: str | None = None) -> dict:
    out = {
        "protocol": "messages",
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
    if body.get("type") == "error" or body.get("error"):
        e = body.get("error") or {}
        out["error"] = (e.get("message") if isinstance(e, dict) else str(e))[:200]
        out["terminal_state"] = "error"
        return out
    blocks = body.get("content") or []
    texts = []
    calls = []
    for b in blocks:
        if b.get("type") == "text":
            texts.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            calls.append(b)
    out["content"] = "".join(texts) or None
    out["tool_calls"] = calls or None
    out["terminal_state"] = body.get("stop_reason") or "no_stop_reason"
    out["finish_reason"] = body.get("stop_reason")
    out["usage"] = normalize_usage(body.get("usage"))
    out["model_returned"] = body.get("model")
    out["id"] = body.get("id")
    return out


def parse_stream(chunks: list[str]) -> dict:
    events = parse_sse_stream(chunks)
    texts: list[str] = []
    tool_calls: dict[int, dict] = {}
    stop_reason = None
    usage_raw: dict | None = None
    error = None
    first_event = None
    first_content = None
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
        et = obj.get("type") or ev.get("event") or ""
        if et == "message_start":
            msg = obj.get("message") or {}
            if isinstance(msg.get("usage"), dict):
                usage_raw = dict(msg["usage"])
        elif et == "content_block_start":
            cb = obj.get("content_block") or {}
            if cb.get("type") == "tool_use":
                tool_calls[obj.get("index", 0)] = {
                    "id": cb.get("id"), "name": cb.get("name"), "input": cb.get("input"),
                }
        elif et == "content_block_delta":
            d = obj.get("delta") or {}
            if d.get("type") == "text_delta":
                if first_content is None:
                    first_content = idx
                texts.append(d.get("text", ""))
            elif d.get("type") == "input_json_delta":
                ti = obj.get("index", 0)
                if ti in tool_calls:
                    tool_calls[ti]["partial"] = tool_calls[ti].get("partial", "") + d.get("partial_json", "")
        elif et == "message_delta":
            d = obj.get("delta") or {}
            if d.get("stop_reason"):
                stop_reason = d["stop_reason"]
            if isinstance(obj.get("usage"), dict):
                usage_raw = {**(usage_raw or {}), **obj["usage"]}
        elif et == "error":
            error = str(obj.get("error"))[:200]
    kinds = [e.get('event') or json.loads(e['data']).get('type') for e in events if e['data'].strip()!='[DONE]']
    if not kinds or kinds[0]!='message_start' or kinds[-1]!='message_stop' or 'message_delta' not in kinds or kinds.count('content_block_start')!=kinds.count('content_block_stop'):
        stop_reason=None
    terminal = "stream_error" if error else (stop_reason or "truncated")
    return {
        "protocol": "messages",
        "terminal_state": terminal,
        "finish_reason": stop_reason,
        "content": "".join(texts) if texts else None,
        "tool_calls": [v for _, v in sorted(tool_calls.items())] or None,
        "usage": normalize_usage(usage_raw),
        "first_event_index": first_event,
        "first_content_index": first_content,
        "event_count": idx,
        "error": error,
    }
