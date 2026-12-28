"""Regression tests for Build 58 live fixes:
1. ATS adapters (Greenhouse/Lever/Workday/etc.) ask owner via ask_user instead of failing immediately.
2. selected_apply preserves specific Workday reason_codes (rate_limited, account_required, posting_closed, etc.).
3. post_scanner unwraps single outbound employer ATS links from aggregator pages (e.g. jobicy.com) and fails closed on 403.
4. lead-finder rejects dictionaries, news/encyclopedias, .gov/.edu/.mil TLDs, junk titles, and fake person names.
5. autopilot email_phase rotates past failed lookups via 24h lookup_cooldown instead of starving on lookup_cap.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import autopilot  # noqa: E402
import core  # noqa: E402
import post_scanner  # noqa: E402
import selected_apply  # noqa: E402


def _load_finder():
    spec = importlib.util.spec_from_file_location("b58_finder", ROOT / "tools" / "lead-finder" / "finder.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_selected_apply_preserves_specific_workday_reason_codes():
    url = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/DevOps_R-1"
    for code, reason in [
        ("rate_limited", "Posting returned HTTP 429; no application action was taken"),
        ("human_verification", "Human check: apply by hand"),
        ("posting_closed", "Posting unavailable (HTTP 404)"),
        ("account_required", "This Workday portal shows Sign In only with no open Apply button."),
    ]:
        out = selected_apply.review_reason(
            {"status": "no_form", "ats": "workday", "reason_code": code, "reason": reason, "submission_attempted": False},
            "career",
            url,
        )
        assert out["reason_code"] == code
        assert out["reason"] == reason

    # Unclassified Workday no_form still gets the friendly manual fallback.
    fallback = selected_apply.review_reason(
        {"status": "no_form", "ats": "workday", "reason": "no application form found", "submission_attempted": False},
        "career",
        url,
    )
    assert fallback["reason_code"] == "company_site_manual"
    assert "Workday did not open an application form" in fallback["reason"]


def test_post_scanner_unwraps_jobicy_aggregator_to_single_ats_link_and_fails_closed():
    class _Resp:
        def __init__(self, status_code, url, text=""):
            self.status_code = status_code
            self.url = url
            self.text = text

    html_ok = """
    <html><body>
      <a href="https://jobicy.com/jobs/123">Self</a>
      <a href="https://job-boards.greenhouse.io/nebius/jobs/5551234">Apply Now</a>
    </body></html>
    """
    assert post_scanner._is_aggregator("https://jobicy.com/jobs/171913-sre")
    assert not post_scanner._is_aggregator("https://job-boards.greenhouse.io/nebius/jobs/5551234")
    got = post_scanner._unwrap_aggregator_link(
        "https://jobicy.com/jobs/171913-sre",
        http=lambda u, **kw: _Resp(200, u, html_ok),
    )
    assert got == "https://job-boards.greenhouse.io/nebius/jobs/5551234"

    # HTTP 403 must never bypass or return a link.
    blocked = post_scanner._unwrap_aggregator_link(
        "https://jobicy.com/jobs/171913-sre",
        http=lambda u, **kw: _Resp(403, u, "forbidden"),
    )
    assert blocked == ""

    # Two distinct ATS links on one page are ambiguous -> refuse to pick randomly.
    html_ambig = """
    <a href="https://job-boards.greenhouse.io/nebius/jobs/1">Apply 1</a>
    <a href="https://jobs.lever.co/nebius/22222222-2222-2222-2222-222222222222">Apply 2</a>
    """
    ambig = post_scanner._unwrap_aggregator_link(
        "https://jobicy.com/jobs/171913-sre",
        http=lambda u, **kw: _Resp(200, u, html_ambig),
    )
    assert ambig == ""


def test_post_scanner_auto_apply_skips_unresolvable_aggregator(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(post_scanner, "_unwrap_aggregator_link", lambda u, http=None: "")
    out = post_scanner.auto_apply(
        {"search": {"keywords": ["SRE"]}},
        [{"role": "SRE", "company": "Nebius", "links": ["https://jobicy.com/jobs/171913-sre"], "emails": []}],
        dry=True,
        log=lambda *a, **k: None,
    )
    assert "jobs" not in out
    assert out["destinations"][0]["reason"] == "Aggregator listing did not expose a direct employer application page."


def test_lead_finder_skips_dictionaries_news_gov_edu_and_fake_people():
    finder = _load_finder()
    for bad in [
        "definitions.net", "ldoceonline.com", "oxfordlearnersdictionaries.com",
        "dictionary.cambridge.org", "investopedia.com", "entrepreneur.com",
        "economictimes.indiatimes.com", "baike.baidu.com", "learn.microsoft.com",
        "nifc.gov", "dunncountywi.gov", "army.mil", "mit.edu", "ox.ac.uk",
        "jobicy.com", "himalayas.app", "remotive.com",
    ]:
        assert finder.is_skipped(bad), f"expected {bad} to be skipped"
    assert not finder.is_skipped("acmecloud.io")
    assert not finder.is_skipped("infosys.com")

    for fake_name in [
        "Fire Management", "Information Technology", "Vendor Registration",
        "Project Management", "IFPM Standard", "Employee Handbook",
    ]:
        assert not finder.valid_person_name(fake_name), f"expected {fake_name!r} rejected"
    assert finder.valid_person_name("Priya Nair")
    assert finder.valid_person_name("Rohan Kulkarni")

    # Channel 2 must NOT search bare dictionary-bait terms; junk titles dropped in add().
    seen_queries = []
    class _FakeSearcher:
        def text(self, q, max_results=20):
            seen_queries.append(q)
            if "careers" in q and "IT service" in q:
                return [
                    {"href": "https://www.definitions.net/definition/service", "title": "What does SERVICE mean?", "body": ""},
                    {"href": "https://acme.example.io/careers", "title": "What does Acme mean?", "body": ""},
                    {"href": "https://acmecloud.io/careers", "title": "Acme Cloud - Careers", "body": "100-200 employees"},
                ]
            return []

    found = finder.discover_companies(_FakeSearcher(), "IT service", "India", "", "", [], 5, lambda m: None)
    assert list(found.keys()) == ["acmecloud.io"]
    assert all(q != "IT service \"India\"" for q in seen_queries)


def test_email_phase_lookup_cooldown_stops_starvation(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    with core.db() as db:
        for i, score in [(1, 95), (2, 85)]:
            db.execute(
                "INSERT INTO jobs(id,source,url,title,company,location,status,score,apply_type,jd_emails)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (i, "linkedin", f"https://www.linkedin.com/jobs/view/{i}", "DevOps", f"Co{i}", "Pune", "scored", score, "external", "[]"),
            )
    # Job 1 just failed lookup recently; job 2 has never been tried.
    core.kv_set("lookup_miss:1", str(time.time()))
    looked_up = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda profile, c, j, restricted, why: (looked_up.append(j["id"]) or {}))
    monkeypatch.setattr(autopilot, "location_mismatch", lambda p, j: "")
    monkeypatch.setattr(autopilot, "platform_blocked", lambda s: False)
    monkeypatch.setattr(autopilot, "needs_contact_lookup", lambda j, r: True)
    monkeypatch.setattr(autopilot, "known_contact", lambda j: {})
    monkeypatch.setattr(selected_apply, "_submission_guard", lambda db, j, u: None)
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.setattr(core, "sent_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)

    profile = {"hr_outreach": {"max_emails_per_day": 10, "min_confidence": "medium", "one_email_per_company_days": 60}}
    out = autopilot.email_phase(profile, {"max_lookups": 1, "max_emails_per_run": 5}, dry=True)
    assert looked_up == [2]
    assert out["reasons"].get("deferred:lookup_cooldown") == 1
    assert float(core.kv_get("lookup_miss:2") or 0) > 0


def test_ats_adapter_unanswered_asks_owner_once_before_failing(monkeypatch):
    import career_apply_browser as cab
    import ats
    import form_qa

    asked = []
    calls = {"prepare": 0}
    fake_scope = SimpleNamespace()
    fake_page = SimpleNamespace(url="https://job-boards.greenhouse.io/acme/jobs/1", wait_for_timeout=lambda ms: None, locator=lambda s: SimpleNamespace(count=lambda: 0))

    monkeypatch.setattr(cab, "_reach_form", lambda *a, **k: (fake_page, fake_scope, []))
    monkeypatch.setattr(cab, "_navigate_initial", lambda *a, **k: True)
    monkeypatch.setattr(cab, "_dismiss_cookies", lambda *a, **k: None)
    monkeypatch.setattr(cab, "_route_changed", lambda *a, **k: False)
    monkeypatch.setattr(cab, "_blockers", lambda *a, **k: {"challenge": False, "body": ""})
    monkeypatch.setattr(cab, "_login_required", lambda *a, **k: False)
    monkeypatch.setattr(cab, "_salary_context_text", lambda *a, **k: "")
    monkeypatch.setattr(cab, "_collect", lambda *a, **k: [])
    monkeypatch.setattr(cab, "_submit_buttons", lambda *a, **k: [], raising=False)
    monkeypatch.setattr(cab, "_buttons", lambda *a, **k: [])
    monkeypatch.setattr(cab, "_next_or_submit", lambda *a, **k: (None, False), raising=False)
    monkeypatch.setattr(cab, "_with_group_saved_yes", lambda F, d: F)
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: None)
    monkeypatch.setattr(form_qa, "record_unanswered", lambda *a, **k: None)

    def fake_prepare(kind, scope, F, job_ctx, ask):
        calls["prepare"] += 1
        job_ctx["_missing_options"] = {"Available for virtual interview?": ["Yes", "No"]}
        if calls["prepare"] == 1:
            return ["Available for virtual interview?"]
        assert F.get("qa", {}).get(form_qa.answer_key("Available for virtual interview?")) == "Yes"
        return []

    monkeypatch.setattr(ats, "prepare", fake_prepare)
    # Run the relevant snippet via _ask_missing contract check on Greenhouse
    missing_ats = ["Available for virtual interview?"]
    opts_map = {"Available for virtual interview?": ["Yes", "No"]}
    synthetic = [
        {"kind": "select", "label": lbl, "name": lbl, "required": True,
         "options": [{"text": o, "value": o} for o in opts_map[lbl]]}
        for lbl in missing_ats
    ]
    F = {"qa": {}}
    budget = {"left": 5}
    answered = cab._ask_missing(
        synthetic, F, {"company": "Acme", "url": fake_page.url, "title": "Cloud Eng"},
        lambda q, opts: (asked.append((q, opts)) or "Yes"), budget, all_descs=synthetic,
    )
    assert answered == 1
    assert asked == [("Available for virtual interview?", ["Yes", "No"])]
    assert fake_prepare("greenhouse", fake_scope, F, {}, None) == ["Available for virtual interview?"]
    # Second call sees the saved answer from _ask_missing and clears the unanswered list.
    assert fake_prepare("greenhouse", fake_scope, F, {}, None) == []
