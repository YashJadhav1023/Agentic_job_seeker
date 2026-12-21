"""Career-page scan with Firecrawl mocked: finds the careers page, keeps relevant titles, saves external jobs."""
import json
import pytest

import career_scan
import core


@pytest.fixture
def profile():
    return {"search": {"title_include": "devops|cloud|sre", "title_exclude": "senior|lead|manager"}}


def _fake_post(path, body, timeout=90):
    if path == "/map":
        return {"links": [{"url": "https://acme.com/about"}, {"url": "https://acme.com/company/careers/team"},
                          {"url": "https://acme.com/careers"}]}
    return {"data": {"json": {"jobs": [
        {"title": "DevOps Engineer", "location": "Pune", "url": "/careers/devops-1", "description": "Kubernetes, AWS"},
        {"title": "Senior DevOps Engineer", "url": "/careers/devops-2"},
        {"title": "Account Executive", "url": "/careers/ae-1"},
        {"title": "Cloud Engineer", "url": "https://acme.com/careers/cloud-1"}]}}}


def _fake_direct(url, timeout=25):
    """Mock _fetch_direct: homepage links to /careers, /careers lists the open jobs."""
    if url.rstrip("/") == "https://acme.com":
        return (
            "[About](https://acme.com/about) [Team](https://acme.com/company/careers/team) [Careers](https://acme.com/careers)",
            ["https://acme.com/about", "https://acme.com/company/careers/team", "https://acme.com/careers"],
        )
    if "acme.com/careers" in url:
        return (
            """[DevOps Engineer](https://acme.com/careers/devops-1)
[Senior DevOps Engineer](https://acme.com/careers/devops-2)
[Account Executive](https://acme.com/careers/ae-1)
[Cloud Engineer](https://acme.com/careers/cloud-1)""",
            ["https://acme.com/careers/devops-1", "https://acme.com/careers/devops-2",
             "https://acme.com/careers/ae-1", "https://acme.com/careers/cloud-1"],
        )
    return "", []


@pytest.fixture(autouse=True)
def monkeypatch_env(monkeypatch):
    for v in ("JOBHUB_FIRECRAWL_API_KEY", "FIRECRAWL_API_KEY", "JOBHUB_JINA_API_KEY",
              "JINA_API_KEY", "JOBHUB_LLM_API_KEY", "GROQ_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(v, raising=False)


def test_finds_shortest_careers_url(monkeypatch):
    monkeypatch.setattr(career_scan, "_post", _fake_post)
    assert career_scan.find_career_url("acme.com") == "https://acme.com/careers"


def test_scan_saves_only_relevant_external_jobs(monkeypatch, profile):
    monkeypatch.setattr(career_scan, "_post", _fake_post)
    assert career_scan.scan_company(profile, "acme.com") == 2
    with core.db() as c:
        rows = c.execute("SELECT title, url, source, apply_type, company_site FROM jobs ORDER BY title").fetchall()
    assert [(r["title"], r["url"]) for r in rows] == [
        ("Cloud Engineer", "https://acme.com/careers/cloud-1"),
        ("DevOps Engineer", "https://acme.com/careers/devops-1")]
    assert {r["source"] for r in rows} == {"career"} and {r["apply_type"] for r in rows} == {"external"}
    assert career_scan.scan_company(profile, "acme.com") == 0  # same jobs are not saved twice


def test_run_succeeds_via_direct_open_source(monkeypatch, monkeypatch_env):
    """Run career_scan with zero Firecrawl/Jina keys: should use direct mode and succeed."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    out = career_scan.run({"companies": ["acme.com"]})
    assert "error" not in out, f"Expected no error, got: {out}"
    assert out["scanned"] == 1


def test_find_career_url_via_direct(monkeypatch, monkeypatch_env):
    """find_career_url should work in direct mode with mocked _fetch_direct."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    result = career_scan.find_career_url("acme.com")
    assert result == "https://acme.com/careers"


def test_extract_jobs_via_direct(monkeypatch, monkeypatch_env, profile):
    """extract_jobs should work in direct mode with mocked _fetch_direct + llm.chat_json."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan, "scanner_provider", lambda: "direct")
    # Mock llm.chat_json to return structured jobs
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda prompt, *a, **k: {
        "jobs": [{"title": "DevOps Engineer", "location": "Pune", "url": "/careers/devops-1",
                  "description": "Kubernetes, AWS"}]
    })
    jobs = career_scan.extract_jobs("https://acme.com/careers")
    assert len(jobs) == 1
    assert jobs[0]["title"] == "DevOps Engineer"


def test_run_stops_when_credits_run_out(monkeypatch):
    monkeypatch.setenv("JOBHUB_FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(core, "load_profile", lambda: {"search": {"title_include": "devops", "title_exclude": "senior"}})

    def broke(path, body, timeout=90):
        raise career_scan.OutOfCredits("Firecrawl credits exhausted")

    monkeypatch.setattr(career_scan, "_post", broke)
    out = career_scan.run({"companies": ["a.com", "b.com"]})
    assert out["scanned"] == 0 and "exhausted" in out["stopped"]