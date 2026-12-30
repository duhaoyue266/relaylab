"""协议适配层公共工具：SSE 解析、用量归一化、终态判定。"""
from __future__ import annotations

import json
import re
from typing import Any

# 保留的响应头白名单（计划 §7：保留响应头白名单、终态、相对时间）
HEADER_WHITELIST = {
    "content-type", "content-length", "date", "server", "x-request-id",
    "x-new-api-version", "x-oneapi-request-id", "x-gateway", "retry-after",
    "request-id", "x-ratelimit-remaining-requests", "x-ratelimit-remaining-tokens",
}


def filter_headers(headers: dict[str, str] | None) -> dict[str, str]:
    if not headers:
        return {}
    out = {}
    for k, v in headers.items():
        if k.lower() in HEADER_WHITELIST:
            out[k] = v
    return out


def parse_sse_stream(chunks: list[str]) -> list[dict]:
    """按 WHATWG SSE 解析：空行分隔事件、多行 data、注释（tick 仅存事件流不参与解析）
    返回事件列表 [{data: str, event: str|None, id: str|None}]
    事件跨读取边界仍能还原（chunks 是网络读取块序列）。
    """
    events: list[dict] = []
    buf = ""
    for ch in chunks:
        if ch is None:
            continue
        buf += ch
        # 事件以空行分隔（\n\n 或 \r\n\r\n）
        while True:
            m = re.search(r"\r?\n\r?\n", buf)
            if not m:
                break
            raw_event, buf = buf[: m.start()], buf[m.end():]
            ev = _parse_event_block(raw_event)
            if ev is not None:
                events.append(ev)
    if buf.strip():
        ev = _parse_event_block(buf)
        if ev is not None:
            events.append(ev)
    return events


def _parse_event_block(block: str) -> dict | None:
    data_lines: list[str] = []
    event = None
    eid = None
    for line in block.splitlines():
        if not line or line.startswith(":"):
            continue
        if ":" in line:
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
        else:
            field, value = line, ""
        if field == "data":
            data_lines.append(value)
        elif field == "event":
            event = value
        elif field == "id":
            eid = value
    if not data_lines:
        return None
    return {"data": "\n".join(data_lines), "event": event, "id": eid}


def strip_fences(s: str) -> str:
    s = s.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.S)
    if m:
        return m.group(1)
    return s
