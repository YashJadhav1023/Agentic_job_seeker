"""Dismiss (ignore) action for recruiter replies: synthetic data only."""
from fastapi.testclient import TestClient
import pytest
import yaml

import api
import core
import email_scanner

AUTH = {"Authorization": "Bearer " + "t" * 40}


@pytest.fixture
def client(tmp_path, monkeypatch):
    profile = {
        "applicant": {"name": "Example Candidate", "email": "candidate@example.test"},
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
    email_scanner._init_db()
    return TestClient(api.create_app())


def make_reply(status="pending_review", classification="status_update", n=[0]):
    n[0] += 1
    email_scanner._init_db()
    with core.db() as db:
        return db.execute(
            "INSERT INTO email_replies(message_id,from_email,subject,draft_reply,status,classification) VALUES(?,?,?,?,?,?)",
            (f"ignore-{n[0]}", "recruiter@example.test", "Hello", "Draft", status, classification),
        ).lastrowid


def row(reply_id):
    with core.db() as db:
        r = db.execute("SELECT status, classification FROM email_replies WHERE id=?", (reply_id,)).fetchone()
        return r["status"], r["classification"]


def test_ignore_pending_reply_sets_both_fields(client):
    rid = make_reply()
    res = client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    assert res.status_code == 200
    assert res.json()["ok"] is True and res.json()["already_ignored"] is False
    assert row(rid) == ("ignored", "ignored")


def test_ignore_is_idempotent(client):
    rid = make_reply()
    client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    res = client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    assert res.status_code == 200
    assert res.json()["already_ignored"] is True
    assert row(rid) == ("ignored", "ignored")


def test_ignore_reply_already_classified_ignored_by_scanner(client):
    rid = make_reply(classification="ignored")
    assert client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH).status_code == 200
    assert row(rid) == ("ignored", "ignored")


def test_ignore_refuses_sent_reply(client):
    rid = make_reply(status="sent")
    res = client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    assert res.status_code == 409
    assert row(rid) == ("sent", "status_update")


@pytest.mark.parametrize("status", ["sending", "send_uncertain"])
def test_ignore_refuses_in_flight_reply(client, status):
    rid = make_reply(status=status)
    res = client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    assert res.status_code == 409
    assert row(rid) == (status, "status_update")


def test_ignore_unknown_reply_is_404(client):
    assert client.post("/api/v1/email_replies/99999/ignore", headers=AUTH).status_code == 404


def test_ignore_requires_auth(client):
    rid = make_reply()
    assert client.post(f"/api/v1/email_replies/{rid}/ignore").status_code in (401, 403)
    assert row(rid) == ("pending_review", "status_update")


def test_ignored_reply_cannot_be_sent_or_edited(client):
    rid = make_reply()
    client.post(f"/api/v1/email_replies/{rid}/ignore", headers=AUTH)
    assert email_scanner.send_approved_reply(rid)["ok"] is False
    assert email_scanner.update_draft(rid, "new") is False


def test_helper_result_shapes(client):
    assert email_scanner.ignore_reply(424242)["code"] == "not_found"
    rid = make_reply(status="sent")
    res = email_scanner.ignore_reply(rid)
    assert res["ok"] is False and res["code"] == "conflict" and res["status"] == "sent"
