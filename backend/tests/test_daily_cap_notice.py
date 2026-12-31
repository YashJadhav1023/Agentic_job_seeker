"""Tests for daily total application cap phone alert (once/day) and in-app run summary notice."""
from datetime import datetime, timedelta, timezone
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import autopilot  # noqa: E402
import career_apply  # noqa: E402
import core  # noqa: E402
import keys  # noqa: E402
import notify  # noqa: E402
import selected_apply  # noqa: E402
import server  # noqa: E402


class _FakeHttpResponse:
    status = 200

    def __init__(self, body=b'{"ok":true}'):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


@pytest.fixture
def cap_env(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    profile = {
        "applicant": {
            "name": "Test Owner",
            "email": "owner@example.test",
            "phone": "9999999999",
            "resume_path": str(resume),
        },
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": 1000000, "notice_period_days": 0},
        "search": {"keywords": ["Python"], "locations": ["Pune"], "title_include": "", "title_exclude": ""},
        "limits": {
            "max_applies_per_day_total": 7,
            "max_applies_per_run_per_platform": 5,
            "delay_between_jobs_sec": 0,
            "delay_between_searches_sec": 0,
        },
        "autopilot": {
            "career_apply": True,
            "career_apply_max_per_run": 5,
            "career_apply_max_per_day": 40,
            "platforms": ["linkedin"],
        },
        "hr_outreach": {"max_emails_per_day": 10},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "notifications": {"ntfy_topic": "ajs-synthetic-topic-123456"},
    }
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    (tmp_path / "secrets").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _pl: "")
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda *a, **kw: 0)
    monkeypatch.setattr("session_check.gate", lambda *a, **kw: True)
    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _FakeHttpResponse())
    with core.db():
        pass
    return profile, reqs


def _add_job(url, *, source="linkedin", status="scored", company="CapCo"):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES(?,?,?,?,?,90,'[]')",
            (source, url, "Backend Engineer", company, status),
        ).lastrowid


def _add_applied_today(n, *, platform="linkedin"):
    with core.db() as db:
        for i in range(n):
            url = (f"https://www.linkedin.com/jobs/view/{1000 + i}" if platform == "linkedin"
                   else f"https://careers.example.com/jobs/{platform}-{i}")
            db.execute(
                "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,'applied',?)",
                (platform, "Eng", f"Co{i}", "IN", url, core.now_iso()),
            )


def test_autopilot_cap_hit_sends_one_ntfy_alert_and_persists_run_summary_notice(cap_env, monkeypatch):
    profile, reqs = cap_env
    _add_applied_today(7)
    _add_job("https://www.linkedin.com/jobs/view/9001", source="linkedin")
    monkeypatch.setenv("JOBHUB_RUN_ID", "run-auto-cap-1")
    with core.db() as db:
        db.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
            ("run-auto-cap-1", "autopilot", "{}", core.now_iso(), str(core.RUNS / "run-auto-cap-1.log"), 0, 0),
        )

    res = autopilot.run({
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

    assert len(reqs) == 1
    body = reqs[0].data.decode("utf-8")
    assert "7 applications today" in body
    assert "Sending resumes tomorrow" in body
    assert "Profile > Daily limit" in body
    assert "100" not in body

    out_sum = autopilot.outcome_summary(res)
    assert "7 applications today" in out_sum.get("notice", "")
    assert "Profile > Daily limit" in out_sum["notice"]
    core.save_run_summary(out_sum)
    status = core.run_status("run-auto-cap-1", 0)
    assert status["outcome_summary"]["notice"] == out_sum["notice"]


def test_second_cap_hit_same_day_sends_no_second_phone_message(cap_env):
    profile, reqs = cap_env
    _add_applied_today(7)
    _add_job("https://www.linkedin.com/jobs/view/cap-hit-10", source="linkedin")
    _add_job("https://www.linkedin.com/jobs/view/cap-hit-11", source="linkedin")

    res1 = autopilot.run({
        "dry_run": False, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": True, "form": False, "email": False, "platforms": ["linkedin"],
    })
    res2 = autopilot.run({
        "dry_run": False, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": True, "form": False, "email": False, "platforms": ["linkedin"],
    })

    assert len(reqs) == 1
    assert "7 applications today" in autopilot.outcome_summary(res1).get("notice", "")
    assert "7 applications today" in autopilot.outcome_summary(res2).get("notice", "")


def test_selected_apply_mid_run_cap_hit_sends_telegram_once_and_saves_run_summary(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    profile["notifications"] = {"telegram_chat_id": "123456789"}
    monkeypatch.setattr(keys, "get", lambda name: "bot-secret-token" if name == "telegram" else "")

    j1 = _add_job("https://www.linkedin.com/jobs/view/sel-cap-1", source="linkedin", company="Alpha")
    j2 = _add_job("https://www.linkedin.com/jobs/view/sel-cap-2", source="linkedin", company="Beta")
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "run-sel-cap-1", "dry_run": False})

    queued = selected_apply.enqueue(profile, [j1, j2], False)
    assert queued["jobs"] == 2
    assert reqs == []

    # Another lane/process fills 1 slot before j2 executes, so j1 hits 2/2 and j2 stops on the cap.
    _add_applied_today(1)

    monkeypatch.setenv("JOBHUB_RUN_ID", "run-sel-cap-1")
    with core.db() as db:
        db.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
            ("run-sel-cap-1", "applications-selected", "{}", core.now_iso(), str(core.RUNS / "run-sel-cap-1.log"), 0, 0),
        )

    summary = selected_apply.run(
        queued["task_id"],
        profile=profile,
        execute=lambda *a: {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 2},
        emit=lambda *a, **k: None,
        session_ok=lambda *a: True,
    )

    assert summary["applied"] == 1
    assert summary["cancelled"] == 1
    assert len(reqs) == 1
    assert "api.telegram.org" in reqs[0].full_url
    payload = json.loads(reqs[0].data.decode("utf-8"))
    assert "2 applications today" in payload["text"]
    assert "Profile > Daily limit" in payload["text"]
    assert "2 applications today" in summary.get("notice", "")

    # Second cap hit on the same day via selected_apply.enqueue must not send a second alert.
    j3 = _add_job("https://careers.example.com/jobs/sel-cap-3", source="career", company="Gamma")
    again = selected_apply.enqueue(profile, [j3], False)
    assert "error" in again
    assert len(reqs) == 1
    assert "2 applications today" in again.get("notice", "")


def test_career_apply_total_cap_notifies_but_career_subcap_does_not(cap_env):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 10
    profile["autopilot"]["career_apply_max_per_day"] = 1
    _add_applied_today(1, platform="career")
    _add_job("https://careers.example.com/jobs/career-subcap-1", source="career")

    # Career sub-cap reached (1/1) while daily total cap (1/10) is NOT reached: no daily-cap alert.
    sub_res = career_apply.main({"dry": False})
    assert sub_res.get("skipped") == "daily application cap reached"
    assert reqs == []
    assert "notice" not in sub_res

    # Now reach daily total cap (10/10): alert fires once with 10 from profile.
    _add_applied_today(9, platform="linkedin")
    tot_res = career_apply.main({"dry": False})
    assert len(reqs) == 1
    assert "10 applications today" in reqs[0].data.decode("utf-8")
    assert "10 applications today" in tot_res.get("notice", "")


def test_dry_run_never_sends_daily_cap_alert(cap_env):
    profile, reqs = cap_env
    _add_applied_today(7)
    j1 = _add_job("https://www.linkedin.com/jobs/view/dry-cap-1", source="linkedin")

    res = autopilot.run({
        "dry_run": True, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": True, "form": False, "email": False, "platforms": ["linkedin"],
    })
    enq = selected_apply.enqueue(profile, [j1], True)
    assert reqs == []
    assert "notice" not in autopilot.outcome_summary(res)
    assert "notice" not in enq


def test_next_day_cap_hit_sends_again(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 1
    _add_applied_today(1)
    _add_job("https://www.linkedin.com/jobs/view/nextday-1", source="linkedin")
    monkeypatch.setattr(server, "_has_session", lambda _pl: True)

    yesterday = (datetime.now(timezone.utc).astimezone() - timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).isoformat()
    core.kv_set("daily_cap_notified_date", yesterday[:10])

    res = server.apply_jobs({"platform": "linkedin", "dry_run": False, "limit": 1})
    assert res["error"] == "daily application cap reached"
    assert len(reqs) == 1
    assert "1 application today" in reqs[0].data.decode("utf-8")
    assert "1 application today" in res.get("notice", "")


def test_autopilot_form_phase_cap_hit_notifies_and_sets_summary_notice(cap_env):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 5
    _add_applied_today(5)
    _add_job("https://careers.example.com/jobs/auto-form-cap-1", source="career")

    res = autopilot.run({
        "dry_run": False, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": False, "form": True, "email": False,
    })

    assert len(reqs) == 1
    assert "5 applications today" in reqs[0].data.decode("utf-8")
    assert "5 applications today" in autopilot.outcome_summary(res).get("notice", "")


def test_in_app_notice_attached_to_only_first_run_per_day_even_when_push_fails_or_unconfigured(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["notifications"] = {}  # no alert channel set up (push returns False)
    _add_applied_today(7)
    _add_job("https://www.linkedin.com/jobs/view/notice-once-1", source="linkedin")
    _add_job("https://www.linkedin.com/jobs/view/notice-once-2", source="linkedin")

    with core.db() as db:
        for rid in ("run-notice-1", "run-notice-2"):
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                (rid, "autopilot", "{}", core.now_iso(), str(core.RUNS / f"{rid}.log"), 0, 0),
            )

    monkeypatch.setenv("JOBHUB_RUN_ID", "run-notice-1")
    res1 = autopilot.run({
        "dry_run": False, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": True, "form": False, "email": False, "platforms": ["linkedin"],
    })
    core.save_run_summary(autopilot.outcome_summary(res1))

    # Simulate an alert channel being configured later the same day after push failed/no channel on run 1.
    profile["notifications"] = {"ntfy_topic": "ajs-synthetic-topic-123456"}
    monkeypatch.setenv("JOBHUB_RUN_ID", "run-notice-2")
    res2 = autopilot.run({
        "dry_run": False, "discover": False, "posts": False, "career": False, "careerops": False,
        "apply": True, "form": False, "email": False, "platforms": ["linkedin"],
    })
    core.save_run_summary(autopilot.outcome_summary(res2))

    assert reqs  # push was not claimed on run 1 (no channel), so run 2 could still send the phone alert
    s1 = core.run_status("run-notice-1", 0)["outcome_summary"]
    s2 = core.run_status("run-notice-2", 0)["outcome_summary"]
    assert "7 applications today" in s1.get("notice", "")
    assert "notice" not in s2


def test_selected_apply_filling_last_slot_sends_alert_and_sets_notice(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    _add_applied_today(1)
    j1 = _add_job("https://www.linkedin.com/jobs/view/last-slot-1", source="linkedin", company="Alpha")
    j2 = _add_job("https://www.linkedin.com/jobs/view/last-slot-2", source="linkedin", company="Beta")
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "run-sel-last-1", "dry_run": False})

    queued = selected_apply.enqueue(profile, [j1, j2], False)
    assert queued["jobs"] == 1
    assert reqs == []

    summary = selected_apply.run(
        queued["task_id"],
        profile=profile,
        execute=lambda *a: {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 2},
        emit=lambda *a, **k: None,
        session_ok=lambda *a: True,
    )

    assert summary["applied"] == 1
    assert len(reqs) == 1
    assert "2 applications today" in reqs[0].data.decode("utf-8")
    assert "2 applications today" in summary.get("notice", "")


def test_selected_apply_running_task_does_not_trigger_false_daily_cap_alert(cap_env):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    _add_applied_today(1)
    j1 = _add_job("https://www.linkedin.com/jobs/view/inflight-1", source="linkedin", company="Alpha")
    j2 = _add_job("https://www.linkedin.com/jobs/view/inflight-2", source="linkedin", company="Beta")
    other_batch = "a" * 32
    this_batch = "b" * 32
    now = core.now_iso()
    with core.db() as db:
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,0,'running','scored',?,?)",
            (other_batch, j1, "run-inflight-1", "linkedin", "https://www.linkedin.com/jobs/view/inflight-1", now, now),
        )
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,0,'queued','scored',?,?)",
            (this_batch, j2, "run-inflight-2", "linkedin", "https://www.linkedin.com/jobs/view/inflight-2", now, now),
        )

    summary = selected_apply.run(
        this_batch,
        profile=profile,
        execute=lambda *a: {"status": "applied", "submission_attempted": True, "submission_confirmed": True},
        emit=lambda *a, **k: None,
        session_ok=lambda *a: True,
    )

    assert summary["cancelled"] == 1
    assert reqs == []
    assert "notice" not in summary


def test_autopilot_apply_platform_running_task_does_not_trigger_false_daily_cap_alert(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    _add_applied_today(1)
    _add_job("https://www.linkedin.com/jobs/view/auto-false-1", source="linkedin", company="Gamma")
    monkeypatch.setattr(selected_apply, "enqueue", lambda *a, **kw: {"run_id": "run-sel-false", "jobs": 1})
    monkeypatch.setattr(
        core,
        "run_status",
        lambda *a, **kw: {
            "running": False,
            "queued": False,
            "state": "ok",
            "application_outcomes": [{"reason": "The daily application cap has been reached."}],
            "outcome_summary": {},
        },
    )

    out = autopilot.apply_platform(profile, autopilot.cfg(profile), "linkedin", False)

    assert reqs == []
    assert "notice" not in out


def test_dispatcher_running_task_does_not_trigger_false_daily_cap_alert(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    _add_applied_today(1)
    j1 = _add_job("https://www.linkedin.com/jobs/view/disp-inflight-1", source="linkedin", company="Delta")
    now = core.now_iso()
    with core.db() as db:
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,0,'running','scored',?,?)",
            ("c" * 32, j1, "run-disp-other", "linkedin", "https://www.linkedin.com/jobs/view/disp-inflight-1", now, now),
        )
        db.execute(
            "INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,0,?,?,?)",
            (
                "apply-linkedin-queued-1",
                "apply-linkedin",
                json.dumps(["python", "bot.py"]),
                str(core.ROOT),
                json.dumps({"JOBHUB_DAILY_CAP": "2"}),
                json.dumps({"platform": "linkedin"}),
                "",
                now,
            ),
        )
    monkeypatch.setattr(selected_apply, "reconcile", lambda *a, **kw: None)

    core._dispatch_queue_locked()

    assert reqs == []
    assert core.kv_get("daily_cap_notified_date") is None


def test_career_apply_visible_retry_skipped_by_cap_still_notifies(cap_env, monkeypatch):
    profile, reqs = cap_env
    profile["limits"]["max_applies_per_day_total"] = 2
    j1 = _add_job("https://careers.example.com/jobs/retry-cap-1", source="career", company="RetryCo")
    j2 = _add_job("https://careers.example.com/jobs/retry-cap-2", source="career", company="FillCo")

    class _DummyCtx:
        pages = []
        def set_default_timeout(self, _ms): pass
        def set_default_navigation_timeout(self, _ms): pass
        def close(self): pass

    class _DummyBrowser:
        def new_context(self, **kw): return _DummyCtx()
        def close(self): pass

    class _DummyChromium:
        def launch(self, **kw): return _DummyBrowser()

    class _DummyPW:
        chromium = _DummyChromium()

    class _DummyPlaywright:
        def __enter__(self): return _DummyPW()
        def __exit__(self, *a): return False

    import playwright.sync_api as pw_sync
    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: _DummyPlaywright())
    monkeypatch.setattr("browser_runtime.executable", lambda *a: "")
    monkeypatch.setattr(career_apply, "make_human", lambda *a, **kw: object())
    monkeypatch.setattr(career_apply, "make_account", lambda *a, **kw: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda *a, **kw: None)
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a, **kw: "")
    monkeypatch.setattr(career_apply.time, "sleep", lambda _s: None)
    monkeypatch.setattr(career_apply, "alert", lambda *a, **kw: None)

    def fake_apply_one(_ctx, j, *_a, **_kw):
        if j["id"] == j1:
            return {"job_id": j1, "status": "login", "submission_attempted": False, "submission_confirmed": False}
        _add_applied_today(1, platform="linkedin")
        return {"job_id": j2, "status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    monkeypatch.setattr(career_apply, "apply_one", fake_apply_one)

    res = career_apply.main({"dry": False})

    assert res["applied"] == 1
    assert len(res["results"]) == 2
    assert len(reqs) == 1
    assert "2 applications today" in reqs[0].data.decode("utf-8")
    assert "2 applications today" in res.get("notice", "")
