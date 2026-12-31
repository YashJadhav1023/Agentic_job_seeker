"""The state of the AI provider is read from its answers about the request, never from what the model wrote."""
import time

import pytest

import autopilot
import core
import keys
import llm
import llm_resilience
import notify
import post_analyzer
import selected_apply
from flow_world import ME, pushes, world  # noqa: F401

pytestmark = pytest.mark.usefixtures("world")


LLM = {**llm.DEFAULTS, "provider": "openai", "timeout_sec": 60}


@pytest.fixture
def ai(monkeypatch):
    """The shipped default configuration with a key; every request goes to `reply` and is recorded."""
    monkeypatch.setattr(core, "read_secret", lambda n: "gsk_synthetic_not_a_key" if n == "groq_api_key" else "app pass word" if n == "gmail_app_password" else None)
    for v in ("LLM_API_KEY", "JOBHUB_LLM_API_KEY", "GROQ_API_KEY", "JOBHUB_FALLBACK_API_KEY"): monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    calls = []
    class A: reply = None
    def http(url, payload, headers, timeout):
        calls.append((payload["model"], timeout))
        r = A.reply(payload) if callable(A.reply) else A.reply
        if isinstance(r, Exception): raise r
        return {"choices": [{"message": {"content": r}}], "usage": {}}
    monkeypatch.setattr(llm, "_http_json", http)
    A.calls = calls
    return A


@pytest.fixture
def pushed(monkeypatch):
    out = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: out.append((title, text)) or True)
    return out


def test_prose_reply_about_billing_does_not_pause_the_ai_for_six_hours(ai, pushed):
    ai.reply = "The post advertises a Billing Support Engineer, so it is a job posting."
    with pytest.raises(llm.LLMError): llm.chat_json("classify", LLM)
    assert not keys.failed("groq")


def test_one_oversized_request_does_not_pause_the_ai(ai, pushed):
    ai.reply = llm.LLMError('HTTPError 400: Bad Request {"error":{"message":"Input token limit exceeded for this model (context window)"}}', status=400)
    with pytest.raises(llm.LLMError): llm.chat_json("x", LLM)
    ai.reply = '{"ok": 1}'
    assert llm.chat_json("short", LLM) == {"ok": 1}


def test_network_block_page_403_is_not_a_bad_key(ai, pushed):
    ai.reply = llm.LLMError("HTTPError 403: Forbidden error code: 1010 Cloudflare: browser signature banned", status=403)
    with pytest.raises(llm.LLMError): llm.chat_json("x", LLM)
    assert "check the key" not in keys.failed("groq")


@pytest.mark.parametrize("err", [
    llm.LLMError('HTTPError 400: Bad Request {"error":{"message":"The model `openai/gpt-oss-120b` has been decommissioned","code":"model_decommissioned"}}', status=400),
    llm.LLMError('HTTPError 404: Not Found {"error":{"message":"The model does not exist or you do not have access to it","code":"model_not_found"}}', status=404)], ids=["decommissioned", "not_found"])
def test_retired_model_uses_the_configured_fallback_model(ai, pushed, err):
    ai.reply = lambda p: err if p["model"] == "openai/gpt-oss-120b" else '{"ok": 1}'
    try: out = llm.chat_json("x", LLM)
    except llm.LLMError as e: out = str(e)
    assert out == {"ok": 1} and len(pushed) == 1, out


def test_slow_provider_is_left_alone_after_a_few_timeouts(ai):
    ai.reply = llm.LLMError("TimeoutError: The read operation timed out", transient=True)
    for _ in range(10):
        try: llm.chat_json("x", LLM)
        except llm.LLMError: pass
    waited = sum(t for _, t in ai.calls)
    assert waited <= 60 * 2 * 4


def test_slow_ai_does_not_use_up_a_whole_application(ai, monkeypatch):
    import master_profile_qa
    monkeypatch.setattr(core, "load_profile", lambda: {**ME, "llm": {}})
    ai.reply = llm.LLMError("TimeoutError: The read operation timed out", transient=True)
    ask = master_profile_qa.make_master_asker({"master_prompt": "I am a cloud engineer. I build CI pipelines with Jenkins and Terraform on AWS."}, {"title": "Cloud Engineer", "company": "Globex"})
    for i, q in enumerate(["Describe a CI pipeline you built", "Describe your work with Terraform", "Describe an AWS project you worked on",
              "Tell us about a hard outage you fixed", "What do you enjoy about cloud engineering?", "Describe your Jenkins work",
              "Describe a monitoring setup you built", "How do you review infrastructure code?"]):
        ask(q, [], "textarea")
    waited, limit = sum(t for _, t in ai.calls), selected_apply.job_time_limit_sec({}, "career")
    assert waited <= limit / 4


def test_post_scan_with_a_dead_ai(ai, monkeypatch):
    ai.reply = llm.LLMError("TimeoutError: The read operation timed out", transient=True)
    posts = [f"We are hiring a DevOps Engineer in Pune, send your resume to hr{i}@acme{i}.example" for i in range(80)]
    monkeypatch.setattr(post_analyzer, "gate", lambda t: (True, ""))
    monkeypatch.setattr(post_analyzer, "rules_verdict", lambda *a: (False, "no role"))
    post_analyzer.analyze({**ME, "applicant": {**ME["applicant"], "experience_years": 3}}, posts, log=lambda m: None)
    waited = sum(t for _, t in ai.calls)
    assert waited <= 60 * 2 * 4


UP = " Need more tokens? Upgrade to Dev Tier today at https://console.groq.com/settings/billing"


@pytest.mark.parametrize("status,text,kind", [
    (429, "Rate limit reached for model `x` on tokens per day (TPD)." + UP, "rate_limited"),
    (413, "Request too large for model `x` on tokens per day (TPD): Limit 200000, Requested 230000." + UP, "too_large"),
    (400, "Please reduce the length of the messages or completion.", "too_large"),
    (503, "HTTPError 503: ref 401 upstream", ""),
    (403, "Forbidden error code: 1010 Cloudflare", "blocked"), (403, "Forbidden", "invalid"), (401, "", "invalid"), (402, "", "credits"),
    (None, "SerpApi: Your account has run out of searches.", "credits")])
def test_the_status_decides(status, text, kind):
    assert keys.classify(status, text) == kind


@pytest.mark.parametrize("words", ["The role covers billing systems", "Contacting candidates is forbidden by the post"])
def test_words_of_the_model_never_pause_the_key(ai, pushed, words):
    ai.reply = words
    with pytest.raises(llm.LLMError):
        llm.chat_json("x", LLM)
    assert not keys.failed("groq") and not pushed


def test_an_empty_account_still_pauses(ai, pushed):
    ai.reply = llm.LLMError("HTTPError 402: Payment Required", status=402)
    with pytest.raises(llm.LLMError):
        llm.chat_json("x", LLM)
    assert "credits" in keys.failed("groq") and len(pushed) == 1


def test_a_rate_limit_does_not_open_the_breaker_without_a_second_provider(ai):
    ai.reply = llm.LLMError("HTTPError 429: slow down", status=429)
    for _ in range(5):
        with pytest.raises(llm.LLMError):
            llm.chat_json("x", LLM)
    ai.reply = '{"ok": 1}'
    assert llm.chat_json("x", LLM) == {"ok": 1}
