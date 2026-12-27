"""Tests for zero-key all-industry global job feeds (backend/hub/public_feeds.py)."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import autopilot  # noqa: E402
import core  # noqa: E402
import public_feeds  # noqa: E402


MARKETING_PROFILE = {
    "search": {
        "keywords": ["Marketing Manager"],
        "locations": ["London, UK", "Remote"],
        "title_include": r"marketing|growth|brand",
        "title_exclude": r"intern|vp",
    },
    "applicant": {"location": {"city": "London", "country": "United Kingdom"}},
}


class _Resp:
    def __init__(self, status_code=200, payload=None, content=b""):
        self.status_code = status_code
        self._payload = payload
        self.content = content

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _fake_http(mapping):
    def get(url, headers=None, params=None, timeout=None):
        for prefix, resp in mapping.items():
            if url.startswith(prefix):
                if isinstance(resp, Exception):
                    raise resp
                return resp
        return _Resp(404, {})
    return get


def test_parsers_cover_all_five_feeds_and_non_tech_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: MARKETING_PROFILE)

    wwr_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Acme Corp: Growth Marketing Manager</title>
        <region>Anywhere in the World</region>
        <link>https://weworkremotely.com/remote-jobs/acme-growth</link>
        <description>&lt;p&gt;Lead global campaigns.&lt;/p&gt;</description>
        <pubDate>Tue, 22 Dec 2026 18:58:07 +0000</pubDate>
      </item>
      <item>
        <title>Other: Backend Engineer</title>
        <region>Anywhere in the World</region>
        <link>https://weworkremotely.com/remote-jobs/other-eng</link>
        <description>Code</description>
      </item>
    </channel></rss>"""

    http_get = _fake_http({
        "https://himalayas.app/jobs/api/search": _Resp(200, {
            "jobs": [
                {
                    "title": "Marketing Manager",
                    "companyName": "Northwind",
                    "locationRestrictions": [],
                    "applicationLink": "https://himalayas.app/jobs/1",
                    "excerpt": "Remote marketing role",
                    "pubDate": 1798000000,
                    "guid": "him-1",
                },
                {
                    "title": "Marketing Manager",
                    "companyName": "US Only Co",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/jobs/us-only",
                    "excerpt": "US only",
                    "guid": "him-2",
                },
            ]
        }),
        "https://www.arbeitnow.com/api/job-board-api": _Resp(200, {
            "data": [
                {
                    "slug": "london-mkt",
                    "company_name": "Thames Media",
                    "title": "Brand Marketing Manager",
                    "description": "<p>Hybrid London role</p>",
                    "remote": False,
                    "url": "https://job-boards.greenhouse.io/thames/jobs/1",
                    "location": "London, United Kingdom",
                    "created_at": 1798000100,
                },
                {
                    "slug": "berlin-mkt",
                    "company_name": "Berlin GmbH",
                    "title": "Brand Marketing Manager",
                    "description": "<p>Onsite Berlin only</p>",
                    "remote": False,
                    "url": "https://example.de/jobs/2",
                    "location": "Berlin, Germany",
                    "created_at": 1798000100,
                },
            ]
        }),
        "https://remotive.com/api/remote-jobs": _Resp(200, {
            "jobs": [
                {
                    "id": 77,
                    "url": "https://remotive.com/remote-jobs/marketing/77",
                    "title": "Growth Marketing Manager",
                    "company_name": "Globex",
                    "candidate_required_location": "Worldwide",
                    "publication_date": "2026-12-26T10:00:00",
                    "description": "<p>Scale globally</p>",
                }
            ]
        }),
        "https://remoteok.com/api": _Resp(200, [
            {"legal": "attribution notice"},
            {
                "id": "rok-1",
                "position": "Content Marketing Manager",
                "company": "RemoteLab",
                "url": "https://remoteok.com/remote-jobs/rok-1",
                "apply_url": "https://jobs.lever.co/remotelab/1",
                "location": "Worldwide",
                "date": "2026-12-26T08:00:00+00:00",
                "description": "<p>Write &amp; grow</p>",
            },
        ]),
        "https://weworkremotely.com/remote-jobs.rss": _Resp(200, content=wwr_xml),
    })

    out = public_feeds.search(
        query="Marketing Manager",
        location="London, UK",
        profile=MARKETING_PROFILE,
        limit=20,
        save=True,
        http_get=http_get,
    )
    by_company = {j["company"]: j for j in out["jobs"]}
    # Kept: global remote + London onsite; Dropped: Berlin onsite, Backend Engineer, US-only restriction.
    assert set(by_company) == {"Northwind", "Thames Media", "Globex", "RemoteLab", "Acme Corp"}
    assert out["saved_to_hub"] == 5
    assert by_company["Acme Corp"]["title"] == "Growth Marketing Manager"
    assert by_company["RemoteLab"]["apply_url"] == "https://jobs.lever.co/remotelab/1"
    assert "<p>" not in (by_company["Thames Media"]["description"] or "")
    assert out["search_status"] == "ok"


def test_feed_failure_and_malformed_payload_are_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: MARKETING_PROFILE)
    http_get = _fake_http({
        "https://himalayas.app/jobs/api/search": TimeoutError("boom"),
        "https://www.arbeitnow.com/api/job-board-api": _Resp(200, ValueError("bad json")),
        "https://remotive.com/api/remote-jobs": _Resp(503, {}),
        "https://remoteok.com/api": _Resp(200, [{"legal": "only header"}]),
        "https://weworkremotely.com/remote-jobs.rss": _Resp(200, content=b"<broken"),
    })
    out = public_feeds.search(
        query="Marketing Manager",
        location="Remote",
        profile=MARKETING_PROFILE,
        limit=10,
        save=False,
        http_get=http_get,
    )
    assert out["count"] == 0
    assert out["search_status"] in ("partial", "failed")
    assert len(out["provider_outcomes"]) == 5
    assert any(o["site"] == "feed-himalayas" and o["status"] == "failed" for o in out["provider_outcomes"])


def test_location_filter_matches_remote_globally_and_rejects_wrong_city_non_remote():
    assert public_feeds.location_matches("Worldwide", "Pune, India", is_remote=True)
    assert public_feeds.location_matches("Anywhere in the World", "London, UK", is_remote=True)
    assert public_feeds.location_matches("Remote - US", "Austin, TX", is_remote=True)
    assert not public_feeds.location_matches("United States", "Pune, India", is_remote=True)
    assert not public_feeds.location_matches("United States", "United Kingdom", is_remote=True)
    assert not public_feeds.location_matches("San Francisco, CA", "Canada", is_remote=True)
    assert not public_feeds.location_matches("Live in Spain", "India", is_remote=True)
    assert not public_feeds.location_matches("New York", "New Delhi", is_remote=False)
    assert public_feeds.location_matches("London, United Kingdom", "London, UK", is_remote=False)
    assert not public_feeds.location_matches("Berlin, Germany", "London, UK", is_remote=False)
    assert public_feeds.location_matches("Berlin, Germany", "Remote", is_remote=True)


def test_wwr_rejects_doctype_and_non_utf8(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: MARKETING_PROFILE)
    bad_xml = b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><rss><channel></channel></rss>'
    utf16_xml = '<?xml version="1.0"?><rss><channel></channel></rss>'.encode("utf-16")
    for payload in (bad_xml, utf16_xml):
        out = public_feeds.search(
            query="Marketing Manager",
            location="Remote",
            profile=MARKETING_PROFILE,
            save=False,
            http_get=_fake_http({"https://weworkremotely.com/remote-jobs.rss": _Resp(200, content=payload)}),
        )
        wwr = next(o for o in out["provider_outcomes"] if o["site"] == "feed-wwr")
        assert wwr["status"] == "failed"


def test_query_requires_meaningful_overlap_for_multiword_queries():
    assert public_feeds._query_matches("Marketing Manager", "Marketing Manager")
    assert not public_feeds._query_matches("Marketing Manager", "Engineering Manager")
    assert public_feeds._query_matches("Senior Cloud Platform Engineer", "Cloud Platform Engineer")


def test_remote_search_filters_country_restricted_roles_against_profile():
    india_locs = ["Pune", "Bangalore", "Hyderabad", "Remote"]
    assert public_feeds.location_matches("Worldwide", "Remote", is_remote=True, allowed_locations=india_locs)
    assert public_feeds.location_matches("Anywhere in the World", "Remote", is_remote=True, allowed_locations=india_locs)
    assert public_feeds.location_matches("India", "Remote", is_remote=True, allowed_locations=india_locs)
    assert public_feeds.location_matches("Pune", "Remote", is_remote=True, allowed_locations=india_locs)
    assert not public_feeds.location_matches("Poland", "Remote", is_remote=True, allowed_locations=india_locs)
    assert not public_feeds.location_matches("Spain", "Remote", is_remote=True, allowed_locations=india_locs)
    assert not public_feeds.location_matches("United States", "Remote", is_remote=True, allowed_locations=india_locs)
    assert public_feeds.location_matches("United States", "Remote", is_remote=True, allowed_locations=["Austin, TX", "Remote"])
    assert public_feeds.location_matches("Poland", "Remote", is_remote=True, allowed_locations=["Remote"])
    assert public_feeds.location_matches("Poland", "Remote", is_remote=True, allowed_locations=None)


def test_search_stops_fetching_after_merged_cap_is_reached(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda: MARKETING_PROFILE)
    calls = []

    def tracking_get(url, **kwargs):
        calls.append(url)
        if "himalayas" in url:
            return _Resp(200, {
                "jobs": [
                    {
                        "title": "Marketing Manager",
                        "companyName": f"Co{i}",
                        "locationRestrictions": [],
                        "applicationLink": f"https://himalayas.app/jobs/{i}",
                        "guid": f"him-{i}",
                    }
                    for i in range(3)
                ]
            })
        raise AssertionError(f"should not fetch {url} after cap is reached")

    out = public_feeds.search(
        query="Marketing Manager",
        location="Remote",
        profile=MARKETING_PROFILE,
        limit=2,
        save=False,
        http_get=tracking_get,
    )
    assert out["count"] == 2
    assert len(calls) == 1
    assert len(out["provider_outcomes"]) == 1
    assert out["provider_outcomes"][0]["site"] == "feed-himalayas"
    assert out["search_status"] == "ok"
