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
    resume.write_bytes(b"fixture")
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
