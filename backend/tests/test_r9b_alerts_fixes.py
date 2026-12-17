"""Round 9b: fixes for the phone-alert findings P1-P7 of the independent review (codex-verify-2)."""
import logging
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_r9_notify import P, _expire, _question, env, sent  # noqa: E402,F401  (shared fixtures and helpers)

import api  # noqa: E402
import attention  # noqa: E402
import form_qa  # noqa: E402
import notify  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    return TestClient(api.create_app())


class _Resp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ---------------------------------------------------------------- P1: an answer signature is not a browser capability
@pytest.mark.parametrize("kind", ["otp", "question"])
def test_answer_signature_cannot_open_the_remote_browser(client, sent, kind):
    rid, (_, _, url) = _question(sent, reason="Code or question", kind=kind)
    k = url.split("k=")[1]
    r = client.get(f"/api/v1/attention/open?id={rid}&k={k}", follow_redirects=False)
    assert r.status_code == 403 and "ajs_browser" not in r.headers.get("set-cookie", "")
    # even a browser-purpose signature does not turn a value request into browser access
    kb = attention.sign(rid, attention.get(rid)["expires"], "browser")
    r = client.get(f"/api/v1/attention/open?id={rid}&k={kb}", follow_redirects=False)
    assert r.status_code == 403 and "ajs_browser" not in r.headers.get("set-cookie", "")
    assert attention.open_link(rid) == ""


@pytest.mark.parametrize("kind", ["login", "human_check"])
def test_browser_links_still_work_and_cannot_answer(client, sent, kind):
    rid = attention.request(kind, "Workday", "https://x", "r", profile=P)
    url = sent[-1][2]
    assert "/api/v1/attention/open?id=" in url
    k = url.split("k=")[1]
    r = client.get(url.replace("https://jobs.example.com", ""), follow_redirects=False)
    assert r.status_code == 303 and "ajs_browser=" in r.headers.get("set-cookie", "")
    assert not attention.link_ok(rid, k, "answer")
    assert client.get(f"/api/v1/attention/answer?id={rid}&k={k}").status_code == 403


def test_signing_purposes_differ():
    assert attention.sign(1, 100.0, "answer") != attention.sign(1, 100.0, "browser")


# ---------------------------------------------------------------- P2: the signed key never reaches an access log
def test_uvicorn_access_log_redacts_the_signed_key(client):
    secret = "a" * 64
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4:5", "GET", f"/api/v1/attention/answer?id=7&k={secret}", "1.1", 200), None)
    assert logging.getLogger("uvicorn.access").filter(record)
    msg = record.getMessage()
    assert secret not in msg and "id=7&k=REDACTED" in msg and '"GET /api/v1/attention/answer' in msg
    # installed once, however many apps are created
    api.create_app()
    assert sum(type(f).__name__ == "_RedactQuery" for f in logging.getLogger("uvicorn.access").filters) == 1


def test_caddy_access_log_redacts_the_signed_key():
    caddy = (Path(__file__).resolve().parents[2] / "deploy" / "Caddyfile").read_text()
    log_block = caddy[caddy.index("\tlog {"):]
    assert "format filter" in log_block and "request>uri query" in log_block and "replace k REDACTED" in log_block
    assert "wrap console" in log_block


@pytest.mark.parametrize("path,key", [("/api/v1/browser/enter?t={v}", "t"), ("/api/v1/whatsapp/webhook?s={v}", "s")])
def test_uvicorn_access_log_redacts_the_other_query_secrets(client, path, key):
    # The remote-browser ticket (t) and the WhatsApp webhook secret (s) also travel in the query string.
    secret = "b" * 43
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4:5", "GET", path.format(v=secret), "1.1", 200), None)
    assert logging.getLogger("uvicorn.access").filter(record)
    assert secret not in record.getMessage() and f"?{key}=REDACTED" in record.getMessage()


def test_caddy_access_log_redacts_the_other_query_secrets():
    caddy = (Path(__file__).resolve().parents[2] / "deploy" / "Caddyfile").read_text()
    log_block = caddy[caddy.index("\tlog {"):]
    assert "replace t REDACTED" in log_block and "replace s REDACTED" in log_block


# ---------------------------------------------------------------- P3: a bot that stops waiting expires its request
class _Deadline(BaseException):
    pass


def _interrupt(*_a):
    raise _Deadline()


def test_interrupted_question_wait_expires_the_request(sent):
    rid, _ = _question(sent, reason="Notice period (days)?")
    with pytest.raises(_Deadline):
        attention.wait_value(rid, sleep=_interrupt)
    assert attention.get(rid)["status"] == "expired"
    res = attention.answer_or_remember(rid, "30")  # answered "before" the original 15-minute deadline
    assert res["closed"] is False and res["saved_for_next_time"] is True
    assert not attention.get(rid)["value"]


def test_interrupted_otp_wait_clears_a_stored_code(sent):
    rid, _ = _question(sent, reason="Code sent to your phone", kind="otp")

    def answer_then_interrupt(_s):
        attention.answer(rid, "482913")  # the code lands just as the job limit fires
        raise _Deadline()
    with pytest.raises(_Deadline):  # the first poll sees an open request, then sleeps
        attention.wait_value(rid, sleep=answer_then_interrupt)
    assert not attention.get(rid)["value"]
    rid2, _ = _question(sent, reason="Another code", kind="otp")
    with pytest.raises(_Deadline):
        attention.wait_value(rid2, sleep=_interrupt)
    assert attention.get(rid2)["status"] == "expired"
    assert attention.answer_or_remember(rid2, "111111") == {"closed": False, "saved_for_next_time": False}
    assert not attention.get(rid2)["value"]


def test_interrupted_login_wait_expires_the_request(sent):
    rid = attention.request("login", "Workday", "u", "r", profile=P)
    with pytest.raises(_Deadline):
        attention.wait(rid, lambda: False, sleep=_interrupt)
    assert attention.get(rid)["status"] == "expired"


# ---------------------------------------------------------------- P4: late answers use the canonical question
def _ask_through_real_prompt(monkeypatch, desc):
    import career_apply_browser
    import career_apply_decide
    monkeypatch.setattr(attention, "wait_value", lambda rid, **kw: None)  # the bot gave up before the answer came
    job = {"company": "Acme", "title": "SRE", "url": "https://acme.test/job"}
    ask_user = career_apply_browser.make_user_asker(P, job)
    n = career_apply_decide._ask_missing([desc], {}, job, ask_user, {"left": 3})
    assert n == 0
    rows = attention.history(1)
    assert rows["by_kind"] == {"question": 1}
    with attention._db() as c:
        return c.execute("SELECT id, reason FROM attention ORDER BY id DESC").fetchone()


def test_late_skill_answer_uses_the_canonical_key_from_ask_missing(client, sent, monkeypatch):
    rid, reason = _ask_through_real_prompt(
        monkeypatch, {"kind": "text", "label": "How many years of experience do you have with Ansible?",
                      "name": "q1", "required": True})
    assert reason.endswith("(0-50)")  # the real display prompt
    k = _expire(rid)
    bad = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "lots"})
    assert bad.status_code == 200 and "does not fit" in bad.text.lower()
    # only the unanswered claim row of _ask_missing exists
    assert [q for q in form_qa.all_questions() if q["answer"]] == [] and not attention.get(rid)["late_answered"]
    good = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "5"})
    assert good.status_code == 200 and "saved" in good.text.lower()
    saved = form_qa.answers()
    assert list(saved.values()) == ["5"]
    assert all("0 50" not in key and "how many" not in key for key in saved)
    assert "ansible" in next(iter(saved))


def test_late_choice_answer_must_be_one_of_the_choices(client, sent, monkeypatch):
    rid, _ = _ask_through_real_prompt(
        monkeypatch, {"kind": "select", "label": "Preferred shift pattern", "name": "q2", "required": True,
                      "options": [{"text": "Day"}, {"text": "Night"}]})
    k = _expire(rid)
    bad = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "whenever"})
    assert "does not fit" in bad.text.lower() and form_qa.all_questions() == []
    good = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "night"})
    assert "saved" in good.text.lower()
    assert form_qa.answers("Acme") == {"preferred shift pattern": "Night"}


# ---------------------------------------------------------------- P5: "Answer now" only for this server's answer links
@pytest.mark.parametrize("click", [
    "https://evil.test/api/v1/attention/answer?id=1&k=" + "a" * 64,          # another origin
    "https://jobs.board.test/job/1?next=/api/v1/attention/answer",           # a job URL that mentions the path
    "https://jobs.example.com/api/v1/attention/open?id=1&k=" + "a" * 64,     # own origin, browser route
    "https://jobs.example.com/api/v1/attention/answer/x?id=1&k=" + "a" * 64,  # not the exact route
    "http://jobs.example.com/api/v1/attention/answer?id=1&k=" + "a" * 64,    # not https
])
def test_no_answer_action_for_foreign_or_other_links(monkeypatch, click):
    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _Resp())
    assert notify.ntfy({"notifications": {"ntfy_topic": "synthetic_topic_123456"}}, "Strong match", "x", click)
    assert "actions" not in {k.lower() for k, _ in reqs[0].header_items()}


def test_answer_action_for_own_answer_link(monkeypatch):
    reqs = []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _Resp())
    link = "https://jobs.example.com/api/v1/attention/answer?id=1&k=" + "a" * 64
    assert notify.ntfy({"notifications": {"ntfy_topic": "synthetic_topic_123456"}}, "t", "x", link)
    assert {k.lower(): v for k, v in reqs[0].header_items()}["actions"] == f"view, Answer now, {link}, clear=true"


# ---------------------------------------------------------------- P6: a malformed signature is a normal failed attempt
@pytest.mark.parametrize("route", ["answer_get", "answer_post", "open"])
def test_malformed_unicode_signature_is_refused_and_counted(client, sent, route):
    rid, _ = _question(sent, kind="otp") if route != "open" else (attention.request("login", "W", "u", "r", profile=P), 0)
    before = attention.get(rid)
    bad = "é" * 64

    def hit():
        if route == "answer_get":
            return client.get(f"/api/v1/attention/answer?id={rid}&k={bad}")
        if route == "answer_post":
            return client.post("/api/v1/attention/answer", data={"id": rid, "k": bad, "value": "x"})
        return client.get(f"/api/v1/attention/open?id={rid}&k={bad}", follow_redirects=False)
    assert [hit().status_code for _ in range(4)] == [403, 403, 403, 429]
    assert attention.get(rid) == before


# ---------------------------------------------------------------- P7: a failed channel is retried, a delivered one is not
def test_partial_delivery_retries_only_the_failed_channel(monkeypatch):
    prof = {"human_help": {"enabled": True, "wait_minutes": 15},
            "notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42"}}
    monkeypatch.setattr(attention.core, "load_profile", lambda: prof)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)
    calls = {"ntfy": 0, "telegram": 0}
    ntfy_ok = iter([False, True])

    def fake_ntfy(p, title, text, click=""):
        calls["ntfy"] += 1
        return next(ntfy_ok)

    def fake_tg(p, text):
        calls["telegram"] += 1
        return True
    monkeypatch.setattr(notify, "ntfy", fake_ntfy)
    monkeypatch.setattr(notify, "telegram", fake_tg)
    rid = attention.request("question", "Acme", "u", "Notice period?", "SRE @ Acme", prof)
    row = attention.get(rid)
    assert calls == {"ntfy": 1, "telegram": 1}
    assert row["notify_state"] == "failed" and row["notified"] == 0
    assert attention.notify_pending(now=lambda: time.time() + 30) == 1
    assert calls == {"ntfy": 2, "telegram": 1}  # Telegram is not sent twice
    row = attention.get(rid)
    assert row["notify_state"] == "delivered" and row["notified"] == 1
    assert attention.notify_pending(now=lambda: time.time() + 600) == 0
    assert calls == {"ntfy": 2, "telegram": 1}


# ---------------------------------------------------------------- review pass 3 (C4): two processes migrate at once
def test_attention_migration_tolerates_a_column_added_by_another_process(env, monkeypatch):
    import sqlite3
    real_db = attention.core.db

    class _Racing:
        """A connection on which another process adds every new column between the column read and the ALTER."""

        def __init__(self, c):
            self.c = c

        def execute(self, sql, *args):
            if sql.startswith("ALTER TABLE attention ADD COLUMN"):
                self.c.execute(sql, *args)  # the other process wins the race
                raise sqlite3.OperationalError("duplicate column name: " + sql.split()[5])
            return self.c.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.c, name)

    with real_db() as c:  # an existing database from before this change: no qkey/expect/notify_channels
        c.execute("DROP TABLE IF EXISTS attention")
        c.execute(attention._TABLE)
    monkeypatch.setattr(attention.core, "db", lambda: _Racing(real_db()))
    c = attention._db()  # must not raise
    cols = {r[1] for r in c.execute("PRAGMA table_info(attention)")}
    assert {"qkey", "expect", "notify_channels", "late_answered"} <= cols
