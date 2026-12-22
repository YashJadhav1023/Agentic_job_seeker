"""Shared circuit breaker and daily usage metrics for the LLM layer. Stdlib only.

State lives in the hub SQLite database (`core.DB_PATH`), so every worker process sees the same breaker. All transitions
run inside `BEGIN IMMEDIATE`, which makes "who gets the single half-open probe" an atomic decision across processes.

Only numbers and fixed category words are stored: never a prompt, a model reply, an error message or a credential.

Breaker states: closed -> open (after `threshold` consecutive transient failures) -> half_open (one caller wins the
probe once the cooldown passes) -> closed on probe success, or open again on probe failure.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime

import core

PROBE_STALE_SEC = 180.0  # a probe that never reported back (crashed worker) is replaced after this long
MAX_COOLDOWN_SEC = 3600.0
# USD per 1M tokens (input, output). Local models cost nothing; unknown models cost 0 unless the profile sets rates.
PRICES = {"openai/gpt-oss-120b": (0.15, 0.60), "openai/gpt-oss-20b": (0.075, 0.30)}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_breaker(
  name TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'closed', failures INTEGER NOT NULL DEFAULT 0,
  open_until REAL NOT NULL DEFAULT 0, probe_started REAL NOT NULL DEFAULT 0, last_kind TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS llm_metrics(
  day TEXT NOT NULL, role TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
  prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
  est_cost_usd REAL NOT NULL DEFAULT 0, PRIMARY KEY(day, role));
"""
_ready: set = set()


def _conn() -> sqlite3.Connection:
    c = core.db()
    key = str(core.DB_PATH)
    if key not in _ready:
        c.executescript(_SCHEMA)
        _ready.add(key)
    return c


def _begin(c: sqlite3.Connection) -> None:
    c.commit()
    c.execute("BEGIN IMMEDIATE")


def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- circuit breaker
def acquire_gate(name: str, now: float | None = None, stale_sec: float | None = None) -> tuple[str, float]:
    """-> (gate, probe_token). gate is 'closed', 'probe', or 'open'."""
    now = time.time() if now is None else now
    stale = max(PROBE_STALE_SEC, _num(stale_sec, PROBE_STALE_SEC))
    with _conn() as c:
        _begin(c)
        r = c.execute("SELECT state, open_until, probe_started FROM llm_breaker WHERE name=?", (name,)).fetchone()
        if not r or r["state"] == "closed":
            return "closed", 0.0
        if r["state"] == "open":
            if now < r["open_until"]:
                return "open", 0.0
        elif now - r["probe_started"] < stale:  # half_open with a live probe in flight
            return "open", 0.0
        c.execute("UPDATE llm_breaker SET state='half_open', probe_started=? WHERE name=?", (now, name))
        return "probe", now


def acquire(name: str, now: float | None = None) -> str:
    """-> "closed" (call normally), "probe" (this caller is the single recovery probe) or "open" (skip the provider)."""
    return acquire_gate(name, now=now)[0]


def record_success(name: str, *, gate: str = "closed", probe_token: float | None = None) -> None:
    with _conn() as c:
        _begin(c)
        if gate == "probe":
            if probe_token is not None:
                c.execute(
                    "UPDATE llm_breaker SET state='closed', failures=0, open_until=0, probe_started=0, last_kind='' "
                    "WHERE name=? AND state='half_open' AND probe_started=?",
                    (name, probe_token),
                )
            else:
                c.execute(
                    "UPDATE llm_breaker SET state='closed', failures=0, open_until=0, probe_started=0, last_kind='' "
                    "WHERE name=? AND state='half_open'",
                    (name,),
                )
        else:
            # Never let a late response started while closed clobber an open breaker or active probe.
            c.execute(
                "INSERT INTO llm_breaker(name) VALUES(?) ON CONFLICT(name) DO UPDATE "
                "SET state='closed', failures=0, open_until=0, probe_started=0, last_kind='' "
                "WHERE llm_breaker.state='closed'",
                (name,),
            )


def record_failure(name: str, threshold: int, cooldown: float, kind: str = "error",
                   retry_after: float | None = None, now: float | None = None,
                   probe_token: float | None = None, gate: str | None = None) -> str:
    """Count one transient failure. Returns the resulting state. A failed probe re-opens at once."""
    now = time.time() if now is None else now
    cooldown = min(MAX_COOLDOWN_SEC, max(_num(cooldown, 60.0), _num(retry_after, 0.0) if retry_after else 0.0))
    deadline = now + cooldown
    with _conn() as c:
        _begin(c)
        c.execute("INSERT OR IGNORE INTO llm_breaker(name) VALUES(?)", (name,))
        r = c.execute("SELECT state, failures, open_until, probe_started FROM llm_breaker WHERE name=?", (name,)).fetchone()
        if r["state"] == "half_open" and (gate == "closed" or (probe_token is not None and r["probe_started"] != probe_token)):
            return r["state"]
        failures = int(r["failures"]) + 1
        if r["state"] == "open":
            keep_until = max(float(r["open_until"] or 0.0), deadline)
            c.execute("UPDATE llm_breaker SET failures=?, open_until=?, last_kind=? WHERE name=?",
                      (failures, keep_until, str(kind)[:20], name))
            return "open"
        if r["state"] == "half_open" or failures >= max(1, int(threshold)):
            c.execute("UPDATE llm_breaker SET state='open', failures=?, open_until=?, probe_started=0, last_kind=? "
                      "WHERE name=?", (failures, deadline, str(kind)[:20], name))
            return "open"
        c.execute("UPDATE llm_breaker SET failures=?, last_kind=? WHERE name=?", (failures, str(kind)[:20], name))
        return r["state"]


def breaker_state(name: str) -> dict:
    try:
        with _conn() as c:
            r = c.execute("SELECT state, failures, open_until, last_kind FROM llm_breaker WHERE name=?", (name,)).fetchone()
    except Exception:  # noqa: BLE001
        r = None
    return dict(r) if r else {"state": "closed", "failures": 0, "open_until": 0, "last_kind": ""}


# ---------------------------------------------------------------- daily metrics
def _day() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def cost_usd(model: str, prompt_tokens: int, completion_tokens: int, role: str, cfg: dict | None = None) -> float:
    cfg = cfg or {}
    if role == "fallback":  # the fallback is a local model: free unless it is a priced hosted model
        return sum(n * p for n, p in zip((prompt_tokens, completion_tokens), PRICES.get(str(model or ""), (0.0, 0.0)))) / 1_000_000
    if cfg.get("cost_per_1m_input") is not None or cfg.get("cost_per_1m_output") is not None:
        pin, pout = _num(cfg.get("cost_per_1m_input"), 0.0), _num(cfg.get("cost_per_1m_output"), 0.0)
    else:
        pin, pout = PRICES.get(str(model or ""), (0.0, 0.0))
    return (prompt_tokens * pin + completion_tokens * pout) / 1_000_000


def record_metrics(role: str, *, requests: int = 0, failures: int = 0, prompt_tokens: int = 0,
                   completion_tokens: int = 0, cost: float = 0.0) -> None:
    role = "fallback" if role == "fallback" else "primary"
    try:
        with _conn() as c:
            _begin(c)
            c.execute("INSERT OR IGNORE INTO llm_metrics(day, role) VALUES(?,?)", (_day(), role))
            c.execute("UPDATE llm_metrics SET requests=requests+?, failures=failures+?, prompt_tokens=prompt_tokens+?, "
                      "completion_tokens=completion_tokens+?, est_cost_usd=est_cost_usd+? WHERE day=? AND role=?",
                      (max(0, int(requests)), max(0, int(failures)), max(0, int(prompt_tokens)),
                       max(0, int(completion_tokens)), max(0.0, float(cost)), _day(), role))
    except Exception:  # noqa: BLE001 - metrics must never break a model call
        pass


def metrics_today() -> dict:
    out = {"primary": {}, "fallback": {}}
    fields = ("requests", "failures", "prompt_tokens", "completion_tokens", "est_cost_usd")
    try:
        with _conn() as c:
            rows = c.execute("SELECT * FROM llm_metrics WHERE day=?", (_day(),)).fetchall()
    except Exception:  # noqa: BLE001
        rows = []
    for role in out:
        out[role] = {f: 0 for f in fields}
    for r in rows:
        out[r["role"]] = {f: r[f] for f in fields}
    return out
