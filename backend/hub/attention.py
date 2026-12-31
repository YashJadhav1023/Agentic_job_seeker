"""Human help during unattended runs: logins (Workday, Deloitte, ...) and "are you human" checks (Naukri).

The bot never tries to get past such a check itself. Instead it:
  1. records a request (DB table `attention`) and pushes a phone notification (Telegram and/or ntfy) with a link;
  2. the link (signed, valid only while the request is open) opens the server's remote browser, where the bot's own
     window is waiting on the page that needs the user;
  3. the bot polls the page; once the login / check is gone it continues, else it gives up after the timeout.

Form questions wait in one FIFO queue across all processes (same DB): one form at a time. A form that already shows several
open questions asks them together (ask_values), with one shared deadline.

Settings (profile.yaml):
  human_help: {enabled: true, wait_minutes: 15, question_grace_seconds: 3, question_queue_seconds: 600,
               repeat_question_minutes: 60}
  notifications: {ntfy_topic: "<long random topic>", ntfy_server: "https://ntfy.sh", telegram_chat_id: ...}
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import threading
import time
from datetime import datetime

import core

DEFAULTS = {"enabled": True, "wait_minutes": 15}
VALUE_KINDS = ("otp", "question")  # the user types a value in the app instead of working in the remote browser
BROWSER_KINDS = ("login", "human_check")  # the user works in the remote browser
# A signed link is good for one purpose only: an answer link never opens the remote browser, and the reverse.
_PURPOSE_KINDS = {"answer": VALUE_KINDS, "browser": BROWSER_KINDS}
_SIG_RX = re.compile(r"[0-9a-f]{64}")
# The canonical question key and expected answer of the form question being asked right now (set by _ask_missing).
_QUESTION_META = contextvars.ContextVar("attention_question_meta", default=None)


class _Released(str):
    """ask_value's result when the caller's own check says that a saved answer fills the field now."""


RELEASED = _Released("answered elsewhere")
# The queue ticket of the caller whose turn it is (set by _question_turn, read by request).
_TICKET = contextvars.ContextVar("attention_queue_ticket", default=None)
QUESTION_GRACE_SEC = 3.0  # pause between a displayed question closing and the next one opening
QUESTION_QUEUE_SEC = 600.0  # longest wait for a turn (owner_wait pauses the job deadline for up to 600s)
QUEUE_POLL_SEC = 0.5
QUEUE_STALE_SEC = 90.0  # no heartbeat for this long: the worker is gone
MAX_NOTIFY_ATTEMPTS = 10
NOTIFY_BACKOFF_BASE = 5.0
NOTIFY_BACKOFF_MAX = 60.0
NOTIFY_SENDING_STALE_SEC = 60.0
_CLAIMABLE_SQL = (
    "status='open' AND notified=0 AND expires>? "
    "AND (notify_state='' "
    "  OR (notify_state='failed' AND notify_attempts<? AND notify_next<=?) "
    "  OR (notify_state='sending' AND notify_attempts<? AND notify_started<=?))"
)
_TABLE = """CREATE TABLE IF NOT EXISTS attention(
  id INTEGER PRIMARY KEY, kind TEXT, site TEXT, url TEXT, job TEXT, reason TEXT, status TEXT DEFAULT 'open',
  created REAL, expires REAL, resolved_at TEXT, notified INTEGER DEFAULT 0, value TEXT,
  notify_state TEXT DEFAULT '', notify_attempts INTEGER DEFAULT 0, notify_next REAL DEFAULT 0, notify_started REAL DEFAULT 0)"""
# Question queue: no question text, job or answer is stored here. AUTOINCREMENT: a removed ticket id is never reused.
_QUEUE_TABLES = (
    "CREATE TABLE IF NOT EXISTS attention_queue("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT DEFAULT '', heartbeat REAL, rid INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS attention_gate(id INTEGER PRIMARY KEY, closed REAL)",
)


class _TurnLost(Exception):
    """This caller's queue ticket was removed before its question could be opened."""


def cfg(profile: dict | None = None) -> dict:
    p = profile if profile is not None else core.load_profile()
    c = dict(DEFAULTS)
    c.update((p or {}).get("human_help") or {})
    return c


def available(profile: dict | None = None) -> bool:
    """Human help works only with a display the remote browser shows (the server's Xvfb) and when it is switched on."""
    return bool(cfg(profile).get("enabled")) and bool(os.environ.get("DISPLAY"))


def _db():
    c = core.db()
    c.execute("PRAGMA secure_delete=ON")  # a code or id the owner typed is overwritten in the file when it is removed
    c.execute(_TABLE)
    for ddl in _QUEUE_TABLES:
        c.execute(ddl)
    cols = {r[1] for r in c.execute("PRAGMA table_info(attention)")}
    for col, ddl in (
        ("value", "TEXT"),  # DBs created before answers existed
        ("notify_state", "TEXT DEFAULT ''"),
        ("notify_attempts", "INTEGER DEFAULT 0"),
        ("notify_next", "REAL DEFAULT 0"),
        ("notify_started", "REAL DEFAULT 0"),
        ("late_answered", "INTEGER DEFAULT 0"),  # a late answer was saved from this request (once)
        ("qkey", "TEXT DEFAULT ''"),  # question: the canonical form_qa question (not the display prompt)
        ("expect", "TEXT DEFAULT ''"),  # question: JSON {"max": n} or {"choices": [...]}, checked on a late answer
        ("notify_channels", "TEXT DEFAULT ''"),  # channels that already accepted the alert, comma separated
        ("location", "TEXT NOT NULL DEFAULT ''"),  # question: job location, so a late answer keeps its country scope
        ("run_id", "TEXT DEFAULT ''"),  # worker run waiting on this request (used to expire abandoned waits)
        ("has_image", "INTEGER DEFAULT 0"),  # 1 while a captcha block PNG is stored on disk for this open request
        ("qtype", "TEXT DEFAULT ''"),  # '' | 'captcha' | 'checkbox_group' | 'radio'
        ("ticket", "INTEGER DEFAULT 0"),  # question: the queue turn it was shown under (one form may show several)
    ):
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE attention ADD COLUMN {col} {ddl}")
            except sqlite3.OperationalError as e:  # another process added it between the read and the ALTER
                if "duplicate column" not in str(e).lower():
                    raise
    return c


def _key() -> bytes:
    t = os.environ.get("JOBHUB_API_TOKEN", "")
    if len(t) < 32:
        raise RuntimeError("JOBHUB_API_TOKEN must be set (>= 32 chars)")
    return t.encode()


def sign(rid: int, expires: float, purpose: str) -> str:
    """purpose: answer (otp / question answer page) | browser (remote browser for login / human_check)."""
    if purpose not in _PURPOSE_KINDS:
        raise ValueError("purpose must be answer or browser")
    return hmac.new(_key(), f"attention|{purpose}|{rid}|{int(expires)}".encode(), hashlib.sha256).hexdigest()


def sig_ok(r: dict | None, k: str, purpose: str) -> bool:
    """k is this row's signature for `purpose`, and the row's kind fits that purpose. A malformed k is just wrong."""
    if not r or r["kind"] not in _PURPOSE_KINDS.get(purpose, ()) or not isinstance(k, str) or not _SIG_RX.fullmatch(k):
        return False
    try:
        return hmac.compare_digest(k, sign(r["id"], r["expires"], purpose))
    except RuntimeError:
        return False


def link_ok(rid: int, k: str, purpose: str) -> bool:
    """A notification link is valid only for its purpose and while its request is open and not expired."""
    r = get(rid)
    if not r or r["status"] != "open" or r["expires"] < time.time():
        return False
    return sig_ok(r, k, purpose)


def open_link(rid: int) -> str:
    import browser_access
    r = get(rid)
    origin = browser_access.public_origin()
    if not r or not origin or r["kind"] not in BROWSER_KINDS:
        return ""
    return f"{origin}/api/v1/attention/open?id={rid}&k={sign(rid, r['expires'], 'browser')}"


def answer_link(rid: int) -> str:
    """Signed link to the small answer page for an otp / question request ("" without a public origin)."""
    import browser_access
    r = get(rid)
    origin = browser_access.public_origin()
    if not r or not origin or r["kind"] not in VALUE_KINDS:
        return ""
    return f"{origin}/api/v1/attention/answer?id={rid}&k={sign(rid, r['expires'], 'answer')}"


def get(rid: int):
    with _db() as c:
        row = c.execute("SELECT * FROM attention WHERE id=?", (rid,)).fetchone()
    return dict(row) if row else None


def _image_dir():
    from pathlib import Path
    return Path(core.RUNS) / "attention_images"


def image_path(rid: int):
    if type(rid) is not int or rid <= 0:
        raise ValueError("rid must be a positive integer")
    return _image_dir() / f"attn-{rid}.png"


def save_image(rid: int, data: bytes) -> None:
    """Persist a captcha crop PNG (0600 on POSIX) and mark has_image=1."""
    if not data or not isinstance(data, (bytes, bytearray)) or not bytes(data).startswith(b"\x89PNG"):
        return
    d = _image_dir()
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        os.chmod(d, 0o700)
    p = image_path(rid)
    if p.is_symlink():
        raise ValueError("unsafe symlink in attention image path")
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(bytes(data))
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    with _db() as c:
        c.execute("UPDATE attention SET has_image=1 WHERE id=?", (rid,))


def read_image(rid: int) -> bytes | None:
    """Return PNG bytes only while the request is open and not expired."""
    r = get(rid)
    if not r or r.get("status") != "open" or float(r.get("expires") or 0) < time.time() or not r.get("has_image"):
        delete_image(rid)
        return None
    p = image_path(rid)
    if p.is_symlink() or not p.exists():
        return None
    return p.read_bytes()


def delete_image(rid: int) -> None:
    """Best-effort delete of any stored image for `rid` and clear has_image."""
    if type(rid) is not int or rid <= 0:
        return
    try:
        p = image_path(rid)
        if p.exists() or p.is_symlink():
            p.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        with _db() as c:
            c.execute("UPDATE attention SET has_image=0 WHERE id=?", (rid,))
    except Exception:  # noqa: BLE001
        pass


def parse_multi_choices(raw_value: str, options: list) -> list[str] | None:
    """Parse one or more exact options from a JSON array (preferred) or newline/pipe-separated string.
    Never splits on commas because options often contain commas (e.g. '$16,000 to $25,000 per year')."""
    text = str(raw_value or "").strip()
    if not text:
        return None
    valid = {str(o).strip().casefold(): str(o).strip() for o in (options or []) if str(o).strip()}
    if not valid:
        return None
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            return None
        if not isinstance(parsed, list) or not parsed:
            return None
        items = parsed
    elif text.casefold() in valid:
        return [valid[text.casefold()]]
    elif "\n" in text:
        items = [line.strip() for line in text.splitlines() if line.strip()]
    elif " || " in text:
        items = [part.strip() for part in text.split(" || ") if part.strip()]
    else:
        return None
    out: list[str] = []
    seen = set()
    for item in items:
        if not isinstance(item, str):
            return None
        canon = valid.get(item.strip().casefold())
        if canon is None:
            return None
        if canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out or None


UNREAD_SEC = 600  # the bot looks every few seconds: an answer nobody read for this long belongs to a worker that is gone


def _asked_text(r) -> str:
    """The question of a request without its choices."""
    return (r["qkey"] or "").strip() or (r["reason"] or "").partition(" Options: ")[0].strip()


def _group_of(r) -> str:
    try:
        return str(json.loads(r["expect"] or "{}").get("group") or "")
    except (ValueError, AttributeError, TypeError):
        return ""


def _owner_only(r, value: str = "") -> bool:
    """A question for a government id: its answer goes to the form that asks, one time, and is never saved."""
    if r["kind"] != "question" or (r["qtype"] or "") == "captcha":
        return False
    import form_qa
    return form_qa.owner_only(_asked_text(r), value, _group_of(r))


def _hold_once(r, value: str) -> bool:
    import form_qa
    return form_qa.give_once(_asked_text(r), value, row_company(r), r["location"] or "", r["url"] or "")


def _take_once(key: str, site: str, job: str, location: str, url: str, choices=None) -> str | None:
    """A government id the owner typed after this form had stopped waiting: this form gets it now, once."""
    try:
        import form_qa
        return form_qa.take_once(key, row_company({"job": job, "site": site}), location, url, list(choices or []))
    except Exception:  # noqa: BLE001 - then the owner is asked
        return None


def _drop_values(where: str, params: tuple) -> None:
    """Remove answers nobody will read. A government id was saved nowhere else, so its form can still get it when it is retried."""
    with _db() as c:
        rows = [dict(r) for r in c.execute(f"SELECT * FROM attention WHERE value IS NOT NULL AND ({where})", params)]
        for r in rows:
            c.execute("UPDATE attention SET value=NULL WHERE id=?", (r["id"],))
    for r in rows:
        try:
            if _owner_only(r, r["value"]):
                _hold_once(r, r["value"])
        except Exception:  # noqa: BLE001 - the owner is asked again
            pass


def drop_unread() -> None:
    """Regular clean-up by the server: typed values of workers that stopped, and ids no form came back for."""
    old = datetime.fromtimestamp(time.time() - UNREAD_SEC).astimezone().isoformat(timespec="seconds")
    _drop_values("status<>'open' AND resolved_at<?", (old,))
    try:
        import form_qa
        form_qa.drop_old_once()
    except Exception:  # noqa: BLE001 - tried again at the next look
        pass


def pending() -> list:
    now = time.time()
    with _db() as c:
        expired_ids = [
            r[0] for r in c.execute("SELECT id FROM attention WHERE status='open' AND expires<? AND COALESCE(has_image,0)=1", (now,))
        ]
        c.execute("UPDATE attention SET status='expired' WHERE status='open' AND expires<?", (now,))
        rows = [dict(r) for r in c.execute("SELECT * FROM attention WHERE status='open' ORDER BY id DESC")]
    for rid in expired_ids:
        delete_image(rid)
    for row in rows:
        row["reason"] = _display_reason(row)
    return rows


def _display_reason(row):
    """Original labels are kept in the database for late answers and exact option matching."""
    if row.get("kind") == "question" and row.get("expect"):
        import question_english
        try:
            data = json.loads(row["expect"])
            en = data.get("english")
        except (ValueError, AttributeError, TypeError):
            en = ""
        if en:
            return question_english.display(data.get("original") or row["reason"], en)
    return row["reason"]


def _suggestion(row) -> dict:
    """The saved answer this question offers for confirmation ({} for an ordinary question)."""
    try:
        found = json.loads(row.get("expect") or "{}").get("suggest")
    except (ValueError, AttributeError, TypeError):
        found = None
    return found if isinstance(found, dict) else {}


def _alert_question(row) -> str:
    """The question for a phone alert. A saved answer is shown in the app only, never sent to an alert service."""
    asked = _suggestion(row).get("asked")
    if not asked:
        return _display_reason(row)
    return asked + " (you answered a similar question before; confirm it in the app)"


def history(hours: float = 24) -> dict:
    """Counts of requests created in the last `hours`, by status, kind and site. Read-only: an open request past its
    deadline counts as expired even when nothing has swept it yet."""
    now = time.time()
    hours = max(1, min(int(hours), 24 * 90))
    since = now - hours * 3600
    with _db() as c:
        rows = c.execute("SELECT CASE WHEN status='open' AND expires<? THEN 'expired' ELSE status END, kind, site "
                         "FROM attention WHERE created>=?", (now, since)).fetchall()
    out: dict = {"hours": hours, "total": len(rows), "by_status": {}, "by_kind": {}, "by_site": {}}
    for st, kind, site in rows:
        for key, val in (("by_status", st), ("by_kind", kind), ("by_site", site)):
            out[key][val or "?"] = out[key].get(val or "?", 0) + 1
    return out


def resolve(rid: int, status: str = "done") -> bool:
    if status not in ("done", "skipped", "expired"):
        raise ValueError("status must be done, skipped or expired")
    with _db() as c:
        n = c.execute("UPDATE attention SET status=?, resolved_at=? WHERE id=? AND status='open'",
                      (status, core.now_iso(), rid)).rowcount
        row = c.execute("SELECT kind, site FROM attention WHERE id=?", (rid,)).fetchone() if n else None
    if n:
        delete_image(rid)
        if status == "done":
            _resume_platform(row)
    return bool(n)


def _resume_platform(row) -> None:
    """The owner finished a sign-in or human check: a pause that site put on us for it ends now."""
    site = str(row["site"] or "").strip().lower() if row and row["kind"] in ("login", "captcha", "human_check") else ""
    if site not in ("linkedin", "naukri", "indeed"):
        return
    try:
        import autopilot
        for name in (site, site + "_search"):
            autopilot.clear_pause(name)
    except Exception:  # noqa: BLE001 - the request is closed either way; the pause then ends by itself
        pass


MAX_ANSWER = 1000  # the page, the API and this module all use the same length: nothing is cut silently


def too_long(value: str) -> str:
    """Why this answer is refused, in words, or "". A text cut in the middle would go to the employer like that."""
    n = len(str(value or "").strip())
    return f"Your answer has {n} characters; at most {MAX_ANSWER} can be used. Nothing was saved. Shorten it and send it again." if n > MAX_ANSWER else ""


LATE_ANSWER_GRACE_SEC = 24 * 3600  # an answer after the deadline is still remembered, but only for this long, once


_ANSWER_LOCKS = [threading.Lock() for _ in range(16)]


def answer(rid: int, value: str) -> bool:
    """The user's answer from the app (an OTP, a form answer). Accepted only while the request is open and not expired."""
    value = str(value or "").strip()
    if not value or too_long(value):
        return False
    # Two phones can answer at the same moment: only one answer may be saved and delivered, the other one is told so.
    with _ANSWER_LOCKS[int(rid) % len(_ANSWER_LOCKS)]:
        kept = _keep_answer(rid, value)
        with _db() as c:
            n = c.execute("UPDATE attention SET status='done', value=?, resolved_at=? WHERE id=? AND status='open' AND expires>=?",
                          (value, core.now_iso(), rid, time.time())).rowcount
    if n:
        delete_image(rid)
    return bool(n) or kept


def row_company(r) -> str:
    """The employer of a question request. make_user_asker uses "title @ company" as the job label."""
    _, separator, job_company = (r["job"] or "").rpartition(" @ ")
    company = (job_company.strip() if separator else "") or (r["site"] or "").strip()
    return "" if company == "A company" else company


def _keep_answer(rid: int, value: str) -> bool:
    """Save an answer to an open form question before the request closes, so every other job that waits for the same
    question sees it before its own turn, and it survives a worker that stops. -> True when it was saved. The waiting
    bot still checks and saves the answer itself; nothing here can hold back its delivery."""
    r = get(rid)
    if (not r or r["kind"] != "question" or not (r.get("qkey") or "").strip() or r["status"] != "open"
            or r["expires"] < time.time() or (r.get("qtype") or "") == "captcha"):
        return False
    try:
        if _owner_only(r, value):  # a government id reaches the waiting form through this request and is saved nowhere
            import form_qa
            form_qa.not_waiting(_asked_text(r), row_company(r), r.get("location") or "", r.get("url") or "")
            return False
        checked = _checked_answer(r, value)
        if not checked or checked == "invalid":
            return False
        return _remember_answer(r, *checked)
    except Exception:  # noqa: BLE001 - the bot gets the answer in any case
        return False


def _unfit(rid: int, value: str) -> bool:
    """An answer the form cannot take (no such option, no number) to a question that is still open: it stays open."""
    r = get(rid)
    if not r or r["kind"] != "question" or r["status"] != "open" or (r.get("qtype") or "") == "captcha" or _suggestion(r):
        return False
    try:
        if _checked_answer(r, value) != "invalid":
            return False
        expect = json.loads(r.get("expect") or "{}")
        if "max" in expect or expect.get("multi"):
            return True
        from career_apply_decide import match_option  # the form filler also takes an answer worded a little differently
        return match_option([{"text": str(c)} for c in expect["choices"]], value) is None
    except Exception:  # noqa: BLE001 - the form filler checks the answer in any case
        return False


def _checked_answer(r: dict, value: str):
    """(question, value, expect) of an answer that fits the stored request, "invalid", or None without a question."""
    import form_qa
    # The canonical question and expected answer were stored when the request was made. Older rows: make_user_asker
    # appends the choices to the reason for display; store only the original question.
    question = (r.get("qkey") or "").strip() or (r["reason"] or "").partition(" Options: ")[0].strip()
    try:
        expect = json.loads(r.get("expect") or "{}")
    except ValueError:
        expect = {}
    if "max" in expect:
        from screening_answers import number
        if number(value, float(expect["max"])) is None:
            return "invalid"
    # A confirmation takes Yes, No, or the owner's own answer typed instead.
    if expect.get("choices") and not (expect.get("suggest") and expect["choices"] == ["Yes", "No"]):
        if expect.get("multi"):
            chosen_list = parse_multi_choices(value, expect["choices"])
            if not chosen_list:
                return "invalid"
            value = json.dumps(chosen_list)
        else:
            chosen = [c for c in expect["choices"] if str(c).strip().casefold() == value.casefold()]
            if not chosen:
                return "invalid"
            value = str(chosen[0])
    if len(form_qa.key(question)) < 3:
        return None
    return question, value, expect


def _remember_answer(r: dict, question: str, value: str, expect: dict) -> bool:
    import form_qa
    company = row_company(r)
    location = r.get("location") or ""
    if expect.get("suggest"):
        import question_guard
        own = [] if expect.get("choices") == ["Yes", "No"] else expect.get("choices")
        scoped = form_qa.canonical_company(company, r.get("url") or "")
        question_guard.prepare(question, scoped)
        with form_qa._db() as c:
            if not c.in_transaction:
                c.execute("BEGIN IMMEDIATE")
            said, value = question_guard.reply_to(c, expect["suggest"], question, scoped, value, own,
                                                  form_qa._storage_key(question, scoped, location)[0])
        if said == "refused":
            return True  # remembered as a different question; there is no answer to save
    form_qa.remember(question, value, company, location=location, group=str(expect.get("group") or ""), job_url=r.get("url") or "")
    import question_guard
    question_guard.release_answered(question, company, location, r.get("url") or "")
    return True


def answer_or_remember(rid: int, value: str) -> dict:
    """Deliver a timely answer, or remember an expired form question for future applications."""
    result = {"closed": False, "saved_for_next_time": False}
    value = str(value or "").strip()
    if not value:
        return result
    if why := too_long(value):
        return dict(result, invalid=True, message=why)
    if _unfit(rid, value):
        return dict(result, invalid=True)
    if answer(rid, value):
        return dict(result, closed=True)

    r = get(rid)
    if not r or r["kind"] != "question":
        return result
    if r["status"] == "open" and r["expires"] < time.time():
        # The timeout may not have been swept yet. Do not save if another request
        # handler finished or skipped the row in the meantime.
        if not resolve(rid, "expired"):
            r = get(rid)
            if not r or r["status"] != "expired":
                return result
    elif r["status"] != "expired":
        return dict(result, already_answered=True) if r["status"] == "done" else result
    if (r.get("qtype") or "") == "captcha":
        delete_image(rid)
        return result  # captcha answers are NEVER saved or reused, even when late

    if time.time() - float(r["expires"] or 0) > LATE_ANSWER_GRACE_SEC:
        return result  # too late: the link no longer changes saved answers
    checked = _checked_answer(r, value)
    if checked == "invalid":
        return dict(result, invalid=True)
    if not checked:
        return result
    with _db() as c:  # one late answer per request: the first claim wins, the same link cannot rewrite it later
        claimed = c.execute("UPDATE attention SET late_answered=1 WHERE id=? AND status='expired' AND COALESCE(late_answered,0)=0",
                            (rid,)).rowcount
    if not claimed:
        return dict(result, already_answered=True)
    if _owner_only(r, value):  # never saved: held for this one form, which gets it when it is opened again
        if not _hold_once(r, checked[1]):
            return result
        return dict(result, saved_for_next_time=True, once=True, **({"continues": True} if _still_unsent(r) else {}))
    try:
        _remember_answer(r, *checked)
    except ValueError:  # e.g. a skill question that needs a number: give the claim back so the owner can retry
        with _db() as c:
            c.execute("UPDATE attention SET late_answered=0 WHERE id=?", (rid,))
        return dict(result, invalid=True)
    return dict(result, saved_for_next_time=True, **({"continues": True} if _still_unsent(r) else {}))


def _still_unsent(r: dict) -> bool:
    """True when the application that asked this question has sent nothing yet, so the late answer still reaches it:
    a form being filled reads saved answers again, and a stopped one is opened again now that its answer exists."""
    import autopilot
    import selected_apply
    run_id, label = str(r.get("run_id") or ""), str(r.get("job") or "").strip()
    if not run_id or not label:
        return False
    try:
        with core.db() as db:
            rows = db.execute(
                "SELECT t.id AS task_id, t.state, t.result, j.* FROM application_tasks t JOIN jobs j ON j.id=t.job_id "
                "WHERE t.run_id=? AND t.dry_run=0 AND t.state IN ('running','requires_input','retryable')", (run_id,)).fetchall()
    except Exception:  # noqa: BLE001 - this only words the message; the answer is saved
        return False
    for row in rows:
        title, company = str(row["title"] or "").strip(), str(row["company"] or "").strip()
        if label not in (f"{title} @ {company}"[:200].strip(), title):
            continue
        if row["state"] == "running":
            return True
        if row["status"] not in selected_apply.STILL_WANTED:  # e.g. already emailed: this form is not opened again
            continue
        try:
            result = json.loads(row["result"] or "{}")
        except ValueError:
            continue
        if isinstance(result, dict) and result.get("submission_attempted") is False:
            job = dict(row)
            try:  # "it goes on with your answer" is said only when nothing else keeps the job out of the next run
                profile = core.load_profile()
                with core.db() as db:
                    return not selected_apply.job_ineligible_reason(db, job, selected_apply.route(job), autopilot.cfg(profile), False,
                                                                    profile=profile, owner_retry=True)[0]
            except Exception:  # noqa: BLE001 - not known: nothing is promised
                return False
    return False


def _bare_url(url: str) -> str:
    """The address for the owner without what a form put into it: a sign-up form without a method sends the password there."""
    from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit
    try:
        parts = urlsplit(str(url or ""))
        query = parse_qsl(parts.query, keep_blank_values=True)
        import site_accounts
        secret = set(site_accounts.passwords())
    except Exception:  # noqa: BLE001 - what can not be read is not kept
        return str(url or "").partition("?")[0][:500]
    private = re.compile(r"passwor|^(?:pw|pwd|pass|otp|secret)$|e-?mail|phone", re.I)
    kept = [(k, v) for k, v in query if v not in secret and not private.search(k)]
    if len(kept) == len(query):
        return str(url or "")[:500]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(f"{quote(k)}={quote(v)}" for k, v in kept), ""))[:500]


def request(kind: str, site: str, url: str, reason: str, job: str = "", profile: dict | None = None,
            run_id: str = "", location: str = "", image: bytes | None = None, qtype: str = "",
            notify: bool = True) -> int:
    """Open a request. kind: login | human_check | otp | question. -> request id.

    The notification goes out here when this process holds the API token (our own runs); vendored bots never get the
    token, so for them the server's queue loop sends it (notify_pending) within a few seconds."""
    p = profile if profile is not None else core.load_profile()
    wm = cfg(p).get("wait_minutes")
    minutes = float(15 if wm is None else wm)
    if kind == "question" and (left := _form_wait((_QUESTION_META.get() or {}).get("longest"))) is not None:
        minutes = min(minutes, max(1.0, left) / 60)
    meta = (_QUESTION_META.get() or {}) if kind == "question" else {}
    effective_qtype = str(qtype or meta.get("qtype") or "")[:40]
    effective_image = image if image is not None else (meta.get("image") if kind == "question" else None)
    expect = {k: meta[k] for k in ("max", "choices") if meta.get(k) not in (None, [], ())}
    if meta.get("multi"):
        expect["multi"] = True
    if meta.get("group"):
        expect["group"] = str(meta["group"])[:300]
    if meta.get("suggest"):
        expect["suggest"] = meta["suggest"]
    if kind == "question" and not effective_image and effective_qtype != "captcha":
        import question_english
        original = reason.partition(" Options: ")[0]
        # Only the question itself is translated: a confirmation also shows a saved answer.
        asked = str(meta["suggest"].get("asked") or "") if meta.get("suggest") else original
        english = question_english.english(asked, allow_model=bool(meta.get("key") or _TICKET.get()))
        if english:
            expect["english"] = english
            if len(original) > 300:
                expect["original"] = original[:1200]
    now = time.time()
    ticket = _TICKET.get() if kind == "question" else None
    asked_key = str(meta.get("key") or "")
    if kind == "question" and effective_qtype != "captcha":
        import form_qa
        if form_qa.owner_only(asked_key or reason.partition(" Options: ")[0], "", expect.get("group", "")):
            reason, asked_key = (form_qa._NOW_RX.sub("", t) for t in (reason, asked_key))  # no alert repeats the number in the box
            expect.pop("suggest", None)
    with _db() as c:
        if ticket is not None:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM attention_queue WHERE id=?", (ticket,)).fetchone():
                raise _TurnLost
        rid = c.execute("INSERT INTO attention(kind,site,url,job,reason,created,expires,qkey,expect,run_id,location,qtype,ticket) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (kind, site, _bare_url(url), job[:200], reason[:300], now, now + minutes * 60,
                         asked_key[:300], json.dumps(expect) if expect else "",
                         str(run_id or "")[:100], str(location or "").strip()[:120], effective_qtype, ticket or 0)).lastrowid
        if not notify:
            # Suppress queued delivery in the same transaction as the request, too.
            c.execute("UPDATE attention SET notified=1,notify_state='suppressed' WHERE id=?", (rid,))
        if ticket is not None:  # same transaction: a crash cannot leave an open question the queue does not know about
            c.execute("UPDATE attention_queue SET rid=?, heartbeat=? WHERE id=?", (rid, now, ticket))
    if effective_image:
        save_image(rid, effective_image)
    try:
        if notify and len(os.environ.get("JOBHUB_API_TOKEN", "")) >= 32:
            _notify(rid, p)
    except BaseException:
        _abandon(rid)
        raise
    return rid


@contextlib.contextmanager
def question_meta(key: str, max_value: float | None = None, choices: list | None = None,
                  qtype: str = "", multi: bool = False, image: bytes | None = None, group: str = "",
                  suggest: dict | None = None, covered=None, where: dict | None = None, longest=None):
    """Inside this block a "question" request also stores its canonical question key and expected answer (a number
    0..max_value, or one/more of choices), plus optional qtype/multi/image for captchas and checkbox groups.
    group: the prompt a field belongs to. suggest: a saved answer offered for confirmation (question_guard.suggest).
    covered(force) -> True: a saved answer fills the field now, so ask_value returns RELEASED instead of asking on.
    where: company, location and url of the job, to recognise the same question from another job.
    longest() -> seconds the form can still wait, or None: a question never promises more time than that."""
    token = _QUESTION_META.set({
        "key": key, "max": max_value, "choices": list(choices or []),
        "qtype": str(qtype or ""), "multi": bool(multi), "image": image,
        "group": group, "suggest": suggest, "covered": covered, "where": where or {}, "longest": longest,
    })
    try:
        yield
    finally:
        _QUESTION_META.reset(token)


MIN_ANSWER_SEC = 45.0  # with less time than this left a question is not shown; the job is retried once it is answered


def _form_wait(longest) -> float | None:
    return longest() if callable(longest) else None


def too_late(longest) -> bool:
    """The form cannot wait long enough for an answer any more, so its question must not be shown."""
    left = _form_wait(longest)
    return left is not None and left < MIN_ANSWER_SEC


@contextlib.contextmanager
def question_limit(longest):
    """Inside this block a question promises no more than longest() seconds: the form cannot wait longer."""
    token = _QUESTION_META.set({**(_QUESTION_META.get() or {}), "longest": longest})
    try:
        yield
    finally:
        _QUESTION_META.reset(token)


def _claimable_params(t: float) -> tuple:
    return (t, MAX_NOTIFY_ATTEMPTS, t, MAX_NOTIFY_ATTEMPTS, t - NOTIFY_SENDING_STALE_SEC)


def _notify(rid: int, profile: dict | None = None, now=time.time) -> bool:
    r = get(rid)
    t = now()
    if not r or r["status"] != "open" or r.get("notified") or r.get("notify_state") == "delivered" or r["expires"] <= t:
        return False
    with _db() as c:  # claim first: the queue loop and the run must not both send it
        claimed = c.execute(
            f"UPDATE attention SET notify_state='sending', notify_started=?, notify_attempts=notify_attempts+1 "
            f"WHERE id=? AND {_CLAIMABLE_SQL}",
            (t, rid, *_claimable_params(t)),
        ).rowcount
        if not claimed:
            return False
        attempts, channels_raw = c.execute("SELECT notify_attempts, notify_channels FROM attention WHERE id=?",
                                           (rid,)).fetchone()
    p = profile if profile is not None else core.load_profile()
    minutes = max(1, int((r["expires"] - t) // 60))
    what = {"login": f"Sign in to {r['site']}", "human_check": f"{r['site']} wants to check you are human",
            "otp": f"Enter the code {r['site']} sent you", "question": f"{r['site']} asks: {_alert_question(r)}"}.get(
        r["kind"], f"{r['site']} needs you")
    if r["kind"] in VALUE_KINDS:
        link = answer_link(rid)
        text = (f"{_alert_question(r) if _suggestion(r) else r['reason']}" + (f" ({r['job']})" if r["job"] else "") +
                (". Tap Answer now to reply from your phone" if link else "") +
                f". Type it in the app; the bot waits {minutes} min.")
    else:
        text = (f"{what} so the bot can continue" + (f" applying to {r['job']}" if r["job"] else "") +
                f". It waits {minutes} min. Open the link, finish the step in the browser, then leave it open.")
        link = open_link(rid)
    done = [ch for ch in (channels_raw or "").split(",") if ch]
    sent: dict = {}  # per configured channel: accepted or not (filled by notify.push)
    ok = False
    answer_action = bool(link and r["kind"] in VALUE_KINDS)
    try:
        import notify
        ok = bool(notify.push(p, "Job bot needs you: " + what, text, link, skip=tuple(done), sent=sent,
                              answer_action=answer_action, kind=r["kind"], attention_id=r["id"]))
    except Exception:  # noqa: BLE001 - a failed alert must never break the run
        ok = False
    done += [ch for ch, accepted in sent.items() if accepted and ch not in done]
    if sent:  # delivered only when no configured channel is still missing it; else retry just the failed ones
        ok = all(sent.values())
    with _db() as c:
        c.execute("UPDATE attention SET notify_channels=? WHERE id=?", (",".join(done), rid))
        if ok:
            c.execute("UPDATE attention SET notify_state='delivered', notified=1 WHERE id=?", (rid,))
        else:
            delay = min(NOTIFY_BACKOFF_MAX, NOTIFY_BACKOFF_BASE * (2 ** max(0, attempts - 1)))
            c.execute("UPDATE attention SET notify_state='failed', notify_next=? WHERE id=?", (t + delay, rid))
    return ok


def notify_pending(now=time.time) -> int:
    """Send notifications for open requests made by processes that could not send them, and retry failed ones.
    -> how many were delivered."""
    t = now()
    drop_unread()
    with _db() as c:
        ids = [r[0] for r in c.execute(f"SELECT id FROM attention WHERE {_CLAIMABLE_SQL}", _claimable_params(t))]
    return sum(1 for rid in ids if _notify(rid, now=lambda: t))


def _stop_on(stop) -> bool:
    try:
        return bool(stop and stop())
    except Exception:  # noqa: BLE001 - a broken check must not end a wait
        return False


def _stopped(rid: int, stop) -> bool:
    """True when the STOP switch is on: the open request is closed as expired so the app stops asking."""
    on = _stop_on(stop)
    if on:
        resolve(rid, "expired")
    return on


def wait(rid: int, cleared, poll: float = 5.0, sleep=time.sleep, now=time.time, stop=None, wait_hook=None) -> bool:
    """Block until `cleared()` is True (-> True, request done) or the request expires / is skipped (-> False).
    stop() -> True (the STOP switch) ends the wait within one poll (-> False).
    wait_hook(rid) is an optional context manager yielding a `tick() -> bool` callable; when tick() returns True
    (an interactive viewer is active), polling speeds up to keep the view responsive. A tick with its own `nap(seconds)`
    replaces `sleep`: it keeps serving the viewer while it waits."""
    try:
        _bind_run(rid)
        with (wait_hook(rid) if wait_hook is not None else contextlib.nullcontext(None)) as tick:
            nap = getattr(tick, "nap", None)
            while True:
                if _stopped(rid, stop):
                    return False
                r = get(rid)
                if not r or r["status"] in ("skipped", "expired"):
                    return False
                if r["status"] == "done":  # the user tapped "done" in the app; trust it before running more input
                    return True
                if now() >= r["expires"]:
                    resolve(rid, "expired")
                    return False
                active = False
                if tick is not None:
                    try:
                        active = bool(tick())
                    except Exception:  # noqa: BLE001 - a viewer error must never abort the wait
                        active = False
                r = get(rid)
                if not r or r["status"] in ("skipped", "expired"):
                    return False
                try:
                    if cleared():
                        resolve(rid, "done")
                        return True
                except Exception:  # noqa: BLE001 - the page may be navigating while the user works in it
                    pass
                if r["status"] == "done":  # the user tapped "done" in the app; trust it (the page check may lag behind)
                    return True
                if now() >= r["expires"]:
                    resolve(rid, "expired")
                    return False
                if nap is not None:
                    nap(min(poll, 0.7) if active else poll)
                else:
                    sleep(min(poll, 0.35) if active else poll)
    except BaseException:  # job time limit, cancel, error: nobody waits any more, so the link must stop working
        _abandon(rid)
        raise


def _bind_run(rid: int) -> None:
    run_id = os.environ.get("JOBHUB_RUN_ID", "").strip()
    if run_id:
        with _db() as c:
            c.execute("UPDATE attention SET run_id=? WHERE id=? AND COALESCE(run_id,'')=''", (run_id[:100], rid))


def _abandon(rid: int) -> None:
    """The bot stopped waiting: close the request as expired and drop any value/image nobody will read."""
    delete_image(rid)
    with _db() as c:
        c.execute("UPDATE attention SET status='expired', resolved_at=? "
                  "WHERE id=? AND (status='open' OR value IS NOT NULL)",
                  (core.now_iso(), rid))
    _drop_values("id=?", (rid,))


def expire_run_requests(run_id: str) -> int:
    """Expire open or unread waiting requests owned by `run_id` and drop any stored values/images."""
    rid = str(run_id or "").strip()
    if not rid:
        return 0
    with _db() as c:
        img_ids = [
            r[0] for r in c.execute(
                "SELECT id FROM attention WHERE run_id=? AND COALESCE(has_image,0)=1", (rid,)
            )
        ]
        n = c.execute(
            "UPDATE attention SET status='expired', resolved_at=? "
            "WHERE run_id=? AND (status='open' OR value IS NOT NULL)",
            (core.now_iso(), rid),
        ).rowcount
        for row in c.execute("SELECT id FROM attention_queue WHERE run_id=?", (rid[:100],)).fetchall():
            _drop_ticket(c, row[0])  # the run is gone: it must not hold up the question queue
    _drop_values("run_id=?", (rid,))
    for att_id in img_ids:
        delete_image(att_id)
    return int(n or 0)


def _is_covered(covered, force: bool = False) -> bool:
    try:
        return bool(covered and covered(force))
    except Exception:  # noqa: BLE001 - a failed look at the saved answers means: keep asking
        return False


_PENDING = object()  # _look_value: the owner has not answered yet


def _choices_of(r) -> list:
    try:
        return list(json.loads(r["expect"] or "{}").get("choices") or [])
    except (ValueError, AttributeError, TypeError):
        return []


def _look_value(rid: int, now, stop, covered):
    """One look at an open request: the value, None (skipped / expired / STOP), RELEASED, or _PENDING."""
    if _stopped(rid, stop):
        _abandon(rid)
        return None
    r = get(rid)
    if not r or r["status"] in ("skipped", "expired"):
        delete_image(rid)
        return None
    if r["status"] == "done":
        v = r.get("value") or None
        delete_image(rid)
        if v:  # the bot has it now: do not keep OTPs / answers in the database
            with _db() as c:
                c.execute("UPDATE attention SET value=NULL WHERE id=?", (rid,))
        return v
    if (_owner_only(r) and (v := _take_once(_asked_text(r), r["site"], r["job"], r["location"], r["url"], _choices_of(r)))):
        resolve(rid, "done")  # he typed it in the question list while this form was waiting
        return v
    if _is_covered(covered) and resolve(rid, "done"):
        return RELEASED  # resolve() is False when the owner's own answer arrived just now: read it next
    if now() >= r["expires"]:
        _abandon(rid)  # an answer that landed at the deadline is not kept either
        return None
    return _PENDING


def wait_value(rid: int, poll: float = 5.0, sleep=time.sleep, now=time.time, stop=None, covered=None) -> str | None:
    """Block until the user answers in the app (-> the value) or skips / the request expires (-> None).
    covered() -> True (the same question was answered elsewhere, e.g. in the pending list) closes it (-> RELEASED).
    stop() -> True (the STOP switch) ends the wait within one poll (-> None)."""
    try:
        _bind_run(rid)
        while (got := _look_value(rid, now, stop, covered)) is _PENDING:
            sleep(poll)
        return got
    except BaseException:  # job time limit, cancel, error: nobody waits any more
        _abandon(rid)
        raise


def _seconds(settings: dict, key: str, default: float, cap: float) -> float:
    try:
        v = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(v, cap) if v >= 0 else default


def _drop_ticket(c, tid: int) -> int:
    """Remove a queue ticket inside c's write transaction. A question it displayed is closed if still open, and the
    grace period starts. -> that question's request id, or 0 if the ticket never displayed one."""
    row = c.execute("SELECT rid FROM attention_queue WHERE id=?", (tid,)).fetchone()
    if not row:
        return 0
    c.execute("DELETE FROM attention_queue WHERE id=?", (tid,))
    rid = row[0] or 0
    if rid:
        c.execute("UPDATE attention SET status='expired', resolved_at=?, value=NULL "
                  "WHERE (id=? OR ticket=?) AND (status='open' OR value IS NOT NULL)", (core.now_iso(), rid, tid))
        c.execute("INSERT OR REPLACE INTO attention_gate(id, closed) VALUES(1, ?)", (time.time(),))
    return rid


class _Watch:
    """What this process saw of one queue (one database), in monotonic time."""

    def __init__(self):
        self.beats: dict[int, tuple[float, float]] = {}  # ticket -> (its last heartbeat, when that one was first seen)
        self.clock_set = -math.inf  # when the wall clock was last found to have been set


_watched: dict[str, _Watch] = {}


def _silent_tickets(c, tid: int, mine: float, now: float) -> list[int]:
    """Tickets whose worker is gone. A stored heartbeat is wall-clock time, and that clock can be set: this ticket is beaten every
    half second, so a jump in its own heartbeats shows it. For a while after a jump only what this process saw itself counts: no
    new heartbeat for QUEUE_STALE_SEC on the monotonic clock."""
    watch, seen_at = _watched.setdefault(str(core.DB_PATH), _Watch()), time.monotonic()
    if not -5 <= now - mine <= QUEUE_STALE_SEC:
        watch.clock_set = seen_at
    out, rows = [], c.execute("SELECT id,heartbeat FROM attention_queue WHERE id<>?", (tid,)).fetchall()
    for gone in set(watch.beats) - {r[0] for r in rows}:
        watch.beats.pop(gone, None)
    for other, beat in rows:
        if watch.beats.get(other, (None,))[0] != beat:
            watch.beats[other] = (beat, seen_at)
        silent = seen_at - watch.beats[other][1] > QUEUE_STALE_SEC
        old = beat < now - QUEUE_STALE_SEC and seen_at - watch.clock_set > QUEUE_STALE_SEC
        ahead = beat > now + 5 and now - mine > QUEUE_STALE_SEC  # the clock was set back, and it did not beat since
        if silent or old or ahead:
            out.append(other)
    return out


def _poll_turn(tid: int, grace: float) -> str:
    """One short transaction: heartbeat, clear dead tickets, check the head. -> go | wait | lost."""
    dead = []
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        now = time.time()
        mine = c.execute("SELECT heartbeat FROM attention_queue WHERE id=?", (tid,)).fetchone()
        if not mine:
            return "lost"
        c.execute("UPDATE attention_queue SET heartbeat=? WHERE id=?", (now, tid))
        for other in _silent_tickets(c, tid, float(mine[0] or 0), now):
            dead.append(_drop_ticket(c, other))
        head = c.execute("SELECT MIN(id) FROM attention_queue").fetchone()[0]
        gate = c.execute("SELECT closed FROM attention_gate WHERE id=1").fetchone()
        now = time.time()  # read again: the cleanup above may have just restarted the grace period
    for rid in dead:
        delete_image(rid)
    if head != tid or (gate and 0 <= now - gate[0] < grace):
        return "wait"
    return "go"


def _beat(tid: int) -> None:
    try:
        with _db() as c:
            c.execute("UPDATE attention_queue SET heartbeat=? WHERE id=?", (time.time(), tid))
    except sqlite3.OperationalError:  # busy: the next poll beats again, well inside QUEUE_STALE_SEC
        pass


def _leave_queue(tid: int) -> None:
    try:
        with _db() as c:
            c.execute("BEGIN IMMEDIATE")
            rid = _drop_ticket(c, tid)
        delete_image(rid)
    except sqlite3.Error:  # the heartbeat has stopped, so another waiter clears the ticket after QUEUE_STALE_SEC
        pass


def _asked_before(asked) -> bool:
    try:
        return bool(asked())
    except Exception:  # noqa: BLE001 - without the check the question is shown
        return False


@contextlib.contextmanager
def _question_turn(profile: dict | None, run_id: str, sleep, stop, covered=None, asked=None):
    """Wait in the cross-process FIFO. Yields the sleep function to use while the question is shown, or None to give
    up (STOP, queue timeout, ticket removed). The ticket is released on every exit.
    Yields RELEASED as soon as covered() says that another job's answer fills this field too, and None when asked()
    says that another job just showed this question and got no answer. Both are checked again when the turn comes:
    from then on no other question can open, and an answer is saved before its question gives up the turn."""
    if _stop_on(stop):
        yield None
        return
    settings = cfg(profile)
    grace = _seconds(settings, "question_grace_seconds", QUESTION_GRACE_SEC, 60.0)
    give_up = time.monotonic() + _seconds(settings, "question_queue_seconds", QUESTION_QUEUE_SEC, QUESTION_QUEUE_SEC)
    with _db() as c:
        tid = c.execute("INSERT INTO attention_queue(run_id, heartbeat) VALUES(?,?)",
                        (str(run_id or "").strip()[:100], time.time())).lastrowid
    token = None

    def beating_sleep(seconds):
        sleep(seconds)
        _beat(tid)

    try:
        while True:
            if _stop_on(stop):
                yield None
                return
            if _is_covered(covered):
                yield RELEASED
                return
            try:
                turn = _poll_turn(tid, grace)
            except sqlite3.OperationalError as e:
                if "locked" not in str(e).lower() and "busy" not in str(e).lower():
                    raise
                turn = "wait"
            if turn == "go":
                if _is_covered(covered, True):
                    yield RELEASED
                    return
                if asked is not None and _asked_before(asked):
                    yield None
                    return
                break
            left = give_up - time.monotonic()
            if turn == "lost" or left <= 0:
                yield None
                return
            sleep(min(QUEUE_POLL_SEC, left))
        token = _TICKET.set(tid)
        yield beating_sleep
    finally:
        if token is not None:
            _TICKET.reset(token)
        _leave_queue(tid)


def ask_value(kind: str, site: str, url: str, reason: str, job: str = "", profile: dict | None = None,
              sleep=time.sleep, stop=None, run_id: str | None = None, location: str = "",
              image: bytes | None = None, qtype: str = "") -> str | None:
    """Ask the user to type something in the app (kind otp | question). Works without the remote browser.

    Questions wait their turn first: no request, notification or expiry clock exists until then. OTPs and captchas
    are security checks and are never queued."""
    if not cfg(profile).get("enabled"):
        return None
    rid_run = os.environ.get("JOBHUB_RUN_ID", "") if run_id is None else run_id
    meta = (_QUESTION_META.get() or {}) if kind == "question" else {}
    covered = meta.get("covered")

    def asked():
        import question_guard
        minutes = _seconds(cfg(profile), "repeat_question_minutes", question_guard.REPEAT_MINUTES, 24 * 60)
        return question_guard.asked_unanswered(meta.get("key") or "", {"url": url, "location": location, "company": site,
                                                                       **(meta.get("where") or {})}, minutes)

    def show(nap):
        rid = request(kind, site, url, reason, job, profile, run_id=rid_run, location=location, image=image,
                      qtype=qtype)
        try:
            return wait_value(rid, sleep=nap, stop=stop, covered=covered)
        except BaseException:
            _abandon(rid)
            raise

    if kind != "question" or (qtype or (_QUESTION_META.get() or {}).get("qtype")) == "captcha":
        return show(sleep)
    if held := _take_once(meta.get("key") or reason.partition(" Options: ")[0], site, job, location, url, meta.get("choices")):
        return held
    try:
        with _question_turn(profile, rid_run, sleep, stop, covered, asked) as turn_sleep:
            if turn_sleep is RELEASED:
                return RELEASED
            return show(turn_sleep) if turn_sleep and not too_late(meta.get("longest")) else None
    except _TurnLost:
        return None


def ask_values(site: str, url: str, questions: list, job: str = "", profile: dict | None = None, sleep=time.sleep,
               stop=None, run_id: str | None = None, location: str = "") -> list:
    """Ask every open question of one form at the same time, under one turn: they are all in the app at once and share
    one deadline, instead of one full wait after another. questions: [{"reason", "meta": question_meta arguments}].
    -> one result per question, as ask_value gives it: the value, None, or RELEASED."""
    out: list = [None] * len(questions)
    if not questions or not cfg(profile).get("enabled"):
        return out
    rid_run = os.environ.get("JOBHUB_RUN_ID", "") if run_id is None else run_id
    metas = [q.get("meta") or {} for q in questions]

    def all_covered(force=False):
        for i, m in enumerate(metas):
            if out[i] is None and _is_covered(m.get("covered"), force):
                out[i] = RELEASED
        return all(v is not None for v in out)

    def asked(m):
        import question_guard
        minutes = _seconds(cfg(profile), "repeat_question_minutes", question_guard.REPEAT_MINUTES, 24 * 60)
        return question_guard.asked_unanswered(m.get("key") or "", {"url": url, "location": location, "company": site,
                                                                    **(m.get("where") or {})}, minutes)
    for i, (q, m) in enumerate(zip(questions, metas)):
        out[i] = _take_once(m.get("key") or q["reason"].partition(" Options: ")[0], site, job, location, url, m.get("choices"))
    if all(v is not None for v in out):
        return out
    try:
        with _question_turn(profile, rid_run, sleep, stop, all_covered) as nap:
            if nap is RELEASED or not nap or too_late(metas[0].get("longest")):
                return out
            waiting: dict[int, int] = {}  # request id -> index
            try:
                for i, (q, m) in enumerate(zip(questions, metas)):
                    if _stop_on(stop):
                        break
                    if out[i] is not None or _asked_before(lambda m=m: asked(m)):
                        continue
                    with question_meta(**m):
                        waiting[request("question", site, url, q["reason"], job, profile, run_id=rid_run, location=location)] = i
                while waiting:
                    for rid, i in list(waiting.items()):
                        got = _look_value(rid, time.time, stop, metas[i].get("covered"))
                        if got is not _PENDING:
                            out[i] = got
                            del waiting[rid]
                    if waiting:
                        nap(1.0)
            except BaseException:
                for rid in waiting:
                    _abandon(rid)
                raise
    except _TurnLost:
        pass
    return out


def ask_and_wait(kind: str, site: str, url: str, reason: str, cleared, job: str = "", log=print,
                 profile: dict | None = None, sleep=time.sleep, stop=None, run_id: str | None = None,
                 wait_hook=None) -> bool:
    """One call for the bots. False at once when human help is not available here."""
    if not available(profile):
        return False
    rid_run = os.environ.get("JOBHUB_RUN_ID", "") if run_id is None else run_id
    rid = request(kind, site, url, reason, job, profile, run_id=rid_run)
    try:
        log(f"  🙋 waiting for you ({kind} on {site}); notification sent, request #{rid}")
        ok = wait(rid, cleared, sleep=sleep, stop=stop, wait_hook=wait_hook)
    except BaseException:
        _abandon(rid)
        raise
    log(f"  {'✅ you finished it, continuing' if ok else '⌛ no help in time, skipping'} (request #{rid})")
    return ok


def pause_platform(site: str, reason: str, hours: float | None = None, profile: dict | None = None) -> bool:
    """Pause a platform on cooldown. `hours` (default: autopilot.platform_cooldown_hours or 24h) is the longest pause;
    autopilot.block_platform shortens it to fit the reason and never pauses for a plain timeout."""
    try:
        import autopilot
        p = profile if profile is not None else core.load_profile()
        h = hours if hours is not None else ((p.get("autopilot") or {}).get("platform_cooldown_hours") or 24.0)
        autopilot.block_platform(site.lower(), float(h), reason)
        return True
    except Exception:  # noqa: BLE001 - a failed pause must not crash the bot; the caller logs only a True result
        return False
