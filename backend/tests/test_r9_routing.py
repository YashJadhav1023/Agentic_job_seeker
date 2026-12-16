"""Round 9 routing fixes: Naukri previews, review groups, LinkedIn Easy Apply slots, owner fresh preview.

Isolated DB per test (conftest), fake executors; no portal or browser is contacted."""
import json

import pytest

import autopilot
import core
import review_inbox
import selected_apply
import server_apply
import session_check

NAUKRI = "https://www.naukri.com/job-listings-engineer-example-123"
NAUKRI_2 = "https://www.naukri.com/job-listings-engineer-example-456"
LINKEDIN = "https://www.linkedin.com/jobs/view/123456789"
LINKEDIN_2 = "https://www.linkedin.com/jobs/view/223456789"
GREENHOUSE = "https://boards.greenhouse.io/example/jobs/123"
NAUKRI_MANUAL_REASON = "Naukri blocks the bot's browser. Open the job and apply yourself."


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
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


def add_job(url=LINKEDIN, *, source="linkedin", status="scored", apply_url="", apply_type="unknown",
            resolve_note="", score=80):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url,apply_type,resolve_note) "
            "VALUES(?,?,?,?,?,?,'[]',?,?,?)",
            (source, url, "Software Engineer", "Example", status, score, apply_url, apply_type, resolve_note)).lastrowid


def tasks():
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM application_tasks ORDER BY id")]


def no_browser(*a):
    pytest.fail("a Naukri preview must not open a browser")


def no_session_check(method, profile):
    if method == "naukri":
        pytest.fail("a Naukri preview must not open the Naukri sign-in check")
    return True


def quiet(*a, **kw):
    return None


def platform_rows():
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM platform_state")]


# ---------------------------------------------------------------- 1. Naukri previews (X-01)
def test_naukri_preview_never_opens_a_browser_and_asks_owner_to_apply(candidate, monkeypatch):
    jid = add_job(NAUKRI, source="naukri")
    monkeypatch.setattr(autopilot, "block_platform", lambda *a: pytest.fail("a preview must never set a platform cooldown"))
    queued = selected_apply.enqueue(candidate, [jid], True)
    out = selected_apply.run(queued["task_id"], profile=candidate, execute=no_browser, emit=quiet,
                             session_ok=no_session_check)
    task = tasks()[0]
    result = json.loads(task["result"])
    assert result["status"] == "manual" and result["reason_code"] == "apply_yourself"
    assert result["reason"] == NAUKRI_MANUAL_REASON
    assert result["job_url"] == NAUKRI
    assert result["submission_attempted"] is False and result["submission_confirmed"] is False
    assert task["state"] == "needs_review" and task["method"] == "naukri"
    assert out["cancelled"] == 0 and out["needs_review"] == 1
    assert platform_rows() == []


def test_naukri_preview_batch_does_not_cancel_the_other_naukri_tasks(candidate, monkeypatch):
    ids = [add_job(NAUKRI, source="naukri"), add_job(NAUKRI_2, source="naukri")]
    queued = selected_apply.enqueue(candidate, ids, True)
    selected_apply.run(queued["task_id"], profile=candidate, execute=no_browser, emit=quiet, session_ok=no_session_check)
    assert [json.loads(t["result"])["reason_code"] for t in tasks()] == ["apply_yourself", "apply_yourself"]
    assert platform_rows() == []


def test_naukri_preview_uses_the_verified_employer_link_for_the_same_job(candidate):
    jid = add_job(NAUKRI, source="naukri")
    queued = selected_apply.enqueue(candidate, [jid], True)
    # The employer link was verified for this job after it was queued.
    with core.db() as db:
        db.execute("UPDATE jobs SET apply_url=?,resolve_note=? WHERE id=?",
                   (GREENHOUSE, "verified explicit employer application link", jid))
    calls = []

    def execute(job, method, dry):
        calls.append((method, job["url"], dry))
        return {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False}

    selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=quiet, session_ok=no_session_check)
    assert calls == [("career", GREENHOUSE, True)]
    task = tasks()[0]
    assert task["method"] == "career" and task["target_url"] == GREENHOUSE and task["state"] == "previewed"
    assert json.loads(task["result"])["fallback_from"] == "naukri"


def test_live_naukri_task_keeps_todays_browser_and_cooldown_behavior(candidate, monkeypatch):
    jid = add_job(NAUKRI, source="naukri")
    seen = []
    monkeypatch.setattr(autopilot, "block_platform", lambda *a: seen.append(a))
    queued = selected_apply.enqueue(candidate, [jid], False)
    calls = []

    def execute(job, method, dry):
        calls.append(method)
        return {"status": "error", "reason_code": "access_denied", "reason": "Site denied access",
                "submission_attempted": False, "submission_confirmed": False}

    selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=quiet)
    assert calls == ["naukri"]
    assert seen and seen[0][0] == "naukri"


def test_autopilot_naukri_preview_skips_sign_in_check_and_never_sets_cooldown(candidate, monkeypatch):
    add_job(NAUKRI, source="naukri")
    monkeypatch.setattr(session_check, "gate", no_session_check)
    monkeypatch.setattr(autopilot, "block_platform", lambda *a: pytest.fail("a preview must never set a platform cooldown"))
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: {"run_id": "r-1", "jobs": len(ids)})
    monkeypatch.setattr(core, "run_status", lambda *a: {"state": "ok", "running": False, "application_outcomes": [
        {"status": "error", "reason_code": "access_denied", "reason": "Site denied access"}]})
    out = autopilot.apply_platform(candidate, autopilot.cfg(candidate), "naukri", True)
    assert out["run_id"] == "r-1"


# ---------------------------------------------------------------- 2. Review inbox groups (R-24 and apply_yourself)
def add_task(job_id, state, result, method="career"):
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,result,"
                   "created_at,updated_at) VALUES('b',?,?,?,1,?,'scored',?,?,?)",
                   (job_id, method, "https://example.test/" + str(job_id), state, json.dumps(result),
                    core.now_iso(), core.now_iso()))


def test_review_inbox_lists_naukri_preview_under_apply_yourself_with_link(candidate):
    jid = add_job(NAUKRI, source="naukri")
    queued = selected_apply.enqueue(candidate, [jid], True)
    selected_apply.run(queued["task_id"], profile=candidate, execute=no_browser, emit=quiet, session_ok=no_session_check)
    [item] = review_inbox.items()
    assert item["need"] == "company_site"
    assert item["reason"] == NAUKRI_MANUAL_REASON
    assert item["url"] == NAUKRI and item["platform"] == "naukri"


def test_review_inbox_step_stuck_is_an_error_with_plain_reason():
    jid = add_job(LINKEDIN_2)
    add_task(jid, "requires_input", {"status": "unresolved", "reason_code": "step_stuck",
                                     "reason": "Next/Review did not advance the application"}, method="linkedin")
    [item] = review_inbox.items()
    assert item["need"] == "error"
    assert item["reason"] == "The form got stuck on a step. Open it to see why."


def test_review_inbox_resume_not_selected_tells_owner_to_check_linkedin_resume():
    jid = add_job(LINKEDIN_2)
    add_task(jid, "requires_input", {"status": "unresolved", "reason_code": "resume_not_selected",
                                     "reason": "Could not verify the current Job Seeker resume on LinkedIn"},
             method="linkedin")
    [item] = review_inbox.items()
    assert item["need"] != "answer" and item["need"] in review_inbox.NEED_ORDER
    assert "resume" in item["reason"].lower() and "LinkedIn" in item["reason"]
    assert "answer" not in item["reason"].lower()


# ---------------------------------------------------------------- 3. LinkedIn Easy Apply slots (R-10)
def test_linkedin_slots_skip_external_and_employer_link_jobs(candidate, monkeypatch):
    external = add_job(LINKEDIN, apply_type="external", score=95)
    employer = add_job("https://www.linkedin.com/jobs/view/323456789", apply_url=GREENHOUSE,
                       resolve_note="guessed from the company name", score=90)
    easy = add_job(LINKEDIN_2, score=70)
    assert selected_apply.route({"id": employer, "url": "https://www.linkedin.com/jobs/view/323456789",
                                 "apply_url": GREENHOUSE, "resolve_note": "guessed from the company name"}
                                )["application_method"] == "linkedin"
    seen = []
    monkeypatch.setattr(session_check, "gate", lambda *a: True)
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: seen.append(ids) or {"run_id": "r-1", "jobs": len(ids)})
    monkeypatch.setattr(core, "run_status", lambda *a: {"state": "ok", "running": False, "application_outcomes": []})
    autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", True)
    assert seen == [[easy]]
    assert external != easy


@pytest.mark.parametrize("result", [
    {"status": "no_form", "reason_code": "external_route", "external_url": GREENHOUSE,
     "submission_attempted": False, "submission_confirmed": False},
    {"status": "no_form", "reason_code": "company_site_manual", "external_url": "https://careers.example.com/jobs/1",
     "submission_attempted": False, "submission_confirmed": False},
])
def test_linkedin_preview_that_finds_an_external_route_marks_job_external(candidate, result):
    jid = add_job(LINKEDIN)
    queued = selected_apply.enqueue(candidate, [jid], True)
    selected_apply.run(queued["task_id"], profile=candidate, execute=lambda *a: dict(result), emit=quiet)
    with core.db() as db:
        assert db.execute("SELECT apply_type FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "external"


def test_linkedin_easy_apply_preview_leaves_apply_type_alone(candidate):
    jid = add_job(LINKEDIN)
    queued = selected_apply.enqueue(candidate, [jid], True)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet,
                       execute=lambda *a: {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False})
    with core.db() as db:
        assert db.execute("SELECT apply_type FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "unknown"


# ---------------------------------------------------------------- 4. Owner fresh preview (R-41)
def previewed(candidate, jid, status="dry_filled"):
    queued = selected_apply.enqueue(candidate, [jid], True)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet,
                       execute=lambda *a: {"status": status, "submission_attempted": False, "submission_confirmed": False})


def test_fresh_preview_ignores_only_the_preview_cooldown(candidate):
    jid = add_job()
    previewed(candidate, jid)
    assert "error" in selected_apply.enqueue(candidate, [jid], True)  # default: 24-hour preview cooldown holds
    queued = selected_apply.enqueue(candidate, [jid], True, fresh_preview=True)
    assert queued["jobs"] == 1
    assert json.loads(candidate["_spawned"][-1]["argv"][-1])["fresh_preview"] is True
    calls = []
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet, fresh_preview=True,
                       execute=lambda *a: calls.append(a) or {"status": "dry_filled", "submission_attempted": False,
                                                              "submission_confirmed": False})
    assert len(calls) == 1 and tasks()[-1]["state"] == "previewed"


def test_fresh_preview_worker_without_flag_still_honours_cooldown(candidate):
    jid = add_job()
    previewed(candidate, jid)
    queued = selected_apply.enqueue(candidate, [jid], True, fresh_preview=True)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet, execute=lambda *a: pytest.fail("cooldown"))
    assert tasks()[-1]["state"] == "cancelled"


def test_fresh_preview_never_affects_live_runs(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet,
                       execute=lambda *a: {"status": "no_form", "submission_attempted": False, "submission_confirmed": False})
    assert "error" in selected_apply.enqueue(candidate, [jid], False, fresh_preview=True)


def test_fresh_preview_keeps_closed_cooldown(candidate):
    jid = add_job()
    previewed(candidate, jid, status="closed")
    assert "error" in selected_apply.enqueue(candidate, [jid], True, fresh_preview=True)


def test_fresh_preview_keeps_platform_cooldown(candidate, monkeypatch):
    jid = add_job()
    previewed(candidate, jid)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda name: "Platform on cooldown")
    out = selected_apply.enqueue(candidate, [jid], True, fresh_preview=True)
    assert "error" in out and "cooldown" in out["skipped"][0]["reason"]


def test_fresh_preview_keeps_uncertain_submission_guard(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet,
                       execute=lambda *a: {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False})
    assert "error" in selected_apply.enqueue(candidate, [jid], True, fresh_preview=True)


def test_fresh_preview_keeps_missing_information_hold(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    selected_apply.run(queued["task_id"], profile=candidate, emit=quiet,
                       execute=lambda *a: {"status": "unresolved", "reason": "Required question",
                                           "submission_attempted": False, "submission_confirmed": False})
    with core.db() as db:
        assert selected_apply.hold_reason(db, "linkedin", LINKEDIN, False, profile=candidate)
    assert "error" in selected_apply.enqueue(candidate, [jid], False, fresh_preview=True)


def test_apply_to_jobs_passes_fresh_preview_and_defaults_false(candidate, monkeypatch):
    seen = []
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry, fresh_preview=False: seen.append((ids, dry, fresh_preview)) or {})
    server_apply.apply_to_jobs({"job_ids": [1], "dry_run": True, "fresh_preview": True})
    server_apply.apply_to_jobs({"job_ids": [1], "dry_run": True})
    assert seen == [([1], True, True), ([1], True, False)]
    assert "error" in server_apply.apply_to_jobs({"job_ids": [1], "dry_run": True, "fresh_preview": "yes"})


def test_apply_yourself_outcome_is_not_queued_again_for_a_week(tmp_path, monkeypatch):
    """A Naukri preview that ends as 'apply yourself' must not take a Naukri slot again on every 2-hour autopilot run."""
    import core
    import selected_apply
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    result = {"status": "manual", "reason_code": "apply_yourself", "submission_attempted": False}
    assert selected_apply.cooldown_hours(result, True) == 24 * 7
    url = "https://www.naukri.com/job-listings-cloud-engineer-acme-pune-1-to-3-years-111111111111"
    selected_apply.remember_route("naukri", url, True, result)
    with core.db() as db:
        reason = selected_apply.retry_reason(db, "naukri", url, True)
        fresh = selected_apply.retry_reason(db, "naukri", url, True, fresh_preview=True)
    assert "cooldown" in reason and "cooldown" in fresh  # fresh_preview only skips the 24-hour preview cooldown
