"""One rule for every action that leaves this server (Submit, email, WhatsApp): the intent is committed first, then the
action happens, then its outcome is recorded. After a crash "never sent" and "maybe sent" can then be told apart:
no intent = nothing left, an intent without an outcome = it may have left and is never repeated by itself."""
from __future__ import annotations

import json
import os
import re
import smtplib
import socket
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import core

# ---------------------------------------------------------------- messages (emails_sent, wa_log)
SENDING, SENT, UNCERTAIN = "sending", "sent", "uncertain"
MAYBE_SENT = f"('{SENT}','{SENDING}','{UNCERTAIN}')"  # SQL: rows that count against caps and duplicate windows


class SendUncertain(RuntimeError):
    """The message may have left: it counts as sent and is never repeated automatically."""


def send_fault(exc: BaseException) -> str:
    """'unknown' = it may have been delivered; 'service' = mail itself does not work (login, network, provider limit),
    so the message is not at fault; 'message' = this message was refused. The last two mean nothing was sent."""
    marked = getattr(exc, "delivery", "")
    if marked:
        return marked
    if isinstance(exc, SendUncertain):
        return "unknown"
    if isinstance(exc, (smtplib.SMTPAuthenticationError, smtplib.SMTPConnectError, smtplib.SMTPHeloError,
                        ConnectionRefusedError, socket.gaierror)):
        return "service"
    answers = [(exc.smtp_code, exc.smtp_error)] if isinstance(exc, smtplib.SMTPResponseException) else (
        list(exc.recipients.values()) if isinstance(exc, smtplib.SMTPRecipientsRefused) else [])
    if answers:  # an answer other than "accepted": about our account (limit, sign-in), or about this message
        return "service" if any(code in (421, 454, 530, 534, 535) or re.search(r"5\.4\.5|4\.7\.", str(text)) for code, text in answers) else "message"
    if isinstance(exc, (smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError)):
        return "message"
    return "unknown" if isinstance(exc, OSError) else "message"  # SMTPException is an OSError: lost connection, time-out


def write(fn, seconds: float = 60.0, sleep=time.sleep):
    """Run one database write; a busy database is waited for, every other error is raised at once."""
    end = time.monotonic() + seconds
    while True:
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if not any(w in str(exc) for w in ("locked", "busy")) or time.monotonic() >= end:
                raise
            sleep(0.5)


def recorded_send(table: str, row: dict, send) -> None:
    """Commit `row` as 'sending', call send(), record the outcome. A failure to record it leaves 'sending', which counts
    as sent. Raises SendUncertain when the message may have left, the original error when it did not."""
    row = {**row, "result": SENDING}

    def finish(result: str) -> None:
        def update():
            with core.db() as c:
                c.execute(f"UPDATE {table} SET result=? WHERE id=?", (result, rid))
        try:
            write(update)
        except Exception as exc:  # noqa: BLE001 - the row stays 'sending': counted as sent, never repeated
            print(f"[{table}] outcome '{result[:40]}' not recorded: {type(exc).__name__}", flush=True)
    with core.db() as c:
        rid = c.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid
    try:
        send()
    except core.EmailPaused:  # STOP: nothing left, so there is nothing to record
        with core.db() as c:
            c.execute(f"DELETE FROM {table} WHERE id=?", (rid,))
        raise
    except Exception as exc:
        if send_fault(exc) == "unknown":
            finish(UNCERTAIN)
            raise SendUncertain(f"Delivery could not be confirmed ({type(exc).__name__}). It may have been sent; "
                                "check the Sent folder.") from exc
        finish(f"error: {type(exc).__name__}: {str(exc)[:100]}")
        raise
    finish(SENT)


# ---------------------------------------------------------------- one application attempt (application_tasks.stage)
# Written before the browser acts. NULL = a task of an older version: what it did is unknown.
INTERRUPTED = "run_interrupted"
INTERRUPT_LIMIT = 3  # a job whose run dies this often gets a pause instead of an immediate new try


def attempt(raw) -> dict | None:
    try:
        data = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def may_be_sent(stage: dict | None) -> bool:
    """Something of this attempt may already have left: the form filler said so, or the page after Submit was reached.
    "apply_click" without that word is the button that only opens the form: selected_apply._before_acting never lets the
    filler press a button that can send before `attempted` is stored."""
    return bool(stage) and (bool(stage.get("attempted")) or stage.get("stage") in ("drawer", "confirmation"))


def set_stage(task_id: int, stage: str, *, attempted: bool = False, waiting: dict | None = None, unless=None):
    """Store the stage. unless(db): a truthy answer is returned instead, read in the same transaction as the write."""
    value = json.dumps({"stage": stage, "attempted": bool(attempted), **({"waiting": waiting} if waiting else {})})

    def update():
        with core.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if unless and (stop := unless(c)):
                return stop
            c.execute("UPDATE application_tasks SET stage=? WHERE id=?", (value, task_id))
        return None
    return write(update)


# ---------------------------------------------------------------- the owner's decision about a job
def _decision_key(job_id: int) -> str:
    return f"owner_decision:{job_id}"


def decide_job(db, job_id: int, decision: str) -> None:
    """Remember what the owner decided. It holds for every task that exists now; a later Apply makes a new one."""
    last = db.execute("SELECT COALESCE(MAX(id),0) FROM application_tasks WHERE job_id=?", (job_id,)).fetchone()[0]
    db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (_decision_key(job_id), json.dumps({"decision": decision, "task": last, "at": core.now_iso()})))


def decision(db, job_id: int, task_id: int) -> str:
    """The owner's decision that applies to this task ('skip', 'applied'), or ''."""
    row = db.execute("SELECT value FROM kv WHERE key=?", (_decision_key(job_id),)).fetchone()
    data = attempt(row[0]) if row else None
    return str(data.get("decision") or "") if data and task_id <= int(data.get("task") or 0) else ""


# ---------------------------------------------------------------- taking back a tap ("applied", "not sent")
# table -> (key column, columns a tap can change); an undo puts exactly these back.
_TAP_TABLES = {"jobs": ("id", ("status", "reason")), "application_tasks": ("id", ("state", "result", "updated_at")),
               "applications": ("url", ("platform", "title", "company", "location", "status", "at")),
               "phone_handoffs": ("event", ("job_id", "recorded_at")), "kv": ("key", ("value",)),
               "form_attempts": ("id", ("job_id", "at", "status", "reason", "screenshot", "dry"))}
HOLD_REASON = ("You took back your answer about this job, so the app does not apply by itself. "
               "Tap Apply or Retry when you want it to.")


def _kv(db, key: str):
    row = db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    try:
        return json.loads(row[0]) if row else None
    except (TypeError, ValueError):
        return None


def _put(db, key: str, value) -> None:
    db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


def _tap_rows(db, job_id: int, urls, keys) -> dict:
    where = {"jobs": ("id=?", (job_id,)), "application_tasks": ("job_id=?", (job_id,)), "phone_handoffs": ("job_id=?", (job_id,)),
             "form_attempts": ("job_id=?", (job_id,)),
             "applications": ("url IN (SELECT value FROM json_each(?))", (json.dumps(sorted(urls)),)),
             "kv": ("key IN (SELECT value FROM json_each(?))", (json.dumps(sorted(keys)),))}
    return {table: {str(r[0]): dict(zip(columns, tuple(r)[1:])) for r in db.execute(
        f"SELECT {key},{','.join(columns)} FROM {table} WHERE {where[table][0]}", where[table][1])}
        for table, (key, columns) in _TAP_TABLES.items()}


@contextmanager
def owner_tap(db, job_id: int, action: str, *, urls=(), keys=()):
    """Record what the owner's tap changes inside this transaction, so take_back() can put it back."""
    urls = {u for u in urls if u} | {r[0] for r in db.execute("SELECT target_url FROM application_tasks WHERE job_id=?", (job_id,))}
    keys = {_decision_key(job_id), *keys}
    before = _tap_rows(db, job_id, urls, keys)
    yield
    after = _tap_rows(db, job_id, urls, keys)
    changed = {table: {k: [before[table].get(k), after[table].get(k)] for k in {**before[table], **after[table]}
                       if before[table].get(k) != after[table].get(k)} for table in _TAP_TABLES}
    last = db.execute("SELECT COALESCE(MAX(id),0) FROM application_tasks WHERE job_id=?", (job_id,)).fetchone()[0]
    _put(db, f"owner_tap:{job_id}", {"action": action, "at": core.now_iso(), "task": last,
                                     "changed": {t: rows for t, rows in changed.items() if rows}})


def last_tap(db, job_id: int) -> dict | None:
    data = _kv(db, f"owner_tap:{job_id}")
    return data if isinstance(data, dict) and isinstance(data.get("changed"), dict) else None


def cannot_take_back(db, job_id: int, tap: dict) -> str:
    """Why this tap can no longer be taken back, or ''. Whatever happened after it is newer knowledge and stays."""
    last = db.execute("SELECT id,state FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    if last and last["state"] in ("queued", "running"):
        return "The app is working on this job right now. Wait until it is done."
    if last and last["id"] > int(tap.get("task") or 0):
        return "A newer application exists for this job, so the old answer can no longer be taken back."
    for table, column in (("jobs", "status"), ("application_tasks", "state"), ("applications", "status")):
        key = _TAP_TABLES[table][0]
        for k, (_, after) in (tap["changed"].get(table) or {}).items():
            row = db.execute(f"SELECT {column} FROM {table} WHERE {key}=?", (k,)).fetchone()
            if (row[0] if row else None) != (after or {}).get(column):
                return "This job has changed since your answer, so it can no longer be taken back."
    return ""


def take_back(db, job_id: int, tap: dict) -> None:
    """Put back everything the tap changed. The history keeps both steps, and the job waits for the owner: nothing is
    sent for it until he taps Apply or Retry. A queued application the tap had stopped does not start again."""
    for table, rows in tap["changed"].items():
        key, columns = _TAP_TABLES[table]
        for k, (before, _) in rows.items():
            this, row = f"{key}=?", (k,)
            if table == "phone_handoffs":  # keyed by job and event
                this, row = f"{key}=? AND job_id=?", (k, job_id)
            if before is None:
                db.execute(f"DELETE FROM {table} WHERE {this}", row)
                continue
            if table == "application_tasks" and before["state"] in ("queued", "running"):
                continue
            if table == "jobs" and before["status"] == "queued":
                was = db.execute("SELECT previous_status FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
                before = {**before, "status": was[0] if was else "queued"}
            values = tuple(before[c] for c in columns)
            if not db.execute(f"UPDATE {table} SET {','.join(f'{c}=?' for c in columns)} WHERE {this}", (*values, *row)).rowcount:
                db.execute(f"INSERT INTO {table}({key},{','.join(columns)}) VALUES({','.join('?' * (len(columns) + 1))})", (k, *values))
    now = core.now_iso()
    db.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now, job_id))
    db.execute("DELETE FROM kv WHERE key=?", (f"owner_tap:{job_id}",))
    _put(db, f"owner_hold:{job_id}", {"at": now, "action": tap["action"]})
    _put(db, f"owner_history:{job_id}", [*(_kv(db, f"owner_history:{job_id}") or []),
                                         {"action": tap["action"], "at": tap.get("at") or "", "undone_at": now}][-20:])


def held_for_owner(db, job_id) -> bool:
    return bool(job_id) and db.execute("SELECT 1 FROM kv WHERE key=?", (f"owner_hold:{job_id}",)).fetchone() is not None


def release_hold(db, job_ids) -> None:
    """The owner himself starts these jobs."""
    db.executemany("DELETE FROM kv WHERE key=?", [(f"owner_hold:{j}",) for j in job_ids])


# ---------------------------------------------------------------- finished outcomes that wait for the database
def _outcome_file(task_id: int) -> Path:
    return core.DB_PATH.with_name("outcomes") / f"{int(task_id)}.json"


def keep_outcome(task_id: int, data: dict) -> None:
    """A finished attempt on disk before the database is written, so a busy or full database cannot lose it."""
    try:
        path = _outcome_file(task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError) as exc:  # the stage in the database still says how far the attempt came
        print(f"outcome of task {task_id} not kept on disk: {type(exc).__name__}", flush=True)


def kept_outcome(task_id: int) -> dict | None:
    try:
        return attempt(_outcome_file(task_id).read_text(encoding="utf-8"))
    except OSError:
        return None


def drop_outcome(task_id: int) -> None:
    try:
        _outcome_file(task_id).unlink(missing_ok=True)
    except OSError:
        pass


@contextmanager
def patient():
    """A worker waits longer for the database than a screen does: its result must not be lost to another's long write."""
    before, core.BUSY_TIMEOUT_MS = core.BUSY_TIMEOUT_MS, 60000
    try:
        yield
    finally:
        core.BUSY_TIMEOUT_MS = before
