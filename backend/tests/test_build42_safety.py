"""Build 42 SAFETY lane: duplicate-submission, timeout, browser failure, STOP, and cooldown guarantees.

All tests use isolated temporary SQLite databases, synthetic profiles, and fake Playwright browsers.
No network calls, real credentials, or real job applications are made.
"""
from __future__ import annotations

import json
import types

import pytest

import autopilot
import browser_runtime
import career_apply
import career_apply_browser
import core
import obscura_client
import review_inbox
import selected_apply
import server_apply


@pytest.fixture
def safety_env(tmp_path, monkeypatch):
    """Isolated DB, synthetic profile, and controllable fake Obscura + Chromium Playwright."""
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\nsynthetic fixture\n")
    (tmp_path / "data").mkdir(exist_ok=True)
    stop_file = tmp_path / "data" / "STOP"

    profile = {
        "applicant": {
            "name": "Safety Fixture",
            "email": "safety@example.invalid",
            "resume_path": str(resume),
        },
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": 1200000, "notice_period_days": 0},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {
            "max_applies_per_day_total": 10,
            "max_applies_per_run_per_platform": 5,
            "apply_job_timeout_sec": 30,
        },
        "autopilot": {
            "career_apply": True,
            "career_apply_max_per_run": 5,
            "career_apply_max_per_day": 10,
            "platform_cooldown_hours": 24,
        },
        "search": {"skills": ["python", "linux"], "locations": ["Pune"]},
    }

    env = types.SimpleNamespace(
        root=tmp_path,
        stop_file=stop_file,
        profile=profile,
        launches=[],
        context_calls=[],
        launch_error=False,
        cdp_error=False,
        chromium_context_error=False,
        on_chromium_context=None,
        obscura_apply=None,
        chromium_apply=None,
        spawned=[],
    )

    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: _applied_or_counted())
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})

    def fake_spawn(kind, argv, cwd, env_extra, dry_run, args):
        run = {"run_id": f"safety-run-{len(env.spawned) + 1}", "dry_run": dry_run}
        env.spawned.append({"kind": kind, "argv": argv, "args": args, **run})
        return run

    monkeypatch.setattr(core, "spawn", fake_spawn)
    monkeypatch.setattr(autopilot, "STOP_FILE", stop_file)
    monkeypatch.setattr(career_apply, "ROOT", tmp_path)
    monkeypatch.setattr(obscura_client, "is_obscura_available", lambda: True)
    monkeypatch.setattr(browser_runtime, "executable", lambda _p: "chromium")
    monkeypatch.setattr(career_apply, "make_human", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_account", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "facts", lambda *a: {})
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(career_apply.time, "sleep", lambda *a: None)

    import playwright.sync_api as pw_sync

    class DummyCtx:
        def __init__(self, backend):
            self.backend = backend
            self.pages = []

        def set_default_timeout(self, _):
            pass

        def set_default_navigation_timeout(self, _):
            pass

        def close(self):
            pass

    class DummyBrowser:
        def __init__(self, backend):
            self.backend = backend

        def new_context(self, **kw):
            env.context_calls.append(self.backend)
            if self.backend == "chromium":
                if env.on_chromium_context is not None:
                    env.on_chromium_context()
                if env.chromium_context_error:
                    raise RuntimeError("context creation failed")
            return DummyCtx(self.backend)

        def close(self):
            pass

    class DummyPW:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        class chromium:
            @staticmethod
            def connect_over_cdp(_url):
                if env.cdp_error:
                    raise RuntimeError("obscura down")
                env.launches.append("obscura")
                return DummyBrowser("obscura")

            @staticmethod
            def launch(**_kw):
                if env.launch_error:
                    raise RuntimeError("chromium unavailable")
                env.launches.append("chromium")
                return DummyBrowser("chromium")

    def fake_apply_one(ctx, j, *a, **kw):
        fn = env.obscura_apply if ctx.backend == "obscura" else env.chromium_apply
        if fn is None:
            return {"job_id": j["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True}
        return fn(ctx, j)

    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: DummyPW())
    monkeypatch.setattr(career_apply, "apply_one", fake_apply_one)

    with core.db():
        pass
    return env


def _applied_or_counted() -> int:
    day = core.start_of_today_iso()
    with core.db() as db:
        return db.execute(
            "SELECT COUNT(*) FROM applications WHERE status='applied' AND julianday(at)>=julianday(?)",
            (day,),
        ).fetchone()[0]


def _add_job(url, *, source="career", title="Platform Engineer", company="Acme Corp",
             location="Pune, Maharashtra, India", description="Build reliable cloud infrastructure.",
             status="scored", score=90.0, apply_url=""):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,status,score,matched,apply_url)"
            " VALUES(?,?,?,?,?,?,?,?, '[]', ?)",
            (source, url, title, company, location, description, status, score, apply_url),
        ).lastrowid


def _job_row(jid: int) -> dict:
    with core.db() as db:
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def _tasks(jid: int | None = None) -> list[dict]:
    with core.db() as db:
        if jid is None:
            return [dict(r) for r in db.execute("SELECT * FROM application_tasks ORDER BY id")]
        return [dict(r) for r in db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id", (jid,))]


def _apps() -> list[dict]:
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM applications ORDER BY url")]


_UNSUPPORTED = {"status": "unresolved", "reason_code": "unsupported_control", "submission_attempted": False}


def test_timeout_after_submit_never_auto_retried_until_owner_marks_not_applied(safety_env):
    jid = _add_job("https://boards.greenhouse.io/acme/jobs/101")
    job = _job_row(jid)

    def timeout_after_submit(_ctx, j):
        j["_apply_progress"] = {"submission_attempted": True}
        j["_last_stage"] = "apply_click"
        raise selected_apply.JobTimedOut()

    safety_env.obscura_apply = timeout_after_submit
    out = career_apply.run_batch(safety_env.profile, [job], dry=False, pause=(0, 0), emit=lambda *_: None)

    assert safety_env.launches == ["obscura"]
    assert out[0]["status"] == "unconfirmed"
    assert out[0]["reason_code"] == "job_timeout"
    assert _job_row(jid)["status"] == "form_unconfirmed"
    task = _tasks(jid)[0]
    assert task["state"] == "form_unconfirmed"
    assert [a["status"] for a in _apps()] == ["unconfirmed"]

    # Auto-retry and manual retry are both refused, even after profile changes.
    assert career_apply.eligible(safety_env.profile, [jid], dry=False)[0] == []
    safety_env.profile["compensation"]["expected_ctc_inr"] = 2200000
    assert "error" in selected_apply.enqueue(safety_env.profile, [jid], False)
    refused_retry = review_inbox.act("retry", [jid], dry_run=False)
    assert refused_retry["done"] == []
    assert "Not sent" in refused_retry["skipped"][0]["reason"]  # the app's name for not_applied

    # Only after the owner marks not_applied can a retry be enqueued.
    marked = review_inbox.act("not_applied", [jid], task_ids={str(jid): task["id"]})
    assert marked["done"] == [jid]
    assert _job_row(jid)["status"] == "scored"
    assert _tasks(jid)[0]["state"] == "reviewed_not_submitted"
    assert _apps() == []

    retried = selected_apply.enqueue(safety_env.profile, [jid], False)
    assert retried["jobs"] == 1


def test_browser_context_failure_before_page_creation_is_safe_to_retry(safety_env):
    g1 = _add_job("https://boards.greenhouse.io/acme/jobs/201", company="AlphaCo")
    w1 = _add_job("https://acme.wd5.myworkdayjobs.com/en-US/jobs/202", company="BetaCo")
    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}
    safety_env.chromium_context_error = True

    out = career_apply.run_batch(
        safety_env.profile,
        [_job_row(g1), _job_row(w1)],
        dry=False,
        pause=(0, 0),
        emit=lambda *_: None,
    )

    by_id = {r["job_id"]: r for r in out}
    # Workday job failed in browser.new_context() before any page was opened -> safe to retry.
    assert by_id[w1]["status"] == "error"
    assert by_id[w1]["submission_attempted"] is False
    assert _tasks(w1)[0]["state"] == "retryable"
    assert _job_row(w1)["status"] == "scored"
    # Deferred Greenhouse job keeps its safe Obscura result.
    assert by_id[g1]["status"] == "unresolved"
    assert _tasks(g1)[0]["state"] == "requires_input"
    assert _job_row(g1)["status"] == "scored"
    assert _apps() == []

    # Safe pre-page failure can be retried via enqueue.
    assert selected_apply.enqueue(safety_env.profile, [w1], False)["jobs"] == 1


def test_browser_failure_after_context_creation_is_uncertain_and_blocks_retry(safety_env):
    jid = _add_job("https://boards.greenhouse.io/acme/jobs/203")

    def crash_after_page(_ctx, _j):
        raise RuntimeError("renderer crashed after page creation")

    safety_env.obscura_apply = crash_after_page
    out = career_apply.run_batch(safety_env.profile, [_job_row(jid)], dry=False, pause=(0, 0), emit=lambda *_: None)

    assert safety_env.launches == ["obscura"]
    assert out[0]["status"] == "unconfirmed"
    assert _tasks(jid)[0]["state"] == "form_unconfirmed"
    assert _job_row(jid)["status"] == "form_unconfirmed"
    assert [a["status"] for a in _apps()] == ["unconfirmed"]
    assert career_apply.eligible(safety_env.profile, [jid], dry=False)[0] == []
    assert "error" in selected_apply.enqueue(safety_env.profile, [jid], False)


def test_retry_refused_while_same_pass_is_running_in_chromium(safety_env):
    jid = _add_job("https://boards.greenhouse.io/acme/jobs/301")
    job = _job_row(jid)
    checks = {}
    second_pass_calls = []

    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}

    def in_chromium(_ctx, j):
        task = _tasks(jid)[0]
        checks["state"] = task["state"]
        checks["job_status"] = _job_row(jid)["status"]
        checks["enqueue"] = selected_apply.enqueue(safety_env.profile, [jid], False)
        checks["eligible"] = career_apply.eligible(safety_env.profile, [jid], dry=False)[0]
        try:
            selected_apply.review(jid, task["id"], "not_submitted")
            checks["review_err"] = ""
        except ValueError as exc:
            checks["review_err"] = str(exc)
        # Simulate another batch trying to run the same job concurrently while Chromium owns it.
        second = career_apply.run_batch(
            safety_env.profile,
            [job],
            dry=False,
            pause=(0, 0),
            emit=lambda *_: None,
            on_result=lambda jj, rr: second_pass_calls.append((jj["id"], rr["status"])),
        )
        checks["second_batch_out"] = second
        return {"job_id": j["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True}

    safety_env.chromium_apply = in_chromium
    out = career_apply.run_batch(safety_env.profile, [job], dry=False, pause=(0, 0), emit=lambda *_: None)

    assert checks["state"] == "running"
    assert checks["job_status"] == "queued"
    assert "error" in checks["enqueue"]
    assert checks["eligible"] == []
    assert checks["review_err"]
    assert checks["second_batch_out"] == []
    assert second_pass_calls == []
    assert out[0]["status"] == "applied"
    assert len(_tasks(jid)) == 1
    assert len(_apps()) == 1


def test_same_employer_posting_under_two_job_ids_and_urls_is_blocked(safety_env):
    desc = "Build reliable Python and Kubernetes infrastructure for the Pune platform team."
    j1 = _add_job("https://boards.greenhouse.io/acme/jobs/401", description=desc)
    j2 = _add_job("https://jobs.lever.co/acme/402", description=desc)
    seen_chromium = []

    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}

    def in_chromium(_ctx, j):
        seen_chromium.append(j["id"])
        if j["id"] == j1:
            assert "error" in selected_apply.enqueue(safety_env.profile, [j2], False)
            return {"job_id": j["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True}
        pytest.fail("duplicate posting j2 must never run in Chromium")

    safety_env.chromium_apply = in_chromium
    career_apply.run_batch(
        safety_env.profile,
        [_job_row(j1), _job_row(j2)],
        dry=False,
        pause=(0, 0),
        emit=lambda *_: None,
    )

    assert seen_chromium == [j1]
    assert _tasks(j2) == []
    assert "error" in selected_apply.enqueue(safety_env.profile, [j2], False)


@pytest.mark.parametrize("when", ["before_chromium", "after_new_context", "during_reservation"])
def test_stop_ends_reserved_jobs_safely_with_nothing_submitted(safety_env, monkeypatch, when):
    g1 = _add_job("https://boards.greenhouse.io/acme/jobs/501", company="AlphaCo")
    w1 = _add_job("https://acme.wd5.myworkdayjobs.com/en-US/jobs/502", company="BetaCo")
    chromium_ran = []

    def obscura(_ctx, j):
        if when == "before_chromium":
            safety_env.stop_file.write_text("paused\n")
        return {"job_id": j["id"], **_UNSUPPORTED}

    if when == "after_new_context":
        safety_env.on_chromium_context = lambda: safety_env.stop_file.write_text("paused\n")
    elif when == "during_reservation":
        real_stopped = autopilot.stopped
        calls = [0]

        def flip_stop():
            calls[0] += 1
            if calls[0] >= 2:  # flips right when Chromium tries to reserve/recheck
                safety_env.stop_file.write_text("paused\n")
                return True
            return real_stopped()

        monkeypatch.setattr(autopilot, "stopped", flip_stop)

    safety_env.obscura_apply = obscura
    safety_env.chromium_apply = lambda _ctx, j: chromium_ran.append(j["id"]) or {
        "job_id": j["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True,
    }

    career_apply.run_batch(
        safety_env.profile,
        [_job_row(g1), _job_row(w1)],
        dry=False,
        pause=(0, 0),
        emit=lambda *_: None,
    )

    assert chromium_ran == []
    assert _apps() == []
    assert _tasks(g1)[0]["state"] not in ("running", "queued")
    assert _job_row(g1)["status"] == "scored"
    for t in _tasks(w1):
        assert t["state"] not in ("running", "queued")
    assert _job_row(w1)["status"] == "scored"


@pytest.mark.parametrize("failure", ["cap_exhausted", "live_disallowed", "chromium_unavailable"])
def test_renewed_eligibility_failure_or_chromium_unavailable_finalizes_reserved_jobs(safety_env, failure):
    g1 = _add_job("https://boards.greenhouse.io/acme/jobs/601", company="AlphaCo")
    chromium_ran = []

    def obscura(_ctx, j):
        if failure == "cap_exhausted":
            with core.db() as db:
                db.execute(
                    "INSERT INTO applications(platform,title,company,location,url,status,at)"
                    " VALUES('career','Other','OtherCo','Pune','https://other.example/1','applied',?)",
                    (core.now_iso(),),
                )
            safety_env.profile["limits"]["max_applies_per_day_total"] = 1
        elif failure == "live_disallowed":
            safety_env.profile["safety"]["confirmed_by_user"] = False
        else:
            safety_env.launch_error = True
        return {"job_id": j["id"], **_UNSUPPORTED}

    safety_env.obscura_apply = obscura
    safety_env.chromium_apply = lambda _ctx, j: chromium_ran.append(j["id"]) or {
        "job_id": j["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True,
    }

    out = career_apply.run_batch(
        safety_env.profile,
        [_job_row(g1)],
        dry=False,
        pause=(0, 0),
        emit=lambda *_: None,
    )

    assert chromium_ran == []
    assert len(out) == 1 and out[0]["status"] == "unresolved"
    assert _tasks(g1)[0]["state"] == "requires_input"
    assert _job_row(g1)["status"] == "scored"
    if failure == "cap_exhausted":
        assert all(a["url"] != "https://boards.greenhouse.io/acme/jobs/601" for a in _apps())
    else:
        assert _apps() == []


def test_naukri_cooldown_and_daily_caps_hold_with_ready_only_and_smart_routing(safety_env, monkeypatch):
    # 1. Naukri cooldown holds even when ready_only exists.
    n1 = _add_job("https://www.naukri.com/job-listings-sre-acme-701", source="naukri", company="NaukriCo1")
    n2 = _add_job("https://www.naukri.com/job-listings-sre-acme-702", source="naukri", company="NaukriCo2")
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)
    ready = server_apply.list_jobs({"status": "scored", "ready_only": True})
    assert {r["id"] for r in ready["jobs"]} == {n1, n2}

    queued = selected_apply.enqueue(safety_env.profile, [n1, n2], False)
    assert queued["jobs"] == 2
    calls = []

    def execute_naukri(job, method, dry):
        calls.append((job["id"], method, dry))
        return {
            "status": "error",
            "reason_code": "access_denied",
            "reason": "Site denied access",
            "submission_attempted": False,
            "submission_confirmed": False,
        }

    out = selected_apply.run(queued["task_id"], profile=safety_env.profile, execute=execute_naukri, emit=lambda *a, **kw: None)
    assert calls == [(n1, "naukri", False)]
    assert out["cancelled"] == 1
    assert autopilot.platform_blocked("naukri")

    n3 = _add_job("https://www.naukri.com/job-listings-sre-acme-703", source="naukri", company="NaukriCo3")
    blocked = selected_apply.enqueue(safety_env.profile, [n3], False)
    assert "error" in blocked and blocked["jobs"] == 0

    # 2. Career daily cap holds across smart-routed runs, including uncertain submissions.
    safety_env.profile["autopilot"]["career_apply_max_per_day"] = 1
    c1 = _add_job("https://boards.greenhouse.io/acme/jobs/704", company="CapOne")
    c2 = _add_job("https://boards.greenhouse.io/acme/jobs/705", company="CapTwo")
    safety_env.obscura_apply = lambda _ctx, j: {
        "job_id": j["id"],
        "status": "unconfirmed",
        "submission_attempted": True,
        "submission_confirmed": False,
    }
    career_apply.run_batch(
        safety_env.profile,
        [_job_row(c1), _job_row(c2)],
        dry=False,
        pause=(0, 0),
        emit=lambda *_: None,
    )
    assert len(_tasks(c1)) == 1 and _tasks(c1)[0]["state"] == "form_unconfirmed"
    assert _tasks(c2) == []


def test_apply_one_new_page_failure_is_safe_before_submit(tmp_path, monkeypatch):
    monkeypatch.setattr(career_apply_browser, "ROOT", tmp_path)

    class FailNewPageCtx:
        def new_page(self):
            raise RuntimeError("page creation failed")

    res = career_apply_browser.apply_one(
        FailNewPageCtx(),
        {"id": 1, "url": "https://boards.greenhouse.io/acme/jobs/801", "title": "SRE", "company": "Acme"},
        {},
        dry=False,
        shot_dir=tmp_path,
    )
    assert res["status"] == "error"
    assert res["submission_attempted"] is False
    assert res["submission_confirmed"] is False


def test_apply_one_exception_after_new_page_with_possible_submit_is_uncertain(tmp_path, monkeypatch):
    monkeypatch.setattr(career_apply_browser, "ROOT", tmp_path)

    class DummyPage:
        url = "https://boards.greenhouse.io/acme/jobs/802"
        def is_closed(self): return False
        def close(self): pass

    class PageCtx:
        def new_page(self):
            return DummyPage()

    def boom_after_submit(_page, _url, res):
        res["submission_attempted"] = True
        raise RuntimeError("target closed after click")

    monkeypatch.setattr(career_apply_browser, "_navigate_initial", boom_after_submit)
    res = career_apply_browser.apply_one(
        PageCtx(),
        {"id": 2, "url": "https://boards.greenhouse.io/acme/jobs/802", "title": "SRE", "company": "Acme"},
        {},
        dry=False,
        shot_dir=tmp_path,
    )
    assert res["status"] == "unconfirmed"
    assert res["submission_attempted"] is True
    assert res["submission_confirmed"] is False


def test_eligible_excludes_active_same_vacancy_copy_check(safety_env):
    """If job A is already running in Chromium, a second copy B (different job id and URL) cannot be enqueued or run."""
    desc = "Own Kubernetes clusters and CI/CD pipelines in Pune."
    j1 = _add_job("https://boards.greenhouse.io/acme/jobs/901", description=desc)
    j2 = _add_job("https://jobs.lever.co/acme/902", description=desc)

    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}
    seen_j2_in_chromium = []

    def in_chromium(_ctx, j):
        if j["id"] == j1:
            # While j1 is running in Chromium, enqueue for j2 must be refused.
            blocked = selected_apply.enqueue(safety_env.profile, [j2], False)
            assert "error" in blocked and blocked["jobs"] == 0
            # Another run_batch attempting j2 must also refuse it via can_start/_active_vacancy_copy.
            second = career_apply.run_batch(
                safety_env.profile,
                [_job_row(j2)],
                dry=False,
                pause=(0, 0),
                emit=lambda *_: None,
                on_result=lambda jj, rr: seen_j2_in_chromium.append((jj["id"], rr["status"])),
            )
            assert second == []
            return {"job_id": j["id"], "status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False}
        pytest.fail("duplicate job j2 should not run")

    safety_env.chromium_apply = in_chromium
    out = career_apply.run_batch(safety_env.profile, [_job_row(j1)], dry=False, pause=(0, 0), emit=lambda *_: None)
    assert out[0]["status"] == "unconfirmed"
    assert seen_j2_in_chromium == []
    assert _tasks(j2) == []
    assert "error" in selected_apply.enqueue(safety_env.profile, [j2], False)
    assert career_apply.eligible(safety_env.profile, [j2], dry=False)[0] == []


def test_dead_browser_new_context_stops_and_never_uses_up_attempts(safety_env, monkeypatch):
    """When new_context fails from the 2nd call (Obscura unavailable), stop calling the dead browser and do not
    insert form_attempts rows for jobs that never got a page."""
    monkeypatch.setattr(obscura_client, "is_obscura_available", lambda: False)
    ids = [
        _add_job(f"https://boards.greenhouse.io/acme/jobs/{1001 + i}", company=f"DeadCo{i}")
        for i in range(5)
    ]
    jobs = [_job_row(jid) for jid in ids]
    ctx_calls = []

    class DeadAfterFirstBrowser:
        def new_context(self, **kw):
            ctx_calls.append(len(ctx_calls) + 1)
            if len(ctx_calls) >= 2:
                raise RuntimeError("Target page, context or browser has been closed")
            return types.SimpleNamespace(
                backend="chromium",
                pages=[],
                set_default_timeout=lambda *_: None,
                set_default_navigation_timeout=lambda *_: None,
                close=lambda: None,
            )

        def close(self):
            pass

    import playwright.sync_api as pw_sync

    class PW:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        class chromium:
            @staticmethod
            def launch(**_kw):
                return DeadAfterFirstBrowser()

    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: PW())
    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], "status": "unresolved", "submission_attempted": False}
    safety_env.chromium_apply = lambda _ctx, j: {"job_id": j["id"], "status": "unresolved", "submission_attempted": False}
    recorded = []

    def on_result(j, r):
        recorded.append((j["id"], r))
        career_apply.record(j, r, False)

    out = career_apply.run_batch(safety_env.profile, jobs, dry=False, pause=(0, 0), emit=lambda *_: None,
                                 on_result=on_result)

    assert len(ctx_calls) == 2  # stopped trying the dead browser after the 2nd call failed
    with core.db() as db:
        attempt_job_ids = [r[0] for r in db.execute("SELECT job_id FROM form_attempts ORDER BY id").fetchall()]
    assert attempt_job_ids == [ids[0]]
    assert _apps() == []
    by_id = {r["job_id"]: r for r in out}
    assert len(by_id) == 5
    for jid in ids[1:]:
        r = by_id[jid]
        assert r["status"] == "error"
        assert r["reason_code"] == "browser_start_failed"
        assert r["submission_attempted"] is False
        assert r["submission_confirmed"] is False
        assert r["not_attempted"] is True
        assert _tasks(jid)[0]["state"] == "retryable"
        assert _job_row(jid)["status"] == "scored"
    # Automatic selection still picks jobs 2-5 because they used up zero attempts.
    eligible_ids = [j["id"] for j in career_apply.eligible(safety_env.profile, dry=False)[0]]
    assert set(ids[1:]).issubset(eligible_ids)


def test_chromium_launch_failure_after_obscura_pass_reports_unattempted_without_attempt_rows(safety_env):
    """When Chromium fails to launch after an earlier Obscura pass produced results, unattempted jobs get a
    not-attempted retryable result (reason_code='browser_start_failed') with no form_attempts rows."""
    g1 = _add_job("https://boards.greenhouse.io/acme/jobs/1101", company="PassCo")
    w1 = _add_job("https://acme.wd5.myworkdayjobs.com/en-US/jobs/1102", company="LaunchFailCo")
    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}
    safety_env.launch_error = True
    recorded = []

    def on_result(j, r):
        recorded.append((j["id"], r))
        career_apply.record(j, r, False)

    out = career_apply.run_batch(safety_env.profile, [_job_row(g1), _job_row(w1)], dry=False, pause=(0, 0),
                                 emit=lambda *_: None, on_result=on_result)

    by_id = {r["job_id"]: r for r in out}
    assert by_id[g1]["status"] == "unresolved"
    assert by_id[w1]["status"] == "error"
    assert by_id[w1]["reason_code"] == "browser_start_failed"
    assert by_id[w1]["submission_attempted"] is False
    assert by_id[w1]["submission_confirmed"] is False
    assert by_id[w1]["not_attempted"] is True
    assert selected_apply.result_state(by_id[w1]) == "retryable"
    assert _apps() == []
    with core.db() as db:
        attempt_job_ids = [r[0] for r in db.execute("SELECT job_id FROM form_attempts ORDER BY id").fetchall()]
    assert attempt_job_ids == [g1]


def test_interrupt_during_headless_attempt_is_recorded_as_uncertain(safety_env):
    jid = _add_job("https://boards.greenhouse.io/acme/jobs/204", company="GammaCo")

    def interrupted(_ctx, _j):
        raise KeyboardInterrupt

    safety_env.obscura_apply = lambda _ctx, j: {"job_id": j["id"], **_UNSUPPORTED}
    safety_env.chromium_apply = interrupted
    with pytest.raises(KeyboardInterrupt):
        career_apply.run_batch(safety_env.profile, [_job_row(jid)], dry=False, pause=(0, 0), emit=lambda *_: None)

    # The interrupted attempt is recorded at once; it must not stay running until a later reconcile.
    assert _tasks(jid)[0]["state"] == "form_unconfirmed"
    assert _job_row(jid)["status"] == "form_unconfirmed"


def test_failed_recording_after_browser_failure_leaves_no_job_running(safety_env):
    w1 = _add_job("https://acme.wd5.myworkdayjobs.com/en-US/jobs/207", company="ZetaCo")
    safety_env.chromium_context_error = True
    calls = []

    def on_result(j, r):
        calls.append(j["id"])
        if len(calls) == 1:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        career_apply.run_batch(safety_env.profile, [_job_row(w1)], dry=False, pause=(0, 0), emit=lambda *_: None,
                               on_result=on_result)
    assert _tasks(w1)[0]["state"] != "running"
    assert _job_row(w1)["status"] != "queued"