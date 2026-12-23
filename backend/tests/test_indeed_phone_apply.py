"""Indeed JobSpy discovery and phone-apply handoff tests (local SQLite only, no network)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import autopilot
import core
import review_inbox
import server

INDEED_URL = "https://in.indeed.com/viewjob?jk=abc123def456"
INDEED_CANON = "https://in.indeed.com/viewjob?jk=abc123def456"
ATS_URL = "https://job-boards.greenhouse.io/acme/jobs/12345"


class _FakeDF:
    def __init__(self, rows, *, errors=None, warnings=None):
        self._rows = list(rows)
        self.attrs = {"errors": errors or {}, "warnings": warnings or {}}

    def to_dict(self, orient="records"):
        assert orient == "records"
        return list(self._rows)


@pytest.fixture
def profile():
    return {
        "applicant": {
            "name": "Test User",
            "email": "user@example.test",
            "location": {"city": "Berlin", "country": "Germany"},
        },
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {
            "max_applies_per_day_total": 10,
            "max_applies_per_run_per_platform": 5,
        },
        "autopilot": {"max_search_queries": 4, "company_blocklist": ["BlockedCorp"]},
        "search": {
            "keywords": ["DevOps Engineer", "SRE"],
            "locations": ["Berlin", "Remote"],
            "title_include": "DevOps|SRE|Platform",
            "title_exclude": "Senior|Staff",
        },
    }


@pytest.fixture
def api_client(monkeypatch):
    import api

    key = "x" * 42
    monkeypatch.setenv("JOBHUB_API_TOKEN", key)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=5, window=60, ban=60))
    return TestClient(api.create_app(), headers={"Authorization": f"Bearer {key}"})


def test_posting_url_accepts_only_canonical_indeed_viewjob():
    import indeed_routes

    assert indeed_routes.posting_url(
        "https://in.indeed.com/viewjob?jk=abc123def456&utm_source=x&from=serp#top"
    ) == INDEED_CANON
    assert indeed_routes.posting_url("https://www.indeed.com/viewjob?jk=AbC_123-xyz") == (
        "https://www.indeed.com/viewjob?jk=AbC_123-xyz"
    )
    assert indeed_routes.posting_url("https://indeed.com/viewjob?jk=9876543210") == (
        "https://indeed.com/viewjob?jk=9876543210"
    )

    for bad in (
        "",
        "http://in.indeed.com/viewjob?jk=abc123def456",
        "https://in.indeed.com/jobs?q=devops",
        "https://in.indeed.com/rc/clk?jk=abc123def456",
        "https://in.indeed.com/pagead/clk?jk=abc123def456",
        "https://secure.indeed.com/account/login",
        "https://indeed.com.invalid/viewjob?jk=abc123def456",
        "https://user:pass@in.indeed.com/viewjob?jk=abc123def456",
        "https://in.indeed.com:8443/viewjob?jk=abc123def456",
        "https://in.indeed.com/viewjob?jk=short",
        "https://in.indeed.com/viewjob?jk=abc123def456&jk=other999999",
        "https://in.indeed.com/viewjob",
    ):
        assert indeed_routes.posting_url(bad) == "", f"should reject {bad}"


def test_direct_apply_url_rejects_indeed_and_private_hosts():
    import indeed_routes

    assert indeed_routes.direct_apply_url(f"{ATS_URL}?utm_source=indeed") == ATS_URL
    for bad in (
        "",
        INDEED_URL,
        "https://www.indeed.com/rc/clk?jk=abc123def456",
        "http://localhost:8000/apply",
        "https://127.0.0.1/jobs/1",
        "https://user@example.com/jobs/1",
    ):
        assert indeed_routes.direct_apply_url(bad) == "", f"should reject {bad}"


def test_indeed_runner_saves_direct_ats_and_phone_handoffs(monkeypatch, profile):
    import indeed_runner

    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    seen_calls = []

    def fake_scrape(**kw):
        seen_calls.append(kw)
        return _FakeDF([
            {
                "site": "indeed",
                "id": "in-11111111",
                "title": "DevOps Engineer",
                "company": "DirectCo",
                "location": "Berlin",
                "job_url": "https://de.indeed.com/viewjob?jk=direct123456&from=serp",
                "job_url_direct": f"{ATS_URL}?utm_source=indeed",
                "description": "Kubernetes role",
                "date_posted": "2026-12-23",
            },
            {
                "site": "indeed",
                "id": "in-22222222",
                "title": "Platform Engineer",
                "company": "PhoneCo",
                "location": "Remote",
                "job_url": "https://in.indeed.com/viewjob?jk=phone1234567&utm_medium=cpc",
                "job_url_direct": "",
                "description": "Terraform role",
                "date_posted": "2026-12-23",
            },
            {
                "site": "indeed",
                "id": "in-33333333",
                "title": "Senior DevOps Engineer",
                "company": "FilteredOut",
                "location": "Berlin",
                "job_url": "https://de.indeed.com/viewjob?jk=senior123456",
                "job_url_direct": "",
            },
            {
                "site": "indeed",
                "id": "in-44444444",
                "title": "DevOps Engineer",
                "company": "BlockedCorp",
                "location": "Berlin",
                "job_url": "https://de.indeed.com/viewjob?jk=blocked12345",
                "job_url_direct": "",
            },
        ])

    logs = []
    summary = indeed_runner.run(
        profile, limit=5, dry_run=True, scrape=fake_scrape, emit=logs.append
    )
    assert summary["status"] == "ok"
    assert summary["saved_direct"] == 1
    assert summary["saved_phone"] == 1
    assert seen_calls[0]["site_name"] == ["indeed"]
    assert seen_calls[0]["country_indeed"] == "germany"
    assert all("pune" not in str(c.get("location", "")).lower() for c in seen_calls)
    assert all("india" not in str(c.get("country_indeed", "")).lower() for c in seen_calls)

    with core.db() as db:
        rows = {r["company"]: dict(r) for r in db.execute("SELECT * FROM jobs")}
    assert set(rows) == {"DirectCo", "PhoneCo"}
    assert rows["DirectCo"]["apply_url"] == ATS_URL
    assert rows["DirectCo"]["resolve_note"] == "direct apply link from the job board"
    assert rows["DirectCo"]["status"] == "new"
    assert rows["PhoneCo"]["status"] == "blocked"
    assert rows["PhoneCo"]["url"] == "https://in.indeed.com/viewjob?jk=phone1234567"

    items = review_inbox.items()
    assert len(items) == 1
    assert items[0]["platform"] == "indeed"
    assert items[0]["need"] == "company_site"
    assert items[0]["handoff_url"] == "https://in.indeed.com/viewjob?jk=phone1234567"
    assert "Indeed" in items[0]["reason"]

    # Re-running must be idempotent (no duplicate phone task or job).
    second = indeed_runner.run(
        profile, limit=5, dry_run=True, scrape=fake_scrape, emit=logs.append
    )
    assert second["saved_direct"] == 0
    assert second["saved_phone"] == 0


def test_indeed_runner_reports_403_honestly_and_stops(monkeypatch, profile):
    import indeed_runner

    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    calls = 0

    def blocked_scrape(**kw):
        nonlocal calls
        calls += 1
        return _FakeDF([], errors={"indeed": "HTTP 403 Forbidden from in.indeed.com"})

    logs = []
    summary = indeed_runner.run(
        profile, limit=5, dry_run=True, scrape=blocked_scrape, emit=logs.append
    )
    assert calls == 1, "should stop immediately on first 403/429 block"
    assert summary["status"] == "blocked"
    assert summary["saved_phone"] == 0
    assert summary["saved_direct"] == 0
    text = "\n".join(logs)
    assert "Found 0 listings" not in text
    assert "403" in text
    assert autopilot.platform_blocked("indeed_search")


def test_indeed_runner_handles_empty_locations_without_hardcoding(monkeypatch, profile):
    import indeed_runner

    profile["search"]["locations"] = []
    profile["applicant"]["location"] = {}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    seen = []

    def fake_scrape(**kw):
        seen.append(kw)
        return _FakeDF([])

    summary = indeed_runner.run(profile, limit=3, dry_run=True, scrape=fake_scrape, emit=lambda _: None)
    assert summary["status"] == "no_results"
    assert seen
    assert seen[0]["location"] == "Remote"
    assert "country_indeed" not in seen[0]


def test_phone_handoff_confirm_and_conversion_tracking(monkeypatch, profile, api_client):
    import indeed_routes

    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    outcome = indeed_routes.save_job_or_review(
        {
            "site": "indeed",
            "id": "in-999",
            "title": "DevOps Engineer",
            "company": "PhoneAcme",
            "location": "Remote",
            "job_url": INDEED_URL,
            "job_url_direct": "",
        },
        profile,
    )
    assert outcome == "phone"

    items = review_inbox.items()
    assert len(items) == 1
    tid = items[0]["task_id"]
    jid = items[0]["job_id"]
    assert api_client.post("/api/v1/conversion/opened", json={"task_id": tid}).status_code == 200
    assert api_client.post("/api/v1/conversion/opened", json={"task_id": tid}).status_code == 200
    before = api_client.get("/api/v1/conversion").json()
    assert before["phone"] == {"offered": 1, "opened": 1, "confirmed": 0, "completion_pct": 0.0}

    assert review_inbox.act("mark_applied", [jid])["done"] == [jid]
    assert review_inbox.act("mark_applied", [jid])["done"] == []
    after = api_client.get("/api/v1/conversion").json()
    assert after["phone"] == {"offered": 1, "opened": 1, "confirmed": 1, "completion_pct": 100.0}


def test_apply_jobs_routes_indeed_without_login_or_browser(monkeypatch, profile):
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(server, "_has_session", lambda _pl: False)
    spawned = []

    def fake_spawn(kind, argv, cwd, env, dry, args):
        spawned.append((kind, argv, env, dry, args))
        return {"run_id": "run-indeed-1", "running": True}

    monkeypatch.setattr(core, "spawn", fake_spawn)
    res = server.apply_jobs({"platform": "indeed", "dry_run": True, "limit": 10})
    assert res["run_id"] == "run-indeed-1"
    assert len(spawned) == 1
    kind, argv, env, dry, args = spawned[0]
    assert kind == "indeed-search"
    assert argv[-1].endswith("indeed_runner.py")
    assert "main.py" not in " ".join(argv)
    assert env["JOBHUB_DRY_RUN"] == "1"
    assert dry is True
    assert args["platform"] == "indeed"


def test_openqodex_regressions(monkeypatch, profile):
    import indeed_routes
    import indeed_runner
    import naukri_routes

    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)

    # 1. Phone handoff rerun must not overwrite/demote an existing direct ATS job.
    assert indeed_routes.save_job_or_review(
        {
            "site": "indeed",
            "id": "in-direct-keep",
            "title": "DevOps Engineer",
            "company": "KeepDirectCo",
            "location": "Berlin",
            "job_url": "https://de.indeed.com/viewjob?jk=keepdirect123",
            "job_url_direct": ATS_URL,
        },
        profile,
    ) == "direct"
    assert indeed_routes.save_job_or_review(
        {
            "site": "indeed",
            "id": "in-direct-keep",
            "title": "DevOps Engineer",
            "company": "KeepDirectCo",
            "location": "Berlin",
            "job_url": "https://de.indeed.com/viewjob?jk=keepdirect123",
            "job_url_direct": "",
        },
        profile,
    ) == ""
    assert review_inbox.items() == []

    # 2. NaN must not short-circuit fallback fields.
    assert indeed_routes.save_job_or_review(
        {
            "site": "indeed",
            "id": "in-nan-fallback",
            "title": "Platform Engineer",
            "company": "NanCo",
            "location": "Remote",
            "job_url": float("nan"),
            "url": "https://in.indeed.com/viewjob?jk=nanfallback123",
            "job_url_direct": float("nan"),
            "apply_url": "https://job-boards.greenhouse.io/nanco/jobs/55555",
            "date_posted": float("nan"),
            "posted": "2026-12-23",
        },
        profile,
    ) == "direct"

    # 3. Submission guard uses description_fingerprint when location is blank.
    with core.db() as db:
        db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,status) "
            "VALUES('linkedin','https://www.linkedin.com/jobs/view/999999','DevOps Engineer','GuardCo','','Unique JD text 12345','applied')"
        )
    assert indeed_routes.save_job_or_review(
        {
            "site": "indeed",
            "id": "in-guard-desc",
            "title": "DevOps Engineer",
            "company": "GuardCo",
            "location": "",
            "description": "Unique JD text 12345",
            "job_url": "https://in.indeed.com/viewjob?jk=guarddesc1234",
            "job_url_direct": "",
        },
        profile,
    ) == ""

    # 4. Naukri phone handoff with empty detail falls back to _plain_reason.
    naukri_url = "https://www.naukri.com/job-listings-devops-empty-123456"
    with core.db() as db:
        njid = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,reason) VALUES('naukri',?,'DevOps','NkCo','blocked','')",
            (naukri_url,),
        ).lastrowid
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
            "VALUES('b1',?,'naukri',?,1,'needs_review','blocked','','',?)",
            (njid, naukri_url, '{"status":"manual","reason_code":"apply_yourself","reason":"","submission_attempted":false}'),
        )
    nitem = next(i for i in review_inbox.items() if i["job_id"] == njid)
    assert nitem["reason"] == review_inbox._PLAIN_REASONS["apply_yourself"]
    assert naukri_routes.phone_url("naukri", "needs_review", naukri_url, {"reason_code": "apply_yourself", "submission_attempted": False})

    # 5. STOP before first query reports status='stopped'.
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    stopped_res = indeed_runner.run(profile, limit=3, dry_run=True, scrape=lambda **_: _FakeDF([]), emit=lambda _: None)
    assert stopped_res["status"] == "stopped"

    # 6. Multi-word Country enum matching (e.g. Saudi Arabia / South Africa / UAE).
    assert indeed_runner._country_indeed({"applicant": {"location": {"country": "Saudi Arabia"}}}) == "saudi arabia"
    assert indeed_runner._country_indeed({"applicant": {"location": {"country": "UAE"}}}) == "united arab emirates"

    # 7. indeed-search stays outside browser APPLY_SLOTS and conflicts only with itself.
    assert not core._is_apply_kind("indeed-search")
    assert core._profile_groups("indeed-search", {"dry_run": False}) == {"indeed"}

    # 8. apply_jobs respects cooldown, ignore_cooldown and not_started.
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    autopilot.block_platform("indeed_search", 6, "HTTP 429 rate limited")
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"not_started": True, "reason": "queue paused"})
    assert "cooldown" in server.apply_jobs({"platform": "indeed", "dry_run": True})["error"]
    ns = server.apply_jobs({"platform": "indeed", "dry_run": True, "ignore_cooldown": True})
    assert ns["not_started"] is True and ns["note"] == "queue paused"

    # 9. 429 triggers block stop and main() exits 1 on blocked run with zero saved jobs.
    def rate_limited(**_kw):
        return _FakeDF([], errors={"indeed": "HTTP 429 Too Many Requests"})

    monkeypatch.setenv("JOBHUB_LIMIT", "3")
    monkeypatch.setenv("JOBHUB_DRY_RUN", "1")
    assert indeed_runner.run(profile, limit=3, dry_run=True, scrape=rate_limited, emit=lambda _: None)["status"] == "blocked"
    monkeypatch.setattr(indeed_runner, "run", lambda **_: {"status": "blocked", "saved_direct": 0, "saved_phone": 0})
    assert indeed_runner.main() == 1
    monkeypatch.setattr(indeed_runner, "run", lambda **_: {"status": "ok", "saved_direct": 0, "saved_phone": 1})
    assert indeed_runner.main() == 0

