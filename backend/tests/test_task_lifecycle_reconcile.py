"""A run that ends for any reason must not leave application_tasks 'queued'/'running'.

Seen live on 2026-12-14: the launcher killed an Autopilot at its timeout and the
stale 'running' rows made Schedule and STOP think work was still active.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

import autopilot
import career_apply
import core


def add_job(url, status="scored"):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES('career',?,'Engineer','Example',?,80,'[]')",
                          (url, status)).lastrowid


def add_task(job_id, url, run_id, state, dry=0):
    now = core.now_iso()
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
                   "VALUES(?,?,?,'career',?,?,?,'scored',?,?)", (f"b{job_id}", job_id, run_id, url, dry, state, now, now))
        if not dry:
            db.execute("UPDATE jobs SET status='queued' WHERE id=?", (job_id,))


def task(job_id):
    with core.db() as db:
        return dict(db.execute("SELECT * FROM application_tasks WHERE job_id=?", (job_id,)).fetchone())


def job_status(job_id):
    with core.db() as db:
        return db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()[0]


def test_launcher_timeout_finalizes_its_running_and_queued_tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_RUNS_DIR", str(core.RUNS))
    monkeypatch.setenv("JOBHUB_SECRETS_DIR", str(tmp_path / "empty-secrets"))
    monkeypatch.setenv("JOBHUB_PROFILE", str(core.ROOT / "profile.example.yaml"))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    running = add_job("https://careers.example.com/jobs/40")
    queued = add_job("https://careers.example.com/jobs/270")
    worker = tmp_path / "worker.py"
    # The worker claims one task, leaves the next queued, then hangs until the launcher kills it.
    worker.write_text(
        "import os,sqlite3,sys,time\n"
        "rid = os.environ['JOBHUB_RUN_ID']\n"
        f"c = sqlite3.connect({str(core.DB_PATH)!r})\n"
        "c.execute(\"UPDATE application_tasks SET run_id=?\", (rid,))\n"
        f"c.execute(\"UPDATE application_tasks SET state='running' WHERE job_id=?\", ({running},))\n"
        "c.commit(); c.close()\n"
        "time.sleep(60)\n", encoding="utf-8")
    add_task(running, "https://careers.example.com/jobs/40", "", "queued")
    add_task(queued, "https://careers.example.com/jobs/270", "", "queued")
    result = core.spawn("lifecycle-fixture", [sys.executable, str(worker)], core.ROOT, {"JOBHUB_RUN_TIMEOUT": "3"}, False, {})
    try:
        exitfile = Path(result["log"] + ".exit")
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not (exitfile.exists() and task(running)["state"] not in ("queued", "running")
                                                   and task(queued)["state"] not in ("queued", "running")):
            time.sleep(0.1)
        assert exitfile.read_text().strip() == "124"
        # The claimed live attempt may have clicked submit: review, never retry.
        assert task(running)["state"] == "needs_review"
        assert json.loads(task(running)["result"])["submission_confirmed"] is False
        assert job_status(running) == "form_unconfirmed"
        # The never-started job is released and restored.
        assert task(queued)["state"] == "cancelled"
        assert job_status(queued) == "scored"
    finally:
        core.cancel_run(result["run_id"])


def test_form_phase_timeout_finalizes_career_tasks_of_this_run(monkeypatch):
    jid = add_job("https://careers.example.com/jobs/270")
    add_task(jid, "https://careers.example.com/jobs/270", "autopilot-live-1", "running")
    monkeypatch.setenv("JOBHUB_RUN_ID", "autopilot-live-1")
    # The Autopilot itself is still running; only its career subprocess was killed.
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(career_apply, "eligible", lambda *a, **kw: ([{"id": jid}], ""))

    def hung(*a, **kw):
        raise subprocess.TimeoutExpired(a[0], kw.get("timeout"))

    monkeypatch.setattr(autopilot.subprocess, "run", hung)
    assert "error" in autopilot.form_phase({}, {"career_apply": True}, False)
    assert task(jid)["state"] == "needs_review"
    assert job_status(jid) == "form_unconfirmed"


def test_autopilot_start_releases_tasks_of_a_dead_run(monkeypatch):
    jid = add_job("https://careers.example.com/jobs/41")
    add_task(jid, "https://careers.example.com/jobs/41", "autopilot-killed-earlier", "running")
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a, **kw: 0)
    autopilot.run({"dry_run": True, "discover": False, "apply": False, "form": False, "email": False})
    assert task(jid)["state"] == "needs_review"
    assert job_status(jid) == "form_unconfirmed"
