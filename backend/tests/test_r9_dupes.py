"""Regression tests for cross-source duplicate vacancies and progress-report fixes."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import automation_progress
import core
import selected_apply
from test_selected_apply import candidate  # noqa: F401 - pytest fixture


def add_job(url, *, source="linkedin", title="Backend Engineer", company="Acme Corp",
            location="", description="", status="scored", apply_url=""):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,status,score,matched,apply_url)"
            " VALUES(?,?,?,?,?,?,?,80,'[]',?)",
            (source, url, title, company, location, description, status, apply_url),
        ).lastrowid


def add_task(job_id, state, result, *, dry=0, ago=timedelta(days=1), tz=timezone.utc,
             method="linkedin", target=None, run_id=""):
    created = (datetime.now(timezone.utc) - ago).astimezone(tz).isoformat(timespec="seconds")
    with core.db() as db:
        return db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"b{job_id}-{state}-{ago}", job_id, run_id, method, target or f"https://example.invalid/{job_id}",
             dry, state, "scored", created, created, json.dumps(result)),
        ).lastrowid


def _guard_for(job_id: int):
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        return selected_apply._submission_guard(db, row, row["url"])


def test_duplicate_vacancy_across_sources_with_uncertain_attempt_is_refused(candidate):
    j_indeed = add_job(
        "https://in.indeed.com/viewjob?jk=199",
        source="indeed",
        company="Acme Corp",
        title="Backend Engineer",
        location="Bengaluru, India",
        status="form_unconfirmed",
    )
    j_linkedin = add_job(
        "https://www.linkedin.com/jobs/view/203",
        source="linkedin",
        company="Acme Corp",
        title="Backend Engineer",
        location="Bengaluru, India",
        status="scored",
    )
    out = selected_apply.enqueue(candidate, [j_linkedin], False)
    assert out["jobs"] == 0
    assert out["skipped"][0]["job_id"] == j_linkedin
    assert out["skipped"][0]["reason"] == (
        f"Another copy of this posting (job {j_indeed}) already has an application or an uncertain attempt."
    )


def test_duplicate_vacancy_same_description_fingerprint_is_refused(candidate):
    j_indeed = add_job(
        "https://in.indeed.com/viewjob?jk=201",
        source="indeed",
        company="Acme Corp",
        title="Backend Engineer",
        location="Bengaluru, KA",
        description="Build distributed Python services and APIs for our core platform team.",
        status="scored",
    )
    add_task(
        j_indeed,
        "applied",
        {"status": "applied", "submission_confirmed": True, "submission_attempted": True},
        method="career",
        target="https://careers.acme.test/jobs/201",
    )
    j_linkedin = add_job(
        "https://www.linkedin.com/jobs/view/207",
        source="linkedin",
        company="Acme Corp.",
        title="Backend Engineer",
        location="Bengaluru, Karnataka, India",
        description="  build distributed python services\nand APIs for our core platform team. ",
        status="scored",
    )
    out = selected_apply.enqueue(candidate, [j_linkedin], False)
    assert out["jobs"] == 0
    assert out["skipped"][0]["reason"] == (
        f"Another copy of this posting (job {j_indeed}) already has an application or an uncertain attempt."
    )


def test_duplicate_vacancy_with_only_previews_is_not_refused(candidate):
    j_indeed = add_job(
        "https://in.indeed.com/viewjob?jk=301",
        source="indeed",
        company="Acme Corp",
        title="Backend Engineer",
        location="Pune, India",
        status="scored",
    )
    add_task(
        j_indeed,
        "previewed",
        {"status": "dry_filled", "dry_run": True},
        dry=1,
        method="career",
        target="https://careers.acme.test/jobs/301",
    )
    j_linkedin = add_job(
        "https://www.linkedin.com/jobs/view/302",
        source="linkedin",
        company="Acme Corp",
        title="Backend Engineer",
        location="Pune, India",
        status="scored",
    )
    assert _guard_for(j_linkedin) is None


def test_different_location_and_different_description_is_not_refused(candidate):
    add_job(
        "https://in.indeed.com/viewjob?jk=401",
        source="indeed",
        company="Acme Corp",
        title="Backend Engineer",
        location="Pune, India",
        description="Pune platform team role.",
        status="applied",
    )
    j_linkedin = add_job(
        "https://www.linkedin.com/jobs/view/402",
        source="linkedin",
        company="Acme Corp",
        title="Backend Engineer",
        location="Mumbai, India",
        description="Mumbai platform team role.",
        status="scored",
    )
    assert _guard_for(j_linkedin) is None


def test_the_same_company_and_title_without_any_place_is_asked_not_applied_twice(candidate):
    """Neither row says where the job is: it may be the same one. Never two applications, so the second is left to him."""
    add_job(
        "https://in.indeed.com/viewjob?jk=501",
        source="indeed",
        company="Acme Corp",
        title="Backend Engineer",
        location="",
        description="",
        status="applied",
    )
    j_linkedin = add_job(
        "https://www.linkedin.com/jobs/view/502",
        source="linkedin",
        company="Acme Corp",
        title="Backend Engineer",
        location="",
        description="",
        status="scored",
    )
    found = _guard_for(j_linkedin)
    assert found["status"] == "unresolved" and "may be the same job" in found["reason"], found


GOOD = dict(
    status="applied",
    submission_confirmed=True,
    submission_attempted=True,
    dry_run=False,
    owner_help=False,
    model_answered=False,
)


def _report():
    with core.db() as db:
        return automation_progress.progress(db)


def test_cancelled_before_start_is_ignored_and_later_apply_counts(candidate):
    add_task(
        1,
        "cancelled",
        {
            "status": "cancelled",
            "reason": "The queued application run stopped before completing this job.",
            "submission_confirmed": False,
        },
        ago=timedelta(days=3),
    )
    add_task(1, "applied", GOOD, ago=timedelta(days=1))
    r = _report()
    assert r["jobs"] == 1 and r["hands_free"] == 1 and r["other"] == 0


def test_worker_spawn_failure_is_ignored_as_not_started(candidate):
    add_task(2, "failed", {"status": "error", "reason": "The application worker could not start."})
    r = _report()
    assert r["jobs"] == 0 and r["other"] == 0


def test_window_does_not_restart_dedup_over_all_time(candidate):
    add_task(3, "needs_review", {"status": "no_form", "submission_attempted": False}, ago=timedelta(days=8))
    add_task(3, "applied", GOOD, ago=timedelta(days=1))
    r = _report()
    assert r["jobs"] == 0 and r["hands_free"] == 0


def test_dead_running_task_counts_as_unknown_while_live_running_is_excluded(candidate, tmp_path, monkeypatch):
    dead_log = tmp_path / "dead.log"
    dead_log.write_text("")
    (tmp_path / "dead.log.exit").write_text("137\n")
    live_log = tmp_path / "live.log"
    live_log.write_text("")
    with core.db() as db:
        db.execute(
            "INSERT INTO runs(id,kind,args,started,log,pid,dry_run) VALUES('dead-run','applications-selected','{}',?,?,999999,0)",
            (core.now_iso(), str(dead_log)),
        )
        db.execute(
            "INSERT INTO runs(id,kind,args,started,log,pid,dry_run) VALUES('live-run','applications-selected','{}',?,?,123456,0)",
            (core.now_iso(), str(live_log)),
        )
    monkeypatch.setattr(core, "_alive", lambda pid, log="": pid == 123456)
    add_task(4, "running", {}, ago=timedelta(days=2), run_id="dead-run")
    add_task(5, "running", {}, ago=timedelta(minutes=5), run_id="live-run")
    add_task(6, "applied", GOOD)
    r = _report()
    assert r["jobs"] == 2 and r["unknown"] == 1 and r["hands_free"] == 1


def test_owner_marked_applied_in_review_inbox_is_assisted(candidate):
    import review_inbox

    j1 = add_job("https://www.linkedin.com/jobs/view/701", title="Role A", company="Co A")
    add_task(
        j1,
        "requires_input",
        {"status": "unresolved", "submission_attempted": False, "owner_help": False, "dry_run": False},
    )
    out = review_inbox.act("mark_applied", [j1])
    assert out["done"] == [j1]

    add_task(
        702,
        "applied",
        {
            "status": "unresolved",
            "submission_attempted": False,
            "owner_help": False,
            "dry_run": False,
            "reviewed_by": "user",
        },
    )
    r = _report()
    assert r["jobs"] == 2 and r["assisted"] == 2 and r["unknown"] == 0 and r["review"] == 0


def test_same_vacancy_under_two_job_ids_counts_once_in_progress(candidate):
    j1 = add_job(
        "https://www.linkedin.com/jobs/view/60",
        company="Acme Corp",
        title="Platform Engineer",
        location="Pune, India",
        description="Build platform services.",
    )
    j2 = add_job(
        "https://www.linkedin.com/jobs/view/383",
        company="Acme Corp",
        title="Platform Engineer",
        location="Pune, India",
        description="Build platform services.",
    )
    j3 = add_job(
        "https://www.linkedin.com/jobs/view/384",
        company="Acme Corp",
        title="Platform Engineer",
        location="Mumbai, India",
        description="Different Mumbai role.",
    )
    add_task(j1, "needs_review", {"status": "no_form", "submission_attempted": False}, ago=timedelta(days=2))
    add_task(j2, "applied", GOOD, ago=timedelta(days=1))
    add_task(j3, "applied", GOOD, ago=timedelta(days=1))
    r = _report()
    assert r["jobs"] == 2 and r["review"] == 1 and r["hands_free"] == 1


@pytest.mark.parametrize("left,right,expected", [
    ("MH, India", "Pune Division, Maharashtra, India", True),       # live jobs 199/203 and 201/207 (Indeed vs LinkedIn)
    ("Pune, Maharashtra, India", "Pune Division, Maharashtra, India", True),
    ("Mumbai, Maharashtra", "Pune, Maharashtra", False),            # same state, different city
    ("Bengaluru, Karnataka, India", "Pune, Maharashtra, India", False),
    ("Remote", "Pune, Maharashtra", False),
    ("", "Pune, Maharashtra", False),
])
def test_same_vacancy_matches_the_same_place_written_differently(left, right, expected):
    import posting_identity
    a = {"company": "Acme Corp", "title": "Cloud Engineer", "location": left, "description": ""}
    b = {"company": "Acme Corp", "title": "Cloud Engineer", "location": right, "description": "Different text"}
    assert posting_identity.same_vacancy(a, b) is expected


def test_indeed_copy_with_uncertain_attempt_blocks_the_linkedin_copy(candidate):
    indeed = add_job("https://in.indeed.com/viewjob?jk=abc123", source="jobspy-indeed", title="Cloud Engineer",
                     company="Acme Corp", location="MH, India", status="form_unconfirmed")
    add_task(indeed, "form_unconfirmed", {"status": "unconfirmed", "submission_attempted": True}, method="career")
    linkedin = add_job("https://www.linkedin.com/jobs/view/4000000001", source="jobspy-linkedin",
                       title="Cloud Engineer", company="Acme Corp", location="Pune Division, Maharashtra, India")
    guard = _guard_for(linkedin)
    assert guard and guard["blocking_job_id"] == indeed and guard["submission_attempted"] is False
