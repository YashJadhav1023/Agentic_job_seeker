"""Offline regressions for concurrent outreach and single-recipient verification."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from unittest.mock import MagicMock

import autopilot
import contacts
import core
import pytest
import server_outreach as outreach


@pytest.fixture
def profile(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 synthetic fixture")
    p = {
        "applicant": {"name": "Fixture Candidate", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": None, "notice_period_days": 0},
        "hr_outreach": {"gmail_user": "candidate@example.com", "min_confidence": "medium",
                        "max_emails_per_day": 10, "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
        "search": {"keywords": ["Engineer"]},
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
        "autopilot": {"send_window": None, "send_days": None},
    }
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "in_send_window", lambda *a: True)
    monkeypatch.setattr(autopilot, "process_inbox", lambda *a: {})
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda e: not contacts.is_suppressed(e))
    monkeypatch.setattr(contacts, "verify_email", lambda *a: "valid")
    monkeypatch.setattr(outreach.composer, "compose", lambda *a, **k: {"subject": "Fixture", "body": "Body"})
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture")
    return p


def custom(to, dry=False):
    return outreach.send_email({"to": to, "subject": "Fixture", "body": "Body", "dry_run": dry})


@pytest.mark.parametrize("kind", ["autopilot", "autopilot-email"])
def test_email_runs_share_exclusive_queue_group(kind):
    assert core._profile_groups(kind) & core._profile_groups("task-send_hr_emails")


@pytest.mark.parametrize("to", ["a@example.com,b@example.org", "Name <a@example.com>",
                                 "a@example.com\nb@example.org", "", None, ["a@example.com"]])
@pytest.mark.parametrize("dry", [False, True])
def test_custom_rejects_non_single_address(profile, monkeypatch, to, dry):
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    assert "error" in custom(to, dry)
    send.assert_not_called()


@pytest.mark.parametrize("verification", ["unknown", "catch_all", "invalid", "no_mx", "bad_syntax"])
def test_custom_rejects_unverified_mailbox(profile, monkeypatch, verification):
    monkeypatch.setattr(contacts, "verify_email", lambda *a: verification)
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda *a: False)
    send = MagicMock()
    monkeypatch.setattr(core, "send_via_gmail", send)
    assert "error" in custom("hr@example.com")
    send.assert_not_called()
    assert core.sent_today() == 0


@pytest.mark.parametrize("other", ["custom", "autopilot"])
@pytest.mark.parametrize("constraint", ["cap", "company"])
def test_concurrent_outreach_respects_cap_and_company(profile, monkeypatch, other, constraint):
    first_email = "first@fixture.example.com"
    second_email = "second@fixture.example.com" if constraint == "company" else "second@fixture.example.org"
    profile["hr_outreach"]["max_emails_per_day"] = 1 if constraint == "cap" else 10
    monkeypatch.setattr(core, "eligible_contacts", lambda *a: [
        {"email": first_email, "domain": "fixture.example.com", "company": "Fixture", "confidence": "high"}])
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,apply_type,jd_emails) VALUES(?,?,?,?,?,?,?)",
                         ("fixture", "https://example.org/job", "Engineer", "Fixture", "scored", "external", "[]")).lastrowid
    monkeypatch.setattr(autopilot, "pick_contact", lambda *a: {
        "email": second_email, "confidence": "high", "source": "site"})
    entered, release, competing = Event(), Event(), Event()
    calls = []
    mutex = Lock()

    def smtp(p, to, *a, **k):
        with mutex:
            calls.append(to)
        if to == first_email:
            entered.set()
            assert release.wait(5)
        else:
            competing.set()

    monkeypatch.setattr(core, "send_via_gmail", smtp)
    def second():
        if other == "custom":
            return custom(second_email)
        return autopilot.email_phase(profile, autopilot.cfg(profile), False, [jid])

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(outreach.send_hr_emails, {"limit": 1, "dry_run": False})
        try:
            assert entered.wait(5)
            later = pool.submit(second)
            competing.wait(0.5)
        finally:
            release.set()
        assert first.result(timeout=5)["emails_sent"] == 1
        result = later.result(timeout=5)
    assert calls == [first_email]
    assert core.sent_today() == 1
    assert not result.get("sent") and result.get("emailed", 0) == 0
