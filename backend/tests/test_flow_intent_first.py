"""An outside action (Submit, mail, WhatsApp) is recorded before it happens, so a crash never leads to a second one, and
an attempt that sent nothing is not treated as sent."""
import json
import smtplib
import sqlite3
import threading
import time
from pathlib import Path

import pytest

import apply_confirm
import autopilot
import core
import durable
import email_scanner
import form_qa
import scheduler
import selected_apply as sa
import verify_mail
import whatsapp
from flow_world import Killed, _undo, job, prof, run_until_killed, spawned, task  # noqa: F401


def test_redeploy_while_page_was_opening_is_not_a_possible_submission(prof, spawned, monkeypatch):
    """The worker recorded 'navigation' as its last stage: Submit was never near. The job must stay retryable."""
    jid = job(1)
    run_until_killed([jid], prof, spawned, monkeypatch, lambda j: sa.report_stage(j, "navigation"))
    t = task(jid)
    with core.db() as db:
        used = sa._used_today(db)
        blocked = sa.job_ineligible_reason(db, dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()),
                                           {"application_method": "linkedin", "target_url": t["target_url"]},
                                           autopilot.cfg(prof), False, profile=prof)[0]
    assert t["state"] == "retryable" and used == 0 and not blocked


def test_redeploy_while_waiting_for_the_owners_answer(prof, spawned, monkeypatch):
    jid = job(1)

    def at(j):
        sa.report_stage(j, "form_scan")
        j["_awaiting_answer"] = "Have you led an on-call rotation?"
        j["_apply_progress"] = {"submission_attempted": False}
        with sa.owner_wait():
            raise Killed
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    form_qa.remember("Have you led an on-call rotation?", "Yes", "Acme 1", location="Pune, India")
    reopened = sa.requeue_answered_jobs()
    t = task(jid)
    assert t["state"] in ("retryable", "requires_input") and t["job_status"] == "scored"


def test_killed_after_submit_is_confirmed_by_the_employers_mail(prof, spawned, monkeypatch):
    """apply_confirm's own docstring: a live attempt that ended needs_review is confirmed by the 'thank you' mail."""
    jid = job(1)

    def at(j):
        sa.report_stage(j, "confirmation")
        j["_apply_progress"] = {"submission_attempted": True}
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    mail = {"sender": "LinkedIn <jobs-noreply@linkedin.com>", "subject": "Your application was sent to Acme 1",
            "body": "Your application was sent to Acme 1", "sent_at": time.time() + 5, "message_id": "<m1@x>"}
    monkeypatch.setattr(verify_mail, "fetch_since", lambda *a, **k: [mail])
    out = apply_confirm.reconcile(prof)
    assert out["confirmed"] == [jid]


def test_crash_before_the_page_opened_is_not_a_possible_submission(prof, spawned, monkeypatch):
    """Not killed: a busy database while the job was being prepared. The worker itself knows nothing was sent."""
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)

    def execute(j, method, dry):
        sa.report_stage(j, "browser_start")
        raise sqlite3.OperationalError("database is locked")
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)
    t = task(jid)
    assert t["state"] == "retryable"


def test_killed_between_the_form_and_a_click_is_never_repeated_by_itself(prof, spawned, monkeypatch):
    """The Next click has no stage of its own, so an attempt that had the form open may have been sent."""
    jid = job(1)
    run_until_killed([jid], prof, spawned, monkeypatch, lambda j: sa.report_stage(j, "form_scan"))
    assert task(jid)["state"] == "needs_review" and task(jid)["job_status"] == "form_unconfirmed"


def test_a_task_of_an_older_version_stays_uncertain(prof, spawned, monkeypatch):
    jid = job(1)

    def at(j):
        with core.db() as db:
            db.execute("UPDATE application_tasks SET stage=NULL")
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    assert task(jid)["state"] == "needs_review"


def test_every_click_that_can_send_is_announced_first():
    """A new click path that sets submission_attempted without storing the stage would look 'not sent' after a crash.
    None is left out: a run whose time is over counts as "nothing was sent" because of that (test_hunt_breaks)."""
    lines = (Path(sa.__file__).with_name("career_apply_browser.py")).read_text(encoding="utf-8").splitlines()
    unmarked = [n for n, line in enumerate(lines) if '["submission_attempted"] = True' in line
                and not any('mark("apply_click")' in x or '_report_stage(job, "apply_click")' in x for x in lines[n:n + 9])]
    assert not unmarked, [lines[n - 1:n + 4] for n in unmarked]
    assert not any(durable.may_be_sent({"stage": s}) for s in ("claimed", "waiting", "navigation"))
    assert "form_scan" not in sa._PRE_FORM_STAGES


def test_a_run_that_keeps_dying_on_one_job_gives_it_a_rest(prof, spawned, monkeypatch):
    jid, waits = job(1), []
    for _ in range(3):
        with core.db() as db:
            db.execute("UPDATE jobs SET status='scored' WHERE id=?", (jid,))
        run_until_killed([jid], prof, spawned, monkeypatch, lambda j: sa.report_stage(j, "navigation"))
        waits.append(sa.cooldown_hours(task(jid)["result"], False))
    assert waits == [0, 0, 24]


def test_a_confirmed_application_survives_a_busy_database(prof, spawned, monkeypatch):
    """Submit was pressed and the site said 'thank you'. At that moment another process holds the write lock for 12 s
    (an Apply press on 10+ jobs does that, see perf.py). The result must be kept and the other jobs must go on."""
    ids = [job(n) for n in range(1, 4)]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, ids, False)
    seen = []

    def hold(ready):
        c = sqlite3.connect(core.DB_PATH, timeout=5)
        c.execute("BEGIN IMMEDIATE")
        ready.set()
        time.sleep(12)
        c.rollback()
        c.close()

    def execute(j, m, d):
        seen.append(j["id"])
        if len(seen) == 1:
            ready = threading.Event()
            threading.Thread(target=hold, args=(ready,)).start()
            ready.wait()
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 4}
    err = ""
    try:
        sa.run(json.loads(spawned[0]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    monkeypatch.undo_status()
    time.sleep(3)
    sa.reconcile()
    assert not err and task(ids[0])["state"] == "applied" and len(seen) == 3


def test_a_result_that_could_not_be_saved_is_saved_at_the_next_start(prof, spawned, monkeypatch):
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)
    import career_apply
    real = career_apply.record
    monkeypatch.setattr(career_apply, "record", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")))
    with pytest.raises(sqlite3.OperationalError):
        sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, emit=lambda *a, **k: None, execute=lambda *a: {
            "status": "applied", "submission_attempted": True, "submission_confirmed": True})
    monkeypatch.setattr(career_apply, "record", real)
    monkeypatch.undo_status()
    sa.reconcile()
    assert task(jid)["state"] == "applied" and task(jid)["job_status"] == "applied" and not durable.kept_outcome(task(jid)["id"])


# ---------------------------------------------------------------- mail
@pytest.fixture
def mailbox(prof, monkeypatch):
    """smtplib with a server that can fail at the moments that matter. .got = mails the server accepted."""
    class Server:
        got, connect, answer = [], None, None

        def __init__(self, *a, **k):
            if Server.connect:
                raise Server.connect

        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass

        def send_message(self, m, *a, **k):
            Server.got.append(m["To"])
            if Server.answer:
                raise Server.answer
            return {}
    monkeypatch.setattr(smtplib, "SMTP_SSL", Server)
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda *a, **k: True)
    monkeypatch.setattr(autopilot, "process_inbox", lambda p: {})
    monkeypatch.setattr(autopilot, "known_contact", lambda j: {"email": "hr@acme-firm.example", "confidence": "high", "source": "jd"})
    import composer
    monkeypatch.setattr(composer, "compose", lambda *a, **k: {"subject": "s", "body": "b"})
    return Server


def emails(prof):
    return autopilot.email_phase(prof, {**autopilot.cfg(prof), "polish_model": ""}, False)


def rows():
    with core.db() as db:
        return [r[0] for r in db.execute("SELECT result FROM emails_sent ORDER BY id")]


def test_a_lost_last_answer_counts_as_sent(prof, mailbox):
    job(1), job(2)
    mailbox.answer = TimeoutError("The read operation timed out")
    emails(prof), emails(prof)
    assert len(mailbox.got) == 1 and rows() == ["uncertain"] and core.sent_today() == 1


def test_an_unreachable_server_sent_nothing(prof, mailbox):
    a, b = job(1), job(2, company="Beta")
    mailbox.connect = TimeoutError("timed out")
    emails(prof)
    assert core.sent_today() == 0
    with core.db() as db:
        assert {r[0] for r in db.execute("SELECT status FROM jobs WHERE id IN (?,?)", (a, b))} == {"scored"}


@pytest.mark.parametrize("end", [Killed(), sqlite3.OperationalError("database or disk is full")], ids=["killed", "not_recorded"])
def test_a_recruiter_never_gets_the_same_mail_twice(prof, mailbox, monkeypatch, end):
    real = core.db

    class Conn:
        def __init__(self): self.c = real()
        def __enter__(self): self.c.__enter__(); return self
        def __exit__(self, *e): return self.c.__exit__(*e)
        def __getattr__(self, n): return getattr(self.c, n)

        def execute(self, sql, *a):
            if mailbox.got and broken and "emails_sent" in sql and not sql.lstrip().upper().startswith("SELECT"):
                raise end
            return self.c.execute(sql, *a)
    broken = [1]
    monkeypatch.setattr(core, "db", Conn)
    try:
        core.dispatch_outreach(prof, "hr@acme-example.com", "Hello", "Body")
    except (Killed, sqlite3.OperationalError):
        pass
    broken.clear()
    with pytest.raises(core.EmailRejected):
        core.dispatch_outreach(prof, "hr@acme-example.com", "Hello", "Body")
    assert len(mailbox.got) == 1 and core.sent_today() == 1


def test_nothing_is_sent_when_the_intent_cannot_be_written(prof, mailbox, monkeypatch):
    real = core.db

    class Conn:
        def __init__(self): self.c = real()
        def __enter__(self): self.c.__enter__(); return self
        def __exit__(self, *e): return self.c.__exit__(*e)
        def __getattr__(self, n): return getattr(self.c, n)

        def execute(self, sql, *a):
            if sql.lstrip().upper().startswith("INSERT INTO EMAILS_SENT"):
                raise sqlite3.OperationalError("database or disk is full")
            return self.c.execute(sql, *a)
    monkeypatch.setattr(core, "db", Conn)
    with pytest.raises(sqlite3.OperationalError):
        core.dispatch_outreach(prof, "hr@acme-example.com", "Hello", "Body")
    assert not mailbox.got


def test_whatsapp_number_never_gets_the_same_message_twice(prof, monkeypatch):
    sent = []

    class Evo:
        def status(self): return {"logged_in": True}
        def check(self, n): return {x: True for x in n}
        def send_document(self, number, *a): sent.append(number); raise Killed
    monkeypatch.setattr(whatsapp, "settings", lambda: {"recipients_expect_my_message": True, "daily_cap": 5, "template": "Hi", "delay_sec": [0, 0]})
    with core.db() as c:
        c.execute("INSERT INTO wa_contacts(number,name,status,added_at) VALUES('911234567890','A','new',?)", (core.now_iso(),))
    for _ in range(2):
        with pytest.raises(Killed):
            whatsapp.send_batch(1, evo=Evo(), sleep=lambda s: None)
            raise Killed
    assert len(sent) == 1


def test_a_reply_whose_sender_died_is_shown_as_uncertain(prof, monkeypatch):
    email_scanner._init_db()
    with core.db() as db:
        rid = db.execute("INSERT INTO email_replies(message_id,from_name,from_email,to_email,subject,body,classification,draft_reply,created_at,status) "
                         "VALUES('<a>','R','recruiter@acme-example.com','me','Interview','b','interview_invite','Hi',?,'pending_review')", (core.now_iso(),)).lastrowid
    monkeypatch.setattr(core, "read_secret", lambda n: "x")
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: (_ for _ in ()).throw(Killed()))
    with pytest.raises(Killed):
        email_scanner.send_approved_reply(rid, prof)
    with core.db() as db:
        db.execute("UPDATE email_replies SET reviewed_at='2026-01-01T00:00:00+00:00'")
    scheduler.tick()
    assert email_scanner.send_approved_reply(rid, prof)["status"] == "send_uncertain"
