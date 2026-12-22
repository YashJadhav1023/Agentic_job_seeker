"""Regression tests for live QA fixes:
1. Non-recruiting / opt-out / privacy / compliance email filtering in extraction, autopilot, and send_email.
2. Clearing stale login-reason cooldowns and session_check cache on fresh sign-in (keeping non-login cooldowns).
3. Self-healing LinkedIn resume upload block when cards are reduced or 6h backoff expires (and legacy meta backfill).
   A changed PDF bytes value alone must stay blocked.
"""
import hashlib
import time
import pytest


def test_junk_email_filters_opt_out_privacy_compliance_and_allows_recruiting():
    import contacts

    blocked = [
        "opt.out@logicmonitor.com",
        "optout@acme.com",
        "opt-out@acme.com",
        "opt_out@acme.com",
        "candidate-privacy@tracelink.com",
        "privacy@convictionhr.com",
        "eeo.compliance@spglobal.com",
        "noreply-jobs@acme.com",
        "no_reply@acme.com",
        "no.reply@acme.com",
        "do-not-reply@acme.com",
        "do_not_reply@acme.com",
        "mailer_daemon@acme.com",
        "jobs+unsubscribe@acme.com",
        "dpo@acme.com",
        "gdpr@acme.com",
        "legal@acme.com",
        "security@acme.com",
        "bounces@acme.com",
    ]
    allowed = [
        "hr@acme.com",
        "careers@legalzoom.com",
        "jobs.india@acme.com",
        "talent.acquisition@acme.com",
        "peopleops@acme.com",
        "recruiter@acme.com",
        "deepak.sharma@acme.com",
        "optima@acme.com",
        "security.recruiting@acme.com",
        "legal.careers@acme.com",
        "compliance.hiring@acme.com",
    ]
    for addr in blocked:
        assert contacts.is_junk_email(addr), f"expected junk: {addr}"
    for addr in allowed:
        assert not contacts.is_junk_email(addr), f"expected allowed: {addr}"

    extracted = contacts.extract_emails(" ".join(blocked + allowed))
    assert extracted == allowed


def test_fresh_valid_contact_rejects_junk_even_if_cached_valid(tmp_path, monkeypatch):
    import autopilot
    import core

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    with core.db() as db:
        db.execute(
            "INSERT OR REPLACE INTO email_checks(email, result, checked_at) VALUES(?,?,?)",
            ("opt.out@logicmonitor.com", "valid", core.now_iso()),
        )
    assert autopilot.fresh_valid_contact("opt.out@logicmonitor.com") is False


def test_smtp_probe_and_eligible_contacts_and_dry_run_reject_non_prefix_junk(tmp_path, monkeypatch):
    import contacts
    import core
    import server_outreach as outreach
    import socket

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(contacts, "mx_hosts", lambda _d: ["mail.acme.com"])
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", False)
    monkeypatch.setattr(socket, "gethostbyname", lambda _h: "127.0.0.1")
    for addr in ("candidate-privacy@acme.com", "jobs+unsubscribe@acme.com", "jobs-noreply@acme.com"):
        assert contacts.smtp_probe(addr, "me@acme.com") == "invalid", addr

    # Cached-valid junk row in hr_contacts must be skipped by eligible_contacts.
    with core.db() as db:
        db.execute(
            "INSERT INTO hr_contacts(email, domain, company, confidence, status, found_at) VALUES(?,?,?,?,?,?)",
            ("opt.out@logicmonitor.com", "logicmonitor.com", "LogicMonitor", "high", "new", core.now_iso()),
        )
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "valid")
    profile = {"hr_outreach": {"gmail_user": "me@acme.com", "min_confidence": "low", "one_email_per_company_days": 60}}
    diag = {"examined": 0, "eligible": 0, "excluded": {}}
    assert core.eligible_contacts(profile, 5, diag) == []
    assert diag["excluded"].get("non_recruiting") == 1

    # Dry-run send_email must also reject junk recipients.
    monkeypatch.setattr(core, "load_profile", lambda: {
        **profile,
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
    })
    res = outreach.send_email({"to": "opt.out@logicmonitor.com", "subject": "Hi", "body": "Body", "dry_run": True})
    assert "error" in res and "not a recruiting contact" in res["error"]


def test_dispatch_outreach_rejects_opt_out_before_gmail_send(tmp_path, monkeypatch):
    import core

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: sent.append(a))
    profile = {"hr_outreach": {"max_emails_per_day": 10, "one_email_per_company_days": 60}}
    with pytest.raises(core.EmailRejected, match="not a recruiting contact"):
        core.dispatch_outreach(profile, "opt.out@logicmonitor.com", "Subject", "Body")
    assert sent == []


def test_login_helper_clears_only_login_cooldown_and_session_cache(tmp_path, monkeypatch):
    import core
    import login_helper

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    with core.db() as db:
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("linkedin", "2099-01-01T00:00:00", "Link or refresh your Linkedin account, then retry this posting."),
        )
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("naukri", "2099-01-01T00:00:00", "rate limit reached"),
        )
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("indeed", "2099-01-01T00:00:00", "captcha required"),
        )
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("linkedin_wall", "2099-01-01T00:00:00", "needs an account / login"),
        )
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("linkedin_bare", "2099-01-01T00:00:00", "login"),
        )
        db.execute(
            "INSERT INTO platform_state(platform, blocked_until, reason) VALUES(?,?,?)",
            ("linkedin_other", "2099-01-01T00:00:00", "account login throttled by rate limit"),
        )
    core.kv_set("session_check:linkedin", {"state": "ok", "checked_at": 1})
    core.kv_set("session_check:naukri", {"state": "ok", "checked_at": 1})

    login_helper._clear_login_block("linkedin")
    login_helper._clear_login_block("naukri")
    login_helper._clear_login_block("indeed")
    login_helper._clear_login_block("linkedin_wall")
    login_helper._clear_login_block("linkedin_bare")
    login_helper._clear_login_block("linkedin_other")

    with core.db() as db:
        rows = {r[0]: r[1] for r in db.execute("SELECT platform, reason FROM platform_state").fetchall()}
    assert "linkedin" not in rows
    assert "linkedin_wall" not in rows
    assert "linkedin_bare" not in rows
    assert rows["linkedin_other"] == "account login throttled by rate limit"
    assert rows["naukri"] == "rate limit reached"
    assert rows["indeed"] == "captcha required"
    assert core.kv_get("session_check:linkedin") is None
    assert core.kv_get("session_check:naukri") is None


def test_linkedin_resume_block_recovery_conditions(tmp_path, monkeypatch):
    """When blocked_meta shows fewer cards or >=6h elapsed, upload retries and clears the block;
    a changed PDF alone stays blocked (preserving the account-side refusal guard)."""
    import career_apply_browser as cb
    import core
    import browser_runtime
    from playwright.sync_api import sync_playwright

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    resume_path = tmp_path / "Resume_Yash_2.pdf"
    pdf_bytes = b"%PDF-1.4 test resume bytes"
    resume_path.write_bytes(pdf_bytes)
    resume = {"first": "Yash", "last": "Jadhav", "resume_path": str(resume_path)}
    digest = hashlib.sha256(pdf_bytes).hexdigest()

    page_html = """
    <div role="dialog" aria-label="Apply to Acme">
      <div id="cards">
        <div>
          <input type="radio" name="r" id="r1" value="doc-1" aria-label="Old_Resume.pdf">
          <label for="r1">Old_Resume.pdf</label>
        </div>
      </div>
      <button type="button" onclick="window.attempts++">Upload resume</button>
      <input type="file" id="li-file" aria-label="Upload resume" onchange="addNew()">
      <script>
        window.attempts = 0;
        function addNew() {
          window.attempts++;
          const c = document.getElementById('cards');
          const d = document.createElement('div');
          d.innerHTML = '<input type="radio" name="r" id="r2" value="doc-2" aria-label="Yash_Jadhav_Resume.pdf" checked><label for="r2">Yash_Jadhav_Resume.pdf</label>';
          document.querySelectorAll('input[type=radio]').forEach(x => x.checked = false);
          c.appendChild(d);
        }
      </script>
    </div>
    """

    page_html_file_only = page_html.replace('<button type="button" onclick="window.attempts++">Upload resume</button>', "")

    cases = [
        ("fewer_cards", {"card_count": 3, "at": time.time()}),
        ("backoff_elapsed", {"card_count": 1, "at": time.time() - 7 * 3600}),
    ]
    with sync_playwright() as p:
        exe = browser_runtime.executable(p)
        browser = p.chromium.launch(executable_path=exe, headless=True)
        try:
            for label, bmeta in cases:
                core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
                core.kv_set("linkedin_resume_upload_blocked_meta", {"sha256": digest, **bmeta})
                core.kv_set("linkedin_resume_card", {})
                core.kv_set("linkedin_resume_sha256", "")
                page = browser.new_page()
                try:
                    page.set_content(page_html_file_only)
                    result = {}
                    ok = cb._linkedin_resume_step(page, resume, False, result)
                    assert ok is True, f"{label} failed: {result}"
                    assert result["resume_action"] == "uploaded", f"{label}: {result}"
                    assert core.kv_get("linkedin_resume_upload_blocked") == "", label
                    assert core.kv_get("linkedin_resume_upload_blocked_meta") == {}, label
                finally:
                    page.close()

            # Still blocked when none of the recovery conditions hold (even if PDF bytes differ).
            core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
            core.kv_set("linkedin_resume_upload_blocked_meta", {"sha256": "older-sha", "card_count": 1, "at": time.time()})
            core.kv_set("linkedin_resume_card", {})
            core.kv_set("linkedin_resume_sha256", "")
            page = browser.new_page()
            try:
                page.set_content(page_html_file_only)
                result = {}
                assert cb._linkedin_resume_step(page, resume, False, result) is False
                assert "refused a resume upload earlier" in result["reason"]
                assert page.evaluate("window.attempts") == 0
            finally:
                page.close()

            # Legacy plain-string block without metadata lazily backfills card_count and at.
            core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
            core.kv_set("linkedin_resume_upload_blocked_meta", {})
            core.kv_set("linkedin_resume_card", {})
            core.kv_set("linkedin_resume_sha256", "")
            page = browser.new_page()
            try:
                page.set_content(page_html_file_only)
                result = {}
                assert cb._linkedin_resume_step(page, resume, False, result) is False
                backfilled = core.kv_get("linkedin_resume_upload_blocked_meta", {})
                assert backfilled.get("card_count") == 1
                assert isinstance(backfilled.get("at"), (int, float))
                assert backfilled.get("sha256") == digest
            finally:
                page.close()
        finally:
            browser.close()
