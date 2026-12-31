"""Synthetic Naukri discovery checks. No real sign-in, inbox, web request or application."""
from email.message import EmailMessage
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import autopilot
import core
import jobspy_tool
import naukri_discover

PROFILE = {"search": {"keywords": ["DevOps"], "locations": ["Pune"],
                      "title_include": "devops|cloud", "title_exclude": "senior"},
           "autopilot": {"company_blocklist": ["excluded"]},
           "hr_outreach": {"gmail_user": "synthetic"}}
LINK = "https://www.naukri.com/job-listings-devops-engineer-example-pune-12345"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(core, "read_secret", lambda name: "fixture")
    monkeypatch.setattr(autopilot, "stopped", lambda: False)


def test_cooldown_applies_to_mixed_and_naukri_only_jobspy_calls():
    autopilot.block_platform("naukri_search", 6, "BLOCKED naukri access denied")
    scrape = MagicMock(return_value=[{"site": "indeed", "title": "Cloud Engineer"}])
    result = jobspy_tool.multi_board_search({"sites": ["naukri", "indeed"]}, scrape=scrape)
    assert scrape.call_args.kwargs["site_name"] == ["indeed"]
    assert result["count"] == 1 and result["search_status"] == "partial"
    assert result["errors"][0]["site"] == "naukri"
    result = jobspy_tool.multi_board_search({"sites": ["naukri"]}, scrape=scrape)
    assert scrape.call_count == 1
    assert result["search_status"] == "failed" and not result["jobs"]
    assert "cooldown" in result["errors"][0]["error"]


def test_browser_allows_rendered_results_without_waiting_for_unrelated_scripts():
    page = MagicMock()
    page.goto.return_value = SimpleNamespace(status=200)
    page.title.return_value = "Jobs"
    assert not naukri_discover._visit(page, "https://www.naukri.com/cloud-jobs", 1)
    assert page.goto.call_args.kwargs["wait_until"] == "commit"
    page.wait_for_function.assert_called_once()
    assert page.goto.call_count == 1


@pytest.mark.parametrize("status,reason", [(403, "access denied"), (429, "rate limited"),
                                            (503, "service unavailable")])
def test_denials_stop_before_waiting_or_retrying(status, reason):
    page = MagicMock()
    page.goto.return_value = SimpleNamespace(status=status)
    assert naukri_discover._visit(page, "https://www.naukri.com/cloud-jobs", 1) == reason
    page.wait_for_function.assert_not_called()
    assert page.goto.call_count == 1


def test_render_timeout_does_not_retry_or_assume_success():
    page = MagicMock()
    page.goto.return_value = SimpleNamespace(status=200)
    page.title.return_value = "Jobs"
    page.wait_for_function.side_effect = TimeoutError()
    assert naukri_discover._visit(page, "https://www.naukri.com/cloud-jobs", 1) == "navigation timeout"
    assert page.goto.call_count == 1


def test_alerts_only_mode_is_persistent_and_leaves_board_cooldown_intact(monkeypatch):
    import naukri_alerts as alerts
    monkeypatch.setattr(autopilot.subprocess, "run", lambda *a, **k: pytest.fail("browser started"))
    autopilot.block_platform("naukri_search", 6, "access denied")
    alerts.configure(PROFILE, True)
    assert alerts.status(PROFILE)["enabled"]
    assert not autopilot.discover_naukri(PROFILE, autopilot.cfg(PROFILE), 1)
    assert autopilot.platform_blocked("naukri_search") == "access denied"
    with core.db() as db:
        db.execute("UPDATE platform_state SET blocked_until='' WHERE platform='naukri_search'")
    assert not autopilot.discover_naukri(PROFILE, autopilot.cfg(PROFILE), 1)
    scrape = MagicMock()
    jobspy_tool.multi_board_search({"sites": ["naukri"]}, scrape=scrape)
    scrape.assert_not_called()
    alerts.configure(PROFILE, False)
    assert not alerts.status(PROFILE)["enabled"]
    assert not autopilot.platform_blocked("naukri")


def alert(body, *, domain="naukri.com", auth="pass", html=False):
    msg = EmailMessage()
    msg["From"] = "alerts" + chr(64) + domain
    msg["Authentication-Results"] = f"mx.google.com; dmarc={auth} header.from={domain}"
    msg["Subject"] = "Job alert"
    msg.set_content(body, subtype="html" if html else "plain")
    return msg.as_bytes()


def mailbox(*messages):
    m = MagicMock()
    m.select.return_value = ("OK", [b"1"])
    def uid(command, *args):
        if command.lower() == "search":
            return "OK", [b" ".join(str(i).encode() for i in range(1, len(messages) + 1))]
        assert command.lower() == "fetch" and "BODY.PEEK[]" in args[1]
        return "OK", [(b"message", messages[int(args[0]) - 1])]
    m.uid.side_effect = uid
    return m


def test_read_only_import_is_private_deduplicated_and_phone_only(monkeypatch):
    import naukri_alerts as alerts
    import review_inbox
    m = mailbox(alert(f'<a href="{LINK}?tracking=private">Read</a>', html=True),
                alert(f"Daily jobs\n{LINK}#tracking\n{LINK}?tracking=private"))
    alerts.configure(PROFILE, True)
    assert alerts.sync(PROFILE, 4, factory=lambda: m)["saved"] == 1
    assert alerts.sync(PROFILE, 4, factory=lambda: m)["saved"] == 0
    m.select.assert_called_with("INBOX", readonly=True)
    assert m.logout.call_count == 2
    with core.db() as db:
        row = db.execute("SELECT * FROM jobs").fetchone()
        assert row["status"] == "blocked" and row["url"] == LINK
        task = db.execute("SELECT * FROM application_tasks").fetchone()
        assert task["state"] == "needs_review" and task["dry_run"]
        assert not json.loads(task["result"])["submission_attempted"]
        assert "403" not in task["result"] and "private" not in task["result"]
        assert not db.execute("SELECT 1 FROM applications").fetchone()
    assert any(item.get("handoff_url") == LINK for item in review_inbox.items())


def test_rejects_spoofs_redirects_attachments_and_unrelated_roles():
    import naukri_alerts as alerts
    msgs = [alert(LINK, domain="naukri.com.invalid"), alert(LINK, auth="fail"),
            alert("https://tracker.invalid/?to=" + LINK),
            alert(LINK.replace("www.", "not-")), alert(LINK.replace("devops", "senior-devops")),
            alert(LINK.replace("example", "excluded")), alert(LINK.replace("devops", "teacher"))]
    attach = EmailMessage()
    attach["From"] = "alerts" + chr(64) + "naukri.com"
    attach["Authentication-Results"] = "mx.google.com; dmarc=pass header.from=naukri.com"
    attach.set_content("No jobs")
    attach.add_attachment(LINK, subtype="plain", filename="listing.txt")
    alerts.configure(PROFILE, True)
    out = alerts.sync(PROFILE, 10, factory=lambda: mailbox(*msgs, attach.as_bytes()))
    assert out["saved"] == 0
    with core.db() as db:
        assert not db.execute("SELECT 1 FROM jobs").fetchone()


def test_no_mail_access_without_opt_in_with_stop_or_zero_budget(monkeypatch):
    import naukri_alerts as alerts
    never = MagicMock(side_effect=AssertionError("mailbox opened"))
    assert alerts.sync(PROFILE, 2, factory=never)["saved"] == 0
    alerts.configure(PROFILE, True)
    assert alerts.sync(PROFILE, 0, factory=never)["saved"] == 0
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    assert alerts.sync(PROFILE, 2, factory=never)["saved"] == 0
    never.assert_not_called()


def test_autopilot_fetches_alerts_even_during_pause_and_does_not_start_board(monkeypatch):
    import naukri_alerts as alerts
    alerts.configure(PROFILE, True)
    autopilot.block_platform("naukri_search", 6, "BLOCKED naukri access denied")
    monkeypatch.setattr(autopilot, "discover_naukri", lambda *a: pytest.fail("board started"))
    monkeypatch.setattr(autopilot, "score_new", lambda *a: {"scored": 0, "skipped": 0})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda: 0)
    m = mailbox(alert(LINK), alert(LINK.replace("12345", "98765")))
    monkeypatch.setattr(alerts.imaplib, "IMAP4_SSL", lambda *a, **k: m)
    result = autopilot.run({"platforms": ["naukri"], "max_discover": 1, "apply": False, "email": False,
                            "career": False, "posts": False, "careerops": False, "form": False})
    assert result["discovered"]["naukri"] == 1
    assert result["naukri_alerts"]["saved"] == 1
    assert autopilot.platform_blocked("naukri_search")
    assert not autopilot.platform_blocked("linkedin_search")


def test_account_change_and_unavailable_mail_never_reenable_web(monkeypatch):
    import naukri_alerts as alerts
    alerts.configure(PROFILE, True)
    changed = {**PROFILE, "hr_outreach": {"gmail_user": "other"}}
    never = MagicMock()
    assert alerts.status(changed)["account_changed"]
    assert alerts.sync(changed, 3, factory=never)["status"] == "setup_required"
    never.assert_not_called()
    m = mailbox()
    m.login.side_effect = OSError("private login failure")
    result = alerts.sync(PROFILE, 4, factory=lambda: m)
    assert result["status"] == "unavailable"
    assert "private" not in json.dumps(alerts.status(PROFILE))
    m.logout.assert_called_once()
    monkeypatch.setattr(core, "read_secret", lambda name: None)
    assert alerts.sync(PROFILE, 4, factory=never)["status"] == "setup_required"
    assert autopilot.naukri_search_hold()
    assert not alerts.configure(PROFILE, False)["enabled"]
    assert not autopilot.naukri_search_hold()
    with pytest.raises(ValueError):
        alerts.configure(PROFILE, True)


def test_limits_size_sender_window_and_duplicate_job_ids():
    import naukri_alerts as alerts
    alerts.configure(PROFILE, True)
    different = LINK.replace("12345", "55555")
    forged = alert(different, auth="fail").replace(
        b"Subject:", b"Authentication-Results: mx.google.com; dmarc=pass header.from=naukri.com\nSubject:")
    valid = alert(LINK, domain="alerts.naukri.com").replace(
        b"dmarc=pass", b"dmarc=pass (p=NONE sp=NONE dis=NONE)")
    m = mailbox(alert(different), *([alert("no jobs")] * 15), forged, valid,
                alert(different) + b"x" * (513 * 1024),
                alert(LINK.replace("example", "another")), alert(LINK))
    result = alerts.sync(PROFILE, 8, factory=lambda: m)
    assert result["checked"] == 20 and result["saved"] == result["links"] == 1
    assert list(alerts._cards(valid))[0][0] == "12345"
    assert m.uid.call_args_list[0].args == (
        "search", None, "X-GM-RAW", '"from:(naukri.com) newer_than:3d"')
    assert m.uid.call_count == 21


def test_existing_scored_job_and_live_application_state_are_untouched():
    import naukri_alerts as alerts
    with core.db() as db:
        db.execute("INSERT INTO jobs(source,ext_id,url,title,company,status,found_at,updated_at) "
                   "VALUES('jobspy-naukri','nk-12345',?,'DevOps','Example','scored',?,?)",
                   (LINK, core.now_iso(), core.now_iso()))
    alerts.configure(PROFILE, True)
    m = mailbox(alert(LINK.replace("devops", "cloud")))
    assert alerts.sync(PROFILE, 2, factory=lambda: m)["saved"] == 0
    with core.db() as db:
        assert [row[0] for row in db.execute("SELECT status FROM jobs")] == ["scored"]
        assert not db.execute("SELECT 1 FROM application_tasks").fetchone()


def test_stop_in_flight_prevents_writes_and_more_reads(monkeypatch):
    import naukri_alerts as alerts
    alerts.configure(PROFILE, True)
    m = mailbox(alert(LINK), alert(LINK))
    monkeypatch.setattr(autopilot, "stopped", lambda: m.uid.call_count >= 2)
    result = alerts.sync(PROFILE, 4, factory=lambda: m)
    assert result["saved"] == 0 and result["checked"] == 1 and result["status"] == "paused"
    m.logout.assert_called_once()


def test_each_digest_builds_one_index_and_budgets_only_new_matches(monkeypatch):
    import naukri_alerts as alerts
    import naukri_routes
    alerts.configure(PROFILE, True)
    assert alerts.sync(PROFILE, 1, factory=lambda: mailbox(alert(LINK)))["saved"] == 1
    index = MagicMock(wraps=naukri_routes.PostingIndex)
    monkeypatch.setattr(naukri_routes, "PostingIndex", index)
    body = "\n".join([LINK, LINK.replace("devops", "senior-devops").replace("12345", "1111"),
                      *(LINK.replace("12345", str(i)) for i in range(2001, 2031))])
    m = mailbox(alert(body))
    result = alerts.sync(PROFILE, 3, factory=lambda: m)
    assert result["saved"] == 3 and result["links"] == 32
    index.assert_called_once()
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT ext_id FROM jobs ORDER BY id")] == [
            "12345", "2001", "2002", "2003"]
        assert db.execute("SELECT COUNT(*) FROM application_tasks WHERE dry_run=1").fetchone()[0] == 4
        assert not db.execute("SELECT 1 FROM applications").fetchone()


def test_legacy_scanner_honours_search_hold_but_keeps_employer_route(monkeypatch):
    import naukri_routes
    import selected_apply
    import server
    profile = {**PROFILE, "limits": {"max_applies_per_run_per_platform": 1}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: pytest.fail("scanner started"))
    autopilot.block_platform("naukri_search", 6, "BLOCKED naukri access denied")
    assert "cooldown" in server.apply_jobs({"platform": "naukri", "dry_run": True})["error"]
    monkeypatch.setattr(naukri_routes, "employer_jobs", lambda *a: [1])
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: {"ids": ids})
    assert server.apply_jobs({"platform": "naukri", "dry_run": True}) == {"ids": [1]}


def test_banner_preserves_hold_without_claiming_an_ip_block():
    import naukri_alerts as alerts
    import server
    reason = "BLOCKED naukri navigation timeout"
    until = (autopilot.datetime.now() + autopilot.timedelta(hours=6)).isoformat()
    with core.db() as db:  # a pause saved by an older build: a timeout no longer creates one
        db.execute("INSERT INTO platform_state(platform,blocked_until,reason,at) VALUES('naukri_search',?,?,?)",
                   (until, reason, core.now_iso()))
    message = server._cooldown_display("naukri_search", reason)
    assert "took too long" in message and "Resumes" in message and "Naukri alerts" in message
    alerts.configure(PROFILE, True)
    assert "Gmail" in server._cooldown_display("naukri_search", reason)
    assert autopilot.platform_blocked("naukri_search") == reason
    assert server._cooldown_display("linkedin_search", reason) == reason


def test_alert_endpoints_require_auth_and_explicit_boolean(monkeypatch):
    from fastapi.testclient import TestClient
    import api
    import naukri_alerts as alerts
    monkeypatch.setenv("JOBHUB_API_TOKEN", "x" * 48)
    client = TestClient(api.create_app())
    path = "/api/v1/naukri-alerts"
    monkeypatch.setattr(api.lockout, "fail", lambda ip: None)
    assert client.get(path).status_code == 401
    assert client.put(path, json={"enabled": True}).status_code == 401
    assert client.post(path + "/sync").status_code == 401
    client.headers.update({"Authorization": "Bearer " + "x" * 48})
    assert not client.get(path).json()["enabled"]
    for invalid in (None, "true", 1, {}):
        assert client.put(path, json={"enabled": invalid}).status_code == 422
    m = mailbox(alert(LINK))
    monkeypatch.setattr(alerts.imaplib, "IMAP4_SSL", lambda *a, **k: m)
    assert client.post(path + "/sync").json()["status"] == "disabled"
    assert client.put(path, json={"enabled": True}).json()["enabled"]
    m.login.assert_not_called()
    assert client.post(path + "/sync").json()["saved"] == 1
    info = client.get(path)
    assert info.json()["last_sync"]["saved"] == 1
    assert all(s not in info.text for s in ("fixture", "synthetic", "job-listings"))
    assert not client.put(path, json={"enabled": False}).json()["enabled"]


def test_browser_visible_card_works_while_deferred_script_stalls(monkeypatch):
    from conftest import launch_chromium
    monkeypatch.setattr(naukri_discover, "NAVIGATION_TIMEOUT_MS", 2500)
    for browser in launch_chromium():
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(
            content_type="text/html",
            body='<script defer src="/stall.js"></script><article class="jobTuple">'
                 '<a class="title">Cloud Engineer</a></article>'
        ) if route.request.resource_type == "document" else None)
        try:
            assert not naukri_discover._visit(page, "https://fixture.invalid/listing", 10)
            assert page.locator("a.title").inner_text() == "Cloud Engineer"
            assert page.evaluate("performance.getEntriesByType('navigation')[0].domContentLoadedEventStart") == 0
        finally:
            page.close()
