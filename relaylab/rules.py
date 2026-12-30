"""规则与产品目录：原厂链接、适用产品、协议、版本、有效时间、别名、能力状态、计费口径。

规则集版本化：旧规则只读；新规则 = 新版本（保留 effective_from / reason / 影响型号）。
内容形态示例（规则集 JSON）：
{
  "rule_set_id": "gemini-4",
  "version": "2026-12-30",
  "effective_from": "2026-12-30",
  "reason": "初始冻结：Gemini 4 Argon/Carbon 迁移与参数契约",
  "rules": [
    {"kind": "lifecycle", "name": "gemini-4-argon", "model": "gemini-4-argon",
     "product": "Gemini Developer API", "status": "migrated",
     "migrated_to": "gemini-4-carbon", "effective_from": "2026-12-15",
     "source_url": "https://ai.google.dev/gemini-api/docs/deprecations#gemini-4-models"},
    {"kind": "param_contract", "name": "carbon-ignores-sampling", "model": "gemini-4-carbon",
     "behavior": "ignored", "params": ["temperature", "top_p", "top_k"],
     "source_url": "https://ai.google.dev/gemini-api/docs/whats-new-gemini-4-carbon"},
    {"kind": "cache_threshold", "name": "carbon-min-input", "model": "gemini-4-carbon",
     "min_input_tokens": 4096,
     "source_url": "https://ai.google.dev/gemini-api/docs/caching#implicit-caching"}
  ]
}
"""
from __future__ import annotations

import json
from typing import Any

from . import db

# 内置规则集（首版冻结，只读；修改必须新建版本）
BUILTIN_RULE_SETS: list[dict[str, Any]] = [
    {
        "rule_set_id": "gemini-4",
        "version": "2026-12-30",
        "kind": "product_catalog",
        "name": "Gemini 4 双模型（Argon / Carbon）规则集",
        "effective_from": "2026-12-30",
        "reason": "首版冻结：Argon 迁移、Carbon 参数忽略、隐式缓存输入门槛",
        "source_url": "https://ai.google.dev/gemini-api/docs/deprecations#gemini-4-models",
        "content": {
            "lifecycle": [
                {
                    "model": "gemini-4-argon",
                    "product": "Gemini Developer API",
                    "status": "migrated",
                    "migrated_to": "gemini-4-carbon",
                    "effective_from": "2026-12-15",
                    "note": "旧项目 Argon 请求自动路由至 Carbon 并按 Carbon 计费；新项目不能调用 Argon",
                    "source_url": "https://ai.google.dev/gemini-api/docs/deprecations#gemini-4-models",
                },
                {
                    "model": "gemini-4-argon",
                    "product": "Google Cloud Vertex AI",
                    "status": "available",
                    "retire_after": "2027-10-13",
                    "note": "生命周期表列退役时间为 2027-10-13 或之后；不跨产品线套用 Developer API 规则",
                    "source_url": "https://docs.cloud.google.com/gemini/platform/models/model-versions",
                },
                {
                    "model": "gemini-4-argon",
                    "product": "Antigravity",
                    "status": "plan_gated",
                    "note": "推理模型表把 Argon 列在 Enterprise；Carbon 也可见于符合条件的其他付费计划",
                    "source_url": "https://antigravity.google/docs/models/",
                },
            ],
            "param_contract": [
                {
                    "model": "gemini-4-carbon",
                    "params": ["temperature", "top_p", "top_k"],
                    "behavior": "ignored",
                    "note": "Carbon 忽略自定义温度、top_p 和 top_k；合法值被忽略 ≠ 未报错即有问题",
                    "source_url": "https://ai.google.dev/gemini-api/docs/whats-new-gemini-4-carbon",
                },
                {
                    "model": "gemini-4-carbon",
                    "params": ["reasoning_effort"],
                    "behavior": "mapped",
                    "note": "OpenAI 兼容接口按 reasoning_effort 映射；minimal 预期返回 400",
                    "source_url": "https://ai.google.dev/gemini-api/docs/openai",
                },
            ],
            "cache_threshold": [
                {
                    "model": "gemini-4-carbon",
                    "min_input_tokens": 4096,
                    "note": "隐式缓存最小输入门槛",
                    "source_url": "https://ai.google.dev/gemini-api/docs/caching#implicit-caching",
                }
            ],
            "aliases": {
                "gemini-4-argon": ["gemini-4-argon", "argon"],
                "gemini-4-carbon": ["gemini-4-carbon", "carbon"],
            },
            "protocols": ["chat", "gemini"],
            "required_capabilities": ["text", "stream", "json", "tools", "multilingual"],
        },
    }
]


def freeze_builtin_rule_sets(conn) -> None:
    """首次运行把内置规则集写入数据库（只读存档）。"""
    for rs in BUILTIN_RULE_SETS:
        existing = conn.execute(
            "SELECT id FROM rules WHERE rule_set_id=? AND version=?",
            (rs["rule_set_id"], rs["version"]),
        ).fetchone()
        if existing:
            continue
        db.insert(conn, "rules", {
            "rule_set_id": rs["rule_set_id"],
            "version": rs["version"],
            "kind": rs["kind"],
            "name": rs["name"],
            "effective_from": rs.get("effective_from"),
            "content_json": db.jdumps(rs["content"]),
            "source_url": rs.get("source_url"),
            "reason": rs.get("reason"),
            "created_at": db.now_iso(),
        })


def list_rule_sets(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM rules ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        d = db.row_to_dict(r)
        d["content"] = db.jloads(d.pop("content_json"), {})
        out.append(d)
    return out


def get_rule_set(conn, rule_set_id: str, version: str | None = None) -> dict | None:
    if version:
        row = conn.execute(
            "SELECT * FROM rules WHERE rule_set_id=? AND version=?",
            (rule_set_id, version),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM rules WHERE rule_set_id=? ORDER BY id DESC LIMIT 1",
            (rule_set_id,),
        ).fetchone()
    if not row:
        return None
    d = db.row_to_dict(row)
    d["content"] = db.jloads(d.pop("content_json"), {})
    return d


def add_rule_version(conn, rule_set_id: str, version: str, name: str, content: dict,
                     effective_from: str | None = None, reason: str | None = None,
                     source_url: str | None = None) -> int:
    """新增规则版本（旧版本保留）。"""
    existing = conn.execute(
        "SELECT id FROM rules WHERE rule_set_id=? AND version=?",
        (rule_set_id, version),
    ).fetchone()
    if existing:
        raise ValueError(f"规则集 {rule_set_id} 版本 {version} 已存在（旧规则只读）")
    return db.insert(conn, "rules", {
        "rule_set_id": rule_set_id,
        "version": version,
        "kind": "product_catalog",
        "name": name,
        "effective_from": effective_from,
        "content_json": db.jdumps(content),
        "source_url": source_url,
        "reason": reason,
        "created_at": db.now_iso(),
    })
