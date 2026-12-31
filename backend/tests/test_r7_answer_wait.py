"""A job that times out while the form waits for the user's answer was never submitted.

Seen live on 2026-12-15 (job 139): about 20 s into a LinkedIn Easy Apply the bot asked
"Phone country code*" in the app, the question stays open for 15 minutes, and the 360 s job
limit fired while it waited. The job was then stored as form_unconfirmed and never retried,
although nothing had been clicked.
"""
import json
import time

import pytest

import autopilot
import career_apply
import career_apply_browser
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
        return db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES('naukri',?,'Engineer','Example','scored',80,'[]')",
                          (url,)).lastrowid


def task_result(job_id):
    with core.db() as db:
        row = db.execute("SELECT state,result FROM application_tasks WHERE job_id=?", (job_id,)).fetchone()
    return row["state"], json.loads(row["result"])


def slow_answer(*_a, **_kw):
    end = time.monotonic() + 20
    while time.monotonic() < end:  # the user has not answered yet
        time.sleep(0.02)
    return None


def run_one(candidate, monkeypatch, submitted_before_question):
    # B50: the owner's wait pauses the job limit only up to its own budget; past it the job limit fires as before.
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 0.5)
    monkeypatch.setattr(selected_apply, "_OWNER_WAIT_USED", 0.0)
    # A question the owner cannot answer in the time left is not shown at all; this one is, and the limit cuts its wait.
    monkeypatch.setattr(career_apply_browser, "OWNER_FILL_SEC", 0)
    monkeypatch.setattr("attention.MIN_ANSWER_SEC", 0.1)
    job_id = add_job("https://www.naukri.com/job-listings-engineer-example-60")
    queued = selected_apply.enqueue(candidate, [job_id], False)

    def execute(job, method, dry_run):
        progress = {"submission_attempted": submitted_before_question}
        job["_apply_progress"] = progress
        ask = career_apply_browser.make_user_asker(candidate, job)
        ask("Phone country code*", ["Inde (+91)", "Canada (+1)"])
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **kw: None)
    return task_result(job_id)


def test_timeout_while_waiting_for_an_answer_asks_for_input_and_stays_retryable(candidate, monkeypatch):
    import attention
    monkeypatch.setattr(attention, "ask_value", slow_answer)
    state, result = run_one(candidate, monkeypatch, submitted_before_question=False)
    assert state == "requires_input"
    assert result["reason_code"] == "answer_pending"
    assert "Phone country code" in result["reason"]
    assert result["submission_attempted"] is False
    assert "_awaiting_answer" not in result and "_apply_progress" not in result


def test_timeout_after_a_submit_click_still_counts_as_unconfirmed(candidate, monkeypatch):
    import attention
    monkeypatch.setattr(attention, "ask_value", slow_answer)
    state, result = run_one(candidate, monkeypatch, submitted_before_question=True)
    assert state == "form_unconfirmed"
    assert result["reason_code"] == "job_timeout"


def test_answered_question_clears_the_waiting_mark(candidate, monkeypatch):
    import attention
    monkeypatch.setattr(attention, "ask_value", lambda *a, **kw: "Inde (+91)")
    job = {"title": "Engineer", "company": "Example", "url": "https://example.test/job/1"}
    ask = career_apply_browser.make_user_asker(candidate, job)
    assert ask("Phone country code*", ["Inde (+91)"]) == "Inde (+91)"
    assert "_awaiting_answer" not in job
