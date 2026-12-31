"""Selected applications use isolated DBs and fake executors; no portal is contacted."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

import autopilot
import career_apply
import core
import selected_apply
import server


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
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


def add_job(url="https://www.linkedin.com/jobs/view/123456789", *, source="linkedin", title="Software Engineer",
            company="Example", status="scored", apply_url=""):
    with core.db() as db:
        row = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES(?,?,?,?,?,80,'[]',?)",
                         (source, url, title, company, status, apply_url))
        return row.lastrowid


def tasks():
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM application_tasks ORDER BY id")]


@pytest.mark.parametrize("url,method", [
    ("https://www.linkedin.com/jobs/view/123456789", "linkedin"),
    ("https://www.naukri.com/job-listings-engineer-example-123", "naukri"),
    ("https://careers.example.com/jobs/123", "career"),
    ("https://docs.google.com/forms/d/e/example/viewform", "career"),
])
def test_route_matches_actual_application_target(url, method):
    assert selected_apply.route({"id": 1, "url": url})["application_method"] == method


def test_explicit_employer_target_wins_over_discovery_board():
    item = selected_apply.route({"id": 1, "url": "https://www.linkedin.com/jobs/view/123456789",
                                 "apply_url": "https://boards.greenhouse.io/example/jobs/123"})
    assert item["application_method"] == "career"
    assert item["target_url"].endswith("/jobs/123")


@pytest.mark.parametrize("url", ["file:///tmp/form", "http://127.0.0.1/apply", "http://localhost/apply",
                                 "https://user:password@example.com/apply", "https://www.linkedin.com/jobs/search/",
                                 "https://www.naukri.com/nlogin/login", "https://indeed.com/jobs?q=engineer"])
def test_search_pages_and_nonpublic_targets_are_rejected(url):
    with pytest.raises(ValueError):
        selected_apply.route({"id": 1, "url": url})


@pytest.mark.parametrize("values", [None, [], [True], ["1"], [-1], [0], "1,2"])
def test_job_ids_reject_ambiguous_input(values):
    with pytest.raises(ValueError):
        selected_apply.job_ids(values)


def test_dry_run_does_not_coerce_false_string(candidate):
    with pytest.raises(ValueError, match="true or false"):
        selected_apply.dry_mode("false", candidate)


def test_enqueue_keeps_exact_selection_and_platform_routes(candidate):
    linkedin = add_job()
    naukri = add_job("https://www.naukri.com/job-listings-engineer-example-234", source="naukri")
    unselected = add_job("https://careers.example.com/another")
    result = selected_apply.enqueue(candidate, [linkedin, naukri, linkedin], True)
    assert result["jobs"] == 2
    assert {r["job_id"] for r in result["routes"]} == {linkedin, naukri}
    assert {r["application_method"] for r in result["routes"]} == {"linkedin", "naukri"}
    assert {r["job_id"] for r in tasks()} == {linkedin, naukri}
    assert unselected not in candidate["_spawned"][0]["args"]["job_ids"]
    assert candidate["_spawned"][0]["kind"] == "applications-selected"
    assert "selected_apply.py" in candidate["_spawned"][0]["argv"][1]


def test_unknown_job_rejects_entire_request_without_partial_queue(candidate):
    jid = add_job()
    assert "error" in selected_apply.enqueue(candidate, [jid, 99999], True)
    assert tasks() == []
    assert candidate["_spawned"] == []


def test_two_discovery_rows_resolving_to_same_target_are_reserved_once(candidate):
    target = "https://boards.greenhouse.io/example/jobs/123"
    first = add_job(apply_url=target)
    second = add_job("https://www.naukri.com/job-listings-engineer-example-345", source="naukri", apply_url=target)
    result = selected_apply.enqueue(candidate, [first, second], True)
    assert result["jobs"] == 1
    assert len(result["skipped"]) == 1
    assert len(tasks()) == 1


def test_concurrent_requests_reserve_the_job_once(candidate):
    jid = add_job()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: selected_apply.enqueue(candidate, [jid], True), range(2)))
    assert sum("run_id" in r for r in results) == 1
    assert len(tasks()) == len(candidate["_spawned"]) == 1


@pytest.mark.parametrize("status", ["applied", "form_unconfirmed", "form_submitted"])
def test_previously_submitted_job_cannot_be_resubmitted(candidate, status):
    jid = add_job(status=status)
    result = selected_apply.enqueue(candidate, [jid], False)
    assert "error" in result
    assert result["skipped"][0]["job_id"] == jid
    assert candidate["_spawned"] == []


def test_resume_and_profile_gate_are_checked_before_spawn(candidate):
    jid = add_job()
    candidate["safety"]["confirmed_by_user"] = False
    assert "blocked" in selected_apply.enqueue(candidate, [jid], False)["error"]
    assert candidate["_spawned"] == []


def test_platform_cooldown_is_not_bypassed(candidate, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "Retry later")
    assert "cooldown" in selected_apply.enqueue(candidate, [jid], True)["skipped"][0]["reason"]


def test_worker_uses_persisted_target_and_never_replays_completed_task(candidate, monkeypatch):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], True)
    seen, records = [], []
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: records.append((a, kw)))
    with core.db() as db:
        db.execute("UPDATE jobs SET url='https://example.com/changed' WHERE id=?", (jid,))

    def execute(job, method, dry):
        seen.append((job, method, dry))
        return {"status": "dry_filled", "reason": "All steps reviewed", "filled": 7}

    result = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **kw: None)
    selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **kw: None)
    assert result["previewed"] == 1 and result["applied"] == 0
    assert len(seen) == len(records) == 1
    assert seen[0][0]["url"] == "https://www.linkedin.com/jobs/view/123456789"
    assert seen[0][1:] == ("linkedin", True)
    assert tasks()[0]["state"] == "previewed"
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "scored"


def test_live_executor_exception_is_uncertain_not_success(candidate, monkeypatch):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    recorded = []
    monkeypatch.setattr(career_apply, "record", lambda job, result, dry, **kw: recorded.append(result))

    def broken(*args):
        raise RuntimeError("browser closed after a click")

    result = selected_apply.run(queued["task_id"], profile=candidate, execute=broken, emit=lambda *a, **kw: None)
    assert result["applied"] == 0
    assert tasks()[0]["state"] == "form_unconfirmed"
    assert recorded[0]["status"] == "unconfirmed"


def test_cancelled_queued_run_releases_reservation(candidate, monkeypatch):
    jid = add_job()
    selected_apply.enqueue(candidate, [jid], False)
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": False, "state": "cancelled"})
    selected_apply.reconcile()
    assert tasks()[0]["state"] == "cancelled"
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "scored"


def test_interrupted_live_submission_needs_review_before_retry(candidate, monkeypatch):
    jid = add_job()
    selected_apply.enqueue(candidate, [jid], False)
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='running'")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": False, "state": "failed"})
    selected_apply.reconcile()
    assert tasks()[0]["state"] == "needs_review"
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "form_unconfirmed"
    assert "error" in selected_apply.enqueue(candidate, [jid], False)


def test_recovery_keeps_submission_already_recorded(candidate, monkeypatch):
    jid = add_job()
    selected_apply.enqueue(candidate, [jid], False)
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='running'")
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,'applied',?)",
                   ("https://www.linkedin.com/jobs/view/123456789", core.now_iso()))
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": False, "state": "failed"})
    selected_apply.reconcile()
    assert tasks()[0]["state"] == "applied"
    assert json.loads(tasks()[0]["result"])["submission_confirmed"] is True


def test_api_returns_pagination_and_active_task_metadata(candidate):
    ids = [add_job(f"https://careers.example.com/job/{i}", source="career") for i in range(3)]
    queued = selected_apply.enqueue(candidate, [ids[-1]], True)
    first = server.list_jobs({"limit": 2})
    assert first["total"] == 3 and first["has_more"] is True and first["next_offset"] == 2
    assert first["jobs"][0]["active_run_id"] == queued["run_id"]
    assert first["jobs"][0]["application_method"] == "career"
    last = server.list_jobs({"limit": 2, "offset": first["next_offset"]})
    assert len(last["jobs"]) == 1 and last["next_offset"] is None


def test_review_filter_includes_latest_task_needing_login(candidate):
    jid = add_job()
    selected_apply.enqueue(candidate, [jid], True)
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='login_required',result=?", (json.dumps({"status": "login", "reason": "Refresh session"}),))
    response = server.list_jobs({"needs_review": True})
    assert response["total"] == 1
    assert response["jobs"][0]["application_state"] == "login_required"
    assert response["jobs"][0]["application_outcome"]["reason"] == "Refresh session"


def test_selected_runs_lock_all_reused_browser_profiles():
    groups = core._profile_groups("applications-selected")
    for other in ("apply-linkedin", "login-naukri", "career-apply"):
        assert groups & core._profile_groups(other)


def test_tracking_aliases_cannot_queue_the_same_application_twice(candidate):
    first = add_job("https://in.linkedin.com/jobs/view/role-123456789?trk=search")
    second = add_job("https://www.linkedin.com/jobs/view/123456789/?utm_source=other")
    result = selected_apply.enqueue(candidate, [first, second], True)
    assert result["jobs"] == 1 and len(result["skipped"]) == 1


def test_success_without_confirmation_is_not_counted_as_applied(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    result = selected_apply.run(queued["task_id"], profile=candidate,
                               execute=lambda *args: {"status": "applied", "filled": 2}, emit=lambda *a, **kw: None)
    assert result["applied"] == 0 and result["needs_review"] == 1
    assert tasks()[0]["state"] == "form_unconfirmed"
    assert "error" in selected_apply.enqueue(candidate, [jid], False)


def test_preview_that_observes_historical_application_blocks_resubmission(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], True)
    result = selected_apply.run(queued["task_id"], profile=candidate,
                               execute=lambda *args: {"status": "already_applied", "submission_confirmed": False},
                               emit=lambda *a, **kw: None)
    assert result["already_applied"] == 1 and result["applied"] == 0
    assert "error" in selected_apply.enqueue(candidate, [jid], False)


def test_open_context_uses_live_cookies_without_reading_locked_cookie_database(candidate, monkeypatch):
    from types import SimpleNamespace
    import composer
    import form_qa
    import login_helper

    executor = selected_apply.BrowserExecutor(candidate)
    executor.context = SimpleNamespace(cookies=lambda urls: [{"name": "li_at", "value": "synthetic-session", "expires": -1}])
    executor.method = "linkedin"
    monkeypatch.setattr(login_helper, "has_cookie", lambda *a: pytest.fail("open context must use live cookies"))
    monkeypatch.setattr(composer, "resume_text", lambda path: "")
    monkeypatch.setattr(career_apply, "facts", lambda *a: {})
    monkeypatch.setattr(form_qa, "answers", lambda **kw: {})
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(career_apply, "make_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "apply_one", lambda *a, **kw: {"status": "dry_filled"})
    result = executor({"id": 1, "url": "https://www.linkedin.com/jobs/view/12345678"}, "linkedin", True)
    assert result["status"] == "dry_filled"


def test_browser_start_failure_is_known_not_to_have_submitted(candidate, monkeypatch, tmp_path):
    from types import SimpleNamespace
    import attention
    import browser_runtime

    def failed_launch(*a, **kw):
        raise RuntimeError("profile busy")

    executor = selected_apply.BrowserExecutor(candidate)
    executor.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=failed_launch))
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    result = executor({"id": 1, "url": "https://careers.example.test/jobs/100"}, "career", False)
    assert result["status"] == "error" and result["submission_attempted"] is False


def test_autopilot_native_phase_uses_only_ranked_saved_postings(candidate, monkeypatch):
    wanted = add_job()
    add_job("https://www.linkedin.com/jobs/view/987654321", status="skip")
    add_job("https://careers.example.com/jobs/1", source="career")
    seen = []
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: seen.append((ids, dry)) or {"run_id": "ranked-1", "jobs": len(ids)})
    monkeypatch.setattr(core, "run_status", lambda *a: {"state": "ok", "running": False, "exit_code": 0, "application_outcomes": []})
    monkeypatch.setattr(server, "apply_jobs", lambda *a: pytest.fail("must not launch a second discovery bot"))
    result = autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", True)
    assert seen == [([wanted], True)]
    assert result["run_id"] == "ranked-1"


def uncertain_attempt(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    selected_apply.run(queued["task_id"], profile=candidate,
                       execute=lambda *a: {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False},
                       emit=lambda *a, **kw: None)
    return jid, tasks()[0]["id"]


def test_user_review_can_allow_a_separately_requested_retry_without_replaying(candidate):
    jid, tid = uncertain_attempt(candidate)
    before = len(candidate["_spawned"])
    result = server.review_application({"job_id": jid, "task_id": tid, "outcome": "not_submitted", "note": "Checked employer history"})
    assert result["reviewed"] and result["can_start_new_application"]
    assert len(candidate["_spawned"]) == before
    assert tasks()[0]["state"] == "reviewed_not_submitted"
    assert json.loads(tasks()[0]["result"])["previous_outcome"]["status"] == "unconfirmed"
    with core.db() as db:
        assert db.execute("SELECT count(*) FROM form_attempts").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM applications WHERE status='unconfirmed'").fetchone()[0] == 0
    assert selected_apply.enqueue(candidate, [jid], False)["jobs"] == 1


def test_user_verified_application_is_historical_and_blocks_duplicates(candidate):
    jid, tid = uncertain_attempt(candidate)
    result = selected_apply.review(jid, tid, "applied")
    assert not result["can_start_new_application"]
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "applied"
        assert db.execute("SELECT status FROM applications").fetchone()[0] == "already_applied"
        assert db.execute("SELECT count(*) FROM applications WHERE status='applied'").fetchone()[0] == 0
    assert "error" in selected_apply.enqueue(candidate, [jid], False)


def test_stale_review_cannot_clear_a_newer_attempt(candidate):
    jid, tid = uncertain_attempt(candidate)
    with pytest.raises(ValueError, match="changed"):
        selected_apply.review(jid, tid + 1, "not_submitted")
    assert tasks()[0]["state"] == "form_unconfirmed"


def test_user_review_cannot_clear_confirmed_submission_evidence(candidate):
    jid, tid = uncertain_attempt(candidate)
    with core.db() as db:
        db.execute("UPDATE applications SET status='applied'")
    with pytest.raises(ValueError, match="confirmed application"):
        selected_apply.review(jid, tid, "not_submitted")
    assert tasks()[0]["state"] == "form_unconfirmed"


def test_interrupted_target_blocks_discovery_alias_until_original_review(candidate, monkeypatch):
    target = "https://boards.greenhouse.io/example/jobs/123"
    first = add_job(apply_url=target)
    alias = add_job("https://www.naukri.com/job-listings-engineer-example-345", source="naukri", apply_url=target)
    selected_apply.enqueue(candidate, [first], False)
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='running'")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": False, "state": "failed"})
    selected_apply.reconcile()
    blocked = selected_apply.enqueue(candidate, [alias], False)
    assert "error" in blocked
    assert blocked["skipped"][0]["blocking_job_id"] == first
    assert len(tasks()) == 1
    selected_apply.review(first, tasks()[0]["id"], "not_submitted")
    assert selected_apply.enqueue(candidate, [alias], False)["jobs"] == 1


@pytest.mark.parametrize("status,expected", [("applied", "already_applied"), ("already_applied", "already_applied"), ("unconfirmed", "requires_input")])
def test_worker_rechecks_legacy_tracking_ledger_after_queueing(candidate, status, expected):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,?,?)",
                   ("https://in.linkedin.com/jobs/view/engineer-123456789?trk=legacy", status, core.now_iso()))
    result = selected_apply.run(queued["task_id"], profile=candidate,
                               execute=lambda *a: pytest.fail("existing submission evidence must prevent opening a browser"),
                               emit=lambda *a, **kw: None)
    assert tasks()[0]["state"] == expected
    assert result["applied"] == 0
    assert result["results"][0]["submission_attempted"] is False
    with core.db() as db:
        assert db.execute("SELECT status FROM applications WHERE url LIKE '%trk=legacy'").fetchone()[0] == status


def test_worker_rechecks_job_status_after_queueing(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    with core.db() as db:
        db.execute("UPDATE jobs SET status='applied' WHERE id=?", (jid,))
    selected_apply.run(queued["task_id"], profile=candidate,
                       execute=lambda *a: pytest.fail("already-applied job cannot run again"), emit=lambda *a, **kw: None)
    assert tasks()[0]["state"] == "already_applied"


def test_enqueue_blocks_legacy_tracking_url_in_history(candidate):
    jid = add_job()
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,'applied',?)",
                   ("https://in.linkedin.com/jobs/view/engineer-123456789?trk=legacy", core.now_iso()))
    assert "error" in selected_apply.enqueue(candidate, [jid], False)
    assert tasks() == []


def test_review_cannot_clear_confirmed_tracking_alias(candidate):
    jid, tid = uncertain_attempt(candidate)
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,'applied',?)",
                   ("https://in.linkedin.com/jobs/view/engineer-123456789?trk=legacy", core.now_iso()))
    with pytest.raises(ValueError, match="confirmed application"):
        selected_apply.review(jid, tid, "not_submitted")


def test_review_clears_only_uncertain_tracking_aliases(candidate):
    jid, tid = uncertain_attempt(candidate)
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,'unconfirmed',?)",
                   ("https://in.linkedin.com/jobs/view/engineer-123456789?trk=legacy", core.now_iso()))
    selected_apply.review(jid, tid, "not_submitted")
    with core.db() as db:
        assert db.execute("SELECT count(*) FROM applications").fetchone()[0] == 0
    assert selected_apply.enqueue(candidate, [jid], False)["jobs"] == 1


def test_reviewed_task_is_not_reopened_by_an_old_form_error(candidate):
    jid, tid = uncertain_attempt(candidate)
    with core.db() as db:
        db.execute("INSERT INTO form_attempts(job_id,at,status,reason,dry) VALUES(?,?,'error','older form failure',0)",
                   (jid, core.now_iso()))
    selected_apply.review(jid, tid, "not_submitted")
    assert server.list_jobs({"needs_review": True})["total"] == 0


def external_result(target, **extra):
    return {"status": "no_form", "reason_code": "external_route",
            "external_evidence": "explicit_apply_link", "external_url": target,
            "submission_attempted": False, "submission_confirmed": False, **extra}


def test_verified_fallback_records_both_routes_and_blocks_alias(candidate, monkeypatch):
    import career_resolve
    jid = add_job()
    target = "https://boards.greenhouse.io/example/jobs/123"
    seen = []
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, url: target if url == target else "")
    def execute(job, method, dry):
        seen.append((job["url"], method))
        return external_result(target) if method == "linkedin" else {
            "status": "applied", "submission_attempted": True, "submission_confirmed": True}
    queued = selected_apply.enqueue(candidate, [jid], False)
    out = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **k: None)
    assert out["applied"] == 1 and len(seen) == 2
    assert seen[1] == (target, "career")
    assert tasks()[0]["target_url"] == target
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        assert job["apply_url"] == target and job["url"] == seen[0][0]
        assert job["resolve_note"] == "verified explicit employer application link"
        assert db.execute("SELECT count(*) FROM applications WHERE status='applied'").fetchone()[0] == 1
    alias = add_job(target, source="career")
    assert "error" in selected_apply.enqueue(candidate, [alias], False)
    assert career_apply.eligible(candidate, [alias], dry=False)[0] == []


def test_native_career_reservation_consumes_fallback_budget(candidate, monkeypatch):
    import uuid
    import career_resolve
    candidate["autopilot"]["career_apply_max_per_run"] = 1
    board = add_job()
    native = add_job("https://careers.example.com/jobs/88", source="career")
    target = "https://boards.greenhouse.io/example/jobs/123"
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda *a: pytest.fail("career cap is reserved"))
    seen = []
    def execute(job, method, dry):
        seen.append(method)
        return external_result(target) if method == "linkedin" else {"status": "dry_filled"}
    batch_id = uuid.uuid4().hex
    now = core.now_iso()
    with core.db() as db:
        for jid, method, url in (
            (board, "linkedin", "https://www.linkedin.com/jobs/view/123456789"),
            (native, "career", "https://careers.example.com/jobs/88"),
        ):
            db.execute(
                "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
                "VALUES(?,?,?,?,1,'queued','scored',?,?)",
                (batch_id, jid, method, url, now, now),
            )
    out = selected_apply.run(batch_id, profile=candidate, execute=execute, emit=lambda *a, **k: None)
    assert seen == ["career", "linkedin"]
    assert out["previewed"] == 1 and out["needs_review"] == 1


@pytest.mark.parametrize("block", ["stop", "global_cap", "unverified"])
def test_fallback_rechecks_stop_cap_and_identity(candidate, monkeypatch, block):
    import career_resolve
    jid = add_job()
    candidate["limits"]["max_applies_per_day_total"] = 1
    target = "https://boards.greenhouse.io/example/jobs/123"
    stopped = False
    seen = []
    monkeypatch.setattr(autopilot, "stopped", lambda: stopped)
    def verify(job, url):
        nonlocal stopped
        if block == "stop":
            stopped = True
        elif block == "global_cap":
            with core.db() as db:
                db.execute("INSERT INTO applications(platform,url,status,at) VALUES('linkedin',?,'applied',?)",
                           ("https://www.linkedin.com/jobs/view/999", core.now_iso()))
        elif block == "unverified":
            return ""
        return target
    monkeypatch.setattr(career_resolve, "verify_explicit_route", verify)
    def execute(job, method, dry):
        seen.append(method)
        assert method == "linkedin"
        return external_result(target)
    queued = selected_apply.enqueue(candidate, [jid], False)
    out = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **k: None)
    assert seen == ["linkedin"] and out["applied"] == 0
    assert tasks()[0]["method"] == "linkedin"


@pytest.mark.parametrize("dry", [True, False])
def test_possible_submission_never_falls_back(candidate, monkeypatch, dry):
    import career_resolve
    jid = add_job()
    target = "https://boards.greenhouse.io/example/jobs/123"
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda *a: pytest.fail("possible submission must not fall back"))
    queued = selected_apply.enqueue(candidate, [jid], dry)
    def execute(*a):
        return {**external_result(target), "submission_attempted": True}
    out = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **k: None)
    assert out["needs_review"] == 1 and tasks()[0]["state"] == "form_unconfirmed"
    assert "error" in selected_apply.enqueue(candidate, [jid], False)


def test_uncertain_human_verification_still_sets_provider_cooldown(candidate, monkeypatch):
    jid = add_job()
    seen = []
    monkeypatch.setattr(autopilot, "block_platform", lambda *args: seen.append(args))
    queued = selected_apply.enqueue(candidate, [jid], False)
    out = selected_apply.run(queued["task_id"], profile=candidate,
        execute=lambda *a: {"status": "unconfirmed", "reason_code": "human_verification",
                            "submission_attempted": True, "submission_confirmed": False},
        emit=lambda *a, **k: None)
    assert out["needs_review"] == 1 and seen[0][0] == "linkedin"


def test_retryable_filter_and_route_cooldown_are_mode_specific(candidate):
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], True)
    selected_apply.run(queued["task_id"], profile=candidate,
        execute=lambda *a: {"status": "error", "submission_attempted": False, "submission_confirmed": False},
        emit=lambda *a, **k: None)
    assert tasks()[0]["state"] == "retryable"
    assert server.list_jobs({"status": "retryable"})["total"] == 1
    assert server.list_jobs({"needs_review": True})["total"] == 0
    assert "error" in selected_apply.enqueue(candidate, [jid], True)
    assert selected_apply.enqueue(candidate, [jid], False)["jobs"] == 1


def test_closed_filter_and_standalone_route_cooldown(candidate):
    jid = add_job("https://careers.example.com/jobs/88", source="career")
    jobs, _ = career_apply.eligible(candidate, [jid])
    assert len(jobs) == 1
    career_apply.record(jobs[0], {"status": "closed", "submission_attempted": False}, True)
    assert career_apply.eligible(candidate, [jid])[0] == []
    assert server.list_jobs({"status": "closed"})["total"] == 1
    assert server.list_jobs({"needs_review": True})["total"] == 0


def test_zero_career_cap_prevents_attempts(candidate):
    candidate["autopilot"]["career_apply_max_per_run"] = 0
    jid = add_job("https://careers.example.com/jobs/88", source="career")
    assert career_apply.eligible(candidate, [jid])[0] == []
    assert "error" in selected_apply.enqueue(candidate, [jid], True)


def test_scored_filter_excludes_jobs_with_overriding_application_state(candidate):
    ready_id = add_job("https://careers.example.com/jobs/1", source="career")
    answer_id = add_job("https://careers.example.com/jobs/2", source="career")
    review_id = add_job("https://careers.example.com/jobs/3", source="career")
    legacy_answer_id = add_job("https://careers.example.com/jobs/4", source="career")

    q_ans = selected_apply.enqueue(candidate, [answer_id], True)
    selected_apply.run(
        q_ans["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "unresolved", "submission_attempted": False, "reason": "Missing answer"},
        emit=lambda *a, **k: None,
    )
    q_rev = selected_apply.enqueue(candidate, [review_id], True)
    selected_apply.run(
        q_rev["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "no_form", "submission_attempted": False, "reason": "Apply manually"},
        emit=lambda *a, **k: None,
    )
    with core.db() as db:
        db.execute(
            "INSERT INTO form_attempts(job_id,at,status,reason,screenshot,dry) VALUES(?,?,?,?,?,?)",
            (legacy_answer_id, core.now_iso(), "unresolved", "Missing answer", "", 1),
        )

    res = server.list_jobs({"status": "scored"})
    assert res["total"] == 1
    assert [job["id"] for job in res["jobs"]] == [ready_id]


def test_status_filter_includes_emailed_replied_error_and_inbox_skipped_jobs_after_task(candidate):
    import review_inbox

    emailed_id = add_job("https://careers.example.com/jobs/11", source="career")
    replied_id = add_job("https://careers.example.com/jobs/12", source="career")
    error_id = add_job("https://careers.example.com/jobs/13", source="career")
    skipped_id = add_job("https://careers.example.com/jobs/14", source="career")

    for jid in (emailed_id, replied_id, error_id, skipped_id):
        queued = selected_apply.enqueue(candidate, [jid], True)
        selected_apply.run(
            queued["task_id"],
            profile=candidate,
            execute=lambda *a: {"status": "no_form", "submission_attempted": False, "reason": "Apply manually"},
            emit=lambda *a, **k: None,
        )

    with core.db() as db:
        db.execute("UPDATE jobs SET status='emailed' WHERE id=?", (emailed_id,))
        db.execute("UPDATE jobs SET status='replied' WHERE id=?", (replied_id,))
        db.execute("UPDATE jobs SET status='error' WHERE id=?", (error_id,))
    review_inbox.act("skip", [skipped_id])

    assert [j["id"] for j in server.list_jobs({"status": "emailed"})["jobs"]] == [emailed_id]
    assert [j["id"] for j in server.list_jobs({"status": "replied"})["jobs"]] == [replied_id]
    assert [j["id"] for j in server.list_jobs({"status": "error"})["jobs"]] == [error_id]
    assert [j["id"] for j in server.list_jobs({"status": "skip"})["jobs"]] == [skipped_id]
    assert server.list_jobs({"status": "needs_review"})["total"] == 0


def test_newer_selected_task_overrides_prior_error_or_skip_status_under_filters(candidate):
    error_id = add_job("https://careers.example.com/jobs/21", source="career", status="error")
    skipped_id = add_job("https://careers.example.com/jobs/22", source="career", status="skip")
    emailed_id = add_job("https://careers.example.com/jobs/23", source="career", status="emailed")
    replied_id = add_job("https://careers.example.com/jobs/24", source="career", status="replied")

    q_err = selected_apply.enqueue(candidate, [error_id], True)
    selected_apply.run(
        q_err["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "dry_filled", "submission_attempted": False},
        emit=lambda *a, **kw: None,
    )
    q_skip = selected_apply.enqueue(candidate, [skipped_id], True)
    selected_apply.run(
        q_skip["task_id"],
        profile=candidate,
        execute=lambda *a: {"status": "unresolved", "submission_attempted": False, "reason": "Missing answer"},
        emit=lambda *a, **kw: None,
    )

    assert [j["id"] for j in server.list_jobs({"status": "previewed"})["jobs"]] == [error_id]
    assert [j["id"] for j in server.list_jobs({"status": "requires_input"})["jobs"]] == [skipped_id]
    assert [j["id"] for j in server.list_jobs({"needs_review": True})["jobs"]] == [skipped_id]
    assert server.list_jobs({"status": "error"})["total"] == 0
    assert server.list_jobs({"status": "skip"})["total"] == 0
    assert [j["id"] for j in server.list_jobs({"status": "emailed"})["jobs"]] == [emailed_id]
    assert [j["id"] for j in server.list_jobs({"status": "replied"})["jobs"]] == [replied_id]


def test_selected_apply_timeout_records_last_stage_and_elapsed(candidate, monkeypatch):
    from datetime import datetime
    import time

    candidate["limits"]["apply_job_timeout_sec"] = 1
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    jid = add_job("https://www.linkedin.com/jobs/view/123456789?token=secret-tok")
    queued = selected_apply.enqueue(candidate, [jid], False)
    emitted = []

    def capture(line, **kw):
        emitted.append((line, kw))

    def execute(job, method, dry):
        report = getattr(selected_apply, "report_stage", None)
        if callable(report):
            report(job, "navigation")
            report(job, "form_scan")
        end = time.monotonic() + 20
        while time.monotonic() < end:
            time.sleep(0.02)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    summary = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=capture)
    assert summary["needs_review"] == 1
    row = tasks()[0]
    result = json.loads(row["result"])
    assert row["state"] == "form_unconfirmed"
    assert result["reason_code"] == "job_timeout"
    assert result.get("last_stage") == "form_scan"
    assert "form_scan" in result["reason"]
    assert isinstance(result.get("elapsed_sec"), (int, float)) and result["elapsed_sec"] >= 0.5
    for internal_key in ("_last_stage", "_emit_stage", "_emitted_stage", "_task_id", "_apply_progress", "_awaiting_answer"):
        assert internal_key not in result

    assert emitted and all(kw.get("flush") is True for _, kw in emitted)
    progress_lines = [line for line, _ in emitted if line.startswith("PROGRESS ")]
    progress_events = [json.loads(line[len("PROGRESS "):]) for line in progress_lines]
    for ev in progress_events:
        datetime.fromisoformat(ev["at"])
        assert ev["task_id"] == row["id"]
        assert ev["job_id"] == jid
        assert ev["application_method"] == "linkedin"
        assert "url" not in ev
    assert [ev["stage"] for ev in progress_events if "stage" in ev] == ["navigation", "form_scan"]
    for line in progress_lines:
        for secret in ("secret-tok", "?token=", "candidate@example.test", "cookie", "answer"):
            assert secret not in line


def test_browser_executor_emits_session_check_and_browser_start_stages(candidate, monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    import attention
    import browser_runtime
    import composer
    import form_qa
    import login_helper

    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    monkeypatch.setattr(login_helper, "has_cookie", lambda *a: True)
    monkeypatch.setattr(composer, "resume_text", lambda path: "")
    monkeypatch.setattr(career_apply, "facts", lambda *a: {})
    monkeypatch.setattr(form_qa, "answers", lambda **kw: {})
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(career_apply, "make_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "apply_one", lambda *a, **kw: {"status": "dry_filled", "filled": 1})
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)

    class FakeContext:
        def set_default_timeout(self, ms):
            pass

        def set_default_navigation_timeout(self, ms):
            pass

        def close(self):
            pass

    fake_pw = SimpleNamespace(
        chromium=SimpleNamespace(launch_persistent_context=lambda *a, **kw: FakeContext()),
        stop=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(sync_playwright=lambda: SimpleNamespace(start=lambda: fake_pw)))

    jid = add_job("https://www.linkedin.com/jobs/view/123456789?token=secret-tok")
    queued = selected_apply.enqueue(candidate, [jid], True)
    emitted = []
    executor = selected_apply.BrowserExecutor(candidate)
    try:
        out = selected_apply.run(
            queued["task_id"],
            profile=candidate,
            execute=executor,
            session_ok=lambda m, p: True,
            emit=lambda line, **kw: emitted.append((line, kw)),
        )
    finally:
        executor.close()

    assert out["previewed"] == 1
    row = tasks()[0]
    progress_events = [json.loads(line[len("PROGRESS "):]) for line, _ in emitted if line.startswith("PROGRESS ")]
    stages = [ev["stage"] for ev in progress_events if "stage" in ev]
    assert "session_check" in stages and "browser_start" in stages
    assert stages.index("session_check") < stages.index("browser_start")
    for ev in progress_events:
        assert ev["task_id"] == row["id"] and ev["job_id"] == jid and "url" not in ev
    result = json.loads(row["result"])
    assert isinstance(result.get("elapsed_sec"), (int, float)) and result["elapsed_sec"] >= 0


@pytest.mark.parametrize("fallback", ["external_route", "naukri_preview"])
def test_fallback_timeout_records_stage_after_fallback(candidate, monkeypatch, fallback):
    import time
    import career_resolve

    candidate["limits"]["apply_job_timeout_sec"] = 1
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    target = "https://boards.greenhouse.io/example/jobs/123"
    if fallback == "external_route":
        jid = add_job()
        dry = False
        monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, url: target if url == target else "")
    else:
        jid = add_job("https://www.naukri.com/job-listings-engineer-example-123", source="naukri")
        dry = True

    queued = selected_apply.enqueue(candidate, [jid], dry)
    if fallback == "naukri_preview":
        with core.db() as db:
            db.execute("UPDATE jobs SET apply_url=? WHERE id=?", (target, jid))

    def execute(job, method, is_dry):
        if method == "linkedin":
            selected_apply.report_stage(job, "navigation")
            return external_result(target)
        assert method == "career"
        selected_apply.report_stage(job, "drawer")
        end = time.monotonic() + 20
        while time.monotonic() < end:
            time.sleep(0.02)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    selected_apply.run(queued["task_id"], profile=candidate, execute=execute, emit=lambda *a, **k: None)
    row = tasks()[0]
    result = json.loads(row["result"])
    assert result["reason_code"] == "job_timeout"
    assert result.get("last_stage") == "drawer"
    assert "drawer" in result["reason"]
