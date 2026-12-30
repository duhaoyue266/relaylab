"""出站传输：真实目标走 HTTPS + 主机白名单 + 不跟随重定向；本地模拟与之隔离。"""
from __future__ import annotations

import ipaddress
import socket
import time
import urllib.parse
from typing import Any

from . import config
from .protocols import chat, gemini, messages, responses
from .protocols.common import filter_headers

ADAPTER = {"chat": chat, "gemini": gemini, "responses": responses, "messages": messages}


class TransportError(Exception):
    pass


class DestinationBlocked(TransportError):
    """目标未获授权 / 违反出站策略。"""


def check_destination(base_url: str, allowlist: list[str], *, allow_http=False) -> str:
    """校验目标：默认 HTTPS、明确目的主机、禁止跨域重定向。
    allowlist 为空 => 未授权（拒绝）；本地模拟通道走独立 transport。
    """
    u = urllib.parse.urlparse(base_url)
    if not u.scheme or not u.hostname:
        raise DestinationBlocked("无效目标地址")
    if allowlist and u.hostname not in allowlist:
        raise DestinationBlocked(f"主机 {u.hostname} 不在授权目的主机清单")
    if not allowlist:
        raise DestinationBlocked("未获授权目的主机：请先在渠道配置中显式登记")
    if u.scheme != "https" and not (allow_http and u.scheme=="http"):
        raise DestinationBlocked("真实目标默认必须 HTTPS")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global or ip.is_multicast or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise DestinationBlocked(f"目标解析到受限地址 {ip}")
    except socket.gaierror:
        raise DestinationBlocked("目标主机无法解析")
    return u.hostname


def real_send(protocol: str, base_url: str, api_key: str | None, request_spec: dict,
              timeout: dict | None = None, allowlist: list[str] | None = None) -> dict:
    """真实发送。保序记录时间点；不自动重试（由调度层决定）。"""
    import httpx

    host = check_destination(base_url, allowlist or [])
    adapter = ADAPTER[protocol]
    path = request_spec.get("path", "")
    url = base_url.rstrip("/") + "/" + path.lstrip("/")
    headers = {"Content-Type": "application/json"}
    if api_key:
        if protocol == "messages":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
        elif protocol == "gemini":
            headers["x-goog-api-key"] = api_key
        else:
            headers["Authorization"] = f"Bearer {api_key}"

    timeout = timeout or {}
    t0 = time.monotonic()
    first_event_ms = None
    ttft_ms = None
    chunks: list[str] = []
    body_json = None
    raw_text = ""
    status = None
    err = None
    hdrs: dict[str, str] = {}
    try:
        with httpx.Client(timeout=httpx.Timeout(
                connect=timeout.get("connect", config.DEFAULT_CONNECT_TIMEOUT),
                read=timeout.get("idle", config.DEFAULT_IDLE_TIMEOUT),
                write=10.0,
                pool=10.0),
                follow_redirects=False, verify=True) as client:
            with client.stream("POST", url, headers=headers, json=request_spec.get("body", {})) as resp:
                status = resp.status_code
                hdrs = filter_headers(dict(resp.headers))
                ctype = resp.headers.get("content-type", "")
                if "event-stream" in ctype:
                    for text_chunk in resp.iter_text():
                        if first_event_ms is None and text_chunk.strip():
                            first_event_ms = (time.monotonic() - t0) * 1000
                        chunks.append(text_chunk)
                else:
                    raw_text = resp.read().decode("utf-8", "replace")
                    try:
                        import json as _json
                        body_json = _json.loads(raw_text) if raw_text else None
                    except Exception:
                        body_json = None
        elapsed = (time.monotonic() - t0) * 1000
    except httpx.TimeoutException as e:
        elapsed = (time.monotonic() - t0) * 1000
        err = f"TimeoutError {type(e).__name__}"
    except httpx.HTTPError as e:
        elapsed = (time.monotonic() - t0) * 1000
        err = f"HTTPError {type(e).__name__}: {str(e)[:120]}"

    parsed: dict[str, Any]
    if chunks:
        parsed = adapter.parse_stream(chunks)
        parsed["stream"] = True
    elif body_json is not None or raw_text:
        parsed = adapter.parse_response(status or 0, body_json, raw_text)
        parsed["stream"] = False
    else:
        parsed = {"protocol": protocol, "terminal_state": "no_response" }

    return {
        "http_status": status,
        "headers": hdrs,
        "chunks": chunks,
        "body": body_json,
        "raw_text": raw_text[:4000] if raw_text else "",
        "latency_ms": round(elapsed, 1),
        "first_event_ms": round(first_event_ms, 1) if first_event_ms is not None else None,
        "ttft_ms": ttft_ms,
        "error": err,
        "parsed": parsed,
        "host": host,
    }


class LocalMockTransport:
    """本地受控模拟传输：完全离线，用于验收 B/C/D 组。
    scenarios: dict keyed by (model, task_type, protocol) -> callable/response dict
    由测试或演示注入。
    """

    def __init__(self, responder):
        self.responder = responder
        self.calls: list[dict] = []

    def send(self, protocol: str, base_url: str, api_key: str | None, request_spec: dict,
             timeout: dict | None = None, allowlist: list[str] | None = None) -> dict:
        self.calls.append({"protocol": protocol, "request": request_spec})
        return self.responder(protocol, request_spec)
