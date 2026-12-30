"""任务内容构造：每个 task_type 生成协议请求体与本地判分断言（原创合成任务）。"""
from __future__ import annotations

import json
import random
import secrets
from typing import Any

from . import protocols
from .protocols import chat, gemini, messages, responses


def _marker(rng: random.Random) -> str:
    return "MK" + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


def _opts(rng: random.Random) -> list[str]:
    base = ["ZQ7", "KW3", "PM9", "TR4", "VN6"]
    rng.shuffle(base)
    return base[:3]


def build_task_specs(task_type: str, protocol: str, model: str, index: int, seed: int | None = None) -> dict:
    """返回 {"spec": {...}, "steps": [{"name", "body"}...]}"""
    rng = random.Random(seed if seed is not None else secrets.randbits(63))
    spec: dict[str, Any] = {"task_type": task_type, "protocol": protocol, "model": model,
                            "seed": seed, "marker": _marker(rng)}
    mk = spec["marker"]
    steps: list[dict] = []

    if task_type in ("short_text", "trial", "stream", "stream_retest", "monitor_sample"):
        messages = [{"role": "user", "content": f"请原样回复这个标识：{mk}"}]
        spec["echo_marker"] = mk
        steps.append({"name": "send", "messages": messages,
                      "expect": {"content_contains": mk}})
    elif task_type == "multi_turn":
        stale, fresh = _marker(rng), _marker(rng)
        spec.update({"stale_value": stale, "fresh_value": fresh})
        messages = [
            {"role": "user", "content": f"记住：验证码是 {stale}。"},
            {"role": "assistant", "content": "已记住。"},
            {"role": "user", "content": f"更正：验证码改为 {fresh}。现在应使用哪个？只回复新验证码。"},
        ]
        steps.append({"name": "send", "messages": messages,
                      "expect": {"content_contains": fresh, "content_not_contains": stale}})
    elif task_type == "json_schema":
        spec["expected_schema"] = {
            "type": "object",
            "required": ["order_id", "amount", "currency"],
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number"},
                "currency": {"type": "string"},
            },
        }
        spec["order_id"] = "SO-" + mk
        spec["amount"] = float(rng.randint(10, 900))
        messages = [{"role": "user", "content": (
            "只输出 JSON，不要解释。字段：order_id(字符串，值为 " + spec["order_id"] +
            ")、amount(数字，值为 " + str(spec["amount"]) + ")、currency(字符串，值为 CNY)。")}]
        steps.append({"name": "send", "messages": messages,
                      "response_format": {"type": "json_object"},
                      "expect": {"json_required": ["order_id", "amount", "currency"]}})
    elif task_type == "tool_roundtrip":
        tname = "lookup_status"
        spec["tool_name"] = tname
        spec["tool_arg_value"] = "ORD-" + mk
        spec["tool_call_id"] = "call_" + mk.lower()
        messages = [{"role": "user", "content": f"请调用工具 {tname} 查询订单 {spec['tool_arg_value']} 的状态，然后用一句话汇报。"}]
        tools = [{
            "type": "function",
            "function": {
                "name": tname,
                "description": "查询本地订单状态（无副作用）",
                "parameters": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
            },
        }]
        spec["tools"] = tools
        spec["tool_result"] = "已受理（本地确定性回执）"
        steps.append({"name": "tool_call", "messages": messages, "tools": tools,
                      "expect": {"tool_call_name": tname}})
        steps.append({"name": "tool_followup", "messages": None, "depends_on": 0,
                      "expect": {"content_present": True}})
    elif task_type == "param_pair":
        spec["temperature"] = round(rng.uniform(0.1, 0.9), 2)
        messages = [{"role": "user", "content": f"回复标识 {mk}"}]
        steps.append({"name": "send", "messages": messages, "temperature": spec["temperature"],
                      "expect": {"content_contains": mk}})
    elif task_type == "param_negative":
        spec["negative_param"] = "reasoning_effort"
        spec["negative_value"] = "minimal"
        messages = [{"role": "user", "content": f"回复标识 {mk}"}]
        steps.append({"name": "send", "messages": messages,
                      "reasoning_effort": "minimal", "expect": {"rejected": True}})
    elif task_type == "cache_control":
        prefix = ("共享前缀样本。" * 80) + mk
        spec["cache_prefix"] = prefix
        messages = [{"role": "user", "content": prefix + " 请回复标识 " + mk}]
        steps.append({"name": "send", "messages": messages, "expect": {"content_contains": mk}})
    elif task_type == "long_position":
        pos = {0: "short", 1: "mid", 2: "long"}.get(index % 3, "short")
        spec["length"] = pos
        filler_len = {"short": 500, "mid": 3000, "long": 9000}[pos]
        filler = "。".join("旁证材料" + str(i) for i in range(filler_len // 8))
        where = {"short": 0.1, "mid": 0.5, "long": 0.9}[pos]
        cut = int(len(filler) * where)
        doc = filler[:cut] + f" 目标标识：{mk} " + filler[cut:]
        messages = [{"role": "user", "content": "阅读以下材料并只回复其中的目标标识：\n" + doc}]
        steps.append({"name": "send", "messages": messages, "expect": {"content_contains": mk}})
    elif task_type == "bilingual":
        spec["en_value"] = "yes" if rng.random() < 0.5 else "no"
        messages = [{"role": "user", "content": f"Answer in English with one word: is {mk} valid? Answer only 'yes' or 'no'."}]
        steps.append({"name": "send", "messages": messages,
                      "expect": {"content_in": ["yes", "no"]}})
    elif task_type == "paired_single":
        choices = _opts(rng)
        spec["choices"] = choices
        spec["answer"] = choices[0]
        messages = [{"role": "user", "content": (
            "从以下选项中选出唯一一个以 Z 开头的标识，只回复该标识："
            + "、".join(choices))}]
        steps.append({"name": "send", "messages": messages,
                      "expect": {"content_contains": choices[0]}})
    elif task_type == "identity_choice":
        choices = _opts(rng)
        spec["choices"] = choices
        messages = [{"role": "user", "content": (
            "以下标识中哪一个是唯一以 P 开头的？只回复该标识：" + "、".join(choices))}]
        steps.append({"name": "send", "messages": messages, "expect": {"content_in": choices}})
    else:
        messages = [{"role": "user", "content": f"回复标识 {mk}"}]
        steps.append({"name": "send", "messages": messages, "expect": {"content_contains": mk}})

    return {"spec": spec, "steps": steps, "messages": steps[0].get("messages") if steps else None}


def build_request(protocol: str, model: str, step: dict, spec: dict,
                  history_messages: list[dict] | None = None,
                  stream: bool | None = None) -> dict:
    """把步骤变为协议请求（path + body）。"""
    messages = step.get("messages") or history_messages or []
    tools = step.get("tools")
    if protocol in ('messages','responses'):
        from .native import request
        path,body=request(protocol,model,messages,bool(stream),tools,spec.get('expected_schema'))
        return dict(path=path,body=body)
    if protocol == "chat":
        body = chat.build_request(
            model, messages, stream=bool(stream),
            temperature=step.get("temperature"),
            tools=tools,
            response_format=step.get("response_format"),
        )
        if step.get("reasoning_effort"):
            body["reasoning_effort"] = step["reasoning_effort"]
        return {"path": "/v1/chat/completions", "body": body}
    if protocol == "gemini":
        gc = None
        if step.get("temperature") is not None:
            gc = {"temperature": step["temperature"]}
        body = gemini.build_request(model, messages, stream=bool(stream),
                                    generation_config=gc, tools=tools)
        suffix = ":streamGenerateContent?alt=sse" if stream else ":generateContent"
        return {"path": f"/v1beta/models/{model}{suffix}", "body": body}
    raise ValueError(f"未知协议: {protocol}")
