"""TDD tests for b48-career-api: Career board inside global_search."""
from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import core
import server
import server_tools_schema


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    import globalsearch
    import career_page_finder
    import autopilot
    monkeypatch.setattr(globalsearch, "RESULTS", tmp_path / "data" / "search_results")
    monkeypatch.setattr(career_page_finder, "RESULTS", tmp_path / "data" / "career_page_results")
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "data" / "STOP")
    with core.db():
        pass
    yield tmp_path


# ------------------------------------------------------------------ Cycle 1: schema & server_search
def test_schema_has_career_site_and_career_urls():
    props = server_tools_schema.TOOLS["global_search"][1]["properties"]
    assert "career" in props["sites"]["items"]["enum"]
    cu = props["career_urls"]
    assert cu["type"] == "array"
    assert cu["items"]["type"] == "string"
    assert cu["maxItems"] == 10


def test_server_global_search_forwards_capped_career_urls_only_with_career(monkeypatch):
    seen = []
    monkeypatch.setattr(
        core,
        "spawn",
        lambda kind, argv, cwd, env, dry, opts: seen.append(json.loads(argv[-1])) or {"run_id": "r1"},
    )
    many = [f"https://co{i}.example.com/careers" for i in range(15)]
    server.global_search({"sites": ["career", "linkedin"], "career_urls": ["", "  "] + many})
    assert len(seen[-1]["career_urls"]) == 10
    assert seen[-1]["career_urls"][0] == "https://co0.example.com/careers"

    server.global_search({"sites": ["linkedin"], "career_urls": ["https://co0.example.com/careers"]})
    assert "career_urls" not in seen[-1]


# ------------------------------------------------------------------ Cycle 2: freehire_search worldwide option
def test_freehire_search_omits_countries_when_worldwide():
    import careerops
    from types import SimpleNamespace

    calls = []

    def fake_get(url, params=None, **kwargs):
        calls.append(dict(params or {}))
        return SimpleNamespace(status_code=200, json=lambda: {"data": []})

    careerops.freehire_search("DevOps Engineer", country=None, limit=10, http=fake_get)
    assert "countries" not in calls[-1]
    assert calls[-1]["q"] == "DevOps Engineer"
    assert calls[-1]["source_type"] == "ats"

    careerops.freehire_search("DevOps Engineer", country="", limit=10, http=fake_get)
    assert "countries" not in calls[-1]

    careerops.freehire_search("DevOps Engineer", country="us", limit=10, http=fake_get)
    assert calls[-1]["countries"] == "us"


# ------------------------------------------------------------------ Cycle 3: career_discovery filters & safety
def test_freehire_country_maps_location_to_iso_or_worldwide():
    import career_discovery as cd

    assert cd.freehire_country("Remote") is None
    assert cd.freehire_country("") is None
    assert cd.freehire_country("Worldwide") is None
    assert cd.freehire_country("Global") is None
    assert cd.freehire_country("India") == "in"
    assert cd.freehire_country("Pune") == "in"
    assert cd.freehire_country("Bengaluru, India") == "in"
    assert cd.freehire_country("Berlin, Germany") == "de"
    assert cd.freehire_country("London") == "gb"
    assert cd.freehire_country("United States") == "us"
    assert cd.freehire_country("SomeUnknownCity") is None


def test_role_and_aggregator_filters():
    import career_discovery as cd

    prof = {"search": {"title_include": "devops|cloud", "title_exclude": "intern|manager"}}
    assert cd.title_matches_role(prof, "DevOps Engineer", "DevOps Engineer")
    assert cd.title_matches_role(prof, "DevOps Engineer", "Cloud DevOps Engineer")
    assert not cd.title_matches_role(prof, "DevOps Engineer", "Senior DevOps Engineer")
    assert not cd.title_matches_role(prof, "DevOps Engineer", "Account Executive")
    assert not cd.title_matches_role(prof, "DevOps Engineer", "DevOps Engineer Intern")
    assert cd.title_matches_role(prof, "Platform Engineer", "Platform Engineer")

    for bad in (
        "https://www.linkedin.com/jobs/view/123",
        "https://in.indeed.com/viewjob?jk=abc",
        "https://www.naukri.com/job-listings-devops-123",
        "https://www.glassdoor.co.in/job-listing/foo",
    ):
        assert cd.is_aggregator_url(bad), bad
    for ok in (
        "https://job-boards.greenhouse.io/acme/jobs/12345",
        "https://acme.com/careers/devops-engineer",
    ):
        assert not cd.is_aggregator_url(ok), ok


def test_is_safe_career_job_enforces_build46_checks(monkeypatch):
    import career_discovery as cd
    import career_page_finder as cpf

    def fake_dns(host, port, **kwargs):
        if host in ("private.example.com", "rebind.example.com"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(cpf.socket, "getaddrinfo", fake_dns)

    # Safe: matching ATS posting
    assert cd.is_safe_career_job({
        "url": "https://job-boards.greenhouse.io/acme/jobs/12345",
        "apply_url": "https://job-boards.greenhouse.io/acme/jobs/12345",
        "company": "Acme",
    })
    # Safe: company's own domain
    assert cd.is_safe_career_job({
        "url": "https://acme.com/careers/devops-engineer",
        "apply_url": "https://acme.com/careers/devops-engineer",
        "company": "Acme",
        "company_site": "acme.com",
    })
    # Unsafe: private DNS / loopback / metadata
    assert not cd.is_safe_career_job({
        "url": "http://127.0.0.1/careers/devops",
        "company": "Acme",
    })
    assert not cd.is_safe_career_job({
        "url": "https://private.example.com/careers/devops",
        "company": "Private",
    })
    # Unsafe: random third-party host not matching company or known ATS
    assert not cd.is_safe_career_job({
        "url": "https://random-phish.example.com/apply/999",
        "company": "Acme",
    })
    # Unsafe: ATS tenant does not match company
    assert not cd.is_safe_career_job({
        "url": "https://job-boards.greenhouse.io/otherco/jobs/12345",
        "company": "Acme",
    })
    # Unsafe: aggregator
    assert not cd.is_safe_career_job({
        "url": "https://www.linkedin.com/jobs/view/12345",
        "company": "Acme",
    })


# ------------------------------------------------------------------ Cycle 4: discovery order, caps, STOP, dedupe
def _stub_public_dns(monkeypatch):
    import career_page_finder as cpf
    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )


WRAPPER = "https://freehire.me/api/v1/go/devops-engineer-acme-example?src=web"
POSTING = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/DevOps-Engineer_R-12345"
FREEHIRE_JOB = {"company": "Acme", "title": "DevOps Engineer", "location": "Pune, India",
                "external_id": "12345", "url": "", "apply_url": WRAPPER}


@pytest.fixture
def freehire(monkeypatch):
    import career_discovery as cd
    from types import SimpleNamespace

    _stub_public_dns(monkeypatch)
    profile = {"search": {"keywords": ["DevOps Engineer"], "locations": ["Pune"],
                          "title_include": "devops", "title_exclude": "intern"}}
    response = SimpleNamespace(status_code=302, headers={"Location": POSTING}, calls=[])

    def head(url, **kw):
        assert url == WRAPPER and kw["allow_redirects"] is False and kw["timeout"] <= 5
        response.calls.append(url)
        return response

    monkeypatch.setattr(cd.requests, "head", head)

    def record(state=None):
        return cd._record_job(profile, profile, "DevOps Engineer", FREEHIRE_JOB, "career-freehire", state or cd.new_state())

    return profile, response, record


def test_freehire_discovery_rescores_only_untouched_system_skips(freehire):
    import career_discovery as cd
    import selected_apply

    _, response, record = freehire
    response.status_code = 403
    assert not record()["auto_eligible"]
    with core.db() as db:
        original = db.execute("SELECT * FROM jobs").fetchone()
    assert original["status"] == "skip" and original["url"] == WRAPPER
    response.status_code = 302
    state = cd.new_state()
    assert record(state)["saved"]
    assert record(state) is None and len(response.calls) == 2
    with core.db() as db:
        rows = list(db.execute("SELECT * FROM jobs"))
    assert len(rows) == 1 and rows[0]["id"] == original["id"]
    assert rows[0]["status"] == "new" and rows[0]["reason"] == ""
    assert rows[0]["url"] == rows[0]["apply_url"] == POSTING
    assert selected_apply.route(dict(rows[0]))["target_url"] == POSTING
    assert record()["url"] == POSTING and len(response.calls) == 2


@pytest.mark.parametrize("history", ["owner_skip", "attempt", "task", "legacy", "already_applied"])
def test_freehire_never_reopens_user_decisions_or_attempts(freehire, history):
    _, response, record = freehire
    response.status_code = 403
    record()
    with core.db() as db:
        if history == "attempt":
            db.execute("INSERT INTO form_attempts(job_id,status) SELECT id,'unconfirmed' FROM jobs")
        elif history == "task":
            db.execute("""INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,
                          previous_status,created_at,updated_at)
                          SELECT 'batch',id,'career',url,0,'needs_review','new','','' FROM jobs""")
        elif history == "legacy":
            db.execute("INSERT INTO applications(url,status) VALUES(?, 'applied')", (POSTING,))
        elif history == "owner_skip":
            db.execute("UPDATE jobs SET reason='skipped by user'")
        else:
            db.execute("UPDATE jobs SET status='applied'")
    response.status_code = 302
    assert not record()["saved"]
    with core.db() as db:
        assert [row["url"] for row in db.execute("SELECT url FROM jobs")] == [WRAPPER]


@pytest.mark.parametrize("target", [
    "https://127.0.0.1/jobs/123", "https://user@jobs.acme.com/123", "https://freehire.me/api/v1/go/second",
    "https://jobs.lever.co/other/12345", "https://acme.com/careers", "http://acme.com/jobs/123",
])
def test_freehire_does_not_follow_or_queue_unverified_destinations(freehire, target):
    _, response, record = freehire
    response.headers["Location"] = target
    assert not record()["auto_eligible"]
    assert response.calls == [WRAPPER]
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs").fetchone()["status"] == "skip"


def test_autopilot_accepts_empty_freehire_url_with_verified_apply_link(freehire, monkeypatch):
    import careerops

    profile, response, _ = freehire
    monkeypatch.setattr(careerops, "freehire_search", lambda *args, **kw: [FREEHIRE_JOB])
    assert careerops.freehire_run(profile)["saved"] == 1
    assert response.calls == [WRAPPER]
    with core.db() as db:
        assert db.execute("SELECT apply_url FROM jobs").fetchone()["apply_url"] == POSTING


def test_auto_apply_explains_skipped_search_results(freehire, monkeypatch):
    import autopilot
    import globalsearch

    profile, response, record = freehire
    response.status_code = 403
    record()
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "score_new", lambda *_: {})
    monkeypatch.setattr(server, "apply_to_jobs", lambda *_, **k: pytest.fail("no eligible jobs"))
    monkeypatch.setenv("JOBHUB_RUN_ID", "skipped-search")
    monkeypatch.setattr(globalsearch, "collect", lambda *args, **kwargs: [WRAPPER])
    result = globalsearch.run({"auto_apply": True}, search=lambda _: {})
    assert result["good"] == 0 and result["found"] == 1
    saved = json.loads((globalsearch.RESULTS / "skipped-search.json").read_text())
    assert saved["auto_apply"]["reason_code"] == "no_eligible_matches"
    assert "skipped" in saved["auto_apply"]["note"] and "run_id" not in saved["auto_apply"]
    assert "auto_apply" not in globalsearch.run({}, search=lambda _: {})


def test_discover_order_caps_freehire_apply_url_and_no_status_overwrite(monkeypatch):
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops
    import autopilot

    _stub_public_dns(monkeypatch)
    events = []
    logs = []
    prof = {"search": {"keywords": ["DevOps Engineer"], "locations": ["Pune"], "title_include": "devops", "title_exclude": "intern"}}

    # Pre-existing job must NEVER have its status changed
    assert autopilot.save_job({
        "source": "career",
        "url": "https://job-boards.greenhouse.io/acme/jobs/11111",
        "apply_url": "https://job-boards.greenhouse.io/acme/jobs/11111",
        "title": "DevOps Engineer",
        "company": "Acme",
        "location": "Pune, India",
    })
    with core.db() as db:
        db.execute("UPDATE jobs SET status='applied' WHERE url=?", ("https://job-boards.greenhouse.io/acme/jobs/11111",))

    def fake_freehire(query, country=None, limit=25, http=None):
        events.append(("freehire", query, country, limit))
        return [
            # url="" with real apply_url (matches live API response shape)
            {"title": "DevOps Engineer", "company": "Acme", "location": "Pune, India",
             "url": "", "apply_url": "https://job-boards.greenhouse.io/acme/jobs/11111", "external_id": "1"},
            # new safe ATS job
            {"title": "DevOps Engineer", "company": "Beta", "location": "Pune, India",
             "url": "", "apply_url": "https://jobs.lever.co/beta/22222?utm_source=freehire.me", "external_id": "2"},
            # aggregator must be skipped
            {"title": "DevOps Engineer", "company": "Gamma", "location": "Pune, India",
             "url": "https://www.linkedin.com/jobs/view/33333", "apply_url": "https://www.linkedin.com/jobs/view/33333"},
            # wrong location must be skipped by autopilot.location_mismatch
            {"title": "DevOps Engineer", "company": "Delta", "location": "Berlin, Germany",
             "url": "https://jobs.lever.co/delta/44444"},
            # wrong role must be skipped
            {"title": "Sales Executive", "company": "Epsilon", "location": "Pune, India",
             "url": "https://jobs.lever.co/epsilon/55555"},
        ]

    def fake_post(path, body, timeout=90):
        events.append(("firecrawl", path, body.get("query")))
        assert path == "/search"
        return {"data": {"web": [
            {"url": "https://www.naukri.com/devops-jobs"},
            {"url": "https://job-boards.greenhouse.io/webco"},
        ]}}

    def fake_read_ats(provider, info, max_pages=3, max_jobs=50):
        events.append(("read_ats", provider, info.get("slug")))
        if info.get("slug") == "webco":
            return [{"title": "DevOps Engineer", "company": "Webco", "location": "Pune, India",
                     "url": "https://job-boards.greenhouse.io/webco/jobs/66666", "source": "career"}], ""
        if info.get("slug") == "userco":
            return [{"title": "DevOps Engineer", "company": "Userco", "location": "Pune, India",
                     "url": "https://job-boards.greenhouse.io/userco/jobs/77777", "source": "career"}], ""
        return [], ""

    monkeypatch.setattr(careerops, "freehire_search", fake_freehire)
    monkeypatch.setattr(career_scan, "_post", fake_post)
    monkeypatch.setattr(cpf, "read_ats_board", fake_read_ats)

    state = cd.new_state()
    res = cd.discover(
        prof,
        "DevOps Engineer",
        "Pune",
        career_urls=["https://job-boards.greenhouse.io/userco"],
        state=state,
        log=logs.append,
    )
    # Order: freehire -> firecrawl search -> read webco -> read career_urls (userco)
    assert events[0][:3] == ("freehire", "DevOps Engineer", "in")
    assert any(e[0] == "firecrawl" for e in events)
    assert events.index(("read_ats", "greenhouse", "webco")) < events.index(("read_ats", "greenhouse", "userco"))
    # Caps are logged
    assert any("cap" in line.lower() for line in logs)
    # Outcome shape
    assert res["provider_outcomes"][0]["site"] == "career"
    assert res["provider_outcomes"][0]["status"] == "ok"
    urls = {j["url"] for j in res["jobs"]}
    assert "https://jobs.lever.co/beta/22222" in urls
    assert "https://job-boards.greenhouse.io/webco/jobs/66666" in urls
    assert "https://job-boards.greenhouse.io/userco/jobs/77777" in urls
    assert not any("linkedin.com" in u for u in urls)
    assert not any("delta" in u for u in urls)
    assert not any("epsilon" in u for u in urls)
    # Existing job status untouched
    with core.db() as db:
        row = db.execute("SELECT status FROM jobs WHERE url=?", ("https://job-boards.greenhouse.io/acme/jobs/11111",)).fetchone()
        assert row["status"] == "applied"
    # Second pair must NOT re-read career_urls
    events.clear()
    cd.discover(
        prof,
        "Cloud Engineer",
        "Pune",
        career_urls=["https://job-boards.greenhouse.io/userco"],
        state=state,
        log=logs.append,
    )
    assert not any(e == ("read_ats", "greenhouse", "userco") for e in events)


def test_discover_firecrawl_failure_degrades_and_stop_halts(monkeypatch):
    import career_discovery as cd
    import career_scan
    import careerops
    import autopilot

    _stub_public_dns(monkeypatch)
    prof = {"search": {"keywords": ["DevOps Engineer"], "locations": ["Remote"], "title_include": "devops", "title_exclude": "intern"}}
    monkeypatch.setattr(careerops, "freehire_search", lambda q, country=None, limit=25, http=None: [
        {"title": "DevOps Engineer", "company": "Acme", "location": "Remote", "apply_url": "https://jobs.lever.co/acme/1"}
    ])
    monkeypatch.setattr(career_scan, "_post", lambda path, body, timeout=90: (_ for _ in ()).throw(career_scan.ScannerUnavailable("Firecrawl out of credits")))
    res = cd.discover(prof, "DevOps Engineer", "Remote", state=cd.new_state(), log=lambda *a: None)
    assert res["provider_outcomes"][0]["site"] == "career"
    assert res["provider_outcomes"][0]["status"] == "partial"
    assert "credits" in res["provider_outcomes"][0]["error"].lower()
    assert len(res["jobs"]) == 1

    # STOP halts immediately
    autopilot.STOP_FILE.write_text("now")
    res_stop = cd.discover(prof, "DevOps Engineer", "Remote", state=cd.new_state(), log=lambda *a: None)
    assert res_stop["jobs"] == []
    assert res_stop["provider_outcomes"][0]["site"] == "career"


def test_discover_respects_firecrawl_query_and_board_caps(monkeypatch):
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops

    _stub_public_dns(monkeypatch)
    fc_calls = []
    board_calls = []
    prof = {"search": {"keywords": ["DevOps Engineer"], "locations": ["Remote"], "title_include": "devops", "title_exclude": "intern"}}
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])
    monkeypatch.setattr(career_scan, "_post", lambda path, body, timeout=90: (fc_calls.append(body["query"]), {
        "data": {"web": [{"url": f"https://job-boards.greenhouse.io/co{i}"} for i in range(20)]}
    })[1])
    monkeypatch.setattr(cpf, "read_ats_board", lambda p, info, max_pages=3, max_jobs=50: (board_calls.append(info["slug"]), ([], ""))[1])

    state = cd.new_state()
    for role in ("DevOps Engineer", "Cloud Engineer", "SRE", "Platform Engineer"):
        cd.discover(prof, role, "Remote", state=state, log=lambda *a: None)
    assert len(fc_calls) <= cd.MAX_FIRECRAWL_QUERIES_PER_RUN
    assert len(board_calls) <= cd.MAX_BOARDS_PER_RUN


# ------------------------------------------------------------------ Cycle 5: globalsearch integration & auto-apply safety
def test_globalsearch_career_only_never_calls_jobspy_and_keeps_shape(monkeypatch):
    import career_discovery as cd
    import globalsearch
    import autopilot

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["DevOps Engineer"], "locations": ["Remote"], "title_include": "devops", "title_exclude": "intern"},
        "autopilot": {"min_score": 40},
        "safety": {"dry_run_default": True},
    })

    def fail_jobspy(args):
        raise AssertionError(f"jobspy must never be called for career-only search, got {args}")

    def fake_discover(profile, role, location, career_urls=None, state=None, log=print):
        autopilot.save_job({
            "source": "career-freehire",
            "url": "https://jobs.lever.co/acme/999",
            "apply_url": "https://jobs.lever.co/acme/999",
            "title": "DevOps Engineer",
            "company": "Acme",
            "location": "Remote",
            "description": "AWS Kubernetes Terraform Docker Linux CI/CD",
        })
        return {
            "jobs": [{"url": "https://jobs.lever.co/acme/999", "source": "career-freehire"}],
            "provider_outcomes": [{"site": "career", "query": role, "location": location, "count": 1, "status": "ok", "warnings": []}],
            "unsafe_urls": set(),
        }

    monkeypatch.setattr(cd, "discover", fake_discover)
    def fake_score(p, c):
        with core.db() as db:
            db.execute("UPDATE jobs SET score=80, status='scored' WHERE status='new'")
        return {"scored": 1}
    monkeypatch.setattr(autopilot, "score_new", fake_score)
    monkeypatch.setenv("JOBHUB_RUN_ID", "gs-career-only")

    summary = globalsearch.run({"query": "DevOps Engineer", "location": "Remote", "sites": ["career"]}, search=fail_jobspy, log=lambda *a: None)
    assert summary["search_status"] == "ok"
    assert summary["found"] == 1
    assert summary["provider_outcomes"][0]["site"] == "career"

    sr = server.search_results({"run_id": "gs-career-only"})
    job = sr["jobs"][0]
    assert job["source"].startswith("career")
    for field in ("url", "apply_url", "title", "company", "location", "score", "status"):
        assert field in job


def test_globalsearch_mixed_never_passes_career_to_jobspy_and_guards_auto_apply(monkeypatch):
    import career_discovery as cd
    import globalsearch
    import autopilot

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["DevOps Engineer"], "locations": ["Remote"], "title_include": "devops", "title_exclude": "intern"},
        "autopilot": {"min_score": 40},
        "safety": {"dry_run_default": True},
    })
    jobspy_sites_seen = []
    applied_calls = []

    def fake_jobspy(args):
        jobspy_sites_seen.append(list(args["sites"]))
        assert "career" not in args["sites"]
        autopilot.save_job({
            "source": "jobspy-linkedin",
            "url": "https://www.linkedin.com/jobs/view/100",
            "apply_url": "",
            "title": "DevOps Engineer",
            "company": "LiCo",
            "location": "Remote",
        })
        return {
            "jobs": [{"site": "linkedin", "url": "https://www.linkedin.com/jobs/view/100"}],
            "provider_outcomes": [{"site": "linkedin", "query": args["query"], "location": args["location"], "count": 1, "status": "ok", "warnings": []}],
        }

    def fake_discover(profile, role, location, career_urls=None, state=None, log=print):
        # One safe career job + one unsafe career job (random 3rd-party host)
        for url, comp in (
            ("https://jobs.lever.co/safeco/200", "Safeco"),
            ("https://random-phish.example.com/apply/300", "VictimCo"),
        ):
            autopilot.save_job({
                "source": "career-freehire",
                "url": url,
                "apply_url": url,
                "title": "DevOps Engineer",
                "company": comp,
                "location": "Remote",
            })
        return {
            "jobs": [
                {"url": "https://jobs.lever.co/safeco/200", "source": "career-freehire"},
                {"url": "https://random-phish.example.com/apply/300", "source": "career-freehire"},
            ],
            "provider_outcomes": [{"site": "career", "query": role, "location": location, "count": 2, "status": "ok", "warnings": []}],
            "unsafe_urls": {"https://random-phish.example.com/apply/300"},
        }

    def fake_score(p, c):
        with core.db() as db:
            db.execute("UPDATE jobs SET score=85, status='scored' WHERE status='new'")
        return {"scored": 3}

    monkeypatch.setattr(cd, "discover", fake_discover)
    monkeypatch.setattr(autopilot, "score_new", fake_score)
    monkeypatch.setattr(server, "apply_to_jobs", lambda a, **k: applied_calls.append(a) or {"run_id": "apply-1", "note": "dry"})
    monkeypatch.setenv("JOBHUB_RUN_ID", "gs-mixed-auto")

    summary = globalsearch.run(
        {"query": "DevOps Engineer", "location": "Remote", "sites": ["linkedin", "career"], "auto_apply": True, "dry_run": True},
        search=fake_jobspy,
        log=lambda *a: None,
    )
    assert jobspy_sites_seen == [["linkedin"]]
    assert summary["found"] == 3
    assert {o["site"] for o in summary["provider_outcomes"]} == {"linkedin", "career"}
    assert len(applied_calls) == 1
    assert applied_calls[0]["dry_run"] is True
    with core.db() as db:
        applied_urls = {
            r["url"]
            for r in db.execute(
                f"SELECT url FROM jobs WHERE id IN ({','.join('?' * len(applied_calls[0]['job_ids']))})",
                applied_calls[0]["job_ids"],
            )
        }
    assert "https://jobs.lever.co/safeco/200" in applied_urls
    assert "https://www.linkedin.com/jobs/view/100" in applied_urls
    assert "https://random-phish.example.com/apply/300" not in applied_urls


def test_is_safe_career_job_rejects_lookalike_prefix_host(monkeypatch):
    import career_discovery as cd
    _stub_public_dns(monkeypatch)
    assert not cd.is_safe_career_job({
        "url": "https://acmeevil.example.com/careers/devops",
        "company": "Acme",
    })


def test_globalsearch_auto_apply_uses_db_company_site_without_changing_shape(monkeypatch):
    import career_discovery as cd
    import globalsearch
    import autopilot

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["DevOps Engineer"], "locations": ["Remote"], "title_include": "devops", "title_exclude": "intern"},
        "autopilot": {"min_score": 40},
        "safety": {"dry_run_default": True},
    })
    applied = []

    def fake_discover(profile, role, location, career_urls=None, state=None, log=print):
        autopilot.save_job({
            "source": "career",
            "url": "https://mybrand.io/careers/devops-1",
            "apply_url": "https://mybrand.io/careers/devops-1",
            "title": "DevOps Engineer",
            "company": "Parent Holdings LLC",
            "location": "Remote",
            "company_site": "mybrand.io",
        })
        return {
            "jobs": [{"url": "https://mybrand.io/careers/devops-1", "source": "career"}],
            "provider_outcomes": [{"site": "career", "query": role, "location": location, "count": 1, "status": "ok", "warnings": []}],
            "unsafe_urls": set(),
        }

    def fake_score(p, c):
        with core.db() as db:
            db.execute("UPDATE jobs SET score=90, status='scored' WHERE status='new'")
        return {"scored": 1}

    monkeypatch.setattr(cd, "discover", fake_discover)
    monkeypatch.setattr(autopilot, "score_new", fake_score)
    monkeypatch.setattr(server, "apply_to_jobs", lambda a, **k: applied.append(a) or {"run_id": "apply-2", "note": "dry"})
    monkeypatch.setenv("JOBHUB_RUN_ID", "gs-company-site")

    globalsearch.run(
        {"query": "DevOps Engineer", "location": "Remote", "sites": ["career"], "auto_apply": True, "dry_run": True},
        search=lambda *a: (_ for _ in ()).throw(AssertionError("no jobspy")),
        log=lambda *a: None,
    )
    assert len(applied) == 1
    sr = server.search_results({"run_id": "gs-company-site"})
    assert "company_site" not in sr["jobs"][0]
