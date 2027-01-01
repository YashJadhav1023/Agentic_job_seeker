"""Tests for prioritizing ready jobs, holding unanswered forms, and reporting held jobs."""
from datetime import datetime, timedelta, timezone
import json

import pytest

import autopilot
import core
import form_qa
import selected_apply
import server_apply


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {
            "apply_limits": {"linkedin": 2, "naukri": 2},
            "career_apply_max_per_day": 40,
            "company_blocklist": ["BlockedCorp"],
            "career_apply": False,
            "career_resolve": False,
        },
        "search": {"skills": ["python", "devops"], "locations": ["Pune"]},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": False, "state": "ok", "application_outcomes": []})
    spawned = []

    def spawn(kind, argv, cwd, env, dry_run, args):
        run = {"run_id": f"selected-{len(spawned) + 1}", "dry_run": dry_run}
        spawned.append({"kind": kind, "argv": argv, "args": args, **run})
        return run

    monkeypatch.setattr(core, "spawn", spawn)
    profile["_spawned"] = spawned
    with core.db():
        pass
    return profile


def add_job(url, *, source="linkedin", title="Software Engineer", company="ExampleCo",
            status="scored", score=80.0, apply_url=""):
    with core.db() as db:
        row = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES(?,?,?,?,?,?,'[]',?)",
            (source, url, title, company, status, score, apply_url),
        )
        return row.lastrowid


def describe(job_id, location, description):
    with core.db() as db:
        db.execute("UPDATE jobs SET location=?,description=? WHERE id=?", (location, description, job_id))


def listed(**args):
    out = server_apply.list_jobs({"status": "scored", **args})
    return out, [job["id"] for job in out["jobs"]]


def test_ready_only_excludes_unlinked_board_rows_and_keeps_employer_links(candidate, monkeypatch):
    linked = set()
    monkeypatch.setattr("login_helper.has_cookie", lambda path, names: path.name in linked)
    board = add_job("https://www.linkedin.com/jobs/view/6001", score=90.0, company="BoardCo")
    direct = add_job("https://www.linkedin.com/jobs/view/6002", score=80.0, company="DirectCo",
                     apply_url="https://boards.greenhouse.io/directco/jobs/6002")
    naukri = add_job("https://www.naukri.com/job-listings-engineer-6003", source="naukri", score=70.0, company="NaukriCo")

    ready, ids = listed(ready_only=True)
    assert ids == [direct]
    assert ready["total"] == ready["counts"]["scored"] == 1

    linked.add("linkedin")
    assert listed(ready_only=True)[1] == [board, direct]

    raw, ids = listed()
    assert ids == [board, direct, naukri]
    assert raw["total"] == raw["counts"]["scored"] == 3


def test_ready_only_collapses_duplicate_vacancies_before_paging(candidate, monkeypatch):
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)
    text = "Build and run the Python deployment platform for the payments team in Pune."
    board = add_job("https://www.linkedin.com/jobs/view/7001", score=95.0)
    employer = add_job("https://boards.greenhouse.io/exampleco/jobs/7002", source="career", score=85.0)
    describe(board, "Pune", text)
    describe(employer, "Pune", text)
    other_role = add_job("https://www.linkedin.com/jobs/view/7003", score=75.0)
    describe(other_role, "Mumbai", "Maintain the Android application used by warehouse staff in Mumbai.")

    first, first_ids = listed(ready_only=True, limit=1)
    assert first_ids == [employer]
    assert first["total"] == 2 and first["next_offset"] == 1
    second, second_ids = listed(ready_only=True, limit=1, offset=1)
    assert second_ids == [other_role]
    assert second["has_more"] is False

    history = server_apply.list_jobs({})
    assert [job["id"] for job in history["jobs"]] == [board, employer, other_role]


def test_blocked_top_scored_jobs_fill_slots_with_lower_scored_ready_jobs(candidate, monkeypatch):
    # Top-scored jobs blocked by: duplicate/applied history, blocklisted company, and unanswered-question hold.
    top_applied = add_job("https://www.linkedin.com/jobs/view/1001", score=99.0, company="AppliedCo")
    with core.db() as db:
        db.execute(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            ("linkedin", "Software Engineer", "AppliedCo", "Pune",
             "https://www.linkedin.com/jobs/view/1001", "applied", core.now_iso()),
        )
    add_job("https://www.linkedin.com/jobs/view/1002", score=98.0, company="BlockedCorp")
    top_held = add_job("https://www.linkedin.com/jobs/view/1003", score=97.0, company="HeldCo")
    selected_apply.remember_route(
        "linkedin",
        "https://www.linkedin.com/jobs/view/1003",
        False,
        {"status": "unresolved", "reason": "Missing expected CTC", "submission_attempted": False},
    )

    ready_high = add_job("https://www.linkedin.com/jobs/view/1004", score=85.0, company="ReadyOne")
    ready_low = add_job("https://www.linkedin.com/jobs/view/1005", score=80.0, company="ReadyTwo")
    add_job("https://www.linkedin.com/jobs/view/1006", score=70.0, company="ReadyThree")

    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a, **k: 0)
    monkeypatch.setattr("session_check.gate", lambda *a, **k: True)
    seen = []
    monkeypatch.setattr(
        selected_apply,
        "enqueue",
        lambda p, ids, dry: seen.append((ids, dry)) or {"run_id": "ranked-ready-1", "jobs": len(ids)},
    )

    result = autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", False)
    assert seen == [([ready_high, ready_low], False)]
    assert result["jobs"] == 2
    assert any(h["job_id"] == top_held and "Missing expected CTC" in h["reason"] for h in result.get("held_jobs", []))
    assert top_applied not in seen[0][0]


def test_held_job_skipped_until_question_answered_or_profile_changed(candidate, monkeypatch):
    jid = add_job("https://www.linkedin.com/jobs/view/2001", score=95.0, company="AlphaCo")
    monkeypatch.setattr("session_check.gate", lambda *a, **k: True)

    queued = selected_apply.enqueue(candidate, [jid], False)
    out = selected_apply.run(
        queued["task_id"],
        profile=candidate,
        execute=lambda *a: {
            "status": "unresolved",
            "reason_code": "input_required",
            "reason": "required fields not answerable: Why do you want to join AlphaCo?",
            "submission_attempted": False,
            "submission_confirmed": False,
        },
        emit=lambda *a, **k: None,
    )
    assert out["needs_review"] == 1

    # Nothing changed -> skipped in both selected_apply.enqueue and autopilot.apply_platform
    skipped = selected_apply.enqueue(candidate, [jid], False)
    assert "error" in skipped and skipped["jobs"] == 0
    plat = autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", False)
    assert plat.get("skipped")
    assert any(h["job_id"] == jid for h in plat.get("held_jobs", []))

    # Answering a question for a different company must NOT release AlphaCo's hold
    form_qa.remember("Why do you want to join BetaCo?", "Great team", company="BetaCo")
    assert "error" in selected_apply.enqueue(candidate, [jid], False)

    # Answering AlphaCo's question in form_qa releases the hold
    form_qa.record_unanswered("Why do you want to join AlphaCo?", [], company="AlphaCo")
    qid = form_qa.pending()[0]["id"]
    form_qa.save_answer(qid, "Exciting engineering challenges")
    resumed = selected_apply.enqueue(candidate, [jid], False)
    assert resumed["jobs"] == 1

    # Hold again, then test that changing a related profile field releases the hold
    selected_apply.run(
        resumed["task_id"],
        profile=candidate,
        execute=lambda *a: {
            "status": "requires_input",
            "reason": "Missing notice period",
            "submission_attempted": False,
            "submission_confirmed": False,
        },
        emit=lambda *a, **k: None,
    )
    assert "error" in selected_apply.enqueue(candidate, [jid], False)

    candidate["compensation"]["notice_period_days"] = 30
    resumed_after_profile = selected_apply.enqueue(candidate, [jid], False)
    assert resumed_after_profile["jobs"] == 1


def test_held_job_past_maximum_hold_retries_once(candidate):
    url = "https://www.linkedin.com/jobs/view/3001"
    jid = add_job(url, score=92.0, company="WaitCo")
    selected_apply.remember_route(
        "linkedin",
        url,
        False,
        {"status": "unresolved", "reason": "Missing relocation answer", "submission_attempted": False},
    )

    # Backdate the hold past 7 days
    key = selected_apply._hold_key("linkedin", url, False)
    hold = core.kv_get(key)
    past = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    hold["held_at"] = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    hold["until"] = past
    core.kv_set(key, hold)

    # Past max hold -> allowed to retry once
    first_retry = selected_apply.enqueue(candidate, [jid], False)
    assert first_retry["jobs"] == 1

    # If it stops on unanswered questions again without any info change, it is held and cannot retry a second time
    selected_apply.run(
        first_retry["task_id"],
        profile=candidate,
        execute=lambda *a: {
            "status": "unresolved",
            "reason": "Missing relocation answer",
            "submission_attempted": False,
            "submission_confirmed": False,
        },
        emit=lambda *a, **k: None,
    )
    second_retry = selected_apply.enqueue(candidate, [jid], False)
    assert "error" in second_retry and second_retry["jobs"] == 0


def test_run_summary_lists_held_jobs_and_reasons(candidate, monkeypatch):
    url = "https://www.linkedin.com/jobs/view/4001"
    jid = add_job(url, score=90.0, company="SummaryCo")
    selected_apply.remember_route(
        "linkedin",
        url,
        False,
        {"status": "unresolved", "reason": "Missing work authorization", "submission_attempted": False},
    )
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a, **k: 0)
    monkeypatch.setattr("session_check.gate", lambda *a, **k: True)

    summary = autopilot.run({
        "dry_run": False,
        "discover": False,
        "posts": False,
        "career": False,
        "careerops": False,
        "apply": True,
        "form": False,
        "email": False,
        "platforms": ["linkedin"],
    })
    assert "held_jobs" in summary
    assert any(h["job_id"] == jid and "Missing work authorization" in h["reason"] for h in summary["held_jobs"])


def test_caps_cooldowns_duplicates_uncertain_never_retry_and_preview_safety(candidate, monkeypatch):
    # 1. Uncertain submission never retries even if profile/QA changes
    uncertain_url = "https://www.linkedin.com/jobs/view/5001"
    uncertain_id = add_job(uncertain_url, score=99.0, company="UncertainCo")
    q1 = selected_apply.enqueue(candidate, [uncertain_id], False)
    selected_apply.run(
        q1["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False},
        emit=lambda *a, **k: None,
    )
    candidate["compensation"]["expected_ctc_inr"] = 2500000
    assert "error" in selected_apply.enqueue(candidate, [uncertain_id], False)

    # 2. Preview safety: dry=True does not mutate jobs.status or charge daily caps
    dry_url = "https://www.linkedin.com/jobs/view/5002"
    dry_id = add_job(dry_url, score=90.0, company="PreviewCo")
    q2 = selected_apply.enqueue(candidate, [dry_id], True)
    selected_apply.run(
        q2["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False},
        emit=lambda *a, **k: None,
    )
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (dry_id,)).fetchone()["status"] == "scored"
    # Preview cooldown still holds for dry=True
    assert "error" in selected_apply.enqueue(candidate, [dry_id], True)

    # 3. Daily cap still holds
    candidate["limits"]["max_applies_per_day_total"] = 1
    monkeypatch.setattr(core, "applied_today", lambda: 1)
    cap_id = add_job("https://www.linkedin.com/jobs/view/5003", score=88.0, company="CapCo")
    capped = selected_apply.enqueue(candidate, [cap_id], False)
    assert "error" in capped and capped["jobs"] == 0


def test_ready_only_keeps_emailable_jd_email_jobs_and_excludes_emailed_or_suppressed(candidate, monkeypatch):
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: False)
    candidate["hr_outreach"] = {"one_email_per_company_days": 60}

    indeed_emailable = add_job("https://in.indeed.com/viewjob?jk=em1", source="indeed", score=92.0, company="EmailCo")
    indeed_no_email = add_job("https://in.indeed.com/viewjob?jk=em2", source="indeed", score=91.0, company="NoEmailCo")
    linkedin_unlinked_email = add_job("https://www.linkedin.com/jobs/view/8001", source="linkedin", score=90.0, company="LiEmailCo")
    already_domain = add_job("https://in.indeed.com/viewjob?jk=em3", source="indeed", score=89.0, company="SentCo")
    suppressed_email = add_job("https://in.indeed.com/viewjob?jk=em4", source="indeed", score=88.0, company="SupCo")

    with core.db() as db:
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps(["hr@emailco.example"]), indeed_emailable))
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps(["jobs@liemailco.example"]), linkedin_unlinked_email))
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps(["hr@sentco.example"]), already_domain))
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps(["hr@supco.example"]), suppressed_email))
        db.execute(
            "INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
            ("recruiter@sentco.example", "sentco.example", "Hi", core.now_iso(), "sent"),
        )
        db.execute("INSERT INTO suppression(key,reason,at) VALUES(?,?,?)", ("supco.example", "unsub", core.now_iso()))

    out, ids = listed(ready_only=True)
    assert ids == [indeed_emailable, linkedin_unlinked_email]
    assert out["total"] == out["counts"]["scored"] == 2
    assert indeed_no_email not in ids
    assert already_domain not in ids
    assert suppressed_email not in ids


@pytest.mark.parametrize("address", ["noreply@acme.example", "privacy@acme.example", "hr@"])
def test_ready_only_does_not_count_an_address_autopilot_would_reject(candidate, monkeypatch, address):
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: False)
    junk = add_job("https://in.indeed.com/viewjob?jk=junk1", source="indeed", score=92.0, company="JunkCo")
    with core.db() as db:
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps([address]), junk))

    out, ids = listed(ready_only=True)
    assert junk not in ids


def test_ready_only_drops_jobs_refused_by_same_vacancy_guard(candidate, monkeypatch):
    """B1: a scored copy of an already-applied or uncertain vacancy is dropped from ready_only."""
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)
    applied_desc = "Manage Kubernetes clusters and Terraform pipelines in Pune."
    applied_copy = add_job("https://www.naukri.com/job-listings-devops-9001", source="naukri",
                           title="DevOps Engineer", company="AcmeLabs", status="applied", score=96.0)
    dup_scored = add_job("https://www.linkedin.com/jobs/view/9002", source="linkedin",
                         title="DevOps Engineer", company="AcmeLabs", status="scored", score=95.0)
    describe(applied_copy, "Pune", applied_desc)
    describe(dup_scored, "Pune", applied_desc)

    uncertain_desc = "Own monitoring, alerts and incident response for payments in Bengaluru."
    uncertain_copy = add_job("https://boards.greenhouse.io/betaops/jobs/9003", source="career",
                             title="Site Reliability Engineer", company="BetaOps", status="form_unconfirmed", score=91.0)
    uncertain_dup = add_job("https://www.linkedin.com/jobs/view/9004", source="linkedin",
                            title="Site Reliability Engineer", company="BetaOps", status="scored", score=90.0)
    describe(uncertain_copy, "Bengaluru", uncertain_desc)
    describe(uncertain_dup, "Bengaluru", uncertain_desc)

    good = add_job("https://www.linkedin.com/jobs/view/9005", source="linkedin",
                   title="Platform Engineer", company="GammaCloud", status="scored", score=80.0)
    describe(good, "Pune", "Build CI/CD workflows and observability for cloud teams.")

    out, ids = listed(ready_only=True)
    assert ids == [good]
    assert out["total"] == out["counts"]["scored"] == 1


def test_ready_only_keeps_emailable_row_when_route_raises_value_error(candidate, monkeypatch):
    """B1: rows without a form route still follow the JD-email rule."""
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: False)
    candidate["hr_outreach"] = {"one_email_per_company_days": 60}
    applied_desc = "Manage Kubernetes clusters and Terraform pipelines in Pune."
    applied_copy = add_job("https://www.naukri.com/job-listings-devops-9101", source="naukri",
                           title="DevOps Engineer", company="AcmeLabs", status="applied", score=96.0)
    dup_direct = add_job("https://boards.greenhouse.io/acmelabs/jobs/9102", source="career",
                         title="DevOps Engineer", company="AcmeLabs", status="scored", score=95.0)
    describe(applied_copy, "Pune", applied_desc)
    describe(dup_direct, "Pune", applied_desc)

    indeed_email = add_job("https://in.indeed.com/viewjob?jk=em9103", source="indeed",
                           title="Cloud Engineer", company="EmailOnlyCo", status="scored", score=82.0)
    with core.db() as db:
        db.execute("UPDATE jobs SET jd_emails=? WHERE id=?", (json.dumps(["hr@emailonly.example"]), indeed_email))

    out, ids = listed(ready_only=True)
    assert ids == [indeed_email]
    assert out["total"] == out["counts"]["scored"] == 1
