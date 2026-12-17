"""Round 9b pass-3 fixes: tests for N9, N10, N20, N21."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_r9_notify import P, env, sent  # noqa: E402,F401  (shared fixtures)

import attention  # noqa: E402
import autopilot  # noqa: E402
import core  # noqa: E402
import notify  # noqa: E402
import selected_apply  # noqa: E402


class _Resp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ---------------------------------------------------------------- N9: request/notify/wait lifecycle and run cleanup
def test_n9_deadline_during_notify_expires_request_and_clears_value(monkeypatch):
    seen_rids = []

    def deadline_open_in_push(p, title, text, url="", **_kw):
        seen_rids.append(attention.pending()[0]["id"])
        raise selected_apply.JobTimedOut()

    monkeypatch.setattr(notify, "push", deadline_open_in_push)
    with pytest.raises(selected_apply.JobTimedOut):
        attention.ask_value("otp", "Workday", "https://x.test/otp", "Enter code", "SRE @ Acme", P)

    assert len(seen_rids) == 1
    row = attention.get(seen_rids[0])
    assert row["status"] == "expired"
    assert not row["value"]
    assert attention.answer_or_remember(seen_rids[0], "111222") == {"closed": False, "saved_for_next_time": False}

    def deadline_after_answer_in_push(p, title, text, url="", **_kw):
        rid = attention.pending()[0]["id"]
        seen_rids.append(rid)
        attention.answer(rid, "654321")
        raise selected_apply.JobTimedOut()

    monkeypatch.setattr(notify, "push", deadline_after_answer_in_push)
    with pytest.raises(selected_apply.JobTimedOut):
        attention.ask_value("otp", "Workday", "https://x.test/otp", "Enter code", "SRE @ Acme", P)

    row2 = attention.get(seen_rids[1])
    assert row2["status"] == "expired"
    assert not row2["value"]


def test_n9_deadline_between_request_and_wait_expires_request(monkeypatch, sent):
    monkeypatch.setenv("DISPLAY", ":99")

    def explode_log(_msg):
        raise selected_apply.JobTimedOut()

    with pytest.raises(selected_apply.JobTimedOut):
        attention.ask_and_wait("login", "Workday", "https://x.test/login", "Sign in", lambda: False,
                               job="SRE @ Acme", log=explode_log, profile=P)

    rows = attention.pending()
    assert rows == []
    with attention._db() as c:
        row = dict(c.execute("SELECT * FROM attention ORDER BY id DESC LIMIT 1").fetchone())
    assert row["status"] == "expired"


def test_n9_expire_run_requests_clears_killed_worker_and_keeps_session_check(tmp_path, monkeypatch):
    db_path = tmp_path / "hub.db"
    monkeypatch.setattr(core, "DB_PATH", db_path)
    monkeypatch.setenv("JOBHUB_DB", str(db_path))

    # A non-waiting session_check login request in the same run must survive run exit.
    monkeypatch.setenv("JOBHUB_RUN_ID", "run-killed-1")
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    login_rid = attention.request("login", "LinkedIn", "https://linkedin.com/login", "Session expired", profile=P)

    worker_code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); "
        "import attention; "
        "attention.ask_value('otp', 'Workday', 'https://x.test/otp', 'Enter code', 'SRE @ Acme', "
        "{'human_help': {'enabled': True, 'wait_minutes': 10}, 'notifications': {}}, sleep=lambda s: __import__('time').sleep(0.2))"
    )
    hub_dir = str(Path(__file__).resolve().parents[1] / "hub")
    child_env = dict(os.environ, JOBHUB_DB=str(db_path), JOBHUB_RUN_ID="run-killed-1")
    child_env.pop("JOBHUB_API_TOKEN", None)
    proc = subprocess.Popen([sys.executable, "-c", worker_code, hub_dir], env=child_env)
    try:
        otp_rid = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            opens = [r for r in attention.pending() if r["kind"] == "otp"]
            if opens:
                otp_rid = opens[0]["id"]
                break
            time.sleep(0.05)
        assert otp_rid is not None, "synthetic worker never inserted its OTP attention request"
    finally:
        proc.kill()
        proc.wait(timeout=5)

    # Reconciling / expiring the killed run closes its waiting request and prevents subsequent answers.
    expired_count = attention.expire_run_requests("run-killed-1")
    assert expired_count == 1
    otp_row = attention.get(otp_rid)
    assert otp_row["status"] == "expired"
    assert not otp_row["value"]
    assert attention.answer(otp_rid, "123456") is False
    assert attention.get(login_rid)["status"] == "open"

    # Also verify a value that landed just before forced termination is cleared.
    proc2 = subprocess.Popen([sys.executable, "-c", worker_code, hub_dir], env=child_env)
    try:
        otp_rid2 = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            opens = [r for r in attention.pending() if r["kind"] == "otp"]
            if opens:
                otp_rid2 = opens[0]["id"]
                break
            time.sleep(0.05)
        assert otp_rid2 is not None
        assert attention.answer(otp_rid2, "998877")
    finally:
        proc2.kill()
        proc2.wait(timeout=5)

    assert attention.expire_run_requests("run-killed-1") == 1
    otp_row2 = attention.get(otp_rid2)
    assert otp_row2["status"] == "expired"
    assert not otp_row2["value"]
    assert attention.get(login_rid)["status"] == "open"


# ---------------------------------------------------------------- N20: stale read before claim must not resend channel
def test_n20_retry_reads_accepted_channels_in_claim_transaction(monkeypatch):
    prof = {"human_help": {"enabled": True, "wait_minutes": 15},
            "notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42"}}
    monkeypatch.setattr(attention.core, "load_profile", lambda: prof)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)

    monkeypatch.delenv("JOBHUB_API_TOKEN")
    rid = attention.request("question", "Acme", "https://acme.test", "Notice period?", "SRE @ Acme", prof)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)

    calls = {"ntfy": 0, "telegram": 0}
    ntfy_results = iter([False, True])

    def fake_ntfy(p, title, text, click="", **_kw):
        calls["ntfy"] += 1
        return next(ntfy_results)

    def fake_tg(p, text):
        calls["telegram"] += 1
        return True

    monkeypatch.setattr(notify, "ntfy", fake_ntfy)
    monkeypatch.setattr(notify, "telegram", fake_tg)

    t0 = time.time()

    def worker_a_clock():
        # Worker A already ran get(rid) and saw notify_channels=''. Before it claims the row,
        # Worker B claims, delivers Telegram, fails ntfy, and stores retry time.
        attention._notify(rid, prof, now=lambda: t0 + 1.0)
        return t0 + 20.0  # past Worker B's backoff so Worker A's claim succeeds

    assert attention._notify(rid, prof, now=worker_a_clock) is True
    assert calls == {"ntfy": 2, "telegram": 1}
    row = attention.get(rid)
    assert row["notify_state"] == "delivered" and row["notified"] == 1


# ---------------------------------------------------------------- N21: explicit flag, guarded URL parsing, channel isolation
def test_n21_job_alert_with_answer_shaped_url_has_no_answer_action(monkeypatch):
    reqs, tg = [], []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _Resp())
    monkeypatch.setattr(notify, "telegram", lambda p, text: tg.append(text) or True)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)

    prof = {"notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42",
                              "alert_job_matches": True}}
    # Same-origin URL shaped like the answer route (both empty params and populated params).
    for idx, bad_url in enumerate([
        "https://jobs.example.com/api/v1/attention/answer?id=&k=",
        "https://jobs.example.com/api/v1/attention/answer?id=1&k=" + "a" * 64,
    ], start=101):
        reqs.clear()
        tg.clear()
        job = {"id": idx, "title": "SRE", "company": "Acme", "location": "Remote", "url": bad_url}
        assert autopilot.high_match_alert(prof, job, 95, ["Linux"]) is True
        assert len(reqs) == 1
        assert "actions" not in {k.lower() for k, _ in reqs[0].header_items()}
        assert len(tg) == 1 and bad_url in tg[0]


def test_n21_malformed_url_does_not_abort_push_before_telegram(monkeypatch):
    reqs, tg = [], []
    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or _Resp())
    monkeypatch.setattr(notify, "telegram", lambda p, text: tg.append(text) or True)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)

    prof = {"notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42",
                              "alert_job_matches": True}}
    bad_url = "https://[invalid-authority/job/42"
    job = {"id": 201, "title": "SRE", "company": "Acme", "location": "Remote", "url": bad_url}
    assert autopilot.high_match_alert(prof, job, 95, ["Linux"]) is True
    assert len(tg) == 1 and bad_url in tg[0]
    for req in reqs:
        assert "actions" not in {k.lower() for k, _ in req.header_items()}


def test_n21_channel_exceptions_are_isolated(monkeypatch):
    prof = {"notifications": {"ntfy_topic": "synthetic_topic_123456", "telegram_chat_id": "42"}}
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)

    # ntfy raises unexpectedly -> Telegram still delivers
    monkeypatch.setattr(notify, "ntfy", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("ntfy boom")))
    tg_calls = []
    monkeypatch.setattr(notify, "telegram", lambda p, text: tg_calls.append(text) or True)
    sent_map = {}
    assert notify.push(prof, "Title", "Body", "https://example.test/job", sent=sent_map) is True
    assert len(tg_calls) == 1
    assert sent_map == {"ntfy": False, "telegram": True}

    # telegram raises unexpectedly -> ntfy still delivers
    ntfy_calls = []
    monkeypatch.setattr(notify, "ntfy", lambda *a, **kw: ntfy_calls.append(a) or True)
    monkeypatch.setattr(notify, "telegram", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("tg boom")))
    sent_map2 = {}
    assert notify.push(prof, "Title", "Body", "https://example.test/job", sent=sent_map2) is True
    assert len(ntfy_calls) == 1
    assert sent_map2 == {"ntfy": True, "telegram": False}


# ---------------------------------------------------------------- N10: deploy recreates Caddy on every successful deploy
def test_n10_deploy_recreates_caddy_unconditionally_on_success():
    deploy = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "docker compose up -d --force-recreate --no-deps caddy" in deploy
    assert 'OLDC=' not in deploy
    assert '[ "$OLDC"' not in deploy
