"""Break points of the whole path, found on 31 Dec 2026. Every test states what the owner may expect. Invented people only."""
import json
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

import apply_confirm
import autopilot
import backup
import composer
import core
import scheduler
import selected_apply as sa
import verify_mail
from flow_world import Imap, _undo, job, prof, pushes, raw, spawned, task, use_imap, world  # noqa: F401


# ---------------------------------------------------------------- queue
def test_a_waiting_run_the_owner_cancelled_does_not_start_again(prof, spawned, monkeypatch):
    """The run still waits in the queue when he taps Stop."""
    jid = job(1)
    sa.enqueue(prof, [jid], False)
    rid = spawned[-1]["rid"]
    with core.db() as db:  # as core.spawn leaves a run that has to wait: in the queue, not registered as a process
        db.execute("DELETE FROM runs WHERE id=?", (rid,))
        db.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,'applications-selected','[]','','{}',0,'{}','',?)",
                   (rid, core.now_iso()))
    monkeypatch.setattr(core, "dispatch_queue", lambda: [])
    assert core.cancel_run(rid)["cancelled"]
    assert sa.continue_selected(prof) == {}
    assert task(jid)["state"] == "cancelled" and len(spawned) == 1


def test_the_stop_switch_ends_a_waiting_run_for_good(prof, spawned, monkeypatch):
    """Control: STOP records the waiting run as cancelled, so nothing starts again when STOP is switched off."""
    import server_apply
    jid = job(1)
    sa.enqueue(prof, [jid], False)
    rid = spawned[-1]["rid"]
    with core.db() as db:
        db.execute("DELETE FROM runs WHERE id=?", (rid,))
        db.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,'applications-selected','[]','','{}',0,'{}','',?)",
                   (rid, core.now_iso()))
    server_apply.autopilot_stop({"on": True})
    core.dispatch_queue()
    server_apply.autopilot_stop({"on": False})
    assert sa.continue_selected(prof) == {}
    assert task(jid)["state"] == "cancelled" and len(spawned) == 1


def _busy_once(monkeypatch):
    real, calls = sa._cap_guard, []

    def busy(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("Daily cap check is busy; retry shortly.")
        return real(*a, **k)
    monkeypatch.setattr(sa, "_cap_guard", busy)


def test_jobs_he_chose_go_on_after_a_run_ended_by_a_busy_limit_check(prof, spawned, monkeypatch):
    """Control: the run ends, but his own jobs are not lost. The scheduler starts them again a little later."""
    ids = [job(1), job(2)]
    sa.enqueue(prof, ids, False)
    batch = json.loads(spawned[-1]["argv"][2])["task_id"]
    _busy_once(monkeypatch)
    try:
        sa.run(batch, profile=prof, emit=lambda *a, **k: None, execute=lambda j, m, d: {"status": "applied", "submission_attempted": True, "submission_confirmed": True})
    except TimeoutError:
        pass
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "failed"})
    again = sa.continue_selected(prof).get("continued", [])
    assert all(task(j)["state"] == "applied" or j in again for j in ids)


def test_a_busy_limit_check_costs_one_job_not_the_whole_run(prof, spawned, monkeypatch):
    """Another process holds the lock of the daily limit a little too long."""
    ids = [job(1), job(2)]
    sa.enqueue(prof, ids, False)
    batch = json.loads(spawned[-1]["argv"][2])["task_id"]
    _busy_once(monkeypatch)
    done = []
    sa.run(batch, profile=prof, emit=lambda *a, **k: None,
           execute=lambda j, m, d: done.append(j["id"]) or {"status": "applied", "submission_attempted": True, "submission_confirmed": True})
    assert ids[1] in done


@pytest.mark.parametrize("job, state", [
    ({"_last_stage": "form_scan", "_apply_progress": {"submission_attempted": False}}, "retryable"),
    ({"_last_stage": "form_scan", "_apply_progress": {"submission_attempted": True}}, "form_unconfirmed"),
    ({"_last_stage": "apply_click", "_apply_progress": {"submission_attempted": True}}, "form_unconfirmed"),
    ({"_last_stage": "form_scan"}, "form_unconfirmed"), ({"_last_stage": "form_scan", "_apply_progress": {}}, "form_unconfirmed"),
    ({"_last_stage": "drawer", "_apply_progress": {"submission_attempted": False}}, "form_unconfirmed"),
    ({"_apply_progress": {"submission_attempted": False}}, "form_unconfirmed")])
def test_time_runs_out_on_a_form(prof, spawned, job, state):
    """Guard. "Nothing attempted" is proof only since every press is announced before it happens (no exception is left in
    test_every_click_that_can_send_is_announced_first). Without the filler's own word the job stays "check if sent"."""
    out = sa.normalize_outcome(sa.timeout_outcome(job, 360, False, "career"), False)
    assert sa.result_state(out) == state


# ---------------------------------------------------------------- resume
DAMAGED = pytest.mark.parametrize("content", [b"", b"<html>Sign in to download</html>"], ids=["empty", "not-a-pdf"])


@DAMAGED
def test_a_damaged_resume_is_never_mailed_to_a_recruiter(prof, monkeypatch, content):
    import smtplib
    from pathlib import Path
    Path(prof["applicant"]["resume_path"]).write_bytes(content)
    out = []

    class Smtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def login(self, *a): pass
        def send_message(self, msg): out.append(msg)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Smtp)
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    try:
        core.send_via_gmail(prof, "hr@acme.example", "Application", "Hello")
    except Exception:  # noqa: BLE001 - a refusal is right
        pass
    assert out == []


@DAMAGED
def test_a_damaged_resume_is_never_put_into_a_form(prof, content):
    from pathlib import Path
    import career_apply_upload
    Path(prof["applicant"]["resume_path"]).write_bytes(content)
    assert career_apply_upload.file_problem(prof["applicant"]["resume_path"], ".pdf")


@DAMAGED
def test_a_damaged_resume_is_told_before_the_run_not_at_every_form(prof, spawned, content):
    from pathlib import Path
    Path(prof["applicant"]["resume_path"]).write_bytes(content)
    assert sa.enqueue(prof, [job(1)], False).get("error") and not spawned


# ---------------------------------------------------------------- sign-in
@pytest.mark.parametrize("used_up", [False, True], ids=["limit-free", "limit-used-up"])
def test_jobs_that_waited_for_a_sign_in_continue_after_it(prof, spawned, monkeypatch, used_up):
    """The app promises: applications wait and continue after you sign in."""
    import session_check
    jid = job(1)
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES('b',?,'linkedin',(SELECT url FROM jobs WHERE id=?),0,'login_required','scored',?,?,?)",
                   (jid, jid, core.now_iso(), core.now_iso(), json.dumps({"status": "login", "submission_attempted": False})))
    prof["limits"]["max_applies_per_day_total"] = 1
    with core.db() as db:
        used_up and db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career','X','Other','','https://o.example/1','applied',?)", (core.now_iso(),))
    core.kv_set("board_session:resume:linkedin", time.time())
    session_check.resume_pending()
    assert bool(spawned) != used_up
    with core.db() as db:  # the next day
        db.execute("DELETE FROM applications")
    session_check.resume_pending(now=lambda: time.time() + 86400)
    assert spawned


# ---------------------------------------------------------------- search and scoring
def _new_jobs(n):
    with core.db() as db:
        for i in range(n):
            db.execute("INSERT INTO jobs(source,url,title,company,location,description,status) VALUES('linkedin',?,'DevOps Engineer',?,'Pune, India',?,'new')",
                       (f"https://jobs.example/{i}", f"Firm {i}", "Docker Kubernetes AWS Terraform Linux. " * 10))


def _score(prof, monkeypatch):
    prof["search"].update(title_include="engineer", title_exclude="zzz")
    monkeypatch.setattr(composer, "resume_profile", lambda p: {"text": "Docker Kubernetes AWS Terraform Linux", "skills": {"docker", "kubernetes", "aws", "terraform", "linux"}, "bullets": []})
    return autopilot.score_new(prof, autopilot.cfg(prof))


def test_good_jobs_are_scored(prof, monkeypatch):
    _new_jobs(2)
    out = _score(prof, monkeypatch)
    assert sum(out.values()) == 2


@pytest.mark.parametrize("field", ["description", "company", "location"])
def test_one_posting_with_a_missing_part_does_not_stop_the_scoring_of_the_others(prof, monkeypatch, field):
    _new_jobs(3)
    with core.db() as db:
        db.execute(f"UPDATE jobs SET {field}=NULL WHERE id=1")
    _score(prof, monkeypatch)
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM jobs WHERE status='new' AND id>1").fetchone()[0] == 0


def test_a_title_filter_that_is_no_valid_pattern_does_not_stop_everything(prof, monkeypatch):
    _new_jobs(1)
    monkeypatch.setattr(composer, "resume_profile", lambda p: {"text": "", "skills": set(), "bullets": []})
    prof["search"].update(title_include="c++ (senior", title_exclude="zzz")
    autopilot.score_new(prof, autopilot.cfg(prof))


def test_first_day_without_a_resume_scoring_does_not_crash(prof, monkeypatch):
    _new_jobs(1)
    prof["applicant"]["resume_path"] = ""
    prof["search"].update(title_include="engineer", title_exclude="zzz")
    autopilot.score_new(prof, autopilot.cfg(prof))


# ---------------------------------------------------------------- mail
def _code_mail(date: str | None):
    m = raw("Acme Careers <no-reply@acme.example>", "Your verification code", "Your verification code is 482913.")
    lines = m.split(b"\r\n")
    return b"\r\n".join(x for x in ([f"Date: {date}".encode()] if date else []) + [x for x in lines if not x.startswith(b"Date:")])


@pytest.mark.parametrize("date", [5, None, "Thu, 99 Foo 2026 99:99:99", -300], ids=["right-date", "no-date", "bad-date", "sender-clock-5-min-slow"])
def test_the_code_is_found_whatever_the_senders_clock_says(world, monkeypatch, date):
    if isinstance(date, int):  # seconds from the moment of the sign-up, not from the start of the test run
        date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=date))
    box = Imap([])
    use_imap(monkeypatch, box)
    since, clock = time.time(), [0.0]

    def arrives(sec):  # it lands in the mailbox after the sign-up, whatever its Date line says
        clock[0] += sec
        box.m["INBOX"] = [_code_mail(date)]
    got = verify_mail.wait_for(core.load_profile(), "careers.acme.example", since, timeout=30, poll=10,
                               sleep=arrives, now=lambda: since + clock[0], company="Acme")
    assert got.get("code") == "482913"


@pytest.mark.parametrize("newer", [50, 150])
def test_a_receipt_is_found_after_gmail_was_not_readable_for_days(world, monkeypatch, newer):
    """Other mails came in meanwhile; with 150 of them the receipt is older than the newest 100."""
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,location,status) VALUES('career','https://acme.example/jobs/7','DevOps Engineer','Acme','Pune','form_unconfirmed')").lastrowid
        at = datetime.fromtimestamp(time.time() - 3 * 86400, timezone.utc).isoformat()
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES('b',?,'career','https://acme.example/jobs/7',0,'form_unconfirmed','scored',?,?,?)",
                   (jid, at, at, json.dumps({"status": "unconfirmed", "submission_attempted": True})))
    receipt = raw("Acme <jobs@acme.example>", "Thank you for applying", "Thank you for applying for DevOps Engineer at Acme.", at=time.time() - 3 * 86400 + 600)
    others = [raw(f"Shop {i} <news@shop{i}.example>", "Offer", "Hello", at=time.time() - 86400 + i) for i in range(newer)]
    use_imap(monkeypatch, Imap([receipt, *others]))
    assert apply_confirm.reconcile(core.load_profile())["confirmed"] == [jid]


# ---------------------------------------------------------------- server
def test_the_owner_is_told_when_the_nightly_backup_fails(world, pushes, monkeypatch):
    monkeypatch.setattr(backup, "_drop_typed_values", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    for day in range(3):
        scheduler._isolated("backup", lambda: scheduler._backup(now, {}), now := datetime(2027, 1, 4 + day, 3, 35), {})
    assert core.kv_get("backup:last")["ok"] is False
    assert pushes


@pytest.mark.parametrize("text", ["", "search: [unclosed"], ids=["empty", "broken"])
def test_a_damaged_profile_file_is_reported(tmp_path, pushes, monkeypatch, text):
    """Every timer stands still (search, mail, alarms): that must not stay silent."""
    f = tmp_path / "profile.yaml"
    f.write_text(text)
    monkeypatch.setattr(core, "PROFILE_PATH", f)
    for i in range(5):
        scheduler.tick(datetime(2027, 1, 4, 12, 0) + timedelta(hours=i))
    assert pushes


def test_alerts_still_go_out_when_one_message_cannot_be_settled(world, pushes, monkeypatch):
    """At the first try, not minutes later: today they leave with the third failure, which reports the timer itself, and
    an alert that comes after that waits until some other alert is sent. The fault itself is made up here."""
    import alerts
    import unsure
    alerts.queue("x:1", "Interview", "Acme invites you")
    monkeypatch.setattr(unsure, "settle", lambda *a: (_ for _ in ()).throw(ValueError("bad row")))
    scheduler._isolated("alerts", lambda: scheduler._alerts(core.load_profile()), datetime(2027, 1, 4, 12, 0), {})
    assert pushes
