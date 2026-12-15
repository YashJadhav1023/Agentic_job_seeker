"""Remember explicit candidate answers without sharing employer-specific answers across companies.

Stable candidate facts are reusable. Other questions, including consent, eligibility and motivation, are scoped to
the company that asked them. Legacy answers are migrated without discarding their IDs or answer history.
"""
from __future__ import annotations

import json
import re

import core
from screening_answers import skill_question, number

_TABLE = """CREATE TABLE IF NOT EXISTS form_qa(
  id INTEGER PRIMARY KEY, qkey TEXT UNIQUE, question TEXT, options TEXT, answer TEXT, company TEXT, seen INTEGER DEFAULT 1,
  asked_at TEXT, answered_at TEXT, scope TEXT NOT NULL DEFAULT '')"""

_CONTEXTUAL = re.compile(r"company|employer|\bus\b|\bour\b|this (role|job|position)|why |consent|agree|privacy|terms|"
                         r"authori[sz]|eligible|permit|visa|sponsor|citizen|relocat|shift|travel|previously|ever worked|"
                         r"certif|declare|confirm|background|criminal|disclos|conflict|non.?compete", re.I)
_CANDIDATE_FACT = re.compile(r"^(?:(?:what (?:is|are)|your|please (?:enter|provide)) )?(?:"
                            r"(?:first|last|full|given|family) name|name|e ?mail(?: address)?|phone(?: number)?|"
                            r"mobile(?: number)?|(?:linkedin|github|portfolio)(?: (?:profile|url|link))?|"
                            r"notice period|(?:current|expected|desired) (?:ctc|salary)|"
                            r"(?:total |overall |relevant )?experience|years of experience|"
                            r"(?:highest )?(?:education|qualification|degree)|university|college|graduation year|"
                            r"year of (?:passing|graduation)|(?:c?gpa)|(?:current )?(?:city|location)|"
                            r"state|country|postal code|skills)(?:\b|$)", re.I)


def key(question: str) -> str:
    q = re.sub(r"[^a-z0-9+#]+", " ", str(question or "").lower().split("|")[0])
    return re.sub(r"\s+", " ", q).strip()[:200]


def scope_for(question: str, company: str = "") -> str:
    if skill_question(question):
        return ""
    q = key(question)
    if re.fullmatch(r"(?:do you have|have you got) a valid passport", q):
        return ""  # possession of a passport is a candidate fact, not permission to work for an employer
    if not _CONTEXTUAL.search(q) and _CANDIDATE_FACT.match(q):
        return ""
    return key(company) or "__unknown_company__"


def answer_key(question: str) -> str:
    """All equivalent skill-amount questions share one key, including aliases."""
    skill = skill_question(question)
    return "skill experience years:" + skill if skill else key(question)


def _storage_key(question: str, company: str = "") -> tuple[str, str]:
    scope = scope_for(question, company)
    return (answer_key(question) + ("\x1f" + scope if scope else ""), scope)


def _db():
    c = core.db()
    c.execute(_TABLE)
    if "scope" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
        # Acquire the SQLite write lock before checking again; concurrent workers can migrate safely.
        c.execute("BEGIN IMMEDIATE")
        if "scope" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
            c.execute("ALTER TABLE form_qa ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
            for row in c.execute("SELECT id,question,company FROM form_qa").fetchall():
                stored, scope = _storage_key(row["question"], row["company"])
                c.execute("UPDATE form_qa SET qkey=?,scope=? WHERE id=?", (stored, scope, row["id"]))
    return c


def answers(company: str = "") -> dict:
    """Answers permitted for this company; omitting company returns stable candidate facts only."""
    company_scope = key(company)
    with _db() as c:
        rows = c.execute("SELECT question,answer FROM form_qa WHERE answer IS NOT NULL AND answer<>'' "
                         "AND (scope='' OR (?<>'' AND scope=?)) ORDER BY scope", (company_scope, company_scope))
        return {answer_key(r["question"]): r["answer"] for r in rows
                if not skill_question(r["question"]) or number(r["answer"], 50) is not None}


def claim_skill_question(question: str, company: str = "") -> bool:
    """Atomically register a missing skill question before asking the user once."""
    skill = skill_question(question)
    if not skill:
        return False
    canonical = f"Skill experience years: {skill}"
    k, scope = _storage_key(canonical, company)
    with _db() as c:
        return bool(c.execute("INSERT OR IGNORE INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                              (k, canonical, "[]", "", core.now_iso(), scope)).rowcount)


def record_unanswered(question: str, options: list, company: str = "") -> None:
    skill = skill_question(question)
    if skill:
        question, options, company = f"Skill experience years: {skill}", [], ""
    k, scope = _storage_key(question, company)
    if len(key(question)) < 3:
        return
    inserted = False
    with _db() as c:
        if c.execute("UPDATE form_qa SET seen=seen+1 WHERE qkey=?", (k,)).rowcount:
            return
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                  (k, str(question)[:300], json.dumps([str(o)[:120] for o in (options or [])][:30]), str(company)[:120], core.now_iso(), scope))
        inserted = True
    if inserted:
        try:
            import notify
            opts_str = f" (Options: {', '.join(options[:4])})" if options else ""
            comp_str = f" for {company}" if company else ""
            notify.telegram(core.load_profile(),
                            f"❓ Missing Candidate Field{comp_str}:\n"
                            f"\"{question}\"{opts_str}\n\n"
                            f"Save your answer in the app (All Tools > form_questions). Employer-specific answers stay with this company.")
        except Exception:
            pass


def pending() -> list:
    with _db() as c:
        rows = c.execute("SELECT * FROM form_qa WHERE answer IS NULL OR answer='' ORDER BY seen DESC, id").fetchall()
    return [dict(r, options=json.loads(r["options"] or "[]")) for r in rows]


def all_questions() -> list:
    with _db() as c:
        rows = c.execute("SELECT * FROM form_qa ORDER BY id DESC").fetchall()
    return [dict(r, options=json.loads(r["options"] or "[]")) for r in rows]


def save_answer(qid: int, answer: str) -> bool:
    answer = str(answer or "").strip()[:1000]
    if not answer:
        raise ValueError("answer is empty")
    with _db() as c:
        row = c.execute("SELECT question FROM form_qa WHERE id=?", (qid,)).fetchone()
        if row and skill_question(row["question"]) and number(answer, 50) is None:
            raise ValueError("Skill experience must be a number between 0 and 50 years")
        return bool(c.execute("UPDATE form_qa SET answer=?, answered_at=? WHERE id=?", (answer, core.now_iso(), qid)).rowcount)


def remember(question: str, answer: str, company: str = "") -> None:
    """Save an answer the user typed while a form was waiting (the question may or may not have been seen before)."""
    skill = skill_question(question)
    if skill:
        if number(answer, 50) is None:
            raise ValueError("Skill experience must be a number between 0 and 50 years")
        question, company = f"Skill experience years: {skill}", ""
    k, scope = _storage_key(question, company)
    answer = str(answer or "").strip()[:1000]
    if len(key(question)) < 3 or not answer:
        return
    with _db() as c:
        if not c.execute("UPDATE form_qa SET answer=?, answered_at=? WHERE qkey=?", (answer, core.now_iso(), k)).rowcount:
            c.execute("INSERT INTO form_qa(qkey,question,options,answer,company,asked_at,answered_at,scope) VALUES(?,?,?,?,?,?,?,?)",
                      (k, str(question)[:300], "[]", answer, str(company)[:120], core.now_iso(), core.now_iso(), scope))
