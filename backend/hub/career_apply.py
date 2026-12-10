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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".browsers"))

# The form filler is split by topic (career_apply_*.py). Every name is imported back here, so career_apply.<name>
# keeps working for autopilot, account_step, career_resolve and the tests. run_batch and main stay in this file
# because tests monkeypatch the names they call (apply_one, make_*, eligible, alert, run_batch, ROOT).
from career_apply_js import COLLECT_JS, BLOCKERS_JS, BUTTONS_JS  # noqa: E402,F401
from career_apply_fields import (  # noqa: E402,F401
    APPLY_RX, NEXT_RX, SUBMIT_RX, COOKIE_RX, SUCCESS_RX, LOGIN_WALL_RX, CLOSED_RX, SUCCESS_URL_RX, ALREADY_APPLIED_RX, FORM_HOST_RX,
    GENDER_RX, is_form_host, STOPWORDS, title_matches, digits, _as_dict, education_from_text, DEGREE_ALIASES,
    degree_wants, branch_of, best_overlap, facts, norm, blob, SKILL_EXP_RX, NO_LLM, DEMOGRAPHIC_RX, DECLINE_RX,
    MARKETING_RX, CONSENT_RX, RULES, intent, parse_days, parse_years_range, pick_option, nearest_numeric, money,
    yesno)
from career_apply_decide import (  # noqa: E402,F401
    MAX_LLM_QUESTIONS, explicit_bool, decide, MAX_USER_QUESTIONS, _ask_missing, tailored_cover, _decide, make_asker)
from career_apply_browser import (  # noqa: E402,F401
    SHOTS, MAX_STEPS, CONFIRMATION_WAIT_MS, submission_evidence, _field_errors, _application_surface, settle, _scopes, _collect, _looks_like_application, _find_form, _blockers, _buttons,
    _click_button, _dismiss_cookies, _open_apply, _apply_action, _body_text, _new_text, _wait_render,
    _reach_form, apply_one, make_account, make_user_asker, make_human)
from career_apply_select import BOARD_RX, is_company_page, _cfg, _day_start, eligible, record  # noqa: E402,F401


# ---------------------------------------------------------------- batch runner (CLI used by the autopilot)
def launch(p, headless: bool = True):
    if headless:
        try:
            import moli_client
            if moli_client.is_moli_available():
                return p.chromium.connect_over_cdp(moli_client.MOLI_URL)
        except Exception:
            pass  # Fall back to local Chromium launch
    import browser_runtime
    return p.chromium.launch(headless=headless, args=["--disable-blink-features=AutomationControlled"],
                             executable_path=browser_runtime.executable(p))


def launch_visible(p):
    """Visible Chromium with the saved career profile (cookies of earlier sign-ins), for the user's help in noVNC."""
    import browser_runtime
    (ROOT / ".profiles" / "career").mkdir(parents=True, exist_ok=True)
    sc = p.chromium.launch_persistent_context(str(ROOT / ".profiles" / "career"), headless=False,
                                              args=["--disable-blink-features=AutomationControlled"],
                                              viewport={"width": 1280, "height": 860}, locale="en-IN",
                                              executable_path=browser_runtime.executable(p))
    if not sc.pages:
        sc.new_page()
    return sc


NEEDS_WINDOW = ("captcha", "login")  # results the user can clear only in a visible browser


def run_batch(profile: dict, jobs: list, dry: bool, emit=print, pause=(6, 14), launch_fn=launch, visible_fn=launch_visible,
              on_result=None) -> list:
    """Every job runs headless first (Moli when available, ~40 MB). A job stopped by a CAPTCHA or a login wall the bot
    could not get past is retried once in visible Chromium with the user's help; OTPs and questions need no window."""
    from playwright.sync_api import sync_playwright
    import composer
    rt = ""
    rp = (profile.get("applicant") or {}).get("resume_path", "")
    if rp and Path(rp).exists():
        rt = composer.resume_text(rp)
    F = facts(profile, rt)
    results = []
    can_help = make_human(profile, {}) is not None and not dry
    retry = []  # indexes into results

    def one(ctx, j, human):
        ctx.set_default_timeout(15000)
        ctx.set_default_navigation_timeout(45000)
        Fj = {**F, "cover_note": tailored_cover(F, j)}
        try:
            import form_qa
            Fj["qa"] = form_qa.answers(company=j.get("company", ""))
        except Exception:
            Fj["qa"] = {}
        return apply_one(ctx, j, Fj, dry, make_asker(Fj, j), human=human,
                         account=None if dry else make_account(profile, Fj, j),
                         ask_user=None if dry else make_user_asker(profile, j))

    def stopped() -> bool:
        return (ROOT / "data" / "STOP").exists()

    with sync_playwright() as p:
        browser = launch_fn(p, headless=True)
        try:
            for j in jobs:
                if stopped():
                    break
                ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=False, locale="en-IN")
                try:
                    r = one(ctx, j, None)
                finally:
                    try:
                        ctx.close()
                    except Exception:  # noqa: BLE001
                        pass
                results.append(r)
                if can_help and r.get("status") in NEEDS_WINDOW:
                    retry.append(len(results) - 1)
                else:
                    if on_result is not None:
                        on_result(j, r)  # persist before another job can start or the batch can be interrupted
                    emit("RESULT " + json.dumps(r))
                time.sleep(random.uniform(*pause))
        finally:
            browser.close()

        shared = None
        try:
            for i in retry:
                if not stopped():
                    j = jobs[i]
                    try:
                        if shared is None or not shared.pages:
                            shared = visible_fn(p)
                        results[i] = one(shared, j, make_human(profile, j))
                    except Exception as e:  # noqa: BLE001 - the first-pass result stands
                        emit(f"visible retry failed for {j.get('id')}: {type(e).__name__}")
                    finally:
                        try:
                            while shared is not None and len(shared.pages) > 1:
                                shared.pages[-1].close()
                        except Exception:  # noqa: BLE001
                            pass
                if on_result is not None:
                    on_result(jobs[i], results[i])
                emit("RESULT " + json.dumps(results[i]))
        finally:
            if shared is not None:
                shared.close()
    return results


def alert(profile: dict, job: dict, r: dict) -> None:
    try:
        import notify
        status_label = {"applied": "✅ Verified & Applied", "unconfirmed": "⚠️ Submitted (Awaiting Confirmation)"}.get(r["status"], r["status"])
        notify.telegram(profile, f"Career Form Submission:\nStatus: {status_label}\nRole: {job.get('title')}\nCompany: {job.get('company')}")
    except Exception:  # noqa: BLE001
        pass


def main(params: dict) -> dict:
    import core
    profile = core.load_profile()
    dry = bool(params.get("dry", True))
    jobs, why = eligible(profile, params.get("job_ids"), params.get("limit"), dry)
    resolution = None
    if params.get("resolve_links") and (jobs or why == "no eligible company-page jobs"):
        import career_resolve
        c = _cfg(profile)
        resolution = career_resolve.resolve_phase(
            params.get("job_ids"), int(c.get("career_resolve_max_per_run", 15)),
            use_firecrawl=bool(c.get("career_resolve_firecrawl", True)))
        jobs, why = eligible(profile, params.get("job_ids"), params.get("limit"), dry)
    summary = {"dry_run": dry, "selected": len(jobs), "applied": 0, "already_applied": 0, "dry_filled": 0, "failed": 0, "results": []}
    if resolution is not None:
        summary["career_resolve"] = resolution
    if not jobs:
        summary["skipped"] = why
        return summary
    results = run_batch(profile, jobs, dry, on_result=lambda j, r: record(j, r, dry))
    by_id = {j["id"]: j for j in jobs}
    for r in results:
        j = by_id[r["job_id"]]
        if r["status"] in ("applied", "unconfirmed") and not dry:
            alert(profile, j, r)
        key = {"applied": "applied", "already_applied": "already_applied", "dry_filled": "dry_filled"}.get(r["status"], "failed")
        summary[key] += 1
        summary["results"].append({"job": f"{j.get('title')} @ {j.get('company')}", "status": r["status"], "reason": r["reason"],
                                   "filled": r["filled"]})
    return summary


if __name__ == "__main__":
    import core
    result = main(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})
    core.save_run_summary({
        "applications_submitted": 0 if result["dry_run"] else result["applied"],
        "applications_needing_review": result["failed"],
        "previewed": result["dry_filled"],
    }, kind="career-apply")
    print("SUMMARY " + json.dumps(result, indent=2, default=str), flush=True)
