"""TDD regression tests for b48-review Career discovery findings (C1, C2, H2, M1-M4, L1-L3)."""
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


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    import autopilot
    import career_page_finder
    import globalsearch

    monkeypatch.setattr(globalsearch, "RESULTS", tmp_path / "data" / "search_results")
    monkeypatch.setattr(career_page_finder, "RESULTS", tmp_path / "data" / "career_page_results")
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "data" / "STOP")
    with core.db():
        pass
    yield tmp_path


def _stub_public_dns(monkeypatch):
    import career_page_finder as cpf

    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )


def _base_profile(tmp_path: Path, **search_overrides):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    search = {
        "keywords": ["DevOps Engineer"],
        "locations": ["Pune", "Remote"],
        "title_include": "devops|sre|site reliability|cloud|platform",
        "title_exclude": "intern|manager",
        **search_overrides,
    }
    return {
        "search": search,
        "applicant": {
            "name": "Test Candidate",
            "email": "me@example.com",
            "resume_path": str(resume),
            "location": {"country": "India", "city": "Pune"},
        },
        "autopilot": {"min_score": 40, "career_apply": True},
        "hr_outreach": {"max_emails_per_day": 5},
        "safety": {"dry_run_default": True},
    }


# ------------------------------------------------------------------ C1
def test_c1_unsafe_career_job_saved_as_skip_no_emails_or_hr_contacts(monkeypatch, tmp_path):
    """Production change that makes it fail: saving an unsafe career job via autopilot.save_job as status='new'."""
    import autopilot
    import career_apply
    import career_discovery as cd
    import career_scan
    import careerops
    import contacts
    import composer

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(contacts, "mx_hosts", lambda dom: ["mail." + dom])
    monkeypatch.setattr(contacts, "verify_email", lambda e, *a: "valid")
    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )

    prof = _base_profile(tmp_path)
    lookalike_url = "https://acmeevil.example.com/careers/devops-1"
    monkeypatch.setattr(
        careerops,
        "freehire_search",
        lambda q, country=None, limit=25, http=None: [
            {
                "title": "DevOps Engineer",
                "company": "Acme",
                "location": "Remote",
                "apply_url": lookalike_url,
                "description": "AWS Kubernetes Terraform Docker Linux. Send resume to hr@acmeevil.example.com",
            }
        ],
    )
    monkeypatch.setattr(career_scan, "_post", lambda *a, **k: {"data": {"web": []}})

    res = cd.discover(prof, "DevOps Engineer", "Remote", state=cd.new_state(), log=lambda *a: None)
    assert len(res["jobs"]) == 1

    with core.db() as db:
        row = dict(db.execute("SELECT status, reason, jd_emails FROM jobs WHERE url=?", (lookalike_url,)).fetchone())
        hr_rows = db.execute("SELECT email FROM hr_contacts WHERE email=?", ("hr@acmeevil.example.com",)).fetchall()

    assert row["status"] == "skip"
    assert "company site" in row["reason"].lower()
    assert json.loads(row["jd_emails"] or "[]") == []
    assert hr_rows == []

    # score_new must not revive it; career_apply.eligible and email_phase must skip it.
    autopilot.score_new(prof, autopilot.cfg(prof))
    with core.db() as db:
        after = db.execute("SELECT status FROM jobs WHERE url=?", (lookalike_url,)).fetchone()["status"]
    assert after == "skip"

    eligible_jobs, _ = career_apply.eligible(prof, dry=True)
    assert not any(j.get("url") == lookalike_url or j.get("apply_url") == lookalike_url for j in eligible_jobs)

    email_out = autopilot.email_phase(prof, autopilot.cfg(prof), dry=True)
    assert email_out["dry_drafts"] == []


# ------------------------------------------------------------------ C2
def test_c2_career_web_generic_page_cannot_self_certify_aggregator_or_lookalike(monkeypatch, tmp_path):
    """Production change that makes it fail: letting career-web kind=='page' pass target_url or company_site."""
    import autopilot
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops
    import contacts
    import globalsearch

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(contacts, "mx_hosts", lambda dom: ["mail." + dom])
    monkeypatch.setattr(contacts, "verify_email", lambda e, *a: "valid")

    prof = _base_profile(tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])

    agg_url = "https://www.simplyhired.com/job/1"
    lookalike_url = "https://acme-careers-hiring.top/jobs/9"
    monkeypatch.setattr(
        career_scan,
        "_post",
        lambda path, body, timeout=90: {"data": {"web": [{"url": agg_url}, {"url": lookalike_url}]}},
    )

    def fake_read_page(url, max_pages=3, max_jobs=50, fallback_events=None):
        if "simplyhired.com" in url:
            return [
                {
                    "title": "DevOps Engineer",
                    "company": "Simplyhired",
                    "location": "Remote",
                    "url": agg_url,
                    "description": "AWS Kubernetes Terraform Docker Linux. Email jobs@simplyhired.com",
                    "source": "career",
                }
            ], 1, ""
        return [
            {
                "title": "DevOps Engineer",
                "company": "Acme-careers-hiring",
                "location": "Remote",
                "url": lookalike_url,
                "description": "AWS Kubernetes Terraform Docker Linux. Email hr@acme-careers-hiring.top",
                "source": "career",
            }
        ], 1, ""

    monkeypatch.setattr(cpf, "read_career_page", fake_read_page)

    def fake_score(p, c):
        with core.db() as db:
            db.execute("UPDATE jobs SET score=90, status='scored' WHERE status='new'")
        return {"scored": 0}

    monkeypatch.setattr(autopilot, "score_new", fake_score)
    applied = []
    monkeypatch.setattr(server, "apply_to_jobs", lambda a, **k: applied.append(a) or {"run_id": "r1", "note": "dry"})
    monkeypatch.setenv("JOBHUB_RUN_ID", "gs-c2-test")

    summary = globalsearch.run(
        {"query": "DevOps Engineer", "location": "Remote", "sites": ["career"], "auto_apply": True, "dry_run": True},
        search=lambda *a: (_ for _ in ()).throw(AssertionError("no jobspy")),
        log=lambda *a: None,
    )
    assert summary["found"] == 2
    assert applied == []

    with core.db() as db:
        rows = {
            r["url"]: dict(r)
            for r in db.execute(
                "SELECT url, status, reason, company_site, jd_emails FROM jobs WHERE url IN (?, ?)",
                (agg_url, lookalike_url),
            )
        }
        hr = db.execute("SELECT email FROM hr_contacts").fetchall()

    for u in (agg_url, lookalike_url):
        assert rows[u]["status"] == "skip", u
        assert rows[u]["company_site"] == "", u
        assert json.loads(rows[u]["jd_emails"] or "[]") == [], u
        assert "company site" in rows[u]["reason"].lower(), u
    assert hr == []

    email_out = autopilot.email_phase(prof, autopilot.cfg(prof), dry=True)
    assert email_out["dry_drafts"] == []

    # Direct check on globalsearch's second guard: career-web non-ATS is never safe even with matching company.
    assert not cd.is_safe_career_job(
        {
            "source": "career-web",
            "url": lookalike_url,
            "apply_url": lookalike_url,
            "company": "Acme-careers-hiring",
        }
    )


# ------------------------------------------------------------------ H2
def test_h2_career_urls_and_boards_cached_and_filtered_for_every_pair(monkeypatch, tmp_path):
    """Production change that makes it fail: filtering career_urls/boards only on the first (role, location) pair."""
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops
    import composer

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )
    prof = _base_profile(tmp_path, keywords=["DevOps Engineer", "SRE"], locations=["Remote", "Pune"])
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])

    board_url = "https://job-boards.greenhouse.io/boardco"
    career_url = "https://job-boards.greenhouse.io/userco"
    monkeypatch.setattr(
        career_scan,
        "_post",
        lambda path, body, timeout=90: {"data": {"web": [{"url": board_url}]}},
    )

    read_counts = {"boardco": 0, "userco": 0}

    def fake_read_ats(provider, info, max_pages=3, max_jobs=50):
        slug = info["slug"]
        read_counts[slug] += 1
        if slug == "userco":
            return [
                {"title": "DevOps Engineer", "company": "Userco", "location": "Pune, India",
                 "url": f"{career_url}/jobs/1", "source": "career"},
                {"title": "SRE", "company": "Userco", "location": "Pune, India",
                 "url": f"{career_url}/jobs/2", "source": "career"},
                {"title": "DevOps Engineer", "company": "Userco", "location": "Remote",
                 "url": f"{career_url}/jobs/3", "source": "career"},
            ], ""
        return [
            {"title": "SRE", "company": "Boardco", "location": "Pune, India",
             "url": f"{board_url}/jobs/4", "source": "career"},
        ], ""

    monkeypatch.setattr(cpf, "read_ats_board", fake_read_ats)

    state = cd.new_state()
    found_urls = set()
    for role in ("DevOps Engineer", "SRE"):
        for loc in ("Remote", "Pune"):
            res = cd.discover(prof, role, loc, career_urls=[career_url], state=state, log=lambda *a: None)
            found_urls.update(j["url"] for j in res["jobs"])

    assert read_counts == {"boardco": 1, "userco": 1}
    assert {
        f"{career_url}/jobs/1",
        f"{career_url}/jobs/2",
        f"{career_url}/jobs/3",
        f"{board_url}/jobs/4",
    }.issubset(found_urls)


# ------------------------------------------------------------------ M2
def test_m2_one_failing_board_or_career_url_keeps_other_jobs(monkeypatch, tmp_path):
    """Production change that makes it fail: letting _read_target_with_b46 exception abort discover()."""
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops
    import composer

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )
    prof = _base_profile(tmp_path)
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])
    good_board = "https://job-boards.greenhouse.io/goodco"
    bad_board = "https://job-boards.greenhouse.io/badco"
    good_cu = "https://job-boards.greenhouse.io/goodcu"
    bad_cu = "https://job-boards.greenhouse.io/badcu"
    monkeypatch.setattr(
        career_scan,
        "_post",
        lambda path, body, timeout=90: {"data": {"web": [{"url": good_board}, {"url": bad_board}]}},
    )

    def fake_read_ats(provider, info, max_pages=3, max_jobs=50):
        slug = info["slug"]
        if slug in ("badco", "badcu"):
            raise RuntimeError(f"boom on {slug}")
        return [
            {"title": "DevOps Engineer", "company": slug.title(), "location": "Remote",
             "url": f"https://job-boards.greenhouse.io/{slug}/jobs/1", "source": "career"}
        ], ""

    monkeypatch.setattr(cpf, "read_ats_board", fake_read_ats)

    res = cd.discover(
        prof,
        "DevOps Engineer",
        "Remote",
        career_urls=[bad_cu, good_cu],
        state=cd.new_state(),
        log=lambda *a: None,
    )
    urls = {j["url"] for j in res["jobs"]}
    assert f"{good_board}/jobs/1" in urls
    assert f"{good_cu}/jobs/1" in urls
    warns = " ".join(res["provider_outcomes"][0]["warnings"]).lower()
    assert "badco" in warns and "badcu" in warns


# ------------------------------------------------------------------ M1
def test_m1_remote_work_mode_saved_with_remote_suffix_and_scored(monkeypatch, tmp_path):
    """Production change that makes it fail: dropping work_mode='remote' when saving location."""
    import autopilot
    import career_discovery as cd
    import career_scan
    import careerops
    import composer

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )
    prof = _base_profile(tmp_path, locations=["Pune", "Remote"])
    url_cd = "https://job-boards.greenhouse.io/remco/jobs/101"
    url_fh = "https://job-boards.greenhouse.io/remco2/jobs/102"
    jd = "AWS Kubernetes Terraform Docker Linux CI/CD Python"

    monkeypatch.setattr(
        careerops,
        "freehire_search",
        lambda q, country=None, limit=25, http=None: [
            {
                "title": "DevOps Engineer",
                "company": "Remco",
                "location": "Berlin, Germany",
                "work_mode": "remote",
                "apply_url": url_cd,
                "url": url_cd,
                "description": jd,
            }
        ],
    )
    monkeypatch.setattr(career_scan, "_post", lambda *a, **k: {"data": {"web": []}})

    cd.discover(prof, "DevOps Engineer", "Remote", state=cd.new_state(), log=lambda *a: None)

    monkeypatch.setattr(
        careerops,
        "freehire_search",
        lambda q, country=None, limit=25, http=None: [
            {
                "title": "DevOps Engineer",
                "company": "Remco2",
                "location": "Munich, Germany",
                "work_mode": "remote",
                "url": url_fh,
                "description": jd,
            }
        ],
    )
    monkeypatch.setattr(careerops, "is_live", lambda u, http=None: True)
    careerops.freehire_run(prof, log=lambda *a: None)

    with core.db() as db:
        loc_cd = db.execute("SELECT location FROM jobs WHERE url=?", (url_cd,)).fetchone()["location"]
        loc_fh = db.execute("SELECT location FROM jobs WHERE url=?", (url_fh,)).fetchone()["location"]

    assert loc_cd == "Berlin, Germany (Remote)"
    assert loc_fh == "Munich, Germany (Remote)"

    autopilot.score_new(prof, autopilot.cfg(prof))
    with core.db() as db:
        st_cd = db.execute("SELECT status FROM jobs WHERE url=?", (url_cd,)).fetchone()["status"]
        st_fh = db.execute("SELECT status FROM jobs WHERE url=?", (url_fh,)).fetchone()["status"]
    assert st_cd == "scored"
    assert st_fh == "scored"


# ------------------------------------------------------------------ M3
def test_m3_how_did_you_hear_maps_any_career_source():
    """Production change that makes it fail: checking source == 'career' instead of startswith('career')."""
    import career_apply_decide as cad

    field = {"kind": "text", "label": "How did you hear about us?", "name": "hear"}
    for src in ("career", "career-freehire", "career-web", "careerops"):
        res = cad._decide(field, {}, {"source": src})
        assert res == ("fill", "Company website", "source"), (src, res)  # changed on purpose: one wording on every path

    sel_field = {
        "kind": "select",
        "label": "How did you hear about us?",
        "name": "hear",
        "options": [{"text": "LinkedIn"}, {"text": "Company website"}],
    }
    res_sel = cad._decide(sel_field, {}, {"source": "career-freehire"})
    assert res_sel == ("select", 1, "source"), res_sel


# ------------------------------------------------------------------ M4
def test_m4_freehire_run_queries_preferred_country_and_worldwide(monkeypatch, tmp_path):
    """Production change that makes it fail: calling freehire_search only with default country='in'."""
    import autopilot
    import careerops
    import composer

    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )

    prof_de = _base_profile(tmp_path, keywords=["DevOps Engineer"], locations=["Berlin, Germany", "Remote"])
    calls = []
    us_remote = {
        "title": "DevOps Engineer",
        "company": "UsRem",
        "location": "United States",
        "work_mode": "remote",
        "url": "https://jobs.lever.co/usrem/1",
        "description": "AWS Kubernetes Terraform Docker Linux CI/CD",
    }
    de_office = {
        "title": "DevOps Engineer",
        "company": "DeOff",
        "location": "Berlin, Germany",
        "work_mode": "onsite",
        "url": "https://jobs.lever.co/deoff/2",
        "description": "AWS Kubernetes Terraform Docker Linux CI/CD",
    }
    fr_office = {
        "title": "DevOps Engineer",
        "company": "FrOff",
        "location": "Paris, France",
        "work_mode": "onsite",
        "url": "https://jobs.lever.co/froff/3",
        "description": "AWS Kubernetes Terraform Docker Linux CI/CD",
    }

    def fake_fh(query, country="in", limit=25, http=None):
        calls.append(country)
        if country == "de":
            return [de_office]
        if country is None:
            return [de_office, us_remote, fr_office]
        return []

    monkeypatch.setattr(careerops, "freehire_search", fake_fh)
    monkeypatch.setattr(careerops, "is_live", lambda u, http=None: True)

    out = careerops.freehire_run(prof_de, log=lambda *a: None)
    assert calls == ["de", None]
    assert out["saved"] == 2  # de_office (deduped) + us_remote; fr_office dropped

    autopilot.score_new(prof_de, autopilot.cfg(prof_de))
    with core.db() as db:
        rows = {r["url"]: r["status"] for r in db.execute("SELECT url, status FROM jobs")}
    assert rows["https://jobs.lever.co/usrem/1"] == "scored"
    assert rows["https://jobs.lever.co/deoff/2"] == "scored"
    assert "https://jobs.lever.co/froff/3" not in rows


# ------------------------------------------------------------------ L1
def test_l1_freehire_country_ignores_us_state_code_suffixes():
    """Production change that makes it fail: letting locale_options._country read CA/DE in 'City, ST'."""
    import career_discovery as cd

    assert cd.freehire_country("San Francisco, CA") == "us"
    assert cd.freehire_country("Wilmington, DE") is None
    assert cd.freehire_country("Atlanta, GA") == "us"
    assert cd.freehire_country("Toronto, CA") == "ca"
    assert cd.freehire_country("Berlin, DE") == "de"
    assert cd.freehire_country("Mumbai, IN") == "in"
    assert cd.freehire_country("London, GB") == "gb"
    assert cd.freehire_country("CA") == "ca"
    assert cd.freehire_country("DE") == "de"


# ------------------------------------------------------------------ L2
def test_l2_firecrawl_scrape_calls_are_logged_and_capped(monkeypatch, tmp_path):
    """Production change that makes it fail: not capping or logging Firecrawl /scrape calls in career_discovery."""
    import career_discovery as cd
    import career_page_finder as cpf
    import career_scan
    import careerops
    import composer

    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(
        composer,
        "resume_profile",
        lambda p: {"skills": {"Kubernetes", "Docker", "Terraform", "CI/CD", "AWS", "Linux", "Python"}},
    )
    prof = _base_profile(tmp_path)
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])
    monkeypatch.setattr(career_scan, "provider_chain", lambda *a, **k: ["firecrawl", "direct"])

    scrape_calls = []

    def fake_post(path, body, timeout=90):
        if path == "/scrape":
            scrape_calls.append(body.get("url"))
            return {"data": {"json": {"jobs": []}}}
        return {"data": {"web": []}}

    monkeypatch.setattr(career_scan, "_post", fake_post)
    monkeypatch.setattr(
        cpf,
        "safe_fetch_page",
        lambda url: (True, url, "<html><body>Careers</body></html>", [], 200, ""),
    )
    monkeypatch.setattr(career_scan, "_fetch_direct", lambda url: ("", []))

    logs = []
    targets = [f"https://co{i}.example.com/careers" for i in range(6)]
    state = cd.new_state()
    cd.discover(prof, "DevOps Engineer", "Remote", career_urls=targets, state=state, log=logs.append)

    assert len(scrape_calls) <= cd.MAX_FIRECRAWL_SCRAPES_PER_RUN
    assert state["firecrawl_scrapes_used"] == len(scrape_calls)
    assert any("/scrape" in line.lower() for line in logs)


# ------------------------------------------------------------------ L3
def test_l3_google_own_careers_site_not_treated_as_aggregator():
    """Production change that makes it fail: treating careers.google.com via BOARD_RX as an aggregator."""
    import career_discovery as cd

    assert not cd.is_aggregator_url("https://careers.google.com/jobs/results/12345")
    assert not cd.is_aggregator_url("https://www.google.com/about/careers/applications/jobs/results/12345")
    assert cd.is_aggregator_url("https://www.google.com/search?q=devops&ibp=htl;jobs")
    assert cd.is_aggregator_url("https://www.linkedin.com/jobs/view/12345")

