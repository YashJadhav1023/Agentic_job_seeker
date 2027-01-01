"""One stuck application page must not hold the whole selected-apply run.

Seen live on 2026-12-14: a Naukri apply hung ~30 min and blocked Autopilot
until the 2700 s launcher timeout.
"""
import json
import time

import pytest

import autopilot
import career_apply
import core
import selected_apply


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5, "apply_job_timeout_sec": 1},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "selected-1", "dry_run": a[4]})
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    return profile


def add_job(url):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('naukri',?,'Engineer','Example',?,'scored',80,'[]')",
                          (url, 'Pune' if url.endswith('0') else 'Mumbai')).lastrowid


def states():
    with core.db() as db:
        return {r["job_id"]: (r["state"], json.loads(r["result"])) for r in db.execute("SELECT * FROM application_tasks")}


@pytest.mark.parametrize("dry,expected", [(False, "form_unconfirmed"), (True, "failed")])
def test_stuck_job_ends_at_its_time_limit_and_the_run_moves_on(candidate, dry, expected):
    # A Naukri preview never opens a browser (X-01), so the preview case times out on LinkedIn postings.
    base = "https://www.linkedin.com/jobs/view/" if dry else "https://www.naukri.com/job-listings-engineer-example-"
    stuck = add_job(base + "40")
    nxt = add_job(base + "41")
    queued = selected_apply.enqueue(candidate, [stuck, nxt], dry)
    calls = []

    def execute(job, method, dry_run):
        calls.append(job["id"])
        if job["id"] == stuck:
            end = time.monotonic() + 20
            while time.monotonic() < end:  # a page that never settles
                time.sleep(0.02)
        return {"status": "dry_filled" if dry_run else "applied", "submission_attempted": not dry_run,
                "submission_confirmed": not dry_run, "filled": 3}

    started = time.monotonic()
    summary = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **kw: None)
    assert time.monotonic() - started < 10
    assert calls == [stuck, nxt]  # no retry of the stuck job
    state, result = states()[stuck]
    assert state == expected
    assert result["reason_code"] == "job_timeout"
    assert states()[nxt][0] == ("previewed" if dry else "applied")
    assert summary["needs_review"] == 1


def test_job_time_limit_defaults_to_six_minutes():
    assert selected_apply.job_time_limit_sec({}) == 360
    assert selected_apply.job_time_limit_sec({"limits": {"apply_job_timeout_sec": 90}}) == 90
