"""Offline QA regressions; every transport and verification probe is synthetic."""
from email.message import EmailMessage
from unittest.mock import MagicMock

import pytest
import contacts
import core
import email_scanner as es
import server_outreach as outreach


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    profile = {
        "applicant": {"name": "Candidate", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": None, "notice_period_days": 0},
        "hr_outreach": {"gmail_user": "candidate@example.test", "min_confidence": "medium",
                        "max_emails_per_day": 10, "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
        "search": {"keywords": ["Engineer"]},
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
        "autopilot": {"send_window": None, "send_days": None},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "read_secret", lambda name: "fixture")
    return profile


def stop():
    (core.ROOT / "data" / "STOP").touch()


def test_positive_cache_is_invalidated_once_and_expired_rows_refreshed(p, monkeypatch):
    email = "hr@synthetic.test"
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,domain,confidence,status) VALUES(?,?,?,?)",
                   (email, "synthetic.test", "high", "new"))
        db.execute("INSERT INTO email_checks VALUES(?,?,?)", (email, "valid", core.now_iso()))
    monkeypatch.setattr(contacts, "reacher_check", lambda e: None)
    probe = MagicMock(return_value="valid")
    monkeypatch.setattr(contacts, "smtp_probe", probe)
    assert len(core.eligible_contacts(p, 1)) == 1
    assert len(core.eligible_contacts(p, 1)) == 1
    assert probe.call_count == 1
    with core.db() as db:
        db.execute("UPDATE email_checks SET checked_at='2020-01-01T00:00:00'")
    probe.return_value = "invalid"
    assert core.eligible_contacts(p, 1) == []
    assert probe.call_count == 2


def test_catch_all_is_not_eligible(p, monkeypatch):
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,domain,confidence,status) VALUES('hr@synthetic.test','synthetic.test','high','new')")
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "catch_all")
    assert core.eligible_contacts(p, 1) == []
    assert contacts.classify_probe(250, 451) == "unknown"
    assert contacts.classify_probe(250, None) == "unknown"


def test_stop_during_smtp_login_prevents_dispatch(p, monkeypatch):
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    smtp.login.side_effect = lambda *a: stop()
    monkeypatch.setattr(core.smtplib, "SMTP_SSL", lambda *a, **k: smtp)
    with pytest.raises(core.EmailPaused):
        core.send_via_gmail(p, "hr@synthetic.test", "Fixture", "Body", False)
    smtp.send_message.assert_not_called()


def test_stop_blocks_custom_and_queued_bulk(p, monkeypatch):
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture")
    stop()
    assert "error" in outreach.send_email({"dry_run": False, "to": "hr@synthetic.test", "subject": "x", "body": "x"})
    assert "error" in outreach.send_hr_emails({"dry_run": False, "limit": 1})
    send.assert_not_called()


def test_stop_during_composition_preserves_contact(p, monkeypatch):
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture")
    monkeypatch.setattr(core, "eligible_contacts", lambda *a: [{"email": "hr@synthetic.test", "domain": "synthetic.test",
                                                               "company": "Fixture", "confidence": "high"}])
    def compose(*a, **k):
        stop()
        return {"subject": "x", "body": "x"}
    monkeypatch.setattr(outreach.composer, "compose", compose)
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    assert "error" in outreach.send_hr_emails({"dry_run": False, "limit": 1})
    send.assert_not_called()


def test_stop_before_reply_dispatch_restores_pending(p, monkeypatch):
    es._init_db()
    with core.db() as db:
        rid = db.execute("INSERT INTO email_replies(message_id,from_email,subject,draft_reply) VALUES('id','hr@synthetic.test','x','x')").lastrowid
    monkeypatch.setattr(core, "send_via_gmail", MagicMock(side_effect=core.EmailPaused("paused")))
    assert not es.send_approved_reply(rid, p)["ok"]
    assert es.list_replies()[0]["status"] == "pending_review"


def test_drafts_preserve_zero_and_unknown(p):
    draft = es.build_ai_reply_draft(p, "Recruiter", "Facts", "Share details", "ctc_inquiry")
    assert "Notice Period: 0 days" in draft
    assert "Current CTC: INR 0" in draft
    assert "Expected CTC: To be confirmed" in draft
    assert "Current Location: To be confirmed" in draft
    draft = es.build_ai_reply_draft(p, "Recruiter", "Interview", "When free?", "interview_invite")
    assert "confirm my availability" in draft and "2:00 PM" not in draft


def test_inbox_ignores_bulk_before_drafting(p, monkeypatch):
    def message(sender, subject, body, **headers):
        m = EmailMessage()
        m["From"] = sender
        m["Subject"] = subject
        m["Message-ID"] = "<" + str(len(messages)) + "@synthetic.test>"
        for k, v in headers.items():
            m[k.replace("_", "-")] = v
        m.set_content(body)
        messages.append(m.as_bytes())
    messages = []
    message("jobalerts@synthetic.test", "Job alert", "Current CTC and notice period")
    message("marketing@synthetic.test", "Cloud news", "Interview round", List_Unsubscribe="<mailto:unsubscribe@synthetic.test>")
    message("unknown@synthetic.test", "Interview preparation", "Technical discussion and tips")
    message("recruiter+jobs@synthetic.test", "Interview invitation", "We would like to invite you for an interview")
    imap = MagicMock()
    imap.search.return_value = ("OK", [b"1 2 3 4"])
    imap.fetch.side_effect = lambda n, *a: ("OK", [(b"fixture", messages[int(n)-1])])
    monkeypatch.setattr(es.imaplib, "IMAP4_SSL", lambda *a, **k: imap)
    monkeypatch.setattr("notify.push", lambda *a: None)
    draft = MagicMock(return_value="review draft")
    monkeypatch.setattr(es, "build_ai_reply_draft", draft)
    result = es.scan_inbox(p)
    assert result["replies_found"] == 1, result
    assert draft.call_count == 1
    assert es.list_replies()[0]["from_email"] == "recruiter+jobs@synthetic.test"


def test_ignored_reply_cannot_be_drafted_or_sent(p, monkeypatch):
    es._init_db()
    with core.db() as db:
        rid = db.execute("INSERT INTO email_replies(message_id,from_email,subject,draft_reply,classification) VALUES('id','alerts@synthetic.test','x','x','ignored')").lastrowid
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    assert es.build_ai_reply_draft(p, "Alerts", "x", "x", "ignored") == ""
    assert not es.update_draft(rid, "new draft")
    assert not es.send_approved_reply(rid, p)["ok"]
    send.assert_not_called()


def add_contact(email, confidence="high"):
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,domain,company,confidence,status) VALUES(?,?,?,?,?)",
                   (email, email.split("@")[1], "Fixture", confidence, "new"))


def test_preview_reports_actual_exclusion_reasons(p, monkeypatch):
    add_contact("low@low.test", "low")
    add_contact("hr@unknown.test")
    add_contact("hr@catchall.test")
    add_contact("hr@suppressed.test")
    with core.db() as db:
        db.execute("INSERT INTO suppression(key,reason) VALUES('suppressed.test','fixture')")
    verify = MagicMock(side_effect=lambda email, *a: {
        "hr@unknown.test": "unknown", "hr@catchall.test": "catch_all"}[email])
    monkeypatch.setattr(contacts, "verify_email", verify)
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    result = outreach.send_hr_emails({"dry_run": True, "limit": 5})
    assert result["result"] == "no eligible contacts"
    assert result["drafts"] == result["emails_sent"] == result["email_failures"] == 0
    assert result["eligibility"]["examined"] == 4
    assert result["eligibility"]["excluded"] == {
        "below_confidence": 1, "verification_unknown": 1, "verification_catch_all": 1, "suppressed": 1}
    assert verify.call_count == 2
    send.assert_not_called()


def test_preview_success_has_counts_without_sending(p, monkeypatch):
    add_contact("hr@valid.test")
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "valid")
    monkeypatch.setattr(outreach.composer, "compose", lambda *a, **k: {"subject": "Fixture", "body": "Body"})
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    result = outreach.send_hr_emails({"dry_run": True})
    assert result["drafts"] == 1 and result["emails_sent"] == result["email_failures"] == 0
    assert result["eligibility"]["eligible"] == 1
    send.assert_not_called()


@pytest.mark.parametrize("value", [None, 0, 1, "", "false", [], {}])
def test_custom_email_requires_boolean_dry_mode(p, monkeypatch, value):
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    result = outreach.send_email({"dry_run": value, "to": "hr@fixture.test", "subject": "x", "body": "x"})
    assert "error" in result
    send.assert_not_called()


def test_autopilot_unverified_contact_is_counted_and_lookup_route_preserved(p, monkeypatch):
    import autopilot
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,apply_type,jd_emails) VALUES(?,?,?,?,?,?,?)",
                         ("linkedin", "https://www.linkedin.com/jobs/view/123", "Engineer", "Fixture", "scored", "external", "[]")).lastrowid
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "pick_contact", lambda *a: {})
    result = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert result["no_contact"] == 1
    assert result["dry_drafts"] == [] and result["emailed"] == 0
    with core.db() as db:
        row = db.execute("SELECT status,apply_type FROM jobs WHERE id=?", (jid,)).fetchone()
    assert tuple(row) == ("scored", "external")


def test_bulk_partial_stop_retains_actual_counts(p, monkeypatch):
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture")
    add_contact("hr@one.test")
    add_contact("hr@two.test")
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "valid")
    monkeypatch.setattr(outreach.autopilot, "fresh_valid_contact", lambda *a: True)
    monkeypatch.setattr(outreach.composer, "compose", lambda *a, **k: {"subject": "x", "body": "x"})
    send = MagicMock(side_effect=lambda *a, **k: stop())
    monkeypatch.setattr(core, "send_via_gmail", send)
    result = outreach.send_hr_emails({"dry_run": False, "limit": 2})
    assert result["emails_sent"] == 1 and result["email_failures"] == result["drafts"] == 0
    assert "stopped" in result
    assert send.call_count == 1


def test_bulk_rechecks_mailbox_before_send(p, monkeypatch):
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture")
    add_contact("hr@fixture.test")
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "valid")
    monkeypatch.setattr(outreach.autopilot, "fresh_valid_contact", lambda *a: False)
    monkeypatch.setattr(outreach.composer, "compose", lambda *a, **k: {"subject": "x", "body": "x"})
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    result = outreach.send_hr_emails({"dry_run": False, "limit": 1})
    assert result["emails_sent"] == result["email_failures"] == 0
    assert result["skipped"] == 1
    send.assert_not_called()


def test_historical_http2_error_is_bounded_and_retryable(p, monkeypatch):
    import career_apply_browser as browser
    import selected_apply
    monkeypatch.setattr(browser, "ROOT", core.ROOT)
    monkeypatch.setattr(browser, "_blocked", lambda *a: False)
    page = MagicMock()
    page.goto.side_effect = RuntimeError("net::ERR_HTTP2_PROTOCOL_ERROR")
    result = {"submission_attempted": False, "submission_confirmed": False}
    assert not browser._navigate_initial(page, "https://example.test/posting", result)
    assert page.goto.call_count == result["navigation_attempts"] == 2
    assert result["network_error"] == "ERR_HTTP2_PROTOCOL_ERROR"
    assert result["submission_attempted"] is False
    assert selected_apply.result_state(result) == "retryable"
