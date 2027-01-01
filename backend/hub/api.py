"""Agentic Job Seeker - HTTPS API over the job-hub tools, for the Android app and remote MCP clients.

Every tool in server.TOOLS is exposed automatically, so the app, the stdio MCP server and this API never drift:

  GET  /health                       liveness (no auth)
  GET  /api/v1/tools                 tool catalogue with JSON schemas (the app renders forms from these)
  POST /api/v1/tools/{name}          run a tool; body = tool arguments
  GET  /api/v1/runs                  recent background runs (queued ones first)
  GET  /api/v1/queue                 run queue: running now, waiting in FIFO order, limit
  POST /api/v1/browser/session       one-tap remote browser for linking LinkedIn / Naukri / Indeed (returns a single-use URL)
  GET  /api/v1/runs/{run_id}         run status + log tail
  GET/PUT /api/v1/profile            read / replace profile.yaml (validated)
  GET/POST /api/v1/resume            which resume is live / upload the PDF used for search, scoring, emails and applying
  GET  /api/v1/resume/file           download the live resume (to check it is the right one)
  GET  /api/v1/accounts              linked accounts: LinkedIn / Naukri / Indeed sessions, Gmail
  PUT  /api/v1/accounts/gmail        link Gmail: address + app password (optionally test the SMTP login)
  PUT  /api/v1/secrets/{name}        write-only secret store (e.g. gmail_app_password); values are never returned
  POST /mcp                          MCP Streamable-HTTP (JSON response mode) so Kiro/Claude can use the cloud hub

Auth: `Authorization: Bearer <JOBHUB_API_TOKEN>` on everything except /health. The server refuses to start without a
token of at least 32 characters. Repeated bad tokens from one IP are locked out for 15 minutes.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import hmac
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402
from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.concurrency import run_in_threadpool  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response  # noqa: E402

import browser_access  # noqa: E402
import core  # noqa: E402
import keys  # noqa: E402
import llm  # noqa: E402
import resume  # noqa: E402
import selected_apply  # noqa: E402
import conversion  # noqa: E402
import repeats  # noqa: E402
import review_inbox  # noqa: E402
import scheduler  # noqa: E402
import server  # noqa: E402

API_VERSION = "1.0.0"
MIN_TOKEN_LEN = 32
MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_PROFILE_BYTES = 160 * 1024  # UTF-8: a Master Prompt of 24,000 four-byte characters and the rest of the profile
ALLOWED_SECRETS = {
    "gmail_app_password", "reacher.env", "kiro_api_key", "llm_api_key", "groq_api_key",
    "openai_api_key", "gemini_api_key", "grok_api_key",
    "telegram_bot_token", "firecrawl_api_key", "jina_api_key",
    "openwebninja_api_key", "serpapi_api_key",
}
SECRET_TO_KEY = {v[1]: k for k, v in keys.KNOWN.items()}   # secret file name -> logical key name
EMAIL_RX = __import__("re").compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PROFILE_REQUIRED = ("applicant", "compensation", "search", "limits", "hr_outreach", "safety")
PROFILE_EDIT_LOCK = threading.RLock()
MAX_VIEW_WAITERS = 16  # held live-window requests; further ones are answered at once


_RESUME_UNCHECKED = object()


def _validate_autopilot_limits(auto) -> None:
    """null = no limit, 0 = none, a whole number = that many. The time budget and longest pause stay real numbers."""
    if auto is None:
        return
    if not isinstance(auto, dict):
        raise HTTPException(422, "autopilot must be an object")

    def number(value):
        try:
            return float(value) if type(value) is not bool and math.isfinite(float(value)) else -1
        except (TypeError, ValueError, OverflowError):
            return -1

    per_platform = auto.get("apply_limits")
    if per_platform is not None and not isinstance(per_platform, dict):
        raise HTTPException(422, "autopilot.apply_limits must be an object such as {linkedin: null, naukri: null}")
    limits = {f"apply_limits.{k}": v for k, v in (per_platform or {}).items()}
    limits.update({k: auto[k] for k in ("career_apply_max_per_run", "career_apply_max_per_day", "max_discover") if k in auto})
    for name, value in limits.items():
        if value is not None and (number(value) < 0 or not number(value).is_integer()):
            raise HTTPException(422, f"autopilot.{name} must be a whole number, or null for no limit")
    for name, top in (("platform_apply_minutes", 120), ("platform_cooldown_hours", 168)):
        if auto.get(name) is not None and not 0 < number(auto[name]) <= top:
            raise HTTPException(422, f"autopilot.{name} must be a number above 0 and at most {top}")


def _json_bytes(data) -> int:
    """The size of a JSON value as UTF-8 text, however its characters were escaped on the way."""
    return len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8", "surrogatepass"))


def _validate_profile(data: dict, stored_resume_path=_RESUME_UNCHECKED, stored: dict | None = None) -> None:
    """Validate saved facts without replacing unknown optional values with guesses.
    A new or changed applicant.resume_path must be a PDF inside data/; an unchanged stored one is checked again
    by the resume routes before any read or write, so an old value does not block unrelated profile edits. stored: the
    saved profile; a wrong setting it holds already does not block them either (profile_settings.problem)."""
    if not isinstance(data, dict) or any(not isinstance(data.get(k), dict) for k in PROFILE_REQUIRED):
        raise HTTPException(422, f"profile sections must be objects: {', '.join(PROFILE_REQUIRED)}")
    for name in ("confirmed_by_user", "dry_run_default"):
        if name in data["safety"] and type(data["safety"][name]) is not bool:
            raise HTTPException(422, f"safety.{name} must be true or false")
    numeric = [("compensation", name, name == "notice_period_days") for name in
               ("current_ctc_inr", "expected_ctc_inr", "min_ctc_inr", "notice_period_days")]
    numeric += [("applicant", "experience_years", False)]
    numeric += [("limits", name, name.startswith("max_")) for name in
                ("max_applies_per_run_per_platform", "max_applies_per_day_total", "delay_between_jobs_sec", "delay_between_searches_sec")]
    for section, name, integer in numeric:
        value = data[section].get(name)
        if value is None or value == "":
            continue
        try:
            number = float(value)
            valid = type(value) is not bool and math.isfinite(number) and number >= 0 and (not integer or number.is_integer())
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            suffix = "whole number" if integer else "number"
            raise HTTPException(422, f"{section}.{name} must be a finite non-negative {suffix}, or null "
                                     + ("for no limit" if name.startswith("max_applies") else "if unknown"))
    _validate_autopilot_limits(data.get("autopilot"))
    parsed_job_years = {}
    for name in ("min_job_years", "max_job_years"):
        if name not in data["search"]:
            continue
        value = data["search"].get(name)
        if value is None or value == "":
            parsed_job_years[name] = None
            continue
        try:
            number = float(value)
            valid = type(value) is not bool and math.isfinite(number) and 0 <= number <= 30
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise HTTPException(422, f"search.{name} must be a number between 0 and 30, or null for auto")
        parsed_job_years[name] = number
    if (parsed_job_years.get("min_job_years") is not None
            and parsed_job_years.get("max_job_years") is not None
            and parsed_job_years["min_job_years"] > parsed_job_years["max_job_years"]):
        raise HTTPException(422, "search.min_job_years cannot be greater than search.max_job_years")
    import profile_settings
    import screening_answers
    error = profile_settings.problem(data, stored) or screening_answers.validate(data)
    if error:
        raise HTTPException(422, error)
    mp = data["applicant"].get("master_prompt")
    if mp is not None:
        if not isinstance(mp, str):
            raise HTTPException(422, "applicant.master_prompt must be a string")
        if len(mp) > 24_000:
            raise HTTPException(422, "applicant.master_prompt must be 24000 characters or fewer")
    new_path = data["applicant"].get("resume_path")
    if stored_resume_path is _RESUME_UNCHECKED or new_path != stored_resume_path:
        try:
            resume.safe_resume_path(new_path, allow_empty=True)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


def _stored_resume_path():
    try:
        return (core.load_profile().get("applicant") or {}).get("resume_path")
    except Exception:  # noqa: BLE001 - no saved profile yet: every path is new and gets checked
        return _RESUME_UNCHECKED


def _experience_settings(profile: dict | None) -> tuple:
    p = profile if isinstance(profile, dict) else {}
    a = p.get("applicant") or {}
    s = p.get("search") or {}
    au = p.get("autopilot") or {}
    return (
        a.get("experience_years"),
        ("min_job_years" in s, s.get("min_job_years")),
        ("max_job_years" in s, s.get("max_job_years")),
        s.get("experience_years_filter"),
        au.get("max_years_tolerance"),
    )


# ---------------------------------------------------------------- one way to change the profile
MASK = "***"
_SECRET_WORDS = {"key", "apikey", "secret", "password", "passwd", "token"}
_served: dict[str, dict] = {}  # version -> the profile clients were given, the latest last; what a later save was based on


def _profile_file() -> Path:
    return Path(os.environ.get("JOBHUB_PROFILE") or (core.ROOT / "profile.yaml"))


def _profile_version() -> str:
    try:
        return hashlib.sha256(core.PROFILE_PATH.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def _is_secret(name: str) -> bool:
    """api_key, apiKey, API-KEY, portalPassword. Not a name of several words: that is the owner's own text."""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|-", "_", name).lower().split("_")
    return " " not in name and words[-1] in _SECRET_WORDS


def _shown(value, name: str = "", skills: bool = False):
    """The profile as a client may see it. A setting NAMED key/secret/password/token loses its value; the owner's skills
    (Keycloak, Azure Key Vault) do not, and text shaped like a key is masked anywhere."""
    if isinstance(value, dict):
        return {k: _shown(v, str(k), skills or name == "skill_years") for k, v in value.items()}
    if isinstance(value, list):
        return [_shown(v, name, skills) for v in value]
    if value in ("", None) or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return value
    if _is_secret(name) and not skills:
        return MASK
    return keys.redact(value) if isinstance(value, str) else value


def _unmask(value, stored, where: str = "profile"):
    """A client sends back what it was shown: a mask stands for the stored value and is never saved as text."""
    if isinstance(value, dict):
        old = stored if isinstance(stored, dict) else {}
        return {k: _unmask(v, old.get(k), f"{where}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        old = stored if isinstance(stored, list) else []
        return [_unmask(v, old[i] if i < len(old) else None, where) for i, v in enumerate(value)]
    if isinstance(value, str) and MASK in value:
        if isinstance(stored, (str, int, float)) and _shown(stored, where.rpartition(".")[2], ".skill_years." in where) == value or value == MASK and stored is not None:
            return stored
        if value == MASK:
            raise HTTPException(422, f"{where} is hidden here. Enter its value again.")
    return value


_GONE = object()


def _merge_edit(base, mine, current):
    """What the editor changed since it was opened (base -> mine), on top of what is saved now. A value the editor did not
    touch keeps a newer change; one changed on both sides is the editor's."""
    if mine == base:
        return current
    if current == base or not (isinstance(mine, dict) and isinstance(current, dict)):
        return mine
    base = base if isinstance(base, dict) else {}
    out = {}
    for k in [*mine, *(k for k in current if k not in mine)]:
        value = _merge_edit(base.get(k, _GONE), mine.get(k, _GONE), current.get(k, _GONE))
        if value is not _GONE:
            out[k] = value
    return out


def _last_given() -> dict | None:
    """What an app that names no version most likely edited."""
    return next(reversed(_served.values()), None)


def _practice(p) -> bool:
    return bool(((p or {}).get("safety") or {}).get("dry_run_default"))


def _change_profile(change, version: str = "") -> dict:
    """The only way a request changes the profile: read, change and write under one lock, in a worker thread. change(profile
    or None) -> (new profile, raw bytes or None). version: the one the client edited; a newer one is not
    overwritten (409)."""
    import profile_settings
    with PROFILE_EDIT_LOCK, core.profile_lock(_profile_file()):
        now_at = _profile_version()
        if version and now_at and version != now_at:
            raise HTTPException(409, "The profile was changed meanwhile. Open it again and repeat your change.")
        try:
            p = core.stored_profile()
        except Exception:  # noqa: BLE001 - first profile save
            p = None
        old_exp = _experience_settings(p) if p is not None else None
        data, raw = change(p)
        target = _save_profile(data, raw)
        out = {"saved": str(target), "version": _profile_version(), "missing_profile_fields": core.missing_profile_fields(data),
               "title_filter": profile_settings.title_filter(data)}
    if old_exp != _experience_settings(data):
        import autopilot
        out["experience_recheck"] = autopilot.recheck_experience(data)
    return out


def _serve_profile() -> dict:
    """title_filter: the filter on job titles that is really used, for the app to show (include, exclude, source, left_out)."""
    import profile_settings
    with PROFILE_EDIT_LOCK:
        raw_yaml, prof, version = core.PROFILE_PATH.read_text(encoding="utf-8"), core.stored_profile(), _profile_version()
        _served.pop(version, None)
        _served[version] = copy.deepcopy(prof)
        for old in list(_served)[:-5]:
            _served.pop(old, None)
    return {"path": str(core.PROFILE_PATH), "yaml": keys.redact(raw_yaml), "profile": _shown(prof), "version": version,
            "title_filter": profile_settings.title_filter(prof)}


def _save_profile(data: dict, raw: bytes | None = None) -> Path:
    target = Path(os.environ.get("JOBHUB_PROFILE") or (core.ROOT / "profile.yaml"))
    payload = raw if raw is not None else yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode("utf-8")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=target.name + ".", suffix=".tmp", dir=target.parent, delete=False) as out:
            temporary = Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    core.PROFILE_PATH = target
    return target


# ---------------------------------------------------------------- auth + brute-force lockout
class _Lockout:
    def __init__(self, max_fail: int = 10, window: int = 300, ban: int = 900):
        self.max_fail, self.window, self.ban = max_fail, window, ban
        self.fails: dict[str, deque] = defaultdict(deque)
        self.banned: dict[str, float] = {}
        self.lock = threading.Lock()
        self.salt = os.urandom(16)
        self.wrong: dict[str, deque] = defaultdict(lambda: deque(maxlen=50))  # (hash, time) of wrong keys

    def check(self, ip: str) -> None:
        with self.lock:
            until = self.banned.get(ip, 0)
            if until > time.time():
                raise HTTPException(429, "too many failed auth attempts; try later",
                                    headers={"Retry-After": str(max(1, int(until - time.time())))})
            self.banned.pop(ip, None)

    def wrong_key(self, ip: str, supplied: str) -> None:
        """One wrong key is one guess, however often it comes: a phone that still has the key of last week asks every few
        seconds and must not lock out the right one. Only a hash is remembered; a text too short to be a key always counts."""
        if len(supplied) >= MIN_TOKEN_LEN:
            digest, now = hashlib.sha256(self.salt + supplied.encode()).digest(), time.time()
            with self.lock:
                seen = self.wrong[ip]
                while seen and seen[0][1] < now - self.ban:
                    seen.popleft()
                if any(hmac.compare_digest(digest, d) for d, _ in seen):
                    return
                seen.append((digest, now))
        self.fail(ip)

    def fail(self, ip: str) -> None:
        now = time.time()
        with self.lock:
            q = self.fails[ip]
            q.append(now)
            while q and q[0] < now - self.window:
                q.popleft()
            if len(q) >= self.max_fail:
                self.banned[ip] = now + self.ban
                q.clear()


lockout = _Lockout()


def _token() -> str:
    t = os.environ.get("JOBHUB_API_TOKEN", "")
    if len(t) < MIN_TOKEN_LEN:
        raise RuntimeError(f"JOBHUB_API_TOKEN must be set and at least {MIN_TOKEN_LEN} chars "
                           "(generate one with: openssl rand -hex 32)")
    return t


def _client_ip(req: Request) -> str:
    # Behind Caddy the real client is the first X-Forwarded-For hop; Caddy overwrites the header, so it is trusted
    # only when JOBHUB_TRUST_PROXY=1 (set in docker-compose).
    if os.environ.get("JOBHUB_TRUST_PROXY") == "1":
        xff = req.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return req.client.host if req.client else "unknown"


def _bearer(req: Request) -> tuple[bool, str]:
    """-> (whether the request has the right key, the key it has)."""
    scheme, _, supplied = req.headers.get("authorization", "").partition(" ")
    supplied = supplied.strip()
    return scheme.lower() == "bearer" and hmac.compare_digest(supplied.encode(), _token().encode()), supplied


def require_auth(req: Request) -> None:
    ip = _client_ip(req)
    lockout.check(ip)
    right, supplied = _bearer(req)
    if not right:
        lockout.wrong_key(ip, supplied)
        raise HTTPException(401, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- tool dispatch
def run_tool(name: str, args: dict) -> dict:
    """Same semantics as the stdio MCP server: returns {"result", "is_error"} and never raises for tool errors."""
    if name not in server.HANDLERS:
        raise HTTPException(404, f"unknown tool {name}")
    if not isinstance(args, dict):
        raise HTTPException(422, "arguments must be a JSON object")
    missing = [r for r in server.REQUIRED.get(name, []) if r not in args]
    if missing:
        raise HTTPException(422, f"missing required argument(s): {', '.join(missing)}")
    try:
        res = server.HANDLERS[name](args)
    except KeyError as e:
        return {"tool": name, "is_error": True, "result": {"error": f"missing argument: {e}"}}
    except Exception as e:  # noqa: BLE001 - report tool failures to the client instead of a 500
        return {"tool": name, "is_error": True, "result": {"error": f"{type(e).__name__}: {e}"}}
    res = json.loads(json.dumps(res, default=str))
    return {"tool": name, "is_error": isinstance(res, dict) and "error" in res, "result": res}


def create_app() -> FastAPI:
    _served.clear()
    _token()  # fail fast on a missing/weak token
    @contextlib.asynccontextmanager
    async def lifespan(_app):
        scheduler.start()  # 24/7 autopilot / post-scan timer (off unless the profile sets schedule_every_hours)
        yield

    docs = os.environ.get("JOBHUB_ENABLE_DOCS") == "1"  # off unless wanted: the page needs no key
    app = FastAPI(title="Agentic Job Seeker API", version=API_VERSION, lifespan=lifespan,
                  docs_url="/docs" if docs else None, openapi_url="/openapi.json" if docs else None, redoc_url=None)
    auth = [Depends(require_auth)]

    @app.exception_handler(RequestValidationError)
    async def _invalid(_req, exc):
        """Which field is wrong and why, never what was typed there: it can be a password."""
        return JSONResponse({"detail": [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in exc.errors()]}, status_code=422)

    @app.exception_handler(OverflowError)
    async def _too_big(_req, _exc):
        return JSONResponse({"detail": "a number is too large"}, status_code=422)

    @app.middleware("http")
    async def _once(req: Request, call_next):
        """A change that arrives twice is done once (repeats.py)."""
        path, kind = req.url.path, req.headers.get("content-type", "")
        if not _bearer(req)[0]:  # a stranger writes nothing here and ends no tap; the route refuses the request
            return await call_next(req)
        if path in repeats.LOOKS:
            await run_in_threadpool(repeats.looked)
        if req.method in ("GET", "HEAD", "OPTIONS") or kind.startswith("multipart/") or not (
                req.headers.get(repeats.HEADER) or path in repeats.BY_BODY):
            return await call_next(req)
        once, about = repeats.thing(req.method, path, await req.body())
        if not once:
            res = await call_next(req)
            if res.status_code < 300:
                await run_in_threadpool(repeats.decided, about)
            return res
        rid, by_body = repeats.request_id(req.method, path, req.headers.get("authorization", ""),
                                          req.headers.get(repeats.HEADER, ""), await req.body())
        state, known = await run_in_threadpool(repeats.begin, rid, by_body, about=about)
        if state == "done":
            return Response(known[1], status_code=known[0], media_type="application/json", headers={"Idempotent-Replay": "true"})
        if state == "busy":
            return JSONResponse({"detail": "This is still being done. Its result appears in a moment."}, status_code=503,
                                headers={"Retry-After": "5"})
        try:
            res = await call_next(req)
            body = b"".join([part async for part in res.body_iterator])
        except BaseException:
            await run_in_threadpool(repeats.finish, rid, by_body, 500, b"")
            raise
        await run_in_threadpool(repeats.finish, rid, by_body, res.status_code, body)
        if about and res.status_code < 300:
            await run_in_threadpool(repeats.decided, about, rid)
        headers = {k: v for k, v in res.headers.items() if k.lower() != "content-length"}
        return Response(body, status_code=res.status_code, headers=headers)

    @app.get("/health")
    def health():
        ok, reason = scheduler.health_status()
        if not ok:
            return JSONResponse({"ok": False, "reason": reason}, status_code=503)
        commit = (os.environ.get("JOBHUB_GIT_SHA") or "").strip()[:12] or "unknown"
        return {"ok": True, "version": API_VERSION, "tools": len(server.TOOLS), "commit": commit}

    @app.get("/api/v1/tools", dependencies=auth)
    def tools():
        return {"tools": server.tool_list()}

    @app.post("/api/v1/tools/{name}", dependencies=auth)
    async def call(name: str, args: dict = Body(default_factory=dict)):
        return await run_in_threadpool(run_tool, name, args)

    @app.get("/api/v1/today", dependencies=auth)
    def today():
        return core.today_activity()

    @app.get("/api/v1/runs", dependencies=auth)
    def runs(limit: int = 30):
        limit = max(1, min(limit, 200))
        core.dispatch_queue()
        with core.db() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM run_queue ORDER BY n")]  # waiting runs first
            ids += [r["id"] for r in c.execute("SELECT id FROM runs ORDER BY started DESC LIMIT ?", (limit,))]
        return {"runs": [{k: v for k, v in core.run_status(i, 3).items()} for i in ids]}
    @app.post("/api/v1/whatsapp/numbers", dependencies=auth)
    async def whatsapp_numbers(file: UploadFile = File(...), company: str = "", default_country_code: str = ""):
        """Upload a PDF / Word / Excel / CSV / text file; every phone number in it is added to the WhatsApp list."""
        import whatsapp
        data = await file.read(whatsapp.MAX_FILE_BYTES + 1)
        try:
            text = await run_in_threadpool(whatsapp.file_to_text, data, file.filename or "")
        except Exception as e:  # noqa: BLE001 - corrupt or unsupported files are the caller's problem, not a 500
            raise HTTPException(422, f"could not read the file: {e}") from e
        return await run_in_threadpool(whatsapp.import_numbers, text, f"file:{(file.filename or '')[:60]}",
                                       default_country_code or None, company)

    @app.post("/api/v1/whatsapp/webhook")
    async def whatsapp_webhook(req: Request, s: str = ""):
        """Called by the gateway for incoming messages. Authenticated by the secret in the URL, not the bearer token."""
        import whatsapp
        ip = _client_ip(req)
        lockout.check(ip)
        if not hmac.compare_digest(s.encode(), whatsapp.webhook_secret().encode()):
            lockout.fail(ip)
            raise HTTPException(401, "bad webhook secret")
        try:
            payload = await req.json()
        except Exception:  # noqa: BLE001
            return {"ok": True}
        res = await run_in_threadpool(whatsapp.handle_event, payload)
        return {"ok": True, **res}

    @app.get("/api/v1/queue", dependencies=auth)
    def queue():
        return core.queue_state()

    browser_access.redact_access_log()  # signed attention links carry k in the query string

    @app.post("/api/v1/browser/session", dependencies=auth)
    async def browser_session(req: Request, body: dict = Body(default_factory=dict)):
        """Start the sign-in browser for a platform. mode='inapp' uses RemoteViewScreen (no VNC);
        default mode='vnc' keeps the existing single-use VNC ticket link untouched."""
        platform = str(body.get("platform", ""))
        if platform not in ("linkedin", "naukri", "indeed"):
            raise HTTPException(422, "platform must be linkedin, naukri or indeed")
        mode = str(body.get("mode") or "vnc").strip().lower()
        if mode not in ("vnc", "inapp"):
            raise HTTPException(422, "mode must be vnc or inapp")
        tool_args = {"platform": platform, **({"inapp": True} if mode == "inapp" else {})}
        res = await run_in_threadpool(run_tool, "login_platform", tool_args)
        if res["is_error"]:
            raise HTTPException(409, str(res["result"].get("error")))
        r = res["result"]
        if mode == "inapp":
            return {
                "platform": platform,
                "mode": "inapp",
                "run_id": r.get("run_id"),
                "queued": bool(r.get("queued")),
                "reused": bool(r.get("reused")),
                "position": int(r.get("position") or 0),
                "note": (f"Waiting in queue — another browser task is active. Sign-in for {platform} opens "
                         "inside the app once ready."
                         if r.get("queued") is True else
                         f"Sign in to {platform} directly inside the app. It closes automatically once linked."),
            }
        base = str(req.base_url).rstrip("/")
        return {"platform": platform, "run_id": r.get("run_id"), "queued": bool(r.get("queued")),
                "reused": bool(r.get("reused")), "position": int(r.get("position") or 0),
                "url": f"{base}/api/v1/browser/enter?t={browser_access.new_ticket(platform)}", "expires_in": browser_access.TICKET_TTL,
                "note": (f"Waiting in queue — another browser task is active. Sign-in for {platform} opens "
                         "automatically once Chrome starts; do not open the link yet."
                         if r.get("queued") is True else
                         f"Sign in to {platform} in the browser that opens. The window closes by itself once you are signed in.")}

    @app.get("/api/v1/browser/session/{run_id}/attention", dependencies=auth)
    def browser_session_attention(run_id: str):
        """Return the open/latest in-app login attention id bound to `run_id` (no VNC ticket minted)."""
        import attention
        rid_clean = str(run_id or "").strip()
        if not rid_clean or len(rid_clean) > 100:
            raise HTTPException(422, "invalid run_id")
        with attention._db() as c:
            row = c.execute(
                "SELECT id, status, kind, site FROM attention WHERE run_id=? AND kind='login' ORDER BY id DESC LIMIT 1",
                (rid_clean,),
            ).fetchone()
        if not row:
            return {"run_id": rid_clean, "attention_id": None, "status": "starting"}
        return {
            "run_id": rid_clean,
            "attention_id": int(row["id"]),
            "status": str(row["status"] or ""),
            "site": str(row["site"] or ""),
        }

    @app.get("/api/v1/browser/enter")
    def browser_enter(req: Request, t: str = ""):
        ip = _client_ip(req)
        lockout.check(ip)
        if browser_access.use_ticket(t) is None:
            lockout.fail(ip)
            raise HTTPException(401, "link expired or already used - open it again from the app")
        r = RedirectResponse(browser_access.vnc_url(os.environ.get("JOBHUB_VNC_PASSWORD", "")), status_code=303)
        r.set_cookie(browser_access.COOKIE, browser_access.cookie_value(), max_age=browser_access.COOKIE_TTL, path="/browser",
                     httponly=True, secure=True, samesite="lax")
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.get("/api/v1/attention/open")
    def attention_open(req: Request, id: int = 0, k: str = ""):
        """Link from a "job bot needs you" notification: opens the remote browser where the bot waits on a login or a
        human check. Valid only while that request is open (signed with the API token, expires with the request)."""
        import attention
        ip = _client_ip(req)
        lockout.check(ip)
        if not attention.link_ok(id, k, "browser"):  # only login / human_check links open the browser
            if not attention.sig_ok(attention.get(id), k, "browser"):  # our own link of a finished request is no attack
                lockout.fail(ip)
            raise HTTPException(403, "this request is finished or expired")
        r = RedirectResponse(browser_access.vnc_url(os.environ.get("JOBHUB_VNC_PASSWORD", "")), status_code=303)
        r.set_cookie(browser_access.COOKIE, browser_access.cookie_value(), max_age=browser_access.COOKIE_TTL, path="/browser",
                     httponly=True, secure=True, samesite="lax")
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Cache-Control"] = "no-store"
        return r

    def _answer_row(req: Request, rid: int, k: str, need_open: bool):
        """The otp / question row a signed answer link points at, or 403 (counted by the lockout)."""
        import attention
        ip = _client_ip(req)
        lockout.check(ip)
        r = attention.get(rid) if rid else None
        signed = good = attention.sig_ok(r, k, "answer")  # otp / question rows only; a malformed k is a normal failure
        if good and need_open:
            good = attention.link_ok(rid, k, "answer")
        if not good:
            if not signed:  # our own link of a finished request is no attack
                lockout.fail(ip)
            raise HTTPException(403, "this request is finished or expired")
        return r

    @app.get("/api/v1/attention/answer")
    def attention_answer_page(req: Request, id: int = 0, k: str = ""):
        """Answer page a question / OTP push opens: no bearer token, the signed k is the capability (like /open)."""
        import phone_alerts
        r = _answer_row(req, id, k, need_open=True)
        return Response(phone_alerts.answer_form(r, k), media_type="text/html; charset=utf-8",
                        headers=phone_alerts.HEADERS)

    @app.post("/api/v1/attention/answer")
    def attention_answer_post(req: Request, id: int = Form(0), k: str = Form(""),
                              value: str = Form("", max_length=1000)):
        import attention
        import phone_alerts
        _answer_row(req, id, k, need_open=False)  # a late answer is still signed: remembered, not lost
        if not value.strip():
            return Response(phone_alerts.message_page("No answer", "Go back and type an answer first."),
                            media_type="text/html; charset=utf-8", headers=phone_alerts.HEADERS)
        res = attention.answer_or_remember(id, value)
        return Response(phone_alerts.result_page(res), media_type="text/html; charset=utf-8",
                        headers=phone_alerts.HEADERS)

    def _open_browser_attention(rid: int) -> dict:
        import attention
        row = attention.get(rid) if rid > 0 else None
        if not row or row.get("kind") not in attention.BROWSER_KINDS:
            raise HTTPException(404, "this browser help request is no longer active")
        status = row.get("status")
        if status == "skipped":
            raise HTTPException(404, "This browser request was skipped.")
        if status == "done":
            raise HTTPException(404, "Completed — the bot is continuing.")
        if status != "open" or float(row.get("expires") or 0) < time.time():
            raise HTTPException(404, "This browser session has ended or expired.")
        return row

    @app.get("/api/v1/attention/{rid}/image", dependencies=auth)
    def attention_image(rid: int):
        """Bearer-token-only captcha block PNG for an open attention request. Deleted as soon as the request closes."""
        import attention
        if rid <= 0:
            raise HTTPException(404, "this request is finished or expired")
        row = attention.get(rid)
        if not row or row.get("status") != "open" or float(row.get("expires") or 0) < time.time():
            attention.delete_image(rid)
            raise HTTPException(404, "this request is finished or expired")
        data = attention.read_image(rid)
        if not data:
            raise HTTPException(404, "no image for this request")
        return Response(content=data, media_type="image/png",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Content-Type-Options": "nosniff"})

    view_waiters: set = set()  # frame requests being held right now

    @app.get("/api/v1/attention/{rid}/view/frame", dependencies=auth)
    async def attention_view_frame(rid: int, req: Request, wait_ms: int = 0, q: str = "", w: int = 0):
        """Latest JPEG frame. With wait_ms the answer is held until there is a newer frame than If-None-Match (304 at
        the deadline). The wait runs on the event loop: no worker thread is occupied."""
        import remote_view
        await run_in_threadpool(_open_browser_attention, rid)
        if_none_match = req.headers.get("if-none-match", "")
        prefs = remote_view.view_prefs(q, w)
        loop = asyncio.get_running_loop()
        started = loop.time()
        wait = min(max(wait_ms, 0), remote_view.MAX_WAIT_MS) / 1000
        if wait and len(view_waiters) >= MAX_VIEW_WAITERS:
            wait = 0
        ticket = object()
        if wait:
            view_waiters.add(ticket)
        try:
            while True:
                seen = remote_view.frame_signature(rid)  # before reading: a frame written meanwhile ends the wait
                frame = await run_in_threadpool(remote_view.read_frame, rid, if_none_match=if_none_match, prefs=prefs)
                prefs = None  # said once: a request held for long must not undo a newer choice
                if frame is not None and not frame["unchanged"]:
                    break
                if frame is None:
                    if if_none_match:
                        break  # the page the viewer shows is gone: say so now
                    wait = min(wait, 1.5)  # nothing to show yet: a short wait, so the app can report the state
                left = started + wait - loop.time()
                if left <= 0:
                    break
                recheck = loop.time() + min(left, 1.0)
                while loop.time() < recheck and remote_view.frame_signature(rid) == seen:
                    await asyncio.sleep(0.025)
                if await req.is_disconnected():
                    break
                await run_in_threadpool(_open_browser_attention, rid)  # finished or skipped meanwhile
        except TimeoutError as exc:
            raise HTTPException(429, "browser view is busy; try again shortly") from exc
        finally:
            view_waiters.discard(ticket)
        if frame is None:
            st = await run_in_threadpool(remote_view.session_state, rid)
            headers = {**remote_view.feature_headers(), "X-Session-State": st["state"]}
            if st["capture_error"]:
                headers["X-Capture-Error"] = st["capture_error"]
            return Response(status_code=204, headers=headers)
        headers = remote_view.frame_headers(frame["meta"])
        if frame["unchanged"]:
            return Response(status_code=304, headers=headers)
        return Response(content=frame["jpeg"], media_type="image/jpeg", headers=headers)

    @app.post("/api/v1/attention/{rid}/view/input", dependencies=auth)
    async def attention_view_input(rid: int, response: Response, body: dict = Body(...)):
        """One command, or {"commands": [...up to 20], "seq": n}. A retry must resend the same body: the same seq with
        the same commands is acknowledged without being applied again."""
        import remote_view
        await run_in_threadpool(_open_browser_attention, rid)
        batch = body.get("commands") if "commands" in body else [body]
        seq = body.get("seq")
        try:
            queued = await run_in_threadpool(remote_view.enqueue_batch, rid, batch, seq)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (RuntimeError, TimeoutError) as exc:
            raise HTTPException(429, str(exc)) from exc
        response.headers.update(remote_view.feature_headers())
        out = {"ok": True, "seq": seq, "queued": True}
        if "commands" not in body:
            out["type"] = queued["commands"][0]["type"]  # what older apps were sent
        return out

    @app.get("/api/v1/naukri-alerts", dependencies=auth)
    def naukri_alert_status():
        import naukri_alerts
        return naukri_alerts.status(core.load_profile())

    @app.put("/api/v1/naukri-alerts", dependencies=auth)
    def set_naukri_alerts(body: dict = Body(...)):
        import naukri_alerts
        try:
            return naukri_alerts.configure(core.load_profile(), body.get("enabled"))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/naukri-alerts/sync", dependencies=auth)
    def sync_naukri_alerts():
        import autopilot
        import naukri_alerts
        profile = core.load_profile()
        return naukri_alerts.sync(profile, int(autopilot.cfg(profile)["max_discover"]))

    @app.post("/api/v1/notifications/ntfy/setup", dependencies=auth)
    def ntfy_setup(body: dict | None = Body(default=None)):
        """Create (or with {"rotate": true} replace) the ntfy topic and save it through the profile save path.
        The only route that returns the topic."""
        import phone_alerts
        rotate = bool((body or {}).get("rotate")) if isinstance(body, dict) else False
        lock_target = Path(os.environ.get("JOBHUB_PROFILE") or (core.ROOT / "profile.yaml"))
        with PROFILE_EDIT_LOCK, core.profile_lock(lock_target):
            p = core.stored_profile()
            if phone_alerts.ensure_topic(p, rotate):
                _validate_profile(p, (p.get("applicant") or {}).get("resume_path"), p)
                _save_profile(p)
        return phone_alerts.setup_info(p)

    @app.get("/api/v1/notifications/status", dependencies=auth)
    def notifications_status():
        import phone_alerts
        return phone_alerts.status(core.load_profile())

    @app.post("/api/v1/notifications/test", dependencies=auth)
    def notifications_test():
        import phone_alerts
        return phone_alerts.send_test(core.load_profile())

    @app.post("/api/v1/notifications/fcm-token", dependencies=auth)
    def register_fcm_token(body: dict = Body(...)):
        import notify
        token = body.get("token")
        if not isinstance(token, str) or len(token) > 4096 or not token.strip():
            raise HTTPException(422, "token must be a nonempty string of at most 4096 characters")
        notify.save_fcm_token(token.strip())
        return {"saved": True}

    @app.get("/internal/browser-auth")
    def browser_auth(req: Request):
        """Called by Caddy (forward_auth) before it serves /browser/*: 204 only with a valid ticket cookie."""
        if browser_access.cookie_ok(req.cookies.get(browser_access.COOKIE, "")):
            return Response(status_code=204)
        raise HTTPException(401, "remote browser access needs a link from the app")


    @app.get("/api/v1/runs/{run_id}", dependencies=auth)
    def run(run_id: str, tail: int = 80):
        res = core.run_status(run_id, max(1, min(tail, 500)))
        if "error" in res:
            raise HTTPException(404, res["error"])
        return res

    @app.get("/api/v1/profile", dependencies=auth)
    def get_profile():
        return _serve_profile()

    @app.put("/api/v1/profile", dependencies=auth)
    async def put_profile(req: Request):
        raw = await req.body()
        size = len(raw)
        # JSON may write one character as 12 bytes of escapes: measure what it says. YAML aliases rule that out for YAML.
        if MAX_PROFILE_BYTES < size <= 3 * MAX_PROFILE_BYTES and raw.lstrip().startswith(b"{"):
            try:
                size = _json_bytes(json.loads(raw))
            except ValueError:
                pass
        if size > MAX_PROFILE_BYTES:
            raise HTTPException(413, "profile too large")
        try:
            text = raw.decode("utf-8")
            try:  # YAML would read the two escapes of one JSON character (\ud842\udfb7) as two characters
                data = json.loads(text) if text.lstrip().startswith("{") and "\\u" in text else yaml.safe_load(text)
            except json.JSONDecodeError:
                data = yaml.safe_load(text)
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            raise HTTPException(422, f"invalid YAML/JSON: {e}") from e
        import screening_answers
        is_json = req.headers.get("content-type", "").startswith("application/json") or raw.strip().startswith(b"{")

        def change(p):
            if not isinstance(data, dict):
                _validate_profile(data, _stored_resume_path())
            new = _unmask(data, p or {})
            base = None if version else _last_given()
            if base is not None and p is not None:
                new = _merge_edit(base, new, p)
                if _practice(p) and not _practice(new) and not all(map(_practice, _served.values())):
                    new.setdefault("safety", {})["dry_run_default"] = True  # maybe an old copy: practice mode is never ended by accident
            screening_answers.merge_identical_skill_aliases(new)
            _validate_profile(new, (p.get("applicant") or {}).get("resume_path") if p else _RESUME_UNCHECKED, p)
            if base is None and p and not version and (p.get("safety") or {}).get("dry_run_default") is True:
                new["safety"]["dry_run_default"] = True  # nobody can tell how old this text is: practice mode stays on
            return new, None if is_json or new != data else raw
        version = req.headers.get("if-match", "").strip(' "')
        return await run_in_threadpool(_change_profile, change, version)

    @app.patch("/api/v1/profile", dependencies=auth)
    async def patch_profile(req: Request, patch_data: dict = Body(...)):
        """Recursively update specific sections of profile.yaml from structured JSON."""
        try:
            patch_size = _json_bytes(patch_data)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "profile patch must contain finite JSON values") from exc
        if patch_size > MAX_PROFILE_BYTES:
            raise HTTPException(413, "profile too large")

        def _merge(orig, patch):
            for k, v in patch.items():
                if isinstance(v, dict) and isinstance(orig.get(k), dict):
                    _merge(orig[k], v)
                else:
                    orig[k] = v

        version = req.headers.get("if-match", "").strip(' "')

        def change(p):
            if p is None:
                raise HTTPException(409, "There is no profile yet. Save a whole one first.")
            saved_profile, p = p, copy.deepcopy(p)
            patch = _unmask(patch_data, p)
            stored_resume = (p.get("applicant") or {}).get("resume_path")
            # The skill editor sends the entire map, including deletions. Other
            # profile objects retain the usual recursive PATCH semantics.
            if isinstance(patch.get("screening"), dict) and "skill_years" in patch["screening"] and isinstance(p.get("screening"), dict):
                mine, saved = patch["screening"]["skill_years"], p["screening"].pop("skill_years", None)
                def skills(q):
                    return ((q or {}).get("screening") or {}).get("skill_years") or {}
                opened = None if version else skills(_last_given())
                if isinstance(mine, dict) and isinstance(saved, dict) and isinstance(opened, dict):
                    patch["screening"]["skill_years"] = _merge_edit(opened, mine, saved)  # one learned meanwhile stays
            if isinstance(patch.get("answer_rules"), dict):
                import master_profile_facts
                was_untouched = not master_profile_facts.effective_stored_rules(p)
                if was_untouched:
                    p["answer_rules"] = {}
                asked = set(p.get("answer_rules_asked") or ())
                for rk, rv in patch["answer_rules"].items():
                    if rv is None:
                        asked.add(rk)
                    else:
                        asked.discard(rk)
                if asked:
                    p["answer_rules_asked"] = sorted(asked)
                else:
                    p.pop("answer_rules_asked", None)
            _merge(p, patch)
            import screening_answers
            screening_answers.merge_identical_skill_aliases(p)
            _validate_profile(p, stored_resume, saved_profile)
            return p, None
        return await run_in_threadpool(_change_profile, change, version)

    import answer_sources
    import guided_questions
    answer_sources.routes(app, auth)
    guided_questions.routes(app, auth)

    @app.get("/api/v1/form-questions", dependencies=auth)
    def get_form_questions(all: bool = False):
        import form_qa
        if all:
            return {"questions": form_qa.all_questions_for_display()}
        return {"questions": review_inbox.waiting_questions()}

    @app.get("/api/v1/master-prompt/additions", dependencies=auth)
    def get_master_prompt_additions(company: str = "", location: str = "", global_only: bool = True):
        import form_qa
        return {"additions": form_qa.verified_additions(company=company, location=location, global_only=global_only)}

    @app.post("/api/v1/master-prompt/generate", dependencies=auth)
    async def post_master_prompt_generate(body: dict = Body(default={})):
        import master_profile_qa
        if not isinstance(body, dict):
            raise HTTPException(422, "Request body must be a JSON object")
        brief = body.get("brief") or ""
        existing = body.get("existing_prompt") or ""
        if not isinstance(brief, str) or len(brief) > master_profile_qa.MAX_BRIEF_CHARS:
            raise HTTPException(422, f"brief must be a string up to {master_profile_qa.MAX_BRIEF_CHARS} chars")
        if not isinstance(existing, str) or len(existing) > master_profile_qa.MAX_MASTER_PROMPT_CHARS:
            raise HTTPException(422, f"existing_prompt must be a string up to {master_profile_qa.MAX_MASTER_PROMPT_CHARS} chars")
        try:
            return await run_in_threadpool(
                master_profile_qa.generate_master_prompt,
                None,
                brief=brief,
                existing_prompt=existing,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (master_profile_qa.StructuredOutputError, llm.LLMError) as exc:
            raise HTTPException(502, "Could not generate a profile draft. Check your AI provider and key.") from exc

    @app.post("/api/v1/qa/preview", dependencies=auth)
    async def post_qa_preview(body: dict = Body(...)):
        import master_profile_qa
        if not isinstance(body, dict):
            raise HTTPException(422, "Request body must be a JSON object")
        question = str(body.get("question") or "").strip()
        if not question or len(question) > 400:
            raise HTTPException(422, "question must be 1-400 characters")
        options = body.get("options") if isinstance(body.get("options"), list) else []
        mp = body.get("master_prompt")
        if mp is not None and (not isinstance(mp, str) or len(mp) > master_profile_qa.MAX_MASTER_PROMPT_CHARS):
            raise HTTPException(422, "Invalid master_prompt")
        job = {
            "company": str(body.get("company") or "")[:120],
            "title": str(body.get("title") or "")[:160],
            "location": str(body.get("location") or "")[:120],
            "description": str(body.get("description") or "")[:master_profile_qa.MAX_JD_CHARS],
        }
        q_item = {
            "id": "preview",
            "question": question,
            "kind": str(body.get("kind") or "text")[:30],
            "multi": bool(body.get("multi")),
            "options": [str(o)[:160] for o in options[:40]],
            "max_chars": body.get("max_chars"),
        }
        out = await run_in_threadpool(
            master_profile_qa.answer_questions,
            [q_item],
            master_prompt=mp,
            job=job,
            retries=0,
        )
        return {"result": out[0]}

    @app.delete("/api/v1/form-questions/{qid}", dependencies=auth)
    def delete_form_question(qid: int):
        import form_qa
        if not 0 < qid <= 9223372036854775807:
            raise HTTPException(422, "id must be a positive SQLite integer")
        return {"deleted": form_qa.delete_question(qid)}

    @app.get("/api/v1/form-layouts", dependencies=auth)
    def get_form_layouts(limit: int = 100, ats: str = "", host: str = ""):
        import form_layouts
        return {"layouts": form_layouts.list_layouts(limit=limit, ats=ats, host=host)}

    @app.get("/api/v1/site-accounts", dependencies=auth)
    def get_site_accounts():
        import session_check
        import site_accounts
        return {"accounts": session_check.board_accounts() + site_accounts.employer_overview()}

    @app.get("/api/v1/conversion", dependencies=auth)
    def get_conversion():
        return conversion.report()

    @app.get("/api/v1/analytics/funnel", dependencies=auth)
    def get_funnel():
        import funnel
        return funnel.report()

    @app.get("/api/v1/copilot/payload", dependencies=auth)
    def get_copilot_payload(job_id: int):
        import copilot
        try:
            return copilot.payload(job_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/copilot/draft-answers", dependencies=auth)
    async def post_copilot_draft_answers(body: dict = Body(...)):
        import copilot
        if not isinstance(body, dict):
            raise HTTPException(422, "Request body must be a JSON object")
        job_id = body.get("job_id")
        if type(job_id) is not int or not 0 < job_id < 2**63:
            raise HTTPException(422, "Invalid job_id")
        questions = body.get("questions")
        if not isinstance(questions, list) or not 1 <= len(questions) <= 25:
            raise HTTPException(422, "questions must be a list of 1-25 fields")
        try:
            return await run_in_threadpool(copilot.draft_answers, job_id, questions)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/copilot/answer", dependencies=auth)
    def post_copilot_answer(body: dict = Body(...)):
        """The owner's own answer to one field the phone autofill could not fill."""
        import copilot
        job_id, question = body.get("job_id"), body.get("question")
        if type(job_id) is not int or not 0 < job_id < 2**63:
            raise HTTPException(422, "Invalid job_id")
        if not isinstance(question, dict):
            raise HTTPException(422, "Invalid question")
        try:
            return copilot.owner_answer(job_id, question, body.get("answer"), save=body.get("save") is True)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/copilot/mark-submitted", dependencies=auth)
    def post_copilot_mark_submitted(body: dict = Body(...)):
        import copilot
        job_id = body.get("job_id")
        if type(job_id) is not int or not 0 < job_id < 2**63:
            raise HTTPException(422, "Invalid job_id")
        task_id = body.get("task_id")
        if task_id is not None and (type(task_id) is not int or not 0 < task_id < 2**63):
            raise HTTPException(422, "Invalid task_id")
        try:
            return copilot.mark_submitted(job_id, url=str(body.get("url") or ""), task_id=task_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/conversion/opened", dependencies=auth)
    def phone_opened(body: dict = Body(...)):
        task_id = body.get("task_id")
        if type(task_id) is not int or not 0 < task_id < 2**63:
            raise HTTPException(422, "Invalid task number")
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not conversion.record(db, task_id, "opened", review_states=selected_apply.REVIEW_STATES):
                raise HTTPException(409, "Phone handoff is no longer available")
        return {"ok": True}

    @app.get("/api/v1/review", dependencies=auth)
    def get_review_inbox():
        inbox_items = review_inbox.items()
        return {"counts": review_inbox.counts(inbox_items), "items": inbox_items}

    @app.post("/api/v1/review/actions", dependencies=auth)
    def post_review_actions(body: dict = Body(...)):
        try:
            return review_inbox.act(body.get("action"), body.get("job_ids"), dry_run=body.get("dry_run"),
                                    task_ids=body.get("task_ids"))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/review/confirm-email", dependencies=auth)
    def post_review_confirm_email():
        import apply_confirm
        return apply_confirm.reconcile(core.load_profile())

    @app.post("/api/v1/form-questions/answer", dependencies=auth)
    def answer_form_question(body: dict = Body(...)):
        import form_qa
        qid = body.get("id")
        ans = body.get("answer")
        if type(qid) is int and -2**63 < qid < 0 and isinstance(ans, str) and ans.strip():
            try:
                return review_inbox.answer_live(-qid, ans)  # a question a form waits for right now
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        if type(qid) is not int or qid <= 0:
            raise HTTPException(422, "id must be a positive integer")
        if qid > 9223372036854775807:
            raise HTTPException(422, "id must not exceed 9223372036854775807")
        if not isinstance(ans, str) or not ans.strip():
            raise HTTPException(422, "answer must be a nonempty string")
        import attention
        if why := attention.too_long(ans):
            raise HTTPException(422, why)
        try:
            saved = form_qa.save_answer(qid, ans, country=body.get("country") or "")
            if saved:
                rows = [q for q in form_qa.all_questions() if q.get("id") == qid]
                comp = rows[0].get("company", "") if rows else ""
                scope = rows[0].get("scope", "") if rows else ""
                if not rows or str(rows[0].get("answer") or "").strip():  # a "No" to a confirmation answers nothing yet
                    import question_guard
                    selected_apply.release_qa_holds(company=comp, scope=scope)
                    question_guard.release_waiting(qid)
                else:
                    return {"saved": saved, "declined": True}  # the offered answer was refused; the question itself is open
            return {"saved": saved}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/form-questions/custom", dependencies=auth)
    def add_custom_form_question(body: dict = Body(...)):
        import form_qa
        q = body.get("question")
        ans = body.get("answer")
        if not isinstance(q, str) or not isinstance(ans, str) or not q.strip() or not ans.strip():
            raise HTTPException(422, "question and answer are required")
        if len(form_qa.key(q)) < 3:
            raise HTTPException(422, "question is too short")
        if form_qa.scope_for(q):
            raise HTTPException(422, "Employer-specific answers must be saved from that employer's pending question")
        try:
            form_qa.remember(q.strip(), ans.strip())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        import question_guard
        question_guard.release_answered(q.strip())
        return {"ok": True}

    @app.get("/api/v1/resume", dependencies=auth)
    def get_resume():
        return resume.info(core.load_profile())

    @app.get("/api/v1/resume/file", dependencies=auth)
    def get_resume_file():
        p = core.load_profile()
        try:
            f = resume.safe_resume_path((p.get("applicant") or {}).get("resume_path"), allow_empty=True)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if f is None or not f.exists():
            raise HTTPException(404, "no resume uploaded")
        return FileResponse(f, media_type="application/pdf", filename=resume.attachment_name(p),
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/resume/ats", dependencies=auth)
    async def check_resume_ats(keywords: str = Form("", max_length=12000),
                               file: UploadFile | None = File(None)):
        """Check the saved resume or a temporary PDF without changing the active resume."""
        import resume_ats
        try:
            required = resume_ats.parse_keywords(keywords) if keywords.strip() else []
            profile = core.load_profile()
            if file is None:
                data = await run_in_threadpool(resume_ats.saved_bytes, profile)
                source = "saved"
            else:
                try:
                    data = await file.read(MAX_RESUME_BYTES + 1)
                finally:
                    await file.close()
                source = "upload"
            if len(data) > MAX_RESUME_BYTES:
                raise HTTPException(413, "resume must be <= 5 MB")
            report = await run_in_threadpool(
                resume_ats.analyze, data, required, profile=profile, use_llm=True
            )
            return {**report, "source": source}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/resume", dependencies=auth)
    async def upload_resume(file: UploadFile = File(...), update_profile: bool = True, replace_search: bool = False,
                            sync_naukri: bool = False):
        """Save the resume, then (by default) refresh profile skills from it so search and scoring follow the new
        resume. replace_search=true also replaces search keywords/title rules (needs an LLM); sync_naukri=true pushes
        it to the Naukri profile (live only when the profile allows live actions)."""
        import resume_ats
        try:
            data = await file.read(MAX_RESUME_BYTES + 1)
        finally:
            await file.close()
        if len(data) > MAX_RESUME_BYTES:
            raise HTTPException(413, "resume must be <= 5 MB")
        try:
            await run_in_threadpool(resume_ats.extract_pdf, data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        p = core.load_profile()
        try:
            dest = resume.safe_resume_path((p.get("applicant") or {}).get("resume_path"))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        out = {"saved": str(dest), "bytes": len(data),
               "resume": await run_in_threadpool(resume.save_upload, p, data, file.filename or "resume.pdf")}
        replace_search = replace_search or bool((p.get("search") or {}).get("auto_from_resume"))
        if update_profile and out["resume"].get("readable"):
            out["profile_update"] = await run_in_threadpool(server.resume_to_profile, {"apply": True, "replace_search": replace_search})
        elif update_profile:
            out["profile_update"] = {"applied": False, "changed": {}, "reason": "Your profile was not changed: no contact details or "
                                     "skills could be read from this resume. Upload a PDF with selectable text, or fill the profile yourself."}
        if sync_naukri:
            out["naukri_sync"] = await run_in_threadpool(server.sync_resume, {})
        return out

    # ---- Document Vault (auto / ask / blocked tiers enforced in documents.py)
    @app.get("/api/v1/documents", dependencies=auth)
    def list_documents():
        import documents
        return documents.list_all()

    @app.post("/api/v1/documents/{doc_type}", dependencies=auth)
    async def upload_document(doc_type: str, file: UploadFile = File(...)):
        import documents
        try:
            data = await file.read(documents.MAX_DOC_BYTES + 1)
        finally:
            await file.close()
        if len(data) > documents.MAX_DOC_BYTES:
            raise HTTPException(413, "document must be <= 5 MB")
        try:
            entry = await run_in_threadpool(documents.save_upload, doc_type, data, file.filename or "document")
            return {"document": entry}
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/v1/documents/{doc_type}/file", dependencies=auth)
    def get_document_file(doc_type: str):
        import documents
        try:
            got = documents.get_file(doc_type)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if got is None:
            raise HTTPException(404, "document not uploaded")
        path, meta = got
        return FileResponse(path, media_type=meta["mime_type"], filename=meta["filename"])

    @app.delete("/api/v1/documents/{doc_type}", dependencies=auth)
    def delete_document(doc_type: str):
        import documents
        try:
            removed = documents.delete_doc(doc_type)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"deleted": removed, "doc_type": doc_type}

    @app.get("/api/v1/accounts", dependencies=auth)
    def accounts():
        p = core.load_profile()
        return {"platforms": {pl: server._has_session(pl) for pl in ("linkedin", "naukri", "indeed")},
                "gmail": {"user": p["hr_outreach"].get("gmail_user", ""), "app_password": bool(core.read_secret("gmail_app_password"))},
                "remote_browser_url": os.environ.get("JOBHUB_REMOTE_BROWSER_URL", "")}

    @app.put("/api/v1/accounts/gmail", dependencies=auth)
    async def link_gmail(email: str = Body(..., embed=True, max_length=200),
                         app_password: str = Body("", embed=True, max_length=64), test: bool = Body(True, embed=True)):
        email = email.strip()
        if not EMAIL_RX.fullmatch(email):
            raise HTTPException(422, "invalid email address")
        pw = app_password.replace(" ", "").strip()
        if pw and len(pw) != 16:
            raise HTTPException(422, "a Gmail app password has 16 characters")
        if pw and test:
            import smtplib
            import ssl
            def _login():
                with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=20) as smtp:
                    smtp.login(email, pw)
            try:
                await run_in_threadpool(_login)
            except smtplib.SMTPAuthenticationError as e:
                raise HTTPException(422, "Gmail rejected this address / app password") from e
            except OSError as e:
                raise HTTPException(502, f"could not reach smtp.gmail.com to test: {type(e).__name__}") from e
        if pw:
            f = core.SECRETS / "gmail_app_password"
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(pw)
            os.chmod(f, 0o600)
        def change(p):
            p = p if p is not None else core.stored_profile()
            p["hr_outreach"]["gmail_user"] = email
            if str(p["applicant"].get("email", "")).strip().lower() in resume.PLACEHOLDERS:
                p["applicant"]["email"] = email
            return p, None
        await run_in_threadpool(_change_profile, change)
        return {"gmail_user": email, "app_password_saved": bool(core.read_secret("gmail_app_password")), "tested": bool(pw and test)}

    @app.put("/api/v1/secrets/{name}", dependencies=auth)
    async def put_secret(name: str, value: str = Body(..., embed=True, min_length=1, max_length=4096)):
        if name not in ALLOWED_SECRETS:
            raise HTTPException(404, f"secret must be one of {sorted(ALLOWED_SECRETS)}")
        f = core.SECRETS / name
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(value.strip())
        os.chmod(f, 0o600)
        if name in SECRET_TO_KEY:
            keys.clear(SECRET_TO_KEY[name])  # a replaced key gets a fresh start: lift any cooldown
        return {"saved": name}

    @app.get("/api/v1/secrets", dependencies=auth)
    def list_secrets():
        return {"secrets": {n: (keys.present(SECRET_TO_KEY[n]) if n in SECRET_TO_KEY else bool(core.read_secret(n)))
                            for n in sorted(ALLOWED_SECRETS)},
                "cooldowns": {k: v["cooldown"] for k, v in keys.report().items() if v["cooldown"]}}

    @app.get("/api/v1/emails/replies", dependencies=auth)
    def get_email_replies(status: str | None = None, limit: int = 50):
        import email_scanner
        return {"replies": email_scanner.list_replies(status=status, limit=limit)}

    @app.post("/api/v1/emails/scan", dependencies=auth)
    async def trigger_email_scan():
        import email_scanner
        res = await run_in_threadpool(email_scanner.scan_inbox, core.load_profile())
        return res

    @app.put("/api/v1/emails/replies/{id}/draft", dependencies=auth)
    def update_email_draft(id: int, draft: str = Body(..., embed=True)):
        import email_scanner
        ok = email_scanner.update_draft(id, draft)
        if not ok:
            raise HTTPException(409, "Reply is unavailable for editing or the draft is empty or too long")
        return {"updated": id}

    @app.post("/api/v1/emails/replies/{id}/send", dependencies=auth)
    async def send_email_reply(id: int, payload: dict | None = Body(default=None)):
        import email_scanner
        payload = payload or {}
        if set(payload) - {"draft", "attach_resume", "expected_recipient"}:
            raise HTTPException(422, "Unknown reply review fields")
        res = await run_in_threadpool(email_scanner.send_approved_reply, id, core.load_profile(), **payload)
        if not res.get("ok"):
            raise HTTPException(400, res.get("error", "Failed to send reply"))
        return res

    @app.post("/api/v1/email_replies/{reply_id}/ignore", dependencies=auth)
    def ignore_email_reply(reply_id: int):
        import email_scanner
        res = email_scanner.ignore_reply(reply_id)
        if not res.get("ok"):
            raise HTTPException(404 if res.get("code") == "not_found" else 409,
                                res.get("error", "Cannot dismiss reply"))
        return res

    # ------------------------------------------------------------ MCP over HTTP (JSON response mode)
    @app.post("/mcp", dependencies=auth)
    async def mcp(req: Request):
        try:
            msg = await req.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
        if isinstance(msg, list):
            out = [r for r in [await _mcp_one(m) for m in msg] if r is not None]
            return JSONResponse(out) if out else JSONResponse(None, status_code=202)
        r = await _mcp_one(msg)
        return JSONResponse(r) if r is not None else JSONResponse(None, status_code=202)

    return app


async def _mcp_one(m: Any) -> dict | None:
    if not isinstance(m, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    method, id_ = m.get("method"), m.get("id")
    if id_ is None:  # notification
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": id_, "result": result}

    if method == "initialize":
        pv = (m.get("params") or {}).get("protocolVersion", "2025-06-18")
        return ok({"protocolVersion": pv, "capabilities": {"tools": {}}, "serverInfo": server.SERVER})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": server.tool_list()})
    if method == "tools/call":
        p = m.get("params") or {}
        name, args = p.get("name"), p.get("arguments") or {}
        if name not in server.HANDLERS:
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32602, "message": f"unknown tool {name}"}}
        try:
            res = await run_in_threadpool(run_tool, name, args)
        except HTTPException as e:
            return ok({"content": [{"type": "text", "text": str(e.detail)}], "isError": True})
        return ok({"content": [{"type": "text", "text": json.dumps(res["result"], indent=2)}], "isError": res["is_error"]})
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32601, "message": f"method not found: {method}"}}

