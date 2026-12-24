"""Round 9: phone alerts (ntfy setup, status, test push) and the answer page for question / otp requests."""
import logging
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import attention  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import notify  # noqa: E402
import phone_alerts  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}
P = {"human_help": {"enabled": True, "wait_minutes": 1}, "notifications": {}}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", TOKEN)
    monkeypatch.setenv("JOBHUB_REMOTE_BROWSER_URL", "https://jobs.example.com/browser/vnc.html")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=50, window=60, ban=60))
    return TestClient(api.create_app())


@pytest.fixture
def tmp_profile(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text()
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "data" / "resume.pdf"))
    p = tmp_path / "profile.yaml"
    p.write_text(src)
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "secrets").mkdir()
    (tmp_path / "data").mkdir(exist_ok=True)
    return p


def _notifications(p: Path) -> dict:
    return (yaml.safe_load(p.read_text()) or {}).get("notifications") or {}


def _set_notifications(p: Path, n: dict) -> None:
    data = yaml.safe_load(p.read_text())
    data["notifications"] = n
    p.write_text(yaml.safe_dump(data, sort_keys=False))


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, url="", **_kw: calls.append((title, text, url)) or True)
    return calls


# ---------------------------------------------------------------- 1. setup
def test_new_topic_passes_ntfy_own_check(monkeypatch):
    topic = phone_alerts.new_topic()
    assert phone_alerts.topic_ok(topic) and len(topic) >= 12
    reqs = []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or R())
    assert notify.ntfy({"notifications": {"ntfy_topic": topic}}, "t", "x")
    assert reqs[0].full_url == f"https://ntfy.sh/{topic}"


def test_setup_creates_topic_and_saves_it_through_profile(client, tmp_profile):
    r = client.post("/api/v1/notifications/ntfy/setup", headers=H, json={})
    assert r.status_code == 200
    body = r.json()
    topic = body["topic"]
    assert phone_alerts.topic_ok(topic)
    assert body["configured"] is True and body["server"] == "https://ntfy.sh"
    assert body["subscribe_url"] == f"ntfy://ntfy.sh/{topic}"
    assert body["web_url"] == f"https://ntfy.sh/{topic}"
    assert body["install_url"] == "https://play.google.com/store/apps/details?id=io.heckel.ntfy"
    assert body["fdroid_url"] == "https://f-droid.org/packages/io.heckel.ntfy/"
    n = _notifications(tmp_profile)
    assert n["ntfy_topic"] == topic and n["ntfy_server"] == "https://ntfy.sh"
    # the rest of the profile is kept
    assert yaml.safe_load(tmp_profile.read_text())["safety"]["dry_run_default"] is True


def test_setup_keeps_valid_topic_and_server_unless_rotate(client, tmp_profile):
    _set_notifications(tmp_profile, {"ntfy_topic": "synthetic_topic_123456", "ntfy_server": "https://push.example.org",
                                     "telegram_chat_id": "42"})
    body = client.post("/api/v1/notifications/ntfy/setup", headers=H, json={}).json()
    assert body["topic"] == "synthetic_topic_123456"
    assert body["subscribe_url"] == "ntfy://push.example.org/synthetic_topic_123456"
    assert body["web_url"] == "https://push.example.org/synthetic_topic_123456"
    body2 = client.post("/api/v1/notifications/ntfy/setup", headers=H, json={"rotate": True}).json()
    assert body2["topic"] != "synthetic_topic_123456" and phone_alerts.topic_ok(body2["topic"])
    n = _notifications(tmp_profile)
    assert n["ntfy_topic"] == body2["topic"]
    assert n["ntfy_server"] == "https://push.example.org" and n["telegram_chat_id"] == "42"


def test_setup_replaces_invalid_topic(client, tmp_profile):
    _set_notifications(tmp_profile, {"ntfy_topic": "short"})
    topic = client.post("/api/v1/notifications/ntfy/setup", headers=H).json()["topic"]
    assert topic != "short" and phone_alerts.topic_ok(topic)


def test_notification_routes_need_auth(client, tmp_profile):
    assert client.post("/api/v1/notifications/ntfy/setup").status_code == 401
    assert client.get("/api/v1/notifications/status").status_code == 401
    assert client.post("/api/v1/notifications/test").status_code == 401


def test_topic_never_in_logs_or_stdout(client, tmp_profile, caplog, capsys, monkeypatch):
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    caplog.set_level(logging.DEBUG)
    topic = client.post("/api/v1/notifications/ntfy/setup", headers=H).json()["topic"]
    st = client.get("/api/v1/notifications/status", headers=H)
    t = client.post("/api/v1/notifications/test", headers=H)
    out = capsys.readouterr()
    assert topic not in caplog.text and topic not in out.out and topic not in out.err
    assert topic not in st.text and topic not in t.text
    assert all(topic not in f.read_text(errors="ignore") for f in Path(core.RUNS).rglob("*.log"))


# ---------------------------------------------------------------- 2. status
def test_status_shows_hint_only(client, tmp_profile):
    st = client.get("/api/v1/notifications/status", headers=H).json()
    assert st == {"ntfy": {"configured": False, "server": "https://ntfy.sh", "topic_hint": ""},
                  "telegram": {"configured": False}, "fcm": {"configured": False, "devices": 0}, "last_test": {"at": None, "sent": None}}
    _set_notifications(tmp_profile, {"ntfy_topic": "abcsynthetic_topic_99"})
    st = client.get("/api/v1/notifications/status", headers=H).json()
    assert st["ntfy"] == {"configured": True, "server": "https://ntfy.sh", "topic_hint": "abc..."}
    assert "abcsynthetic_topic_99" not in str(st)


def test_status_telegram_configured(client, tmp_profile, monkeypatch):
    _set_notifications(tmp_profile, {"telegram_chat_id": "9876543210"})
    monkeypatch.setattr(notify, "_token", lambda: "synthetic-bot-token")
    st = client.get("/api/v1/notifications/status", headers=H)
    assert st.json()["telegram"] == {"configured": True}
    assert "synthetic-bot-token" not in st.text and "9876543210" not in st.text


# ---------------------------------------------------------------- 3. test push
def test_test_push_not_configured(client, tmp_profile):
    r = client.post("/api/v1/notifications/test", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["sent"] is False and body["channels"] == {"ntfy": False, "telegram": False, "fcm": False}
    assert body["message"]
    st = client.get("/api/v1/notifications/status", headers=H).json()
    assert st["last_test"]["sent"] is False and st["last_test"]["at"]


def test_test_push_sends_and_remembers(client, tmp_profile, monkeypatch):
    _set_notifications(tmp_profile, {"ntfy_topic": "synthetic_topic_123456"})
    got = []
    monkeypatch.setattr(notify, "ntfy", lambda p, title, text, click="": got.append(("ntfy", title, text)) or True)
    monkeypatch.setattr(notify, "telegram", lambda p, text: got.append(("tg", text)) and False)
    body = client.post("/api/v1/notifications/test", headers=H).json()
    assert body["sent"] is True and body["channels"] == {"ntfy": True, "telegram": False, "fcm": False}
    assert phone_alerts.TEST_TEXT in got[0][2]
    assert phone_alerts.TEST_TEXT == ("Test alert from your NextRole: if you can read this on your phone, "
                                      "alerts work.")
    st = client.get("/api/v1/notifications/status", headers=H).json()
    assert st["last_test"]["sent"] is True and st["last_test"]["at"]


# ---------------------------------------------------------------- 4. answer page + push link
def _expire(rid) -> str:
    """Move the deadline into the past; -> the signed k a link for the row would now carry."""
    with attention._db() as c:
        c.execute("UPDATE attention SET expires=? WHERE id=?", (time.time() - 1, rid))
    return attention.sign(rid, attention.get(rid)["expires"], "answer")


def _question(sent, reason="Why do you want this job?", kind="question", job="SRE @ Acme"):
    rid = attention.request(kind, "Acme Careers", "https://acme.test/job", reason, job, P)
    return rid, sent[-1]


def test_question_push_contains_answer_link(sent):
    rid, (title, text, url) = _question(sent)
    assert url.startswith(f"https://jobs.example.com/api/v1/attention/answer?id={rid}&k=")
    assert attention.link_ok(rid, url.split("k=")[1], "answer")
    assert "Type it in the app" in text


def test_question_push_without_public_origin_keeps_app_fallback(sent, monkeypatch):
    monkeypatch.delenv("JOBHUB_REMOTE_BROWSER_URL")
    _, (_, text, url) = _question(sent)
    assert url == "" and "Type it in the app" in text


def test_real_push_puts_link_in_telegram_text_and_ntfy_headers(monkeypatch):
    reqs, tg = [], []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or R())
    monkeypatch.setattr(notify, "telegram", lambda p, text: tg.append(text) or True)
    prof = dict(P, notifications={"ntfy_topic": "synthetic_topic_123456"})
    rid = attention.request("question", "Acme", "https://acme.test", "Years of Go?", "SRE @ Acme", prof)
    link = attention.answer_link(rid)
    assert link and link in tg[0]
    hdrs = {k.lower(): v for k, v in reqs[0].header_items()}
    assert hdrs["click"] == link
    assert hdrs["actions"] == f"view, Answer now, {link}, clear=true"
    hdrs["actions"].encode("ascii")


def test_actions_header_only_for_attention_links(monkeypatch):
    reqs = []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or R())
    p = {"notifications": {"ntfy_topic": "synthetic_topic_123456"}}
    assert notify.ntfy(p, "Strong match", "x", "https://jobs.board.test/job/1")
    assert notify.ntfy(p, "Bounce", "x")
    for req in reqs:
        assert "actions" not in {k.lower() for k, _ in req.header_items()}


def test_answer_page_escapes_hostile_text(client, sent):
    rid, (_, _, url) = _question(sent, reason="<script>alert(1)</script>", job="<b>x</b> @ <i>Co</i>")
    r = client.get(url.replace("https://jobs.example.com", ""))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<script>alert(1)</script>" not in r.text and "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    assert "<b>x</b>" not in r.text and "&lt;b&gt;x&lt;/b&gt;" in r.text
    assert "Acme Careers" in r.text and 'name="viewport"' in r.text and 'maxlength="1000"' in r.text
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("bad", ["bad", "0" * 64, ""])
def test_answer_page_refuses_wrong_k_without_state_change(client, sent, bad):
    rid, _ = _question(sent)
    before = attention.get(rid)
    assert client.get(f"/api/v1/attention/answer?id={rid}&k={bad}").status_code == 403
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": bad, "value": "hacked"})
    assert r.status_code == 403
    assert attention.get(rid) == before


def test_answer_page_refuses_expired_get(client, sent):
    rid, (_, _, url) = _question(sent)
    old_k = url.split("k=")[1]
    k = _expire(rid)
    for kk in (old_k, k):
        assert client.get(f"/api/v1/attention/answer?id={rid}&k={kk}").status_code == 403
    assert attention.get(rid)["status"] == "open" and not attention.get(rid)["value"]


def test_answer_page_refuses_login_requests(client, sent):
    rid = attention.request("login", "Workday", "u", "r", profile=P)
    k = attention.sign(rid, attention.get(rid)["expires"], "browser")
    assert client.get(f"/api/v1/attention/answer?id={rid}&k={k}").status_code == 403
    assert client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "x"}).status_code == 403
    assert attention.get(rid)["status"] == "open"


def test_post_stores_once_and_second_post_does_not_overwrite(client, sent):
    rid, (_, _, url) = _question(sent)
    k = url.split("k=")[1]
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": " Because I like SRE "})
    assert r.status_code == 200 and "Thank you" in r.text
    row = attention.get(rid)
    assert row["status"] == "done" and row["value"] == "Because I like SRE"
    r2 = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "changed"})
    assert r2.status_code == 200 and "already" in r2.text.lower()
    assert attention.get(rid)["value"] == "Because I like SRE"
    # the page itself is gone once answered
    assert client.get(f"/api/v1/attention/answer?id={rid}&k={k}").status_code == 403


def test_post_otp_answer(client, sent):
    rid, (_, _, url) = _question(sent, reason="Code sent to your phone", kind="otp")
    k = url.split("k=")[1]
    assert "Thank you" in client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "123456"}).text
    assert attention.get(rid)["value"] == "123456"


def test_post_after_expiry_is_remembered_and_page_says_so(client, sent):
    rid, _ = _question(sent, reason="Notice period (days)?")
    k = _expire(rid)  # the deadline passed and nothing swept the row yet
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "30"})
    assert r.status_code == 200 and "expired" in r.text.lower() and "saved" in r.text.lower()
    assert form_qa.answers()["notice period days"] == "30"
    assert attention.get(rid)["status"] == "expired"


def test_post_after_expiry_otp_is_not_saved(client, sent):
    rid, (_, _, url) = _question(sent, reason="Code?", kind="otp")
    k = url.split("k=")[1]
    with attention._db() as c:
        c.execute("UPDATE attention SET status='expired' WHERE id=?", (rid,))
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "123456"})
    assert r.status_code == 200 and "expired" in r.text.lower()
    assert not attention.get(rid)["value"] and form_qa.all_questions() == []


def test_post_value_over_the_limit_is_refused(client, sent):
    rid, (_, _, url) = _question(sent)
    k = url.split("k=")[1]
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "x" * 1001})
    assert r.status_code == 422
    assert attention.get(rid)["status"] == "open"
