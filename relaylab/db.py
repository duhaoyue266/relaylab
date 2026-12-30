"""SQLite 存储层：建表、连接、通用读写辅助。"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from typing import Any, Iterator

from . import config

_INIT_LOCK = threading.Lock()
_INITIALIZED = False

TZ_CN = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(TZ_CN).isoformat(timespec="milliseconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rule_set_id TEXT NOT NULL,
  version TEXT NOT NULL,
  kind TEXT NOT NULL,
  name TEXT NOT NULL,
  effective_from TEXT,
  content_json TEXT NOT NULL,
  source_url TEXT,
  reason TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(rule_set_id, version)
);

CREATE TABLE IF NOT EXISTS channels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL,
  group_name TEXT NOT NULL DEFAULT 'default',
  protocol TEXT NOT NULL,
  base_url TEXT NOT NULL,
  credential_ref TEXT,
  declared_model TEXT NOT NULL,
  aliases_json TEXT NOT NULL DEFAULT '[]',
  allow_fallback INTEGER NOT NULL DEFAULT 0,
  price_json TEXT NOT NULL DEFAULT '{}',
  required_caps_json TEXT NOT NULL DEFAULT '[]',
  is_simulation INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel_id INTEGER,
  code TEXT NOT NULL,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'planned',
  rule_version TEXT,
  package_json TEXT NOT NULL DEFAULT '{}',
  plan_json TEXT NOT NULL DEFAULT '{}',
  budget_json TEXT NOT NULL DEFAULT '{}',
  criteria_json TEXT NOT NULL DEFAULT '{}',
  parent_batch_id INTEGER,
  notes TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL,
  model TEXT NOT NULL,
  protocol TEXT NOT NULL,
  task_type TEXT NOT NULL,
  title TEXT NOT NULL,
  weight REAL NOT NULL DEFAULT 1.0,
  seed INTEGER,
  spec_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending',
  started_at TEXT,
  finished_at TEXT,
  interrupted_by TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS steps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL,
  batch_id INTEGER NOT NULL,
  step_index INTEGER NOT NULL,
  name TEXT NOT NULL,
  depends_on INTEGER,
  request_spec_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending',
  max_attempts INTEGER NOT NULL DEFAULT 1,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  step_id INTEGER NOT NULL,
  task_id INTEGER NOT NULL,
  batch_id INTEGER NOT NULL,
  attempt_index INTEGER NOT NULL DEFAULT 1,
  is_retry INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending',
  started_at TEXT,
  ended_at TEXT,
  http_status INTEGER,
  error TEXT,
  error_kind TEXT,
  terminal_state TEXT,
  latency_ms REAL,
  ttft_ms REAL,
  first_event_ms REAL,
  headers_json TEXT NOT NULL DEFAULT '{}',
  usage_json TEXT,
  request_id_code TEXT,
  response_digest TEXT,
  stream_events_json TEXT,
  cost_estimate REAL,
  cost_status TEXT,
  positive INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER NOT NULL,
  ts_ms REAL,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS assertions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER,
  task_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  passed INTEGER NOT NULL DEFAULT 0,
  expected_json TEXT,
  actual_json TEXT,
  rule_ref TEXT,
  note TEXT
);

CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL,
  severity TEXT NOT NULL,
  code TEXT NOT NULL,
  title TEXT NOT NULL,
  detail TEXT,
  evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS history_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  time TEXT,
  method TEXT,
  path TEXT,
  status INTEGER,
  ms REAL,
  error TEXT,
  error_kind TEXT,
  is_generation INTEGER NOT NULL DEFAULT 0,
  model_requested TEXT,
  model_returned TEXT,
  terminal_state TEXT,
  usage_json TEXT,
  ttft_ms REAL,
  match INTEGER,
  done INTEGER,
  markers_json TEXT,
  finish_reason TEXT,
  raw_json TEXT NOT NULL,
  normalized_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS import_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sha256 TEXT NOT NULL,
  source_name TEXT NOT NULL,
  record_count INTEGER NOT NULL,
  batch_id INTEGER,
  imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_cards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  currency TEXT NOT NULL DEFAULT 'USD',
  effective_from TEXT,
  prices_json TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER,
  provider TEXT,
  ref TEXT,
  amount REAL NOT NULL,
  currency TEXT NOT NULL DEFAULT 'USD',
  status TEXT NOT NULL DEFAULT 'pending',
  matched_attempt_id INTEGER,
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER,
  target_type TEXT NOT NULL,
  target_id TEXT,
  author TEXT,
  verdict TEXT NOT NULL,
  reason TEXT,
  original_json TEXT,
  new_json TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS monitor_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel_id INTEGER NOT NULL,
  model TEXT NOT NULL,
  interval_min INTEGER NOT NULL DEFAULT 30,
  max_calls INTEGER NOT NULL DEFAULT 48,
  budget REAL,
  expires_at TEXT,
  enabled INTEGER NOT NULL DEFAULT 0,
  last_run TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verdicts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL,
  verdict TEXT NOT NULL,
  rule_hits_json TEXT NOT NULL DEFAULT '[]',
  evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  summary TEXT,
  created_at TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    global _INITIALIZED
    with _INIT_LOCK:
        if _INITIALIZED:
            return
        conn = _connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _INITIALIZED = True


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    init_db()
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    return d


def jloads(s: str | None, default: Any = None) -> Any:
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except Exception:
        return default


def jdumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def insert(conn: sqlite3.Connection, table: str, data: dict[str, Any]) -> int:
    keys = list(data.keys())
    placeholders = ",".join("?" for _ in keys)
    sql = f"INSERT INTO {table} ({','.join(keys)}) VALUES ({placeholders})"
    cur = conn.execute(sql, [data[k] for k in keys])
    return int(cur.lastrowid)


def update(conn: sqlite3.Connection, table: str, row_id: int, data: dict[str, Any]) -> None:
    if not data:
        return
    sets = ",".join(f"{k}=?" for k in data.keys())
    sql = f"UPDATE {table} SET {sets} WHERE id=?"
    conn.execute(sql, [*data.values(), row_id])
