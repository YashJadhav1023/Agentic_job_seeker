"""One place that reads, validates, masks and rate-limits the third-party API keys (Firecrawl, Kiro, OpenAI-style, Telegram).

Lookup order for every key: environment variable (the server's .env, filled from Parameter Store) -> secret file
(`.secrets/<name>`, set from the app). Placeholders such as "UNSET" count as not set.

A key that the provider rejects (401/403) or that is out of credits (402, quota text) is put on a cooldown so a run does
not hammer the API again and again; the owner gets one Telegram alert if that is configured. Key values never go into
logs, run summaries or error text: use `redact()` on anything that may contain provider output.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta

import core

PLACEHOLDERS = {"", "unset", "none", "null", "nil", "changeme", "change-me", "todo", "tbd", "xxx", "your-key", "your_key",
                "<key>", "***"}

# logical name -> (environment variable names in priority order, secret file name)
KNOWN = {
    "jina": (("JOBHUB_JINA_API_KEY", "JINA_API_KEY"), "jina_api_key"),
    "firecrawl": (("JOBHUB_FIRECRAWL_API_KEY", "FIRECRAWL_API_KEY"), "firecrawl_api_key"),
    "kiro": (("KIRO_API_KEY",), "kiro_api_key"),
    "llm": (("JOBHUB_LLM_API_KEY", "LLM_API_KEY"), "llm_api_key"),
    "groq": (("GROQ_API_KEY",), "groq_api_key"),
    "openai": ((), "openai_api_key"),
    "gemini": ((), "gemini_api_key"),
    "grok": ((), "grok_api_key"),
    "telegram": (("TELEGRAM_BOT_TOKEN",), "telegram_bot_token"),
    "openwebninja": (("JOBHUB_OPENWEBNINJA_API_KEY", "OPENWEBNINJA_API_KEY"), "openwebninja_api_key"),
    "serpapi": (("JOBHUB_SERPAPI_API_KEY", "SERPAPI_API_KEY"), "serpapi_api_key"),
}

# Shapes of keys that could show up in provider error output.
_KEY_SHAPES = re.compile(r"(jina_[A-Za-z0-9]{30,}|gsk_[A-Za-z0-9]{8,}|ksk_[A-Za-z0-9]{8,}|fc-[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_\-]{12,}|AQ\.[A-Za-z0-9._\-]{20,}|\b\d{6,}:[A-Za-z0-9_\-]{20,}|"
                         r"Bearer\s+[A-Za-z0-9._\-]{12,})")
_AUTH_RX = re.compile(r"\b(401|403)\b|unauthori[sz]ed|forbidden|invalid[ _-]*(api[ _-]*)?(key|token)|expired[ _-]*(api[ _-]*)?(key|token)|"
                      r"authentication (failed|required)|not logged in", re.I)
_CREDIT_RX = re.compile(r"\b402\b|insufficient[ _-]*(credits?|funds|balance)|credit balance|out of credits|credits? (exhausted|used up)|"
                        r"searches?.*(?:exhausted|used|run out)|run out of searches|quota|usage limit|limit exceeded|"
                        r"payment required|billing|subscription (required|expired)|upgrade your plan", re.I)
_RATE_LIMIT_RX = re.compile(r"rate[ _-]?limit(?:ed|s|ing)?|too many requests|tokens? per minute|"
                            r"requests? per minute|\btpm\b|\brpm\b", re.I)


def _clean(v) -> str:
    v = (v or "").strip().strip('"').strip("'")
    return "" if v.lower() in PLACEHOLDERS else v


def _own(name: str) -> str:
    """The key configured directly for `name` (no cross-fallback from `llm` to `groq`)."""
    envs, secret = KNOWN[name]
    for e in envs:
        v = _clean(os.environ.get(e))
        if v:
            return v
    try:
        return _clean(core.read_secret(secret))
    except PermissionError:  # the secret file has loose permissions: refuse it rather than use or print it
        return ""


def get(name: str) -> str:
    """The key for a logical name ("firecrawl", "kiro", "llm", "groq", "telegram"), or "" when missing."""
    own = _own(name)
    if own:
        return own
    if name == "llm":  # Groq's key is the default LLM key when no separate llm key is set
        return get("groq")
    return ""


def source(name: str) -> str:
    """Where `get(name)` resolves from: 'env', 'file', or ''. Never returns a key value."""
    envs, secret = KNOWN[name]
    for e in envs:
        if _clean(os.environ.get(e)):
            return "env"
    try:
        if _clean(core.read_secret(secret)):
            return "file"
    except PermissionError:
        return ""
    if name == "llm":
        return source("groq")
    return ""


def present(name: str) -> bool:
    return bool(get(name))


def mask(value: str) -> str:
    return f"{value[:3]}…{value[-2:]}" if len(value) > 8 else "***"


def redact(text) -> str:
    """Text with every configured key value and every key-shaped token replaced by ***."""
    out = str(text or "")
    for n in KNOWN:
        envs, secret = KNOWN[n]
        candidates = [_clean(os.environ.get(e)) for e in envs]
        try:
            candidates.append(_clean(core.read_secret(secret)))
        except PermissionError:
            pass
        candidates.append(get(n))
        for v in candidates:
            if v and len(v) >= 6:
                out = out.replace(v, "***")
    return _KEY_SHAPES.sub("***", out)


_BLOCKED_RX = re.compile(r"cloudflare|error code:? *10\d\d|<html|<!doctype|\bwaf\b|firewall|captcha|vpn", re.I)
_TOO_LARGE_RX = re.compile(r"context[ _-]*(length|window)|reduce (the length|your message)|request too large|too many tokens|"
                           r"(input|prompt|context)[ _-]*(tokens?|length)?[ _-]*(limit exceeded|is too long|too long)|maximum context", re.I)
_MODEL_GONE_RX = re.compile(r"model[ _-]*(not[ _-]*found|decommissioned|deprecated)|"
                            r"\bmodel\b.{0,80}(decommissioned|does not exist|no longer (supported|available)|is not supported)", re.I | re.S)
_MODEL_REFUSED_RX = re.compile(r"model_permission|\bmodel\b.{0,80}(is blocked|not enabled|not available|does not have access|not allowed)", re.I | re.S)


def classify(status: int | None = None, text: str = "") -> str:
    """"invalid" | "rate_limited" | "credits" | "blocked" | "too_large" | "model_gone" | "" for an HTTP status and/or the
    provider's own message (never a model's reply). Only "invalid" and "credits" are about the key. The status decides;
    the text is read only where the status leaves it open, because an error text can quote or link anything."""
    text = text or ""
    if status == 403 and _BLOCKED_RX.search(text):  # a page of the network in between, not an answer about the key
        return "blocked"
    if status == 403 and _MODEL_REFUSED_RX.search(text):  # the key works, this model is switched off for it
        return "model_gone"
    if status in (401, 403):
        return "invalid"
    if status is not None and status >= 500:
        return ""
    if status == 413 or status in (400, 422) and _TOO_LARGE_RX.search(text):
        return "too_large"
    if status in (400, 404, 410) and _MODEL_GONE_RX.search(text):
        return "model_gone"
    if status == 429:
        return "rate_limited"
    if status == 402:
        return "credits"
    blob = f"{status or ''} {text or ''}"
    if _AUTH_RX.search(blob):
        return "invalid"
    if _RATE_LIMIT_RX.search(blob):
        return "rate_limited"
    if _CREDIT_RX.search(blob):
        return "credits"
    return ""


# ---------------------------------------------------------------- cooldown after a rejected / exhausted key
def failed(name: str) -> str:
    """Reason while the key is on cooldown, else ""."""
    r = core.kv_get("keyfail:" + name)
    if r and r.get("until", "") > datetime.now().isoformat():
        return r.get("reason", "key unusable")
    return ""


def _names(name: str) -> list:
    """Link cooldowns only when `llm` and `groq` share the same credential; unrelated keys cool down independently."""
    if name in ("llm", "groq"):
        own_llm, own_groq = _own("llm"), _own("groq")
        if own_llm and own_llm != own_groq:
            return [name]
        return ["llm", "groq"]
    return [name]


def mark_failed(name: str, kind: str, hours: float = 6.0, profile: dict | None = None) -> None:
    """Remember that the provider refused the key (kind: "invalid" | "auth" | "credits"); alert the owner once per
    cooldown. Rate limits are transient and never put a key on a 6-hour cooldown."""
    if kind == "rate_limited" or kind not in ("invalid", "auth", "credits"):
        return
    reason = {"invalid": f"{name} API key rejected by the provider (check the key)",
              "auth": f"{name} API key rejected by the provider (check the key)",
              "credits": f"{name} credits exhausted"}[kind]
    targets = _names(name)
    first = not any(failed(n) for n in targets)
    until = (datetime.now() + timedelta(hours=hours)).isoformat()
    for n in targets:
        core.kv_set("keyfail:" + n, {"until": until, "reason": reason, "at": core.now_iso()})
    if first:
        try:
            import notify  # lazy: notify imports core only
            notify.push(profile or core.load_profile(), "API key alert", f"NextRole: {reason}. Paused for {hours:g}h.", kind="key_alert")
        except Exception:  # noqa: BLE001 - an alert must never break a run
            pass


def clear(name: str) -> None:
    for n in _names(name):
        core.kv_set("keyfail:" + n, {"until": "", "reason": ""})


def report() -> dict:
    """Which keys are configured and which are on cooldown. Never contains key values."""
    return {n: {"set": present(n), "cooldown": failed(n)} for n in KNOWN}
