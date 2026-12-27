"""Tests for OpenWeb Ninja (primary) -> SerpApi (fallback) structured job APIs (backend/hub/job_apis.py)."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import core  # noqa: E402
import job_apis  # noqa: E402
import jobspy_tool  # noqa: E402
import keys  # noqa: E402


PROFILE = {
    "search": {
        "keywords": ["Product Manager"],
        "locations": ["London, UK"],
        "title_include": r"product",
        "title_exclude": r"intern",
    },
    "applicant": {"location": {"city": "London", "country": "United Kingdom"}},
}


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or ""

    def json(self):
        return self._payload


def _seed_keys(monkeypatch, *, own="", serp=""):
    vals = {"openwebninja": own, "serpapi": serp}
    monkeypatch.setattr(keys, "get", lambda name: vals.get(name, ""))
    monkeypatch.setattr(keys, "present", lambda name: bool(vals.get(name)))


def test_openwebninja_primary_succeeds_without_calling_serpapi(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    _seed_keys(monkeypatch, own="own_secret_key_1234567890", serp="serp_secret_key_1234567890")
    calls = []

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append((url, dict(headers or {}), dict(params or {})))
        return _Resp(200, {
            "data": [
                {
                    "job_id": "g-1",
                    "job_title": "Product Manager",
                    "employer_name": "Acme UK",
                    "job_city": "London",
                    "job_country": "GB",
                    "job_is_remote": False,
                    "job_description": "Own roadmap",
                    "job_apply_link": "https://jobs.lever.co/acme/pm-1",
                    "job_google_link": "https://www.google.com/search?ibp=htl;jobs#1",
                    "job_publisher": "Glassdoor",
                    "job_posted_at_datetime_utc": "2026-12-26T09:00:00Z",
                    "apply_options": [
                        {"apply_link": "https://jobs.lever.co/acme/pm-1", "is_direct": True, "publisher": "Lever"},
                    ],
                }
            ]
        })

    out = job_apis.search("google", "Product Manager", "London, UK", limit=10, profile=PROFILE, save=True, http_get=fake_get)
    assert len(calls) == 1
    assert "api.openwebninja.com" in calls[0][0]
    assert calls[0][1].get("X-API-Key") == "own_secret_key_1234567890"
    assert "serpapi.com" not in calls[0][0]
    assert out["provider"] == "openwebninja"
    assert out["count"] == 1
    assert out["jobs"][0]["apply_url"] == "https://jobs.lever.co/acme/pm-1"
    assert out["saved_to_hub"] == 1


def test_openwebninja_quota_or_error_falls_back_to_serpapi_with_isolated_cooldown(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    _seed_keys(monkeypatch, own="own_secret_key_9999999999", serp="serp_secret_key_9999999999")
    monkeypatch.setattr(keys, "_own", lambda n: "own_val" if n == "openwebninja" else "serp_val")
    calls = []

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append(url)
        if "openwebninja" in url:
            return _Resp(402, {}, text="quota exhausted own_secret_key_9999999999")
        return _Resp(200, {
            "jobs_results": [
                {
                    "job_id": "s-1",
                    "title": "Senior Product Manager",
                    "company_name": "Globex",
                    "location": "London, UK",
                    "description": "Lead PM team",
                    "share_link": "https://www.google.com/search?ibp=htl;jobs#s1",
                    "apply_options": [{"link": "https://careers.globex.example/pm"}],
                }
            ]
        })

    out = job_apis.search("google", "Product Manager", "London, UK", limit=10, profile=PROFILE, save=False, http_get=fake_get)
    assert len(calls) == 2
    assert out["provider"] == "serpapi"
    assert out["count"] == 1
    assert out["jobs"][0]["url"] == "https://careers.globex.example/pm"
    assert keys.failed("openwebninja")
    assert not keys.failed("serpapi")


def test_missing_keys_return_honest_error_without_http_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    _seed_keys(monkeypatch, own="", serp="")
    called = []
    out = job_apis.search("google", "Product Manager", "London, UK", limit=10, profile=PROFILE, http_get=lambda *a, **k: called.append(1))
    assert not called
    assert out["status"] == "failed"
    assert "Settings" in out["error"] and "OpenWeb Ninja" in out["error"]


def test_jobspy_tool_routes_google_glassdoor_and_feeds(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(job_apis, "search", lambda site, q, loc, **kw: {
        "status": "ok", "provider": "openwebninja", "count": 1, "saved_to_hub": 0, "warnings": [],
        "jobs": [{"site": site, "title": "Product Manager", "company": "A", "location": loc, "url": f"https://ex.test/{site}"}],
    })
    import public_feeds
    monkeypatch.setattr(public_feeds, "search", lambda **kw: {
        "search_status": "ok", "count": 1, "saved_to_hub": 0,
        "provider_outcomes": [{"site": "feed-himalayas", "query": kw["query"], "location": kw["location"], "count": 1, "warnings": [], "status": "ok"}],
        "jobs": [{"site": "feed-himalayas", "title": "Product Manager", "company": "B", "location": "Remote", "url": "https://him.test/1"}],
    })
    scrape_called = []
    res = jobspy_tool.multi_board_search(
        {"sites": ["google", "glassdoor", "feeds"], "query": "Product Manager", "location": "London, UK"},
        scrape=lambda **kw: scrape_called.append(kw) or [],
    )
    assert not scrape_called
    assert res["search_status"] == "ok"
    assert res["count"] == 2  # single API call shared cleanly when both google and glassdoor selected


def test_non_json_and_unexpected_shape_fall_back_without_crashing(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    _seed_keys(monkeypatch, own="own_k_111111111111", serp="serp_k_111111111111")
    monkeypatch.setattr(keys, "_own", lambda n: "own_k_111111111111" if n == "openwebninja" else "serp_k_111111111111")

    class _BadJsonResp:
        status_code = 200
        text = "not json"
        def json(self):
            raise ValueError("bad json")

    def fake_get(url, headers=None, params=None, timeout=None):
        if "openwebninja" in url:
            return _BadJsonResp()
        return _Resp(200, {"error": "Your account has run out of searches serp_k_111111111111"})

    out = job_apis.search("google", "Product Manager", "London, UK", profile=PROFILE, save=False, http_get=fake_get)
    assert out["status"] == "failed"
    assert "own_k_" not in out["error"] and "serp_k_" not in out["error"]
    assert keys.failed("serpapi")
    assert not keys.failed("openwebninja")


def test_single_unified_api_call_when_both_google_and_glassdoor_requested(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    api_calls = []
    monkeypatch.setattr(job_apis, "search", lambda site, q, loc, **kw: api_calls.append(site) or {
        "status": "ok", "provider": "openwebninja", "count": 1, "saved_to_hub": 0, "warnings": [],
        "jobs": [{"site": site, "title": "Product Manager", "company": "A", "location": loc, "url": "https://ex.test/shared"}],
    })
    out = jobspy_tool.multi_board_search({"sites": ["google", "glassdoor"], "query": "Product Manager", "location": "London, UK"}, scrape=lambda **kw: [])
    assert len(api_calls) == 1
    assert out["count"] == 1
