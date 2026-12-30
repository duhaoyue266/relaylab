"""任务规划：任务包定义、请求预算、费用预览、按型号与接口拆分。"""
from __future__ import annotations

from typing import Any

from . import config

# 任务包定义（计划 §4.1）。model 维度另乘；这里按“单个型号 × 单个协议”计数。
PACKAGES: dict[str, dict[str, Any]] = {
    "history_rebuild": {
        "label": "历史复算",
        "description": "只读导入已有记录，重建旧口径并标明无法还原的字段",
        "requests_per_model_protocol": 0,
        "tasks": [],
    },
    "trial": {
        "label": "单次试连",
        "description": "最小随机文本任务，给出状态、完整响应、正确性和基本用量",
        "requests_per_model_protocol": 1,
        "tasks": [
            {"task_type": "short_text", "title": "最小随机文本回显", "steps": 1},
        ],
    },
    "quick": {
        "label": "功能快检",
        "description": "短文本 1、多轮 1、结构化 1、流式 1、本地无副作用的工具往返 2",
        "requests_per_model_protocol": 6,
        "tasks": [
            {"task_type": "short_text", "title": "短文本随机标识回显", "steps": 1},
            {"task_type": "multi_turn", "title": "多轮更新前文信息", "steps": 1},
            {"task_type": "json_schema", "title": "结构化 JSON 输出", "steps": 1},
            {"task_type": "stream", "title": "流式增量与终态", "steps": 1},
            {"task_type": "tool_roundtrip", "title": "本地工具往返（两步）", "steps": 2},
        ],
    },
    "standard": {
        "label": "标准验收",
        "description": "上限 20 次生成：快检 6 + 流式复测 2 + 参数契约配对 4 + 缓存对照 4 + 分段取回 3 + 双语约束 1",
        "requests_per_model_protocol": 20,
        "tasks": [
            {"task_type": "short_text", "title": "短文本随机标识回显", "steps": 1},
            {"task_type": "multi_turn", "title": "多轮更新前文信息", "steps": 1},
            {"task_type": "json_schema", "title": "结构化 JSON 输出", "steps": 1},
            {"task_type": "stream", "title": "流式增量与终态", "steps": 1},
            {"task_type": "tool_roundtrip", "title": "本地工具往返（两步）", "steps": 2},
            {"task_type": "stream_retest", "title": "流式复测", "steps": 1},
            {"task_type": "stream_retest", "title": "流式复测", "steps": 1},
            {"task_type": "param_pair", "title": "参数契约配对（合法值）", "steps": 1},
            {"task_type": "param_pair", "title": "参数契约配对（合法值）", "steps": 1},
            {"task_type": "param_negative", "title": "参数契约配对（应拒绝值）", "steps": 1},
            {"task_type": "param_negative", "title": "参数契约配对（应拒绝值）", "steps": 1},
            {"task_type": "cache_control", "title": "缓存对照 A", "steps": 1},
            {"task_type": "cache_control", "title": "缓存对照 A2", "steps": 1},
            {"task_type": "cache_control", "title": "缓存对照 B", "steps": 1},
            {"task_type": "cache_control", "title": "缓存对照 A3", "steps": 1},
            {"task_type": "long_position", "title": "分段取回（短）", "steps": 1},
            {"task_type": "long_position", "title": "分段取回（中）", "steps": 1},
            {"task_type": "long_position", "title": "分段取回（长）", "steps": 1},
            {"task_type": "bilingual", "title": "双语约束", "steps": 1},
        ],
    },
    "paired": {
        "label": "同题对照",
        "description": "两端各 20 次单轮，共 40 次；相同任务、协议和参数，按题随机交替先后",
        "requests_per_model_protocol": 40,
        "tasks": [
            {"task_type": "paired_single", "title": "同题单轮", "steps": 1},
        ],
    },
    "monitor": {
        "label": "持续观察",
        "description": "每 30 分钟 1 次，24 小时最多 48 次；限额和截止时间独立",
        "requests_per_model_protocol": 48,
        "tasks": [
            {"task_type": "monitor_sample", "title": "低成本业务样例", "steps": 1},
        ],
    },
    "identity": {
        "label": "身份研究",
        "description": "可行性预试 150 次：5 类有限选项题 × 每类 10 次 × 3 个已知端点",
        "requests_per_model_protocol": 150,
        "tasks": [
            {"task_type": "identity_choice", "title": "有限选项题", "steps": 1},
        ],
    },
}

# 每种 task_type 的判分器/断言集
TASK_ASSERTIONS = {
    "short_text": ["http_status", "echo_marker", "usage_present", "terminal_complete"],
    "multi_turn": ["http_status", "latest_value", "no_stale_value"],
    "json_schema": ["http_status", "json_parse", "json_schema_fields", "json_value_types"],
    "stream": ["http_status", "stream_complete", "first_content", "stream_usage"],
    "tool_roundtrip": ["http_status", "tool_name", "tool_args", "tool_result_used", "final_answer"],
    "stream_retest": ["http_status", "stream_complete", "first_content"],
    "param_pair": ["http_status", "accepted"],
    "param_negative": ["http_status", "rejected_expected_field"],
    "cache_control": ["http_status", "cache_fields_present"],
    "long_position": ["http_status", "marker_at_position"],
    "bilingual": ["http_status", "both_languages"],
    "paired_single": ["http_status", "objective_answer"],
    "monitor_sample": ["http_status", "objective_answer"],
    "identity_choice": ["http_status", "choice_in_set"],
}


def list_packages() -> list[dict]:
    return [
        {"key": k, "label": v["label"], "description": v["description"],
         "requests_per_model_protocol": v["requests_per_model_protocol"],
         "tasks": v["tasks"]}
        for k, v in PACKAGES.items()
    ]


def expand_tasks(package_key: str, models: list[str], protocols: list[str]) -> list[dict]:
    """展开为任务清单：每个 型号×协议 复制一份任务包。"""
    if package_key not in PACKAGES:
        raise ValueError(f"未知任务包: {package_key}")
    pkg = PACKAGES[package_key]
    out: list[dict] = []
    for model in models:
        for proto in protocols:
            for i, t in enumerate(pkg["tasks"]):
                out.append({
                    "model": model,
                    "protocol": proto,
                    "task_type": t["task_type"],
                    "title": t["title"],
                    "steps": t["steps"],
                    "index": i,
                })
    return out


def plan_preview(package_key: str, models: list[str], protocols: list[str],
                 price: dict | None = None,
                 allow_retry: int = 0) -> dict:
    """费用与调用上限预览。未知成本明确标注。"""
    if package_key not in PACKAGES:
        raise ValueError(f"未知任务包: {package_key}")
    pkg = PACKAGES[package_key]
    tasks = expand_tasks(package_key, models, protocols)
    per_pair = pkg["requests_per_model_protocol"]
    generation_requests = per_pair * len(models) * len(protocols)
    retry_extra = 0
    if allow_retry and package_key not in ("history_rebuild", "trial"):
        retry_extra = generation_requests * allow_retry * 0.0  # 仅作上限标注，按需重试
    # 目录请求：每个目标协议入口按需一次
    catalog_requests = 0 if package_key == "history_rebuild" else len(protocols)

    # 价格：每百万 token 单价（普通输入/输出/缓存读取）
    price_info = price or {}
    cost = None
    cost_note = None
    if price_info.get("input_per_million") is not None and price_info.get("output_per_million") is not None:
        # 保守假设：每次请求 ≤ max_input_tokens 与 max_output_tokens
        max_in = price_info.get("max_input_tokens", 4000)
        max_out = price_info.get("max_output_tokens", 1024)
        in_cost = generation_requests * max_in / 1_000_000 * price_info["input_per_million"]
        out_cost = generation_requests * max_out / 1_000_000 * price_info["output_per_million"]
        cost = round(in_cost + out_cost, 6)
        cost_note = f"按每百万 {price_info['input_per_million']}/{price_info['output_per_million']} 估算（假设每次 ≤ {max_in} 输入 / {max_out} 输出）"
    else:
        cost_note = "价格缺失：仅报调用上限，请准备服务端限额"

    return {
        "package": package_key,
        "label": pkg["label"],
        "models": models,
        "protocols": protocols,
        "generation_requests": generation_requests,
        "catalog_requests": catalog_requests,
        "total_request_upper_bound": generation_requests + catalog_requests + retry_extra,
        "per_model_protocol": per_pair,
        "task_count": len(tasks),
        "tasks": tasks,
        "cost_estimate": cost,
        "cost_unknown": cost is None,
        "cost_note": cost_note,
        "max_wait_seconds": config.DEFAULT_HARD_TIMEOUT,
        "max_output_tokens": (price_info or {}).get("max_output_tokens", 1024),
        "retry_policy": {"max_attempts": 1 + (allow_retry or 0), "auto_retry": bool(allow_retry)},
        "stop_conditions": {
            "consecutive_failures_pause_model": config.DEFAULT_CONSECUTIVE_FAIL_PAUSE,
            "budget_exhausted": "stop_new_requests",
            "auth_error": "pause_target",
            "rate_limit": "no_auto_retry",
        },
    }
