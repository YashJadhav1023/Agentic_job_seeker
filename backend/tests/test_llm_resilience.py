"""LLM failover (primary -> local fallback), shared circuit breaker, and daily usage metrics."""
import email.utils
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

import core
import keys
import llm
import llm_resilience as res
import post_analyzer

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
PRIMARY_KEY = "gsk_primarysecret123456"
PROMPT = "PROMPT-MARKER-7731 please classify"
REPLY = "REPLY-MARKER-9942"
HUB_DIR = str(Path(__file__).resolve().parent.parent / "hub")


class Resp:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def groq_ok(content=None, usage=(100, 20)):
    return Resp({"choices": [{"message": {"content": content or json.dumps({"who": REPLY})}}],
                 "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}})


def ollama_ok(content=None):
    return Resp({"message": {"content": content or json.dumps({"who": "local"})},
                 "usage": {"prompt_tokens": 7, "completion_tokens": 3}})


def http_error(url, code, retry_after=None):
    h = Message()
    if retry_after is not None:
        h["Retry-After"] = str(retry_after)
    return urllib.error.HTTPError(url, code, "err", h, None)


class Net:
    """Scripted urlopen: per-host queues of responses/exceptions; records every request."""

    def __init__(self):
        self.script = {"groq": [], "ollama": []}
        self.calls = []

    def __call__(self, req, timeout=None):
        host = "groq" if "groq.com" in req.full_url else "ollama" if "11434" in req.full_url else "other"
        self.calls.append({"host": host, "url": req.full_url, "headers": {k.lower(): v for k, v in req.header_items()},
                           "body": req.data})
        q = self.script.get(host) or []
        item = q.pop(0) if len(q) > 1 else (q[0] if q else groq_ok())
        if isinstance(item, BaseException):
            raise item
        return item

    def hosts(self):
        return [c["host"] for c in self.calls]


@pytest.fixture
def net(monkeypatch):
    n = Net()
    monkeypatch.setattr("urllib.request.urlopen", n)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    for var in ("JOBHUB_LLM_API_KEY", "LLM_API_KEY", "GROQ_API_KEY", "JOBHUB_FALLBACK_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", PRIMARY_KEY)
    return n


def conf(**kw):
    c = {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "llama-test",
         "fallback_provider": "ollama", "ollama_url": "http://127.0.0.1:11434", "fallback_local_model": "qwen2.5:0.5b",
         "timeout_sec": 5, "breaker_threshold": 2, "breaker_cooldown_sec": 60}
    c.update(kw)
    return c


def bname(c=None):
    return llm._breaker_name(llm.cfg({"llm": c or conf()}))


def dump_db():
    """Every value stored by the hub DB in the LLM telemetry tables, as one string."""
    with core.db() as c:
        rows = []
        for t in ("llm_breaker", "llm_metrics"):
            rows += [tuple(r) for r in c.execute(f"SELECT * FROM {t}").fetchall()]
        rows += [tuple(r) for r in c.execute("SELECT * FROM kv WHERE key LIKE 'llm_usage:%'").fetchall()]
    return json.dumps(rows, default=str)


# ------------------------------------------------------------------ failover
def test_primary_success_does_not_touch_fallback(net):
    net.script["groq"] = [groq_ok()]
    assert llm.chat_json(PROMPT, conf(), retries=0) == {"who": REPLY}
    assert net.hosts() == ["groq"]


@pytest.mark.parametrize("failure", [
    pytest.param(TimeoutError("timed out"), id="timeout"),
    pytest.param(urllib.error.URLError("connection refused"), id="refused"),
    pytest.param(http_error(GROQ_URL, 429), id="429"),
    pytest.param(http_error(GROQ_URL, 429, retry_after=30), id="429-retry-after-seconds"),
    pytest.param(http_error(GROQ_URL, 500), id="500"),
    pytest.param(http_error(GROQ_URL, 503), id="503"),
    pytest.param(Resp(b"<html>gateway</html>"), id="non-json"),
    pytest.param(Resp({"choices": []}), id="no-choices"),
    pytest.param(Resp({"error": "weird"}), id="unexpected-shape"),
    pytest.param(groq_ok(content="   "), id="empty-content"),
    pytest.param(groq_ok(content="sorry, no json here"), id="no-json-in-reply"),
])
def test_transient_failure_fails_over_to_local(net, failure):
    net.script["groq"] = [failure]
    net.script["ollama"] = [ollama_ok()]
    assert llm.chat_json(PROMPT, conf(), retries=0) == {"who": "local"}
    assert net.hosts() == ["groq", "ollama"]
    assert json.loads(net.calls[1]["body"])["model"] == "qwen2.5:0.5b"


def test_text_mode_fails_over_too(net):
    net.script["groq"] = [http_error(GROQ_URL, 502)]
    net.script["ollama"] = [ollama_ok("hello there")]
    assert llm.chat(PROMPT, conf(), retries=0) == "hello there"


def test_retries_exhausted_before_failover(net):
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, conf(), retries=2)
    assert net.hosts() == ["groq", "groq", "groq", "ollama"]


def test_retry_after_seconds_is_slept_then_failover(net, monkeypatch):
    slept = []
    monkeypatch.setattr(llm.time, "sleep", slept.append)
    net.script["groq"] = [http_error(GROQ_URL, 429, retry_after=2), groq_ok()]
    assert llm.chat_json(PROMPT, conf(), retries=1) == {"who": REPLY}
    assert slept == [2.0]
    assert net.hosts() == ["groq", "groq"]


def test_retry_after_http_date_parsed():
    when = email.utils.formatdate(time.time() + 120, usegmt=True)
    h = Message()
    h["Retry-After"] = when
    assert 100 < llm._retry_after(h) <= 120
    h.replace_header("Retry-After", "7")
    assert llm._retry_after(h) == 7.0
    h.replace_header("Retry-After", "garbage")
    assert llm._retry_after(h) is None
    assert llm._retry_after(Message()) is None
    past = Message()
    past["Retry-After"] = email.utils.formatdate(time.time() - 500, usegmt=True)
    assert llm._retry_after(past) == 0.0


def test_long_retry_after_extends_breaker_cooldown(net):
    net.script["groq"] = [http_error(GROQ_URL, 429, retry_after=600)]
    net.script["ollama"] = [ollama_ok()]
    c = conf(breaker_threshold=1, breaker_cooldown_sec=30)
    llm.chat_json(PROMPT, c, retries=0)
    st = res.breaker_state(bname(c))
    assert st["state"] == "open"
    assert st["open_until"] - time.time() > 500
    assert st["last_kind"] == "429"


def test_default_groq_120b_switches_to_20b_before_local(net):
    net.script["groq"] = [http_error(GROQ_URL, 429), groq_ok()]
    assert llm.chat_json(PROMPT, conf(model="openai/gpt-oss-120b"), retries=0) == {"who": REPLY}
    assert net.hosts() == ["groq", "groq"]
    assert json.loads(net.calls[1]["body"])["model"] == "openai/gpt-oss-20b"


def test_both_fail_raises_primary_error(net):
    net.script["groq"] = [http_error(GROQ_URL, 503)]
    net.script["ollama"] = [urllib.error.URLError("down")]
    with pytest.raises(llm.LLMError) as ei:
        llm.chat_json(PROMPT, conf(), retries=0)
    assert ei.value.status == 503


def test_non_transient_error_does_not_count_toward_breaker(net):
    net.script["groq"] = [http_error(GROQ_URL, 400)]
    net.script["ollama"] = [ollama_ok()]
    c = conf(breaker_threshold=1)
    llm.chat_json(PROMPT, c, retries=0)  # still answered by the fallback
    assert res.breaker_state(bname(c))["state"] == "closed"


# ------------------------------------------------------------------ explicit disabled fallback
@pytest.mark.parametrize("value", ["none", "None", "off", "disabled"])
def test_explicit_disabled_fallback_stays_disabled(net, value):
    net.script["groq"] = [http_error(GROQ_URL, 503)]
    with pytest.raises(llm.LLMError):
        llm.chat_json(PROMPT, conf(fallback_provider=value), retries=0)
    assert net.hosts() == ["groq"]


def test_disabled_fallback_is_not_gated_by_open_breaker(net):
    c = conf(fallback_provider="none", breaker_threshold=1)
    res.record_failure(bname(c), 1, 600)
    net.script["groq"] = [groq_ok()]
    assert llm.chat_json(PROMPT, c, retries=0) == {"who": REPLY}
    assert net.hosts() == ["groq"]


def test_disabled_primary_provider_none_still_raises(net):
    with pytest.raises(llm.LLMError):
        llm.chat_json(PROMPT, conf(provider="none"), retries=0)
    assert net.calls == []


# ------------------------------------------------------------------ credential isolation
def test_primary_credentials_never_sent_to_ollama(net):
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, conf(), retries=0)
    groq_call, local_call = net.calls
    assert groq_call["headers"]["authorization"] == "Bearer " + PRIMARY_KEY
    assert "authorization" not in local_call["headers"]
    assert PRIMARY_KEY.encode() not in local_call["body"]
    assert PRIMARY_KEY not in json.dumps(local_call["headers"])


def test_fallback_on_other_host_does_not_get_primary_key(net, monkeypatch):
    monkeypatch.setenv("JOBHUB_FALLBACK_API_KEY", "sk-fallbackonly123456")
    other = "https://api.other.example/v1/chat/completions"
    seen = []

    def fake(req, timeout=None):
        seen.append((req.full_url, {k.lower(): v for k, v in req.header_items()}))
        if "groq.com" in req.full_url:
            raise http_error(GROQ_URL, 500)
        return groq_ok()

    monkeypatch.setattr("urllib.request.urlopen", fake)
    c = conf(fallback_provider="openai", fallback_base_url="https://api.other.example/v1", fallback_model="m2")
    llm.chat_json(PROMPT, c, retries=0)
    assert seen[1][0] == other
    assert seen[1][1]["authorization"] == "Bearer sk-fallbackonly123456"
    assert PRIMARY_KEY not in json.dumps(seen[1][1])


def test_fallback_on_other_host_without_own_key_is_unavailable(net):
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    c = conf(fallback_provider="openai", fallback_base_url="https://api.other.example/v1", fallback_model="m2")
    with pytest.raises(llm.LLMError):
        llm.chat_json(PROMPT, c, retries=0)
    assert net.hosts() == ["groq"]  # nothing was sent to the other host with the Groq key


# ------------------------------------------------------------------ circuit breaker
def test_breaker_opens_after_threshold_and_skips_primary(net):
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    c = conf(breaker_threshold=2)
    llm.chat_json(PROMPT, c, retries=0)
    assert res.breaker_state(bname(c))["state"] == "closed"
    llm.chat_json(PROMPT, c, retries=0)
    assert res.breaker_state(bname(c))["state"] == "open"
    net.calls.clear()
    llm.chat_json(PROMPT, c, retries=0)
    assert net.hosts() == ["ollama"]  # primary not contacted while open


def test_success_resets_failure_count(net):
    c = conf(breaker_threshold=2)
    net.script["groq"] = [http_error(GROQ_URL, 500), groq_ok(), http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, c, retries=0)
    llm.chat_json(PROMPT, c, retries=0)
    llm.chat_json(PROMPT, c, retries=0)
    assert res.breaker_state(bname(c))["state"] == "closed"


def test_half_open_allows_exactly_one_probe():
    res.record_failure("p", 1, 10, now=1000.0)
    assert res.acquire("p", now=1005.0) == "open"
    assert res.acquire("p", now=1011.0) == "probe"
    assert res.acquire("p", now=1012.0) == "open"  # probe in flight
    assert res.acquire("p", now=1013.0) == "open"
    assert res.breaker_state("p")["state"] == "half_open"


def test_stale_probe_is_replaced():
    res.record_failure("p", 1, 10, now=1000.0)
    assert res.acquire("p", now=1011.0) == "probe"
    assert res.acquire("p", now=1011.0 + res.PROBE_STALE_SEC + 1) == "probe"


def test_concurrent_callers_get_one_probe():
    res.record_failure("p", 1, 10, now=1000.0)
    got, barrier = [], threading.Barrier(8)

    def worker():
        barrier.wait()
        got.append(res.acquire("p", now=2000.0))

    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(got).count("probe") == 1
    assert got.count("open") == 7


def test_failed_probe_reopens_with_fresh_cooldown():
    res.record_failure("p", 1, 10, now=1000.0)
    assert res.acquire("p", now=1011.0) == "probe"
    assert res.record_failure("p", 1, 10, now=1012.0) == "open"
    assert res.acquire("p", now=1015.0) == "open"
    assert res.acquire("p", now=1023.0) == "probe"


def test_primary_recovers_after_successful_probe(net, monkeypatch):
    c = conf(breaker_threshold=1, breaker_cooldown_sec=60)
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, c, retries=0)
    assert res.breaker_state(bname(c))["state"] == "open"
    # cooldown elapses
    real = time.time
    monkeypatch.setattr(res.time, "time", lambda: real() + 120)
    net.calls.clear()
    net.script["groq"] = [groq_ok()]
    assert llm.chat_json(PROMPT, c, retries=0) == {"who": REPLY}  # the probe, answered by the recovered primary
    assert net.hosts() == ["groq"]
    assert res.breaker_state(bname(c))["state"] == "closed"
    net.calls.clear()
    llm.chat_json(PROMPT, c, retries=0)
    assert net.hosts() == ["groq"]  # normal traffic is back on the primary


def test_failed_probe_serves_from_fallback_and_stays_open(net, monkeypatch):
    c = conf(breaker_threshold=1, breaker_cooldown_sec=60)
    net.script["groq"] = [http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, c, retries=0)
    real = time.time
    monkeypatch.setattr(res.time, "time", lambda: real() + 120)
    net.calls.clear()
    assert llm.chat_json(PROMPT, c, retries=0) == {"who": "local"}
    assert net.hosts() == ["groq", "ollama"]  # probe failed, caller still answered
    assert res.breaker_state(bname(c))["state"] == "open"
    net.calls.clear()
    llm.chat_json(PROMPT, c, retries=0)
    assert net.hosts() == ["ollama"]


def test_breaker_state_shared_across_processes(tmp_path):
    env = dict(os.environ, JOBHUB_DB=str(core.DB_PATH), JOBHUB_SCHEDULER="0")
    code = ("import sys; sys.path.insert(0, %r); import core, llm_resilience as r; "
            "print(r.record_failure('shared', 2, 600), r.record_failure('shared', 2, 600))" % HUB_DIR)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["closed", "open"]
    assert core.DB_PATH == Path(env["JOBHUB_DB"])
    assert res.acquire("shared") == "open"  # this process sees what the other one wrote
    probe = ("import sys; sys.path.insert(0, %r); import core, llm_resilience as r; "
             "print(r.acquire('shared', now=__import__('time').time() + 1000))" % HUB_DIR)
    out = subprocess.run([sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "probe"
    assert res.acquire("shared", now=time.time() + 1001) == "open"  # only one process holds the probe


def test_breaker_store_failure_fails_open(net, monkeypatch):
    monkeypatch.setattr(res, "acquire_gate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db locked")))
    net.script["groq"] = [groq_ok()]
    assert llm.chat_json(PROMPT, conf(), retries=0) == {"who": REPLY}


def test_late_closed_gate_failure_does_not_reopen_half_open_probe():
    res.record_failure("p", 1, 10, now=1000.0)
    gate, token = res.acquire_gate("p", now=1011.0)
    assert gate == "probe"
    assert res.record_failure("p", 1, 10, gate="closed", now=1012.0) == "half_open"
    assert res.breaker_state("p")["state"] == "half_open"
    assert res.record_failure("p", 1, 10, gate="probe", probe_token=token, now=1013.0) == "open"


# ------------------------------------------------------------------ metrics
def test_daily_metrics_separate_primary_and_fallback(net):
    c = conf(model="openai/gpt-oss-120b", breaker_threshold=99)
    net.script["groq"] = [groq_ok(usage=(1000, 200)), http_error(GROQ_URL, 500), http_error(GROQ_URL, 500)]
    net.script["ollama"] = [ollama_ok()]
    llm.chat_json(PROMPT, c, retries=0)                      # primary ok
    llm.chat_json(PROMPT, c, retries=0)                      # primary 500 -> intra 20b 500 -> local
    m = res.metrics_today()
    p, f = m["primary"], m["fallback"]
    assert p["requests"] == 1 and p["prompt_tokens"] == 1000 and p["completion_tokens"] == 200
    assert p["failures"] == 1
    assert p["est_cost_usd"] == pytest.approx((1000 * 0.15 + 200 * 0.60) / 1e6)
    assert f["requests"] == 1 and f["prompt_tokens"] == 7 and f["completion_tokens"] == 3
    assert f["failures"] == 0 and f["est_cost_usd"] == 0
    assert llm.status({"llm": c})["daily"]["fallback"]["requests"] == 1


def test_metrics_use_profile_rates_for_primary(net):
    c = conf(cost_per_1m_input=1.0, cost_per_1m_output=2.0)
    net.script["groq"] = [groq_ok(usage=(1_000_000, 500_000))]
    llm.chat_json(PROMPT, c, retries=0)
    assert res.metrics_today()["primary"]["est_cost_usd"] == pytest.approx(2.0)


def test_metrics_are_per_day(monkeypatch):
    monkeypatch.setattr(res, "_day", lambda: "2026-01-01")
    res.record_metrics("primary", requests=3)
    monkeypatch.setattr(res, "_day", lambda: "2026-01-02")
    assert res.metrics_today()["primary"]["requests"] == 0
    res.record_metrics("fallback", requests=1)
    assert res.metrics_today()["fallback"]["requests"] == 1


def test_legacy_usage_counters_still_updated(net):
    net.script["groq"] = [groq_ok(usage=(50, 5))]
    llm.chat_json(PROMPT, conf(), retries=0)
    u = llm._usage_read()
    assert u["requests"] == 1 and u["prompt_tokens"] == 50 and u["completion_tokens"] == 5


# ------------------------------------------------------------------ no leakage
def test_telemetry_never_stores_prompts_responses_or_secrets(net):
    net.script["groq"] = [groq_ok(), http_error(GROQ_URL, 500), http_error(GROQ_URL, 429, retry_after=9)]
    net.script["ollama"] = [ollama_ok(json.dumps({"x": REPLY + "-local"}))]
    c = conf(breaker_threshold=1)
    llm.chat_json(PROMPT, c, retries=0)
    llm.chat_json(PROMPT, c, retries=0)
    llm.chat(PROMPT, c, retries=0)
    blob = dump_db()
    for needle in (PROMPT, "PROMPT-MARKER", REPLY, PRIMARY_KEY, "gsk_", "Bearer", "classify"):
        assert needle not in blob
    st = llm.status({"llm": c})
    assert PRIMARY_KEY not in json.dumps(st) and "PROMPT-MARKER" not in json.dumps(st)


def test_status_display_provider_distinguishes_gemini_groq_and_openai():
    cases = [
        ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini"),
        ("https://api.groq.com/openai/v1", "groq"),
        ("https://openrouter.ai/api/v1", "openrouter"),
        ("https://api.openai.com/v1", "openai"),
        ("", "openai"),
    ]
    for url, expected in cases:
        st = llm.status({"llm": {"provider": "openai", "base_url": url, "model": "test-model"}})
        assert st["provider"] == "openai"
        assert st["display_provider"] == expected


@pytest.mark.parametrize("status,calls_per_scan", [(429, 2), (500, 4), (None, 4)])
def test_post_scan_stops_calling_llm_only_after_429(monkeypatch, status, calls_per_scan):
    calls, logs = [], []

    def batch(profile, texts, c):
        calls.append(texts[0])
        if texts[0].endswith("B"):
            e = llm.LLMError("BODY-MARKER " + PRIMARY_KEY)
            e.status = status
            raise e
        return [{"is_job_posting": False}]

    monkeypatch.setattr(llm, "cfg", lambda p: {"provider": "openai", "batch_size": 1})
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(post_analyzer, "_llm_batch", batch)
    profile = {"search": {"title_include": "engineer"}}
    texts = ["hiring engineer A", "hello", "hiring engineer B", "hiring engineer C", "hiring engineer D"]
    via = ["llm:openai", "gate", "rules"] + (["rules"] * 2 if status == 429 else ["llm:openai"] * 2)

    for scan in (1, 2):  # the second, independent scan tries the LLM again
        assert [r["via"] for r in post_analyzer.analyze(profile, texts, log=logs.append)] == via
        assert len(calls) == scan * calls_per_scan
    assert "BODY-MARKER" not in str(logs) and PRIMARY_KEY not in str(logs)


def test_error_text_keeps_keys_out(net):
    net.script["groq"] = [urllib.error.HTTPError(GROQ_URL, 500, "bad " + PRIMARY_KEY, Message(), None)]
    with pytest.raises(llm.LLMError) as ei:
        llm.chat_json(PROMPT, conf(fallback_provider="none"), retries=0)
    assert PRIMARY_KEY not in str(ei.value)


def test_post_scan_stops_after_fallback_429_when_primary_circuit_open(monkeypatch):
    calls, logs = [], []

    monkeypatch.setattr(res, "acquire_gate", lambda *a, **k: ("open", 0.0))

    def fake_invoke(prompt, c, retries, *, text=False, role="primary"):
        calls.append((role, c["provider"]))
        raise llm.LLMError("rate limited", status=429)

    monkeypatch.setattr(llm, "_invoke_provider", fake_invoke)
    monkeypatch.setattr(llm, "cfg", lambda p: conf(batch_size=1))
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    profile = {
        "applicant": {"experience_years": 2},
        "search": {"title_include": "engineer", "experience_years_filter": "0-3", "locations": ["Pune"]},
        "llm": conf(batch_size=1),
    }
    texts = [f"hiring engineer {i}" for i in range(5)]

    out = post_analyzer.analyze(profile, texts, log=logs.append)
    assert len(calls) == 1
    assert calls == [("fallback", "ollama")]
    assert [r["via"] for r in out] == ["rules"] * 5


def test_both_fail_raises_429_when_primary_other_error_and_fallback_429(net):
    net.script["groq"] = [http_error(GROQ_URL, 503)]
    net.script["ollama"] = [http_error(OLLAMA_URL, 429)]
    with pytest.raises(llm.LLMError) as ei:
        llm.chat_json(PROMPT, conf(), retries=0)
    assert ei.value.status == 429


def test_gemini_primary_fails_over_to_groq_with_separate_keys(monkeypatch):
    gemini_key = "AQ.GeminiPrimaryTestKey_0123456789abcdef"
    groq_key = "gsk_GroqFallbackOnly_0123456789abcdef"
    for var in ("JOBHUB_LLM_API_KEY", "LLM_API_KEY", "GROQ_API_KEY", "JOBHUB_FALLBACK_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("JOBHUB_LLM_API_KEY", gemini_key)
    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    seen = []

    def fake(req, timeout=None):
        seen.append((req.full_url, {k.lower(): v for k, v in req.header_items()}, json.loads(req.data)))
        if "generativelanguage.googleapis.com" in req.full_url:
            raise http_error(req.full_url, 429)
        return groq_ok(json.dumps({"who": "groq-fb"}))

    monkeypatch.setattr("urllib.request.urlopen", fake)
    c = {
        "provider": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-3.5-flash-lite",
        "fallback_provider": "openai",
        "fallback_base_url": "https://api.groq.com/openai/v1",
        "fallback_model": "openai/gpt-oss-20b",
        "timeout_sec": 5,
        "breaker_threshold": 2,
        "breaker_cooldown_sec": 60,
    }
    assert llm.chat_json(PROMPT, c, retries=0) == {"who": "groq-fb"}
    assert "generativelanguage.googleapis.com" in seen[0][0]
    assert seen[0][1]["authorization"] == "Bearer " + gemini_key
    assert "api.groq.com" in seen[1][0]
    assert seen[1][1]["authorization"] == "Bearer " + groq_key
    assert seen[1][2]["model"] == "openai/gpt-oss-20b"
    assert gemini_key not in json.dumps(seen[1][1])


def test_gemini_auth_failure_does_not_cooldown_groq_fallback(monkeypatch):
    gemini_key = "AQ.GeminiAuthBadTestKey_0123456789abcdef"
    groq_key = "gsk_GroqStillGood_0123456789abcdef"
    for var in ("JOBHUB_LLM_API_KEY", "LLM_API_KEY", "GROQ_API_KEY", "JOBHUB_FALLBACK_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("JOBHUB_LLM_API_KEY", gemini_key)
    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    keys.clear("llm")
    keys.clear("groq")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)

    def fake(req, timeout=None):
        if "generativelanguage.googleapis.com" in req.full_url:
            raise http_error(req.full_url, 401)
        return groq_ok(json.dumps({"who": "groq-alive"}))

    monkeypatch.setattr("urllib.request.urlopen", fake)
    c = {
        "provider": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-3.5-flash-lite",
        "fallback_provider": "openai",
        "fallback_base_url": "https://api.groq.com/openai/v1",
        "fallback_model": "openai/gpt-oss-20b",
        "timeout_sec": 5,
    }
    assert llm.chat_json(PROMPT, c, retries=0) == {"who": "groq-alive"}
    assert keys.failed("llm")
    assert not keys.failed("groq")
    assert gemini_key not in keys.redact(f"bad key {gemini_key}")


def test_llm_secret_file_not_shadowed_by_groq_env(monkeypatch):
    gemini_key = "AQ.GeminiSecretFileKey_0123456789abcdef"
    groq_key = "gsk_GroqEnvKey_0123456789abcdef"
    for var in ("JOBHUB_LLM_API_KEY", "LLM_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    monkeypatch.setattr(core, "read_secret", lambda name: gemini_key if name == "llm_api_key" else "")
    assert keys.get("llm") == gemini_key
    assert keys.get("groq") == groq_key


def test_is_groq_rejects_spoofed_urls_and_plain_http():
    assert llm._is_groq({"base_url": "https://api.groq.com/openai/v1"}) is True
    assert llm._is_groq({"base_url": "https://API.GROQ.COM/openai/v1"}) is True
    assert llm._is_groq({"base_url": "http://api.groq.com/openai/v1"}) is False
    assert llm._is_groq({"base_url": "https://evil.example/api.groq.com/v1"}) is False
    assert llm._is_groq({"base_url": "https://api.groq.com.evil.example/v1"}) is False
    assert llm._is_groq({"base_url": "https://evil.example/?ref=api.groq.com"}) is False


def test_cross_host_keys_never_leak_between_gemini_and_groq(monkeypatch):
    gemini_key = "AQ.GeminiOnlyTestKey_0123456789abcdef"
    groq_key = "gsk_GroqOnlyTestKey_0123456789abcdef"
    for var in ("JOBHUB_LLM_API_KEY", "LLM_API_KEY", "GROQ_API_KEY", "JOBHUB_FALLBACK_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    gemini_cfg = {"provider": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3.5-flash-lite"}
    assert llm._openai_key(gemini_cfg) == ""
    spoof_fb = {"provider": "openai", "base_url": "https://evil.example/?x=api.groq.com", "_isolated": True}
    assert llm._openai_key(spoof_fb) == ""

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("JOBHUB_LLM_API_KEY", gemini_key)
    groq_cfg = {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b"}
    assert llm._openai_key(groq_cfg) == ""
    keys.clear("llm")
    keys.clear("groq")
    keys.mark_failed("llm", "invalid", hours=1, profile={})
    assert keys.failed("llm")
    assert not keys.failed("groq")
