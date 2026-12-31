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
    """Something of this attempt may already have left: the form filler said so, or a click on Apply / Submit came last."""
    return bool(stage) and (bool(stage.get("attempted")) or stage.get("stage") in ("apply_click", "drawer", "confirmation"))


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
