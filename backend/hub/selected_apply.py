"""Apply only to explicitly selected postings, with durable per-job progress.

The selected path never launches a discovery bot or falls back to email. Browser
sessions and the existing form engine are reused for LinkedIn, Naukri and ATS sites.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import inspect
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from urllib.parse import unquote, urlsplit
import uuid

import core
import durable
import naukri_routes
import services
from posting_identity import (canonical_posting_url, job_numbers, maybe_same_vacancy, requisition, same_vacancy, shared_number, site_job,
                              vacancy_parts)

ACTIVE = ("queued", "running")
REVIEW_STATES = ("requires_input", "human_check", "login_required", "needs_review", "form_unconfirmed", "failed")
OUTCOMES = {"unresolved": "requires_input", "login": "login_required", "captcha": "human_check",
            "no_form": "needs_review", "unconfirmed": "form_unconfirmed", "error": "failed",
            "dry_filled": "previewed", "preview_ready": "previewed", "closed": "closed", "stopped": "cancelled",
            "manual": "needs_review"}
NAUKRI_PREVIEW_REASON = "Naukri did not open this job for the bot. Open it and apply yourself."
_NO_ENDPOINT_ATS_RX = re.compile(
    r"^(?:(?P<sub1>.+)\.)?(?P<base>keka\.com|zohorecruit\.(?:com|in)|smartrecruiters\.com|icims\.com|"
    r"successfactors\.(?:com|eu)|sapsf\.(?:com|eu)|bamboohr\.com|avature\.net|contactrh\.com|contacthr\.com|"
    r"ripplehire\.com|rippling\.com)$",
    re.I,
)
_PATH_TENANT_ATS_BASES = frozenset({"smartrecruiters.com", "rippling.com"})
_GENERIC_ATS_SUBS = frozenset({
    "www", "jobs", "job", "careers", "career", "apply", "recruiting", "talent",
    "performancemanager", "performancemanager4", "performancemanager5", "performancemanager8",
    "career2", "careers2", "career4", "career5", "career8", "career10", "career12",
})
_TENANT_SUFFIX_WORDS = frozenset({
    "global", "india", "tech", "technologies", "technology", "careers", "career", "jobs", "job",
    "group", "corp", "inc", "labs", "systems", "solutions", "digital", "services", "cloud",
    "software", "hq", "us", "uk", "eu",
})


def _decoded_safe_segments(path: str) -> list[str] | None:
    """Return non-empty path segments, or None on dot-segments/backslashes/control chars."""
    if not path:
        return []
    raw_parts = [p for p in path.split("/") if p]
    segs = []
    for raw in raw_parts:
        seg = unquote(unquote(raw))
        if seg in (".", "..") or "\\" in seg or "/" in seg or "\x00" in seg:
            return None
        segs.append(seg)
    return segs


def _tenant_label_matches_word(label: str, word: str) -> bool:
    """Exact match or anchored company-word prefix followed only by known org/geo suffix words (two-letter suffixes
    like 'us' require a longer stem so 'campus' never matches 'camp')."""
    if label == word:
        return True
    if label.startswith(word):
        rest = label[len(word):]
        return rest in _TENANT_SUFFIX_WORDS and (len(rest) > 2 or len(word) >= 6)
    return False


def _ats_tenant_owned(url: str, company: str, career_resolve) -> bool:
    """Verify company ownership against the ATS tenant subdomain/path, never against the ATS provider domain
    or generic company words."""
    parsed = urlsplit(url or "")
    m = _NO_ENDPOINT_ATS_RX.match((parsed.hostname or "").lower().rstrip("."))
    if not m or not company:
        return False
    segs = _decoded_safe_segments(parsed.path)
    if segs is None:
        return False
    words = career_resolve._company_words(company)
    non_generic = words - career_resolve.WORKDAY_GENERIC_COMPANY_WORDS
    if not non_generic:
        return False
    base = m.group("base").lower()
    if base in _PATH_TENANT_ATS_BASES:
        tenant_slug = segs[0].lower() if segs and segs[0].lower() not in _GENERIC_ATS_SUBS else ""
        if not tenant_slug:
            return False
        tokens = [t for t in re.split(r"[^a-z0-9]+", tenant_slug) if t]
    else:
        sub = (m.group("sub1") or "").lower()
        tokens = [t for t in re.split(r"[.\-]+", sub) if t and t not in _GENERIC_ATS_SUBS]
    # Keep unstripped tokens ("Level3") alongside stripped numbered duplicate tokens ("SopraSteria1").
    raw_tokens = tokens
    tokens = list(dict.fromkeys([*raw_tokens, *(re.sub(r"(?<=[a-z])\d{1,2}$", "", t) for t in raw_tokens)]))
    if not tokens:
        return False
    joined_company = re.sub(r"[^a-z0-9]", "", "".join(sorted(non_generic)))
    # The whole name in order, generic words included ("thewarehousegroup").
    whole_name = "".join(re.findall(r"[a-z0-9]+", career_resolve.SUFFIX_RX.sub(" ", company.lower())))
    all_words_match = all(any(_tenant_label_matches_word(tok, w) for tok in tokens) for w in non_generic)
    return (
        all_words_match
        or (bool(joined_company) and joined_company in tokens)
        or (len(whole_name) >= 5 and whole_name in tokens)
    )


def _is_single_no_endpoint_posting(url: str, career_resolve) -> bool:
    """Reject traversal segments and path-tenanted board indexes (e.g. jobs.smartrecruiters.com/Acme/)."""
    parsed = urlsplit(url or "")
    segs = _decoded_safe_segments(parsed.path)
    if segs is None:
        return False
    m = _NO_ENDPOINT_ATS_RX.match((parsed.hostname or "").lower().rstrip("."))
    if m and m.group("base").lower() in _PATH_TENANT_ATS_BASES:
        base = m.group("base").lower()
        rest = [s for s in segs[1:] if not career_resolve._LOCALE_RX.fullmatch(s)]
        if base == "rippling.com":
            # /<tenant>/[locale/]jobs/<posting-id>
            return (
                len(rest) >= 2
                and rest[0].lower() == "jobs"
                and rest[1].lower() not in career_resolve._GENERIC_PATH_WORDS
            )
        # SmartRecruiters: /<tenant>/[locale/]<posting-id-or-slug>, never /departments/... or /locations/...
        index_prefixes = career_resolve._GENERIC_PATH_WORDS | {
            "departments", "department", "locations", "location", "teams", "team",
            "categories", "category", "filters",
        }
        return bool(rest) and rest[0].lower() not in index_prefixes
    return career_resolve.names_one_posting(url)


_VERIFY_DETAIL_MESSAGES = {
    "location_mismatch": "The employer posting location did not match this listing.",
    "title_mismatch": "The employer posting title did not match this listing.",
    "tenant_mismatch": "The employer portal tenant did not match this company.",
    "ats_not_owned": "The employer portal did not match this company.",
    "board_name_mismatch": "The employer board name did not match this company.",
    "no_endpoint": "This ATS portal has no automatic pre-check endpoint.",
    "http_403": "The employer portal blocked verification (HTTP 403).",
    "http_429": "The employer portal rate-limited verification (HTTP 429).",
    "posting_not_found": "The posting was not found on the employer portal.",
    "not_public_ats": "The employer link is not this company's own site or a known job portal.",
    "short_link_unverified": "The short link did not lead to this company's job posting.",
}
_CHECKED = {"location_mismatch": ("location", "location"), "title_mismatch": ("title", "job title"),
            "board_name_mismatch": ("company", "company name")}


def mismatch_text(check) -> str:
    """The detail that differs between the board and the employer page, with both values ("" when it is not known)."""
    if not isinstance(check, dict) or not check.get("listing") or not check.get("employer"):
        return ""
    name = next((words for field, words in _CHECKED.values() if field == check.get("field")), "")
    return (f"The {name} differs: this listing says \"{str(check['listing'])[:120]}\", the employer page says "
            f"\"{str(check['employer'])[:120]}\".") if name else ""


def expand_short_link(url: str) -> str:
    """The Greenhouse page a grnh.se link leads to. One redirect is read and never followed; any other link stays as it is."""
    if (urlsplit(url or "").hostname or "").lower().rstrip(".") != "grnh.se":
        return url
    import requests
    try:
        hop = requests.get(url, timeout=(2, 3), allow_redirects=False)
        to = str((getattr(hop, "headers", None) or {}).get("Location") or "")
        host = (urlsplit(to).hostname or "").lower().rstrip(".")
    except (requests.RequestException, ValueError):
        return url
    greenhouse = host == "greenhouse.io" or host.endswith(".greenhouse.io")
    return to if hop.status_code in (301, 302, 303, 307, 308) and to.startswith("https://") and greenhouse else url


def advertised_employer_page(method: str, result: dict, board_url: str) -> str:
    """The employer page a board posting itself advertises, for the owner to open when the bot could not confirm it.
    Never promoted to jobs.apply_url: only the owner decides that the page is right."""
    from career_apply_browser import _public_external_url
    if (method == "career" or result.get("reason_code") not in EXTERNAL_ROUTES
            or result.get("external_evidence") != "explicit_apply_link"
            or result.get("submission_attempted") is not False or result.get("submission_confirmed") is True):
        return ""
    for link in (result.get("employer_url"), result.get("external_url")):
        page = _public_external_url(link, board_url)
        if page.startswith("https://"):
            return page
    return ""


def employer_page_found(link: str, board_url: str, detail: dict) -> dict:
    """What a failed check of the advertised employer link still learned: the page itself and the detail that differs."""
    from career_apply_browser import _public_external_url
    out = {}
    page = _public_external_url(str(detail.get("target") or "") or expand_short_link(link), board_url)
    if page.startswith("https://"):
        out["employer_url"] = page
    if detail.get("why") in _CHECKED:
        out["route_check"] = {"field": _CHECKED[detail["why"]][0], "listing": str(detail.get("listing") or "")[:200],
                              "employer": str(detail.get("employer") or "")[:200]}
    return out


class JobTimedOut(BaseException):
    """One selected job ran past its time limit (BaseException: form code must not swallow it)."""


class JobStopped(JobTimedOut):
    """This job ends now, before anything was sent; `result` is its outcome."""

    def __init__(self, result: dict):
        super().__init__(str(result.get("reason") or ""))
        self.result = {"submission_attempted": False, "submission_confirmed": False, **result}


_RUNNING = threading.local()  # .job = the job run() works on in this process: owner_wait() notes in the database that it only waits


NAUKRI_DEFAULT_JOB_LIMIT_SEC = 150
NAUKRI_OPEN_LIMIT_SEC = 45  # a posting that is not open by then is blocked for the server: the owner gets it now


def job_time_limit_sec(profile: dict, method: str = "") -> float:
    """Per-job time limit. Naukri defaults lower: when its edge refuses the server's browser, the page never opens,
    and waiting the full 360 s per posting only delays the owner's next job. Profile limits always win."""
    limits = profile.get("limits") or {}
    explicit = limits.get("apply_job_timeout_sec")
    if method == "naukri":
        explicit = limits.get("naukri_job_timeout_sec") or explicit or NAUKRI_DEFAULT_JOB_LIMIT_SEC
    return max(1.0, min(3600.0, float(explicit or 360)))


STAGES = (
    "browser_start",
    "session_check",
    "navigation",
    "form_scan",
    "apply_click",
    "sign_in",  # the site asks for an account: nothing of the application is filled or sent meanwhile
    "filling",  # every press so far is proven to have sent nothing
    "drawer",
    "confirmation",
)


# Stages before the application form is scanned; a timeout here means nothing was submitted.
_PRE_FORM_STAGES = ("browser_start", "session_check", "navigation")
# With the form filler's own word that nothing was tried, these prove that nothing was sent. They are not in the list above,
# because they are stored although the form was reached before.
_NOTHING_SENT_STAGES = (*_PRE_FORM_STAGES, "sign_in", "filling")


def report_stage(job: dict | None, stage: str) -> None:
    """Record a fixed-enum execution stage for the active job and emit its progress marker."""
    if stage not in STAGES:
        raise ValueError(f"Unknown application stage: {stage!r}")
    if job is None:
        return
    cb = job.get("_emit_stage")
    if callable(cb):
        cb(stage)
    else:
        job["_last_stage"] = stage


def _emit_progress(emit, task_id: int, job_id: int, method: str, **fields) -> None:
    payload = {"at": core.now_iso(), "task_id": task_id, "job_id": job_id, "application_method": method, **fields}
    emit("PROGRESS " + json.dumps(payload), flush=True)


def clear_job_marks(job: dict | None) -> None:
    for key in ("_awaiting_answer", "_awaiting_field", "_awaiting_more", "_apply_progress", "_task_id", "_last_stage", "_emit_stage",
                "_emitted_stage", "_stored_stage", "_stored_tried", "_attempted_at_scan", "_more_time"):
        (job or {}).pop(key, None)


def timeout_outcome(job: dict | None, limit: float, dry: bool, method: str = "") -> dict:
    """Result for a job its time limit interrupted. If the form was waiting for the user's answer in the app and
    nothing had been submitted, the job was never sent: it asks for that answer and stays retryable."""
    waiting = str((job or {}).get("_awaiting_answer") or "")
    field = (job or {}).get("_awaiting_field") or {}
    options, group, multi = [str(o) for o in field.get("options") or []], str(field.get("group") or ""), bool(field.get("multi"))
    choices = [] if multi else options[:60]  # several choices are saved as one text, which no single choice equals
    more = [f for f in (job or {}).get("_awaiting_more") or [] if isinstance(f, dict) and f.get("label")]
    progress = (job or {}).get("_apply_progress") or {}
    last_stage = (job or {}).get("_last_stage")
    clear_job_marks(job)
    if waiting and not dry and not progress.get("submission_attempted"):
        try:
            import form_qa
            import question_meaning as qm
            asked = qm.split_label(waiting)
            own = bool(group) and form_qa.key(asked["section"]) == form_qa.key(group)
            waiting = asked["question"] if own else waiting  # shown with its group, stored as the form asks it
            form_qa.record_unanswered(
                waiting,
                options,
                context=form_qa.place({"label": waiting, "group": group, "options": options})[1] if own else "",
                group=group,
                multi=multi,
                company=str((job or {}).get("company") or ""),
                location=str((job or {}).get("location") or ""),
                job_url=str((job or {}).get("apply_url") or (job or {}).get("url") or ""),
                job_id=(job or {}).get("id") if type((job or {}).get("id")) is int else None,
                job_title=str((job or {}).get("title") or ""),
            )
        except (Exception, JobTimedOut) as exc:
            import logging
            logging.getLogger(__name__).warning("Could not record timed-out form question: %s", type(exc).__name__)
        out = {"status": "unresolved", "reason_code": "answer_pending", "submission_attempted": False,
               "submission_confirmed": False, "missing_fields": [{"label": waiting[:300], "kind": "select" if choices else "text",
                                                              "options": choices, **({"group": group[:300]} if group else {})}],
               "reason": f'The form waited for your answer to "{waiting[:160]}" past the {limit:g} s job limit. '
                         "Answer it in the app, then retry this posting."}
        out["missing_fields"] += more  # the form's other open questions, asked together with this one
        if last_stage:
            out["last_stage"] = last_stage
        return out
    if last_stage in _PRE_FORM_STAGES and not progress.get("submission_attempted"):
        # The posting never opened (or never reached the form), so nothing was sent and a retry is safe.
        who = ("Naukri did not open this posting for the server's browser (it blocks automated browsers). "
               "Open it on your phone and apply yourself, or retry later. "
               if (method or (job or {}).get("application_method")) == "naukri" else
               "The posting did not open in time. ")
        out = {"status": "error", "reason_code": "navigation_stalled", "submission_attempted": False,
               "submission_confirmed": False, "last_stage": last_stage,
               "reason": f"{who}Nothing was sent (stopped at {limit:g} s while opening the page)."}
        return out
    if not dry and progress.get("submission_attempted") is False and last_stage not in (None, "drawer", "confirmation"):
        # The form filler says so before every press that can send, so its "no" is known, not guessed.
        return {"status": "error", "reason_code": "job_timeout", "submission_attempted": False, "submission_confirmed": False,
                "last_stage": last_stage,
                "reason": ("The site asked for a sign-in and the time ran out. " if last_stage == "sign_in" else
                           f"The application did not finish within {limit:g} s and Submit was not pressed. ") + "Nothing was sent."}
    # The page may have been mid-submit. End this job, never retry it automatically.
    out = {"status": "unconfirmed" if not dry else "error", "reason_code": "job_timeout",
           "reason": f"The application did not finish within {limit:g} s"
                     + (f" (last stage: {last_stage})" if last_stage else "")
                     + "; review the posting before retrying."}
    if last_stage:
        out["last_stage"] = last_stage
    if not dry and progress.get("submission_attempted"):
        out["submission_attempted"] = True  # known, so the employer's "thank you" mail can still confirm it
    return out


def broken_off(job: dict | None, exc: BaseException, dry: bool) -> dict:
    """Result for a job an unexpected error ended after the page was opened. Unsent only by the form filler's own word."""
    progress, stage = (job or {}).get("_apply_progress") or {}, (job or {}).get("_last_stage")
    if not dry and progress.get("submission_attempted") is False and stage not in (None, "drawer", "confirmation"):
        return {"status": "error", "reason_code": "browser_action_error", "submission_attempted": False, "submission_confirmed": False,
                "last_stage": stage, "reason": f"Application interrupted ({type(exc).__name__}) before Submit was pressed. Nothing was sent."}
    return {"status": "unconfirmed" if not dry else "error", "reason": f"Application interrupted ({type(exc).__name__}); review before retrying.",
            **({"submission_attempted": True} if _tried(job or {}) and not dry else {})}


_LEFT_BLANK_RX = re.compile(r"^no confirmation after Submit: [^\n]*?\b(?:required|please (?:select|enter|fill|provide|complete))\b", re.I)


def likely_not_sent(result: dict) -> bool:
    """An attempt stored as "pressed Submit, no confirmation" while the page still asked for required fields. Before
    30 Dec 2026 such a refusal was not recognised. It is a hint for the owner (Not sent, then Retry), never proof:
    nothing is retried because of it."""
    return bool(isinstance(result, dict) and result.get("status") == "unconfirmed" and result.get("submission_attempted") is True
                and not result.get("maybe_sent")  # a request went out, or the form was gone afterwards
                and not result.get("submission_confirmed") and not result.get("security_code") and result.get("reason_code") in (None, "", "submission_unconfirmed")
                and _LEFT_BLANK_RX.search(str(result.get("reason") or "")))


OWNER_WAIT_BUDGET_SEC = 600  # per PROCESS: owner time that does not count against job limits (B50). autopilot runs
# career_apply.py with a 25 min timeout and launcher.py ends runs at 2700 s, so the pause must stay well below both.
OWNER_WAIT_FIRED_GRACE_SEC = 30.0  # re-arm after the clock fired inside a wait, so job_deadline's cancel wins
_OWNER_WAIT_USED = 0.0  # seconds of OWNER_WAIT_BUDGET_SEC this process has used
_DEADLINES: list[dict] = []  # active job_deadline clocks on the main thread, innermost last


@contextmanager
def job_deadline(seconds: float):
    """Interrupt the current job after `seconds`. SIGALRM on POSIX (the server);
    elsewhere a timer interrupts the main thread at its next Python step.
    owner_wait() stops this clock while the owner answers in the app (B50), up to OWNER_WAIT_BUDGET_SEC."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    if hasattr(signal, "setitimer"):
        def expire(signum, frame):
            raise JobTimedOut()
        previous = signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, seconds)
        clock = {"stop": lambda: signal.setitimer(signal.ITIMER_REAL, 0)[0],
                 "left": lambda: signal.getitimer(signal.ITIMER_REAL)[0],
                 "arm": lambda left: signal.setitimer(signal.ITIMER_REAL, max(left, 0.001))}
        _DEADLINES.append(clock)
        try:
            yield
        finally:
            _DEADLINES.remove(clock)
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        return
    import _thread
    fired = threading.Event()
    clock = {"ends": time.monotonic() + seconds, "timer": None}

    def arm(left):
        clock["ends"] = time.monotonic() + left
        clock["timer"] = threading.Timer(max(left, 0.001), lambda: (fired.set(), _thread.interrupt_main()))
        clock["timer"].daemon = True
        clock["timer"].start()

    def stop():
        clock["timer"].cancel()
        return clock["ends"] - time.monotonic()

    clock["stop"], clock["arm"] = stop, arm
    clock["left"] = lambda: clock["ends"] - time.monotonic()
    arm(seconds)
    _DEADLINES.append(clock)
    try:
        yield
    except KeyboardInterrupt:
        if fired.is_set():
            raise JobTimedOut() from None
        raise
    finally:
        _DEADLINES.remove(clock)
        clock["timer"].cancel()


def job_time_left() -> float | None:
    """Seconds on this job's own clock, which runs on while the bot works or waits for a model; None = no limit."""
    clock = _DEADLINES[-1] if _DEADLINES and threading.current_thread() is threading.main_thread() else None
    return None if clock is None else max(0.0, clock["left"]())


def _give_time(seconds: float) -> None:
    """The posting is open: the job's clock goes on with the rest of its full limit."""
    clock = _DEADLINES[-1] if _DEADLINES and threading.current_thread() is threading.main_thread() else None
    if clock is not None:
        clock["arm"](clock["stop"]() + seconds)


def owner_time_left() -> float | None:
    """Seconds this job can still wait for the owner (the pause budget plus the rest of its own clock); None = no limit.
    A question is never shown with more time than this: on 30 Dec 2026 one that promised 15 minutes was closed after 24 s."""
    clock = _DEADLINES[-1] if _DEADLINES and threading.current_thread() is threading.main_thread() else None
    if clock is None:
        return None
    if clock.get("paused"):
        return max(0.0, clock["left"]())
    return max(0.0, float(OWNER_WAIT_BUDGET_SEC) - _OWNER_WAIT_USED) + max(0.0, clock["left"]())


def _tried(job: dict) -> bool:
    """Something may have been sent in this attempt (the form filler's own flag)."""
    return (job.get("_apply_progress") or {}).get("submission_attempted") is True


def _store_stage(job: dict, stage: str, waiting: dict | None = None, *, must: bool = False, unless=None) -> None:
    """Keep the attempt's stage in the database, for whoever finds this task after a crash. must: the page may be acted
    on after this, so without the record nothing may happen. unless(db) -> the outcome that forbids this step: read in
    the same transaction."""
    task_id = job.get("_task_id")
    if type(task_id) is not int:
        return
    try:
        stop = durable.set_stage(task_id, stage, attempted=_tried(job), waiting=waiting, unless=unless)
        if stop:
            raise JobStopped(stop)
        job["_stored_stage"], job["_stored_tried"] = stage, _tried(job)
    except Exception as exc:  # noqa: BLE001
        print(f"stage of task {task_id} not stored: {type(exc).__name__}", flush=True)
        if must:
            raise JobStopped({"status": "error", "reason_code": "not_recorded", "not_attempted": True,
                              "reason": "The app could not save its progress, so it did not continue. Nothing was sent."}) from None


@contextmanager
def owner_wait():
    """The job clock stands still (_owner_clock), and the database says that the form only waits: a run that ends here
    sent nothing and asks the same question again. A sign-in or human check counts only while the bot has put nothing on
    the page: the owner has the page himself then, and an empty form is nothing he could send."""
    job = getattr(_RUNNING, "job", None) or {}
    asked = {k: job[k] for k in ("_awaiting_answer", "_awaiting_field", "_awaiting_more") if job.get(k)}
    progress = job.get("_apply_progress")
    before = job.get("_stored_stage")
    untouched = (isinstance(progress, dict) and not progress.get("filled") and not progress.get("steps")
                 # On a job board's own form the account's data is already there, so the owner could send it himself.
                 and before in (*_PRE_FORM_STAGES, "apply_click", "sign_in", *(["form_scan", "filling"] if progress.get("application_method", "career") == "career" else [])))
    noted = (bool(asked.get("_awaiting_answer")) or untouched) and not _tried(job)
    after = "form_scan" if asked.get("_awaiting_answer") else before
    if noted:
        _store_stage(job, "waiting", asked)
    try:
        with _owner_clock():
            yield
    except Exception:  # the form goes on without this answer; a stop of the whole job is no Exception
        if noted and job.get("_stored_stage") == "waiting":
            _store_stage(job, after, must=True)
        raise
    if noted and job.get("_stored_stage") == "waiting":
        _store_stage(job, after, must=True)


@contextmanager
def _owner_clock():
    """B50 (TCS on Naukri, 26 Dec 2026): the 150 s job limit counted the owner's human check and answers, and cut off
    his last answer. While the bot waits for the owner the job clock stands still; the wait has its own bound (the
    attention request expires) and OWNER_WAIT_BUDGET_SEC in all for this process: once it is used up the job clock runs
    during waits too (the old behaviour), so an owner who never answers ends the job (answer_pending) and the run
    finishes before autopilot's run timeout. The bot's own work keeps the full limit."""
    global _OWNER_WAIT_USED
    clock = _DEADLINES[-1] if _DEADLINES and threading.current_thread() is threading.main_thread() else None
    budget = max(0.0, float(OWNER_WAIT_BUDGET_SEC) - _OWNER_WAIT_USED)
    if clock is None or clock.get("paused") or budget <= 0:
        yield
        return
    left = clock["stop"]()
    clock["arm"](budget + left)  # the first `budget` seconds of this wait are free; then the job clock runs again
    clock["paused"] = True
    started = time.monotonic()
    try:
        yield
    finally:
        remaining = clock["stop"]()
        clock["paused"] = False
        waited = time.monotonic() - started
        _OWNER_WAIT_USED += min(waited, budget)
        rearm = left if waited <= budget else remaining
        # The clock may already have fired inside this wait (remaining <= 0): its JobTimedOut is unwinding now. A
        # 1 ms re-arm would raise a second one into the cleanup, so give a long grace; job_deadline cancels it.
        clock["arm"](rearm if rearm > 0 else OWNER_WAIT_FIRED_GRACE_SEC)


HOLD_DAYS = 7
RESUME_HOLD_MINUTES = 30
EXTERNAL_ROUTES = ("external_route", "company_site_manual", "route_unverified", "external_route_unresolved",
                   "unverified_redirect")
_HOLD_PREFIX = "apply_hold:"
_PROFILE_HOLD_SECTIONS = ("applicant", "compensation", "experience", "screening", "search", "safety")


def _retry_key(method, target, dry):
    return "apply_cooldown:" + hashlib.sha256(f"{method}:{canonical_posting_url(target)}:{int(dry)}".encode()).hexdigest()


def _hold_key(method: str, target: str, dry: bool) -> str:
    return _HOLD_PREFIX + hashlib.sha256(f"{method}:{canonical_posting_url(target)}:{int(dry)}".encode()).hexdigest()


def _profile_fingerprint(profile: dict | None) -> str:
    if not isinstance(profile, dict):
        return ""
    relevant = {section: profile.get(section) for section in _PROFILE_HOLD_SECTIONS}
    if profile.get("answer_rules"):  # his decisions change answers too; a profile without them keeps its old fingerprint
        relevant["answer_rules"] = profile["answer_rules"]
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, default=str).encode()).hexdigest()


def _qa_fingerprint(company: str = "", db=None, location: str = "") -> str:
    import form_qa
    from screening_answers import number, skill_question
    company_scope = form_qa.key(company)
    loc_key = form_qa.location_country_key(location)
    loc_scope = f"{company_scope}@{loc_key}" if company_scope and loc_key else ""
    ans = {}
    own_conn = db is None
    conn = core.db() if own_conn else db
    try:
        has_table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_qa'").fetchone()
        if has_table:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(form_qa)")}
            if "scope" in cols:
                scopes = [s for s in (company_scope, loc_scope) if s]
                if scopes:
                    ph = ",".join("?" for _ in scopes)
                    rows = list(conn.execute(
                        "SELECT question,answer,scope FROM form_qa WHERE answer IS NOT NULL AND answer<>'' "
                        f"AND (scope='' OR scope IN ({ph})) ORDER BY scope",
                        scopes,
                    ))
                else:
                    rows = list(conn.execute(
                        "SELECT question,answer,scope FROM form_qa WHERE answer IS NOT NULL AND answer<>'' AND scope=''"
                    ))
                rank = {"": 0, company_scope: 1, loc_scope: 2}
                rows.sort(key=lambda r: rank.get(r["scope"] or "", 0))
                ans = {
                    form_qa.answer_key(r["question"]): r["answer"]
                    for r in rows
                    if not (r["scope"] and "@" not in r["scope"] and form_qa.is_location_dependent(r["question"]))
                    and (not skill_question(r["question"]) or number(r["answer"], 50) is not None)
                }
            else:
                rows = conn.execute("SELECT question,answer FROM form_qa WHERE answer IS NOT NULL AND answer<>''")
                ans = {
                    form_qa.answer_key(r["question"]): r["answer"]
                    for r in rows
                    if not skill_question(r["question"]) or number(r["answer"], 50) is not None
                }
    finally:
        if own_conn:
            conn.close()
    return hashlib.sha256(json.dumps(ans, sort_keys=True, default=str).encode()).hexdigest()


def _utc_time(value) -> datetime:
    stamp = datetime.fromisoformat(value)
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _active_hold(db, method: str, target: str, dry: bool, *, profile: dict | None = None, job: dict | None = None,
                 resume_only: bool = False) -> dict | None:
    row = db.execute("SELECT value FROM kv WHERE key=?", (_hold_key(method, target, dry),)).fetchone()
    if not row:
        return None
    try:
        hold = json.loads(row[0])
    except (ValueError, TypeError):
        return None
    if not isinstance(hold, dict):
        return None
    if method == "linkedin" and hold.get("reason_code") == "resume_not_selected":
        # Legacy Q&A holds could last a week or forever after a repeat failure.
        try:
            until = _utc_time(hold["held_at"]) + timedelta(minutes=RESUME_HOLD_MINUTES)
        except (KeyError, TypeError, ValueError):
            return None
        return {**hold, "until": until.isoformat()} if until > datetime.now(timezone.utc) else None
    if resume_only:
        return None
    if profile is None:
        try:
            profile = core.load_profile()
        except Exception:  # noqa: BLE001
            profile = None
    company = (job or {}).get("company") or hold.get("company") or ""
    if profile is not None and hold.get("profile_fp") and _profile_fingerprint(profile) != hold["profile_fp"]:
        return None
    # The same location as when the hold was written: without it an employer's country answers looked like a change
    # and released the hold at once.
    location = hold["location"] if "location" in hold else (job or {}).get("location") or ""
    if hold.get("qa_fp") and _qa_fingerprint(company, db=db, location=location) != hold["qa_fp"]:
        return None
    try:
        until = _utc_time(hold["until"])
    except (ValueError, TypeError, KeyError):
        until = None
    # Only a question that waits for the owner may hold a job without an end; a technical stop has nothing to answer.
    if until is not None and datetime.now(timezone.utc) >= until and not (hold.get("max_hold_retried") and needs_owner_answer(hold)):
        return None
    return hold


def release_qa_holds(company: str = "", scope: str = "") -> int:
    """Release Q&A-related apply holds when the user updates a global or matching-company answer."""
    import form_qa
    base_scope, _, scope_loc = (scope or "").partition("@")
    if scope_loc == "__unknown_location__":
        return 0  # unknown-location answers cannot safely release any country's hold
    comp_key = form_qa.key(company or base_scope)
    deleted = 0
    with core.db() as db:
        rows = db.execute("SELECT key, value FROM kv WHERE key LIKE 'apply_hold:%'").fetchall()
        for r in rows:
            try:
                hold = json.loads(r["value"] or "{}")
            except (ValueError, TypeError):
                continue
            if not isinstance(hold, dict):
                continue
            rc = str(hold.get("reason_code") or "")
            if rc and rc not in ("ats_unanswered", "input_required", "naukri_question", "answer_pending"):
                continue
            hold_comp = form_qa.key(hold.get("company") or "")
            if not comp_key or not scope or hold_comp == comp_key:
                if scope_loc:
                    if hold.get("job_id") is None:
                        continue  # fail closed when hold has no verifiable job/location
                    job = db.execute("SELECT location FROM jobs WHERE id=?", (hold["job_id"],)).fetchone()
                    if not job or form_qa.location_country_key(job["location"] or "") != scope_loc:
                        continue  # the answer is for this country only
                db.execute("DELETE FROM kv WHERE key=?", (r["key"],))
                deleted += 1
    return deleted


def hold_reason(db, method: str, target: str, dry: bool, *, profile: dict | None = None, job: dict | None = None) -> str:
    hold = _active_hold(db, method, target, dry, profile=profile, job=job)
    if not hold:
        return ""
    if method == "linkedin" and hold.get("reason_code") == "resume_not_selected":
        return _cooldown_info("resume_not_selected", _utc_time(hold["until"]))["reason"]
    detail = hold.get("reason") or hold.get("status") or "unanswered required questions"
    if hold.get("reason_code") and hold.get("until") and not needs_owner_answer(hold):
        return f"Paused after a technical stop ({detail}); it is tried again after {str(hold['until'])[:10]}."
    return f"Held for missing information ({detail}); update profile or answer the question to retry."


def _cooldown_info(status: str, until: datetime) -> dict:
    when = until.strftime("%Y-%m-%d %H:%M UTC")
    if status == "resume_not_selected":
        reason = (f"LinkedIn could not confirm your resume. Easy Apply pauses for {RESUME_HOLD_MINUTES} minutes. "
                  f"Retry after {when}.")
    elif status == "no_form":
        reason = ("Paused on 24-hour cooldown because no verified application form was found on the last attempt. "
                  f"Retry after {when}.")
    else:
        reason = f"Application route on cooldown ({status}); retry after {until.isoformat()}."
    return {"status": status, "until": until.isoformat(), "reason": reason}


def _employer_retry(method, result, job=None):
    """An absent form or pre-submit technical failure is not an employer access restriction."""
    if result.get("status") not in ("no_form", "error") or result.get("submission_attempted") is True:
        return False
    code = result.get("reason_code")
    if code in ("access_denied", "rate_limited", "human_verification", "restricted", "login", "login_required", "captcha"):
        return False
    return method == "career" or (method == "linkedin" and (
        (job or {}).get("apply_type") == "external" or code in EXTERNAL_ROUTES))


def active_retry_cooldown(db, method: str, target: str, dry: bool = False, *, job=None) -> dict | None:
    """Share the current route, canonical URL and legacy fallback across Review, enqueue and execution."""
    now = datetime.now(timezone.utc)
    last = db.execute("SELECT result, updated_at FROM application_tasks WHERE target_url=? AND method=? AND dry_run=? "
                      "AND state IN ('previewed','requires_input','human_check','login_required','needs_review','failed','closed','retryable') "
                      "ORDER BY id DESC LIMIT 1", (canonical_posting_url(target), method, int(dry))).fetchone()
    result = _parse_task_result(last["result"]) if last else {}
    row = db.execute("SELECT value FROM kv WHERE key=?", (_retry_key(method, target, dry),)).fetchone()
    if row:
        try:
            data = json.loads(row[0])
            until = _utc_time(data["until"])
            # Earlier cooldowns only stored a status. The recorded result distinguishes a redirect
            # from a missing native form, even if the discovery card did not mark it external.
            if not data.get("reason_code") and result.get("status") == data["status"]:
                data = {**data, "reason_code": result.get("reason_code")}
            if until > now and not _employer_retry(method, data, job):
                return _cooldown_info(data["status"], until)
        except (ValueError, TypeError, KeyError):
            pass
    if method == "linkedin" and not dry:
        hold = _active_hold(db, method, target, dry, job=job, resume_only=True)
        if hold:
            return _cooldown_info("resume_not_selected", _utc_time(hold["until"]))
    # Older selected attempts predate route cooldown records.
    if last:
        hours = cooldown_hours(result, dry, method=method, job=job)
        if hours:
            try:
                until = _utc_time(last["updated_at"]) + timedelta(hours=hours)
                if until > now:
                    return _cooldown_info(result["status"], until)
            except (ValueError, TypeError, KeyError):
                pass
    return None


def retry_reason(db, method, target, dry, *, profile: dict | None = None, job: dict | None = None,
                 fresh_preview: bool = False, owner_retry: bool = False):
    # Explicit owner retries lift route cooldowns (except closed postings and LinkedIn resume pause) and
    # missing-info holds; duplicate submission guards in _submission_guard always stay enforced.
    cool = active_retry_cooldown(db, method, target, dry, job=job)
    if cool:
        skip_cool = (
            (fresh_preview and dry and cool["status"] in PREVIEW_COOLDOWN_STATUSES)
            or (owner_retry and cool["status"] not in ("closed", "resume_not_selected"))
        )
        if not skip_cool:
            return cool["reason"]
    if owner_retry:
        hold = _active_hold(db, method, target, dry, profile=profile, job=job)
        if hold and not (method == "linkedin" and hold.get("reason_code") == "resume_not_selected"):
            return ""
    return hold_reason(db, method, target, dry, profile=profile, job=job)


PREVIEW_COOLDOWN_STATUSES = ("captcha", "login", "restricted", "no_form", "unresolved", "requires_input",
                             "dry_filled", "preview_ready", "error")


def cooldown_hours(result, dry, *, method="", job=None):
    if _employer_retry(method, result, job):
        return 0
    status = result.get("status")
    if status == "closed":
        return 24 * 7
    if status == "manual" and result.get("reason_code") == "apply_yourself":
        return 24 * 7  # X-01: listed once for the owner; the next runs fill the slots with other Naukri jobs
    if result.get("reason_code") == durable.INTERRUPTED:  # the run died, not this form; one that keeps killing runs rests
        return 24 if (result.get("interrupted") or 1) >= durable.INTERRUPT_LIMIT else 0
    if status == "error" and result.get("submission_attempted") is False:
        return 1
    if dry and status in PREVIEW_COOLDOWN_STATUSES:
        return 24
    if status == "no_form" and result.get("submission_attempted") is False:
        return 24
    return 0


def needs_owner_answer(result: dict) -> bool:
    """A stopped task the owner must answer a question for ("Answer needed" push). Not-sent stops have none (B45)."""
    code = result.get("reason_code")
    return bool(code in ("ats_unanswered", "input_required", "naukri_question", "answer_pending")
                or result.get("missing_questions")
                or (result.get("status") == "unresolved"
                    and code not in ("step_stuck", "resume_not_selected", "mail_challenge_busy") + core.NOT_SENT_CODES))


def remember_route(method, target, dry, result, *, profile: dict | None = None, company: str = "", job_id: int | None = None):
    hours = cooldown_hours(result, dry, method=method)
    if hours:
        core.kv_set(_retry_key(method, target, dry),
                    {"status": result["status"], "reason_code": result.get("reason_code"),
                     "until": (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()})
    status = result.get("status")
    hkey = _hold_key(method, target, dry)
    if status in ("applied", "already_applied", "closed"):
        with core.db() as db:
            db.execute("DELETE FROM kv WHERE key=?", (hkey,))
        return
    if result.get("reason_code") in core.NOT_SENT_CODES:
        return  # B45: nothing to answer, nothing sent: the owner's Retry must not wait out a 7-day Q&A hold
    if not dry and status in ("unresolved", "requires_input") and result.get("submission_attempted") is not True:
        if profile is None:
            try:
                profile = core.load_profile()
            except Exception:  # noqa: BLE001
                profile = {}
        canon = canonical_posting_url(target)
        title = ""
        location = ""
        with core.db() as db:
            row = db.execute("SELECT id,company,title,location FROM jobs WHERE url=? OR apply_url=? LIMIT 1", (canon, canon)).fetchone()
            if row:
                job_id = row["id"] if job_id is None else job_id
                company = company or row["company"] or ""
                title = row["title"] or ""
                location = row["location"] or ""
        profile_fp = _profile_fingerprint(profile)
        qa_fp = _qa_fingerprint(company, location=location)
        now = datetime.now(timezone.utc)
        prev = core.kv_get(hkey)
        max_hold_retried = False
        resume = method == "linkedin" and result.get("reason_code") == "resume_not_selected"
        if (not resume and isinstance(prev, dict) and prev.get("reason_code") != "resume_not_selected"
                and prev.get("profile_fp") == profile_fp and prev.get("qa_fp") == qa_fp):
            if prev.get("max_hold_retried"):
                max_hold_retried = True
            else:
                try:
                    prev_until = datetime.fromisoformat(prev["until"])
                    prev_held = datetime.fromisoformat(prev["held_at"])
                    if now >= prev_until and (now - prev_held).total_seconds() > 60:
                        max_hold_retried = True
                except (ValueError, TypeError, KeyError):
                    pass
        hold_delta = timedelta(minutes=RESUME_HOLD_MINUTES) if resume else timedelta(days=HOLD_DAYS)
        core.kv_set(hkey, {
            "status": status,
            "reason": str(result.get("reason") or "Stopped on unanswered required questions.")[:300],
            "reason_code": str(result.get("reason_code") or ""),
            "method": method,
            "target_url": canon,
            "dry_run": bool(dry),
            "job_id": job_id,
            "title": title,
            "company": company,
            "location": location,
            "held_at": now.isoformat(),
            "until": (now + hold_delta).isoformat(),
            "profile_fp": profile_fp,
            "qa_fp": qa_fp,
            "max_hold_retried": max_hold_retried,
        })


# Stops that only wait for answers. Everything else (a refused site, a missing upload, a stuck step) is not one.
_ANSWER_STOP_CODES = ("ats_unanswered", "input_required", "answer_pending", "submit_disabled")
ANSWERS_COMPLETE = "Your saved answers now cover every question this form asked."
ANSWERS_READY = "answers_ready"  # reason_code of a stopped task that was reopened because its answers now exist
_SWEEP_KEY = "answers_ready_sweep"
_SWEEP_SEC = 120.0  # one sweep works at most this long; the next one goes on where it stopped
# List statuses of a job whose application is still wanted. 'queued' alone = its email waits for the send window.
STILL_WANTED = ("scored", "no_contact", "new", "queued")
_SWEEP_MODEL_CALLS = 12  # Master Profile questions put to the model per run; the rest follow in the next run


class _ModelLater(Exception):
    """The model could not be asked now (limit reached or no reply): the question is still open, not refused."""


def _master_fp(profile: dict | None) -> str:
    text = str(((profile or {}).get("applicant") or {}).get("master_prompt") or "").strip()
    return hashlib.sha256(text.encode()).hexdigest() if text else ""


def _master_ask(job: dict, profile: dict, budget: dict):
    """decide()'s ask(): what the Master Profile Prompt answers now, by the same rules and gates as the form filler."""
    import llm
    import master_profile_qa
    cfg = dict(llm.cfg(profile))
    if not llm.available(cfg)[0]:
        return None
    cfg["timeout_sec"] = min(22, int(cfg.get("timeout_sec") or 22))

    def ask(question, options, kind):
        if kind not in ("text", "textarea", "radio", "select"):
            return None
        if budget["left"] <= 0:
            raise _ModelLater
        budget["left"] -= 1
        reply = master_profile_qa.answer_questions(
            [{"id": "q", "question": question, "kind": kind, "options": options,
              "max_chars": None if options else 900 if kind == "textarea" else 200}],
            profile=profile, job=job, cfg=cfg)[0]
        if reply.get("status") == "answered":
            return reply.get("answer") or None
        if reply.get("missing_reason") == "AI request failed.":
            budget["left"] = 0
            raise _ModelLater
        return None
    return ask


def _stopped_fields(result: dict, saved: dict | None = None) -> list[dict]:
    """The questions a stopped task waited for; [] when they are not known exactly."""
    fields = result.get("missing_fields")
    if isinstance(fields, list):
        return [f for f in fields if isinstance(f, dict) and str(f.get("label") or "").strip()]
    # Tasks stopped before missing_fields existed kept the ATS labels or the one question they waited for.
    labels = [str(q) for q in result.get("missing_questions") or [] if str(q).strip()]
    if not labels and result.get("reason_code") == "answer_pending":
        found = re.search(r'waited for your answer to "(.+)" past the ', str(result.get("reason") or ""))
        labels = [found[1]] if found and len(found[1]) < 160 else []
    options = saved or {}
    return [{"label": label, "options": options.get(label) or [], "kind": "select" if options.get(label) else "text"}
            for label in labels]


def _answers_signature(job: dict, result: dict, profile: dict, saved_options: dict | None = None, ask=None) -> str:
    """Fingerprint of the answers that now cover every question this task stopped on, or "" while one is missing.
    The form filler's own rules decide: sensitive questions still need the owner's explicit answer. No model without ask."""
    import career_apply
    import form_qa
    fields = _stopped_fields(result, saved_options)
    if not fields:
        return ""
    facts = career_apply.facts(profile, "")
    aliases = form_qa.greenhouse_company_aliases(job, http=lambda *a, **k: None)
    where = {"company": job.get("company") or "", "aliases": aliases, "location": job.get("location") or ""}
    facts["qa"] = form_qa.answers(**where)
    facts["qa_context"] = form_qa.answer_contexts(**where)
    out = []
    for f in fields:
        if mark := form_qa.given_once(f["label"], where["company"], where["location"], job.get("url") or ""):
            out.append([f["label"], "once", mark])  # a government id he typed for this form: only a mark, never the number
            continue
        options = [{"text": str(o), "value": str(o)} for o in f.get("options") or []]
        desc = {"kind": f.get("kind") or ("select" if options else "text"), "label": f["label"], "group": f.get("group") or "",
                "name": "", "required": True, "options": options}
        action, value, note = career_apply.decide(desc, facts, job, ask)
        if action in ("unresolved", "skip"):
            return ""
        if note == "notice period":  # today plus the notice period: another date every day, still the same answer
            value = f"notice {facts.get('notice_days')}"
        elif note == "llm":  # the wording differs each time; what counts is the Master Profile it comes from
            value = f"master {_master_fp(profile)}"
        out.append([f["label"], action, str(value)])
    return hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()


def stamp_answers(job: dict | None, result: dict, dry: bool, profile: dict | None = None) -> None:
    """Record which answers a stopped task already had, so only a later change in them can reopen it."""
    if dry or not job or result.get("submission_attempted") is not False or result.get("status") not in ("unresolved", "requires_input"):
        return
    if result.get("reason_code") == "answer_pending":
        return  # the form timed out while waiting; an answer saved in that moment was never used by it
    try:
        if read_at := str(result.get("answers_read_at") or ""):
            import form_qa
            with form_qa._db() as c:
                if c.execute("SELECT 1 FROM form_qa WHERE answer<>'' AND answered_at>=? LIMIT 1", (read_at,)).fetchone():
                    return  # answered while this attempt was ending: it never used that answer
        result["answers_sig"] = _answers_signature(job, result, profile if profile is not None else core.load_profile())
    except Exception as exc:  # noqa: BLE001 - without the stamp the task may be reopened once too often, never sent twice
        print(f"answers stamp skipped: {type(exc).__name__}", flush=True)


def requeue_answered_jobs(profile: dict | None = None) -> list[int]:
    """Reopen jobs that stopped only for answers which now all exist: requires_input -> retryable, holds removed.
    The next normal run retries them within its own caps and guards. Once per change in a job's answers: the retry's
    own stop records the answers it had (answers_sig). Never when anything may have been submitted."""
    profile = core.load_profile() if profile is None else profile
    with core.db() as db:
        rows = [dict(r) for r in db.execute(
            "SELECT t.id AS task_id,t.method,t.target_url,t.result,t.updated_at,j.* FROM application_tasks t "
            "JOIN jobs j ON j.id=t.job_id WHERE t.state='requires_input' AND t.dry_run=0 "
            f"AND j.status IN {STILL_WANTED} "
            "AND t.id=(SELECT MAX(id) FROM application_tasks WHERE job_id=t.job_id AND state<>'cancelled') "
            "ORDER BY t.id DESC")]
        saved_options, answered = {}, []
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_qa'").fetchone():
            for q in db.execute("SELECT question,options,answer,scope FROM form_qa"):
                try:
                    saved_options[q["question"]] = json.loads(q["options"] or "[]")
                except (ValueError, TypeError):
                    pass
                answered.append([q["question"], q["scope"], q["answer"] or ""])
    # Nothing to decide again until a fact, an answer or the set of stopped tasks changes.
    sweep = hashlib.sha256(json.dumps([_profile_fingerprint(profile), sorted(answered), [r["task_id"] for r in rows]],
                                      default=str).encode()).hexdigest()
    if not rows or core.kv_get(_SWEEP_KEY) == sweep:
        return []
    reopened, later = [], False
    master, budget = _master_fp(profile), {"left": _SWEEP_MODEL_CALLS}
    ends, resume = time.monotonic() + _SWEEP_SEC, int(core.kv_get(_SWEEP_KEY + "_at", 0) or 0)
    rows.sort(key=lambda r: r["task_id"] > resume if resume else False)  # first the ones the last sweep did not reach
    for row in rows:
        if time.monotonic() > ends:
            core.kv_set(_SWEEP_KEY + "_at", row["task_id"])
            later = True
            break
        result = _parse_task_result(row["result"])
        # The career lane (career_apply.run_batch) keeps an answer stop without a code; its missing_fields identify it.
        code = result.get("reason_code") or ("input_required" if result.get("missing_fields") else "")
        if (code not in _ANSWER_STOP_CODES or result.get("submission_attempted") is not False
                or result.get("submission_confirmed") is True or result.get("status") not in ("unresolved", "requires_input")):
            continue
        job = {k: v for k, v in row.items() if k not in ("task_id", "method", "target_url", "result")}
        try:
            signature = _answers_signature(job, result, profile, saved_options)
            asked = False
            if not signature and master and result.get("master_fp") != master:
                ask = _master_ask(job, profile, budget)
                asked = ask is not None
                signature = _answers_signature(job, result, profile, saved_options, ask) if asked else ""
        except _ModelLater:
            later = True
            continue
        except Exception as exc:  # noqa: BLE001 - one unreadable question must not hold back the other jobs
            print(f"answered-job check skipped job {row['id']}: {type(exc).__name__}", flush=True)
            later = True  # not looked at: the sweep is not finished
            continue
        with core.db() as db:
            used = {past.get(k) for r in db.execute("SELECT result FROM application_tasks WHERE job_id=? AND dry_run=0", (row["id"],))
                    if (past := _parse_task_result(r["result"])) for k in ("answers_sig", "reopened_sig")}
            if not signature or signature in used:  # an attempt already had these answers, however it ended
                if asked:  # this Master Profile brings nothing new here: the model is asked again only after it changes
                    db.execute("UPDATE application_tasks SET result=? WHERE id=? AND state='requires_input' AND result=?",
                               (json.dumps({**result, "master_fp": master}), row["task_id"], row["result"]))
                continue
        new = {k: v for k, v in result.items() if k not in ("missing_questions",)}
        new.update(reason_code=ANSWERS_READY, stopped_code=result.get("reason_code"), state="retryable",
                   reopened_sig=signature)
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if _submission_guard(db, job, row["target_url"]):
                continue
            new["attempts_before"] = db.execute("SELECT COUNT(*) FROM form_attempts WHERE dry=0 AND job_id=?", (row["id"],)).fetchone()[0]
            targets = {row["target_url"], row["url"] or "", row["apply_url"] or ""} - {""}
            new["reason"] = ANSWERS_COMPLETE
            changed = db.execute("UPDATE application_tasks SET state='retryable',result=?,updated_at=? "
                                 "WHERE id=? AND state='requires_input' AND result=?",
                                 (json.dumps(new), core.now_iso(), row["task_id"], row["result"])).rowcount
            if not changed:
                continue
            db.executemany("DELETE FROM kv WHERE key=?", [(_hold_key(row["method"], t, False),) for t in targets])
            # Said after the holds are gone, by the same checks as the next run makes.
            again = retry_outlook(db, job, task_id=row["task_id"], profile=profile)
            db.execute("UPDATE application_tasks SET result=? WHERE id=?",
                       (json.dumps({**new, "reason": f"{ANSWERS_COMPLETE} {again['text']}"}), row["task_id"]))
        reopened.append(row["id"])
    if not later:
        core.kv_set(_SWEEP_KEY, sweep)
        core.kv_set(_SWEEP_KEY + "_at", 0)
    return reopened


def answers_reopened(db, job_id: int | None = None) -> dict[int, int]:
    """{job id: how many live attempts it had when new answers last reopened it}. Those lacked the answers, so they do
    not count against the job's attempt limit or its pause between attempts; later ones do."""
    out = {}
    for row in db.execute("SELECT job_id,result FROM application_tasks WHERE dry_run=0 AND (? IS NULL OR job_id=?) "
                          "AND result LIKE '%\"attempts_before\"%' ORDER BY id", (job_id, job_id)):
        result = _parse_task_result(row["result"])
        if result.get("reason_code") == ANSWERS_READY and isinstance(result.get("attempts_before"), int):
            out[row["job_id"]] = result["attempts_before"]
    return out


def sync_closed_jobs() -> int:
    """Queue upkeep before a live run plans its retries: archive jobs whose latest application attempt is closed (never
    touches applied/emailed/unconfirmed) and reopen the ones that only waited for answers that now exist."""
    try:
        requeue_answered_jobs()
    except Exception as exc:  # noqa: BLE001 - upkeep must not stop the run; the jobs stay held
        print(f"answered-job check skipped: {type(exc).__name__}: {str(exc)[:120]}", flush=True)
    now = core.now_iso()
    with core.db() as db:
        cur = db.execute(
            "UPDATE jobs SET status='closed', updated_at=? "
            "WHERE status IN ('new','scored','no_contact','error') "
            "AND id IN ("
            "  SELECT t.job_id FROM application_tasks t "
            "  WHERE t.id IN (SELECT MAX(id) FROM application_tasks GROUP BY job_id) "
            "  AND t.state='closed' AND t.dry_run=0"
            ")",
            (now,),
        )
        return cur.rowcount or 0


def held_jobs(*, profile: dict | None = None, dry: bool | None = None) -> list[dict]:
    out = []
    with core.db() as db:
        rows = db.execute("SELECT key,value FROM kv WHERE key LIKE ?", (_HOLD_PREFIX + "%",)).fetchall()
        for row in rows:
            try:
                hold = json.loads(row["value"])
            except (ValueError, TypeError):
                continue
            if not isinstance(hold, dict):
                continue
            if dry is not None and bool(hold.get("dry_run")) != bool(dry):
                continue
            method = hold.get("method") or ""
            target = hold.get("target_url") or ""
            if not method or not target:
                continue
            active = _active_hold(db, method, target, bool(hold.get("dry_run")), profile=profile)
            if not active:
                continue
            out.append({
                "job_id": active.get("job_id"),
                "title": active.get("title") or "",
                "company": active.get("company") or "",
                "platform": method,
                "target_url": target,
                "reason": active.get("reason") or "",
                "held_at": active.get("held_at") or "",
                "until": active.get("until") or "",
            })
    return out


def job_ineligible_reason(db, job: dict, chosen: dict, config: dict, dry: bool, *, profile: dict | None = None,
                          fresh_preview: bool = False, allow_phone: bool = False, owner_retry: bool = False,
                          near: _Near | None = None, task_id: int = 0) -> tuple[str, dict]:
    import autopilot
    active = active_task(db, job, chosen["target_url"], near=near, task_id=task_id)
    if active:
        return "An application run is already active for this job.", {"active_run_id": active["run_id"]}
    copy = None if dry else _active_vacancy_copy(db, job, near=near, task_id=task_id)
    if copy:
        return (f"Another copy of this vacancy (job {copy['id']}) already has an application run in progress.",
                {"active_run_id": copy["run_id"], "blocking_job_id": copy["id"], "blocking_task_id": copy["task_id"]})
    guarded = _submission_guard(db, job, chosen["target_url"], near=near, task_id=task_id)
    if guarded:
        extra = {"application_method": chosen["application_method"],
                 **{key: guarded[key] for key in ("blocking_job_id", "blocking_task_id", "reason_code") if key in guarded}}
        return guarded["reason"], extra
    if not job.get("title"):
        return "The posting title is missing; verify the job before applying.", {"application_method": chosen["application_method"]}
    if profile and (mismatch := autopilot.location_mismatch(profile, job)):
        return mismatch, {"application_method": chosen["application_method"], "reason_code": "location_mismatch"}
    if any(str(x).lower() in str(job.get("company") or "").lower() for x in config.get("company_blocklist") or []):
        return "This company is excluded by your preferences.", {"application_method": chosen["application_method"]}
    employer_only = (chosen["application_method"] == "naukri" and config.get("career_apply", True)
                     and naukri_routes.advertised_ats(job))
    method = chosen["application_method"]
    pause = autopilot.platform_blocked(method) if method in ("linkedin", "naukri") else ""
    phone_only = (allow_phone and method == "naukri" and naukri_routes.denial_pause(pause)
                  and naukri_routes.posting_url(chosen["target_url"]) and not naukri_routes.advertised_ats(job))
    if pause and not employer_only and not phone_only:
        return "This platform is on cooldown; retry after it becomes available.", {
            "application_method": chosen["application_method"], "reason_code": "platform_pause"}
    retry = retry_reason(db, chosen["application_method"], chosen["target_url"], dry, profile=profile, job=job,
                         fresh_preview=fresh_preview, owner_retry=owner_retry)
    if retry:
        return retry, {"application_method": chosen["application_method"]}
    return "", {}


def retry_outlook(db, job: dict, *, task_id: int = 0, profile: dict | None = None, config: dict | None = None,
                  near: _Near | None = None) -> dict:
    """Is a stopped job tried again by itself? The same checks as the runs make, so no screen promises a retry that never
    comes. {automatic, text} plus waiting=True while only a pause is in the way; possible = the owner's own Retry works."""
    import autopilot
    import career_apply
    profile = core.load_profile() if profile is None else profile
    config = autopilot.cfg(profile) if config is None else config

    def never(reason: str, possible: bool = True) -> dict:
        return {"automatic": False, "possible": possible, "text": f"It is not tried again by itself: {reason}"}
    if job.get("status") in ("skip", "closed", "emailed"):
        return never({"skip": "you skipped this job.", "closed": "this posting has closed."}.get(
            job["status"], "the employer already got your email."), possible=False)
    try:
        chosen = route(job)
    except ValueError as exc:
        return never(str(exc), possible=False)
    method = chosen["application_method"]
    reason, extra = job_ineligible_reason(db, job, chosen, config, False, profile=profile, near=near, task_id=task_id)
    pause = extra.get("reason_code") == "platform_pause" or bool(
        reason and active_retry_cooldown(db, method, chosen["target_url"], job=job))
    if reason and extra.get("reason_code") != "platform_pause":  # what stays when the pause is over
        beyond, more = job_ineligible_reason(db, job, chosen, config, False, profile=profile, allow_phone=True, owner_retry=True, near=near,
                                             task_id=task_id)
        if beyond or not pause:
            return never(beyond or reason, extra.get("reason_code") == "owner_hold" or not beyond or more.get("reason_code") == "owner_hold")
    due = ""
    if method == "career":  # what career_apply.eligible() asks of a job nobody selected
        attempts, last = db.execute("SELECT COUNT(*),MAX(at) FROM form_attempts WHERE dry=0 AND job_id=?", (job.get("id"),)).fetchone()
        reopened = answers_reopened(db, job.get("id")).get(job.get("id"), 0)
        attempts -= reopened
        if attempts > 0 and last:
            again = datetime.fromisoformat(last) + timedelta(days=int(config.get("career_apply_retry_days", 3)))
            due = again.strftime("%d %B %Y").lstrip("0") if again > datetime.now(again.tzinfo) else ""
        if not config.get("career_apply", True):
            return never("applying on company sites is switched off.")
        if json.loads(job.get("jd_emails") or "[]"):
            return never("this posting asks for an email, so the app writes to the employer instead.")
        if attempts >= int(config.get("career_apply_max_attempts", 2)):
            return never(f"the app already tried {attempts} times.")
        if not career_apply.is_company_page(chosen["target_url"], job.get("company") or ""):
            return never("this link is not a page of the employer.")
    if pause:
        return {"automatic": True, "possible": True, "waiting": True, "text": f"It is tried again later. {reason}"}
    if due:
        return {"automatic": True, "possible": True, "waiting": True, "text": f"It is tried again from {due}. Retry starts it now."}
    return {"automatic": True, "possible": True, "text": "It is tried again in the next run."}


def never_retried(profile: dict | None, job: dict) -> str:
    """Why even the owner's own Retry is refused, whatever the last attempt said; '' = nothing known against it."""
    import autopilot
    if profile is None:
        return ""
    if mismatch := autopilot.location_mismatch(profile, job):
        return mismatch
    blocked = autopilot.cfg(profile).get("company_blocklist") or []
    return "This company is excluded by your preferences." if any(str(x).lower() in str(job.get("company") or "").lower() for x in blocked) else ""


def result_state(result):
    if result.get("status") == "error" and result.get("submission_attempted") is False:
        if result.get("application_method") == "career" and result.get("reason_code") == "access_denied":
            return "failed"
        return "retryable"
    if result.get("status") == "restricted":
        return "requires_input"
    return OUTCOMES.get(result["status"], result["status"])


REVIEW_CODES = {"no_form": "manual_review", "unresolved": "input_required", "captcha": "human_verification",
                "login": "login_required", "unconfirmed": "submission_unconfirmed", "error": "failed", "restricted": "restricted"}


_DECLINED_CONSENT_TAG = "(saved answer declined this required consent)"
_SALARY_RANGE_RX = re.compile(
    r"(?:[\$€£₹]\s*\d|\b\d[\d,]*\s*(?:k|lpa|lakhs?)?\s*(?:to|-|–|or more|and above)\b|\bper\s+(?:year|month|annum|hour)\b|\bsalary\b|\bcompensation\b|\bctc\b)",
    re.I,
)


def _plain_declined_salary_reason(reason: str) -> str:
    """Turn declined required-consent wording on salary-range checkboxes into plain words."""
    if _DECLINED_CONSENT_TAG not in reason or ":" not in reason:
        return reason
    _prefix, rest = reason.split(":", 1)
    suffix = ""
    tail_marker = " (answer in the app under form_questions"
    if tail_marker in rest:
        rest, tail = rest.split(tail_marker, 1)
        suffix = tail_marker + tail
    parts = [p.strip() for p in rest.split(";") if p.strip()]
    kept = []
    salary_declined = 0
    for part in parts:
        if _DECLINED_CONSENT_TAG in part and _SALARY_RANGE_RX.search(part):
            salary_declined += 1
        else:
            kept.append(part)
    if not salary_declined:
        return reason
    plain = "You answered No to every salary range this form offers"
    if kept:
        return f"{plain}. Also needed: {'; '.join(kept)}{suffix}"
    return f"{plain}.{suffix}"


def review_reason(result, method, url):
    """Every outcome that waits for a person says why, in words and as a code."""
    if (method == "career" and result.get("status") == "login"
            and result.get("submission_attempted") is not True):
        # account_step already tried automatic sign-up/sign-in when make_account ran; only failures land here.
        from ats import portals
        raw_ats = (result.get("ats") or "").strip().replace("_", " ")
        site_label = f"this {portals.DISPLAY_NAMES.get(raw_ats.lower(), raw_ats.title())} site" if raw_ats else "this company site"
        elsewhere = result.get("sign_in_site") or "its page"
        if result.get("account_issue") == "signup_in_progress":  # nothing for the owner to do
            return {**result, "status": "error", "submission_attempted": False, "not_attempted": True, "reason_code": "signup_in_progress",
                    "reason": f"Another application is creating the account on {site_label} right now. This job can be tried again. "
                              f"Nothing was sent. {url}"}
        detail = {
            "no_submit_button": "The Create Account control was unavailable. If you already created an account, choose Sign In.",
            "unconfirmed_registration": "A previous registration is unconfirmed. Sign in with your existing account to continue.",
            "account_exists": "The employer already has your account. Sign in to continue.",
            "password_still_present": "The employer still shows the password form. Check your login on the site.",
            "no_signin_button": "The Sign In control was unavailable on this page.",
            "no_signup_link": "This page requires an existing account. Sign in to continue.",
            "password_recovery": "Finish resetting your password and sign in with the existing account.",
            "owner_account": "You use your own account there and its saved sign-in ended. Only you can sign in again.",
            "other_site_unfinished": f"The sign-in on another site ({elsewhere}) did not come back to the employer. "
                                     "Sign in with an email and password, or choose to create an account.",
            "signup_question": "The sign-up form asks something the app has no answer for.",
            "password_rule": "The site did not accept the passwords the app made.",
            "still_signup_form": "The site showed the sign-up form again." + (f' It said: "{result["site_message"]}".' if result.get("site_message") else ""),
            "mail_timeout": "The confirmation mail did not arrive in time. Confirm it, then retry.",
            "sign_in_unavailable": "The site could not sign in at this moment. Try again later.",
            "wrong_code": "The site did not accept the code that was entered. Retry, and enter the newest code it sends you.",
            "employer_unknown": "This sign-in page serves several employers and does not say which one it is for, so no saved password was used there. "
                                "Sign in on the site yourself.",
            "no_password_field": "The sign-in form was not found on this page.",
            "no_signin_link": "The sign-in form was not found on this page.",
        }.get(result.get("account_issue"), "Open the site on your phone to finish signing in.")
        result = {**result, "status": "no_form", "reason_code": "account_required",
                  "reason": f"Automatic sign-up/sign-in could not finish on {site_label}. {detail} {url}"}
    elif (method == "career" and result.get("status") == "no_form" and result.get("ats") == "workday"
            and result.get("submission_attempted") is not True
            and result.get("reason_code") not in {
                "rate_limited", "human_verification", "posting_closed", "access_denied",
                "posting_mismatch", "posting_redirected", "account_required", "workday_apply_missing", "job_site", "site_refused",
            }):
        # B46: Workday opens no form for the bot (sign-in or "Apply manually" step); preserve specific codes above.
        result = {**result, "reason_code": "company_site_manual",
                  "reason": "Workday did not open an application form for the bot. Apply on the company site: " + url}
    if result.get("reason"):
        result = {**result, "reason": _plain_declined_salary_reason(str(result["reason"]))}
    state = result_state(result)
    if state in REVIEW_STATES:
        code = "account_required" if method == "career" and result["status"] == "login" else REVIEW_CODES.get(result["status"], "manual_review")
        result = {**result, "reason_code": result.get("reason_code") or code,
                  "reason": result.get("reason") or "The application needs manual review: " + url}
    elif state == "retryable":
        result = {**result, "reason_code": result.get("reason_code") or "retryable_error",
                  "reason": result.get("reason") or "A temporary error stopped this attempt before submission; it can be retried: " + url}
    return result


def job_ids(values) -> list[int]:
    if not isinstance(values, list) or not values or len(values) > 100:
        raise ValueError("job_ids must contain between 1 and 100 selected job IDs")
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Every job ID must be a positive integer")
    return list(dict.fromkeys(values))


def dry_mode(value, profile: dict) -> bool:
    if value is None:
        value = (profile.get("safety") or {}).get("dry_run_default", True)
    if type(value) is not bool:
        raise ValueError("dry_run must be true or false")
    return value


def _web_url(value: str) -> str:
    value = str(value or "").strip()
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme not in ("https", "http") or not host or parsed.username or parsed.password:
            return ""
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return ""
        except ValueError:
            if "." not in host:
                return ""
        _ = parsed.port
    except ValueError:
        return ""
    return canonical_posting_url(value)


def route(job: dict) -> dict:
    import career_apply
    original = _web_url(job.get("url"))
    external = _web_url(job.get("apply_url"))
    # Old resolver suggestions inferred from a company name or fuzzy title
    # are not evidence of an employer's exact advertised application URL.
    note = str(job.get("resolve_note") or "").removeprefix("proven: ")
    if note == str(job.get("resolve_note") or "") and note and note not in ("verified explicit employer application link", "company careers page advertised by the posting",
                             "hosted ATS posting advertised by the board (no preflight API)",
                             "direct apply link from the job board", "already on the company site"):
        external = ""
    target = external if external and (career_apply.is_company_page(external, job.get("company") or "") or career_apply.is_form_host(external)) else original
    if not target:
        raise ValueError("The posting has no usable public HTTP(S) application URL")
    host = (urlsplit(target).hostname or "").lower().rstrip(".")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        if not re.search(r"/jobs/view/", urlsplit(target).path):
            raise ValueError("Select a LinkedIn job detail page, not a search or profile page")
        method = "linkedin"
    elif host == "naukri.com" or host.endswith(".naukri.com"):
        if not urlsplit(target).path.startswith("/job-listings"):
            raise ValueError("Select a Naukri job detail page, not a search or login page")
        method = "naukri"
    elif career_apply.is_company_page(target, job.get("company") or "") or career_apply.is_form_host(target):
        method = "career"
    else:
        raise ValueError("This board needs its employer application link before automatic form filling")
    return {"job_id": job["id"], "application_method": method, "target_url": target}


def _posting_urls(job: dict, target: str) -> set:
    # Matching only. Never rewrite the browser destination, invitation or source parameters.
    urls = set()
    for url in (target, job.get("url"), job.get("board_url"), job.get("apply_url")):
        if not url:
            continue
        urls.add(canonical_posting_url(url))
        urls.add(requisition(url))
        urls.add(site_job(url))
    urls -= {"", None}
    return urls


# Employer addresses an attempt learned about its job: the link the board advertised, the page it led to, and the page
# that took the application. Only the requisition number in them counts, because a plain careers page names no vacancy.
_LEARNED_SQL = ("CASE WHEN json_valid(t.result) THEN json_extract(t.result,'$.employer_url','$.external_url',"
                "'$.verified_url') END")


def _learned(links: str | None) -> set:
    found = json.loads(links) if links else []
    return {key for link in found if isinstance(link, str) and (key := requisition(link))}


def _job_keys(db, job: dict, target: str) -> set:
    """Everything that identifies this job's vacancy: its own links and what its earlier attempts learned."""
    keys = _posting_urls(job, target)
    if job.get("id"):
        for row in db.execute(f"SELECT {_LEARNED_SQL} FROM application_tasks t WHERE t.job_id=?", (job["id"],)):
            keys |= _learned(row[0])
    return keys


def _task_keys(row: dict) -> set:
    """The same for another job's attempt (needs url, apply_url, target_url and learned columns)."""
    return _posting_urls(row, row["target_url"]) | _learned(row["learned"])


class _Near:
    """Which recorded rows can match a job at all, so a selection does not read the whole history once per job.

    Working out the keys of a long history is slow and is done before the write lock. refresh() under the lock compares
    every row with what was keyed and keys only the new and the changed ones. It only narrows what the checks below read:
    they read those rows again under the lock and decide as always, so an entry too many does no harm."""

    def __init__(self, db):
        self._tasks: dict = {}    # key -> ids of attempts
        self._own: dict = {}      # job id -> ids of its attempts
        self._names: dict = {}    # (company, title), and the number of the vacancy -> job ids
        self._history: dict = {}  # key -> urls in applications
        self._keyed: dict = {}    # row -> the values its keys came from
        self.refresh(db)

    def refresh(self, db) -> int:
        """-> how many rows were new or changed."""
        changed = []
        for row in db.execute("SELECT t.id,t.job_id,t.target_url,t.result,j.url,j.apply_url,j.company,j.title "
                              "FROM application_tasks t LEFT JOIN jobs j ON j.id=t.job_id"):
            task_id, job_id, target, result, url, apply_url, company, title = row
            if self._new(("task", task_id), (job_id, target, hash(result), url, apply_url)):
                changed.append(task_id)
            self._name(job_id, company, title, url, apply_url, target)
        for row in db.execute(f"SELECT t.id,t.job_id,t.target_url,{_LEARNED_SQL} AS learned,j.url,j.apply_url,j.company,j.title "
                              "FROM application_tasks t LEFT JOIN jobs j ON j.id=t.job_id "
                              "WHERE t.id IN (SELECT value FROM json_each(?))", (json.dumps(changed),)):
            extra = _learned_list(row["learned"])
            self._task(row["id"], row["job_id"], _task_keys(dict(row)))
            self._name(row["job_id"], row["company"], row["title"], row["url"], row["apply_url"], row["target_url"], *extra)
        for row in db.execute("SELECT id,company,title,url,apply_url FROM jobs WHERE status IN ('applied','form_unconfirmed','form_submitted')"):
            self._name(*row)
        for (url,) in db.execute("SELECT url FROM applications WHERE status IN ('applied','already_applied','unconfirmed')"):
            if self._new(("application", url), True):
                changed.append(url)
                for key in _posting_urls({}, url):
                    self._history.setdefault(key, set()).add(url)
        return len(changed)

    def add(self, task_id: int, job: dict, target: str) -> None:
        """An attempt this selection has just queued; the jobs after it must see it."""
        self._task(task_id, job["id"], _posting_urls(job, target))
        self._name(job["id"], job.get("company"), job.get("title"), job.get("url"), job.get("apply_url"), target)

    def _new(self, row: tuple, values) -> bool:
        if self._keyed.get(row) == values:
            return False
        self._keyed[row] = values
        return True

    def _task(self, task_id: int, job_id: int, keys: set) -> None:
        self._own.setdefault(job_id, set()).add(task_id)
        for key in keys:
            self._tasks.setdefault(key, set()).add(task_id)

    def _name(self, job_id: int, company, title, *urls) -> None:
        numbers = job_numbers({}, *urls)
        if not ((company and title) or numbers):
            return
        if self._new(("job", job_id, urls), (company or "", title or "")):
            keys = set(numbers)
            if company and title:
                keys.add(vacancy_parts({"company": company, "title": title})[:2])
            for key in keys:
                self._names.setdefault(key, set()).add(job_id)

    def tasks(self, keys: set, job_id: int | None) -> set:
        return set(self._own.get(job_id, ())).union(*(self._tasks.get(key, ()) for key in keys))

    def history(self, keys: set) -> set:
        return set().union(*(self._history.get(key, ()) for key in keys))

    def jobs(self, job: dict, target: str = "") -> set:
        """Jobs with this company and title, or this vacancy number, that have an attempt or an application."""
        keys = set(job_numbers(job, target))
        if job.get("company") and job.get("title"):
            keys.add(vacancy_parts({**job, "description": ""})[:2])
        return set().union(*(self._names.get(key, ()) for key in keys)) if keys else set()

    def vacancy_tasks(self, job: dict, keys: set, target: str = "") -> set:
        return self.tasks(keys, None).union(*(self._own.get(job_id, ()) for job_id in self.jobs(job, target)))


def _within_rows(column: str, values: set | None) -> tuple[str, tuple]:
    """SQL for "only these rows"; None reads every row."""
    return ("", ()) if values is None else (f" AND {column} IN (SELECT value FROM json_each(?))", (json.dumps(list(values)),))


def _learned_list(raw: str | None) -> list[str]:
    try:
        items = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        return []
    return [u for u in items if isinstance(u, str) and u]


def _with_target_and_learned(db, job: dict, target: str = "") -> dict:
    extra = list(job.get("_learned_urls") or ())
    if job.get("id"):
        for (raw,) in db.execute(f"SELECT {_LEARNED_SQL} FROM application_tasks t WHERE t.job_id=?", (job["id"],)):
            extra.extend(_learned_list(raw))
    merged = {**job}
    if target:
        merged["target_url"] = target
    if extra:
        merged["_learned_urls"] = list(dict.fromkeys(extra))
    return merged


def _matching_history(db, job: dict, target: str, *, near: _Near | None = None) -> list[dict]:
    """Include legacy ledger URLs, shared vacancy numbers for the same employer, and both sides of an employer fallback."""
    urls = _job_keys(db, job, target)
    enriched = _with_target_and_learned(db, job, target)
    return [dict(row) for row in db.execute(
        "SELECT url,status,company,title,location FROM applications WHERE status IN ('applied','already_applied','unconfirmed')")
        if urls.intersection(_posting_urls({}, row["url"])) or shared_number(enriched, dict(row))]


def _parse_task_result(raw: str | None) -> dict:
    try:
        result = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    return result if isinstance(result, dict) else {}


def _same_vacancy_guard(db, job: dict, *, task_id: int = 0, target: str = "", near: _Near | None = None) -> dict | None:
    """Refuse when another copy of the same vacancy already has an application or uncertain attempt."""
    if not job.get("company") or not job.get("title"):
        return None
    job_id = job.get("id") or 0
    enriched = _with_target_and_learned(db, job, target)
    only, values = _within_rows("j.id", near and near.jobs(enriched, target))
    rows = db.execute(
        f"SELECT j.id, j.url, j.apply_url, t.target_url, {_LEARNED_SQL} AS learned, j.company, j.title, j.location, j.description, j.status, "
        "t.id AS task_id, t.state AS task_state, t.dry_run AS task_dry_run, t.result AS task_result "
        "FROM jobs j "
        "LEFT JOIN application_tasks t ON t.job_id = j.id "
        "AND t.id <> ? AND t.state NOT IN ('queued','running','reviewed_not_submitted') "
        "AND (t.dry_run = 0 OR t.state = 'form_unconfirmed') "
        "WHERE j.id <> ? AND COALESCE(j.company, '') <> '' AND COALESCE(j.title, '') <> '' "
        "AND (j.status IN ('applied','form_unconfirmed','form_submitted') OR t.id IS NOT NULL) "
        # No row cap: an old application must still block a new copy of the same vacancy. The rows are only jobs
        # with an application or an uncertain live attempt, so the set is small and compared in memory.
        + only + " ORDER BY t.id DESC, j.id DESC",
        (task_id, job_id, *values),
    )
    base = {"submission_attempted": False, "submission_confirmed": False, "filled": 0}
    for row in rows:
        copy = dict(row)
        copy["_learned_urls"] = _learned_list(copy.get("learned"))
        surely = same_vacancy(enriched, copy) or shared_number(enriched, copy)
        if not surely and not maybe_same_vacancy(enriched, copy):
            continue
        result = _parse_task_result(copy.get("task_result"))
        confirmed = copy["status"] == "applied" or copy["task_state"] in ("applied", "already_applied")
        uncertain = (
            copy["status"] in ("form_unconfirmed", "form_submitted")
            or copy["task_state"] == "form_unconfirmed"
            or result.get("submission_attempted") is True
            or (copy["task_state"] == "needs_review" and result.get("submission_attempted") is not False)
        )
        if confirmed or uncertain:
            extra = {"blocking_job_id": copy["id"]}
            if copy.get("task_id"):
                extra["blocking_task_id"] = copy["task_id"]
            return {
                **base,
                **extra,
                "status": "already_applied" if confirmed and surely else "unresolved",
                "reason": f"Another copy of this posting (job {copy['id']}) already has an application or an uncertain attempt." if surely
                else NO_PLACE.format(id=copy["id"]),
            }
    return None


NO_PLACE = ("Job {id} has the same company and title and already has an application or an uncertain attempt. One of the two names no "
            "place, so this may be the same job. Nothing was sent. If it is another job, apply on the site yourself.")


def _held(db, job: dict, target: str = "") -> list[int]:
    """The jobs whose answer he took back and that are this very vacancy, on whatever board: none of them starts by itself."""
    ids = [int(r[0].rsplit(":", 1)[-1]) for r in db.execute("SELECT key FROM kv WHERE key LIKE 'owner_hold:%'")]
    if not ids or job.get("id") in ids and len(ids) == 1:
        return ids
    enriched = _with_target_and_learned(db, job, target)
    rows = db.execute("SELECT id,url,apply_url,company,title,location,description FROM jobs WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
    out = []
    for r in rows:
        item = dict(r)
        learned_urls: list[str] = []
        for trow in db.execute(f"SELECT t.target_url,{_LEARNED_SQL} FROM application_tasks t WHERE t.job_id=?", (item["id"],)):
            if trow[0]:
                learned_urls.append(trow[0])
            learned_urls.extend(_learned_list(trow[1]))
        item["_learned_urls"] = list(dict.fromkeys(learned_urls))
        if item["id"] == job.get("id") or same_vacancy(enriched, item) or maybe_same_vacancy(enriched, item) or shared_number(enriched, item):
            out.append(item["id"])
    return out


def _active_vacancy_copy(db, job: dict, *, task_id: int = 0, earlier_than: int = 0, target: str = "", near: _Near | None = None) -> dict | None:
    """L2: a live task in progress for another job row of the same vacancy (same_vacancy, maybe_same_vacancy, shared_number, or the
    same employer requisition): any running one, and a queued one created before task `earlier_than` (0: every queued one). The earlier task wins."""
    enriched = _with_target_and_learned(db, job, target)
    keys = {k for k in _job_keys(db, job, target) if isinstance(k, tuple)}
    only, values = _within_rows("t.id", near and near.vacancy_tasks(enriched, keys, target))
    rows = db.execute(
        f"SELECT t.id AS task_id, t.run_id, t.state, t.target_url, {_LEARNED_SQL} AS learned, "
        "j.id, j.url, j.apply_url, j.company, j.title, j.location, j.description "
        "FROM application_tasks t JOIN jobs j ON j.id=t.job_id WHERE t.dry_run=0 AND t.id<>? AND t.job_id<>? "
        "AND (t.state='running' OR (t.state='queued' AND (?=0 OR t.id<?)))" + only + " ORDER BY t.id",
        (task_id, job.get("id") or 0, earlier_than, earlier_than, *values))
    for row in rows:
        item = dict(row)
        item["_learned_urls"] = _learned_list(item.get("learned"))
        if same_vacancy(enriched, item) or maybe_same_vacancy(enriched, item) or keys & _task_keys(item) or shared_number(enriched, item):
            return item
    return None


def _submission_guard(db, job: dict, target: str, *, task_id: int = 0, near: _Near | None = None) -> dict | None:
    """Recheck durable evidence before reservation and immediately before execution."""
    if job.get("status") == "closed":
        return {"status": "closed", "reason": "This posting has closed.", "submission_attempted": False,
                "submission_confirmed": False, "filled": 0}
    history = _matching_history(db, job, target, near=near)
    urls = _job_keys(db, job, target)
    only, values = _within_rows("t.id", near and near.tasks(urls, job.get("id")))
    observed = [dict(row) for row in db.execute(
        f"SELECT t.id,t.job_id,t.target_url,t.state,t.dry_run,t.result,{_LEARNED_SQL} AS learned,j.url,j.apply_url "
        "FROM application_tasks t LEFT JOIN jobs j ON j.id=t.job_id WHERE t.id<>? "
        "AND t.state NOT IN ('queued','running','reviewed_not_submitted')" + only + " ORDER BY t.id DESC",
        (task_id, *values)) if row["job_id"] == job.get("id") or urls & _task_keys(dict(row))]
    base = {"submission_attempted": False, "submission_confirmed": False, "filled": 0}
    if (job.get("status") == "applied" or any(row["status"] in ("applied", "already_applied") for row in history)
            or any(row["state"] in ("applied", "already_applied") for row in observed)):
        return {**base, **_applied_elsewhere(job, observed), "status": "already_applied",
                "reason": "An existing application is already recorded for this posting. No new form was opened."}
    for row in observed:
        if row["dry_run"] and row["state"] != "form_unconfirmed":
            continue
        result = _parse_task_result(row["result"])
        if (row["state"] == "form_unconfirmed" or result.get("submission_attempted") is True
                or (row["state"] == "needs_review" and result.get("submission_attempted") is not False)):
            return {**base, "status": "unresolved", "blocking_job_id": row["job_id"], "blocking_task_id": row["id"],
                    "reason": f"An earlier attempt for this employer posting has an uncertain outcome. Review job #{row['job_id']} before starting another application."}
    if job.get("status") in ("form_unconfirmed", "form_submitted") or any(row["status"] == "unconfirmed" for row in history):
        return {**base, "status": "unresolved", "reason": "An earlier submission is unconfirmed. Check its outcome before starting another application."}
    if _held(db, job, target):  # he took an answer back: only his own Apply or Retry starts this job
        return {**base, "status": "cancelled", "reason_code": "owner_hold", "reason": durable.HOLD_REASON}
    return _same_vacancy_guard(db, job, task_id=task_id, target=target, near=near)


def _applied_elsewhere(job: dict, observed: list[dict]) -> dict:
    """Which other job row holds the application, so the owner can open it ({} when it is this job itself)."""
    if job.get("status") == "applied":
        return {}
    done = [row for row in observed if row["state"] in ("applied", "already_applied")]
    if not done or any(row["job_id"] == job.get("id") for row in done):
        return {}
    return {"blocking_job_id": done[0]["job_id"], "blocking_task_id": done[0]["id"]}


def active_task(db, job, target, *, task_id=0, near: _Near | None = None):
    urls = _job_keys(db, job, target)
    only, values = _within_rows("t.id", near and near.tasks(urls, job.get("id")))
    return next((dict(row) for row in db.execute(
        f"SELECT t.id,t.job_id,t.run_id,t.target_url,{_LEARNED_SQL} AS learned,j.url,j.apply_url FROM application_tasks t "
        "LEFT JOIN jobs j ON j.id=t.job_id WHERE t.id<>? AND t.state IN ('queued','running')" + only, (task_id, *values))
        if row["job_id"] == job.get("id") or urls & _task_keys(dict(row))), None)


_ELSEWHERE_TEXT = {
    "applied": "You already applied to this vacancy through another listing ({where}). There is nothing more to send.",
    "check_sent": "This is the same vacancy as another listing ({where}), and that application may have been sent. "
                  "Check that one first, so the employer does not get two.",
    "in_progress": "This is the same vacancy as another listing ({where}), and that application is in progress now.",
}


def elsewhere(db, jobs: list[dict]) -> dict[int, dict]:
    """{job id: the other listing of the same vacancy that was applied to, may have been sent, or is in progress}.

    For what the owner sees. It follows the rules of _submission_guard and _active_vacancy_copy, which decide."""
    by_key: dict = {}
    by_name: dict = {}
    wanted = {j["id"] for j in jobs}
    rows = [dict(r) for r in db.execute(
        "SELECT j.id,j.url,j.apply_url,j.company,j.title,j.location,j.status,t.id AS task_id,t.run_id,t.method,t.state,"
        f"t.target_url,t.result,{_LEARNED_SQL} AS learned FROM jobs j LEFT JOIN application_tasks t ON t.job_id=j.id "
        "AND (t.dry_run=0 OR t.state='form_unconfirmed') AND t.state<>'reviewed_not_submitted' "
        "WHERE t.id IS NOT NULL OR j.status IN ('applied','form_unconfirmed','form_submitted') ORDER BY t.id DESC")]
    own_keys: dict[int, set] = {j["id"]: _posting_urls(j, "") for j in jobs}
    for row in rows:
        keys = _task_keys({**row, "target_url": row["target_url"] or ""})
        if row["id"] in wanted:
            own_keys[row["id"]] |= keys
        result = _parse_task_result(row["result"])
        if row["status"] == "applied" or row["state"] in ("applied", "already_applied"):
            state = "applied"
        elif (row["status"] in ("form_unconfirmed", "form_submitted") or row["state"] == "form_unconfirmed"
              or result.get("submission_attempted") is True
              or (row["state"] == "needs_review" and result.get("submission_attempted") is not False)):
            state = "check_sent"
        elif row["state"] in ACTIVE:
            state = "in_progress"
        else:
            continue
        row["found"] = state
        for key in keys:
            by_key.setdefault(key, []).append(row)
        company, title, _, _ = vacancy_parts({**row, "description": ""})
        if company and title:
            by_name.setdefault((company, title), []).append(row)
    out = {}
    order = list(_ELSEWHERE_TEXT)

    def described(job):
        if job.get("description") is None:
            found = db.execute("SELECT description FROM jobs WHERE id=?", (job["id"],)).fetchone()
            job = {**job, "description": found[0] if found else ""}
        return job
    for job in jobs:
        same = [r for key in own_keys[job["id"]] for r in by_key.get(key, ()) if r["id"] != job["id"]]
        company, title, _, _ = vacancy_parts({**job, "description": ""})
        named = [r for r in by_name.get((company, title), ()) if r["id"] != job["id"]]
        if named:
            full = described(job)
            same += [r for r in named if same_vacancy(full, described(r))]
        if not same:
            continue
        first = min(same, key=lambda r: (order.index(r["found"]), -(r["task_id"] or 0)))
        site = (urlsplit(first["target_url"] or first["apply_url"] or first["url"] or "").hostname or "").removeprefix("www.")
        where = f"job #{first['id']}" + (f" on {site}" if site else "")
        out[job["id"]] = {"job_id": first["id"], "task_id": first["task_id"], "run_id": first["run_id"] or "",
                          "title": first["title"] or "", "company": first["company"] or "", "site": site,
                          "state": first["found"], "message": _ELSEWHERE_TEXT[first["found"]].format(where=where)}
    return out


def reserve_redirect(job: dict, dest: str, *, dry: bool = True) -> dict | None:
    """Recheck duplicate/active state for a verified redirect destination and reserve it transactionally."""
    target = canonical_posting_url(dest) or dest
    if not target:
        return None
    task_id = int(job.get("_task_id") or 0)
    job_id = job.get("id")
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not task_id and job_id is not None:
            # career_apply.run_batch passes no _task_id and stores the raw URL: find this job's active task by job.
            own = db.execute(
                "SELECT id FROM application_tasks WHERE job_id=? AND state IN ('queued','running') ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
            if own:
                task_id = own["id"]
        current = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone() if job_id is not None else None
        check_job = {**job, **(dict(current) if current else {})}
        active = active_task(db, check_job, target, task_id=task_id)
        if active:
            return {
                "submission_attempted": False,
                "submission_confirmed": False,
                "filled": 0,
                "status": "cancelled",
                "reason_code": "active_task",
                "blocking_job_id": active["job_id"],
                "blocking_task_id": active["id"],
                "reason": f"Another application run (job #{active['job_id']}) is already active for this destination.",
            }
        guard = _submission_guard(db, check_job, target, task_id=task_id)
        if guard:
            return guard
        # A live move to a destination whose own route is on cooldown or held stops like a queued task would.
        cooling = "" if dry else retry_reason(db, "career", target, False, job=check_job)
        if cooling:
            return {"submission_attempted": False, "submission_confirmed": False, "filled": 0,
                    "status": "cancelled", "reason": cooling}
        if task_id:
            db.execute("UPDATE application_tasks SET target_url=?,updated_at=? WHERE id=?",
                       (target, core.now_iso(), task_id))
    return None


def normalize_outcome(result, dry):
    """Preserve uncertainty after any possible submission; only pre-click failures retry."""
    if dry and result.get("submission_attempted") is True:
        return {**result, "status": "unconfirmed", "submission_confirmed": False,
                "reason": "A preview reported a possible submission; review the posting."}
    if dry and result.get("status") == "applied":
        return {**result, "status": "error", "reason": "A preview returned a submission outcome; review the posting."}
    if not dry and ((result.get("status") == "applied" and result.get("submission_confirmed") is not True)
                    or (result.get("submission_attempted") is True and result.get("status") != "applied")):
        return {**result, "status": "unconfirmed", "submission_confirmed": False,
                "reason": result.get("reason") or "A submission may have been sent. Review before retrying."}
    return result


LANE_ORDER = ("board", "career-1", "career-2", "career-3")
_CAP_LOCK = threading.RLock()


@contextmanager
def _cap_guard(timeout: float = 10.0):
    """Serialize live daily-cap checks and task claiming/cancellation across threads and processes."""
    deadline = time.monotonic() + max(0.0, timeout)
    if not _CAP_LOCK.acquire(timeout=max(0.0, timeout)):
        raise TimeoutError("Daily cap check is busy; retry shortly.")
    handle = None
    locked = False
    try:
        lock_path = core.DB_PATH.with_name(core.DB_PATH.name + ".cap.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = lock_path.open("a+b", buffering=0)
        if handle.tell() == 0:
            try:
                handle.write(b"\0")
            except PermissionError:
                pass
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Daily cap check is busy; retry shortly.") from exc
                time.sleep(min(0.025, remaining))
        yield
    finally:
        try:
            if handle is not None:
                try:
                    if locked:
                        handle.seek(0)
                        if os.name == "nt":
                            import msvcrt
                            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()
        finally:
            _CAP_LOCK.release()


def _uncertain_sql(method: str, day: str) -> tuple[str, list]:
    """Live submissions of today with an unknown outcome (L5): an unconfirmed application, and a live task a stopped
    run interrupted mid-application (reconcile() marks it needs_review). They hold their slot until resolved.
    N4: such an attempt that the user later reviewed as applied keeps its slot too: review() keeps the attempt date on
    its 'already_applied' row, and the live task it reviewed marks it. Other 'already_applied' rows (no known
    submission date) are not counted."""
    return ("(SELECT COUNT(*) FROM applications WHERE status='unconfirmed' AND (?='' OR platform=?) "
            "AND julianday(at)>=julianday(?)) + "
            "(SELECT COUNT(*) FROM application_tasks t WHERE t.dry_run=0 AND t.state='needs_review' AND (?='' OR t.method=?) "
            "AND CASE WHEN json_valid(t.result) THEN json_extract(t.result,'$.status') END='needs_review' "
            "AND julianday(t.updated_at)>=julianday(?) "
            "AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.url=t.target_url)) + "
            "(SELECT COUNT(*) FROM applications a WHERE a.status='already_applied' AND (?='' OR a.platform=?) "
            "AND julianday(a.at)>=julianday(?) "
            "AND EXISTS (SELECT 1 FROM application_tasks t WHERE t.target_url=a.url AND t.dry_run=0 "
            "AND t.state='already_applied' AND CASE WHEN json_valid(t.result) "
            "THEN json_extract(t.result,'$.reviewed_by') END='user'))",
            [method, method, day, method, method, day, method, method, day])


def _uncertain_today(db) -> int:
    sql, params = _uncertain_sql("", core.start_of_today_iso())
    return db.execute("SELECT " + sql, params).fetchone()[0]


def _used_today(db, *, running: bool = False) -> int:
    """Today's applied plus uncertain slots in ONE statement (N16): read separately, an unconfirmed application that
    is confirmed between the two reads is counted twice (or not at all). running=True also counts, in the same
    statement, every live task still marked running (the legacy dispatcher: such a task belongs to a dead worker)."""
    day = core.start_of_today_iso()
    uncertain, params = _uncertain_sql("", day)
    applied = core.applied_today()  # first: it syncs the vendored bots' applications into the table read below
    tasks = "(SELECT COUNT(*) FROM application_tasks WHERE state='running' AND dry_run=0)" if running else "0"
    used = db.execute("SELECT (SELECT COUNT(*) FROM applications WHERE status='applied' AND julianday(at)>=julianday(?)), "
                      + uncertain + ", " + tasks, [day] + params).fetchone()
    return max(applied, used[0]) + used[1] + used[2]  # never fewer than applied_today() reports


def _cap_usage(db, *, exclude_run_id: str = "", exclude_batch_id: str = "", exclude_task_id: int = 0) -> tuple[int, int]:
    """-> (total, career) slots used today, read in ONE statement (L1): two separate reads miss a lane that records its
    application and leaves 'running' in between. Counts confirmed applications, uncertain live submissions (L5) and
    the running live tasks of other runs (their reservations); the caller's own run, batch or task is excluded."""
    day = core.start_of_today_iso()
    running = "state='running' AND dry_run=0"
    excl: list = []
    if exclude_run_id:
        running += " AND run_id<>?"
        excl.append(exclude_run_id)
    elif exclude_batch_id:
        running += " AND batch_id<>?"
        excl.append(exclude_batch_id)
    if exclude_task_id:
        running += " AND id<>?"
        excl.append(exclude_task_id)
    parts, params = [], []
    for method in ("", "career"):
        uncertain, u_params = _uncertain_sql(method, day)
        parts.append("(SELECT COUNT(*) FROM applications WHERE status='applied' AND (?='' OR platform=?) "
                     "AND julianday(at)>=julianday(?)) + " + uncertain +
                     f" + (SELECT COUNT(*) FROM application_tasks WHERE {running} AND (?='' OR method=?))")
        params += [method, method, day] + u_params + excl + [method, method]
    total, career = db.execute("SELECT " + ", ".join(parts), params).fetchone()
    return total, career


def career_cap_available(profile, db, dry, *, exclude_run_id: str = "", exclude_batch_id: str = "",
                         exclude_task_id: int = 0):
    if dry:
        return True
    caps = core.apply_limits(profile)
    if not caps:
        return False
    total, career = _cap_usage(db, exclude_run_id=exclude_run_id, exclude_batch_id=exclude_batch_id,
                               exclude_task_id=exclude_task_id)
    return total < caps[0] and career < caps[1]


def reconcile(run_id: str | None = None, *, statuses: dict | None = None) -> None:
    """Release queued work after cancellation; interrupted live attempts need review."""
    with core.db() as db:
        sql = "SELECT * FROM application_tasks WHERE state IN ('queued','running')"
        rows = [dict(r) for r in db.execute(sql + (" AND run_id=?" if run_id else ""), (run_id,) if run_id else ())]
    statuses = {} if statuses is None else statuses
    for task in rows:
        rid = task["run_id"]
        if rid:
            if rid not in statuses:
                statuses[rid] = core.run_status(rid, 0)
            status = statuses[rid]
            if status.get("running") or status.get("queued") or status.get("state") in ACTIVE:
                continue
        else:
            # Reservation and spawn are separate transactions; allow the request to finish.
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(task["created_at"]).astimezone(timezone.utc)).total_seconds()
            except ValueError:
                age = 0
            if age < 300:
                continue
        if task["state"] == "running" and _keep_kept_outcome(task):
            continue
        with core.db() as db:
            confirmed = db.execute("SELECT status FROM applications WHERE url=? AND status IN ('applied','already_applied')", (task["target_url"],)).fetchone()
        if confirmed and not task["dry_run"]:
            with core.db() as db:
                db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=? AND state IN ('queued','running')",
                           (confirmed["status"], json.dumps({"status": confirmed["status"], "submission_confirmed": confirmed["status"] == "applied", "reason": "Recovered the recorded application after the worker stopped."}),
                            core.now_iso(), task["id"]))
            continue
        state = "cancelled"
        result = {"status": state, "reason": "The queued application run stopped before completing this job.",
                  "submission_confirmed": False}
        if task["state"] == "running" and not task["dry_run"]:
            with core.db() as db:
                state, result = _interrupted(db, task)
        if (task.get("by_owner") and not task["dry_run"] and state in ("cancelled", "retryable")
                and statuses.get(rid, {}).get("state") != "cancelled"):  # the run died; nobody stopped it
            result["continue"] = True
        uncertain, reason = state == "needs_review", result["reason"]
        told = None
        if task["state"] == "running" and not task["dry_run"] and statuses.get(rid, {}).get("state") != "cancelled":
            told = _died_after_answers(task, state, result)
        with core.db() as db:
            changed = db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=? AND state=?",
                                 (state, json.dumps(result), core.now_iso(), task["id"], task["state"])).rowcount
            if changed and not task["dry_run"]:
                db.execute("UPDATE jobs SET status=?,reason=?,updated_at=? WHERE id=? AND status='queued'",
                           ("form_unconfirmed" if uncertain else task["previous_status"], reason,
                            core.now_iso(), task["job_id"]))
            if changed and told:
                import alerts
                alerts.queue(db=db, **told)


def _died_after_answers(task: dict, state: str, result: dict) -> dict | None:
    """The alert for a job whose run ended by itself although the owner had answered; the result carries the same note."""
    try:
        with core.db() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
        given = answers_given(task["run_id"], _utc_time(task["updated_at"]).timestamp(), dict(row)) if row else {}
        if not given.get("answered"):
            return None
        with core.db() as db:
            result["stopped"] = _stop_note(result, state, given, retry_outlook(db, dict(row), task_id=task["id"]))
        return stop_alert(task["id"], dict(row), result)
    except Exception as exc:  # noqa: BLE001 - the task must be settled whatever happens here
        print(f"stop note skipped: {type(exc).__name__}", flush=True)
        return None


def chosen_by_app(started: dict) -> None:
    """Autopilot picks again by itself in its next run, so only the owner's own selections are continued after a crash."""
    runs = {r for r in [started.get("run_id"), *(started.get("run_ids") or [])] if r}
    with core.db() as db:
        db.executemany("UPDATE application_tasks SET by_owner=0 WHERE run_id=?", [(r,) for r in runs])


def continued_by_app(started: dict) -> None:
    """The app went on with these jobs: one is the owner's selection when its task before this one was."""
    runs = {r for r in [started.get("run_id"), *(started.get("run_ids") or [])] if r}
    with core.db() as db:
        db.executemany("UPDATE application_tasks SET by_owner=COALESCE((SELECT b.by_owner FROM application_tasks b WHERE b.job_id=application_tasks.job_id "
                       "AND b.id<application_tasks.id ORDER BY b.id DESC LIMIT 1),0) WHERE run_id=?", [(r,) for r in runs])


CONTINUE_LIMIT = 3  # runs that may die on one selected job in a day before it waits for the owner
CONTINUE_PAUSE_SEC = 1800


def limited_jobs(started: dict) -> list[int]:
    """The jobs enqueue() refused only because a limit is used up: later they may start."""
    return [s["job_id"] for s in started.get("skipped") or [] if "limit" in str(s.get("reason")) or "daily cap" in str(s.get("reason"))]


def continue_selected(profile: dict, now=time.time) -> dict:
    """Go on with the jobs the owner selected whose run died before they were opened, in his order. STOP, Skip, every limit
    and every duplicate check apply as for a new selection; an attempt that may have been sent is never in this list."""
    import autopilot
    reconcile()
    if autopilot.stopped() or dry_mode(None, profile):  # practice mode switched on since: nothing goes live by itself
        return {}
    with core.db() as db:
        rows = [dict(r) for r in db.execute(
            "SELECT t.id,t.job_id,t.result,j.status FROM application_tasks t JOIN jobs j ON j.id=t.job_id "
            "WHERE t.by_owner=1 AND t.dry_run=0 AND t.state IN ('cancelled','retryable') AND t.result LIKE '%\"continue\": true%' "
            "AND t.id IN (SELECT MAX(id) FROM application_tasks GROUP BY job_id) ORDER BY t.id LIMIT 100")]
        if not rows or db.execute("SELECT 1 FROM application_tasks WHERE state IN ('queued','running')").fetchone():
            return {}
        ids = []
        for t in rows:
            died = db.execute("SELECT COUNT(*) FROM application_tasks WHERE job_id=? AND result LIKE '%\"continue\"%' "
                              "AND julianday(updated_at)>julianday('now','-1 day')", (t["job_id"],)).fetchone()[0]
            if t["status"] in STILL_WANTED and died < CONTINUE_LIMIT and not durable.decision(db, t["job_id"], t["id"]):
                ids.append(t["job_id"])
            else:
                _continued(db, t)
    if not ids or float(core.kv_get("continue_selected:after", 0) or 0) > now():
        return {}
    out = enqueue(profile, ids, False)
    accepted = {r["job_id"] for r in out.get("routes") or []}
    waits = set(limited_jobs(out))
    refused = {s["job_id"] for s in out.get("skipped") or []} - waits
    if waits or not accepted and not refused:  # a limit or a pause: later, not every minute
        core.kv_set("continue_selected:after", now() + CONTINUE_PAUSE_SEC)
    with core.db() as db:
        for t in rows:
            if t["job_id"] in accepted | refused:
                _continued(db, t)
    return {"continued": sorted(accepted, key=ids.index), "waiting": len(waits)}


def _continued(db, task: dict) -> None:
    db.execute("UPDATE application_tasks SET result=? WHERE id=?",
               (json.dumps({**json.loads(task["result"]), "continue": False}), task["id"]))


def run_timeout_sec(profile: dict, routes: list[dict]) -> str:
    """How long the launcher lets this run live: every job's own limit (a board job may go on to the employer's form),
    the pauses between jobs, the owner's waiting time and a margin. Each job is ended by its own clock long before."""
    delay = max(0, min(300, float((profile.get("limits") or {}).get("delay_between_jobs_sec") or 0)))
    career = job_time_limit_sec(profile, "career")
    jobs = sum(job_time_limit_sec(profile, r["application_method"]) + (career if r["application_method"] != "career" else 0) + delay + 30
               for r in routes)
    return str(int(max(2700, jobs + OWNER_WAIT_BUDGET_SEC + 900)))


def enqueue(profile: dict, ids: list[int], dry: bool, fresh_preview: bool = False, owner_retry: bool = False,
            by_owner: bool = False) -> dict:
    """by_owner: the owner himself chose these jobs now, which ends the hold of an answer he took back."""
    import autopilot
    ids = job_ids(ids)
    dry = dry_mode(dry, profile)
    if type(fresh_preview) is not bool:
        raise ValueError("fresh_preview must be true or false")
    fresh = fresh_preview and dry  # R-41: owner re-test of a preview; never affects a live run
    if autopilot.stopped():
        return {"error": "Applications are paused. Resume them before starting another run."}
    if not Path((profile.get("applicant") or {}).get("resume_path") or "__missing_resume__").is_file():
        return {"error": "Upload your resume before preparing applications."}
    import resume
    if why := resume.problem(profile["applicant"]["resume_path"]):
        return {"error": f"Your saved resume {why}. Upload it again before applying."}
    if not dry:
        allowed, reason = core.live_apply_allowed(profile)
        if not allowed:
            return {"error": "Live applications blocked: " + reason}
    reconcile()
    placeholders = ",".join("?" for _ in ids)
    with core.db() as db:  # the slow part, before the limits are read and before anything is locked
        status_before = dict(tuple(r) for r in db.execute(f"SELECT id,status FROM jobs WHERE id IN ({placeholders})", ids))
        near = _Near(db)
    config = autopilot.cfg(profile)
    limits = profile.get("limits") or {}
    if dry:
        remaining = 100
    else:
        with core.db() as db:
            used = _used_today(db)
        remaining = max(0, core.apply_limits(profile)[0] - used)
    per_platform = core.run_limit(limits.get("max_applies_per_run_per_platform", 5), 5)  # null = no limit
    method_limits = {"career": max(0, int(config.get("career_apply_max_per_run", 3))),
                     "linkedin": per_platform, "naukri": per_platform}
    routes, skipped, counts = [], [], Counter()
    hit_daily_cap = False
    career_open = None  # one answer for the whole selection: nothing it counts can change under the lock
    lane_batches: dict[str, str] = {}
    lane_routes: dict[str, list[dict]] = {}
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if autopilot.stopped():  # STOP pressed while the selection was prepared
            return {"error": "Applications are paused. Resume them before starting another run."}
        near.refresh(db)
        records = {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE id IN ({placeholders})", ids)}
        unknown = [i for i in ids if i not in records]
        if unknown:
            return {"error": "Some selected jobs no longer exist.", "unknown_job_ids": unknown}
        waiting: dict[int, list] = {}  # what he took back and starts again now; it goes on waiting when the job is not started
        for jid in ids:
            job = records[jid]
            reason = ""
            if (by_owner or owner_retry) and not dry and (held := _held(db, job)):
                waiting[jid] = [tuple(r) for r in db.execute("SELECT key,value FROM kv WHERE key IN (SELECT value FROM json_each(?))",
                                                             (json.dumps([f"owner_hold:{h}" for h in held]),))]
                durable.release_hold(db, held)
            if job.get("status") == "skip" and status_before.get(jid) != "skip":
                skipped.append({"job_id": jid, "reason": "This job was skipped while the run was being prepared."})
                continue
            try:
                chosen = route(job)
            except ValueError as exc:
                skipped.append({"job_id": jid, "reason": str(exc)})
                continue
            # An explicit selection may go to phone review. Autopilot's ranking must still skip held jobs.
            reason, extra = job_ineligible_reason(db, job, chosen, config, dry, profile=profile,
                                                  fresh_preview=fresh, allow_phone=True, owner_retry=owner_retry, near=near)
            if reason:
                skipped.append({"job_id": jid, "reason": reason, **extra})
                continue
            if len(routes) >= remaining:
                reason = "The daily application limit has been reached."
                hit_daily_cap = True
            elif counts[chosen["application_method"]] >= method_limits[chosen["application_method"]]:
                reason = "The application limit for this route has been reached for this run."
            elif chosen["application_method"] == "career":
                if career_open is None:
                    career_open = career_cap_available(profile, db, dry)
                if not career_open:
                    reason = "The career application daily cap has been reached."
            if reason:
                if by_owner and not dry:
                    rc = ("daily_cap" if hit_daily_cap and "daily application limit" in reason
                          else "career_cap" if "career application daily cap" in reason
                          else "run_limit")
                    existing = db.execute(
                        "SELECT state,by_owner,dry_run,result FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1",
                        (jid,),
                    ).fetchone()
                    already_waiting = bool(
                        existing and existing["state"] == "cancelled" and existing["by_owner"] and not existing["dry_run"]
                        and '"continue": true' in (existing["result"] or "")
                    )
                    if not already_waiting:
                        now = core.now_iso()
                        db.execute(
                            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
                            "created_at,updated_at,by_owner,result) VALUES(?,?,?,?,0,'cancelled',?,?,?,1,?)",
                            (uuid.uuid4().hex, jid, chosen["application_method"], chosen["target_url"],
                             job.get("status") or "new", now, now,
                             json.dumps({"status": "cancelled", "reason_code": rc, "submission_attempted": False,
                                         "submission_confirmed": False, "continue": True, "reason": reason})),
                        )
                skipped.append({"job_id": jid, "reason": reason, "application_method": chosen["application_method"]})
                continue
            if chosen["application_method"] == "career":
                lane = ("career-1", "career-2", "career-3")[counts["career"] % 3]
            else:
                lane = "board"
            batch_id = lane_batches.setdefault(lane, uuid.uuid4().hex)
            now = core.now_iso()
            if owner_retry:
                db.execute("DELETE FROM kv WHERE key IN (?, ?)", (
                    _hold_key(chosen["application_method"], chosen["target_url"], dry),
                    _retry_key(chosen["application_method"], chosen["target_url"], dry),
                ))
            task = db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,by_owner) VALUES(?,?,?,?,?,'queued',?,?,?,1)",
                              (batch_id, jid, chosen["application_method"], chosen["target_url"], int(dry), job.get("status") or "new", now, now))
            near.add(task.lastrowid, job, chosen["target_url"])
            if not dry:
                db.execute("UPDATE jobs SET status='queued',updated_at=? WHERE id=?", (now, jid))
            routes.append(chosen)
            lane_routes.setdefault(lane, []).append(chosen)
            counts[chosen["application_method"]] += 1
            waiting.pop(jid, None)
        for rows in waiting.values():
            db.executemany("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", rows)
    if not routes:
        out = {"error": "None of the selected jobs is ready for a new application run.", "jobs": 0, "skipped": skipped}
        if not dry and remaining == 0 and hit_daily_cap:
            out["notice"] = core.notify_daily_cap(profile)
        return out
    active_lanes = [lane for lane in LANE_ORDER if lane in lane_routes]
    multi_lane = len(active_lanes) > 1
    env = {"PYTHONUNBUFFERED": "1", "DISPLAY": os.environ.get("DISPLAY", ":0")}
    started = []
    last_exc = None
    for lane in active_lanes:
        batch_id = lane_batches[lane]
        l_routes = lane_routes[lane]
        if lane == "board":
            l_routes = [r for _, r in sorted(enumerate(l_routes), key=lambda item: (item[1]["application_method"], item[0]))]
        params = {"task_id": batch_id, "lane": lane}  # every batch, so its company fallback has its own profile
        if fresh:
            params["fresh_preview"] = True
        if lane == "board" and counts["career"]:
            # L12: career_apply_max_per_run is the selection's budget; the company lanes already hold these slots.
            params["career_reserved"] = counts["career"]
        lane_env = {**env, "JOBHUB_RUN_TIMEOUT": run_timeout_sec(profile, l_routes)}
        spawn_args = {"task_id": batch_id, "lane": lane, "job_ids": [r["job_id"] for r in l_routes], "dry_run": dry}
        try:
            lane_resp = core.spawn(
                "applications-selected",
                [core.PY, str(core.ROOT / "hub" / "selected_apply.py"), json.dumps(params)],
                core.ROOT, lane_env, dry, spawn_args,
            )
        except Exception as exc:
            last_exc = exc
            with core.db() as db:
                for chosen in l_routes:
                    row = db.execute("SELECT previous_status FROM application_tasks WHERE batch_id=? AND job_id=?",
                                     (batch_id, chosen["job_id"])).fetchone()
                    if not dry and row:
                        db.execute("UPDATE jobs SET status=? WHERE id=? AND status='queued'", (row[0], chosen["job_id"]))
                db.execute("UPDATE application_tasks SET state='failed',result=?,updated_at=? WHERE batch_id=?",
                           (json.dumps({"status": "error", "reason": "The application worker could not start."}),
                            core.now_iso(), batch_id))
            # C1: this lane did not start; every one of its jobs is reported, none counts as started.
            skipped.extend({"job_id": chosen["job_id"], "application_method": chosen["application_method"],
                            "reason": "The application worker could not start; nothing was sent. Retry this job."}
                           for chosen in l_routes)
            continue
        if lane_resp.get("not_started"):
            # N19: the dispatcher cancelled (STOP) or refused this run before it started; nothing was sent.
            reason = lane_resp.get("reason") or "The application run did not start; nothing was sent."
            with core.db() as db:
                for chosen in l_routes:
                    row = db.execute("SELECT previous_status FROM application_tasks WHERE batch_id=? AND job_id=?",
                                     (batch_id, chosen["job_id"])).fetchone()
                    if not dry and row:
                        db.execute("UPDATE jobs SET status=? WHERE id=? AND status='queued'", (row[0], chosen["job_id"]))
                db.execute("UPDATE application_tasks SET run_id=?,state='cancelled',result=?,updated_at=? "
                           "WHERE batch_id=? AND state='queued'",
                           (lane_resp.get("run_id"), json.dumps({"status": "cancelled", "reason": reason,
                                                                 "submission_confirmed": False}),
                            core.now_iso(), batch_id))
            skipped.extend({"job_id": chosen["job_id"], "application_method": chosen["application_method"],
                            "reason": reason} for chosen in l_routes)
            continue
        with core.db() as db:
            db.execute("UPDATE application_tasks SET run_id=? WHERE batch_id=?", (lane_resp["run_id"], batch_id))
        started.append((lane, batch_id, l_routes, lane_resp))
    if not started:
        if last_exc is not None:
            raise last_exc
        return {"error": "The application run did not start; nothing was sent.", "jobs": 0, "skipped": skipped}
    _, first_batch_id, _, first_resp = started[0]
    started_job_ids = {r["job_id"] for _, _, l_routes, _ in started for r in l_routes}
    final_routes = routes if len(started) == len(active_lanes) else [r for r in routes if r["job_id"] in started_job_ids]
    response = dict(first_resp)
    response.update(task_id=first_batch_id, jobs=len(final_routes), routes=final_routes, skipped=skipped, dry_run=dry,
                    # C2: each accepted job -> the run id of its own lane (run_id stays the first lane's).
                    job_run_ids={str(r["job_id"]): lane_resp["run_id"]
                                 for _, _, l_routes, lane_resp in started for r in l_routes},
                    note=("Previewing the selected application forms; nothing will be submitted." if dry else
                          "Applying only to the selected postings. Items needing your input will appear in Review."))
    if multi_lane:
        response["lanes"] = [
            {"lane": lane, "run_id": lane_resp["run_id"], "task_id": batch_id, "jobs": len(l_routes)}
            for lane, batch_id, l_routes, lane_resp in started
        ]
        response["run_ids"] = [lane_resp["run_id"] for _, _, _, lane_resp in started]
    return response


def _safe_owner_years():
    import composer
    try:
        profile = core.load_profile() or {}
    except Exception:  # noqa: BLE001 - minimal test environments may have no profile
        return None
    years = composer.candidate_experience_years(profile)
    if years is not None:
        return years
    applicant = profile.get("applicant") or {}
    raw = applicant.get("experience_years")
    raw_empty = raw is None or str(raw).strip().lower() in composer.EMPTY_YEARS
    resume_path = applicant.get("resume_path")
    if raw_empty and resume_path:
        try:
            if Path(resume_path).is_file():
                return composer.estimate_resume_years(composer.resume_text(resume_path))
        except Exception:  # noqa: BLE001 - unreadable resume must not fail job listing
            return None
    return None


def attach_experience(jobs: list[dict], descriptions: dict[int, str] | None = None) -> list[dict]:
    """Attach parsed JD experience requirement and owner comparison to each job dict."""
    if not jobs:
        return jobs
    import composer
    owner_years = _safe_owner_years()
    for job in jobs:
        jid = job.get("id") if job.get("id") is not None else job.get("job_id")
        raw_desc = job.get("description")
        if raw_desc is None and descriptions is not None:
            raw_desc = descriptions.get(jid, "")
        desc = str(raw_desc or "")
        if desc.strip():
            clean_desc, _ = composer.sanitize_posting(desc)
            exp = composer.parse_experience(clean_desc)
        else:
            exp = {"min_years": None, "max_years": None, "label": ""}
        job["experience"] = {
            "min_years": exp["min_years"],
            "max_years": exp["max_years"],
            "label": exp["label"],
            "owner_years": owner_years,
            "text": composer.experience_summary(exp, owner_years),
        }
    return jobs


_RETRY_PROMISE_RX = re.compile(r"\s*(?:It will be retried in the next run|It is tried again in the next run|It is tried again later|"
                              r"It is not tried again by itself)\b.*$", re.S)


def _owner_requests() -> dict[str, dict]:
    """{run id: the request a form of that run waits for right now}."""
    import attention
    return {str(r["run_id"]): r for r in reversed(attention.pending()) if r.get("run_id")}


def waiting_for(db, task: dict, requests: dict | None = None) -> dict | None:
    """What a job in progress waits for, in words: {kind, text, job_id?, position?}. None while the app works on it."""
    if task["state"] == "running":
        ask = (requests or {}).get(str(task["run_id"] or ""))
        if not ask:
            return None
        site = ask.get("site") or "the site"
        kind, text = {"login": ("your_sign_in", f"Waits until you sign in at {site}."),
                      "human_check": ("your_check", f"Waits until you do the human check at {site}."),
                      "otp": ("your_code", f"Waits for the code {site} sent you."),
                      }.get(ask["kind"], ("your_answer", f"Waits for your answer: {' '.join(str(ask['reason'] or '').split())[:160]}"))
        return {"kind": kind, "text": text, "attention_id": ask["id"]}
    if task["state"] != "queued":
        return None
    place = db.execute("SELECT COUNT(*) FROM run_queue WHERE n<=(SELECT n FROM run_queue WHERE id=?)", (task["run_id"],)).fetchone()[0]
    if place:
        return {"kind": "queue", "position": place, "text": "Waits for a free browser. " + (
            "It is next." if place == 1 else f"{place - 1} other run{'s are' if place > 2 else ' is'} ahead of it.")}
    other = db.execute("SELECT t.job_id,j.title,j.company FROM application_tasks t JOIN jobs j ON j.id=t.job_id "
                       "WHERE t.batch_id=? AND t.state='running'", (task["batch_id"],)).fetchone()
    ahead = db.execute("SELECT COUNT(*) FROM application_tasks WHERE batch_id=? AND state='queued' AND (method<? OR method=? AND id<?)",
                       (task["batch_id"], task["method"], task["method"], task["id"])).fetchone()[0]
    if other:
        more = f" {ahead} more job{'s are' if ahead > 1 else ' is'} before it." if ahead else ""
        return {"kind": "other_job", "job_id": other["job_id"], "position": ahead + 1,
                "text": f"Waits until the app is done with {other['title']} at {other['company']}.{more}"}
    return {"kind": "starting", "text": "Starts in a moment."}


def _undo_offer(db, job_id: int) -> dict | None:
    """The owner's last answer about this job, while it can still be taken back."""
    tap = durable.last_tap(db, job_id) or old_tap(db, job_id)
    if not tap or durable.cannot_take_back(db, job_id, tap):
        return None
    return {"action": tap["action"], "at": tap["at"],
            "label": 'Undo "applied"' if tap["action"] == "applied" else 'Undo "not sent"'}


OWNER_MARK = "Marked applied by owner in review inbox"


def old_tap(db, job_id: int) -> dict | None:
    """An answer given before taps were recorded, read back from the rows it left. None when they do not prove one."""
    task = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not task or not job:
        return None
    result = _parse_task_result(task["result"])
    changed = {}
    if task["state"] in ("already_applied", "reviewed_not_submitted") and result.get("reviewed_by") == "user":
        before, action = result.get("previous_outcome"), "applied" if task["state"] == "already_applied" else "not_sent"
        if not isinstance(before, dict) or not before or action == "not_sent" and job["status"] not in STILL_WANTED:
            return None
        state, url, at = before.get("state") or "form_unconfirmed", task["target_url"], result.get("reviewed_at") or task["updated_at"]
        job_after = "applied" if action == "applied" else job["status"]
    elif (task["state"] == "applied" and result.get("submission_confirmed") is not True and result.get("status") != "applied"
          and OWNER_MARK in str(job["reason"] or "")):
        before, action, url, at, job_after = result, "applied", job["url"], task["updated_at"], "applied"
        state = result.get("state") or result_state(result) if result.get("status") else "form_unconfirmed"
    else:
        return None
    if state in ("applied", "already_applied", *ACTIVE):
        return None
    maybe = state == "form_unconfirmed" or before.get("submission_attempted") is not False
    status = "form_unconfirmed" if maybe else (
        task["previous_status"] if task["previous_status"] not in ("queued", "running", "form_unconfirmed") else "scored")
    row = db.execute("SELECT platform,title,company,location,status,at FROM applications WHERE url=?", (url,)).fetchone()
    shown = dict(row) if row else None
    # A practice run may be the last attempt while an older real one is still open: the record belongs to that one.
    older = [r for r in db.execute("SELECT state,result FROM application_tasks WHERE job_id=? AND dry_run=0 AND id<>?", (job_id, task["id"]))
             if r["state"] in ("form_unconfirmed", "applied", "already_applied") or _parse_task_result(r["result"]).get("submission_attempted") is True
             or isinstance(_parse_task_result(r["result"]).get("previous_outcome"), dict)]
    open_row = {"platform": task["method"], "title": job["title"], "company": job["company"], "location": job["location"],
                "at": task["created_at"], **(shown or {}), "status": "unconfirmed"} if maybe and not task["dry_run"] or shown and older else None
    if shown and shown["status"] == "applied" and (result.get("reviewed_by") == "user" or str(shown["at"] or "") < str(at or "")):
        open_row = shown  # it was recorded as applied before his answer, which changed nothing about it
    changed["jobs"] = {str(job_id): [{"status": status, "reason": str(before.get("reason") or "")[:300]},
                                     {"status": job_after, "reason": job["reason"]}]}
    changed["application_tasks"] = {str(task["id"]): [
        {"state": state, "result": json.dumps(before), "updated_at": task["updated_at"]}, {"state": task["state"]}]}
    changed["applications"] = {url: [open_row, shown]}
    return {"action": action, "at": at, "task": task["id"], "changed": changed}


def decorate(jobs: list[dict]) -> list[dict]:
    if not jobs:
        return jobs
    ids = [j["id"] for j in jobs]
    placeholders = ",".join("?" for _ in ids)
    with core.db() as db:
        rows = [dict(r) for r in db.execute(f"SELECT * FROM application_tasks WHERE job_id IN ({placeholders}) ORDER BY id", ids)]
        copies = elsewhere(db, jobs)
        descs = {r["id"]: r["description"] or "" for r in db.execute(f"SELECT id, description FROM jobs WHERE id IN ({placeholders})", ids)}
    latest = {r["job_id"]: r for r in rows}
    _say_what_waits(jobs, latest)
    for job in jobs:
        task = latest.get(job["id"])
        if job["id"] in copies and job.get("status") != "applied":
            job["duplicate_of"] = copies[job["id"]]
        if job.get("status") == "closed":
            job["application_state"] = "closed"
        elif job.get("status") == "skip" and (not task or task["state"] == "cancelled"):
            job["application_state"] = "skip"
            if task:
                job.update(application_task_id=task["id"], application_method=task["method"],
                           active_run_id=None,
                           application_outcome=json.loads(task["result"] or "{}"),
                           application_dry_run=bool(task["dry_run"]))
            else:
                try:
                    job["application_method"] = route(job)["application_method"]
                except ValueError as error:
                    job["application_method"] = None
                    job["route_issue"] = str(error)
            job["display"] = core.application_display("skip", url=job.get("apply_url") or job.get("url") or "")
            continue
        elif task:
            job.update(application_task_id=task["id"], application_method=task["method"], application_state=task["state"],
                       active_run_id=task["run_id"] if task["state"] in ACTIVE else None,
                       application_outcome=json.loads(task["result"] or "{}"), application_dry_run=bool(task["dry_run"]))
            # B46: the same state, label and next action Review and Runs show for this task.
            job["display"] = core.application_display(task["state"], job["application_outcome"], url=task["target_url"] or "")
            if (again := job.get("retry")) and task["state"] == "retryable":
                outcome = job["application_outcome"]
                if outcome.get("reason_code") in (ANSWERS_READY, durable.INTERRUPTED, "form_not_loaded"):  # stored words may promise too much
                    outcome["reason"] = _RETRY_PROMISE_RX.sub("", str(outcome.get("reason") or "")) + " " + again["text"]
                if not again["automatic"]:
                    job["display"].update(label="Not retried by itself", **({} if again["possible"] else {"action": "view_reason"}))
            if (job["display"]["action"] == "open_site"
                    and (page := advertised_employer_page(task["method"], job["application_outcome"], job.get("url") or ""))):
                job["display"]["url"] = page
            continue
        else:
            try:
                job["application_method"] = route(job)["application_method"]
            except ValueError as error:
                job["application_method"] = None
                job["route_issue"] = str(error)
        outcome = job.get("application_outcome")
        raw_state = job.get("application_state") or job.get("status") or ""
        # Without an application_tasks row, jobs.status='queued' means waiting for the send window, not Applying.
        display_state = "ready" if raw_state == "queued" else raw_state
        job["display"] = core.application_display(display_state,
                                                  outcome if isinstance(outcome, dict) else {},
                                                  url=job.get("apply_url") or job.get("url") or "")
    attach_experience(jobs, descs)
    return jobs


def _say_what_waits(jobs: list[dict], latest: dict) -> None:
    """waiting_for, retry, undo and stopped of each job. Read once for the whole list; only the few jobs that need it."""
    active = [t for t in latest.values() if t["state"] in ACTIVE]
    stuck = [j for j in jobs if (t := latest.get(j["id"])) and t["state"] == "retryable" and not t["dry_run"]]
    requests = _owner_requests() if any(t["state"] == "running" for t in active) else {}
    profile = config = None
    if stuck:
        import autopilot
        profile = core.load_profile()
        config = autopilot.cfg(profile)
    with core.db() as db:
        for t in active:
            if waits := waiting_for(db, t, requests):
                next(j for j in jobs if j["id"] == t["job_id"])["waiting_for"] = waits
        near = _Near(db) if len(stuck) > 3 else None
        for job in stuck:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
            job["retry"] = again = retry_outlook(db, dict(row), profile=profile, config=config, near=near)
            if again.get("waiting"):
                job["waiting_for"] = {"kind": "pause", "text": again["text"]}
        for job in jobs:
            task = latest.get(job["id"])
            if job.get("status") == "applied" or task and task["state"] in ("applied", "already_applied", "reviewed_not_submitted"):
                if offer := _undo_offer(db, job["id"]):
                    job["undo"] = offer
            elif job.get("status") in STILL_WANTED and _held(db, job):
                job["waiting_for"] = {"kind": "your_choice", "text": durable.HOLD_REASON}
            if task and '"stopped"' in (task["result"] or "") and (note := _parse_task_result(task["result"]).get("stopped")):
                job["stopped"] = note


def review(job_id: int, task_id: int, outcome: str, note: str = "") -> dict:
    """Record the user's inspection of an uncertain attempt; never submit or retry."""
    job_ids([job_id])
    if type(task_id) is not int or task_id <= 0:
        raise ValueError("task_id must be the latest application_task_id")
    if outcome not in ("applied", "not_submitted"):
        raise ValueError("Choose applied or not_submitted after checking the original posting")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("The review note must be text of at most 2000 characters")
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        task = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not task or not job or task["id"] != task_id:
            raise ValueError("The application changed. Refresh and review its latest result.")
        prior = json.loads(task["result"] or "{}")
        if task["state"] != "form_unconfirmed" and not (
                task["state"] == "needs_review" and prior.get("submission_attempted") is not False) and not (
                not task["dry_run"] and task["state"] not in ACTIVE and prior.get("submission_attempted") is True
                and task["state"] not in ("applied", "already_applied", "reviewed_not_submitted")):
            raise ValueError("Only a completed attempt with an uncertain outcome can be reviewed")
        if db.execute("SELECT 1 FROM application_tasks WHERE target_url=? AND state IN ('queued','running')", (task["target_url"],)).fetchone():
            raise ValueError("Wait for the active application attempt to finish before reviewing it")
        history = _matching_history(db, dict(job), task["target_url"])
        if outcome == "not_submitted" and any(row["status"] in ("applied", "already_applied") for row in history):
            raise ValueError("A confirmed application is already recorded; it cannot be cleared by this review")
        now = core.now_iso()
        previous = json.loads(task["result"] or "{}")
        state = "already_applied" if outcome == "applied" else "reviewed_not_submitted"
        reason = ("You confirmed an existing application on the employer site." if outcome == "applied" else
                  "You confirmed that nothing was submitted. A new application can be reviewed and started separately.")
        result = {"status": state, "reason": reason, "submission_attempted": False, "submission_confirmed": False,
                  "reviewed_by": "user", "reviewed_at": now, "review_note": note.strip(), "previous_outcome": previous,
                  "job_id": job_id, "application_method": task["method"], "dry_run": bool(task["dry_run"])}
        with durable.owner_tap(db, job_id, "applied" if outcome == "applied" else "not_sent", urls=[r["url"] for r in history]):
            if outcome == "applied":
                # Never the date of this review. N4: the row keeps the date of the live attempt (an existing unconfirmed
                # row keeps its own; else the time the task recorded its uncertain outcome), so the attempt still holds
                # its daily slot (_uncertain_sql); a preview has no submission date to keep.
                at = now if task["dry_run"] else task["updated_at"]
                db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,'already_applied',?) "
                           "ON CONFLICT(url) DO UPDATE SET status=CASE WHEN applications.status='applied' THEN 'applied' ELSE 'already_applied' END",
                           (task["method"], job["title"], job["company"], job["location"], task["target_url"], at))
                job_status = "applied"
            else:
                db.executemany("DELETE FROM applications WHERE url=? AND status='unconfirmed'",
                               [(row["url"],) for row in history if row["status"] == "unconfirmed"])
                job_status = task["previous_status"] if task["previous_status"] not in ("queued", "running", "form_unconfirmed") else "scored"
            db.execute("UPDATE jobs SET status=?,reason=?,updated_at=? WHERE id=?", (job_status, reason, now, job_id))
            db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=?", (state, json.dumps(result), now, task_id))
    return {"reviewed": True, "job_id": job_id, "application_task_id": task_id, "application_state": state,
            "can_start_new_application": outcome == "not_submitted", "note": reason}


def executor_profile_dir(method: str, lane: str = "") -> Path:
    """Return the browser user-data directory for `method` and `lane`.
    Two browsers never share a user-data directory: career-1 uses .profiles/career, career-2 .profiles/career-2, career-3 .profiles/career-3, and a
    company-site fallback of the board lane (a LinkedIn or Naukri job that turns out to apply on the employer's site)
    uses .profiles/career-board, so it cannot collide with a company lane running at the same time."""
    lane = (lane or "").strip().lower()
    name = method
    if method == "career":
        name = {"career-2": "career-2", "career-3": "career-3", "board": "career-board"}.get(lane, "career")
    return core.ROOT / ".profiles" / name


def _log_browser_launch_failure(exc: BaseException) -> None:
    """Sanitized diagnostic for a browser that failed to start twice: exception type + first line, redacted."""
    import keys
    text = str(exc or "").strip()
    first = text.splitlines()[0] if text else ""
    msg = f"{type(exc).__name__}: {first}".strip()
    msg = re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1<redacted>@", msg)
    safe = keys.redact(core.redact(core.redact_url(msg)))
    print(f"[browser_start] {safe[:180]}", flush=True)


class BrowserExecutor:
    """One saved platform context at a time; close it before switching platforms."""
    def __init__(self, profile: dict, lane: str = ""):
        self.profile = profile
        self.lane = (lane or "").strip().lower()
        self.playwright = self.context = None
        self.method = None

    def close(self):
        try:
            if self.context is not None:
                self.context.close()
        finally:
            self.context = None
            if self.playwright is not None:
                self.playwright.stop()
                self.playwright = None

    def abandon(self):
        """After a timeout the browser state is unknown: drop it so the next job starts fresh."""
        try:
            with job_deadline(30):
                self.close()
        except (Exception, JobTimedOut):
            pass  # leftover browser processes are stopped with the launcher's process tree
        self.context = self.playwright = self.method = None

    def _context_alive(self) -> bool:
        if self.context is None:
            return False
        new_page = getattr(self.context, "new_page", None)
        if not callable(new_page):
            return True
        try:
            probe = new_page()
        except Exception:  # noqa: BLE001 - dead browser context must be replaced
            return False
        if hasattr(probe, "close"):
            try:
                probe.close()
            except Exception:  # noqa: BLE001 - closing a probe tab must not discard a live context
                pass
        return True

    def __call__(self, job: dict, method: str, dry: bool) -> dict:
        import attention
        import ats_preflight
        import browser_runtime
        import career_apply
        import composer
        import form_qa
        import login_helper
        if method == "career":
            preflight = ats_preflight.check(job.get("url", ""))
            if preflight["state"] == "unavailable":
                return {"status": "no_form", "reason_code": "posting_unavailable", "reason": "The public ATS no longer returns this posting. Review the employer link before retrying.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
        if method in ("linkedin", "naukri"):
            report_stage(job, "session_check")
            if self.context is not None and self.method == method:
                try:
                    cookies = self.context.cookies([f"https://www.{method}.com/"])
                    signed_in = any(c.get("name") in login_helper.SIGNED_IN[method] and c.get("value") and
                                    (c.get("expires", -1) <= 0 or c["expires"] > time.time()) for c in cookies)
                except Exception:  # the browser died, which says nothing about the sign-in: start a fresh one below
                    try:
                        self.close()
                    except Exception:  # noqa: BLE001 - it was already gone
                        self.context = self.playwright = None
                    self.method = None
                    signed_in = True
            else:
                store = core.ROOT / ".profiles" / method
                signed_in = (login_helper.has_cookie(store, login_helper.SIGNED_IN[method])
                             or login_helper.cookie_state(store, login_helper.SIGNED_IN[method]) == "unreadable")
            if not signed_in:
                return {"status": "login", "reason": f"Link or refresh your {method.title()} account, then retry this posting.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
        if self.context is None or self.method != method or not self._context_alive():
            report_stage(job, "browser_start")
            if self.context is not None:
                try:
                    self.context.close()
                except Exception:  # noqa: BLE001 - a dead context is dropped anyway
                    pass
                self.context = None
                self.method = None
            if self.playwright is None:
                from playwright.sync_api import sync_playwright
                self.playwright = sync_playwright().start()
            profile_dir = executor_profile_dir(method, self.lane)
            profile_dir.mkdir(parents=True, exist_ok=True)
            headless = (not os.environ.get("DISPLAY")) if method == "naukri" else not (attention.available(self.profile) and not dry)

            def _launch_persistent() -> object:
                return self.playwright.chromium.launch_persistent_context(
                    str(profile_dir), executable_path=browser_runtime.executable(self.playwright),
                    headless=headless,
                    viewport={"width": 1280, "height": 780 if not headless else 900},
                    locale="en-IN", accept_downloads=False,
                    args=browser_runtime.launch_args(method, visible=not headless))

            try:
                # Keep dispatcher and scheduler sweeps out until Chromium owns the profile.
                with core.profile_lock(profile_dir.resolve()):
                    core.clear_stale_browser_locks(profile_dir)
                    login_helper.keep_session(method, profile_dir)
                    try:
                        self.context = _launch_persistent()
                    except Exception:
                        core.clear_stale_browser_locks(profile_dir)
                        self.context = _launch_persistent()
            except Exception as exc:
                _log_browser_launch_failure(exc)
                return {"status": "error", "reason_code": "browser_start_failed",
                        "reason": f"The browser could not start ({type(exc).__name__}). Check Chromium installation and close any other window using this account.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
            self.context.set_default_timeout(15000)
            self.context.set_default_navigation_timeout(45000)
            self.method = method
            if method == "career" and not dry:
                try:
                    import career_sessions
                    career_sessions.load_into(self.context)
                except Exception as exc:  # noqa: BLE001 - cookie sharing must never break applying
                    print(f"[career_sessions] load failed: {type(exc).__name__}", flush=True)
        resume_path = (self.profile.get("applicant") or {}).get("resume_path", "")
        facts = career_apply.facts(self.profile, composer.resume_text(resume_path))
        aliases = form_qa.greenhouse_company_aliases(job)
        facts["qa"] = form_qa.answers(
            company=job.get("company", ""), aliases=aliases,
            location=job.get("location", ""))
        facts["qa_context"] = form_qa.answer_contexts(
            company=job.get("company", ""), aliases=aliases,
            location=job.get("location", ""))
        facts["cover_note"] = career_apply.tailored_cover(facts, job)
        before = list(getattr(self.context, "pages", None) or [])
        result = career_apply.apply_one(
            self.context, job, facts, dry, career_apply.make_asker(facts, job),
            human=None if dry else career_apply.make_human(self.profile, job),
            account=career_apply.make_account(self.profile, facts, job) if method == "career" and not dry else None,
            ask_user=None if dry else career_apply.make_user_asker(self.profile, job), platform=method)
        result["application_method"] = method
        if method == "career" and not dry:
            try:
                import career_sessions
                import site_accounts
                if result.get("submission_confirmed") is True:
                    site_accounts.note_application(result.get("verified_url") or result.get("url") or job.get("url") or "")
                career_sessions.save_from(
                    self.context,
                    result.get("verified_url") or result.get("url") or job.get("url") or "",
                )
            except Exception as exc:  # noqa: BLE001 - cookie sharing must never drop an outcome
                print(f"[career_sessions] save failed: {type(exc).__name__}", flush=True)
        self._retire_if_tab_left(before)
        return result

    def _retire_if_tab_left(self, before: list) -> None:
        """N17: close the tabs this job left open (each wait bounded). A tab whose close was lost would stay in this
        long-lived context and pile up job after job: retire the context instead, so the next job opens a fresh one.
        The context close runs inside the job's own deadline; abandon() bounds it if that fires."""
        import career_apply_browser
        left = [p for p in list(getattr(self.context, "pages", None) or []) if p not in before]
        if all([career_apply_browser._close_page(p) for p in left]):
            return
        try:
            self.context.close()
        except Exception:  # noqa: BLE001 - a broken context is dropped all the same
            pass
        finally:
            self.context = self.method = None


def _naukri_preview_employer_route(db, task: dict, job: dict, config: dict, career_started: int, dry: bool) -> str:
    """X-01: a Naukri preview never opens a browser on Naukri. If this same job now has a verified employer link that
    route() accepts, move the task to the employer (career) path and return its URL; otherwise return ""."""
    import autopilot
    current = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
    if not current or not config.get("career_apply", True) or career_started >= int(config["career_apply_max_per_run"]):
        return ""
    try:
        chosen = route(dict(current))
    except ValueError:
        return ""
    target = chosen["target_url"]
    if (chosen["application_method"] != "career" or autopilot.stopped()
            or active_task(db, job, target, task_id=task["id"])
            or _submission_guard(db, {**dict(current), "board_url": job["board_url"]}, target, task_id=task["id"])
            or retry_reason(db, "career", target, dry)):
        return ""
    db.execute("UPDATE application_tasks SET method='career',target_url=?,updated_at=? WHERE id=?",
               (target, core.now_iso(), task["id"]))
    return target


def _owner_stop(db, task: dict) -> dict | None:
    """The outcome of a job the owner decided about after this task was made: Skip and Mark applied always win until
    something was sent. Read when a task is claimed, before the page is acted on, and when its result is saved."""
    decided = durable.decision(db, task["job_id"], task["id"])
    if not decided:
        return None
    reason = ("You skipped this job, so nothing was sent." if decided == "skip" else
              "You marked this job as applied, so the app did not apply again.")
    return {"status": "cancelled", "reason_code": "owner_decided", "reason": reason, "submission_attempted": False,
            "submission_confirmed": False}


def _before_acting(job: dict, task: dict, stage: str) -> None:
    """Every stage of a live attempt is stored before the browser goes on. The first look at the form ends "nothing was
    sent for certain"; before a click the owner's decision is read in the same write that says Submit is being pressed."""
    if task["dry_run"]:
        return
    if stage == "form_scan":
        job["_attempted_at_scan"] = _tried(job)  # an earlier step of this form may already have sent something
    reached = job.get("_stored_stage") not in (None, *_PRE_FORM_STAGES)
    if reached and stage in _PRE_FORM_STAGES:
        return  # never back to "nothing was sent"
    # Nothing was sent up to here, and the next step may be the first to send. A stored apply_click that was no try is
    # the button that only opens the form: what follows must be stored too, or the record would go on saying so.
    clean = (stage not in _PRE_FORM_STAGES and not job.get("_attempted_at_scan")
             and (job.get("_stored_stage") in (None, *_NOTHING_SENT_STAGES, "form_scan", "waiting")
                  or job.get("_stored_stage") == "apply_click" and not job.get("_stored_tried")))
    if clean or stage != job.get("_stored_stage") or _tried(job):
        _store_stage(job, stage, must=clean, unless=(lambda db: _owner_stop(db, task)) if clean else None)


def _interrupted(db, task: dict) -> tuple[str, dict]:
    """(state, result) of a live task whose run ended without saving one. What the task stored before each step decides:
    before the form, at a sign-in, or while the form waited for the owner, nothing was sent; "apply_click" that was no try
    only opened the form, and "filling" says that no press sent anything. A task without a stage (older version) or
    past the first look at the form may have been sent and is never retried by itself."""
    kept = durable.attempt(task.get("stage"))
    stage = str((kept or {}).get("stage") or "")
    tried = durable.may_be_sent(kept)
    row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
    again = retry_outlook(db, dict(row), task_id=task["id"]) if row and kept and not tried else {}
    if kept and not tried and stage == "waiting":
        waiting = kept.get("waiting") if isinstance(kept.get("waiting"), dict) else {}
        if row and waiting.get("_awaiting_answer"):
            result = timeout_outcome({**dict(row), **waiting}, 0, False, task["method"])
            result["reason"] = (f'The run ended while the form waited for your answer to '
                                f'"{result["missing_fields"][0]["label"][:160]}". Nothing was sent. Answer it in the app'
                                + ("; the job is then tried again." if again.get("automatic") else f". {again.get('text')}"))
            return "requires_input", result
    if kept and not tried and stage in ("claimed", "waiting", "apply_click", *_NOTHING_SENT_STAGES):
        before = db.execute("SELECT COUNT(*) FROM application_tasks WHERE job_id=? AND id<>? AND dry_run=0 AND result LIKE ?",
                            (task["job_id"], task["id"], f'%"reason_code": "{durable.INTERRUPTED}"%')).fetchone()[0]
        return "retryable", {"status": "error", "reason_code": durable.INTERRUPTED, "interrupted": before + 1,
                             "submission_attempted": False, "submission_confirmed": False, "last_stage": stage,
                             "reason": {"waiting": "The run ended while the site waited for you. Nothing was sent. ",
                                        "sign_in": "The run ended while the site asked for a sign-in. Nothing was sent. ",
                                        "filling": "The run ended before Submit was pressed. Nothing was sent. "}.get(
                                            stage, "The run ended before this form was opened. Nothing was sent. ") + str(again.get("text") or "")}
    return "needs_review", {"status": "needs_review", "submission_confirmed": False,
                            **({"submission_attempted": True} if tried else {}), **({"last_stage": stage} if stage else {}),
                            "reason": "The run stopped during an application. Check the employer before retrying."}


def _keep_kept_outcome(task: dict) -> bool:
    """A finished attempt whose worker could not save it (durable.keep_outcome): save it now. -> True when it was."""
    import career_apply
    kept = durable.kept_outcome(task["id"])
    if not kept or not isinstance(kept.get("result"), dict) or not kept.get("state"):
        return False
    result, target = kept["result"], str(kept.get("target_url") or task["target_url"])
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("UPDATE application_tasks SET target_url=?,state=?,result=?,updated_at=? WHERE id=? AND state='running'",
                          (target, kept["state"], json.dumps(result), core.now_iso(), task["id"])).rowcount:
            return True  # another process saved it
        row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
        if row and not task["dry_run"]:
            career_apply.record({**dict(row), "url": str(kept.get("url") or target)}, dict(result), False, platform=kept.get("method") or task["method"], db=db)
            db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=? AND status='queued'",
                       (task["previous_status"], core.now_iso(), task["job_id"]))
    durable.drop_outcome(task["id"])
    return True


# ---------------------------------------------------------------- a job that stopped after the owner answered
_SITE_WORDS_RX = re.compile(r'\b(?:site|page|form|employer|linkedin|naukri|indeed) (?:said|says|answered|wrote|shows?|refused)[^"\u201c]{0,40}["\u201c]([^"\u201d]{3,300})["\u201d]', re.I)


def answers_given(run_id: str, since: float, job: dict) -> dict:
    """What the owner did for this job in this run: {"answered": n, "kept": False when one was an ID number}."""
    if not run_id:
        return {"answered": 0, "kept": True}
    import attention
    label = f"{job.get('title') or ''} @ {job.get('company') or ''}"[:200].strip()
    with attention._db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM attention WHERE run_id=? AND created>=? AND (status='done' OR late_answered=1)",
                                           (str(run_id), since - 1))]
    rows = [r for r in rows if r["kind"] in attention.VALUE_KINDS and (r["qtype"] or "") != "captcha"  # a sign-in or a human check is no answer
            and str(r["job"] or "").strip() in ("", label, str(job.get("title") or "").strip())]
    return {"answered": len(rows), "kept": not any(attention._owner_only(r) for r in rows)}


def _stop_options(result: dict, state: str, possible: bool) -> list[str]:
    """What the owner can do now, in the order the app shows it."""
    if state == "closed":
        return ["open_on_phone"]
    if result.get("submission_attempted") is not False:  # it may be there already: a second one must not go out
        return ["open_on_phone", "sent", "not_sent"]
    return [*(["retry"] if possible else []), "open_on_phone", "skip"]


def _stop_note(result: dict, state: str, given: dict, again: dict) -> dict:
    said = str(result.get("site_message") or "").strip()
    if not said and (found := _SITE_WORDS_RX.search(str(result.get("reason") or ""))):
        said = found[1]
    return {"answered": given["answered"], "answers_kept": given["kept"], "site_words": core.redact_url(" ".join(said.split()))[:300],
            "what": core.redact_url(" ".join(str(result.get("reason") or "").split()))[:300] or "The application stopped.",
            "sent": "no" if result.get("submission_attempted") is False else "maybe",
            "options": _stop_options(result, state, bool(again.get("possible"))),
            "retry_blocked": "" if again.get("possible", True) else str(again.get("text") or "")}


def stop_alert(task_id: int, job: dict, result: dict) -> dict:
    """The one message about a job that stopped after his answers. The key makes a second one impossible."""
    note = result["stopped"]
    what = f'The site said: "{note["site_words"][:160]}".' if note["site_words"] else note["what"][:200].rstrip(".") + "."
    n = note["answered"]
    parts = [f"{job.get('company') or 'The employer'}: {what}"]
    if note["sent"] == "maybe":
        parts.append("It may have been sent. Check it before anything else.")
    elif "nothing was sent" not in what.lower():
        parts.append("Nothing was sent.")
    parts.append(f"Your {'answer is' if n == 1 else f'{n} answers are'} kept." if note["answers_kept"] else
                 "Your answers are kept, but an ID number is asked again.")
    words = {"retry": "retry", "open_on_phone": "open it on your phone", "skip": "skip it", "sent": "mark it as sent", "not_sent": "mark it as not sent"}
    can = [words[o] for o in note["options"]]
    parts.append("You can " + (", ".join(can[:-1]) + " or " + can[-1] if len(can) > 1 else can[0]) + ".")
    if note["retry_blocked"]:
        parts.append(note["retry_blocked"])
    return {"key": f"stopped:{task_id}", "title": f"Stopped after your answers: {job.get('title') or 'a job'}"[:120],
            "text": " ".join(parts)[:600], "kind": "review", "job_id": job.get("id") or ""}


def _say_what_is_next(result: dict, job: dict, task: dict, state: str, since: float, profile: dict, config: dict) -> None:
    """Before a live result is saved: a retry is named only when it will happen, and a job that stopped although the
    owner answered carries everything he needs to know. Never raises: the result itself must be saved."""
    if state not in (*REVIEW_STATES, "retryable", "closed"):
        return
    try:
        given = answers_given(task.get("run_id") or os.environ.get("JOBHUB_RUN_ID", ""), since, job)
        if state != "retryable" and not given["answered"]:
            return
        with core.db() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
            again = retry_outlook(db, dict(row), task_id=task["id"], profile=profile, config=config) if row else {}
        if state == "retryable" and result.get("reason_code") == "failed_before_form":
            result["reason"] = f"{result['reason']} {again.get('text') or ''}".strip()
        if given["answered"]:
            result["stopped"] = _stop_note(result, state, given, again)
    except Exception as exc:  # noqa: BLE001
        print(f"stop note skipped: {type(exc).__name__}", flush=True)


NEVER_OPENED_LIMIT = 5  # a page that stays unreachable this often is the job's own fault: it then counts as attempts


def _never_opened(result: dict, task: dict) -> bool:
    """The browser or the site failed before the posting opened, so this says nothing about the job."""
    if result.get("status") != "error" or result.get("submission_attempted") is not False:
        return False
    code, http = result.get("reason_code"), result.get("http_status")
    if not (code in ("browser_start_failed", "failed_before_form", "navigation_stalled", "not_recorded")
            or result.get("network_error") or (code == "http_error" and type(http) is int and http >= 500)):
        return False
    with core.db() as db:
        return db.execute("SELECT COUNT(*) FROM application_tasks WHERE job_id=? AND dry_run=0 AND result LIKE '%\"not_attempted\": true%'",
                          (task["job_id"],)).fetchone()[0] < NEVER_OPENED_LIMIT


def _within(ends: float, fn, *args):
    remaining = ends - time.monotonic()
    if remaining <= 0:
        raise JobTimedOut()
    with job_deadline(remaining):
        return fn(*args)


@durable.patient()
def run(task_id: str, *, profile: dict | None = None, execute=None, emit=print, session_ok=None,
        fresh_preview: bool = False, lane: str = "", career_reserved: int = 0) -> dict:
    """career_reserved: career slots of this selection's run budget that its company lanes hold (L12)."""
    import autopilot
    import career_apply
    if not re.fullmatch(r"[0-9a-f]{32}", task_id or ""):
        raise ValueError("Invalid application task ID")
    if type(career_reserved) is not int or career_reserved < 0:
        raise ValueError("career_reserved must be a non-negative integer")
    profile = profile or core.load_profile()
    with core.db() as db:
        tasks = [dict(r) for r in db.execute("SELECT * FROM application_tasks WHERE batch_id=? ORDER BY method,id", (task_id,))]
    executor = BrowserExecutor(profile, lane=lane) if execute is None else None
    execute = execute or executor
    summary = {"task_id": task_id, "selected": len(tasks), "applied": 0, "already_applied": 0, "previewed": 0,
               "needs_review": 0, "retryable": 0, "closed": 0, "cancelled": 0, "results": [], "held_jobs": []}
    config = autopilot.cfg(profile)
    # Reserve every native career task in this batch before granting fallback
    # slots. A failed or interrupted browser attempt still consumes a slot.
    career_started = sum(task["method"] == "career" for task in tasks) + career_reserved
    native_started = 0
    last_attempt = None
    browser_failures = 0  # in a row: the second one ends the run's browser work, the jobs keep their place
    naukri_denied = (any(t["method"] == "naukri" for t in tasks)
                     and naukri_routes.denial_pause(autopilot.platform_blocked("naukri")))
    limit = job_time_limit_sec(profile)
    if session_ok is None and executor is not None:
        import session_check
        session_ok = session_check.gate
    # Read only the application link in the saved description here. Verification happens
    # outside the DB lock, through the same checks as a board's explicit Apply link.
    employer_links = {}
    if config.get("career_apply", True) and any(t["method"] == "naukri" for t in tasks):
        with core.db() as db:
            for t in tasks:
                if t["method"] != "naukri" or t["state"] != "queued":
                    continue
                row = db.execute("SELECT * FROM jobs WHERE id=?", (t["job_id"],)).fetchone()
                if row and canonical_posting_url(row["url"]) == t["target_url"]:
                    link = naukri_routes.advertised_ats(dict(row))
                    if link:
                        employer_links[t["id"]] = link
    # Check each platform's saved sign-in once, before any browser of this run starts.
    signed_in = {}
    if session_ok is not None and not autopilot.stopped():
        session_tasks = [t for t in tasks if t["state"] == "queued" and t["id"] not in employer_links
                         and not (t["method"] == "naukri" and (t["dry_run"] or naukri_denied))]
        for method in sorted({t["method"] for t in session_tasks} & {"linkedin", "naukri"}):
            for t in session_tasks:
                if t["method"] == method:
                    _emit_progress(emit, t["id"], t["job_id"], method, stage="session_check")
            try:
                signed_in[method] = bool(session_ok(method, profile))
            except Exception:  # noqa: BLE001 - an unchecked session is handled by the per-job cookie check
                signed_in[method] = True
    try:
        for task in tasks:
            dry = bool(task["dry_run"])
            queued_method = task["method"]
            duplicate = None
            with core.db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
                if row and not dry:
                    # L2: another copy of this vacancy runs in another lane, or was queued first: never two submissions.
                    duplicate = _active_vacancy_copy(db, dict(row), task_id=task["id"], earlier_than=task["id"])
                if duplicate:
                    result = {"status": "cancelled", "submission_attempted": False, "submission_confirmed": False,
                              "blocking_job_id": duplicate["id"], "blocking_task_id": duplicate["task_id"],
                              "reason": f"Another copy of this vacancy (job {duplicate['id']}) is being applied to; "
                                        "this copy was skipped as a duplicate.",
                              "job_id": task["job_id"], "application_method": task["method"], "dry_run": dry,
                              "state": "cancelled"}
                    claimed = db.execute("UPDATE application_tasks SET state='cancelled',result=?,updated_at=? WHERE id=? AND state='queued'",
                                         (json.dumps(result), core.now_iso(), task["id"])).rowcount
                    if claimed:
                        db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=? AND status='queued'",
                                   (task["previous_status"], core.now_iso(), task["job_id"]))
                else:
                    claimed = db.execute("UPDATE application_tasks SET state='running',stage='{\"stage\": \"claimed\"}',run_id=CASE WHEN run_id='' THEN ? ELSE run_id END,updated_at=? WHERE id=? AND state='queued'",
                                         (os.environ.get("JOBHUB_RUN_ID", ""), core.now_iso(), task["id"])).rowcount
            if not claimed:
                continue
            if duplicate:
                summary["cancelled"] += 1
                summary["results"].append(result)
                emit("RESULT " + json.dumps(result), flush=True)
                continue
            job = {**dict(row), "board_url": row["url"], "url": task["target_url"], "_task_id": task["id"]} if row else None
            result = None
            phone_only = naukri_denied and task["method"] == "naukri" and task["id"] not in employer_links
            if executor is not None and last_attempt is not None and not phone_only:
                delay = max(0, min(300, float((profile.get("limits") or {}).get("delay_between_jobs_sec") or 0)))
                deadline = last_attempt + delay
                while time.monotonic() < deadline and not autopilot.stopped():
                    time.sleep(max(0, min(0.25, deadline - time.monotonic())))
            this_run_id = task.get("run_id") or os.environ.get("JOBHUB_RUN_ID", "")
            task_started, task_wall = time.monotonic(), time.time()
            if job is not None:
                def _attach_stage_recorder(target_job: dict, _task=task) -> dict:
                    # A new form (the employer's page after the board's): nothing was sent from it yet.
                    for key in ("_stored_stage", "_stored_tried", "_attempted_at_scan", "_apply_progress", "_emitted_stage", "_last_stage",
                                "_more_time"):
                        target_job.pop(key, None)
                    _RUNNING.job = target_job
                    def _record_stage(stage: str, _job=target_job) -> None:
                        if stage not in STAGES:
                            raise ValueError(f"Unknown application stage: {stage!r}")
                        prev = _job.get("_emitted_stage")
                        _job["_last_stage"] = stage
                        _before_acting(_job, _task, stage)
                        if stage not in _PRE_FORM_STAGES and (more := _job.pop("_more_time", 0)):
                            _give_time(more)
                        if prev == stage:
                            return
                        _job["_emitted_stage"] = stage
                        _emit_progress(emit, _task["id"], _task["job_id"], _task["method"], stage=stage)
                    target_job["_emit_stage"] = _record_stage
                    return target_job
                _attach_stage_recorder(job)
            if autopilot.stopped():
                result = {"status": "cancelled", "reason": "Applications were paused before this job started."}
            elif not job:
                result = {"status": "error", "reason": "The selected job was removed."}
            elif mismatch := autopilot.location_mismatch(profile, job):
                result = {"status": "cancelled", "reason": mismatch, "reason_code": "location_mismatch",
                          "submission_attempted": False}
            elif not dry:
                allowed, reason = core.live_apply_allowed(profile)
                if not allowed:
                    result = {"status": "unresolved", "reason": reason}
                else:
                    max_total = core.apply_limits(profile)[0]
                    try:
                        with _cap_guard():
                            core.sync_applications()
                            with core.db() as db:
                                used, _ = _cap_usage(db, exclude_run_id=this_run_id, exclude_batch_id=task_id)
                                if used >= max_total:
                                    db.execute(
                                        "UPDATE application_tasks SET state='cancelled',updated_at=? WHERE id=? AND state='running'",
                                        (core.now_iso(), task["id"]),
                                    )
                                    result = {"status": "cancelled", "reason_code": "daily_cap",
                                              "submission_attempted": False, "submission_confirmed": False,
                                              "continue": bool(task.get("by_owner")),
                                              "reason": "The daily application cap has been reached."}
                    except (TimeoutError, sqlite3.OperationalError):  # another process holds it: this job waits, the others go on
                        result = {"status": "cancelled", "reason_code": "limit_check_busy", "submission_attempted": False,
                                  "submission_confirmed": False, "continue": bool(task.get("by_owner")),
                                  "reason": "The daily limit could not be checked just now, so this job was not opened. Nothing was sent."}
            if result is None:
                # Another serialized worker may have recorded an outcome while
                # this batch was waiting, or while pacing between selected jobs.
                with core.db() as db:
                    current = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
                    result = (_submission_guard(db, dict(current), task["target_url"], task_id=task["id"])
                              if current else {"status": "error", "reason": "The selected job was removed."})
                    if result is None and not dry:
                        result = _owner_stop(db, task)
                    if result is None:
                        reason = retry_reason(db, task["method"], task["target_url"], dry, profile=profile, job=job,
                                              fresh_preview=fresh_preview is True and dry)
                        if reason:
                            result = {"status": "cancelled", "reason": reason, "submission_attempted": False}
            employer_link = employer_links.get(task["id"])
            if result is None and phone_only:
                result = naukri_routes.handoff(task["target_url"], naukri_routes.PAUSED)
            if result is None and not employer_link and task["method"] in ("linkedin", "naukri") and autopilot.platform_blocked(task["method"]):
                result = {"status": "cancelled", "reason_code": "platform_cooldown",
                          "reason": "Platform on cooldown", "submission_attempted": False,
                          "submission_confirmed": False, "continue": bool(task.get("by_owner"))}
            if result is None and not employer_link and signed_in.get(task["method"]) is False:
                result = {"status": "login", "reason_code": "login_expired", "filled": 0,
                          "reason": f"Your {task['method'].title()} sign-in has expired. Sign in again from the app, then retry this posting.",
                          "submission_attempted": False, "submission_confirmed": False}
            if result is None and browser_failures >= 2:
                result = {"status": "cancelled", "reason_code": "browser_down", "submission_attempted": False,
                          "submission_confirmed": False, "continue": bool(task.get("by_owner")),
                          "reason": "The server's browser does not start, so this job was not opened. "
                          "Nothing was sent; it stays in line for the next run."}
            if result is None:
                _emit_progress(emit, task["id"], task["job_id"], task["method"], state="running")
                limit = job_time_limit_sec(profile, task["method"])
                ends = time.monotonic() + limit
                opens = ends
                if task["method"] == "naukri" and not dry and limit > NAUKRI_OPEN_LIMIT_SEC:
                    opens = time.monotonic() + NAUKRI_OPEN_LIMIT_SEC
                    job["_more_time"] = limit - NAUKRI_OPEN_LIMIT_SEC  # given back once the form is reached
                try:
                    if task["method"] == "career":
                        with (_cap_guard() if not dry else nullcontext()):
                            with core.db() as db:
                                can_apply = career_cap_available(
                                    profile, db, dry,
                                    exclude_run_id=this_run_id, exclude_batch_id=task_id,
                                )
                                if not can_apply or native_started >= int(config["career_apply_max_per_run"]):
                                    if not dry:
                                        db.execute(
                                            "UPDATE application_tasks SET state='cancelled',updated_at=? WHERE id=? AND state='running'",
                                            (core.now_iso(), task["id"]),
                                        )
                                    result = {"status": "cancelled", "reason_code": "career_cap",
                                              "reason": "Career application cap reached.", "submission_attempted": False,
                                              "submission_confirmed": False, "continue": bool(task.get("by_owner"))}
                                else:
                                    native_started += 1
                    if result is None and employer_link:
                        # Never contact Naukri on this path, even if the advertised link is no longer valid.
                        if (naukri_routes.advertised_ats({**job, "url": job["board_url"]}) != employer_link
                                or canonical_posting_url(job["board_url"]) != task["target_url"]):
                            result = {"status": "cancelled", "reason": "The selected posting changed. Review it again.",
                                      "submission_attempted": False, "submission_confirmed": False}
                        else:
                            result = {"status": "no_form", "reason_code": "external_route", "external_url": employer_link,
                                      "external_evidence": "explicit_apply_link", "reason": "Employer link in the saved posting.",
                                      "submission_attempted": False, "submission_confirmed": False}
                    if result is None and task["method"] == "naukri" and dry:
                        with core.db() as db:
                            target = _naukri_preview_employer_route(db, task, job, config, career_started, dry)
                        if target:
                            task["method"], task["target_url"] = "career", target
                            job = _attach_stage_recorder({**job, "url": target})
                            career_started += 1
                            limit = job_time_limit_sec(profile, "career")
                            ends = time.monotonic() + limit
                            result = _within(ends, execute, job, "career", dry)
                            if isinstance(result, dict):
                                result["fallback_from"] = "naukri"
                    if result is None:
                        result = _within(opens, execute, job, task["method"], dry)
                    if not isinstance(result, dict) or not result.get("status"):
                        raise ValueError("The form runner returned an invalid result")
                    if executor is not None and task["method"] in ("linkedin", "naukri") and result.get("submission_confirmed") is True:
                        import session_check
                        session_check.record_use(task["method"])
                    # Same test as before this round: a captcha, restriction, rate limit, refusal or expired sign-in pauses
                    # the platform. LinkedIn behaves exactly as before.
                    _blocked = (result.get("status") in ("captcha", "restricted", "login")
                                or result.get("reason_code") in ("human_verification", "rate_limited", "access_denied"))
                    # Naukri refused or challenged the bot (not an expired sign-in, which keeps its own result).
                    _refused = (result.get("status") in ("captcha", "restricted")
                                or result.get("reason_code") in ("human_verification", "rate_limited", "access_denied"))
                    if (task["method"] == "naukri" and result.get("http_status") == 403
                            and result.get("reason_code") == "access_denied"
                            and result.get("submission_attempted") is False and result.get("submission_confirmed") is False):
                        # A denied page has no challenge to solve. Stop all further board requests
                        # in this batch, while keeping the remaining jobs available on the phone.
                        naukri_denied = True
                        if not dry:
                            autopilot.block_platform("naukri", min(48, max(1, float(config["platform_cooldown_hours"]))),
                                                     naukri_routes.DENIED)
                        result = {**naukri_routes.handoff(task["target_url"]), "http_status": 403}
                    elif task["method"] == "naukri" and naukri_routes.navigation_failure(result):
                        # A server-side transport stall is not a reason to keep opening more board pages.
                        # The attempt is known to be pre-submit, so hand the current and remaining jobs to the owner.
                        naukri_denied = True
                        if not dry:
                            autopilot.block_platform("naukri", min(48, max(1, float(config["platform_cooldown_hours"]))),
                                                     naukri_routes.NETWORK_FAILURE)
                        result = {**naukri_routes.handoff(task["target_url"], naukri_routes.NETWORK_FAILURE),
                                  **({"network_error": result["network_error"]} if result.get("network_error") else {}),
                                  **({"last_stage": result["last_stage"]} if result.get("last_stage") else {})}
                    elif task["method"] == "naukri" and dry and _refused:
                        # A preview never pauses real runs or erases a possible submission.
                        if result.get("submission_attempted") is not True and result.get("submission_confirmed") is not True:
                            result = naukri_routes.handoff(task["target_url"], NAUKRI_PREVIEW_REASON)
                    elif task["method"] in ("linkedin", "naukri"):
                        if _blocked:
                            autopilot.block_platform(task["method"], min(48, max(1, float(config["platform_cooldown_hours"]))),
                                                     str(result.get("reason") or result["status"]))
                        if (result.get("status") == "no_form" and result.get("reason_code") == "external_route"
                                and result.get("external_evidence") == "explicit_apply_link"
                                and result.get("submission_attempted") is False and result.get("submission_confirmed") is False):
                            import career_resolve
                            if not employer_link:
                                remember_route(task["method"], task["target_url"], dry, result)
                            target = ""
                            employer_deferred = ""
                            resolve_note = "verified explicit employer application link"
                            if (config.get("career_apply", True) and career_started < int(config["career_apply_max_per_run"])
                                    and not autopilot.stopped()):
                                link = result.get("external_url", "")
                                verify_detail = {}
                                try:
                                    params = inspect.signature(career_resolve.verify_explicit_route).parameters
                                    if "detail" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
                                        target = career_resolve.verify_explicit_route(job, link, detail=verify_detail)
                                    else:
                                        target = career_resolve.verify_explicit_route(job, link)
                                except Exception:
                                    # The original platform was confirmed pre-submission.
                                    # A verification lookup failure is not a submitted form.
                                    result["fallback_reason"] = "Employer link could not be verified."
                                if not target and not employer_link:
                                    clean = _web_url(link)
                                    parsed = urlsplit(clean) if clean else None
                                    # An owned company careers page or hosted ATS without a JSON preflight endpoint
                                    # (e.g. Keka, Zoho Recruit, SmartRecruiters, Avature) advertised explicitly by the
                                    # posting goes to the Playwright career runner, which still verifies form & guards.
                                    host = parsed.hostname if parsed else ""
                                    if (parsed and parsed.scheme == "https" and parsed.port in (None, 443)
                                            and career_apply.is_company_page(clean)):
                                        is_owned_non_ats = (
                                            not career_resolve.ATS_HOST_RX.search(host or "")
                                            and career_resolve.owned_registrable_domain(clean, job.get("company", ""))
                                        )
                                        is_owned_no_endpoint_ats = (
                                            verify_detail.get("why") == "no_endpoint"
                                            and bool(_NO_ENDPOINT_ATS_RX.match((host or "").lower().rstrip(".")))
                                            and _ats_tenant_owned(clean, job.get("company", ""), career_resolve)
                                        )
                                        if is_owned_non_ats or is_owned_no_endpoint_ats:
                                            single_ok = (
                                                _is_single_no_endpoint_posting(clean, career_resolve)
                                                if is_owned_no_endpoint_ats
                                                else career_resolve.names_one_posting(clean)
                                            )
                                            if single_ok:
                                                target = clean
                                                resolve_note = (
                                                    "hosted ATS posting advertised by the board (no preflight API)"
                                                    if is_owned_no_endpoint_ats
                                                    else "company careers page advertised by the posting"
                                                )
                                            else:
                                                result["fallback_reason"] = "The company link is a careers index, not this job's posting."
                                if not target:
                                    result["verify_detail"] = verify_detail.get("why") or "error"
                                    result.update(employer_page_found(link, job["board_url"], verify_detail))
                            elif employer_link:
                                employer_deferred = "Employer application paused or run limit reached."
                            if target and not autopilot.stopped():
                                with core.db() as db:
                                    db.execute("BEGIN IMMEDIATE")
                                    active = active_task(db, job, target, task_id=task["id"])
                                    current = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
                                    guard = _submission_guard(db, {**dict(current), "board_url": job["board_url"]}, target, task_id=task["id"]) if current else True
                                    retry = retry_reason(db, "career", target, dry)
                                    if (not active and not guard and not retry and not autopilot.stopped()
                                            and career_cap_available(profile, db, dry, exclude_run_id=this_run_id,
                                                                     exclude_batch_id=task_id)
                                            and (dry or core.live_apply_allowed(profile)[0])):
                                        db.execute("UPDATE application_tasks SET method='career',target_url=?,updated_at=? WHERE id=?",
                                                   (target, core.now_iso(), task["id"]))
                                        db.execute("UPDATE jobs SET apply_url=?,resolve_note=? WHERE id=?",
                                                   (target, resolve_note, task["job_id"]))
                                    else:
                                        target_found, target = target, ""
                                        if guard and isinstance(guard, dict):
                                            # A durable duplicate/uncertainty decision supersedes the external route.
                                            result = guard
                                        elif active and active["job_id"] != task["job_id"]:
                                            # The employer page is this vacancy's other listing, which is being applied to now.
                                            result = {"status": "cancelled", "reason_code": "active_task", "filled": 0,
                                                      "submission_attempted": False, "submission_confirmed": False,
                                                      "blocking_job_id": active["job_id"], "blocking_task_id": active["id"],
                                                      "external_url": result.get("external_url"), "employer_url": target_found,
                                                      "reason": f"Another listing of this vacancy (job #{active['job_id']}) is being "
                                                                "applied to now, so this one was left alone. Nothing was sent from here."}
                                        elif employer_link:
                                            employer_deferred = ("An application is already in progress for this posting."
                                                                 if active else retry or "Employer application paused or cap reached.")
                                if target:
                                    initial_result = result
                                    original_method = task["method"]
                                    task["method"], task["target_url"] = "career", target
                                    job = _attach_stage_recorder({**job, "url": target})
                                    career_started += 1
                                    with _cap_guard():
                                        if not dry:
                                            core.sync_applications()
                                        with core.db() as db:
                                            # One read covers the total and the career cap (L1).
                                            can_apply = career_cap_available(
                                                profile, db, dry,
                                                exclude_run_id=this_run_id, exclude_batch_id=task_id,
                                            )
                                            if not dry:
                                                if not can_apply:
                                                    db.execute(
                                                        "UPDATE application_tasks SET state='cancelled',updated_at=? WHERE id=? AND state='running'",
                                                        (core.now_iso(), task["id"]),
                                                    )
                                    if autopilot.stopped() or not can_apply or (not dry and not core.live_apply_allowed(profile)[0]):
                                        result = {"status": "cancelled", "reason": "Application paused or cap reached.", "submission_attempted": False}
                                    else:
                                        # The employer's own form gets the career budget, not the shorter Naukri one
                                        # the board attempt used (a slow form must not be cut off mid-fill).
                                        limit = job_time_limit_sec(profile, "career")
                                        ends = time.monotonic() + limit
                                        result = _within(ends, execute, job, "career", dry)
                                    if not isinstance(result, dict) or not result.get("status"):
                                        raise ValueError("The employer form runner returned an invalid result")
                                    result["fallback_from"] = original_method
                                    if initial_result.get("owner_help") is not False:
                                        result["owner_help"] = initial_result.get("owner_help") or result.get("owner_help") or None
                                    for field in ("model_answered", "model_available", "model_attempted"):
                                        if initial_result.get(field) is True:
                                            result[field] = True
                            if (employer_link and result.get("reason_code") == "external_route"
                                    and (employer_deferred or autopilot.stopped())):
                                result = {"status": "cancelled", "submission_attempted": False, "submission_confirmed": False,
                                          "reason": employer_deferred or "Applications paused before employer transfer."}
                            elif not target:
                                _vd = str(result.get("verify_detail") or "")
                                result.setdefault(
                                    "fallback_reason",
                                    mismatch_text(result.get("route_check"))
                                    or _VERIFY_DETAIL_MESSAGES.get(_vd, "Employer link was not verified or route is not eligible."),
                                )
                                if employer_link and result.get("reason_code") == "external_route":
                                    result = naukri_routes.handoff(job["board_url"], "The employer link could not be verified "
                                                                  "or used. Open the Naukri posting on your phone. Nothing was sent.")
                                elif result.get("reason_code") == "external_route":
                                    # A company's own careers site (not a public ATS) stays manual by the owner's decision.
                                    link = result.get("external_url", "")
                                    manual = (not career_resolve.ATS_HOST_RX.search(urlsplit(link).hostname or "")
                                              and career_resolve.owned_registrable_domain(link, job.get("company", "")))
                                    result["reason_code"] = "company_site_manual" if manual else "route_unverified"
                                    result["reason"] = ("Apply on the company website yourself: " if manual
                                                        else result["fallback_reason"] + " Review it: ") + (
                                        result.get("employer_url") or link)
                except JobStopped as stop:
                    result = dict(stop.result)
                    if executor is not None:
                        executor.abandon()
                except JobTimedOut:
                    result = timeout_outcome(job, limit, dry, task["method"])
                    if executor is not None:
                        executor.abandon()
                    if task["method"] == "naukri" and naukri_routes.navigation_failure(result):
                        # B50 (PDF pages 5-6): the posting never opened in 150 s. Same as a transport failure: phone
                        # handoff with the link now, and no more board pages for this batch or the cooldown.
                        naukri_denied = True
                        if not dry:
                            autopilot.block_platform("naukri", min(48, max(1, float(config["platform_cooldown_hours"]))),
                                                     naukri_routes.NETWORK_FAILURE)
                        result = {**naukri_routes.handoff(task["target_url"], naukri_routes.NETWORK_FAILURE),
                                  "last_stage": result.get("last_stage")}
                except Exception as exc:
                    # A live browser error may happen after a click. Do not automatically retry, unless the form was not
                    # reached yet: no click happens before it, so nothing was sent.
                    before_form = job.get("_last_stage") in _PRE_FORM_STAGES or (executor is not None and not job.get("_last_stage"))
                    result = {"status": "error", "reason_code": "failed_before_form", "not_attempted": True, "submission_attempted": False,
                              "submission_confirmed": False, "last_stage": job.get("_last_stage"),
                              "reason": f"The form was not opened ({type(exc).__name__}). Nothing was sent."
                              } if before_form and not dry and not _tried(job) else broken_off(job, exc, dry)
                finally:
                    last_attempt = time.monotonic()
                reached = job.get("_last_stage") or result.get("last_stage")
                if result.get("reason_code") == "browser_start_failed" or (
                        result.get("reason_code") == "failed_before_form" and reached == "browser_start"):  # the machine, not this job
                    browser_failures += 1
                    services.down("browser", str(result.get("reason") or ""), profile, after=2)
                elif reached not in (None, "session_check", "browser_start"):  # a job that needed no browser proves nothing about it
                    browser_failures = 0
                    services.up("browser")
                if not dry and _never_opened(result, task):
                    result["not_attempted"] = True  # does not use up one of the job's attempts
            clear_job_marks(job)
            _RUNNING.job = None
            verified_url = canonical_posting_url(result.get("verified_url") or "") if isinstance(result, dict) else ""
            with core.db() as db:
                row_target = db.execute("SELECT target_url FROM application_tasks WHERE id=?", (task["id"],)).fetchone()
                if row_target and row_target["target_url"]:
                    task["target_url"] = row_target["target_url"]
            if (verified_url and isinstance(result, dict) and result.get("reason_code") != "active_task"
                    and result.get("status") in ("applied", "already_applied", "unconfirmed")):
                task["target_url"] = verified_url
            result = review_reason(normalize_outcome(result, dry), task["method"], task["target_url"])
            result["elapsed_sec"] = round(max(0.0, time.monotonic() - task_started), 3)
            result.update(job_id=task["job_id"], application_method=task["method"], dry_run=dry)
            stamp_answers(job, result, dry, profile)
            if not dry and result.get("submission_attempted") is not True and result_state(result) in (*REVIEW_STATES, "retryable"):
                with core.db() as db:
                    result.update(_owner_stop(db, task) or {})  # decided meanwhile: it does not come back to Review
            state = result_state(result)
            result["state"] = state
            if not dry and job:
                _say_what_is_next(result, job, task, state, task_wall, profile, config)
            record_dest = bool(job and verified_url and verified_url != canonical_posting_url(job["url"])
                               and result.get("status") in ("applied", "already_applied", "unconfirmed"))
            record_job = {**job, "url": verified_url} if (record_dest and result.get("status") != "already_applied") else job
            durable.keep_outcome(task["id"], {"state": state, "result": result, "target_url": task["target_url"],
                                              "url": (record_job or {}).get("url"), "method": task["method"]})
            if job:
                career_apply.record(record_job, result, dry, platform=task["method"])
                # An uncertain send stays one 'unconfirmed' row (one daily slot); its task row keeps the job's own URL,
                # so the starting URL is blocked until the owner reviews it.
                if not dry and record_dest and result.get("status") in ("applied", "already_applied"):
                    other_url = job["url"] if result.get("status") != "already_applied" else verified_url
                    other_status = "already_applied"
                    now = core.now_iso()
                    with core.db() as db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute(
                            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?) "
                            "ON CONFLICT(url) DO UPDATE SET status=excluded.status,"
                            "at=excluded.at,platform=excluded.platform "
                            "WHERE applications.status NOT IN ('applied','already_applied')",
                            (task["method"], job.get("title", ""), job.get("company", ""), job.get("location", ""),
                             other_url, other_status, now),
                        )
                if not dry and result.get("status") in ("unresolved", "requires_input") and result.get("submission_attempted") is not True:
                    # The hold stays on the URL the task was queued with (job["url"]), where the next enqueue looks.
                    remember_route(task["method"], job["url"], dry, result, profile=profile,
                                   company=job.get("company", ""), job_id=task["job_id"])
                if (not dry and result.get("status") in ("unresolved", "requires_input")
                        and result.get("submission_attempted") is not True
                        and result.get("reason_code") not in core.NOT_SENT_CODES):  # review 3: no hold was written
                    summary["held_jobs"].append({
                        "job_id": task["job_id"],
                        "title": job.get("title") or "",
                        "company": job.get("company") or "",
                        "platform": task["method"],
                        "reason": core.redact_url(result.get("reason") or ""),
                    })
            with core.db() as db:
                db.execute("UPDATE application_tasks SET target_url=?,state=?,result=?,updated_at=? WHERE id=?",
                           (task["target_url"], state, json.dumps(result), core.now_iso(), task["id"]))
                if job and queued_method == "linkedin" and (
                        result.get("fallback_from") == "linkedin"
                        or result.get("reason_code") in ("external_route", "company_site_manual", "route_unverified")):
                    # R-10: this LinkedIn posting sends applicants to an employer site; later Easy Apply slots skip it.
                    db.execute("UPDATE jobs SET apply_type='external' WHERE id=?", (task["job_id"],))
                if not dry:
                    db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=? AND status='queued'",
                               (task["previous_status"], core.now_iso(), task["job_id"]))
            durable.drop_outcome(task["id"])
            if result.get("stopped"):  # he answered and it still stopped: one message says it all
                import alerts
                alerts.send(profile, **stop_alert(task["id"], job, result))
            elif (not dry and state in ("requires_input", "needs_review") and result.get("submission_attempted") is not True
                    and needs_owner_answer(result)):
                fcm_key = f"fcm_q_notified:{task['id']}:{task['job_id']}"
                if not core.kv_get(fcm_key):
                    core.kv_set(fcm_key, core.now_iso())
                    try:
                        import notify
                        role = (job or {}).get("title") or f"Job #{task['job_id']}"
                        comp = (job or {}).get("company") or ""
                        notify.push(
                            profile,
                            f"Answer needed: {role}"[:120],
                            f"{comp + ': ' if comp else ''}{result.get('reason') or 'Tap to review and answer required questions.'}"[:240],
                            kind="question",
                            job_id=task["job_id"],
                        )
                    except Exception:  # noqa: BLE001 - FCM errors must never stop a run
                        pass
            summary[state if state in ("applied", "already_applied", "previewed", "retryable", "closed", "cancelled") else "needs_review"] += 1
            # Results are printed and returned: mask signed URL values (the task row keeps the operational copy).
            shown = json.loads(core.redact_url(json.dumps(result)))
            summary["results"].append(shown)
            emit("RESULT " + json.dumps(shown), flush=True)
    finally:
        if executor is not None:
            executor.close()
    if any(not t["dry_run"] for t in tasks):
        notice = core.notify_daily_cap_if_reached(profile)
        if notice:
            summary["notice"] = notice
            emit(notice, flush=True)
    return summary


if __name__ == "__main__":
    # Register __main__ under "selected_apply" so lazy `from selected_apply import owner_wait`
    # shares this exact _DEADLINES / _OWNER_WAIT_USED state instead of importing a second copy.
    sys.modules["selected_apply"] = sys.modules[__name__]
    params = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    res = run(params.get("task_id", ""),
              fresh_preview=params.get("fresh_preview") is True,
              lane=params.get("lane") or "",
              career_reserved=params.get("career_reserved") or 0)
    if res.get("notice"):
        core.save_run_summary({
            "applications_submitted": res["applied"],
            "applications_needing_review": res["needs_review"],
            "applications_retryable": res["retryable"],
            "applications_closed": res["closed"],
            "applications_cancelled": res["cancelled"],
            "previewed": res["previewed"],
            "notice": res["notice"],
        }, kind="applications-selected")
    print("SUMMARY " + json.dumps(res), flush=True)
