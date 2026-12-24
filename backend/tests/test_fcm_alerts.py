"""Firebase Cloud Messaging (FCM) phone alerts: token registration route, HTTP v1 sender, and push wiring."""
import io
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import core  # noqa: E402
import notify  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", TOKEN)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=50, window=60, ban=60))
    return TestClient(api.create_app())


def test_fcm_token_route_requires_auth(client):
    assert client.post("/api/v1/notifications/fcm-token", json={"token": "tok-1", "platform": "android"}).status_code == 401
    assert client.post(
        "/api/v1/notifications/fcm-token",
        headers={"Authorization": "Bearer wrong"},
        json={"token": "tok-1", "platform": "android"},
    ).status_code == 401


def test_fcm_token_route_saves_dedupes_and_keeps_5(client):
    for tok in ("tok-1", "tok-2", "tok-3", "tok-4", "tok-5"):
        r = client.post("/api/v1/notifications/fcm-token", headers=H, json={"token": tok, "platform": "android"})
        assert r.status_code == 200
        assert r.json() == {"saved": True}
    assert core.kv_get("fcm_tokens") == ["tok-5", "tok-4", "tok-3", "tok-2", "tok-1"]

    # Re-registering an existing token moves it to the front without duplicating.
    assert client.post("/api/v1/notifications/fcm-token", headers=H, json={"token": "tok-2", "platform": "android"}).json() == {"saved": True}
    assert core.kv_get("fcm_tokens") == ["tok-2", "tok-5", "tok-4", "tok-3", "tok-1"]

    # A 6th distinct token evicts the oldest one.
    assert client.post("/api/v1/notifications/fcm-token", headers=H, json={"token": "tok-6", "platform": "android"}).json() == {"saved": True}
    assert core.kv_get("fcm_tokens") == ["tok-6", "tok-2", "tok-5", "tok-4", "tok-3"]


@pytest.mark.parametrize("payload", [
    {"token": "", "platform": "android"},
    {"token": "   ", "platform": "android"},
    {"platform": "android"},
    {"token": None, "platform": "android"},
    {"token": 12345, "platform": "android"},
    {"token": "x" * 4097, "platform": "android"},
])
def test_fcm_token_route_rejects_invalid_tokens(client, payload):
    r = client.post("/api/v1/notifications/fcm-token", headers=H, json=payload)
    assert r.status_code == 422
    assert core.kv_get("fcm_tokens") is None


def test_fcm_token_route_accepts_4096_char_token_and_never_logs_or_returns_it(client, caplog, capsys):
    tok = "a" * 4096
    r = client.post("/api/v1/notifications/fcm-token", headers=H, json={"token": tok, "platform": "android"})
    assert r.status_code == 200 and r.json() == {"saved": True}
    out = capsys.readouterr()
    assert tok not in r.text and tok not in caplog.text and tok not in out.out and tok not in out.err


def _make_service_account_file(tmp_path: Path, project_id: str = "job-seeker-test-123") -> Path:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    sa = {
        "type": "service_account",
        "project_id": project_id,
        "private_key_id": "synthetic-key-id",
        "private_key": pem,
        "client_email": f"fcm-sender@{project_id}.iam.gserviceaccount.com",
        "client_id": "1234567890",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    p = tmp_path / "fcm_service_account.json"
    p.write_text(json.dumps(sa), encoding="utf-8")
    return p


class _OkResp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"name":"projects/job-seeker-test-123/messages/msg-1"}'


def test_fcm_sender_payload_shape_and_google_auth_scope(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path, project_id="job-seeker-test-123")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    notify.save_fcm_token("fcm-tok-1")

    seen_scopes = []

    def fake_refresh(self, _request):
        seen_scopes.append(list(self.scopes or []))
        self.token = "fake-fcm-access-token"

    reqs = []
    monkeypatch.setattr(service_account.Credentials, "refresh", fake_refresh)
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _OkResp())

    assert notify.fcm("Job bot needs you", "Years of Go?", kind="question", job_id=42) is True
    assert seen_scopes == [["https://www.googleapis.com/auth/firebase.messaging"]]
    assert len(reqs) == 1
    req = reqs[0]
    assert req.full_url == "https://fcm.googleapis.com/v1/projects/job-seeker-test-123/messages:send"
    assert req.get_method() == "POST"
    hdrs = {k.lower(): v for k, v in req.header_items()}
    assert hdrs["authorization"] == "Bearer fake-fcm-access-token"
    assert hdrs["content-type"] == "application/json"
    assert json.loads(req.data.decode("utf-8")) == {
        "message": {
            "token": "fcm-tok-1",
            "notification": {"title": "Job bot needs you", "body": "Years of Go?"},
            "android": {
                "priority": "HIGH", "ttl": "600s", "collapse_key": "job-42-question",
                "notification": {"channel_id": "nextrole_urgent", "notification_priority": "PRIORITY_MAX",
                                 "default_sound": True, "visibility": "PRIVATE", "tag": "job-42-question"},
            },
            "data": {"kind": "question", "job_id": "42"},
        }
    }

    # Omitting job_id sends empty string in data.job_id.
    reqs.clear()
    assert notify.fcm("Strong match", "Acme SRE") is True
    assert json.loads(reqs[0].data.decode("utf-8"))["message"]["data"] == {"kind": "alert", "job_id": ""}


def _http_error(url: str, code: int, body: dict) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, "ERR", {}, io.BytesIO(json.dumps(body).encode("utf-8")))


def test_fcm_sender_removes_unregistered_and_invalid_argument_tokens(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path)
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    for tok in ("tok-good", "tok-unreg", "tok-invalid", "tok-500"):
        notify.save_fcm_token(tok)

    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "tok-auth"))

    def fake_urlopen(req, timeout=0):
        tok = json.loads(req.data.decode("utf-8"))["message"]["token"]
        if tok == "tok-unreg":
            raise _http_error(
                req.full_url,
                404,
                {
                    "error": {
                        "code": 404,
                        "message": "Requested entity was not found.",
                        "status": "NOT_FOUND",
                        "details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", "errorCode": "UNREGISTERED"}],
                    }
                },
            )
        if tok == "tok-invalid":
            raise _http_error(
                req.full_url,
                400,
                {
                    "error": {
                        "code": 400,
                        "message": "The registration token is not a valid FCM registration token",
                        "status": "INVALID_ARGUMENT",
                        "details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", "errorCode": "INVALID_ARGUMENT"}],
                    }
                },
            )
        if tok == "tok-500":
            raise _http_error(req.full_url, 500, {"error": {"code": 500, "status": "INTERNAL"}})
        return _OkResp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    assert notify.fcm("Job bot needs you", "Enter OTP", kind="otp") is True
    assert core.kv_get("fcm_tokens") == ["tok-500", "tok-good"]


def test_fcm_sender_skips_without_key_or_tokens_and_isolates_errors(tmp_path, monkeypatch, caplog, capsys):
    from google.oauth2 import service_account

    called = []
    monkeypatch.setattr(service_account.Credentials, "refresh", lambda *a, **k: called.append("refresh"))
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda *a, **k: called.append("urlopen"))

    # Default key path matches contract when env var is unset.
    monkeypatch.delenv("FCM_SERVICE_ACCOUNT_FILE", raising=False)
    assert notify._fcm_key_path().as_posix() == "/app/.secrets/fcm_service_account.json"

    # Missing key file skips silently.
    missing = tmp_path / "missing.json"
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(missing))
    notify.save_fcm_token("tok-1")
    assert notify.fcm("t", "b") is False
    assert called == []

    # Key file exists, no tokens -> skips silently.
    key_path = _make_service_account_file(tmp_path, project_id="secret-proj-999")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    core.kv_set("fcm_tokens", [])
    assert notify.fcm("t", "b") is False
    assert called == []

    # Token fetch error never raises and never logs project_id or tokens.
    notify.save_fcm_token("secret-fcm-token-xyz")
    monkeypatch.setattr(service_account.Credentials, "refresh", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("oauth down")))
    assert notify.fcm("t", "b") is False
    out = capsys.readouterr()
    assert "secret-proj-999" not in caplog.text + out.out + out.err
    assert "secret-fcm-token-xyz" not in caplog.text + out.out + out.err


def test_push_wires_fcm_and_isolates_errors(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path, project_id="proj-push-1")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    notify.save_fcm_token("fcm-tok-push")

    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "access-1"))
    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _OkResp())

    # FCM alone delivers through notify.push.
    sent_map = {}
    assert notify.push({"notifications": {}}, "Alert", "Body text", sent=sent_map) is True
    assert sent_map == {"fcm": True}
    assert len(reqs) == 1
    assert reqs[0].full_url == "https://fcm.googleapis.com/v1/projects/proj-push-1/messages:send"

    # FCM error never blocks ntfy or telegram.
    monkeypatch.setattr(notify, "fcm", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fcm boom")))
    ntfy_calls, tg_calls = [], []
    monkeypatch.setattr(notify, "ntfy", lambda p, t, x, u="", **_k: ntfy_calls.append(t) or True)
    monkeypatch.setattr(notify, "telegram", lambda p, x: tg_calls.append(x) or True)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)
    sent_map2 = {}
    prof = {"notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42"}}
    assert notify.push(prof, "Alert", "Body text", sent=sent_map2) is True
    assert ntfy_calls == ["Alert"] and len(tg_calls) == 1
    assert sent_map2 == {"ntfy": True, "telegram": True, "fcm": False}


def test_attention_question_and_autopilot_match_wire_fcm_data(tmp_path, monkeypatch):
    import attention
    import autopilot
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path, project_id="proj-wire-1")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    notify.save_fcm_token("fcm-tok-wire")
    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "access-w"))

    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _OkResp())

    prof = {"human_help": {"enabled": True, "wait_minutes": 15}, "notifications": {"alert_job_matches": True}}
    rid = attention.request("question", "Acme", "https://acme.test", "Years of Go?", "SRE @ Acme", prof)
    assert attention.get(rid)["notify_state"] == "delivered"
    q_msg = json.loads(reqs[-1].data.decode("utf-8"))["message"]
    assert "Years of Go?" in q_msg["notification"]["body"]
    assert q_msg["data"] == {"kind": "question", "job_id": "", "attention_id": str(rid)}

    job = {"id": 99, "title": "SRE", "company": "Acme", "location": "Remote", "url": "https://acme.test/99"}
    assert autopilot.high_match_alert(prof, job, 95, ["Go"]) is True
    j_msg = json.loads(reqs[-1].data.decode("utf-8"))["message"]
    assert j_msg["data"] == {"kind": "job_match", "job_id": "99"}


def test_fcm_sender_keeps_tokens_on_payload_400_and_bare_404(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path)
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    for tok in ("tok-bare-404", "tok-payload-400", "tok-generic-400", "tok-msg-bad", "tok-field-bad"):
        notify.save_fcm_token(tok)

    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "tok-auth"))

    def fake_urlopen(req, timeout=0):
        tok = json.loads(req.data.decode("utf-8"))["message"]["token"]
        if tok == "tok-bare-404":
            raise _http_error(req.full_url, 404, {"error": {"code": 404, "message": "Requested entity was not found.", "status": "NOT_FOUND"}})
        if tok == "tok-payload-400":
            raise _http_error(
                req.full_url,
                400,
                {
                    "error": {
                        "code": 400,
                        "message": "Message is too big",
                        "status": "INVALID_ARGUMENT",
                        "details": [{"@type": "type.googleapis.com/google.rpc.BadRequest", "fieldViolations": [{"field": "message.notification.body"}]}],
                    }
                },
            )
        if tok == "tok-generic-400":
            raise _http_error(req.full_url, 400, {"error": {"code": 400, "message": "Invalid value", "status": "INVALID_ARGUMENT"}})
        if tok == "tok-msg-bad":
            raise _http_error(
                req.full_url,
                400,
                {"error": {"code": 400, "message": "The registration token is not a valid FCM registration token", "status": "INVALID_ARGUMENT"}},
            )
        if tok == "tok-field-bad":
            raise _http_error(
                req.full_url,
                400,
                {
                    "error": {
                        "code": 400,
                        "message": "Invalid argument",
                        "status": "INVALID_ARGUMENT",
                        "details": [{"@type": "type.googleapis.com/google.rpc.BadRequest", "fieldViolations": [{"field": "message.token"}]}],
                    }
                },
            )
        return _OkResp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    assert notify.fcm("Alert", "Body") is False
    assert core.kv_get("fcm_tokens") == ["tok-generic-400", "tok-payload-400", "tok-bare-404"]


def test_fcm_sender_bounds_utf8_payload_and_coerces_inputs(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path)
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    notify.save_fcm_token("tok-" + "a" * 156)
    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "tok-auth"))
    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _OkResp())

    assert notify.fcm("🎉" * 200, "📬 " + "é" * 3000, kind="reply", job_id="123") is True
    raw = reqs[-1].data
    assert len(raw) <= 4096
    notif = json.loads(raw.decode("utf-8"))["message"]["notification"]
    assert 0 < len(notif["title"].encode("utf-8")) <= 200
    assert notif["title"].startswith("🎉") and "\ufffd" not in notif["title"]
    assert notif["body"].startswith("📬 é") and "\ufffd" not in notif["body"]

    assert notify.fcm(None, 12345) is True
    assert json.loads(reqs[-1].data.decode("utf-8"))["message"]["notification"] == {"title": "", "body": "12345"}


def test_fcm_token_updates_are_atomic_across_connections():
    notify.save_fcm_token("tok-1")
    c_ext = core.db()
    try:
        c_ext.execute("BEGIN IMMEDIATE")
        c_ext.execute(
            "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("fcm_tokens", json.dumps(["tok-ext", "tok-1"])),
        )
        t = threading.Thread(target=notify.save_fcm_token, args=("tok-2",))
        t.start()
        time.sleep(0.15)
        c_ext.commit()
    finally:
        c_ext.close()
    t.join(timeout=15)
    assert core.kv_get("fcm_tokens") == ["tok-2", "tok-ext", "tok-1"]

    c_ext2 = core.db()
    try:
        c_ext2.execute("BEGIN IMMEDIATE")
        c_ext2.execute(
            "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("fcm_tokens", json.dumps(["tok-new", "tok-2", "tok-ext", "tok-1"])),
        )
        t2 = threading.Thread(target=notify._remove_fcm_tokens, args=({"tok-1"},))
        t2.start()
        time.sleep(0.15)
        c_ext2.commit()
    finally:
        c_ext2.close()
    t2.join(timeout=15)
    assert core.kv_get("fcm_tokens") == ["tok-new", "tok-2", "tok-ext"]


def test_fcm_isolates_storage_fs_and_malformed_details_errors(tmp_path, monkeypatch):
    from google.oauth2 import service_account

    key_path = _make_service_account_file(tmp_path)
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_FILE", str(key_path))
    notify.save_fcm_token("tok-good")
    notify.save_fcm_token("tok-dead")
    notify.save_fcm_token("tok-bad-details")

    with monkeypatch.context() as mp:
        mp.setattr(Path, "is_file", lambda self: (_ for _ in ()).throw(PermissionError("denied")))
        assert notify.fcm_ready() is False
        assert notify.fcm("Alert", "Body") is False

    with monkeypatch.context() as mp:
        mp.setattr(core, "kv_get", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
        assert notify.fcm_ready() is False
        assert notify.fcm("Alert", "Body") is False
        sent_map = {}
        assert notify.push({"notifications": {}}, "Alert", "Body", sent=sent_map) is False

    monkeypatch.setattr(service_account.Credentials, "refresh", lambda self, _req: setattr(self, "token", "tok-auth"))

    def fake_urlopen(req, timeout=0):
        tok = json.loads(req.data.decode("utf-8"))["message"]["token"]
        if tok == "tok-dead":
            raise _http_error(
                req.full_url,
                404,
                {
                    "error": {
                        "code": 404,
                        "status": "NOT_FOUND",
                        "details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", "errorCode": "UNREGISTERED"}],
                    }
                },
            )
        if tok == "tok-bad-details":
            raise _http_error(req.full_url, 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": "not-a-list"}})
        return _OkResp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    with monkeypatch.context() as mp:
        mp.setattr(notify, "_remove_fcm_tokens", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
        assert notify.fcm("Alert", "Body") is True

    with monkeypatch.context() as mp:
        mp.setattr(notify, "fcm", lambda *a, **k: False)
        mp.setattr(notify, "fcm_ready", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ready boom")))
        mp.setattr(notify, "ntfy", lambda *a, **k: True)
        sent_map2 = {}
        assert notify.push({"notifications": {"ntfy_topic": "synthetic_topic_123456"}}, "Alert", "Body", sent=sent_map2) is True
        assert sent_map2 == {"ntfy": True}





