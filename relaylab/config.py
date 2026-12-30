"""全局配置：路径、常量、运行参数。"""
from __future__ import annotations

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = APP_ROOT / "data"


def data_dir() -> Path:
    d = Path(os.environ.get("RELAYLAB_DATA", str(DEFAULT_DATA_DIR)))
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "relaylab.sqlite3"


def reports_dir() -> Path:
    d = data_dir() / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


# 默认本机监听地址：仅回环，禁止对外暴露
HOST = "127.0.0.1"
PORT = int(os.environ.get("RELAYLAB_PORT", "8787"))

# 操作令牌环境变量名（CSRF / 操作鉴权）
OP_TOKEN_ENV = "RELAYLAB_OP_TOKEN"

# 指标显示约定（计划 §5.1）
P95_MIN_SAMPLES = 20      # 少于 20 个同类成功样本只展示单次值与中位数
P95_EXPLORATORY_MAX = 99  # 20-99 为探索性 P95；>=100 仍需注明窗口与超时策略

# 调度默认参数（计划 §4.2）
DEFAULT_INTERVAL_SEC = 4.0        # 同一目标串行间隔 3-5 秒
DEFAULT_CONNECT_TIMEOUT = 10.0
DEFAULT_FIRST_CONTENT_TIMEOUT = 60.0
DEFAULT_IDLE_TIMEOUT = 30.0
DEFAULT_HARD_TIMEOUT = 180.0
DEFAULT_BATCH_DEADLINE = 3600.0
DEFAULT_CONSECUTIVE_FAIL_PAUSE = 3  # 连续 3 次超时或服务端错误暂停该型号

# 允许的上游协议
PROTOCOLS = ("chat", "gemini", "responses", "messages")

PROTOCOL_LABELS = {
    "chat": "OpenAI Chat Completions",
    "gemini": "Gemini GenerateContent（原生）",
    "responses": "OpenAI Responses",
    "messages": "Anthropic Messages",
}

# 历史复算默认数据源（验收清单 A 组引用）
DEFAULT_HISTORY_SOURCE = Path(os.environ.get(
    "RELAYLAB_HISTORY_SOURCE", str(data_dir() / "test_results.json")
))
