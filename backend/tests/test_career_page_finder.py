"""TDD tests for career_page_finder (b46-career): SSRF safety, ATS boards, pagination, bot-check,
profile matching, DB dedupe, tool registration, and apply guard reuse.
"""
from __future__ import annotations

import json
import socket
import pytest

import core


# ------------------------------------------------------------------ Cycle 1: SSRF safety & URL normalization
def test_normalize_targets_accepts_urls_and_domains_and_dedupes():
    import career_page_finder as cpf

    targets = cpf.parse_targets("acme.com, https://jobs.lever.co/stripe\nhttps://jobs.lever.co/stripe\n  \nboards.greenhouse.io/vercel")
    assert targets == [
        "https://acme.com",
        "https://jobs.lever.co/stripe",
        "https://boards.greenhouse.io/vercel",
    ]


@pytest.mark.parametrize("bad_url", [
    "http://localhost/careers",
    "http://localhost:8080/careers",
    "http://sub.localhost/jobs",
    "http://127.0.0.1/careers",
    "http://127.0.0.5:9000/jobs",
    "http://[::1]/jobs",
    "http://[::ffff:127.0.0.1]/jobs",
    "http://10.0.0.1/jobs",
    "http://172.16.0.10/jobs",
    "http://192.168.1.5/jobs",
    "http://169.254.169.254/latest/meta-data/",
    "http://metadata.google.internal/computeMetadata/v1/",
    "http://internal.local/careers",
    "http://service.internal/careers",
    "http://0.0.0.0/jobs",
    "https://user:pass@acme.com/careers",
    "file:///etc/passwd",
    "ftp://acme.com/jobs",
    "javascript:alert(1)",
])
def test_validate_public_url_refuses_unsafe_addresses(monkeypatch, bad_url):
    import career_page_finder as cpf

    def fake_dns(host, port, **kwargs):
        raise AssertionError(f"DNS must not be called for obviously unsafe target {host!r}")

    monkeypatch.setattr(cpf.socket, "getaddrinfo", fake_dns)
    ip, err = cpf.validate_public_url(bad_url)
    assert ip is None
    assert err, f"Expected a plain refusal reason for {bad_url}"


def test_validate_public_url_refuses_private_and_mixed_dns(monkeypatch):
    import career_page_finder as cpf

    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port)),
        ],
    )
    ip, err = cpf.validate_public_url("https://rebind.example.com/careers")
    assert ip is None
    assert "private" in err.lower() or "non-public" in err.lower() or "refused" in err.lower()


def test_safe_fetch_page_refuses_redirect_to_private_or_metadata(monkeypatch):
    import career_page_finder as cpf
    import career_scan

    class FakeResp:
        def __init__(self, status, headers=None, body=b""):
            self.status_code = status
            self.headers = headers or {}
            self._body = body
            self.encoding = "utf-8"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def iter_content(self, chunk_size=65536):
            yield self._body

    calls = []

    def fake_dns(host, port, **kwargs):
        if host == "metadata.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]
        if host == "acme.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        raise AssertionError(f"unexpected DNS lookup: {host}")

    def fake_get(session, url, **kwargs):
        assert kwargs.get("allow_redirects") is False
        assert not session.trust_env
        calls.append(url)
        return FakeResp(302, headers={"Location": "http://metadata.example.com/latest/meta-data/"})

    monkeypatch.setattr(cpf.socket, "getaddrinfo", fake_dns)
    monkeypatch.setattr(career_scan.socket, "getaddrinfo", fake_dns)
    monkeypatch.setattr(career_scan._DirectSession, "get", fake_get)

    ok, final_url, html, links, status, err = cpf.safe_fetch_page("https://acme.example.com/careers")
    assert not ok
    assert calls == ["https://acme.example.com/careers"]
    assert err and ("refused" in err.lower() or "private" in err.lower() or "metadata" in err.lower() or "redirect" in err.lower())


# ------------------------------------------------------------------ Cycle 2: ATS board detection & reading
def test_detect_ats_board_parses_supported_providers():
    import career_page_finder as cpf

    assert cpf.detect_ats_board("https://boards.greenhouse.io/acme") == ("greenhouse", {"slug": "acme", "eu": False})
    assert cpf.detect_ats_board("https://job-boards.eu.greenhouse.io/acme-eu") == ("greenhouse", {"slug": "acme-eu", "eu": True})
    assert cpf.detect_ats_board("https://jobs.lever.co/stripe") == ("lever", {"slug": "stripe", "eu": False})
    assert cpf.detect_ats_board("https://jobs.eu.lever.co/nord") == ("lever", {"slug": "nord", "eu": True})
    assert cpf.detect_ats_board("https://jobs.ashbyhq.com/linear") == ("ashby", {"slug": "linear"})
    assert cpf.detect_ats_board("https://acme.wd5.myworkdayjobs.com/en-US/Careers") == (
        "workday",
        {"host": "acme.wd5.myworkdayjobs.com", "tenant": "acme", "site": "Careers", "recruiting": False},
    )
    assert cpf.detect_ats_board("https://wd1.myworkdaysite.com/en-US/recruiting/acme/External") == (
        "workday",
        {"host": "wd1.myworkdaysite.com", "tenant": "acme", "site": "External", "recruiting": True},
    )
    assert cpf.detect_ats_board("https://careers.smartrecruiters.com/AcmeCorp") == ("smartrecruiters", {"slug": "AcmeCorp"})
    assert cpf.detect_ats_board("https://apply.workable.com/acme/") == ("workable", {"slug": "acme"})
    assert cpf.detect_ats_board("https://acme.com/careers") is None


def test_read_ats_board_greenhouse_lever_ashby(monkeypatch):
    import career_page_finder as cpf

    def fake_json(url, method="GET", json_body=None, timeout=20):
        if "boards-api.greenhouse.io" in url:
            return True, {"jobs": [
                {"id": 1, "title": "DevOps Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                 "location": {"name": "Pune, India"}, "content": "<p>Kubernetes AWS</p>"},
                {"id": 2, "title": "Sales Rep", "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
                 "location": {"name": "Mumbai"}, "content": "CRM"},
            ]}, 200, ""
        if "api.lever.co" in url:
            return True, [
                {"id": "lv-1", "text": "SRE", "hostedUrl": "https://jobs.lever.co/stripe/lv-1",
                 "categories": {"location": "Remote"}, "descriptionPlain": "Linux Terraform"},
            ], 200, ""
        if "api.ashbyhq.com" in url:
            return True, {"jobs": [
                {"id": "ab-1", "title": "Cloud Engineer", "jobUrl": "https://jobs.ashbyhq.com/linear/ab-1",
                 "location": "Bengaluru", "descriptionPlain": "GCP Docker"},
            ]}, 200, ""
        return False, None, 404, "HTTP 404"

    monkeypatch.setattr(cpf, "safe_fetch_json", fake_json)
    gh, err = cpf.read_ats_board("greenhouse", {"slug": "acme", "eu": False})
    assert err == "" and len(gh) == 2 and gh[0]["title"] == "DevOps Engineer" and gh[0]["location"] == "Pune, India"
    lv, err = cpf.read_ats_board("lever", {"slug": "stripe", "eu": False})
    assert err == "" and len(lv) == 1 and lv[0]["url"] == "https://jobs.lever.co/stripe/lv-1"
    ab, err = cpf.read_ats_board("ashby", {"slug": "linear"})
    assert err == "" and len(ab) == 1 and ab[0]["title"] == "Cloud Engineer"


def test_read_ats_board_workday_follows_pagination_with_cap(monkeypatch):
    import career_page_finder as cpf

    offsets = []

    def fake_json(url, method="GET", json_body=None, timeout=20):
        assert method == "POST"
        offset = int((json_body or {}).get("offset", 0))
        offsets.append(offset)
        return True, {
            "total": 200,
            "jobPostings": [
                {"title": f"Role {offset + i}", "externalPath": f"/job/City/Role_{offset + i}_R{offset + i}",
                 "locationsText": "Pune", "postedOn": "Posted Today"}
                for i in range(20)
            ],
        }, 200, ""

    monkeypatch.setattr(cpf, "safe_fetch_json", fake_json)
    jobs, err = cpf.read_ats_board(
        "workday",
        {"host": "acme.wd5.myworkdayjobs.com", "tenant": "acme", "site": "Careers", "recruiting": False},
        max_pages=2,
        max_jobs=100,
    )
    assert err == ""
    assert offsets == [0, 20]
    assert len(jobs) == 40
    assert jobs[0]["url"] == "https://acme.wd5.myworkdayjobs.com/Careers/job/City/Role_0_R0"


# ------------------------------------------------------------------ Cycle 3: Bot checks & HTML pagination
@pytest.mark.parametrize("status, html, expected_word", [
    (403, "<html><body>Access denied</body></html>", "blocked"),
    (429, "<html><body>Too many requests</body></html>", "rate limit"),
    (200, "<html><title>Just a moment...</title><div id='cf-challenge-running'>Checking your browser</div></html>", "bot check"),
    (200, "<html><body><div class='g-recaptcha'></div><p>Verify you are human</p></body></html>", "captcha"),
    (200, "<html><body><form action='/login'><input type='password' name='pw'><button>Sign in</button></form></body></html>", "sign-in"),
])
def test_detect_page_blocker_reports_plain_reason_without_bypass(status, html, expected_word):
    import career_page_finder as cpf

    reason = cpf.detect_page_blocker(status, html)
    assert expected_word in reason.lower(), f"Expected {expected_word!r} in {reason!r}"


def test_generic_career_page_follows_same_site_pagination_with_cap(monkeypatch):
    import career_page_finder as cpf
    import career_scan

    pages = {
        "https://acme.example.com/careers": (
            '<html><script type="application/ld+json">'
            '{"@type":"JobPosting","title":"DevOps Engineer","url":"/jobs/1","jobLocation":{"address":{"addressLocality":"Pune"}}}'
            '</script><a rel="next" href="/careers?page=2">Next</a>'
            '<a href="https://other.example.com/careers?page=2">External Next</a></html>'
        ),
        "https://acme.example.com/careers?page=2": (
            '<html><script type="application/ld+json">'
            '{"@type":"JobPosting","title":"Site Reliability Engineer","url":"/jobs/2","jobLocation":{"address":{"addressLocality":"Remote"}}}'
            '</script><a href="/careers?page=3">Next</a></html>'
        ),
        "https://acme.example.com/careers?page=3": (
            '<html><script type="application/ld+json">'
            '{"@type":"JobPosting","title":"Platform Engineer","url":"/jobs/3","jobLocation":{"address":{"addressLocality":"Pune"}}}'
            '</script></html>'
        ),
    }
    visited = []

    def fake_fetch(url, timeout=25):
        visited.append(url)
        html = pages.get(url)
        if not html:
            return False, url, "", [], 404, "HTTP 404"
        parser = career_scan._CareerHTMLParser(url)
        parser.feed(html)
        parser.close()
        return True, url, html, list(dict.fromkeys(parser.links)), 200, ""

    monkeypatch.setattr(cpf, "safe_fetch_page", fake_fetch)
    jobs, pages_read, err = cpf.read_career_page("https://acme.example.com/careers", max_pages=2, max_jobs=50)
    assert err == ""
    assert visited == ["https://acme.example.com/careers", "https://acme.example.com/careers?page=2"]
    assert pages_read == 2
    assert [j["title"] for j in jobs] == ["DevOps Engineer", "Site Reliability Engineer"]


def test_generic_career_page_reuses_firecrawl_fallback_when_no_jsonld(monkeypatch):
    import career_page_finder as cpf
    import career_scan

    monkeypatch.setattr(
        cpf,
        "safe_fetch_page",
        lambda url, timeout=25: (True, url, "<html><body><div id='app'>Loading jobs</div></body></html>", [], 200, ""),
    )
    called = []

    def fake_extract(url, fallback_events=None):
        called.append(url)
        if fallback_events is not None:
            fallback_events.append({"from": "firecrawl", "reason": "credits exhausted"})
        return [{"title": "Kubernetes Engineer", "location": "Pune", "url": "/careers/k8s-1", "description": "Docker AWS"}]

    monkeypatch.setattr(career_scan, "extract_jobs", fake_extract)
    jobs, pages_read, err = cpf.read_career_page("https://acme.example.com/careers", max_pages=2, max_jobs=50)
    assert err == ""
    assert called == ["https://acme.example.com/careers"]
    assert len(jobs) == 1 and jobs[0]["url"] == "https://acme.example.com/careers/k8s-1"


# ------------------------------------------------------------------ Cycle 4: Profile match, role/location override & DB dedupe
def test_scan_pages_shows_all_jobs_scores_overrides_and_saves_without_dupes(monkeypatch):
    import autopilot
    import career_page_finder as cpf

    profile = {
        "applicant": {"name": "Test User", "experience_years": 3, "resume_path": ""},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune"],
            "title_include": "devops|sre|cloud",
            "title_exclude": "senior|lead|manager",
            "skills": ["kubernetes", "docker", "aws", "terraform"],
        },
        "autopilot": {"min_score": 40, "company_blocklist": []},
        "safety": {"dry_run_default": True},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(cpf.composer, "resume_text", lambda path: "DevOps Engineer experienced with Kubernetes, Docker, AWS, Terraform")
    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        if host == "boards.greenhouse.io"
        else (_ for _ in ()).throw(OSError(f"unexpected host {host}")),
    )
    monkeypatch.setattr(
        cpf,
        "read_ats_board",
        lambda provider, info, max_pages=5, max_jobs=150: (
            [
                {
                    "title": "DevOps Engineer",
                    "company": "Acme",
                    "location": "Pune, India",
                    "url": "https://boards.greenhouse.io/acme/jobs/101",
                    "description": "Looking for Kubernetes, Docker, AWS and Terraform experience.",
                    "ext_id": "101",
                },
                {
                    "title": "Account Executive",
                    "company": "Acme",
                    "location": "Mumbai, India",
                    "url": "https://boards.greenhouse.io/acme/jobs/102",
                    "description": "Enterprise SaaS sales.",
                    "ext_id": "102",
                },
            ],
            "",
        ),
    )

    out1 = cpf.scan_pages({"urls": ["https://boards.greenhouse.io/acme", "http://169.254.169.254/latest"]})
    assert len(out1["jobs"]) == 2
    by_title = {j["title"]: j for j in out1["jobs"]}
    assert by_title["DevOps Engineer"]["matches_profile"] is True
    assert by_title["DevOps Engineer"]["score"] >= 40
    assert by_title["DevOps Engineer"]["id"] > 0
    assert by_title["Account Executive"]["matches_profile"] is False
    assert by_title["Account Executive"]["match_reason"]
    assert by_title["Account Executive"]["id"] > 0

    # Refused metadata URL reported plainly
    bad_page = next(p for p in out1["pages"] if "169.254.169.254" in p["target"])
    assert bad_page["status"] == "error"
    assert "refused" in bad_page["error"].lower()

    # Re-scanning saves zero duplicates and keeps existing applied status untouched
    autopilot.set_job(by_title["DevOps Engineer"]["id"], status="applied")
    out2 = cpf.scan_pages({"urls": ["https://boards.greenhouse.io/acme"]})
    with core.db() as db:
        count = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        st = db.execute("SELECT status FROM jobs WHERE id=?", (by_title["DevOps Engineer"]["id"],)).fetchone()[0]
    assert count == 2
    assert st == "applied"
    assert out2["saved_new"] == 0

    # Explicit role + location override changes match evaluation
    out3 = cpf.scan_pages({
        "urls": ["https://boards.greenhouse.io/acme"],
        "role": "Account Executive",
        "location": "Mumbai",
    })
    by_title3 = {j["title"]: j for j in out3["jobs"]}
    assert by_title3["Account Executive"]["matches_profile"] is True


# ------------------------------------------------------------------ Cycle 5: Tool registration & apply guards
def test_career_page_tools_registered_and_results_decorate_status(monkeypatch):
    import server
    import career_page_finder as cpf

    assert "career_page_scan" in server.HANDLERS
    assert "career_page_results" in server.HANDLERS
    names = {t["name"] for t in server.tool_list()}
    assert {"career_page_scan", "career_page_results"}.issubset(names)
    json.dumps(server.tool_list())

    # Empty targets returns error cleanly
    res = server.career_page_scan({"urls": []})
    assert "error" in res

    # Save a result file and verify career_page_results enriches live status
    import autopilot
    autopilot.save_job({
        "source": "career",
        "url": "https://boards.greenhouse.io/acme/jobs/777",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/777",
        "title": "DevOps Engineer",
        "company": "Acme",
        "location": "Pune",
        "apply_type": "external",
    })
    jid = autopilot._job_id("https://boards.greenhouse.io/acme/jobs/777")
    autopilot.set_job(jid, status="applied")
    cpf.RESULTS.mkdir(parents=True, exist_ok=True)
    (cpf.RESULTS / "cp-test-1.json").write_text(json.dumps({
        "status": "ok",
        "pages": [{"target": "https://boards.greenhouse.io/acme", "status": "ok", "found": 1, "error": ""}],
        "jobs": [{"id": jid, "title": "DevOps Engineer", "company": "Acme", "location": "Pune",
                  "url": "https://boards.greenhouse.io/acme/jobs/777", "score": 85, "matches_profile": True}],
    }))
    loaded = server.career_page_results({"run_id": "cp-test-1"})
    assert loaded["jobs"][0]["status"] == "applied"
    assert loaded["run_id"] == "cp-test-1"


def test_apply_to_jobs_enforces_stop_cap_duplicate_and_profile_guards(monkeypatch, tmp_path):
    import autopilot
    import selected_apply
    import server

    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4 test resume")
    profile = {
        "applicant": {"name": "Test User", "email": "t@example.com", "experience_years": 3, "resume_path": str(resume_pdf)},
        "search": {"keywords": ["DevOps"], "locations": ["Pune"], "title_include": "devops", "title_exclude": "senior"},
        "limits": {"max_applies_per_day_total": 1, "max_applies_per_run_per_platform": 5},
        "safety": {"dry_run_default": True, "enable_real_applications": True},
        "autopilot": {"min_score": 40, "company_blocklist": [], "career_apply_max_per_day": 5},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "live_apply_allowed", lambda p: (True, ""))
    autopilot.save_job({
        "source": "career",
        "url": "https://boards.greenhouse.io/acme/jobs/901",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/901",
        "title": "DevOps Engineer",
        "company": "Acme",
        "location": "Pune",
        "apply_type": "external",
    })
    jid = autopilot._job_id("https://boards.greenhouse.io/acme/jobs/901")

    # 1. STOP blocks live apply
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    stopped_res = server.apply_to_jobs({"job_ids": [jid], "dry_run": False})
    assert "error" in stopped_res and ("stop" in stopped_res["error"].lower() or "pause" in stopped_res["error"].lower())

    # 2. Already applied job is skipped by duplicate/submission guard
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    autopilot.set_job(jid, status="applied")
    dup_res = server.apply_to_jobs({"job_ids": [jid], "dry_run": True})
    assert dup_res.get("skipped") and "already" in dup_res["skipped"][0]["reason"].lower()

    # 3. Daily cap blocks live apply when cap is reached
    autopilot.save_job({
        "source": "career",
        "url": "https://boards.greenhouse.io/acme/jobs/902",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/902",
        "title": "DevOps Engineer 2",
        "company": "Acme",
        "location": "Pune",
        "apply_type": "external",
    })
    jid2 = autopilot._job_id("https://boards.greenhouse.io/acme/jobs/902")
    monkeypatch.setattr(selected_apply, "_used_today", lambda db: 1)
    cap_res = server.apply_to_jobs({"job_ids": [jid2], "dry_run": False})
    assert cap_res.get("skipped") and "daily application limit" in cap_res["skipped"][0]["reason"].lower()

    # 4. Captcha / human check maps to needs-review state (requires_input)
    assert selected_apply.result_state({"status": "captcha", "reason_code": "human_verification"}) == "requires_input"
    assert selected_apply.result_state({"status": "login", "reason_code": "login_required"}) == "login_required"

    # 5. Cooldown skips a job on route cooldown
    selected_apply.remember_route(
        "career",
        "https://boards.greenhouse.io/acme/jobs/902",
        True,
        {"status": "dry_filled", "reason_code": "preview_ready"},
        profile=profile,
        company="Acme",
        job_id=jid2,
    )
    cool_res = server.apply_to_jobs({"job_ids": [jid2], "dry_run": True})
    assert cool_res.get("skipped") and "cooldown" in cool_res["skipped"][0]["reason"].lower()

    # 6. Profile-only answers: unknown required personal fact is left unanswered (never invented)
    import career_apply
    f = career_apply.facts(profile, "")
    val = career_apply.decide(
        {"kind": "text", "label": "Favorite childhood pet", "required": True, "options": []},
        f,
        {"company": "Acme"},
    )
    assert val is None or val[0] != "fill"
