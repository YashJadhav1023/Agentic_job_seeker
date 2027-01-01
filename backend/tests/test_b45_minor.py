"""Tests for Build 45 small-fixes lane (findings 7, 8, 9)."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

import pytest

import core
import review_inbox
import selected_apply
import server_apply

PASS = [sys.executable, "-c", "pass"]


@pytest.fixture
def ready_env(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"apply_limits": {"linkedin": 2, "naukri": 2}, "career_apply": True},
        "hr_outreach": {"one_email_per_company_days": 60},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)
    with core.db():
        pass
    return profile


def _insert_job(url, *, source="linkedin", title="Software Engineer", company="ExampleCo",
                location="Pune", description="Build reliable Python services.", status="scored",
                score=80.0, apply_url=""):
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,status,score,matched,apply_url) "
            "VALUES(?,?,?,?,?,?,?,?, '[]', ?)",
            (source, url, title, company, location, description, status, score, apply_url),
        )
        return cur.lastrowid


def _insert_task(job_id, *, state, target_url="", dry_run=0, result=None, method="career",
                 updated_at="2026-12-25T10:00:00+05:30"):
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
            "previous_status,created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"b-{job_id}-{state}-{dry_run}-{updated_at}", job_id, "run-1", method,
             target_url or f"https://example.com/apply/{job_id}", dry_run, state, "scored",
             updated_at, updated_at, json.dumps(result or {})),
        )
        return cur.lastrowid


def _insert_app(url, status="applied", title="Software Engineer", company="ExampleCo"):
    with core.db() as db:
        db.execute(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            ("linkedin", title, company, "Pune", url, status, core.now_iso()),
        )


def _all_jobs_dict():
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY score DESC, id ASC")]


def _reference_ready_ids(rows):
    """Reference per-row _submission_guard evaluation matching original _ready_rows."""
    ids = set()
    with core.db() as db:
        for row in rows:
            try:
                chosen = selected_apply.route(row)
            except ValueError:
                continue
            if isinstance(selected_apply._submission_guard(db, row, chosen["target_url"]), dict):
                continue
            ids.add(row["id"])
    return [row["id"] for row in rows if row["id"] in ids]


# ---------------------------------------------------------------- Finding 7
def test_ready_rows_loads_submission_guard_once_with_parity(ready_env, monkeypatch):
    # Shape 1: applied copy (different URL, same vacancy)
    _insert_job("https://www.naukri.com/job-listings-devops-1", source="naukri",
                title="DevOps Engineer", company="AppliedCopyCo", location="Pune",
                description="Run Kubernetes clusters in Pune.", status="applied", score=99)
    applied_copy = _insert_job("https://www.linkedin.com/jobs/view/10001", source="linkedin",
                               title="DevOps Engineer", company="AppliedCopyCo", location="Pune",
                               description="Run Kubernetes clusters in Pune.", status="scored", score=98)

    # Shape 2: applied ledger URL
    applied_url = _insert_job("https://www.linkedin.com/jobs/view/10002", company="AppliedUrlCo",
                              title="Backend Engineer", score=97)
    _insert_app("https://www.linkedin.com/jobs/view/10002/", status="applied",
                company="AppliedUrlCo", title="Backend Engineer")

    # Shape 3: applied task sharing target_url
    prior_applied = _insert_job("https://boards.greenhouse.io/taskco/jobs/1", source="career",
                                company="TaskCo", title="SRE", location="Mumbai",
                                description="Own monitoring.", status="scored", score=96)
    _insert_task(prior_applied, state="applied",
                 target_url="https://boards.greenhouse.io/taskco/jobs/shared-1")
    shared_task_copy = _insert_job("https://www.linkedin.com/jobs/view/10003", company="TaskCopyCo",
                                   title="Different Title", location="Delhi",
                                   description="Different desc.",
                                   apply_url="https://boards.greenhouse.io/taskco/jobs/shared-1", score=95)

    # Shape 4: uncertain attempt (copy of form_unconfirmed + direct uncertain task)
    _insert_job("https://boards.greenhouse.io/uncertainco/jobs/2", source="career",
                title="Platform Engineer", company="UncertainCo", location="Bengaluru",
                description="Build internal developer platform.", status="form_unconfirmed", score=94)
    uncertain_copy = _insert_job("https://www.linkedin.com/jobs/view/10004", source="linkedin",
                                 title="Platform Engineer", company="UncertainCo", location="Bengaluru",
                                 description="Build internal developer platform.", status="scored", score=93)

    uncertain_task_job = _insert_job("https://www.linkedin.com/jobs/view/10005", company="UncertainTaskCo",
                                     title="Cloud Engineer", score=92)
    _insert_task(uncertain_task_job, state="needs_review",
                 result={"status": "unconfirmed", "submission_attempted": True})

    # Shape 4b: dry-run non-unconfirmed must NOT block; dry-run form_unconfirmed MUST block
    dry_ok_job = _insert_job("https://www.linkedin.com/jobs/view/10006", company="DryOkCo",
                             title="Cloud Engineer", location="Pune",
                             description="Dry preview only.", score=91)
    _insert_task(dry_ok_job, state="requires_input", dry_run=1,
                 result={"status": "unresolved", "submission_attempted": False})
    dry_uncertain_job = _insert_job("https://www.linkedin.com/jobs/view/10007", company="DryUncertainCo",
                                    title="Cloud Engineer", location="Pune",
                                    description="Dry run hit submit.", score=90)
    _insert_task(dry_uncertain_job, state="form_unconfirmed", dry_run=1,
                 result={"status": "unconfirmed", "submission_attempted": True})

    # Shape 4c: needs_review with explicit submission_attempted=False must NOT block
    safe_review_job = _insert_job("https://www.linkedin.com/jobs/view/10008", company="SafeReviewCo",
                                  title="Infra Engineer", location="Chennai",
                                  description="Never clicked submit.", score=89)
    _insert_task(safe_review_job, state="needs_review", dry_run=0,
                 result={"status": "no_form", "submission_attempted": False})

    # Shape 5: active run (running / queued) - excluded from _submission_guard
    running_job = _insert_job("https://www.linkedin.com/jobs/view/10009", company="RunningCo",
                              title="Systems Engineer", location="Hyderabad",
                              description="Active running task.", score=88)
    _insert_task(running_job, state="running", dry_run=0)
    queued_job = _insert_job("https://www.linkedin.com/jobs/view/10010", company="QueuedCo",
                             title="Systems Engineer", location="Noida",
                             description="Active queued task.", score=87)
    _insert_task(queued_job, state="queued", dry_run=0)

    # Shape 6: closed job
    closed_job = _insert_job("https://www.linkedin.com/jobs/view/10011", company="ClosedCo",
                             title="DevOps Lead", status="closed", score=86)

    # Shape 7: clean jobs (enough to expose N*M query scanning)
    clean_jobs = [
        _insert_job(f"https://www.linkedin.com/jobs/view/{20000 + i}", company=f"CleanCo{i}",
                    title=f"Engineer {i}", location="Pune",
                    description=f"Unique clean role {i}.", score=80 - i)
        for i in range(12)
    ]

    all_rows = [r for r in _all_jobs_dict() if r["status"] in ("scored", "closed")]
    expected_ids = _reference_ready_ids(all_rows)
    assert applied_copy not in expected_ids
    assert applied_url not in expected_ids
    assert shared_task_copy not in expected_ids
    assert uncertain_copy not in expected_ids
    assert uncertain_task_job not in expected_ids
    assert dry_uncertain_job not in expected_ids
    assert closed_job not in expected_ids
    assert dry_ok_job in expected_ids
    assert safe_review_job in expected_ids
    assert running_job in expected_ids
    assert queued_job in expected_ids
    for cid in clean_jobs:
        assert cid in expected_ids

    # Count calls to _submission_guard and SQL queries inside _ready_rows
    guard_calls = 0
    real_guard = selected_apply._submission_guard

    def spy_guard(*a, **kw):
        nonlocal guard_calls
        guard_calls += 1
        return real_guard(*a, **kw)

    monkeypatch.setattr(selected_apply, "_submission_guard", spy_guard)

    sql_counts = {"applications": 0, "application_tasks": 0}
    real_db = core.db

    class _CountingConn:
        def __init__(self, conn):
            self._conn = conn

        def execute(self, sql, *a, **kw):
            low = sql.lower()
            if "from applications" in low:
                sql_counts["applications"] += 1
            if "application_tasks" in low:
                sql_counts["application_tasks"] += 1
            return self._conn.execute(sql, *a, **kw)

        def __getattr__(self, name):
            return getattr(self._conn, name)

    class _CountingCtx:
        def __init__(self, ctx):
            self._ctx = ctx

        def __enter__(self):
            return _CountingConn(self._ctx.__enter__())

        def __exit__(self, *a):
            return self._ctx.__exit__(*a)

    monkeypatch.setattr(core, "db", lambda: _CountingCtx(real_db()))

    got = server_apply._ready_rows(all_rows)
    assert [r["id"] for r in got] == expected_ids
    assert guard_calls == 0, f"_ready_rows called _submission_guard {guard_calls} times"
    assert sql_counts["applications"] <= 1, f"applications scanned {sql_counts['applications']} times"
    assert sql_counts["application_tasks"] <= 2, f"application_tasks scanned {sql_counts['application_tasks']} times"

    # Exact dict parity between snapshot guard and _submission_guard on every row shape
    from posting_identity import same_vacancy, vacancy_parts
    with real_db() as db:
        snap = server_apply._submission_guard_snapshot(db, selected_apply, vacancy_parts)
        for row in all_rows:
            chosen = selected_apply.route(row)
            assert server_apply._guard_blocked(snap, row, chosen["target_url"], same_vacancy, vacancy_parts) == real_guard(
                db, row, chosen["target_url"]
            ), f"Mismatch on job {row['id']} ({row['company']})"


# ---------------------------------------------------------------- Finding 8
def test_review_inbox_shows_after_submit_screenshot_for_unconfirmed_attempts():
    j_both = _insert_job("https://www.linkedin.com/jobs/view/30001", company="BothCo")
    _insert_task(j_both, state="form_unconfirmed", result={
        "status": "unconfirmed",
        "submission_attempted": True,
        "screenshot": "/shots/before.png",
        "after_submit_screenshot": "/shots/after-submit.png",
    })

    j_fallback = _insert_job("https://www.linkedin.com/jobs/view/30002", company="FallbackCo")
    _insert_task(j_fallback, state="form_unconfirmed", result={
        "status": "unconfirmed",
        "submission_attempted": True,
        "screenshot": "/shots/only-before.png",
    })

    j_other = _insert_job("https://www.linkedin.com/jobs/view/30003", company="OtherCo")
    _insert_task(j_other, state="requires_input", result={
        "status": "unresolved",
        "reason_code": "ats_unanswered",
        "screenshot": "/shots/form.png",
        "after_submit_screenshot": "/shots/unexpected-after.png",
    })

    by_job = {item["job_id"]: item for item in review_inbox.items()}
    assert by_job[j_both]["need"] == "check_sent"
    assert by_job[j_both]["screenshot"] == "/shots/after-submit.png"
    assert by_job[j_fallback]["screenshot"] == "/shots/only-before.png"
    assert by_job[j_other]["screenshot"] == "/shots/form.png"


# ---------------------------------------------------------------- Finding 9
def _insert_queued(rid: str, kind: str, *, dry_run: int = 1, queued_at: str):
    with core.db() as c:
        c.execute(
            "INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (rid, kind, json.dumps(PASS), str(core.ROOT), "{}", dry_run, "{}", "", queued_at),
        )


def _set_pause(platform: str, *, at: str, blocked_until: str, reason: str):
    with core.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO platform_state(platform,blocked_until,reason,at) VALUES(?,?,?,?)",
            (platform, blocked_until, reason, at),
        )


def test_active_duplicate_ignores_queued_run_about_to_be_cancelled_by_pause(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text(encoding="utf-8")
    src = src.replace("/app/data/resume.pdf", str(resume))
    prof = tmp_path / "profile.yaml"
    prof.write_text(src, encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", prof)

    now = datetime.now().astimezone()
    queued_at = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
    paused_at = (now - timedelta(minutes=2)).isoformat(timespec="seconds")
    until = (now + timedelta(hours=2)).replace(microsecond=0).replace(tzinfo=None).isoformat()

    _insert_queued("apply-naukri-paused", "apply-naukri", dry_run=1, queued_at=queued_at)
    _set_pause("naukri", at=paused_at, blocked_until=until, reason="Naukri human_check not answered")

    # Pre-pause queued Naukri run must NOT be reported as an active duplicate.
    assert core._active_duplicate("apply-naukri", dry_run=True) is None

    # A non-paused queued LinkedIn run MUST still be reported as duplicate.
    _insert_queued("apply-linkedin-live-q", "apply-linkedin", dry_run=1, queued_at=queued_at)
    dup_li = core._active_duplicate("apply-linkedin", dry_run=True)
    assert dup_li is not None and dup_li["run_id"] == "apply-linkedin-live-q" and dup_li["queued"] is True

    # A Naukri run queued AFTER the pause began is not cancelled by the pause, so it still dedupes.
    after_pause = (now + timedelta(seconds=10)).isoformat(timespec="seconds")
    _insert_queued("apply-naukri-after-pause", "apply-naukri", dry_run=1, queued_at=after_pause)
    dup_nk = core._active_duplicate("apply-naukri", dry_run=True)
    assert dup_nk is not None and dup_nk["run_id"] == "apply-naukri-after-pause"
