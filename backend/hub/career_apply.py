"""Fill in and submit job application forms on company career pages (headless Chromium).

Used by the autopilot for jobs found by career_scan (source='career'); also callable by hand (MCP tool career_apply).

What it does for one job URL:
  1. open the page; if it is a job description, follow its Apply button/link (also into an ATS page or an iframe);
  2. read every visible form control, decide a value for each one from the profile, the resume and, for free-text
     questions only, the LLM (profile `llm`); upload the resume;
  3. step through multi-page forms (Next / Continue), then press Submit and require a NEW confirmation message.

Safety rules (they are the point of this file):
  * dry-run fills the form and takes a screenshot but never presses Submit;
  * it stops, without submitting, on a CAPTCHA, a login/sign-up wall, or any REQUIRED field it cannot answer from the
    facts it has (it never invents employers, degrees, numbers or dates);
  * hidden fields (honeypots) are never touched; marketing opt-ins stay unchecked; demographic questions get the
    "prefer not to say" option or are left alone;
  * LLM answers are untrusted text: choice answers must equal one of the offered options, free text is length capped,
    and the page text that reaches the model is marked as data;
  * a job counts as applied only when a confirmation that was not on the page before the click shows up.

CLI (used by autopilot.form_phase, one browser for a batch):  career_apply.py '<json {"jobs": [...], "dry": true}>'
prints one line per job:  RESULT {json}
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
import browser_runtime  # noqa: E402
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", browser_runtime.subprocess_browsers_path(ROOT))

# The form filler is split by topic (career_apply_*.py). Every name is imported back here, so career_apply.<name>
# keeps working for autopilot, account_step, career_resolve and the tests. run_batch and main stay in this file
# because tests monkeypatch the names they call (apply_one, make_*, eligible, alert, run_batch, ROOT).
from career_apply_js import COLLECT_JS, BLOCKERS_JS, BUTTONS_JS  # noqa: E402,F401
from career_apply_fields import (  # noqa: E402,F401
    APPLY_RX, NEXT_RX, SUBMIT_RX, COOKIE_RX, SUCCESS_RX, LOGIN_WALL_RX, CLOSED_RX, SUCCESS_URL_RX, ALREADY_APPLIED_RX, FORM_HOST_RX,
    GENDER_RX, is_form_host, STOPWORDS, title_matches, digits, _as_dict, education_from_text, DEGREE_ALIASES,
    degree_wants, branch_of, facts, norm, blob, SKILL_EXP_RX, NO_LLM, DEMOGRAPHIC_RX, DECLINE_RX,
    MARKETING_RX, CONSENT_RX, RULES, intent, parse_days, parse_years_range, money)
from career_apply_decide import (  # noqa: E402,F401
    MAX_LLM_QUESTIONS, explicit_bool, decide, MAX_USER_QUESTIONS, _ask_missing, tailored_cover, _decide, make_asker)
from career_apply_browser import (  # noqa: E402,F401
    SHOTS, MAX_STEPS, CONFIRMATION_WAIT_MS, submission_evidence, _field_errors, _application_surface, settle, _scopes, _collect, _looks_like_application, _find_form, _blockers, _buttons,
    _click_button, _dismiss_cookies, _open_apply, _apply_action, _body_text, _new_text, _wait_render,
    _reach_form, apply_one, make_account, make_user_asker, make_human)
from career_apply_select import BOARD_RX, is_company_page, _cfg, _day_start, eligible as _eligible, record as _record  # noqa: E402,F401


def eligible(profile, ids=None, limit=None, dry=True):
    """Keep the existing limits and also enforce shared route/history guards."""
    import core
    import selected_apply
    budget = max(0, min(int(_cfg(profile)["career_apply_max_per_run"] if limit is None else limit),
                        int(_cfg(profile)["career_apply_max_per_run"])))
    if not budget:
        return [], "career application cap reached"
    jobs, why = _eligible(profile, ids, max(budget, 100), dry)
    if not jobs:
        return jobs, why
    ready = []
    with core.db() as db:
        for job in jobs:
            try:
                chosen = selected_apply.route({**job, "url": job.get("board_url") or job["url"]})
            except ValueError:
                continue
            target = chosen["target_url"]
            if chosen["application_method"] != "career" or target != selected_apply._web_url(job["url"]):
                continue
            if selected_apply._submission_guard(db, job, target) or selected_apply.retry_reason(db, "career", target, dry):
                continue
            if selected_apply.active_task(db, job, target):
                continue
            # Legacy standalone attempts did not store their target URL.
            # Bound repeated failed previews of this job without charging live caps.
            if dry and not db.execute("SELECT 1 FROM application_tasks WHERE job_id=?", (job["id"],)).fetchone():
                last = db.execute("SELECT at,status FROM form_attempts WHERE job_id=? AND dry=1 ORDER BY id DESC LIMIT 1", (job["id"],)).fetchone()
                if last and last["status"] in ("captcha", "login", "error", "unresolved", "no_form"):
                    from datetime import datetime, timedelta
                    try:
                        at = datetime.fromisoformat(last["at"])
                        if at + timedelta(hours=24) > datetime.now(at.tzinfo):
                            continue
                    except (ValueError, TypeError):
                        pass
            ready.append({**job, "url": target})
            if len(ready) >= budget:
                break
    return ready, why or ("" if ready else "no eligible company-page jobs (recent outcome or application guard)")


def record(job, r, dry, platform="career", keep_attempt_time=False, db=None):
    import selected_apply
    r.update(selected_apply.normalize_outcome(r, dry))
    _record(job, r, dry, platform=platform, keep_attempt_time=keep_attempt_time, db=db)
    if db is None:
        selected_apply.remember_route(platform, job["url"], dry, r)


COMPLEX_ATS_HOSTS = (
    "myworkdayjobs.com",
    "workday.com",
    "icims.com",
    "successfactors.com",
    "successfactors.eu",
    "smartrecruiters.com",
)
_OBSCURA_RETRY_STATUSES = ("error", "unresolved")
_OBSCURA_RETRY_CODES = ("unsupported_control", "step_stuck", "form_not_found")


def requires_chromium(url: str) -> bool:
    """Return True for complex ATS/form hosts that should skip Obscura and run in headless Chromium."""
    from urllib.parse import urlsplit

    raw = str(url or "").strip().lower()
    if not raw:
        return False
    parts = urlsplit(raw)
    host = (parts.hostname or "").removeprefix("www.")
    if host == "forms.gle" or (host == "docs.google.com" and parts.path.startswith("/forms")):
        return True
    return any(host == dom or host.endswith("." + dom) for dom in COMPLEX_ATS_HOSTS)


def _should_retry_in_chromium(r: dict) -> bool:
    if r.get("submission_attempted") is not False:
        return False
    return (
        r.get("status") in _OBSCURA_RETRY_STATUSES
        or r.get("reason_code") in _OBSCURA_RETRY_CODES
    )


def _call_launch(launch_fn, p, *, headless: bool = True, use_obscura: bool = True):
    if launch_fn is launch:
        return launch_fn(p, headless=headless, use_obscura=use_obscura)
    return launch_fn(p, headless=headless)


# ---------------------------------------------------------------- batch runner (CLI used by the autopilot)
def launch(p, headless: bool = True, *, use_obscura: bool = True):
    if headless and use_obscura:
        try:
            import obscura_client
            if obscura_client.is_obscura_available():
                browser = p.chromium.connect_over_cdp(obscura_client.OBSCURA_URL)
                browser.via_obscura = True  # run_batch: only a real Obscura pass earns a Chromium retry
                return browser
        except Exception:
            pass  # Fall back to local Chromium launch
    import browser_runtime
    return p.chromium.launch(
        headless=headless,
        executable_path=browser_runtime.executable(p),
        args=browser_runtime.launch_args(memory_saver=headless),
    )


def launch_visible(p):
    """Visible Chromium with the saved career profile (cookies of earlier sign-ins), for the user's help in noVNC."""
    import browser_runtime
    (ROOT / ".profiles" / "career").mkdir(parents=True, exist_ok=True)
    sc = p.chromium.launch_persistent_context(str(ROOT / ".profiles" / "career"), headless=False,
                                              viewport={"width": 1280, "height": 780}, locale="en-IN",
                                              executable_path=browser_runtime.executable(p),
                                              args=browser_runtime.launch_args(visible=True))
    if not sc.pages:
        sc.new_page()
    return sc


NEEDS_WINDOW = ("captcha", "login")  # results the user can clear only in a visible browser
ASSISTED_INTERRUPTED = "Assisted application interrupted; review before retrying."  # also read by apply_confirm


def run_batch(profile: dict, jobs: list, dry: bool, emit=print, pause=(6, 14), launch_fn=launch, visible_fn=launch_visible,
              on_result=None) -> list:
    """Every job runs headless first (Obscura when available, ~40 MB). A job stopped by a CAPTCHA or a login wall the bot
    could not get past is retried once in visible Chromium with the user's help; OTPs and questions need no window."""
    from playwright.sync_api import sync_playwright
    import composer
    import selected_apply
    rt = ""
    rp = (profile.get("applicant") or {}).get("resume_path", "")
    if rp and Path(rp).exists():
        rt = composer.resume_text(rp)
    F = facts(profile, rt)
    results = []
    can_help = make_human(profile, {}) is not None and not dry
    retry = []  # indexes into results
    deferred = {}  # job id -> (job, Obscura result): reserved and not final until Chromium supersedes it
    batch_id = uuid.uuid4().hex
    task_ids, began = {}, {}

    import form_qa  # loaded here, so that the first job does not pay for it out of its own time limit

    def one(ctx, j, human):
        ctx.set_default_timeout(15000)
        ctx.set_default_navigation_timeout(45000)
        Fj = {**F, "cover_note": tailored_cover(F, j)}
        try:
            aliases = form_qa.greenhouse_company_aliases(j)
            Fj["qa"] = form_qa.answers(
                company=j.get("company", ""), aliases=aliases,
                location=j.get("location", ""))
            Fj["qa_context"] = form_qa.answer_contexts(
                company=j.get("company", ""), aliases=aliases,
                location=j.get("location", ""))
        except Exception:
            Fj["qa"] = {}
        return apply_one(ctx, j, Fj, dry, make_asker(Fj, j), human=human,
                         account=None if dry else make_account(profile, Fj, j),
                         ask_user=None if dry else make_user_asker(profile, j))

    def stopped() -> bool:
        return (ROOT / "data" / "STOP").exists()

    def can_start(j):
        import core
        import selected_apply
        import autopilot
        if stopped() or autopilot.stopped():
            return False
        # The standalone runner receives saved jobs; the low-level batch
        # helper also supports callers passing in-memory postings.
        if type(j.get("id")) is not int:
            return True
        if not dry and (not core.live_apply_allowed(profile)[0] or
                        core.applied_today() >= core.apply_limits(profile)[0]):
            return False
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM jobs WHERE id=?", (j["id"],)).fetchone()
            tid = task_ids.get(j["id"], 0)
            if not current or selected_apply._submission_guard(db, dict(current), j["url"], task_id=tid):
                return False
            if selected_apply.active_task(db, dict(current), j["url"], task_id=tid):
                return False
            # N3: a live task in progress for another copy of this vacancy (a selected lane) goes first; an assisted
            # retry's own task is excluded.
            if not dry and selected_apply._active_vacancy_copy(db, dict(current), task_id=tid):
                return False
            if selected_apply.retry_reason(db, "career", j["url"], dry):
                return False
            # An assisted retry reuses its own running task: that reservation is not another lane's (L10).
            if not selected_apply.career_cap_available(profile, db, dry, exclude_task_id=tid):
                return False
            if not tid:
                now, began[j["id"]] = core.now_iso(), time.time()
                task_ids[j["id"]] = db.execute(
                    "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
                    "VALUES(?,?,?,'career',?,?,'running',?,?,?)",
                    (batch_id, j["id"], os.environ.get("JOBHUB_RUN_ID", ""), j["url"], int(dry), current["status"], now, now)
                ).lastrowid
                if not dry:
                    db.execute("UPDATE jobs SET status='queued',updated_at=? WHERE id=?", (now, j["id"]))
        return True

    def complete(j, r):
        import core
        import selected_apply
        tid = task_ids.get(j["id"])
        if tid:
            r.update(selected_apply.normalize_outcome(r, dry))
            selected_apply.stamp_answers(j, r, dry, profile)
            r.update(state=selected_apply.result_state(r), application_method="career", dry_run=dry)
            if not dry:  # a job that stopped although he answered says what happened and what he can do
                task = {"id": tid, "job_id": j["id"], "run_id": os.environ.get("JOBHUB_RUN_ID", "")}
                selected_apply._say_what_is_next(r, j, task, r["state"], began.get(j["id"], time.time()), profile, _cfg(profile))
        if on_result is not None:
            on_result(j, r)
        elif tid:
            record(j, r, dry)
        if tid:
            with core.db() as db:
                db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=?",
                           (r["state"], json.dumps(r), core.now_iso(), tid))
                if not dry:
                    db.execute("UPDATE jobs SET status=(SELECT previous_status FROM application_tasks WHERE id=?),updated_at=? "
                               "WHERE id=? AND status='queued'", (tid, core.now_iso(), j["id"]))
            if r.get("stopped"):
                import alerts
                alerts.send(profile, **selected_apply.stop_alert(tid, j, r))
        emit("RESULT " + json.dumps(r))

    def settle_result(j, r):
        results.append(r)
        if can_help and r.get("status") in NEEDS_WINDOW and r.get("submission_attempted") is False:
            retry.append((len(results) - 1, j))
        else:
            complete(j, r)

    def settle_unattempted(j, r):
        deferred[j["id"]] = (j, r)  # the final sweep records it if this fails part-way
        settle_result(j, r)
        deferred.pop(j["id"], None)

    def _not_attempted_result(j, reason_code: str, reason: str) -> dict:
        return {
            "job_id": j["id"],
            "status": "error",
            "reason_code": reason_code,
            "reason": reason,
            "submission_attempted": False,
            "submission_confirmed": False,
            "not_attempted": True,
        }

    def _run_headless_group(p, group_jobs: list, *, use_obscura: bool, allow_chromium_retry: bool) -> None:
        try:
            browser = _call_launch(launch_fn, p, headless=True, use_obscura=use_obscura)
        except Exception as exc:
            if not results and not deferred:
                raise
            emit(f"headless browser launch failed: {type(exc).__name__}")
            reason = f"Headless browser could not start ({type(exc).__name__})"
            for j in group_jobs:
                if j["id"] in deferred or not can_start(j):
                    continue
                selected_apply.clear_job_marks(j)
                settle_unattempted(j, _not_attempted_result(j, "browser_start_failed", reason))
            return
        # launch() falls back to local Chromium silently; such a pass must not be repeated in Chromium.
        allow_chromium_retry = allow_chromium_retry and getattr(browser, "via_obscura", False) is True
        try:
            for idx, j in enumerate(group_jobs):
                if stopped():
                    break
                if not can_start(j):
                    continue
                try:
                    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=False,
                                              locale="en-IN")
                except Exception as exc:  # no page was opened, so nothing was submitted; stop trying this browser
                    reason = f"Browser page could not be opened ({type(exc).__name__})"
                    r = deferred.pop(j["id"], (j, _not_attempted_result(j, "browser_start_failed", reason)))[1]
                    selected_apply.clear_job_marks(j)
                    if allow_chromium_retry and _should_retry_in_chromium(r):
                        deferred[j["id"]] = (j, r)
                    else:
                        settle_unattempted(j, r)
                    for rem in group_jobs[idx + 1:]:
                        if rem["id"] in deferred or not can_start(rem):
                            continue
                        rem_r = _not_attempted_result(rem, "browser_start_failed", reason)
                        selected_apply.clear_job_marks(rem)
                        if allow_chromium_retry:
                            deferred[rem["id"]] = (rem, rem_r)
                        else:
                            settle_unattempted(rem, rem_r)
                    break
                else:
                    try:
                        if stopped():
                            r = deferred.pop(j["id"], (j, {
                                "job_id": j["id"], "status": "cancelled", "reason": "Applications paused.",
                                "submission_attempted": False}))[1]
                        else:
                            deferred.pop(j["id"], None)  # this attempt supersedes the Obscura result
                            limit = selected_apply.job_time_limit_sec(profile)
                            with selected_apply.job_deadline(limit):
                                r = one(ctx, j, None)
                    except selected_apply.JobTimedOut:
                        r = {"job_id": j["id"], "submission_confirmed": False,
                             **selected_apply.timeout_outcome(j, limit, dry)}
                    except BaseException as exc:  # noqa: BLE001
                        r = {"job_id": j["id"], "submission_confirmed": False, **selected_apply.broken_off(j, exc, dry)}
                        if not isinstance(exc, Exception):
                            deferred[j["id"]] = (j, r)  # the final sweep records it before the interrupt ends the batch
                            raise
                    finally:
                        try:
                            ctx.close()
                        except Exception:  # noqa: BLE001
                            pass
                selected_apply.clear_job_marks(j)
                if allow_chromium_retry and _should_retry_in_chromium(r):
                    deferred[j["id"]] = (j, r)
                    emit(f"retrying job {j.get('id')} in headless Chromium after Obscura {r.get('status')}")
                    continue
                settle_result(j, r)
                time.sleep(random.uniform(*pause))
        finally:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass

    with sync_playwright() as p:
        use_smart_routing = False
        if launch_fn is launch:
            try:
                import obscura_client
                use_smart_routing = obscura_client.is_obscura_available()
            except Exception:
                use_smart_routing = False
        shared = None
        try:
            if use_smart_routing:
                light_jobs = [j for j in jobs if not requires_chromium(j.get("url") or "")]
                chromium_jobs = [j for j in jobs if requires_chromium(j.get("url") or "")]
                if light_jobs:
                    _run_headless_group(p, light_jobs, use_obscura=True, allow_chromium_retry=True)
                    chromium_jobs = [j for j, _ in deferred.values()] + chromium_jobs
                if chromium_jobs and not stopped():
                    _run_headless_group(p, chromium_jobs, use_obscura=False, allow_chromium_retry=False)
            else:
                _run_headless_group(p, jobs, use_obscura=True, allow_chromium_retry=False)
            # Deferred jobs Chromium never attempted (STOP, can_start, launch) keep their Obscura result.
            while deferred:
                settle_result(*deferred.pop(next(iter(deferred))))

            while retry:
                i, j = retry[0]
                if can_start(j):
                    window = True
                    if shared is None or not shared.pages:
                        try:
                            shared = visible_fn(p)
                        except Exception as e:  # noqa: BLE001 - no window opened: the first-pass result stands
                            emit(f"visible retry failed for {j.get('id')}: {type(e).__name__}")
                            window = False
                    if window:
                        try:
                            results[i] = one(shared, j, make_human(profile, j))
                        except BaseException as e:  # noqa: BLE001
                            # The owner was being helped in the visible window: never keep the headless owner_help False.
                            results[i] = {**results[i], "status": "unconfirmed",
                                          "submission_attempted": True, "submission_confirmed": False, "owner_help": True,
                                          "reason": ASSISTED_INTERRUPTED}
                            if not isinstance(e, Exception):
                                raise
                            emit(f"visible retry failed for {j.get('id')}: {type(e).__name__}")
                        finally:
                            # N17: bounded close of each extra tab, over a snapshot: a plain close can wait forever on a
                            # tab switching documents, and a tab whose close was lost is never picked again.
                            from career_apply_browser import _close_page
                            try:
                                for extra in list(shared.pages)[1:]:
                                    _close_page(extra)
                            except Exception:  # noqa: BLE001
                                pass
                retry.pop(0)  # before complete: a failed write is never repeated
                complete(j, results[i])
        finally:
            # Non-empty only when an error ends the batch early: each reserved job still gets its one result.
            leftovers = list(deferred.values()) + [(j, results[i]) for i, j in retry]
            deferred.clear()
            retry.clear()
            for j, r in leftovers:
                try:
                    complete(j, r)
                except Exception as e:  # noqa: BLE001 - keep recording the others
                    emit(f"could not record job {j.get('id')}: {type(e).__name__}")
            if shared is not None:
                shared.close()
    return results


def alert(profile: dict, job: dict, r: dict) -> None:
    try:
        import notify
        status_label = {"applied": "✅ Verified & Applied", "unconfirmed": "⚠️ Submitted (Awaiting Confirmation)"}.get(r["status"], r["status"])
        notify.push(profile, f"Career Form: {status_label}", f"Role: {job.get('title')}\nCompany: {job.get('company')}",
                    kind="application", job_id=job.get("id") or "")
    except Exception:  # noqa: BLE001
        pass


def main(params: dict) -> dict:
    import core
    import selected_apply
    profile = core.load_profile()
    dry = selected_apply.dry_mode(params.get("dry"), profile)
    jobs, why = eligible(profile, params.get("job_ids"), params.get("limit"), dry)
    resolution = None
    if params.get("resolve_links") and (jobs or why == "no eligible company-page jobs"):
        import career_resolve
        c = _cfg(profile)
        resolution = career_resolve.resolve_phase(
            params.get("job_ids"), int(c.get("career_resolve_max_per_run", 15)),
            use_firecrawl=bool(c.get("career_resolve_firecrawl", True)))
        jobs, why = eligible(profile, params.get("job_ids"), params.get("limit"), dry)
    if "auto_job_ids" in params:
        eligible_by_id = {job["id"]: job for job in jobs}
        jobs = [eligible_by_id[jid] for jid in params["auto_job_ids"] if jid in eligible_by_id]
        if not jobs and not why:
            why = "No additional employer forms are ready."
    summary = {"dry_run": dry, "selected": len(jobs), "applied": 0, "already_applied": 0,
               "dry_filled": 0, "failed": 0, "retryable": 0, "closed": 0, "cancelled": 0, "results": []}
    if resolution is not None:
        summary["career_resolve"] = resolution
    if not jobs:
        summary["skipped"] = why
        if not dry and why == "daily application cap reached":
            notice = core.notify_daily_cap_if_reached(profile)
            if notice:
                summary["notice"] = notice
                print(notice, flush=True)
        return summary
    # Persist each outcome before progressing to another posting.
    def completed(j, r):
        record(j, r, dry)
    results = run_batch(profile, jobs, dry, on_result=completed)
    if not dry:
        notice = core.notify_daily_cap_if_reached(profile)
        if notice:
            summary["notice"] = notice
            print(notice, flush=True)
    by_id = {j["id"]: j for j in jobs}
    for r in results:
        j = by_id[r["job_id"]]
        r.update(selected_apply.normalize_outcome(r, dry))
        if r["status"] in ("applied", "unconfirmed") and not dry:
            alert(profile, j, r)
        state = selected_apply.result_state(r)
        key = {"applied": "applied", "already_applied": "already_applied", "previewed": "dry_filled",
               "retryable": "retryable", "closed": "closed", "cancelled": "cancelled"}.get(state, "failed")
        summary[key] += 1
        summary["results"].append({"job_id": r["job_id"], "job": f"{j.get('title')} @ {j.get('company')}", "status": r["status"], "state": state,
                                   "reason": r.get("reason", ""), "filled": r.get("filled", 0),
                                   "reason_code": r.get("reason_code"), "network_error": r.get("network_error")})
    return summary


if __name__ == "__main__":
    import core
    result = main(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})
    summary_data = {
        "applications_submitted": 0 if result["dry_run"] else result["applied"],
        "applications_needing_review": result["failed"],
        "applications_retryable": result["retryable"],
        "applications_closed": result["closed"],
        "applications_cancelled": result["cancelled"],
        "previewed": result["dry_filled"],
    }
    if result.get("notice"):
        summary_data["notice"] = result["notice"]
    core.save_run_summary(summary_data, kind="career-apply")
    print("SUMMARY " + json.dumps(result, indent=2, default=str), flush=True)
