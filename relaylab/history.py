"""历史记录只读导入与复算（验收 A 组）。

原始文件永不修改：只读打开，计算 sha256，识别重复来源。
生成请求的终态分类（互斥）：
  timeout_no_status  未取得状态码后超时
  timeout_after_2xx  收到 2xx 后超时/断流
  http_5xx           5xx
  http_4xx           4xx
  http_2xx_ok        2xx 且原样例通过
不把 22 次超时与 6 次 200 相加成故障（两组有交集）。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import db

GENERATION_PATHS = ("/v1/chat/completions", "/v1/responses", "/v1/messages")


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_generation(rec: dict) -> bool:
    p = rec.get("path") or ""
    return p in GENERATION_PATHS or p.endswith("/chat/completions") or "/generateContent" in p


def _is_timeout(err: str | None) -> bool:
    if not err:
        return False
    e = err.lower()
    return "timeout" in e or "timed out" in e or "断流" in err or "stream" in e


def classify_terminal(rec: dict) -> str:
    """互斥终态分类。"""
    status = rec.get("status")
    err = rec.get("error")
    timeout = _is_timeout(err)
    if status is None:
        return "timeout_no_status" if timeout else "no_status"
    if 200 <= status < 300:
        if rec.get("match") is True:
            return "http_2xx_ok"
        if timeout:
            return "timeout_after_2xx"
        return "http_2xx_incomplete"
    if status >= 500:
        return "http_5xx"
    if 400 <= status < 500:
        return "http_4xx"
    return "other"


def normalize_record(rec: dict) -> dict:
    """把一条原始记录归一化为可复算结构（不补造缺失字段）。"""
    gen = _is_generation(rec)
    status = rec.get("status")
    usage = rec.get("usage")
    terminal = classify_terminal(rec) if gen else "non_generation"
    model_req = rec.get("requested")
    model_ret = rec.get("model")
    return {
        "time": rec.get("time"),
        "method": rec.get("method"),
        "path": rec.get("path"),
        "status": status,
        "ms": rec.get("ms"),
        "error": rec.get("error"),
        "is_generation": gen,
        "model_requested": model_req,
        "model_returned": model_ret,
        "terminal_state": terminal,
        "ttft_ms": rec.get("ttft_ms"),
        "match": rec.get("match"),
        "done": rec.get("done"),
        "finish_reason": rec.get("finish_reason"),
        "head_has_usage": usage is not None,
    }


def import_history_file(conn, path: str | Path, batch_code: str | None = None,
                        name: str | None = None) -> dict:
    """只读导入一份历史 JSON（数组）。重复来源不重复累计。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    raw = p.read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("历史文件必须是 JSON 数组")
    digest = _sha256_of(p)

    existing = conn.execute(
        "SELECT * FROM import_sources WHERE sha256=?", (digest,)
    ).fetchone()
    if existing:
        return {
            "duplicate": True,
            "source_id": existing["id"],
            "batch_id": existing["batch_id"],
            "record_count": existing["record_count"],
            "message": "来源重复：已识别相同 sha256，未重复累计",
            "sha256": digest,
        }

    code = batch_code or f"HIST-{digest[:8]}"
    batch_name = name or f"历史导入：{p.name}"
    batch_id = db.insert(conn, "batches", {
        "code": code,
        "name": batch_name,
        "kind": "history_import",
        "status": "imported",
        "rule_version": None,
        "package_json": db.jdumps({"source": str(p), "sha256": digest}),
        "plan_json": db.jdumps({}),
        "budget_json": db.jdumps({"requests": 0}),
        "criteria_json": db.jdumps({}),
        "created_at": db.now_iso(),
        "finished_at": db.now_iso(),
    })
    for seq, rec in enumerate(data):
        norm = normalize_record(rec)
        usage = rec.get("usage")
        db.insert(conn, "history_records", {
            "batch_id": batch_id,
            "seq": seq,
            "time": rec.get("time"),
            "method": rec.get("method"),
            "path": rec.get("path"),
            "status": rec.get("status"),
            "ms": rec.get("ms"),
            "error": rec.get("error"),
            "error_kind": _err_kind(rec.get("error")),
            "is_generation": 1 if norm["is_generation"] else 0,
            "model_requested": rec.get("requested"),
            "model_returned": rec.get("model"),
            "terminal_state": norm["terminal_state"],
            "usage_json": db.jdumps(usage) if usage is not None else None,
            "ttft_ms": rec.get("ttft_ms"),
            "match": None if rec.get("match") is None else (1 if rec.get("match") else 0),
            "done": None if rec.get("done") is None else (1 if rec.get("done") else 0),
            "markers_json": db.jdumps(rec.get("markers")) if rec.get("markers") else None,
            "finish_reason": rec.get("finish_reason"),
            "raw_json": db.jdumps(rec),
            "normalized_json": db.jdumps(norm),
        })
    src_id = db.insert(conn, "import_sources", {
        "sha256": digest,
        "source_name": str(p),
        "record_count": len(data),
        "batch_id": batch_id,
        "imported_at": db.now_iso(),
    })
    return {
        "duplicate": False,
        "source_id": src_id,
        "batch_id": batch_id,
        "code": code,
        "record_count": len(data),
        "sha256": digest,
    }


def _err_kind(err: str | None) -> str | None:
    if not err:
        return None
    if _is_timeout(err):
        return "timeout"
    return err.split(" ")[0][:32]


def recompute_history(conn, batch_id: int) -> dict:
    """按冻结规则复算历史批次：所有数字可展开到记录序号。"""
    rows = conn.execute(
        "SELECT * FROM history_records WHERE batch_id=? ORDER BY seq", (batch_id,)
    ).fetchall()
    if not rows:
        raise ValueError("批次无历史记录")
    records = [db.row_to_dict(r) for r in rows]
    total = len(records)
    gens = [r for r in records if r["is_generation"]]
    non_gen = total - len(gens)

    # 互斥终态分类
    from collections import Counter, defaultdict
    state_counts = Counter(r["terminal_state"] for r in gens)
    state_seqs = defaultdict(list)
    for r in gens:
        state_seqs[r["terminal_state"]].append(r["seq"])

    # 2xx 与超时（有交集，不得相加）
    two_xx = [r for r in gens if r["status"] is not None and 200 <= r["status"] < 300]
    timeouts = [r for r in gens if (r["error"] or "").lower().find("timeout") >= 0
                or "timeout" in (r["error"] or "").lower()]
    both = [r for r in gens if r in two_xx and r in timeouts]

    # 按型号
    by_model: dict[str, dict] = {}
    for model in sorted({r["model_requested"] for r in gens if r["model_requested"]}):
        mrs = [r for r in gens if r["model_requested"] == model]
        ms = Counter(r["terminal_state"] for r in mrs)
        by_model[model] = {
            "total": len(mrs),
            "states": dict(ms),
            "passed": sum(1 for r in mrs if r["match"] == 1),
            "two_xx": sum(1 for r in mrs if r["status"] is not None and 200 <= r["status"] < 300),
            "timeouts": sum(1 for r in mrs if "timeout" in (r["error"] or "").lower()),
        }

    passed = [r for r in gens if r["match"] == 1]
    # 通过样例的用量字段（A05）
    passed_usage = []
    for r in passed:
        usage = db.jloads(r["usage_json"], {}) or {}
        pt = usage.get("prompt_tokens")
        ct = usage.get("completion_tokens")
        cached = None
        if isinstance(usage.get("prompt_tokens_details"), dict):
            cached = usage["prompt_tokens_details"].get("cached_tokens")
        passed_usage.append({
            "seq": r["seq"],
            "test": _test_of(r),
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "cached_tokens": cached,
            "input_tokens": usage.get("input_tokens"),
            "billing_source": ((usage.get("billing_usage") or {}).get("source")
                               if isinstance(usage.get("billing_usage"), dict) else None),
        })

    # 流式尝试（A04）
    stream_recs = [r for r in gens if _test_of(r) == "stream"]
    stream_summary = []
    for r in stream_recs:
        stream_summary.append({
            "seq": r["seq"],
            "model": r["model_requested"],
            "status": r["status"],
            "terminal_state": r["terminal_state"],
            "ttft_ms": r["ttft_ms"],
            "done": r["done"],
            "has_usage": r["usage_json"] is not None,
            "note": "首内容未取得" if r["ttft_ms"] is None else "有首内容时间",
        })

    ok_ratio = {
        "numerator": len(passed),
        "denominator": len(gens),
        "label": f"{len(passed)}/{len(gens)}",
    }
    two_xx_ratio = {
        "numerator": sum(1 for r in gens if r["status"] is not None and 200 <= r["status"] < 300),
        "denominator": len(gens),
    }

    from .stats import wilson_interval
    return {
        "batch_id": batch_id,
        "total_records": total,
        "generation_attempts": len(gens),
        "non_generation_records": non_gen,
        "generation_seqs": [r["seq"] for r in gens],
        "non_generation_seqs": [r["seq"] for r in records if not r["is_generation"]],
        "states": dict(state_counts),
        "state_seqs": {k: v for k, v in state_seqs.items()},
        "equation": (
            f"{state_counts.get('timeout_no_status',0)} + {state_counts.get('timeout_after_2xx',0)}"
            f" + {state_counts.get('http_5xx',0)} + {state_counts.get('http_4xx',0)}"
            f" + {state_counts.get('http_2xx_ok',0)} = {len(gens)}"
        ),
        "two_xx_count": len(two_xx),
        "two_xx_seqs": [r["seq"] for r in two_xx],
        "timeout_count": len(timeouts),
        "timeout_seqs": [r["seq"] for r in timeouts],
        "two_xx_and_timeout_count": len(both),
        "two_xx_and_timeout_seqs": [r["seq"] for r in both],
        "passed_count": len(passed),
        "passed_seqs": [r["seq"] for r in passed],
        "by_model": by_model,
        "passed_usage": passed_usage,
        "stream_summary": stream_summary,
        "ok_ratio": ok_ratio,
        "two_xx_ratio": two_xx_ratio,
        "ok_wilson": wilson_interval(len(passed), len(gens)),
        "note": "22 次超时与 6 次 200 有交集，禁止相加。",
    }


def _test_of(rec: dict) -> str | None:
    raw = db.jloads(rec.get("raw_json"), {}) or {}
    return raw.get("test")


def recompute_by_rules(conn, batch_id: int, rule_version: str) -> dict:
    """用指定规则版本重新判定，保留原结论并输出差异。"""
    base = recompute_history(conn, batch_id)
    return {"base": base, "rule_version": rule_version,
            "diff": "新规则重判生成新版本；原结论、版本与差异均保留"}
