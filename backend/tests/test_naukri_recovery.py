"""Naukri recovery is exercised with local postings and intercepted browser/ATS calls only."""
import json
from types import SimpleNamespace

import pytest

import autopilot
import career_apply_browser as browser
import career_resolve
import core
import review_inbox
import selected_apply
import server
import session_check


POST = "https://www.naukri.com/job-listings-devops-engineer-acme-pune-081226048920"
ATS = "https://job-boards.greenhouse.io/acme/jobs/98765"
API = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/98765"
DESC = f"Join our team.\nApply here: {ATS}?utm_source=naukri"


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    cv = tmp_path / "fixture.pdf"
    cv.write_bytes(b"%PDF-1.4 local fixture")
    profile = {
        "applicant": {"name": "Test Applicant", "email": "user@example.test", "resume_path": str(cv)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 10, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 3, "career_apply_max_per_day": 8},
        "search": {"title_include": "DevOps", "title_exclude": "Senior"},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "sync_applications", lambda: None)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "fixture-run"})
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(browser, "ROOT", tmp_path)
    monkeypatch.setattr(career_resolve.requests, "get", forbidden)
    return profile


def forbidden(*a, **kw):
    pytest.fail("Unexpected browser, sign-in or network access")


def posting(desc="", url=POST, **overrides):
    row = dict(source="naukri", url=url, title="DevOps Engineer", company="Acme", location="Pune",
               status="scored", score=90, matched="[]", description=desc)
    row.update(overrides)
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,description) "
                          "VALUES(:source,:url,:title,:company,:location,:status,:score,:matched,:description)", row).lastrowid


def intercept_ats(monkeypatch, **changes):
    seen = []

    def get(url, **kwargs):
        assert url == API and kwargs["allow_redirects"] is False
        seen.append(url)
        body = {"id": 98765, "title": "DevOps Engineer", "location": {"name": "Pune"}, **changes}
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr(career_resolve.requests, "get", get)
    return seen


def worker(candidate, queued, execute=forbidden):
    assert "task_id" in queued, queued
    return selected_apply.run(queued["task_id"], profile=candidate, execute=execute,
                              session_ok=forbidden, emit=lambda *a, **k: None)


@pytest.mark.parametrize("dry", [True, False])
def test_exact_employer_posting_works_during_board_cooldown_without_naukri_login(candidate, monkeypatch, dry):
    jid = posting(DESC)
    autopilot.block_platform("naukri", 1, "HTTP 403 Access Denied")
    lookups = intercept_ats(monkeypatch)
    calls = []

    def execute(job, method, preview):
        calls.append((job["url"], job["board_url"], method, preview))
        # Stop before submission even when simulating a live-mode decision.
        return {"status": "dry_filled" if preview else "no_form", "submission_attempted": False,
                "submission_confirmed": False}

    queued = selected_apply.enqueue(candidate, [jid], dry)
    out = worker(candidate, queued, execute)
    assert calls == [(ATS, POST, "career", dry)]
    assert lookups == [API]
    assert out["results"][0]["fallback_from"] == "naukri"
    with core.db() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        assert row["apply_url"] == ATS and row["url"] == POST
        assert selected_apply.route(dict(row))["application_method"] == "career"
        assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
    assert autopilot.platform_blocked("naukri")


@pytest.mark.parametrize("wrong", [{"id": 8}, {"title": "Senior DevOps Engineer"}, {"location": {"name": "Delhi"}}])
def test_failed_verification_never_opens_or_remembers_a_different_role(candidate, monkeypatch, wrong):
    jid = posting(DESC)
    lookups = intercept_ats(monkeypatch, **wrong)
    out = worker(candidate, selected_apply.enqueue(candidate, [jid], True))
    assert lookups == [API] and out["needs_review"] == 1
    with core.db() as db:
        assert not db.execute("SELECT apply_url FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    [item] = review_inbox.items()
    assert item["url"] == POST and item["need"] == "company_site"
    assert ATS not in item["detail"]


@pytest.mark.parametrize("desc", [
    f"Read more: {ATS}", f"Apply here: {ATS}\nApply now: {ATS}2", f"Do not apply here: {ATS}",
    "Apply: https://job-boards.greenhouse.io.invalid/acme/jobs/98765",
    "Apply: https://job-boards.greenhouse.io/acme/jobs/98765/other",
    "Apply: https://job-boards.greenhouse.io@invalid.test/acme/jobs/98765",
    "Apply: http://job-boards.greenhouse.io/acme/jobs/98765", "Apply: https://127.0.0.1/admin",
    "Apply: https://job-boards.greenhouse.io/acme/jobs/98765?redirect=https://evil.test",
])
def test_untrusted_ambiguous_or_non_application_links_are_not_used(candidate, desc):
    jid = posting(desc)
    calls = []

    def execute(job, method, dry):
        calls.append((method, job["url"]))
        return {"status": "preview_ready", "submission_attempted": False}

    worker(candidate, selected_apply.enqueue(candidate, [jid], True), execute)
    assert calls == [("naukri", POST)]


def test_verified_employer_already_applied_is_never_reopened(candidate, monkeypatch):
    jid = posting(DESC)
    intercept_ats(monkeypatch)
    with core.db() as db:
        db.execute("INSERT INTO applications(url,platform,status,at) VALUES(?,'career','applied',?)",
                   (ATS, core.now_iso()))
    out = worker(candidate, selected_apply.enqueue(candidate, [jid], True))
    assert out["already_applied"] == 1


def test_apply_jobs_can_work_from_scored_naukri_links_before_legacy_browser(candidate, monkeypatch):
    posting(DESC, url=POST+"1", status="skip")
    posting(DESC, url=POST+"2", title="Senior DevOps Engineer")
    jid = posting(DESC)
    autopilot.block_platform("naukri", 1, "HTTP 403 Access Denied")
    monkeypatch.setattr(server, "_has_session", forbidden)
    monkeypatch.setattr(server, "_write_job_automation_config", forbidden)
    monkeypatch.setattr(session_check, "gate", forbidden)
    result = server.apply_jobs({"platform": "naukri", "dry_run": True, "limit": 1})
    assert [r["job_id"] for r in result["routes"]] == [jid]
    assert result["run_id"] == "fixture-run"


def test_actual_denied_html_is_recognized_before_generic_blocker(candidate, monkeypatch):
    monkeypatch.setattr(browser, "_blockers", lambda p: {"denied": True, "challenge": False})
    page = SimpleNamespace(goto=lambda *a, **kw: SimpleNamespace(status=403), url=POST)
    result = {"submission_attempted": False, "submission_confirmed": False}
    assert not browser._navigate_initial(page, POST, result)
    assert result["reason_code"] == "access_denied" and "Naukri" in result["reason"]
    assert "403" in result["reason"] and "nothing was sent" in result["reason"].lower()


def test_access_denied_cannot_be_a_positive_session_check_even_without_html_title():
    state, reason = session_check.classify("naukri", {"url": "https://www.naukri.com/mnjuser/homepage",
                                                     "status": 403, "title": ""})
    assert state == "unknown" and "403" in reason


def test_denial_after_click_stays_uncertain_instead_of_offering_another_application(candidate):
    jid = posting()
    queued = selected_apply.enqueue(candidate, [jid], False)
    out = selected_apply.run(queued["task_id"], profile=candidate, session_ok=lambda *a: True,
                             execute=lambda *a: {"status": "error", "reason_code": "access_denied",
                                                 "submission_attempted": True, "submission_confirmed": False})
    assert out["results"][0]["state"] == "form_unconfirmed"
    assert review_inbox.items()[0]["need"] == "check_sent"
    with core.db() as db:
        assert json.loads(db.execute("SELECT result FROM application_tasks").fetchone()[0])["submission_attempted"]


@pytest.mark.parametrize("dry", [True, False])
def test_hard_403_stops_board_for_batch_but_saves_every_selected_posting(candidate, monkeypatch, dry):
    ids = [posting(location="Chennai"), posting(url=POST + "2", location="Mumbai"), posting(DESC, url=POST + "3", company="Acme Ltd")]
    intercept_ats(monkeypatch)
    calls = []

    def execute(job, method, preview):
        calls.append((method, job["url"]))
        if method == "career":
            return {"status": "dry_filled" if dry else "no_form",
                    "submission_attempted": False, "submission_confirmed": False}
        return {"status": "error", "http_status": 403, "reason_code": "access_denied",
                "reason": "Naukri returned HTTP 403 Access Denied.", "submission_attempted": False,
                "submission_confirmed": False}

    queued = selected_apply.enqueue(candidate, ids, dry)
    out = selected_apply.run(queued["task_id"], profile=candidate, session_ok=lambda *a: True,
                             execute=execute, emit=lambda *a, **k: None)
    assert calls == [("naukri", POST), ("career", ATS)]
    assert bool(autopilot.platform_blocked("naukri")) is (not dry)
    assert out["applied"] == out["cancelled"] == 0
    assert all(r["submission_attempted"] is False for r in out["results"])
    items = {r["job_id"]: r for r in review_inbox.items()}
    for i in ids[:2]:
        item = items[i]
        assert item["need"] == "company_site" and item["handoff_url"] == item["url"]
        assert "nothing was sent" in item["reason"].lower()
    with core.db() as db:
        assert selected_apply._used_today(db) == 0
    assert review_inbox.act("mark_applied", [ids[0]])["done"] == [ids[0]]
    assert ids[0] not in {r["job_id"] for r in review_inbox.items()}
    assert "error" in selected_apply.enqueue(candidate, [ids[0]], dry)


@pytest.mark.parametrize("failure", [
    {"reason_code": "navigation_failed", "network_error": "ERR_HTTP2_PROTOCOL_ERROR"},
    {"reason_code": "navigation_failed", "network_error": "ERR_CONNECTION_TIMED_OUT"},
    {"reason_code": "navigation_stalled", "last_stage": "navigation"},
])
@pytest.mark.parametrize("dry", [True, False])
def test_naukri_transport_failure_stops_batch_and_preserves_phone_handoffs(candidate, monkeypatch, dry, failure):
    ids = [posting(location="Chennai"), posting(url=POST + "2", location="Mumbai"), posting(DESC, url=POST + "3", company="Acme Ltd")]
    intercept_ats(monkeypatch)
    calls = []

    def execute(job, method, preview):
        calls.append((method, job["url"]))
        if method == "career":
            return {"status": "dry_filled" if dry else "no_form",
                    "submission_attempted": False, "submission_confirmed": False}
        return {"status": "error", **failure, "reason": "Naukri navigation failed",
                "submission_attempted": False, "submission_confirmed": False}

    queued = selected_apply.enqueue(candidate, ids, dry)
    out = selected_apply.run(queued["task_id"], profile=candidate, session_ok=lambda *a: True,
                             execute=execute, emit=lambda *a, **k: None)

    assert calls == [("naukri", POST), ("career", ATS)]
    assert not autopilot.platform_blocked("naukri")  # a network failure is not a refusal: the next run tries again
    assert out["applied"] == out["cancelled"] == 0
    items = {r["job_id"]: r for r in review_inbox.items()}
    for jid in ids[:2]:
        item = items[jid]
        assert item["need"] == "company_site" and item["handoff_url"] == item["url"]
        assert "nothing was sent" in item["reason"].lower()


def test_stale_or_unsafe_apply_url_is_not_the_phone_destination(candidate):
    jid = posting()
    with core.db() as db:
        db.execute("UPDATE jobs SET apply_url=?,resolve_note='Review suggested employer URL' WHERE id=?",
                   ("https://unrelated.invalid/test", jid))
    worker(candidate, selected_apply.enqueue(candidate, [jid], True),
           lambda *a: {"status": "error", "reason_code": "access_denied", "submission_attempted": False,
                       "submission_confirmed": False})
    [item] = review_inbox.items()
    assert item["handoff_url"] == item["url"] == POST
    assert not item["apply_url"] or item["apply_url"] == POST


def test_autopilot_uses_the_public_employer_route_without_touching_a_blocked_board(candidate, monkeypatch):
    jid = posting(DESC)
    posting(url=POST + "2")
    autopilot.block_platform("naukri", 1, "HTTP 403 Access Denied")
    monkeypatch.setattr(session_check, "gate", forbidden)
    selected = []

    def enqueue(profile, ids, dry):
        selected.extend(ids)
        return {"jobs": len(ids), "run_id": "test"}

    monkeypatch.setattr(selected_apply, "enqueue", enqueue)
    monkeypatch.setattr(core, "run_status", lambda *a: {"state": "ok", "application_outcomes": [{"status": "dry_filled"}]})
    autopilot.apply_platform(candidate, autopilot.cfg(candidate), "naukri", True)
    assert selected == [jid]


def test_new_discovery_cards_are_phone_only_and_deduplicated(candidate, monkeypatch):
    import naukri_routes
    card = {"url": POST + "?src=list", "title": "DevOps Engineer", "company": "Acme", "location": "Pune"}
    monkeypatch.setenv("JOBHUB_RUN_ID", "discovery-fixture")
    assert naukri_routes.save_for_review(card, candidate)
    assert not naukri_routes.save_for_review({**card, "url": POST}, candidate)
    assert not naukri_routes.save_for_review({**card, "url": POST+"2", "title": "Senior DevOps"}, candidate)
    assert not naukri_routes.save_for_review({**card, "url": POST.replace("naukri.com", "naukri.com.invalid")}, candidate)
    [item] = review_inbox.items()
    assert item["handoff_url"] == POST and item["title"] == card["title"]
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "blocked"
        assert db.execute("SELECT run_id FROM application_tasks").fetchone()[0] == "discovery-fixture"
        assert not db.execute("SELECT * FROM applications").fetchall()
    review_inbox.act("skip", [item["job_id"]])
    assert not naukri_routes.save_for_review(card, candidate)
    assert review_inbox.items() == []


def test_known_or_uncertain_postings_do_not_get_covered_by_a_new_handoff(candidate):
    import naukri_routes
    jid = posting(status="form_unconfirmed")
    card = {"url": POST, "title": "DevOps Engineer", "company": "Acme", "location": "Pune"}
    assert not naukri_routes.save_for_review(card, candidate)
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "form_unconfirmed"
        assert not db.execute("SELECT * FROM application_tasks").fetchall()


@pytest.mark.parametrize("incident", ["timeout", "protocol", "rate_limit", "denied"])
def test_discovery_stops_at_first_network_failure_without_followup_probes(incident, monkeypatch, capsys):
    import obscura_client
    import naukri_discover
    from playwright.sync_api import Error, TimeoutError
    from unittest.mock import MagicMock

    page = MagicMock()
    if incident == "timeout":
        page.goto.side_effect = TimeoutError("Navigation timeout")
    elif incident == "protocol":
        page.goto.side_effect = Error("net::ERR_HTTP2_PROTOCOL_ERROR")
    else:
        page.goto.return_value = SimpleNamespace(status=429 if incident == "rate_limit" else 403)
    ctx = MagicMock(pages=[page])
    monkeypatch.setattr(naukri_discover, "sync_playwright", MagicMock())
    monkeypatch.setattr(obscura_client, "sync_obscura_context", lambda *a, **kw: ctx)
    naukri_discover.main({"queries": [["DevOps", "Pune"], ["Cloud", "Mumbai"]], "skip_urls": ["seen"]})
    output = capsys.readouterr().out
    assert page.goto.call_count == 1 and page.goto.call_args.kwargs["timeout"] <= 25000
    assert ctx.close.call_count == 1 and page.wait_for_timeout.call_count == 0
    assert output.count("BLOCKED ") == 1
    assert "JOB " not in output and "REVIEW " not in output
    if incident in ("timeout", "protocol"):
        assert "access denied" not in output and "403" not in output


def test_discovery_passes_display_and_never_pauses_on_timeout(candidate, monkeypatch):
    import subprocess

    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setattr(autopilot, "search_pairs", lambda *a: [("DevOps", "Pune")])
    calls = []

    def timeout(*a, **kw):
        calls.append(kw["env"].get("DISPLAY"))
        raise subprocess.TimeoutExpired("naukri_discover", 1)

    monkeypatch.setattr(autopilot.subprocess, "run", timeout)
    for _ in range(2):
        assert not autopilot.discover_naukri(candidate, autopilot.cfg(candidate), 2)
    assert calls == [":99", ":99"]  # the next run searches again
    assert not autopilot.platform_blocked("naukri_search")
    assert not autopilot.platform_blocked("naukri")


def test_discovery_keeps_cards_only_up_to_budget_on_refusal_and_stops(candidate, monkeypatch, capsys):
    import browser_runtime
    import obscura_client
    import naukri_discover
    from unittest.mock import MagicMock

    page = MagicMock()
    page.goto.side_effect = [SimpleNamespace(status=200), SimpleNamespace(status=403)]
    page.title.return_value = "Job search"
    cards = []
    for n in range(3):
        card = MagicMock()
        fields = {}
        for selector, text in [("a.title", "DevOps Engineer"), ("a.comp-name", f"Acme{n}"),
                               ("span.locWdth, li.location, span.loc", "Pune")]:
            field = MagicMock()
            field.inner_text.return_value = text
            field.get_attribute.return_value = POST + str(n)
            fields[selector] = field
        card.query_selector.side_effect = fields.get
        cards.append(card)
    page.query_selector_all.return_value = cards
    ctx = MagicMock(pages=[page])
    monkeypatch.setattr(naukri_discover, "chrome_major", lambda: "123")
    monkeypatch.setattr(naukri_discover, "sync_playwright", MagicMock())
    monkeypatch.setattr(obscura_client, "sync_obscura_context", lambda *a, **kw: ctx)
    naukri_discover.main({"queries": [["DevOps", "Pune"]], "pages": 1, "max_total": 2, "skip_urls": ["seen"]})
    output = capsys.readouterr().out
    assert page.goto.call_count == 2
    assert output.count("REVIEW ") == 2 and output.count("BLOCKED ") == 1 and "JOB " not in output
    assert ctx.close.call_count == 1
    monkeypatch.setattr(browser_runtime, "subprocess_browsers_path", lambda *a: "")
    monkeypatch.setattr(autopilot, "search_pairs", lambda *a: [("DevOps", "Pune")])
    monkeypatch.setattr(autopilot.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=output, stderr=""))
    assert autopilot.discover_naukri(candidate, autopilot.cfg(candidate), 2) == 2
    assert {item["handoff_url"] for item in review_inbox.items()} == {POST+"0", POST+"1"}
    assert autopilot.platform_blocked("naukri_search")


@pytest.mark.parametrize("failure", [
    "Page.goto: net::ERR_HTTP2_PROTOCOL_ERROR (INTERNAL_ERROR)",
    "Timeout 25000ms exceeded while navigating",
])
def test_discovery_transport_failure_stops_the_batch_without_retry(candidate, monkeypatch, capsys, failure):
    import obscura_client
    import naukri_discover
    from unittest.mock import MagicMock

    page = MagicMock()
    page.goto.side_effect = RuntimeError(failure)
    ctx = MagicMock(pages=[page])
    monkeypatch.setattr(naukri_discover, "chrome_major", lambda: "123")
    monkeypatch.setattr(naukri_discover, "sync_playwright", MagicMock())
    monkeypatch.setattr(obscura_client, "sync_obscura_context", lambda *a, **kw: ctx)

    naukri_discover.main({"queries": [["DevOps", "Pune"], ["DevOps", "Mumbai"]],
                          "pages": 1, "max_total": 2, "skip_urls": ["seen"]})

    output = capsys.readouterr().out
    assert page.goto.call_count == 1
    assert "BLOCKED naukri" in output
    assert ctx.close.call_count == 1


def test_discovery_subprocess_timeout_preserves_partial_handoffs_without_a_pause(candidate, monkeypatch):
    import subprocess
    import browser_runtime

    card = {"url": POST, "title": "DevOps Engineer", "company": "Acme", "location": "Pune"}
    partial = "REVIEW " + json.dumps(card) + "\n"
    monkeypatch.setattr(autopilot, "search_pairs", lambda *a: [("DevOps", "Pune")])
    monkeypatch.setattr(browser_runtime, "subprocess_browsers_path", lambda *a: "")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"], output=partial)

    monkeypatch.setattr(autopilot.subprocess, "run", timeout)
    assert autopilot.discover_naukri(candidate, autopilot.cfg(candidate), 2) == 1
    assert review_inbox.items()[0]["handoff_url"] == POST
    assert not autopilot.platform_blocked("naukri_search")


def test_preverified_link_gets_its_full_employer_timeout_even_after_queue(candidate, monkeypatch):
    jid = posting()
    candidate["limits"].update(naukri_job_timeout_sec=5, apply_job_timeout_sec=100)
    queued = selected_apply.enqueue(candidate, [jid], True)
    with core.db() as db:
        db.execute("UPDATE jobs SET apply_url=?, resolve_note='verified explicit employer application link' WHERE id=?",
                   (ATS, jid))
    limits = []

    def within(ends, fn, job, method, dry):
        limits.append(ends - selected_apply.time.monotonic())
        assert method == "career" and job["url"] == ATS and dry
        return {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False}

    monkeypatch.setattr(selected_apply, "_within", within)
    out = worker(candidate, queued)
    assert len(limits) == 1 and 95 <= limits[0] <= 100 and out["previewed"] == 1


def test_employer_route_disabled_never_contacts_paused_board(candidate):
    jid = posting(DESC)
    candidate["autopilot"]["career_apply"] = False
    autopilot.block_platform("naukri", 1, "HTTP 403")
    queued = selected_apply.enqueue(candidate, [jid], True)
    assert not queued.get("routes")


def test_prevent_employer_transfer_after_stop(candidate, monkeypatch):
    jid = posting(DESC)
    queued = selected_apply.enqueue(candidate, [jid], True)
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    out = worker(candidate, queued)
    assert out["cancelled"] == 1


def test_guarded_employer_route_never_charges_for_a_second_copy(candidate, monkeypatch):
    jid = posting(DESC)
    intercept_ats(monkeypatch)
    with core.db() as db:
        db.execute("INSERT INTO applications(url,platform,status,at) VALUES(?,'career','unconfirmed',?)",
                   (ATS, core.now_iso()))
    out = worker(candidate, selected_apply.enqueue(candidate, [jid], True))
    assert out["results"][0]["status"] == "unresolved"
    assert "unconfirmed" in out["results"][0]["reason"]
    assert not review_inbox.items()[0].get("handoff_url")


def test_no_phone_handoff_after_captcha_on_a_possible_send(candidate):
    jid = posting()
    queued = selected_apply.enqueue(candidate, [jid], True)
    out = worker(candidate, queued, lambda *a: {
        "status": "error", "reason_code": "access_denied", "http_status": 403,
        "submission_attempted": True, "submission_confirmed": False,
    })
    assert out["results"][0]["state"] == "form_unconfirmed"
    assert review_inbox.items()[0]["need"] == "check_sent"
    assert not autopilot.platform_blocked("naukri")


def test_hard_403_with_an_actual_human_challenge_stays_a_challenge(candidate, monkeypatch):
    monkeypatch.setattr(browser, "_blockers", lambda p: {"denied": True, "challenge": True})
    page = SimpleNamespace(goto=lambda *a, **kw: SimpleNamespace(status=403), url=POST)
    result = {"submission_attempted": False, "submission_confirmed": False}
    assert not browser._navigate_initial(page, POST, result)
    assert result["reason_code"] == "human_verification"
    assert result["status"] == "captcha"


def test_discovery_retains_public_apply_control_for_later_verification(candidate, monkeypatch):
    import naukri_discover
    import naukri_routes
    card = {"url": POST, "title": "DevOps Engineer", "company": "Acme", "location": "Pune"}
    page = SimpleNamespace(url=POST)
    monkeypatch.setattr(browser, "_buttons", lambda page: [{"tag": "a"}])
    def passive(page, job, buttons, **kwargs):
        assert kwargs["platform"] == "naukri" and kwargs["dry"] is True
        assert not kwargs.get("ctx")
        return ATS + "?utm_campaign=public"

    monkeypatch.setattr(browser, "_external_route", passive)
    description = naukri_discover.with_employer_link(page, card, "Cloud platform team.")
    assert naukri_routes.advertised_ats({**card, "description": description}) == ATS
    # The link is evidence for the worker, never a stored, trusted apply_url.
    assert "apply_url" not in card
    assert naukri_discover.with_employer_link(page, card, DESC) == DESC
    monkeypatch.setattr(browser, "_external_route", lambda *args, **kwargs: "https://example.invalid/careers")
    assert naukri_discover.with_employer_link(page, card, "Cloud platform team.") == "Cloud platform team."


@pytest.mark.parametrize("link", [
    "https://jobs.lever.co/acme/50a49303-40b1-4f89-aa9b-cd662c55df81/apply",
    "https://jobs.ashbyhq.com/acme/50a49303-40b1-4f89-aa9b-cd662c55df81",
    "https://acme.wd3.myworkdayjobs.com/en-US/Careers/job/Pune/DevOps-Engineer_R123",
    "https://boards.greenhouse.io/acme/jobs/98765",
])
def test_explicit_apply_links_cover_supported_public_job_hosts(link):
    import naukri_routes
    job = {"url": POST, "title": "DevOps Engineer", "company": "Acme",
           "description": f"Cloud team.\n[Apply now]({link})"}
    assert naukri_routes.advertised_ats(job) == link
    assert not naukri_routes.advertised_ats({**job, "url": "https://www.linkedin.com/jobs/view/123"})


@pytest.mark.parametrize("dry", [True, False])
def test_new_selection_during_denial_goes_directly_to_phone(candidate, dry):
    import naukri_routes
    autopilot.block_platform("naukri", 1, naukri_routes.DENIED)
    jid = posting()
    out = worker(candidate, selected_apply.enqueue(candidate, [jid], dry))
    assert out["needs_review"] == 1 and not out["applied"]
    [item] = review_inbox.items()
    assert item["job_id"] == jid and item["handoff_url"] == POST
    assert item["need"] == "company_site"
    assert "error" in selected_apply.enqueue(candidate, [jid], dry)
    with core.db() as db:
        assert selected_apply._used_today(db) == 0


@pytest.mark.parametrize("reason", ["Rate limited", "Sign in required", "HTTP 403", "CAPTCHA"])
def test_other_pauses_do_not_create_a_phone_handoff(candidate, reason):
    autopilot.block_platform("naukri", 1, reason)
    assert "error" in selected_apply.enqueue(candidate, [posting()], True)
    assert not review_inbox.items()


@pytest.mark.parametrize("gate", ["busy", "career_cap", "run_cap", "retry", "stop"])
def test_employer_gate_never_prompts_a_second_application(candidate, monkeypatch, gate):
    jid = posting(DESC)
    queued = selected_apply.enqueue(candidate, [jid], False)
    lookups = intercept_ats(monkeypatch)
    if gate == "busy":
        other = posting(url=POST + "8", company="Different Company", location="Mumbai")
        with core.db() as db:
            now = core.now_iso()
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at) VALUES('other',?,'other-run','career',?,0,"
                       "'running','scored',?,?)", (other, ATS, now, now))
    elif gate == "career_cap":
        monkeypatch.setattr(selected_apply, "career_cap_available", lambda *a, **k: False)
    elif gate == "retry":
        selected_apply.remember_route("career", ATS, False, {"status": "error", "reason_code": "access_denied",
                                                             "submission_attempted": False})
    elif gate == "stop":
        monkeypatch.setattr(autopilot, "stopped", lambda: bool(lookups))
    out = selected_apply.run(queued["task_id"], profile=candidate, session_ok=forbidden,
                             execute=forbidden, emit=lambda *a, **kw: None,
                             career_reserved=3 if gate == "run_cap" else 0)
    assert out["cancelled"] == 1, out["results"]
    assert not any(i.get("handoff_url") for i in review_inbox.items())
    with core.db() as db:
        assert not db.execute("SELECT 1 FROM applications").fetchone()
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "scored"


def test_discovery_timeout_preserves_specific_blocked_reason_and_reports_timed_out(candidate, monkeypatch):
    import subprocess
    import browser_runtime

    monkeypatch.setattr(autopilot, "search_pairs", lambda *a: [("DevOps", "Pune")])
    monkeypatch.setattr(browser_runtime, "subprocess_browsers_path", lambda *a: "")

    def timeout_with_denied(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"], output="BLOCKED naukri access denied\n")

    monkeypatch.setattr(autopilot.subprocess, "run", timeout_with_denied)
    autopilot.discover_naukri(candidate, autopilot.cfg(candidate), 2)
    assert "access denied" in autopilot.platform_blocked("naukri_search").lower()

    with core.db() as db:
        db.execute("DELETE FROM platform_state")
    autopilot.block_platform("naukri_search", 6, "BLOCKED naukri navigation timeout")
    assert not autopilot.platform_blocked("naukri_search")  # reported in the run, but not a pause
    monkeypatch.setattr(core, "load_profile", lambda: candidate)
    monkeypatch.setattr(autopilot, "discover_naukri", lambda *a: 0)
    monkeypatch.setattr(autopilot, "score_new", lambda *a: {"scored": 0, "skipped": 0})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda: 0)
    res = autopilot.run({"platforms": ["naukri"], "discover": True, "apply": False, "email": False,
                         "career": False, "careerops": False, "form": False})
    assert res["naukri_search_paused"] == "timed out"
