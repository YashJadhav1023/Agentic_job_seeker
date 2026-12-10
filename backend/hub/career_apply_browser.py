"""Career-page form filler (career_apply.py): the browser part. Reach the form, fill it step by step, submit, and the
helpers that hand a login / CAPTCHA / question to the user.

career_apply re-exports every name.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse

from career_apply_decide import MAX_USER_QUESTIONS, _ask_missing, decide
from career_apply_fields import (APPLY_RX, CLOSED_RX, COOKIE_RX, LOGIN_WALL_RX, NEXT_RX, SUBMIT_RX, SUCCESS_RX, ALREADY_APPLIED_RX,
                                 digits, intent, is_form_host, title_matches, norm)
from career_apply_js import BLOCKERS_JS, BUTTONS_JS, COLLECT_JS, FIELD_ERRORS_JS, SURFACE_JS

CONFIRMATION_WAIT_MS = 12000
STEP_WAIT_MS = 3000

ROOT = Path(__file__).resolve().parent.parent  # same as career_apply.ROOT; SHOTS is built from it at import, as before


SHOTS = ROOT / "data" / "career_apply"
MAX_STEPS = 10
# ---------------------------------------------------------------- browser part
def settle(page, ms: int = 5000, extra: int = 400) -> None:
    """Wait until the page stops loading (bounded), then a short extra pause for client-side rendering."""
    try:
        page.wait_for_load_state("networkidle", timeout=ms)
    except Exception:  # noqa: BLE001 - chatty pages never go idle; carry on after the bound
        pass
    page.wait_for_timeout(extra)


def _scopes(page):
    return [page] + [f for f in page.frames if f != page.main_frame]


def _collect(scope) -> list:
    try:
        return scope.evaluate(COLLECT_JS)
    except Exception:  # noqa: BLE001 - frame navigated away / cross-origin quirk
        return []


def _looks_like_application(descs: list) -> bool:
    fillable = [d for d in descs if d["kind"] != "checkbox"]
    has_file = any(d["kind"] == "file" and intent(d) == "resume" for d in descs)
    ident = any(intent(d) in ("email", "first", "last", "name", "phone") for d in fillable)
    return ident and (has_file or len(fillable) >= 3)


def _find_form(page, in_progress: bool = False):
    """-> (scope, descs) of the first frame that holds an application form, else (None, [])."""
    for sc in _scopes(page):
        descs = _collect(sc)
        if _looks_like_application(descs):
            return sc, descs
        surface = _application_surface(sc)
        if surface.get("application") or (in_progress and surface.get("form") and descs):
            buttons = _buttons(sc)
            # A disabled Next (waiting for required input) is still a real form.
            if any(_button_match(b, NEXT_RX) or _button_match(b, SUBMIT_RX) for b in buttons):
                return sc, descs  # one screening question or a review page can have no identity controls
            if surface.get("application") and descs:
                return sc, descs
    return None, []


def _blockers(page) -> dict:
    out = {"challenge": False, "password": False, "body": ""}
    for sc in _scopes(page):
        try:
            r = sc.evaluate(BLOCKERS_JS)
        except Exception:  # noqa: BLE001
            continue
        out["challenge"] |= r["challenge"]
        out["password"] |= r["password"]
        out["body"] += "\n" + r["body"]
    return out


def _buttons(scope) -> list:
    try:
        return scope.evaluate(BUTTONS_JS)
    except Exception:  # noqa: BLE001
        return []


def _button_match(b, rx) -> bool:
    return not b.get("cookie") and any(rx.match(t) for t in (b.get("text", ""), b.get("aria", "")) if t)


def _apply_candidates(page, platform="career"):
    cands = [b for b in _buttons(page) if not b["disabled"] and _button_match(b, APPLY_RX)
             and not (b.get("form") and b.get("type") == "submit")]
    if platform == "linkedin":
        easy = [b for b in cands if any(re.match(r"^easy apply\b", t, re.I) for t in (b.get("text", ""), b.get("aria", "")))]
        # LinkedIn's plain Apply commonly opens an employer site. Keep the
        # LinkedIn application route separate from the employer-career route.
        return easy
    if platform == "naukri":
        return [b for b in cands if not any(re.match(r"^apply on (?:the )?(?:company|employer)", t, re.I)
                                            for t in (b.get("text", ""), b.get("aria", "")))]
    return cands


def _login_required(page, blockers):
    url = urlparse(page.url)
    return (blockers["password"] or bool(LOGIN_WALL_RX.search(blockers["body"]))
            or bool(re.search(r"/(?:authwall|checkpoint|login|signin|nlogin)(?:[/.]|$)", url.path, re.I))
            or (url.hostname or "").lower() == "login.naukri.com")


def _blocked(page, res) -> bool:
    b = _blockers(page)
    if b["challenge"]:
        res.update(status="captcha", reason="CAPTCHA / human verification on the page")
        return True
    if _login_required(page, b):
        res.update(status="login", reason="needs an account / login")
        return True
    return False


def _click_button(scope, b):
    scope.locator(f'[data-ajsb="{b["i"]}"]').first.click(timeout=8000)


def _dismiss_cookies(page):
    try:
        for b in _buttons(page):
            if b.get("cookie") and COOKIE_RX.match(b["text"]) and b["tag"] != "a":
                _click_button(page, b)
                page.wait_for_timeout(500)
                return
    except Exception:  # noqa: BLE001
        pass


def _unique_apply(cands):
    if len(cands) > 1 and len({b["href"] for b in cands}) != 1:
        return None
    if len(cands) > 1 and not cands[0]["href"]:
        # Sticky duplicate native controls occur on job details, but only a
        # single clearly designated portal control is safe to disambiguate.
        native = [b for b in cands if b.get("portal")]
        if len(native) != 1:
            return None
        cands = native
    return cands


def _open_apply(ctx, page, cands=None):
    """Follow one unambiguous Apply action; never retry a possibly dispatched click."""
    cands = _unique_apply(_apply_candidates(page) if cands is None else cands)
    if cands is None:
        return None
    for b in cands[:1]:
        before_pages = set(ctx.pages)
        try:
            with ctx.expect_page(timeout=2500) as newp:
                _click_button(page, b)
            np = newp.value
            np.wait_for_load_state("domcontentloaded", timeout=20000)
            return np
        except Exception:  # noqa: BLE001 - no new tab: same-page navigation or a modal
            settle(page, 4000, 600)
            extra = [p for p in ctx.pages if p not in before_pages]
            return extra[0] if extra else page
    return page


def _apply_action(scope, d, act, val) -> bool:
    loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
    try:
        if act == "fill":
            loc.fill(str(val), timeout=6000)
            if d.get("role") == "combobox":
                # A typed city is not necessarily the first suggestion. Select only a matching visible value.
                loc.page.wait_for_timeout(600)
                options = scope.locator('[role=option]')
                matches = [o for o in options.all() if o.is_visible() and norm(o.inner_text()) == norm(val)]
                if len(matches) != 1:
                    return False
                matches[0].click(timeout=3000)
            actual = loc.input_value()
            matches_value = digits(actual) == digits(val) if intent(d) == "phone" else norm(actual) == norm(val)
            if not actual.strip() or not matches_value:
                return False
        elif act == "select":
            loc.select_option(index=val, timeout=6000)
            if loc.input_value() != str(d["options"][val].get("value", "")):
                return False
        elif act == "choose":  # radio group
            target = scope.locator(f'[data-ajs="{d["options"][val]["i"]}"]').first
            if target.get_attribute("role") == "radio" and target.evaluate("e => e.tagName") != "INPUT":
                target.click(timeout=6000)
                return target.get_attribute("aria-checked") == "true"
            target.check(timeout=6000, force=True)
            return target.is_checked()
        elif act in ("check", "uncheck"):
            checked = act == "check"
            if loc.get_attribute("role") == "checkbox" and loc.evaluate("e => e.tagName") != "INPUT":
                if (loc.get_attribute("aria-checked") == "true") != checked:
                    loc.click(timeout=6000)
                return (loc.get_attribute("aria-checked") == "true") == checked
            loc.set_checked(checked, timeout=6000, force=True)
            return loc.is_checked() == checked
        elif act == "upload":
            loc.set_input_files(val, timeout=8000)
            return loc.evaluate("e => e.files.length > 0")
        return True
    except Exception:  # noqa: BLE001
        return False


def _body_text(page) -> str:
    try:
        return "\n".join(sc.evaluate("() => document.body ? document.body.innerText : ''") for sc in _scopes(page))
    except Exception:  # noqa: BLE001
        return ""


def _new_text(before: str, after: str) -> str:
    seen = {ln.strip() for ln in before.splitlines()}
    return "\n".join(ln.strip() for ln in after.splitlines() if ln.strip() and ln.strip() not in seen)


def _wait_render(page, title: str, ms: int = 10000) -> None:
    """Single-page apps (Workday, Oracle, SuccessFactors) show a shell first and render the job a few seconds later."""
    end = time.time() + ms / 1000
    while time.time() < end:
        body = _blockers(page)["body"]
        if CLOSED_RX.search(body) or _find_form(page)[0] is not None or _apply_candidates(page):
            return
        if _blocked(page, {}):
            return
        page.wait_for_timeout(800)


def _reach_form(ctx, page, job: dict, res: dict, check_title: bool = True):
    """Open the application form from where `page` is. -> (page, scope, descs); scope None = res says why."""
    platform = res.get("application_method", "career")
    if _blocked(page, res):
        return page, None, []
    scope, descs = _find_form(page)
    if check_title and scope is not None and not is_form_host(page.url) and not title_matches(job.get("title", ""), _body_text(page)):
        res.update(status="no_form", reason="the form does not mention the selected job title")
        return page, None, []
    if ALREADY_APPLIED_RX.search(_body_text(page)):
        res.update(status="already_applied", reason="the selected job shows a preexisting application", historical_confirmation=True)
        return page, None, []
    if scope is None and check_title:
        _wait_render(page, job.get("title", ""))
        if _blocked(page, res):
            return page, None, []
        scope, descs = _find_form(page)
    hops = 0
    if scope is None and check_title:
        body = _blockers(page)["body"]
        if CLOSED_RX.search(body):
            res.update(status="closed", reason="the job is closed / no longer accepting applications")
            return page, None, []
        if not (is_form_host(page.url) or is_form_host(job.get("url", ""))) and not title_matches(job.get("title", ""), body):
            res.update(status="no_form", reason="the page does not mention the job title (wrong or removed page)")
            return page, None, []
    while scope is None and hops < 2:  # a job description page: go through its Apply button
        if _blocked(page, res):
            return page, None, []
        cands = _apply_candidates(page, platform)
        if not cands:
            buttons = _buttons(page)
            if platform in ("linkedin", "naukri") and any(_button_match(x, APPLY_RX) and not x["disabled"] for x in buttons):
                res.update(status="no_form", reason=f"no supported {platform.title()} Apply control; this posting may use an external application route")
            elif any(_button_match(x, APPLY_RX) for x in buttons):
                res.update(status="no_form", reason="application control is disabled or requires manual review")
            else:
                res.update(status="no_form", reason="no supported Apply control or application form found")
            return page, None, []
        if _unique_apply(cands) is None:
            res.update(status="no_form", reason="several Apply buttons: this is a job list or an ambiguous application route")
            return page, None, []
        if (ROOT / "data" / "STOP").exists():
            res.update(status="stopped", reason="kill switch requested before application action")
            return page, None, []
        one_click = platform == "naukri"
        entry_url = page.url
        before_apply = _body_text(page)
        if one_click:
            if res.get("dry_run"):
                res.update(status="preview_ready", reason="Naukri Apply may submit immediately; preview stopped before that action")
                return page, None, []
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before submission")
                return page, None, []
            res["submission_attempted"] = True
        nxt = _open_apply(ctx, page, cands)
        if nxt is None:
            res.update(status="no_form", reason="several Apply buttons: this is a job list, not one job")
            return page, None, []
        hops += 1
        if nxt is not page:
            page = nxt
        settle(page)
        _dismiss_cookies(page)
        if _blocked(page, res):
            return page, None, []
        scope, descs = _find_form(page, in_progress=True)
        if one_click:
            deadline = time.monotonic() + CONFIRMATION_WAIT_MS / 1000
            while True:
                evidence = submission_evidence(before_apply, _body_text(page))
                if evidence:
                    res.update(status="applied", reason="new confirmation after Naukri Apply", submission_confirmed=True,
                               evidence=evidence, confirmation_url=page.url)
                    return page, None, []
                if scope is not None:
                    break
                current = _blockers(page)
                if current["challenge"] or _login_required(page, current):
                    _blocked(page, res)
                    return page, None, []
                if time.monotonic() >= deadline:
                    res.update(status="unconfirmed", reason="Naukri Apply was clicked but no confirmation or application form appeared")
                    return page, None, []
                page.wait_for_timeout(250)
                scope, descs = _find_form(page, in_progress=True)
        if ALREADY_APPLIED_RX.search(_body_text(page)) and not res["submission_attempted"]:
            res.update(status="already_applied", reason="the selected job shows a preexisting application", historical_confirmation=True)
            return page, None, []
        if scope is None and nxt is not None and page.url == entry_url:
            # A click may open a delayed modal. Wait for it, but never repeat
            # the initial Apply action on the unchanged page.
            deadline = time.monotonic() + STEP_WAIT_MS / 1000
            while time.monotonic() < deadline:
                if _blocked(page, res):
                    return page, None, []
                page.wait_for_timeout(250)
                scope, descs = _find_form(page, in_progress=True)
                if scope is not None:
                    break
            if scope is None and page.url == entry_url:
                break
    if scope is None:
        if not _blocked(page, res):
            res.update(status="no_form", reason="no application form found")
    return page, scope, descs


def apply_one(ctx, job: dict, F: dict, dry: bool, ask=None, shot_dir: Path = SHOTS, step_pause_ms: int = 700, human=None,
              account=None, ask_user=None, platform: str = "career") -> dict:
    """Try to apply to one job. Never raises. Result: {status, reason, filled, steps, screenshot}.

    status: applied | already_applied | dry_filled | unconfirmed | unresolved | captcha | login | no_form | error | stopped
    human(page, kind, reason) -> bool: hand a login wall / CAPTCHA to the user (see attention.py) and wait; True = the user
    finished it and the run continues on the same page. None = stop at such pages, as before.
    account(page) -> 'ok' | 'captcha' | 'failed' | 'skipped': sign up / sign in by itself first (account_step.py).
    ask_user(question, options) -> str | None: a required question nothing else can answer is asked in the app.
    """
    if platform not in {"career", "linkedin", "naukri"}:
        raise ValueError("unsupported application platform")
    job = {**job, "application_method": platform}
    res = {"job_id": job.get("id"), "url": job.get("url"), "status": "error", "reason": "", "filled": 0, "steps": 0,
           "screenshot": "", "dry_run": bool(dry), "application_method": platform, "submission_confirmed": False, "submission_attempted": False,
           "evidence": "", "field_failures": []}
    page = None
    asked = set()
    opened_pages = set()
    budget = {"left": MAX_USER_QUESTIONS}
    advanced = set()

    def hand_over(kind: str, reason: str) -> bool:
        if human is None or kind in asked:
            return False
        asked.add(kind)
        try:
            return bool(human(page, kind, reason))
        except Exception:  # noqa: BLE001 - help that fails is no help; the job just stops as before
            return False

    def own_account() -> str:
        if account is None:
            return "failed"
        try:
            return account(page) or "failed"
        except Exception:  # noqa: BLE001 - a broken sign-up page falls back to the user
            return "failed"

    def past_login(reason: str):
        """-> 'account' (the bot got past it), 'human' (the user did), or None."""
        st = own_account()
        if st == "ok":
            return "account"
        if st == "captcha" and hand_over("human_check", "CAPTCHA on the sign-up / sign-in page"):
            if own_account() == "ok":
                return "account"
        return "human" if hand_over("login", reason) else None
    try:
        page = ctx.new_page()
        opened_pages.add(page)
        page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
        settle(page)
        _dismiss_cookies(page)
        page, scope, descs = _reach_form(ctx, page, job, res)
        if page not in opened_pages:
            opened_pages.add(page)
        if scope is None and res["status"] in ("login", "captcha"):
            ok = past_login(res["reason"]) if res["status"] == "login" else hand_over("human_check", res["reason"])
            if ok:
                settle(page)
                _dismiss_cookies(page)
                res.update(status="error", reason="")
                page, scope, descs = _reach_form(ctx, page, job, res, check_title=False)
                if page not in opened_pages:
                    opened_pages.add(page)
        if scope is None:
            return res

        for step in range(MAX_STEPS):
            res["steps"] = step + 1
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before submission")
                return res
            b = _blockers(page)
            if b["challenge"]:
                if hand_over("human_check", "CAPTCHA on the form"):
                    continue
                res.update(status="captcha", reason="CAPTCHA on the form")
                return res
            if _login_required(page, b):
                how = past_login("the form asks to create an account / log in")
                if how == "account":  # the bot signed up / in: the page moved on, find the form again
                    res.update(status="error", reason="")
                    page, scope, descs = _reach_form(ctx, page, job, res, check_title=False)
                    if page not in opened_pages:
                        opened_pages.add(page)
                    if scope is None:
                        return res
                    continue
                if how == "human":
                    settle(page)
                    scope = _find_form(page)[0] or scope
                    continue
                res.update(status="login", reason="the form asks to create an account / log in")
                return res
            descs = _collect(scope)
            plan, bad, missing = [], [], []
            for d in descs:
                act, val, note = decide(d, F, job, ask)
                if act == "unresolved":
                    bad.append(f"{(d.get('label') or d.get('name') or d['kind'])[:60]} ({note})")
                    missing.append(d)
                elif act != "skip":
                    plan.append((d, act, val))
            if bad:
                if ask_user is not None and _ask_missing(missing, F, job, ask_user, budget):
                    continue  # the user answered in the app: plan this step again with the answers
                try:
                    import form_qa
                    for d in missing:
                        if d["kind"] != "file" and intent(d) != "marketing":
                            form_qa.record_unanswered(d.get("label") or d.get("name") or "",
                                                      [o.get("text", "") for o in d.get("options") or [] if not o.get("placeholder")],
                                                      job.get("company", ""))
                except Exception:  # noqa: BLE001 - bookkeeping must not change the result
                    pass
                res.update(status="unresolved", reason="required fields not answerable: " + "; ".join(bad[:5]) +
                           " (answer in the app under form_questions; employer-specific answers stay with this company)")
                return res
            for d, act, val in plan:
                if _apply_action(scope, d, act, val):
                    res["filled"] += 1
                else:
                    res["field_failures"].append((d.get("label") or d.get("name") or d["kind"])[:120])
                    if d.get("required"):
                        res.update(status="unresolved", reason=f"could not fill required field {(d.get('label') or d['kind'])[:50]}")
                        return res
            page.wait_for_timeout(step_pause_ms)
            if _blocked(page, res):
                return res
            errors = _field_errors(scope)
            if errors:
                res.update(status="unresolved", reason="field validation failed: " + "; ".join(errors)[:400])
                return res

            btns = _buttons(scope)
            next_controls = [x for x in btns if _button_match(x, NEXT_RX)]
            submit_controls = [x for x in btns if _button_match(x, SUBMIT_RX) and x["tag"] != "a"]
            nxt = next((x for x in next_controls if not x["disabled"]), None)
            submit = next((x for x in submit_controls if not x["disabled"]), None)
            if next_controls and not nxt:
                res.update(status="unresolved", reason="Next/Review is disabled after filling the form")
                return res
            if not nxt and submit_controls and not submit:
                res.update(status="unresolved", reason="Submit is disabled after filling the form")
                return res
            final = submit is not None and nxt is None
            if final or nxt is None:
                shot_dir.mkdir(parents=True, exist_ok=True)
                shot = shot_dir / f"{job.get('id') or 'job'}-{int(time.time())}.png"
                try:
                    page.screenshot(path=str(shot), full_page=True)
                    res["screenshot"] = str(shot)
                except Exception:  # noqa: BLE001
                    pass
            if dry and final:
                res.update(status="dry_filled", reason="DRY-RUN: reached final review, form filled, not submitted")
                return res
            if final:
                if (ROOT / "data" / "STOP").exists():
                    res.update(status="stopped", reason="kill switch requested before submission")
                    return res
                before = _body_text(page)
                res["submission_attempted"] = True  # a click error can occur after the browser dispatched the event
                _click_button(scope, submit)
                deadline = time.monotonic() + CONFIRMATION_WAIT_MS / 1000
                after = before
                while time.monotonic() < deadline:
                    page.wait_for_timeout(min(500, max(1, int((deadline - time.monotonic()) * 1000))))
                    after = _body_text(page)
                    evidence = submission_evidence(before, after)
                    if evidence:
                        res.update(status="applied", reason="new application confirmation shown", submission_confirmed=True,
                                   evidence=evidence, confirmation_url=page.url)
                        return res
                errs = _new_text(before, after)
                hint = re.search(r"(required|invalid|error|please (enter|select|fill|provide)|must)[^\n]{0,80}", errs, re.I)
                res.update(status="unconfirmed", reason="no confirmation after Submit" + (f": {hint.group(0)[:100]}" if hint else ""))
                return res
            if nxt is None:
                res.update(status="no_form", reason="no Next/Submit button found")
                return res
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before advancing the form")
                return res
            signature = _step_signature(scope, buttons=btns)
            if signature in advanced:
                res.update(status="unresolved", reason="application returned to a previously visited step; stopped to avoid repeated clicks")
                return res
            advanced.add(signature)
            _click_button(scope, nxt)
            settle(page, 4000, 800)
            deadline = time.monotonic() + STEP_WAIT_MS / 1000
            while True:
                if _blocked(page, res):
                    return res
                sc2, desc2 = _find_form(page, in_progress=True)
                if sc2 is not None:
                    updated = _step_signature(sc2, descs=desc2)
                    if updated != signature:
                        if updated in advanced:
                            res.update(status="unresolved", reason="application returned to a previously visited step; stopped to avoid repeated clicks")
                            return res
                        scope = sc2
                        break
                if time.monotonic() >= deadline:
                    errors = _field_errors(sc2) if sc2 is not None else []
                    res.update(status="unresolved", reason="Next/Review did not advance the application"
                               + (": " + "; ".join(errors)[:250] if errors else ""))
                    return res
                page.wait_for_timeout(250)
        res.update(status="unresolved", reason=f"form has more than {MAX_STEPS} steps")
        return res
    except Exception as e:  # noqa: BLE001 - one broken site must not stop the batch
        res.update(status="unconfirmed" if res["submission_attempted"] else "error",
                   reason=("submission may have been sent; " if res["submission_attempted"] else "") + f"{type(e).__name__}: {str(e)[:150]}")
        return res
    finally:
        for p in list(opened_pages):
            try:
                p.close()
            except Exception:  # noqa: BLE001
                pass


def make_account(profile: dict, F: dict, job: dict):
    """account() for apply_one: sign up / sign in on the career site by itself (account_step.py). The phone/email code
    is read from Gmail, or asked in the app; the job label goes into that request."""
    import account_step
    import attention
    import verify_mail
    from urllib.parse import urlparse
    label = " @ ".join(x for x in (job.get("title", ""), job.get("company", "")) if x)

    def account(page):
        return account_step.run(
            page, F, (urlparse(page.url).hostname or ""), False,
            ask_value=lambda kind, site, url, reason: attention.ask_value(kind, site, url, reason, job=label, profile=profile),
            wait_mail=lambda host, since: verify_mail.wait_for(profile, host, since))
    return account


def make_user_asker(profile: dict, job: dict):
    """ask_user() for apply_one: the question (and its options) appears in the app; the form waits for the answer."""
    import attention
    label = " @ ".join(x for x in (job.get("title", ""), job.get("company", "")) if x)
    site = job.get("company") or "A company"

    def ask_user(question, options):
        reason = question + (f" Options: {' / '.join(options)}" if options else "")
        return attention.ask_value("question", site, job.get("url", ""), reason, job=label, profile=profile)
    return ask_user


def make_human(profile: dict, job: dict):
    """human() for apply_one: notify the user and wait in the visible browser (attention.py). None when unavailable."""
    import attention
    if not attention.available(profile):
        return None
    from urllib.parse import urlparse

    def human(page, kind, reason):
        site = (urlparse(page.url).hostname or "the site").replace("www.", "")
        site = "Workday" if "myworkdayjobs" in site else site

        def cleared():
            b = _blockers(page)
            if kind == "human_check":
                return not b["challenge"]
            return not b["password"] and not LOGIN_WALL_RX.search(b["body"])
        return attention.ask_and_wait(kind, site, page.url, reason, cleared, job=f"{job.get('title')} @ {job.get('company')}",
                                      profile=profile, sleep=lambda sec: page.wait_for_timeout(int(sec * 1000)))
    return human


def _application_surface(scope) -> dict:
    try:
        return scope.evaluate(SURFACE_JS)
    except Exception:
        return {}


def submission_evidence(before: str, after: str) -> str:
    """Require a new, explicit application confirmation. URLs and generic thanks are insufficient."""
    previous = {norm(m.group(0)) for m in SUCCESS_RX.finditer(before)}
    for line in _new_text(before, after).splitlines():
        if re.search(r"\b(?:not|never|hasn['’]t|wasn['’]t|isn['’]t|unable|failed|could not|cannot)\b", line, re.I):
            continue
        match = SUCCESS_RX.search(line)
        if match and norm(match.group(0)) not in previous:
            return line[:300]
    return ""


def _field_errors(scope) -> list[str]:
    try:
        return scope.evaluate(FIELD_ERRORS_JS)
    except Exception:
        return []


def _step_signature(scope, descs=None, buttons=None):
    """Structural fingerprint; ignore filled values, checked state and transient validation text."""
    surface = _application_surface(scope)
    descs = _collect(scope) if descs is None else descs
    buttons = _buttons(scope) if buttons is None else buttons
    fields = tuple((d["kind"], norm(d.get("label")), d.get("name", ""), d.get("id", ""),
                    tuple(norm(o.get("text")) for o in d.get("options", []))) for d in descs)
    actions = tuple((norm(b.get("text")), norm(b.get("aria"))) for b in buttons
                    if _button_match(b, NEXT_RX) or _button_match(b, SUBMIT_RX))
    return (scope.url, surface.get("key"), norm(surface.get("heading")), fields, actions)
