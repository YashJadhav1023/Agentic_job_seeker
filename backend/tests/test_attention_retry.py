import time

import pytest

import attention
import notify


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setenv("JOBHUB_REMOTE_BROWSER_URL", "https://jobs.example.com/browser/vnc.html")
    monkeypatch.setenv("DISPLAY", ":99")


P = {"human_help": {"enabled": True, "wait_minutes": 10}, "notifications": {}}


def test_send_fails_once_then_succeeds_delivers_exactly_once(monkeypatch):
    outcomes = iter([False, True])
    attempts = []
    delivered = []

    def fake_push(p, title, text, url="", **_kw):
        ok = next(outcomes)
        attempts.append((title, ok))
        if ok:
            delivered.append((title, text, url))
        return ok

    monkeypatch.setattr(notify, "push", fake_push)
    monkeypatch.setattr(attention.core, "load_profile", lambda: P)

    t0 = time.time()
    rid = attention.request("login", "Workday", "https://x.example/login", "sign in", "SRE @ X", P)
    row = attention.get(rid)
    assert row["notify_state"] == "failed"
    assert row["notified"] == 0
    assert row["notify_attempts"] == 1
    assert len(delivered) == 0

    # Immediate retry before backoff elapses must not send.
    assert attention.notify_pending(now=lambda: t0 + 1.0) == 0
    assert len(attempts) == 1

    # Once backoff elapses, retry succeeds and marks delivered.
    assert attention.notify_pending(now=lambda: row["notify_next"] + 0.1) == 1
    row = attention.get(rid)
    assert row["notify_state"] == "delivered"
    assert row["notified"] == 1
    assert len(delivered) == 1

    # Subsequent sweeps never send again.
    assert attention.notify_pending(now=lambda: row["notify_next"] + 120.0) == 0
    assert len(delivered) == 1


def test_send_keeps_failing_bounded_retries_and_stops_at_expiry(monkeypatch):
    calls = []

    def always_fail(p, title, text, url="", **_kw):
        if len(calls) % 2 == 1:
            raise RuntimeError("network down")
        calls.append(title)
        return False

    monkeypatch.setattr(notify, "push", always_fail)
    monkeypatch.setattr(attention.core, "load_profile", lambda: P)

    # 1) Stops at expiry even if max attempts not reached.
    p_short = {"human_help": {"enabled": True, "wait_minutes": 1}, "notifications": {}}
    rid = attention.request("login", "Workday", "u", "r", profile=p_short)
    row = attention.get(rid)
    assert row["notify_state"] == "failed"
    assert row["notified"] == 0

    t = row["expires"] + 1.0
    assert attention.notify_pending(now=lambda: t) == 0
    calls_before_expiry_sweep = len(calls)
    assert attention.notify_pending(now=lambda: t + 100.0) == 0
    assert len(calls) == calls_before_expiry_sweep
    assert attention.get(rid)["notify_state"] == "failed"
    assert attention.get(rid)["notified"] == 0

    # 2) Bounded retries even with a long expiry window.
    calls.clear()
    p_long = {"human_help": {"enabled": True, "wait_minutes": 120}, "notifications": {}}
    rid2 = attention.request("human_check", "Naukri", "u", "check", profile=p_long)
    t2 = time.time()
    for _ in range(30):
        t2 += 120.0
        assert attention.notify_pending(now=lambda: t2) == 0

    row2 = attention.get(rid2)
    assert row2["notify_state"] == "failed"
    assert row2["notified"] == 0
    assert 2 <= row2["notify_attempts"] <= attention.MAX_NOTIFY_ATTEMPTS
    assert row2["notify_attempts"] < 30


def test_delivered_request_is_never_sent_again(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, url="", **_kw: calls.append(title) or True)
    monkeypatch.setattr(attention.core, "load_profile", lambda: P)

    rid = attention.request("otp", "Workday", "u", "Enter code", profile=P)
    assert len(calls) == 1
    row = attention.get(rid)
    assert row["notify_state"] == "delivered"
    assert row["notified"] == 1

    assert attention.notify_pending() == 0
    assert attention._notify(rid, P) is False
    assert len(calls) == 1


def test_answered_or_expired_request_is_never_alerted(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, url="", **_kw: calls.append(title) or True)
    monkeypatch.setattr(attention.core, "load_profile", lambda: P)

    # Create requests without token so request() does not alert immediately.
    monkeypatch.delenv("JOBHUB_API_TOKEN")
    rid_answered = attention.request("otp", "Workday", "u", "code", profile=P)
    rid_skipped = attention.request("login", "Workday", "u", "login", profile=P)
    rid_expired = attention.request("login", "Workday", "u", "login", profile={"human_help": {"wait_minutes": 0}})

    assert attention.answer(rid_answered, "998877")
    assert attention.resolve(rid_skipped, "skipped")

    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    future = time.time() + 5.0
    assert attention.notify_pending(now=lambda: future) == 0
    assert attention._notify(rid_answered, P) is False
    assert attention._notify(rid_skipped, P) is False
    assert attention._notify(rid_expired, P) is False
    assert calls == []


def test_old_database_schema_migrates_cleanly(monkeypatch):
    monkeypatch.setattr(notify, "push", lambda p, title, text, url="", **_kw: True)
    with attention.core.db() as c:
        c.execute("DROP TABLE IF EXISTS attention")
        c.execute(
            "CREATE TABLE attention("
            "id INTEGER PRIMARY KEY, kind TEXT, site TEXT, url TEXT, job TEXT, reason TEXT, "
            "status TEXT DEFAULT 'open', created REAL, expires REAL, resolved_at TEXT, notified INTEGER DEFAULT 0)"
        )
        c.execute(
            "INSERT INTO attention(kind,site,url,job,reason,created,expires,notified) VALUES(?,?,?,?,?,?,?,?)",
            ("login", "Workday", "u", "j", "r", time.time(), time.time() + 300, 0),
        )

    assert attention.notify_pending() == 1
    row = attention.pending()[0]
    assert row["notify_state"] == "delivered"
    assert row["notified"] == 1


def test_sending_state_prevents_concurrent_duplicate_alert(monkeypatch):
    seen_states = []
    concurrent_results = []

    def fake_push(p, title, text, url="", **_kw):
        row = attention.get(rid)
        seen_states.append(row["notify_state"])
        # Simulate a concurrent server sweep while send is in flight.
        concurrent_results.append(attention.notify_pending())
        return True

    monkeypatch.delenv("JOBHUB_API_TOKEN")
    rid = attention.request("login", "Workday", "u", "r", profile=P)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(attention.core, "load_profile", lambda: P)
    monkeypatch.setattr(notify, "push", fake_push)

    assert attention._notify(rid, P) is True
    assert seen_states == ["sending"]
    assert concurrent_results == [0]
    assert attention.get(rid)["notify_state"] == "delivered"
    assert attention.get(rid)["notified"] == 1

