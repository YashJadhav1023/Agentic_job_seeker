"""Round 9b fix round 3, findings N4, N16 (second half), N19 and N11: a reviewed submission keeps its daily slot,
one-statement daily counts, never-started runs are reported as not started, and every server entry point runs a
queue dispatcher. Synthetic data and processes only; no browser, no job site, no network."""
from datetime import datetime, timedelta
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import apply_confirm
import autopilot
import core
import scheduler
import selected_apply
from test_r9_lanes import _add_job, candidate  # noqa: F401 - pytest fixture

REAL_SPAWN = core.spawn
REAL_APPLIED_TODAY = core.applied_today
PASS = [sys.executable, "-c", "pass"]
UNCONFIRMED = {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "filled": 3}


def _quiet():
    return dict(emit=lambda *a, **k: None, session_ok=lambda *a: True)


def _unconfirmed_attempt(candidate, url):
    jid = _add_job(url)
    queued = selected_apply.enqueue(candidate, [jid], False)
    selected_apply.run(queued["task_id"], profile=candidate, execute=lambda *a: dict(UNCONFIRMED), **_quiet())
    with core.db() as db:
        tid = db.execute("SELECT id FROM application_tasks WHERE job_id=? ORDER BY id DESC", (jid,)).fetchone()[0]
    return jid, tid


# ---------------------------------------------------------------- N4
def test_n4_reviewed_unconfirmed_submission_keeps_its_daily_slot(candidate):
    candidate["limits"]["max_applies_per_day_total"] = 1
    jid, tid = _unconfirmed_attempt(candidate, "https://careers.example.com/jobs/4001")
    selected_apply.review(jid, tid, "applied")
    second = _add_job("https://careers.example.com/jobs/4002")
    assert "error" in selected_apply.enqueue(candidate, [second], False)
    with core.db() as db:
        assert selected_apply._cap_usage(db) == (1, 1)
        assert selected_apply.career_cap_available(candidate, db, False) is False
        # still a user-verified (historical) row, not an application the bot confirmed
        assert db.execute("SELECT status FROM applications").fetchone()[0] == "already_applied"
    assert core.uncertain_today() == 1


def test_n4_reviewed_interrupted_attempt_keeps_its_daily_slot(candidate):
    jid = _add_job("https://careers.example.com/jobs/4011")
    now = core.now_iso()
    with core.db() as db:
        tid = db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
            "VALUES(?,?,'career',?,0,'needs_review','scored',?,?,?)",
            ("d" * 32, jid, "https://careers.example.com/jobs/4011", now, now,
             json.dumps({"status": "needs_review", "reason": "The run stopped during an application.",
                         "submission_confirmed": False}))).lastrowid
        assert selected_apply._cap_usage(db) == (1, 1)
    selected_apply.review(jid, tid, "applied")
    with core.db() as db:
        assert selected_apply._cap_usage(db) == (1, 1)


def test_n4_historical_rows_and_older_attempts_stay_out_of_todays_count(candidate):
    with core.db() as db:  # a user-verified application with no known submission date, written today
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) "
                   "VALUES('career','Eng','Co','IN','https://careers.example.com/old/1','already_applied',?)", (core.now_iso(),))
    jid, tid = _unconfirmed_attempt(candidate, "https://careers.example.com/jobs/4021")
    yesterday = (datetime.now().astimezone() - timedelta(days=1)).isoformat(timespec="seconds")
    with core.db() as db:  # the uncertain attempt was made yesterday
        db.execute("UPDATE applications SET at=? WHERE url='https://careers.example.com/jobs/4021'", (yesterday,))
    selected_apply.review(jid, tid, "applied")
    with core.db() as db:
        assert db.execute("SELECT at FROM applications WHERE url='https://careers.example.com/jobs/4021'").fetchone()[0] == yesterday
        assert selected_apply._cap_usage(db) == (0, 0)


# ---------------------------------------------------------------- N16 (second half)
def test_n16_enqueue_counts_a_promotion_between_its_reads_once(candidate, monkeypatch):
    monkeypatch.setattr(core, "applied_today", REAL_APPLIED_TODAY)
    candidate["limits"]["max_applies_per_day_total"] = 2
    jid, tid = _unconfirmed_attempt(candidate, "https://careers.example.com/jobs/4101")
    with core.db() as db:
        task = dict(db.execute("SELECT * FROM application_tasks WHERE id=?", (tid,)).fetchone())
    cand = {"task_id": tid, "job_id": jid, "state": task["state"], "method": "career",
            "target_url": task["target_url"], "result": json.loads(task["result"])}
    real = selected_apply._uncertain_today
    promoted = []

    def read_then_promote(db):
        n = real(db)
        if not promoted:  # the employer's email confirms the attempt right after the uncertain count was read
            promoted.append(apply_confirm._confirm(cand, {"sent_at": time.time(), "message_id": "<n16@example.test>"}))
        return n

    monkeypatch.setattr(selected_apply, "_uncertain_today", read_then_promote)
    other = _add_job("https://careers.example.com/jobs/4102")
    with core.db() as db:  # clearly another job: two with the same name and no place are asked about, never applied to both
        db.execute("UPDATE jobs SET title='Office Manager' WHERE id=?", (other,))
    res = selected_apply.enqueue(candidate, [other], False)
    assert res.get("jobs") == 1, res  # one application today, cap two: one slot is left


# ---------------------------------------------------------------- N19
def test_n19_stop_between_enqueue_and_dispatch_is_not_a_started_run(candidate, monkeypatch):
    monkeypatch.setattr(core, "spawn", REAL_SPAWN)
    stop = [False]
    monkeypatch.setattr(autopilot, "stopped", lambda: stop[0])
    real_dispatch = core._dispatch_queue_locked

    def stop_then_dispatch():
        stop[0] = True  # STOP arrives after enqueue's own check, right before dispatch
        return real_dispatch()

    monkeypatch.setattr(core, "_dispatch_queue_locked", stop_then_dispatch)
    jid = _add_job("https://careers.example.com/jobs/4201")
    res = selected_apply.enqueue(candidate, [jid], False)
    assert "error" in res and "run_id" not in res and res.get("jobs") == 0, res
    assert [s["job_id"] for s in res["skipped"]] == [jid] and "paused" in res["skipped"][0]["reason"].lower()
    with core.db() as db:
        assert db.execute("SELECT state FROM application_tasks WHERE job_id=?", (jid,)).fetchone()[0] == "cancelled"
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "scored"


def test_n19_spawn_reports_a_stop_cancelled_run_as_not_started(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    res = core.spawn("applications-selected", PASS, core.ROOT, {}, False, {"lane": "career-1"})
    assert res["not_started"] is True and res["state"] == "cancelled" and res.get("reason")
    assert core.run_status(res["run_id"], 0)["running"] is False


def test_n19_spawn_reports_a_dispatch_time_cap_refusal_as_not_started(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    monkeypatch.setattr(core, "running_runs", lambda: [])
    monkeypatch.setattr(core, "applied_today", lambda: 3)  # the allowance ran out between request and dispatch
    # The dispatcher reloads the owner's profile (N8): live runs are still allowed, so the cap is the reason.
    monkeypatch.setattr(core, "load_profile", lambda: {"safety": {"confirmed_by_user": True},
                                                       "limits": {"max_applies_per_day_total": 3},
                                                       "autopilot": {"career_apply_max_per_day": 40}})
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(core, "_launch", lambda *a, **kw: pytest.fail("a refused run must not launch"))
    res = core.spawn("apply-linkedin", PASS, core.ROOT, {"JOBHUB_DAILY_CAP": "3"}, False,
                     {"platform": "linkedin", "limit": 1, "dry_run": False})
    assert res["not_started"] is True and res["state"] == "refused" and "cap" in res["reason"].lower()


def test_n19_mixed_lanes_count_only_the_started_lane(candidate, monkeypatch):
    def spawn(kind, argv, cwd, env, dry_run, args):
        if args["lane"] == "career-1":
            return {"run_id": "r-c1", "pid": 0, "dry_run": dry_run, "not_started": True, "state": "cancelled",
                    "reason": "Applications were paused before this run started; nothing was sent."}
        return {"run_id": f"ok-{args['lane']}", "dry_run": dry_run}

    monkeypatch.setattr(core, "spawn", spawn)
    c1 = _add_job("https://careers.example.com/jobs/4211")
    b1 = _add_job("https://www.linkedin.com/jobs/view/4212", source="linkedin")
    res = selected_apply.enqueue(candidate, [c1, b1], False)
    assert res["jobs"] == 1 and res["job_run_ids"] == {str(b1): "ok-board"}
    assert [s["job_id"] for s in res["skipped"]] == [c1]
    with core.db() as db:
        assert db.execute("SELECT state FROM application_tasks WHERE job_id=?", (c1,)).fetchone()[0] == "cancelled"


# ---------------------------------------------------------------- N11
def _wait(pred, timeout=40.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.2)
    return False


def test_n11_stdio_server_starts_deferred_children_without_another_tool_call(tmp_path, monkeypatch):
    hub = Path(core.__file__).resolve().parent
    env = {**os.environ, "JOBHUB_DB": str(core.DB_PATH), "JOBHUB_RUNS_DIR": str(core.RUNS),
           "JOBHUB_SECRETS_DIR": str(tmp_path / "sec"), "JOBHUB_SCHEDULER": "0", "JOBHUB_SMART_ANSWERS": "0"}
    env.pop("JOBHUB_DEFER_DISPATCH", None)
    server = subprocess.Popen([sys.executable, str(hub / "server.py")], cwd=str(tmp_path), env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    kid = None
    try:
        # A finished coordinator (JOBHUB_DEFER_DISPATCH=1) left its child queued.
        monkeypatch.setenv("JOBHUB_DEFER_DISPATCH", "1")
        kid = core.spawn("childwork", [sys.executable, "-c", "import time; time.sleep(60)"], tmp_path, {}, True, {})
        monkeypatch.delenv("JOBHUB_DEFER_DISPATCH")
        assert kid.get("queued") is True
        # Poll status only: the server's own queue loop must start the child.
        assert _wait(lambda: core.run_status(kid["run_id"], 0).get("running") is True), core.run_status(kid["run_id"], 0)
    finally:
        if kid:
            core.cancel_run(kid["run_id"])
        server.stdin.close()
        try:
            server.wait(timeout=20)
        except subprocess.TimeoutExpired:
            server.kill()


@pytest.fixture
def fresh_scheduler(monkeypatch):
    for name in ("_thread", "_queue_thread", "_tick_heartbeat", "_queue_heartbeat", "_started_at"):
        monkeypatch.setattr(scheduler, name, None)
    monkeypatch.setattr(scheduler, "_watchdog_restarted", set())


def test_n11_api_with_scheduler_disabled_still_runs_the_queue_dispatcher(fresh_scheduler, monkeypatch):
    started = []
    monkeypatch.setenv("JOBHUB_SCHEDULER", "0")
    monkeypatch.setattr(core, "start_queue_dispatcher", lambda *a, **kw: started.append(True) or True)
    monkeypatch.setattr(scheduler, "_start_tick_thread", lambda: pytest.fail("no alarm thread when disabled"))
    assert scheduler.start() is False
    assert started == [True]


def test_n11_queue_dispatcher_loop_serves_only_the_database_it_started_for(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "dispatch_queue", lambda: calls.append(core.DB_PATH) or [])
    monkeypatch.setattr(core, "_queue_dispatcher", None)
    assert core.start_queue_dispatcher(interval=0.05) is True
    assert core.start_queue_dispatcher(interval=0.05) is False  # one loop per process
    thread = core._queue_dispatcher
    assert _wait(lambda: len(calls) >= 2, timeout=5)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "other.db")
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert set(calls) == {tmp_path / "hub.db"}
