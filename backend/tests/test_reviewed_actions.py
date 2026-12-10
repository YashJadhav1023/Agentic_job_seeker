"""Profile and recruiter review regressions: synthetic data and mocked SMTP only."""
from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi.testclient import TestClient
import pytest
import yaml

import api
import core
import email_scanner


@pytest.fixture
def reviewed_profile(tmp_path, monkeypatch):
    document = tmp_path / "resume.pdf"
    document.write_bytes(b"%PDF-1.4 synthetic fixture")
    profile = {
        "applicant": {"name": "Example Candidate", "email": "candidate@example.test", "resume_path": str(document)},
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": None, "notice_period_days": 0},
        "search": {"keywords": ["Engineer"]}, "limits": {},
        "hr_outreach": {"gmail_user": "candidate@example.test"},
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
    }
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump(profile), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setenv("JOBHUB_PROFILE", str(path))
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "read_secret", lambda name: "fixture-password")
    calls = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **kw: calls.append(kw))
    return profile, calls


def pending_reply():
    email_scanner._init_db()
    with core.db() as db:
        result = db.execute("INSERT INTO email_replies(message_id,from_email,subject,draft_reply) VALUES(?,?,?,?)",
                            ("fixture-message", "recruiter@example.test", "Interview", "Reviewed reply"))
        return result.lastrowid


def reply_state(reply_id):
    with core.db() as db:
        return db.execute("SELECT status FROM email_replies WHERE id=?", (reply_id,)).fetchone()[0]


def test_reply_uses_reviewed_content_and_attachment_choice_once(reviewed_profile):
    profile, calls = reviewed_profile
    rid = pending_reply()
    result = email_scanner.send_approved_reply(rid, profile, draft="My edited reply", attach_resume=False,
                                               expected_recipient="recruiter@example.test")
    assert result["ok"] and not result["attach_resume"]
    assert calls == [{"to": "recruiter@example.test", "subject": "Re: Interview", "body": "My edited reply", "attach_resume": False}]
    assert email_scanner.send_approved_reply(rid, profile)["already_sent"]
    assert len(calls) == 1 and reply_state(rid) == "sent"
    assert not email_scanner.update_draft(rid, "Cannot edit sent mail")


def test_concurrent_send_cannot_send_twice(reviewed_profile, monkeypatch):
    profile, calls = reviewed_profile
    rid = pending_reply()
    started, release = threading.Event(), threading.Event()

    def smtp(*args, **kwargs):
        calls.append(kwargs)
        started.set()
        assert release.wait(5)

    monkeypatch.setattr(core, "send_via_gmail", smtp)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(email_scanner.send_approved_reply, rid, profile)
        assert started.wait(5)
        second = email_scanner.send_approved_reply(rid, profile)
        release.set()
        assert first.result()["ok"]
    assert not second["ok"] and second["status"] == "sending"
    assert len(calls) == 1


def test_uncertain_smtp_delivery_never_retries_automatically(reviewed_profile, monkeypatch):
    profile, calls = reviewed_profile
    rid = pending_reply()

    def failed_after_delivery(*args, **kwargs):
        calls.append(kwargs)
        raise TimeoutError("response lost")

    monkeypatch.setattr(core, "send_via_gmail", failed_after_delivery)
    assert email_scanner.send_approved_reply(rid, profile)["status"] == "send_uncertain"
    assert not email_scanner.send_approved_reply(rid, profile)["ok"]
    assert not email_scanner.update_draft(rid, "retry")
    assert len(calls) == 1


@pytest.mark.parametrize("blocked", ["stop", "confirmation", "recipient", "missing_fact"])
def test_reply_preflight_preserves_pending_draft(reviewed_profile, blocked):
    profile, calls = reviewed_profile
    rid = pending_reply()
    kwargs = {}
    if blocked == "stop":
        (core.ROOT / "data").mkdir()
        (core.ROOT / "data" / "STOP").touch()
    elif blocked == "confirmation":
        profile["safety"]["confirmed_by_user"] = "false"
    elif blocked == "recipient":
        kwargs["expected_recipient"] = "changed@example.test"
    else:
        profile["compensation"]["notice_period_days"] = None
    assert not email_scanner.send_approved_reply(rid, profile, **kwargs)["ok"]
    assert calls == [] and reply_state(rid) == "pending_review"


def test_send_api_accepts_reviewed_payload(reviewed_profile):
    _, calls = reviewed_profile
    rid = pending_reply()
    client = TestClient(api.create_app())
    response = client.post(f"/api/v1/emails/replies/{rid}/send", headers={"Authorization": "Bearer " + "t" * 40},
                           json={"draft": "Approved content", "attach_resume": False, "expected_recipient": "recruiter@example.test"})
    assert response.status_code == 200, response.text
    assert calls[0]["body"] == "Approved content" and calls[0]["attach_resume"] is False


def test_partial_profile_patch_preserves_unknown_facts_and_unrelated_values(reviewed_profile):
    client = TestClient(api.create_app())
    response = client.patch("/api/v1/profile", headers={"Authorization": "Bearer " + "t" * 40},
                            json={"compensation": {"current_ctc_inr": None}, "applicant": {"name": "Updated Candidate"}})
    assert response.status_code == 200, response.text
    saved = core.load_profile()
    assert saved["compensation"]["current_ctc_inr"] is None
    assert saved["compensation"]["expected_ctc_inr"] is None
    assert saved["search"] == {"keywords": ["Engineer"]}
    assert saved["applicant"]["name"] == "Updated Candidate"
    assert "compensation.current_ctc_inr" in response.json()["missing_profile_fields"]


@pytest.mark.parametrize("patch", [
    {"compensation": {"current_ctc_inr": -1}}, {"compensation": {"current_ctc_inr": True}},
    {"compensation": {"current_ctc_inr": "NaN"}}, {"compensation": {"expected_ctc_inr": "Infinity"}},
    {"compensation": {"notice_period_days": 1.5}}, {"compensation": None},
    {"safety": {"confirmed_by_user": "false"}}, {"applicant": {"experience_years": "unknown"}},
])
def test_invalid_profile_patch_is_rejected_without_mutation(reviewed_profile, patch):
    before = core.PROFILE_PATH.read_bytes()
    client = TestClient(api.create_app())
    response = client.patch("/api/v1/profile", headers={"Authorization": "Bearer " + "t" * 40}, json=patch)
    assert response.status_code == 422, response.text
    assert core.PROFILE_PATH.read_bytes() == before
