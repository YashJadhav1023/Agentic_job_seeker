import pytest
from unittest.mock import MagicMock
import email_scanner as es

def test_classify_content():
    assert es.classify_content("Interview Invitation: DevOps Engineer", "Let's connect on Zoom") == "interview_invite"
    assert es.classify_content("Discussion on CTC and Notice Period", "Please share current CTC, expected CTC, and notice period") == "ctc_inquiry"
    assert es.classify_content("Update on your candidature", "Unfortunately we have decided to pursue other candidates") == "rejection"
    assert es.classify_content("Delivery Status Notification (Failure)", "Undeliverable mail") == "bounce"


def test_build_ai_reply_draft_ctc():
    profile = {
        "applicant": {"name": "Yash Patel", "phone": "+919876543210", "location": {"city": "Pune"}},
        "compensation": {"current_ctc_inr": 450000, "expected_ctc_inr": 650000, "notice_period_days": 15},
    }
    draft = es.build_ai_reply_draft(profile, "Priya Sharma", "Salary discussion", "Please send your CTC details", "ctc_inquiry")
    assert "Yash Patel" in draft
    assert "4.5 LPA" in draft
    assert "6.5 LPA" in draft
    assert "15 days" in draft
    assert "Pune" in draft


def test_build_ai_reply_draft_interview():
    profile = {
        "applicant": {"name": "Yash Patel", "phone": "+919876543210", "location": {"city": "Pune"}},
        "compensation": {"notice_period_days": 30},
    }
    draft = es.build_ai_reply_draft(profile, "David HR", "Interview Schedule", "Are you available tomorrow?", "interview_invite")
    assert "Yash Patel" in draft
    assert "available" in draft.lower()
    assert "+919876543210" in draft


def test_extract_bounced_address():
    known = {"dead.contact@telemergeitservices.com", "valid@company.com"}
    body1 = "Delivery to the following recipient failed permanently:\n\n    dead.contact@telemergeitservices.com\n\nTechnical details..."
    assert es.extract_bounced_address(body1, known) == "dead.contact@telemergeitservices.com"

    body2 = "Final-Recipient: rfc822; bounced.user@corp.com\nAction: failed"
    assert es.extract_bounced_address(body2) == "bounced.user@corp.com"

    body3 = "Your message to candidate@domain.com couldn't be delivered."
    assert es.extract_bounced_address(body3) == "candidate@domain.com"


def test_scheduler_inbox_scan_due(monkeypatch):
    import scheduler
    import core
    from datetime import datetime
    monkeypatch.setattr(core, "load_profile", lambda: {"inbox_scan": {"schedule_every_hours": 0.5}})
    monkeypatch.setattr(es, "scan_inbox", lambda p: {"scanned": 10, "replies_found": 1})
    now = datetime(2026, 11, 2, 10, 0)
    out = scheduler.tick(now)
    assert "inbox_scan" in out
    assert out["inbox_scan"]["replies_found"] == 1


def test_build_ai_reply_draft_uses_llm_chat_and_guards_ungrounded_facts(monkeypatch, caplog):
    import logging
    import llm
    profile = {
        "applicant": {"name": "Yash Patel", "phone": "+919876543210", "location": {"city": "Pune"}},
        "compensation": {"current_ctc_inr": 450000, "expected_ctc_inr": 650000, "notice_period_days": 15},
        "llm": {"provider": "openai", "model": "openai/gpt-oss-120b"},
    }
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat", lambda prompt, c: "Hi Priya, thank you for the update on the DevOps role. Please let me know the next steps. Best regards, Yash Patel")
    ok_draft = es.build_ai_reply_draft(profile, "Priya Sharma", "Application status", "Your profile is under review for the DevOps role.", "status_update")
    assert "Thank you for the update" in ok_draft or "thank you for the update" in ok_draft.lower()

    # Fact guard rejects ungrounded salary, dates, and invented employers
    for bad_reply in (
        "Hi Priya, my expected CTC is 18.5 LPA and I look forward to hearing from you. Best, Yash Patel",
        "Hi Priya, I am available next Monday at 3:00 PM on March 15 to discuss. Best, Yash Patel",
        "Hi Priya, thanks for the update today. I am available next Monday to discuss. Best, Yash Patel",
        "Hi Priya, my previous role at Google taught me cloud architecture. Best, Yash Patel",
    ):
        monkeypatch.setattr(llm, "chat", lambda prompt, c, r=bad_reply: r)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="jobhub"):
            fallback = es.build_ai_reply_draft(profile, "Priya Sharma", "Application status", "Your profile is under review today.", "status_update")
        assert "Thank you for the update." in fallback
        assert caplog.records

    # Exception falls back with safe redacted warning (no secret leakage)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_verysecretgroqtoken999")
    monkeypatch.setattr(llm, "chat", lambda prompt, c: (_ for _ in ()).throw(RuntimeError("boom gsk_verysecretgroqtoken999")))
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="jobhub"):
        fallback = es.build_ai_reply_draft(profile, "Priya Sharma", "Application status", "Your profile is under review.", "status_update")
    assert "Thank you for the update." in fallback
    assert "gsk_verysecret" not in caplog.text and caplog.records


def test_automated_job_alerts_ignored_and_blocked_from_sending(monkeypatch):
    from email.message import EmailMessage
    import core

    prof = {
        "applicant": {"name": "Yash Patel", "location": {"city": "Pune"}},
        "hr_outreach": {"gmail_user": "me@example.com"},
        "safety": {"dry_run_default": False},
    }
    monkeypatch.setattr(core, "read_secret", lambda name: "fake-app-pw" if name == "gmail_app_password" else "")
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    msg = EmailMessage()
    msg["From"] = "Naukri.com <alerts@example.net>"
    msg["Subject"] = "You have a new job in your inbox!"
    msg.set_content("Check out matching roles.")
    assert es.ignored_message(msg, "alerts@example.net", msg["Subject"], "Check out matching roles.", contacted=False)
    assert es.ignored_message(msg, "donotreplymail@example.net", "Update", "Your application", contacted=True)
    assert es.ignored_message(msg, "noreplymailer@example.net", "Update", "Your application", contacted=True)
    # Genuine recruiter email with "matching" in the subject must NOT be treated as bulk spam.
    rec_msg = EmailMessage()
    rec_msg["From"] = "Priya HR <priya@acme.example>"
    rec_msg["Subject"] = "Job matching your profile - Python Dev"
    rec_msg.set_content("Your application is shortlisted. Please share availability.")
    assert not es.ignored_message(rec_msg, "priya@acme.example", rec_msg["Subject"], "Your application is shortlisted.", contacted=False)

    # HTML stripping drops comments, <style>/<script> (even unclosed), and tags, then unescapes entities.
    html = (
        "<!--[if mso]><div>x > y</div><![endif]-->"
        "<style>@media (max-width:479px){.a{width:90%}}</style>"
        "<script>alert(1)</script><p>Hello <b>recruiter</b> &amp; team</p>"
    )
    assert es._html_to_text(html) == "Hello recruiter & team"
    assert es._html_to_text("<p>Hi</p><style>.x{color:red}") == "Hi"

    # send_approved_reply refuses bulk job-alert subjects even if row existed before scan guards.
    es._init_db()
    with core.db() as db:
        db.execute(
            "INSERT INTO email_replies(message_id,from_name,from_email,to_email,subject,body,classification,draft_reply,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("m-alert-1", "Board", "updates@jobboard.example", "me@example.com",
             "You have a new job in your inbox!", "roles", "ctc_inquiry", "Hi", "pending_review", core.now_iso()),
        )
        rid = db.execute("SELECT id FROM email_replies WHERE message_id='m-alert-1'").fetchone()[0]
    called = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **kw: called.append(True))
    res = es.send_approved_reply(rid, profile=prof)
    assert res["ok"] is False
    assert "automated" in res["error"].lower() or "job alert" in res["error"].lower()
    assert not called


