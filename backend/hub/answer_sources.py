"""Where each answer on a form came from: his profile, a saved answer, a rule of his, the Master Prompt, the AI or himself just now.

Kept for 30 days, one row for each question of a job, and never the question or the answer: only the source, the kind of question
("notice_period") and a short hash that keeps one question from being counted twice.

The form filler keeps what decide() noted in d["said_by"] = (note, ask.source) and calls filled() when the box really took the answer."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta

import core

SOURCES = ("profile", "saved_answer", "rule", "master_prompt", "ai", "owner")
KEEP_DAYS = 30
_GIVEN = ("fill", "select", "choose", "check", "uncheck")
_TABLE = """CREATE TABLE IF NOT EXISTS answer_source(
  key TEXT PRIMARY KEY, at TEXT NOT NULL, job_id INTEGER, flow TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, topic TEXT NOT NULL DEFAULT '')"""


def of_fact(asked, F: dict, job: dict | None) -> str:
    """Which store decided a stored fact: take one away and see whether the answer stays."""
    from question_meaning import fact_for
    job = job or {}

    def said(facts: dict):
        fact = fact_for(asked, facts, job)
        return None if fact is None else (fact.type, fact.value, fact.unit)
    now = said(F)
    if now is None:
        return "profile"
    if F.get("answer_rules") and said({**F, "answer_rules": {}}) != now:
        return "rule"
    if F.get("before_master") and said({**F, **F["before_master"]}) != now:
        return "master_prompt"
    return "profile"


def classify(d: dict, F: dict, job: dict | None, note: str, ask=None) -> str:
    """The source of what career_apply_decide.decide() answered, from its note."""
    from career_apply_decide import _once_key, decide
    import question_meaning as qm
    note = str(note or "").lower()
    if (F.get("_only_here") or {}).get(_once_key(d)) or note in ("typed by you for this form", "owner answer for this box"):
        return "owner"
    if note.startswith("llm"):
        return getattr(ask, "source", "") or "ai"
    if "saved answer" in note or note.startswith("saved "):
        return "saved_answer"
    if "declined" in note or "opt-in" in note:
        return "rule"
    try:
        if F.get("answer_rules") and decide(d, F, job or {})[:2] != decide(d, {**F, "answer_rules": {}}, job or {})[:2]:
            return "rule"  # some rules choose between the offered answers, not the fact
        return of_fact(qm.understand(d, job or {}), F, job)
    except Exception as exc:  # noqa: BLE001 - a statistic must never stop an application
        logging.getLogger(__name__).info("answer source unknown: %s", type(exc).__name__)
        return "profile"


def filled(d: dict, act: str, F: dict, job: dict | None, flow: str = "career") -> None:
    """A box took its answer: find out where it came from and remember that. Never raises."""
    if act not in _GIVEN:
        return
    try:
        note, model = (*(d.get("said_by") or ()), "", "")[:2]
        source = model or "ai" if str(note).lower().startswith("llm") else classify(d, F, job, note)
    except Exception as exc:  # noqa: BLE001 - a statistic must never stop an application
        logging.getLogger(__name__).info("answer source unknown: %s", type(exc).__name__)
        return
    record(d, act, source, job, flow)


def record(d: dict, act: str, source: str, job: dict | None, flow: str = "career") -> None:
    """Remember where the answer in this box came from. Asked again on the same job, the last source counts."""
    if act not in _GIVEN or source not in SOURCES:
        return
    try:
        import question_meaning as qm
        job = job or {}
        topic = qm.understand(d, job).topic or "other"
        own = "|".join(str(x or "").strip().casefold() for x in (job.get("id") or job.get("url"), d.get("section"), d.get("entry"), d.get("parent"), d.get("label")))
        now = datetime.now()
        with core.db() as c:
            c.execute(_TABLE)
            c.execute("INSERT OR REPLACE INTO answer_source(key,at,job_id,flow,source,topic) VALUES(?,?,?,?,?,?)",
                      (hashlib.sha256(own.encode()).hexdigest()[:24], now.isoformat(timespec="seconds"), job.get("id") if type(job.get("id")) is int else None, flow[:20], source, topic[:40]))
            c.execute("DELETE FROM answer_source WHERE at<?", ((now - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"),))
    except Exception as exc:  # noqa: BLE001 - a statistic must never stop an application
        logging.getLogger(__name__).info("answer source not kept: %s", type(exc).__name__)


def shares(days: int = KEEP_DAYS) -> dict:
    """{"days", "total", "jobs", "sources": [{"source", "count", "percent"}], "asked_most": [{"topic", "count"}]}. Every source is
    listed, also with 0. asked_most: what he still had to type himself, most often first."""
    days = max(1, min(KEEP_DAYS, int(days)))
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    with core.db() as c:
        c.execute(_TABLE)
        counts = {r[0]: r[1] for r in c.execute("SELECT source,COUNT(*) FROM answer_source WHERE at>=? GROUP BY source", (since,))}
        jobs = c.execute("SELECT COUNT(DISTINCT job_id) FROM answer_source WHERE at>=?", (since,)).fetchone()[0]
        typed = [{"topic": r[0], "count": r[1]} for r in c.execute(
            "SELECT topic,COUNT(*) FROM answer_source WHERE at>=? AND source='owner' GROUP BY topic ORDER BY 2 DESC,1 LIMIT 10", (since,))]
    total = sum(counts.values())
    return {"days": days, "total": total, "jobs": jobs, "asked_most": typed,
            "sources": [{"source": s, "count": counts.get(s, 0), "percent": round(100 * counts.get(s, 0) / total, 1) if total else 0.0} for s in SOURCES]}


def routes(app, auth) -> None:
    """GET /api/v1/answer-sources?days=1..30"""
    from fastapi import Query

    @app.get("/api/v1/answer-sources", dependencies=auth)
    def get_answer_sources(days: int = Query(KEEP_DAYS, ge=1, le=KEEP_DAYS)):
        return shares(days)
