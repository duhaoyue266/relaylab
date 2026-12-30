"""统计工具：Wilson 区间、分位数（最近秩法）、样本量提示。"""
from __future__ import annotations

import math


def wilson_interval(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float] | None:
    """双侧 95% Wilson 区间。n==0 返回 None。"""
    if n <= 0:
        return None
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return round(lo, 6), round(hi, 6)


def wilson_lower(successes: int, n: int, z: float = 1.6448536269514722) -> float | None:
    """单侧 95% 下界（z=1.645）。"""
    if n <= 0:
        return None
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return round(max(0.0, center - half), 6)


def wilson_upper(successes: int, n: int, z: float = 1.6448536269514722) -> float | None:
    """单侧 95% 上界。"""
    if n <= 0:
        return None
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return round(min(1.0, center + half), 6)


def nearest_rank_quantile(values: list[float], q: float) -> float | None:
    """最近秩法分位数：升序第 ceil(q*n) 项（1 起始）。"""
    if not values:
        return None
    xs = sorted(values)
    n = len(xs)
    k = max(1, min(n, math.ceil(q * n)))
    return xs[k - 1]


def latency_summary(samples: list[float]) -> dict:
    """按产品显示约定汇总延迟：
    - <20：只展示逐项值与中位数
    - 20-99：可展示探索性 P95
    - >=100：仍需注明窗口与超时策略
    不得平均多组 P95。
    """
    n = len(samples)
    out: dict = {
        "n": n,
        "values": sorted(samples),
        "median": None,
        "p95": None,
        "p95_label": None,
        "display": "无有效样本",
    }
    if n == 0:
        return out
    xs = sorted(samples)
    mid = n // 2
    out["median"] = xs[mid] if n % 2 == 1 else round((xs[mid - 1] + xs[mid]) / 2, 2)
    if n < 20:
        out["display"] = "样本不足 20：仅展示逐项值与中位数"
        return out
    p95 = nearest_rank_quantile(xs, 0.95)
    out["p95"] = p95
    if n <= 99:
        out["p95_label"] = "探索性 P95"
        out["display"] = "20-99 个样本：P95 为探索性，需注明窗口与超时策略"
    else:
        out["p95_label"] = "P95"
        out["display"] = ">=100 个样本：P95 仍需注明窗口与超时策略"
    return out


def min_samples_for_one_sided_lower(target_lower: float, z: float = 1.6448536269514722) -> int:
    """零失败理想条件下，单侧 95% 精确下界 >= target_lower 所需最少样本：
    下界 = 0.05^(1/n) => n = ln(0.05)/ln(target_lower)。"""
    if target_lower <= 0 or target_lower >= 1:
        raise ValueError("target_lower 必须在 (0,1)")
    return int(math.ceil(math.log(0.05) / math.log(target_lower)))
