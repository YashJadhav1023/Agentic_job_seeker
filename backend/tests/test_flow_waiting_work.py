"""Work that waits goes on by itself: one passing error, a pause, a failed timer or phase never drops it or stops the rest."""
import json
import sqlite3
import time
import uuid
from datetime import datetime, timedelta

import pytest

import apply_confirm
import autopilot
import core
import form_qa
import scheduler
import selected_apply
import selected_apply as sa
import services
import session_check
from flow_world import LI, _undo, job, live, prof, spawned, task  # noqa: F401


def test_a_run_gets_enough_time_for_its_jobs_or_stops_by_itself(prof, spawned, monkeypatch):
    ids = [job(n) for n in range(1, 41)]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    prof["limits"]["delay_between_jobs_sec"] = 0
    r = sa.enqueue(prof, ids, False)
    assert r["jobs"] == 40
    limit = float(spawned[-1]["env"].get("JOBHUB_RUN_TIMEOUT", "2700"))
    clock = {"t": 0.0}
    real_mono = time.monotonic
    monkeypatch.setattr(sa.time, "monotonic", lambda: real_mono() + clock["t"])
    started_late = []

    def execute(j, method, dry):
        if clock["t"] + 1 > limit:
            started_late.append(j["id"])
        clock["t"] += 100  # an ordinary LinkedIn application: 100 s (the limit for one job is 360 s)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 5}
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)
    assert not started_late


def test_a_stop_that_no_answer_can_solve_is_not_held_for_ever(prof, monkeypatch):
    jid = job(1)
    url = LI.format(1)
    stuck = {"status": "unresolved", "reason_code": "step_stuck", "reason": "Next/Review did not advance the application",
             "submission_attempted": False, "submission_confirmed": False}
    sa.remember_route("linkedin", url, False, stuck, profile=prof, company="Acme 1", job_id=jid)
    key = sa._hold_key("linkedin", url, False)
    hold = core.kv_get(key)
    old = datetime.now().astimezone() - timedelta(days=8)
    core.kv_set(key, {**hold, "held_at": old.isoformat(), "until": (old + timedelta(days=7)).isoformat()})
    sa.remember_route("linkedin", url, False, stuck, profile=prof, company="Acme 1", job_id=jid)  # tried again after a week
    hold = core.kv_get(key)
    old = datetime.now().astimezone() - timedelta(days=365)
    core.kv_set(key, {**hold, "held_at": old.isoformat(), "until": (old + timedelta(days=7)).isoformat()})
    form_qa.remember("Have you led an on-call rotation?", "Yes")
    sa.release_qa_holds()
    with core.db() as db:
        reason = sa.hold_reason(db, "linkedin", url, False, profile=prof)
    # the answer above changes qa_fp, so take it out again: the owner has nothing to answer for this job
    with core.db() as db:
        db.execute("DELETE FROM form_qa")
        reason = sa.hold_reason(db, "linkedin", url, False, profile=prof)
    assert not reason


Q = "Have you led an on-call rotation?"


def stopped_job(n, question, jid=None):
    jid = jid or job(n)
    r = {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "x", "submission_attempted": False,
         "submission_confirmed": False, "missing_fields": [{"label": question, "kind": "text", "options": []}], "answers_sig": ""}
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'r','linkedin',?,0,'requires_input','scored',?,?,?)", (uuid.uuid4().hex, jid, LI.format(n), core.now_iso(), core.now_iso(), json.dumps(r)))
    return jid


def test_one_passing_error_does_not_strand_an_answered_job(prof, monkeypatch):
    jid = stopped_job(1, Q)
    form_qa.remember(Q, "Yes")
    real = sa._answers_signature
    monkeypatch.setattr(sa, "_answers_signature", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    first = sa.requeue_answered_jobs()
    monkeypatch.setattr(sa, "_answers_signature", real)
    later = [sa.requeue_answered_jobs() for _ in range(3)]
    assert jid in later[0]


def test_every_answered_job_is_released_not_only_the_newest_200(prof, monkeypatch):
    jid = stopped_job(1, Q)
    form_qa.remember(Q, "Yes")
    for n in range(2, 203):
        stopped_job(n, "Describe a time you disagreed with your manager about our product.")
    got = sa.requeue_answered_jobs()
    assert jid in got


@pytest.mark.parametrize("status", ["scored", "new", "emailed", "queued"])
def test_answers_release_the_job_whatever_its_list_status(prof, monkeypatch, status):
    """The app tells the owner 'continues' for a late answer (attention._still_unsent) in all these cases."""
    import attention
    jid = stopped_job(1, Q)
    with core.db() as db:
        db.execute("UPDATE jobs SET status=? WHERE id=?", (status, jid))
        db.execute("UPDATE application_tasks SET previous_status=?", (status,))
    promised = attention._still_unsent({"run_id": "r", "job": "DevOps Engineer 1 @ Acme 1"})
    form_qa.remember(Q, "Yes")
    got = sa.requeue_answered_jobs()
    assert got == [jid] or not promised


@pytest.mark.parametrize("paused", [False, True], ids=["control_not_paused", "paused"])
def test_sign_in_during_stop_still_continues_after_stop(live, monkeypatch, paused):
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES('linkedin','https://www.linkedin.com/jobs/view/1000000101','Engineer','X','scored',80,'[]')").lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,'linkedin','https://www.linkedin.com/jobs/view/1000000101',0,'login_required','scored',?,?,?)",
                   (uuid.uuid4().hex, jid, core.now_iso(), core.now_iso(), json.dumps({"submission_attempted": False})))
    started, stop = [], [paused]
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: started.append(ids) or {"run_id": "r"})
    monkeypatch.setattr(autopilot, "stopped", lambda: stop[0])
    session_check.record_sign_in("linkedin")
    session_check.resume_pending()
    stop[0] = False
    for _ in range(5): session_check.resume_pending()
    assert started == [[jid]], "the owner was told the applications continue after the sign-in; they never do"


def test_sign_in_resume_survives_a_failed_start(live, monkeypatch):
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES('linkedin','https://www.linkedin.com/jobs/view/1000000101','Engineer','X','scored',80,'[]')").lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,'linkedin','https://www.linkedin.com/jobs/view/1000000101',0,'login_required','scored',?,?,?)",
                   (uuid.uuid4().hex, jid, core.now_iso(), core.now_iso(), json.dumps({"submission_attempted": False})))
    n = []
    def enqueue(p, ids, dry):
        n.append(ids)
        if len(n) == 1: raise RuntimeError("database is locked")
        return {"run_id": "r"}
    monkeypatch.setattr(selected_apply, "enqueue", enqueue)
    session_check.record_sign_in("linkedin")
    try: session_check.resume_pending()
    except RuntimeError: pass
    for _ in range(5): session_check.resume_pending()
    assert len(n) == 1, "not again every few seconds"
    for _ in range(5): session_check.resume_pending(now=lambda: time.time() + 120)
    assert len(n) == 2


def test_a_failing_autopilot_timer_does_not_stop_backup_and_mail_checks(prof, monkeypatch):
    import backup
    import server
    prof["autopilot"]["schedule_every_hours"] = 2
    prof["inbox_scan"] = {"schedule_every_hours": 1}
    done = []
    tries = []
    monkeypatch.setitem(server.HANDLERS, "autopilot_run", lambda a: (tries.append(1), (_ for _ in ()).throw(OSError(28, "No space left on device"))))
    monkeypatch.setattr(backup, "make_backup", lambda: done.append("backup") or {"ok": True})
    monkeypatch.setattr(apply_confirm, "reconcile", lambda p: done.append("confirm") or {})
    monkeypatch.setattr("session_check.refresh_due", lambda: "")
    monkeypatch.setattr("email_scanner.scan_inbox", lambda p: done.append("inbox") or {})
    start = datetime.now().replace(hour=3, minute=30, second=0, microsecond=0)
    errors, told = [], []
    monkeypatch.setattr("notify.push", lambda p, title, *a, **k: told.append(title) or True)
    for m in range(0, 91):  # the whole backup window
        try:
            scheduler.tick(start + timedelta(minutes=m))
        except Exception as e:  # noqa: BLE001 - as scheduler._loop does
            errors.append(str(e))
    assert set(done) == {"backup", "confirm", "inbox"} and not errors
    assert 2 <= len(tries) <= 8 and services.state("timer autopilot")


def test_one_busy_moment_in_a_phase_does_not_end_the_whole_autopilot_run(prof, monkeypatch):
    ran = []
    monkeypatch.setattr(autopilot, "score_new", lambda p, c: ran.append("score") or {})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a: 0)
    monkeypatch.setattr(autopilot, "cleanup_and_retry_phase", lambda *a, **k: {"closed_synced": 0, "checked": 0, "dead_archived": 0, "dead_job_ids": [], "retried_ids": [], "deferred_ids": [], "started_ids": [], "retry_ids": []})

    def platform(p, c, pl, dry, queue=None):
        ran.append(pl)
        if pl == "linkedin":
            raise sqlite3.OperationalError("database is locked")
        return {"platform": pl}
    monkeypatch.setattr(autopilot, "apply_platform", platform)
    monkeypatch.setattr("career_resolve.resolve_phase", lambda *a, **k: {})
    monkeypatch.setattr(autopilot, "form_phase", lambda *a, **k: ran.append("forms") or {})
    monkeypatch.setattr(autopilot, "email_phase", lambda *a, **k: ran.append("email") or {})
    try:
        autopilot.run({"discover": False, "career": False, "careerops": False, "feeds": False, "platforms": ["linkedin", "naukri"]})
        err = ""
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    assert {"naukri", "forms", "email"} <= set(ran)


def test_nothing_is_applied_when_the_queue_cleanup_failed(prof, monkeypatch):
    ran = []
    monkeypatch.setattr(autopilot, "score_new", lambda p, c: {})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a: 0)
    monkeypatch.setattr(autopilot, "cleanup_and_retry_phase", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    monkeypatch.setattr(autopilot, "apply_platform", lambda *a, **k: ran.append("apply") or {})
    monkeypatch.setattr("career_resolve.resolve_phase", lambda *a, **k: {})
    monkeypatch.setattr(autopilot, "form_phase", lambda *a, **k: ran.append("forms") or {})
    monkeypatch.setattr(autopilot, "email_phase", lambda *a, **k: ran.append("email") or {})
    out = autopilot.run({"discover": False, "career": False, "careerops": False, "feeds": False, "platforms": ["linkedin"]})
    assert ran == ["email"] and "queue cleanup" in out["phase_errors"]
    assert any("Queue cleanup did not finish" in n for n in autopilot._phase_notes(out, False))


def test_alarm_at_midnight_edge_runs_once_a_day(prof):
    al = {"id": "a", "enabled": True, "days": [], "time": "23:59"}
    core.kv_set("alarms", [al])
    before = scheduler.due_alarms(datetime(2026, 12, 30, 23, 58, 30))
    after = scheduler.due_alarms(datetime(2026, 12, 31, 0, 0, 40))  # the 60 s tick (or a restart) stepped over 23:59
    assert before or after


def test_clock_moved_back_does_not_stop_the_timers(prof, monkeypatch):
    now = datetime.now()
    core.kv_set("scheduler:autopilot:last", (now + timedelta(days=40)).isoformat())
    print("due after the clock was corrected by 40 days:", scheduler._due("autopilot", 2, now))
    assert scheduler._due("autopilot", 2, now)


def test_an_alarm_stepped_over_at_midnight_runs_once(prof, monkeypatch):
    core.kv_set("alarms", [{"id": "a", "enabled": True, "days": [], "time": "23:59", "tasks": []}])
    ran = []
    monkeypatch.setattr(scheduler, "run_alarm", lambda al: ran.append(al["id"]) or [])
    for minute in range(5):
        scheduler._alarms(datetime(2026, 12, 31, 0, minute, 40), {})
    assert ran == ["a"]
    assert scheduler.due_alarms(datetime(2026, 12, 31, 23, 59, 30))  # and again the next evening
