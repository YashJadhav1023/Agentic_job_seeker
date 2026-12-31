"""HTTP contracts for question memory and recruiter inbox using synthetic data only."""
from email.message import EmailMessage
import socket
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

import api
import core
import email_scanner as inbox
import form_qa
import notify

H = {"Authorization": "Bearer " + "q" * 40}
QUESTIONS = "/api/v1/form-questions"
REPLIES = "/api/v1/emails/replies"
SCAN = "/api/v1/emails/scan"


@pytest.fixture
def qa(tmp_path, monkeypatch, tmp_db):
    """Do not load the real profile, credentials, or start the scheduler."""
    monkeypatch.setenv("JOBHUB_API_TOKEN", "q" * 40)
    monkeypatch.setenv("JOBHUB_SCHEDULER", "0")
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=20, window=60, ban=60))
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    profile = {
        "applicant": {"name": "Synthetic Candidate"},
        "compensation": {"notice_period_days": 0},
        "hr_outreach": {"gmail_user": "candidate@example.test"},
        "notifications": {},
        "safety": {"confirmed_by_user": False, "dry_run_default": True},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "read_secret", lambda *args: "synthetic")
    monkeypatch.setattr(notify, "telegram", MagicMock(return_value=False))
    monkeypatch.setattr(notify, "push", MagicMock(return_value=False))
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("unexpected outbound or action call")
        raise AssertionError(calls[-1])

    # Any swallowed network attempt still fails fixture teardown.
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    # Windows asyncio creates an internal loopback socket pair. Allow that
    # local plumbing while rejecting all non-loopback destinations.
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    def guarded(original):
        def connect(sock, address):
            if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
                return original(sock, address)
            return forbidden(sock, address)
        return connect
    monkeypatch.setattr(socket.socket, "connect", guarded(original_connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guarded(original_connect_ex))
    monkeypatch.setattr(core, "send_via_gmail", forbidden)
    monkeypatch.setattr(inbox.llm, "chat", forbidden, raising=False)
    imap = MagicMock()
    imap.search.return_value = ("OK", [b""])
    transport = MagicMock(return_value=imap)
    monkeypatch.setattr(inbox.imaplib, "IMAP4_SSL", transport)
    with TestClient(api.create_app(), raise_server_exceptions=False) as client:
        yield client, imap, transport
    assert calls == []


@pytest.mark.parametrize("method,path,payload", [
    ("GET", QUESTIONS, None),
    ("POST", QUESTIONS + "/answer", {"id": 1, "answer": "0"}),
    ("POST", QUESTIONS + "/custom", {"question": "Notice period", "answer": "0"}),
    ("GET", REPLIES, None),
    ("POST", SCAN, None),
])
def test_contract_auth_required(qa, method, path, payload):
    client, _, transport = qa
    response = client.request(method, path, json=payload)
    assert response.status_code == 401
    transport.assert_not_called()
    assert form_qa.all_questions() == []
    assert inbox.list_replies() == []


def test_questions_pending_all_and_company_context(qa):
    client, _, _ = qa
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Acme")
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Beta")
    form_qa.remember("Notice period (days)", "0")
    pending = client.get(QUESTIONS, headers=H).json()["questions"]
    assert {r["company"] for r in pending} == {"Acme", "Beta"}
    assert all(r["options"] == ["Yes", "No"] and r["answer"] is None for r in pending)
    full = client.get(QUESTIONS, params={"all": True}, headers=H)
    assert full.status_code == 200 and len(full.json()["questions"]) == 3


def test_question_answer_persists_explicit_scope(qa):
    client, _, _ = qa
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Acme")
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Beta")
    acme = next(r for r in form_qa.pending() if r["company"] == "Acme")
    response = client.post(QUESTIONS + "/answer", headers=H, json={"id": acme["id"], "answer": "No"})
    assert response.status_code == 200 and response.json() == {"saved": True}
    assert form_qa.answers("Acme") == {"would you work nights for our company": "No"}
    assert form_qa.answers("Beta") == form_qa.answers() == {}
    assert len(client.get(QUESTIONS, headers=H).json()["questions"]) == 1


@pytest.mark.parametrize("qid", [9999, 9223372036854775807])
def test_question_answer_unknown_id_does_not_save(qa, qid):
    client, _, _ = qa
    response = client.post(QUESTIONS + "/answer", headers=H, json={"id": qid, "answer": "0"})
    assert response.status_code == 200 and response.json() == {"saved": False}
    assert form_qa.all_questions() == []


@pytest.mark.parametrize("qid", [9223372036854775808, 10**30])
def test_question_answer_oversized_id_is_client_error(qa, qid):
    client, _, _ = qa
    form_qa.record_unanswered("Notice period (days)", [])
    response = client.post(QUESTIONS + "/answer", headers=H, json={"id": qid, "answer": "0"})
    assert form_qa.answers() == {}
    assert response.status_code == 422
    assert "9223372036854775807" in response.json()["detail"]


@pytest.mark.parametrize("payload", [
    {"id": "not-an-id", "answer": "0"},
    {"id": 1, "answer": "   "},
    {"id": None, "answer": "0"},
    {"id": True, "answer": "0"},
    {"id": False, "answer": "0"},
    {"id": 0, "answer": "0"},
    {"id": -1, "answer": "0"},
    {"id": 1.0, "answer": "0"},
    {"id": "1", "answer": "0"},
    {"id": 1, "answer": None},
    {"id": 1, "answer": True},
    {"id": 1, "answer": 0},
    {"id": 1, "answer": []},
    {"id": 1},
    {"answer": "0"},
])
def test_question_answer_invalid_input_is_client_error(qa, payload):
    """Invalid requests must produce a controlled 4xx, not an internal error."""
    client, _, _ = qa
    form_qa.record_unanswered("Notice period (days)", [])
    response = client.post(QUESTIONS + "/answer", headers=H, json=payload)
    assert form_qa.answers() == {}
    assert response.status_code == 422


def test_custom_candidate_fact_round_trip(qa):
    client, _, _ = qa
    response = client.post(QUESTIONS + "/custom", headers=H,
                           json={"question": "Notice period (days)", "answer": "0"})
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert form_qa.answers() == {"notice period days": "0"}
    assert client.get(QUESTIONS, headers=H).json()["questions"] == []
    response = client.post(QUESTIONS + "/custom", headers=H,
                           json={"question": "Notice period (days)", "answer": "15"})
    assert response.status_code == 200
    assert form_qa.answers() == {"notice period days": "15"}
    assert len(form_qa.all_questions()) == 1


@pytest.mark.parametrize("payload", [
    {"question": "", "answer": "0"}, {"question": "Notice period", "answer": ""},
    {"question": None, "answer": "0"}, {"question": True, "answer": "0"},
    {"question": 123, "answer": "0"}, {"question": [], "answer": "0"},
    {"question": "?", "answer": "0"}, {"question": "ab", "answer": "0"},
    {"question": "Notice period", "answer": None}, {"question": "Notice period", "answer": False},
    {"question": "Notice period", "answer": 0}, {"question": "Notice period", "answer": []},
    {"question": "Notice period", "answer": "   "}, {"question": "Notice period"},
])
def test_custom_question_requires_nonempty_input(qa, payload):
    client, _, _ = qa
    response = client.post(QUESTIONS + "/custom", headers=H, json=payload)
    assert response.status_code == 422
    assert form_qa.all_questions() == []


def test_custom_contextual_question_never_reports_false_save(qa):
    """Unscoped employer-specific answers may be refused; success must mean saved."""
    client, _, _ = qa
    question = "Would you work nights?"
    response = client.post(QUESTIONS + "/custom", headers=H,
                           json={"question": question, "answer": "No"})
    assert form_qa.answers() == form_qa.answers("Another Employer") == {}
    assert response.status_code == 422
    assert form_qa.all_questions() == []


def test_inbox_list_filter_limit_and_order(qa):
    client, _, transport = qa
    inbox._init_db()
    with core.db() as db:
        for i, state in enumerate(("pending_review", "sent", "pending_review")):
            db.execute("INSERT INTO email_replies(message_id,from_email,subject,status) VALUES(?,?,?,?)",
                       (f"fixture-{i}", "recruiter@example.test", f"Fixture {i}", state))
    response = client.get(REPLIES, headers=H, params={"status": "pending_review", "limit": 1})
    assert response.status_code == 200
    assert [r["subject"] for r in response.json()["replies"]] == ["Fixture 2"]
    assert [r["status"] for r in client.get(REPLIES, headers=H, params={"status": "sent"}).json()["replies"]] == ["sent"]
    assert len(client.get(REPLIES, headers=H).json()["replies"]) == 3
    assert client.get(REPLIES, headers=H, params={"limit": "invalid"}).status_code == 422
    transport.assert_not_called()


def test_inbox_empty_and_unknown_filter_are_empty_lists(qa):
    client, _, transport = qa
    assert client.get(REPLIES, headers=H).json() == {"replies": []}
    assert client.get(REPLIES, headers=H, params={"status": "missing"}).json() == {"replies": []}
    transport.assert_not_called()


def mail(sender, subject, body, message_id):
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg["Message-ID"] = f"<{message_id}@example.test>"
    msg.set_content(body)
    return msg.as_bytes()


def test_scan_filters_newsletters_and_deduplicates(qa, monkeypatch):
    client, imap, transport = qa
    messages = {
        b"1": mail("jobalerts@example.test", "Job alert", "Notice period and interviews", "alert"),
        b"2": mail("recruiter@example.test", "Interview invitation",
                  "We would like to invite you for an interview", "recruiter"),
    }
    imap.search.return_value = ("OK", [b"1 2"])
    imap.fetch.side_effect = lambda key, *_: ("OK", [(b"fixture", messages[key])])
    draft = MagicMock(return_value="Synthetic draft")
    monkeypatch.setattr(inbox, "build_ai_reply_draft", draft)
    first = client.post(SCAN, headers=H)
    assert first.status_code == 200
    assert first.json()["scanned"] == 2 and first.json()["replies_found"] == 1
    assert first.json()["interviews"] == 1 and "error" not in first.json()
    second = client.post(SCAN, headers=H)
    assert second.status_code == 200 and second.json()["replies_found"] == 0
    assert draft.call_count == 1 and transport.call_count == 2
    imap.select.assert_called_with("INBOX", readonly=True)
    assert imap.logout.call_count == 2
    replies = client.get(REPLIES, headers=H).json()["replies"]
    assert len(replies) == 1 and replies[0]["status"] == "pending_review"
    assert replies[0]["draft_reply"] == "Synthetic draft"


def test_scan_no_credentials_does_not_open_mailbox(qa, monkeypatch):
    client, _, transport = qa
    monkeypatch.setattr(core, "read_secret", lambda *a: "")
    response = client.post(SCAN, headers=H)
    assert response.status_code == 200
    assert response.json() == {"scanned": 0, "replies_found": 0, "status": "no_credentials"}
    transport.assert_not_called()


def test_scan_provider_error_not_silent_empty_result(qa):
    client, imap, _ = qa
    imap.login.side_effect = TimeoutError("synthetic mailbox unavailable")
    response = client.post(SCAN, headers=H)
    assert response.status_code == 200  # existing API reports scan error in body
    assert "TimeoutError" in response.json()["error"]
    assert response.json()["replies_found"] == 0
    assert client.get(REPLIES, headers=H).json() == {"replies": []}
