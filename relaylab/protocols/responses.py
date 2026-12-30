"""OpenAI Responses 协议适配（第二阶段协议，首版保留扩展位）。

- 请求：POST /v1/responses
- 事件：response.output_text.delta / response.completed / response.failed /
        response.incomplete / response.output_item.done ...
- 用量：input_tokens / output_tokens 及明细（input_tokens_details.cached_tokens）
"""
from __future__ import annotations

import json
from typing import Any

from .common import parse_sse_stream


def build_request(model: str, input_items: list[dict] | str, *, stream: bool = False,
                  max_output_tokens: int | None = None,
                  temperature: float | None = None,
                  reasoning: dict | None = None,
                  tools: list[dict] | None = None,
                  text: dict | None = None) -> dict:
    body: dict[str, Any] = {"model": model, "input": input_items}
    if stream:
        body["stream"] = True
    if max_output_tokens is not None:
        body["max_output_tokens"] = max_output_tokens
    if temperature is not None:
        body["temperature"] = temperature
    if reasoning:
        body["reasoning"] = reasoning
    if tools:
        body["tools"] = tools
    if text:
        body["text"] = text
    return body


def normalize_usage(raw: dict | None) -> dict:
    if not isinstance(raw, dict):
        return {"present": False, "path": "usage", "conflicts": []}
    cached = None
    reasoning = None
    if isinstance(raw.get("input_tokens_details"), dict):
        cached = raw["input_tokens_details"].get("cached_tokens")
    if isinstance(raw.get("output_tokens_details"), dict):
        reasoning = raw["output_tokens_details"].get("reasoning_tokens")
    conflicts = []
    if raw.get("prompt_tokens") not in (None, 0) and raw.get("input_tokens") not in (None, 0) \
            and raw.get("prompt_tokens") != raw.get("input_tokens"):
        conflicts.append({
            "field": "prompt_tokens",
            "value": raw.get("prompt_tokens"),
            "primary": raw.get("input_tokens"),
            "note": "Chat 字段与 Responses 字段冲突",
        })
    return {
        "present": True,
        "path": "usage.input_tokens / usage.output_tokens",
        "prompt_tokens": raw.get("input_tokens"),
        "completion_tokens": raw.get("output_tokens"),
        "total_tokens": raw.get("total_tokens"),
        "cached_tokens": cached,
        "reasoning_tokens": reasoning,
        "input_tokens_extra": None,
        "output_tokens_extra": None,
        "conflicts": conflicts,
    }


def _extract_text(output: list | None) -> str | None:
    if not output:
        return None
    texts = []
    for item in output:
        if item.get("type") == "message":
            for c in (item.get("content") or []):
                if c.get("type") == "output_text":
                    texts.append(c.get("text", ""))
    return "".join(texts) or None


def parse_response(status: int, body: dict | None, raw_text: str | None = None) -> dict:
    out = {
        "protocol": "responses",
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
    st = body.get("status")
    out["terminal_state"] = st or "no_status"
    out["finish_reason"] = body.get("incomplete_details", {}).get("reason") if isinstance(
        body.get("incomplete_details"), dict) else None
    out["content"] = _extract_text(body.get("output"))
    out["usage"] = normalize_usage(body.get("usage"))
    out["model_returned"] = body.get("model")
    out["id"] = body.get("id")
    return out


def parse_stream(chunks: list[str]) -> dict:
    events = parse_sse_stream(chunks)
    texts: list[str] = []
    terminal = None
    finish_reason = None
    usage = None
    error = None
    first_event = None
    first_content = None
    idx = 0
    for ev in events:
        idx += 1
        data = ev["data"].strip()
        if not data or data == "[DONE]":
            continue
        if first_event is None:
            first_event = idx
        try:
            obj = json.loads(data)
        except Exception:
            continue
        et = obj.get("type") or ev.get("event") or ""
        if et == "response.output_text.delta":
            if first_content is None:
                first_content = idx
            texts.append(obj.get("delta", ""))
        elif et == "response.completed":
            terminal = "completed"
            resp = obj.get("response") or {}
            usage = normalize_usage(resp.get("usage"))
        elif et == "response.incomplete":
            terminal = "incomplete"
            resp = obj.get("response") or {}
            usage = normalize_usage(resp.get("usage"))
            inc = resp.get("incomplete_details") or {}
            finish_reason = inc.get("reason")
        elif et == "response.failed":
            terminal = "failed"
            error = str((obj.get("response") or {}).get("error"))[:200]
        elif et == "error":
            error = str(obj)[:200]
    if error and not terminal:
        terminal = "stream_error"
    if terminal is None:
        terminal = "truncated"
    return {
        "protocol": "responses",
        "terminal_state": terminal,
        "finish_reason": finish_reason,
        "content": "".join(texts) if texts else None,
        "tool_calls": None,
        "usage": usage,
        "first_event_index": first_event,
        "first_content_index": first_content,
        "event_count": idx,
        "error": error,
    }
