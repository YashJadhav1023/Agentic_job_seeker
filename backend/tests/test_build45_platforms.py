"""Build 45 PLATFORMS lane tests: Indeed in Full Autopilot (P1) and dynamic default platforms (P2)."""
import autopilot
import core
import indeed_runner
import login_helper
import selected_apply
import server_tools_schema


def _synthetic_profile(age_days=2):
    return {
        "applicant": {"name": "Test Candidate", "location": {"city": "Pune", "country": "India"}},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune"],
            "title_include": "devops|sre",
            "title_exclude": "senior|lead",
            "experience_years_filter": "0-2",
        },
        "autopilot": {
            "job_age_days": age_days,
            "max_discover": 120,
            "career_apply": False,
            "career_resolve": False,
            "careerops": False,
            "scan_posts": False,
            "use_jobspy": False,
        },
        "safety": {"dry_run_default": True},
        "hr_outreach": {"gmail_user": "candidate@example.com", "min_confidence": "medium", "max_emails_per_day": 10},
    }


def _stub_run_deps(monkeypatch, profile):
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(selected_apply, "reconcile", lambda *a, **k: None)
    monkeypatch.setattr(autopilot, "score_new", lambda *a, **k: {"scored": 0, "skipped": 0})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a, **k: 0)
    monkeypatch.setattr(autopilot, "cleanup_and_retry_phase", lambda *a, **k: {
        "closed_synced": 0, "checked": 0, "dead_archived": 0, "dead_job_ids": [],
        "retry_ids": [], "deferred_ids": [], "started_ids": [], "retried_ids": [],
    })
    monkeypatch.setattr(selected_apply, "held_jobs", lambda *a, **k: [])


def test_autopilot_run_schema_includes_indeed_and_explains_it():
    desc, schema = server_tools_schema.TOOLS["autopilot_run"]
    plat_enum = schema["properties"]["platforms"]["items"]["enum"]
    assert plat_enum == ["linkedin", "naukri", "indeed"]
    low = desc.lower()
    assert "indeed" in low
    assert "no auto-apply" in low
    assert "glassdoor" not in plat_enum


def test_autopilot_run_discovers_indeed_and_skips_indeed_apply(monkeypatch):
    profile = _synthetic_profile(age_days=3)
    _stub_run_deps(monkeypatch, profile)

    seen_indeed = []

    def fake_indeed_run(*, profile, limit, dry_run, hours_old, emit):
        seen_indeed.append({"profile": profile, "limit": limit, "dry_run": dry_run, "hours_old": hours_old, "emit": emit})
        return {"status": "ok", "found": 7, "saved_direct": 2, "saved_phone": 3, "skipped": 2, "errors": 0}

    apply_calls = []

    def fake_apply_platform(p, c, pl, dry, *, queue=None):
        apply_calls.append(pl)
        return {"platform": pl, "skipped": "none"}

    monkeypatch.setattr(indeed_runner, "run", fake_indeed_run)
    monkeypatch.setattr(autopilot, "discover_linkedin", lambda *a, **k: 1)
    monkeypatch.setattr(autopilot, "apply_platform", fake_apply_platform)

    res = autopilot.run({
        "platforms": ["linkedin", "indeed"],
        "discover": True,
        "apply": True,
        "email": False,
        "career": False,
        "careerops": False,
        "form": False,
        "dry_run": True,
        "max_discover": 120,
    })

    assert len(seen_indeed) == 1
    assert seen_indeed[0]["profile"] is profile
    assert seen_indeed[0]["limit"] == 120  # Indeed handoffs have no cap of their own
    assert seen_indeed[0]["dry_run"] is True
    assert seen_indeed[0]["hours_old"] == 72  # 24 * 3
    assert seen_indeed[0]["emit"] is autopilot.log
    assert res["discovered"] == {"linkedin": 1, "indeed": 5}
    assert apply_calls == ["linkedin"]
    assert res["platform_apply"] == [
        {"platform": "linkedin", "skipped": "none"},
        {
            "platform": "indeed",
            "skipped": "Indeed has no auto-apply: company-site jobs are applied there, the rest go to your phone.",
        },
    ]
    out = autopilot.outcome_summary(res)
    assert out["details"]["discovered_counts"]["indeed"] == 5
    assert any(
        "Indeed: Indeed has no auto-apply: company-site jobs are applied there, the rest go to your phone." in n
        for n in out["details"]["phase_notes"]
    )


def test_autopilot_run_skips_indeed_discovery_when_blocked(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    _stub_run_deps(monkeypatch, profile)
    autopilot.block_platform("indeed_search", 6, "HTTP 429 rate limited")

    called = []
    monkeypatch.setattr(indeed_runner, "run", lambda **kw: called.append(kw) or {"saved_direct": 9, "saved_phone": 0})

    res = autopilot.run({
        "platforms": ["indeed"],
        "discover": True,
        "apply": False,
        "email": False,
        "career": False,
        "careerops": False,
        "form": False,
        "dry_run": True,
    })

    assert called == []
    assert res["discovered"] == {"indeed": 0}


def test_autopilot_run_respects_stop_before_indeed_discovery(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    _stub_run_deps(monkeypatch, profile)
    is_stopped = {"v": False}
    monkeypatch.setattr(autopilot, "stopped", lambda: is_stopped["v"])

    def stop_during_linkedin(*a, **k):
        is_stopped["v"] = True
        return 1

    called = []
    monkeypatch.setattr(autopilot, "discover_linkedin", stop_during_linkedin)
    monkeypatch.setattr(indeed_runner, "run", lambda **kw: called.append(kw) or {"saved_direct": 1, "saved_phone": 0})

    res = autopilot.run({
        "platforms": ["linkedin", "indeed"],
        "discover": True,
        "apply": True,
        "email": False,
        "career": False,
        "careerops": False,
        "form": False,
        "dry_run": True,
    })

    assert called == []
    assert "indeed" not in res["discovered"]


def test_autopilot_run_survives_indeed_runner_exception(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    _stub_run_deps(monkeypatch, profile)

    def boom(**kw):
        raise RuntimeError("jobspy blew up")

    score_called = []
    monkeypatch.setattr(indeed_runner, "run", boom)
    monkeypatch.setattr(autopilot, "score_new", lambda *a, **k: score_called.append(True) or {"scored": 0, "skipped": 0})

    res = autopilot.run({
        "platforms": ["indeed"],
        "discover": True,
        "apply": True,
        "email": False,
        "career": False,
        "careerops": False,
        "form": False,
        "dry_run": True,
    })

    assert score_called == [True]
    assert res["discovered"] == {"indeed": 0}
    assert res["platform_apply"] == [
        {
            "platform": "indeed",
            "skipped": "Indeed has no auto-apply: company-site jobs are applied there, the rest go to your phone.",
        },
    ]


def test_autopilot_default_platforms_adds_indeed_only_when_linked(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    _stub_run_deps(monkeypatch, profile)
    monkeypatch.setattr(autopilot, "discover_linkedin", lambda *a, **k: 0)
    monkeypatch.setattr(autopilot, "discover_naukri", lambda *a, **k: 0)
    monkeypatch.setattr(indeed_runner, "run", lambda **kw: {"saved_direct": 1, "saved_phone": 0})
    monkeypatch.setattr(autopilot, "apply_platform", lambda p, c, pl, dry, queue=None: {"platform": pl, "skipped": "ok"})

    cookie_checks = []

    def no_cookie(path, names):
        cookie_checks.append((path, names))
        return False

    monkeypatch.setattr(login_helper, "has_cookie", no_cookie)
    unlinked = autopilot.run({
        "discover": True, "apply": False, "email": False,
        "career": False, "careerops": False, "form": False, "dry_run": True,
    })
    assert unlinked["platforms"] == ["linkedin", "naukri"]
    assert cookie_checks == [(core.ROOT / ".profiles" / "indeed", login_helper.SIGNED_IN["indeed"])]

    monkeypatch.setattr(login_helper, "has_cookie", lambda path, names: path == core.ROOT / ".profiles" / "indeed" and names == login_helper.SIGNED_IN["indeed"])
    linked = autopilot.run({
        "discover": True, "apply": True, "email": False,
        "career": False, "careerops": False, "form": False, "dry_run": True,
    })
    assert linked["platforms"] == ["linkedin", "naukri", "indeed"]
    assert linked["discovered"]["indeed"] == 1
    assert linked["platform_apply"][-1] == {
        "platform": "indeed",
        "skipped": "Indeed has no auto-apply: company-site jobs are applied there, the rest go to your phone.",
    }


def test_autopilot_explicit_platforms_does_not_add_indeed(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    _stub_run_deps(monkeypatch, profile)
    monkeypatch.setattr(login_helper, "has_cookie", lambda path, names: True)
    monkeypatch.setattr(autopilot, "discover_linkedin", lambda *a, **k: 0)
    monkeypatch.setattr(autopilot, "discover_naukri", lambda *a, **k: 0)
    indeed_called = []
    monkeypatch.setattr(indeed_runner, "run", lambda **kw: indeed_called.append(True) or {"saved_direct": 1, "saved_phone": 0})

    res = autopilot.run({
        "platforms": ["linkedin", "naukri"],
        "discover": True, "apply": False, "email": False,
        "career": False, "careerops": False, "form": False, "dry_run": True,
    })
    assert res["platforms"] == ["linkedin", "naukri"]
    assert indeed_called == []


def test_cleanup_and_retry_phase_works_with_indeed_only(monkeypatch):
    profile = _synthetic_profile(age_days=1)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(selected_apply, "sync_closed_jobs", lambda: 0)
    with core.db() as db:
        db.execute(
            "INSERT INTO jobs(id,source,url,title,company,status,found_at,updated_at) "
            "VALUES(901,'linkedin','https://www.linkedin.com/jobs/view/901','DevOps','Acme','scored',?,?)",
            (core.now_iso(), core.now_iso()),
        )
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,result,created_at,updated_at) "
            "VALUES('b1',901,'r1','linkedin','https://www.linkedin.com/jobs/view/901',0,'retryable','scored','{\"submission_attempted\":false}',?,?)",
            (core.now_iso(), core.now_iso()),
        )
    q = autopilot.cleanup_and_retry_phase(profile, autopilot.cfg(profile), False, platforms=["indeed"], form=False)
    assert q["retry_ids"] == []
