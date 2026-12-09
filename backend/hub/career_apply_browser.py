"""Career-page form filler (career_apply.py): the browser part. Reach the form, fill it step by step, submit, and the
helpers that hand a login / CAPTCHA / question to the user.

career_apply re-exports every name.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from career_apply_decide import MAX_USER_QUESTIONS, _ask_missing, decide
from career_apply_fields import (APPLY_RX, CLOSED_RX, COOKIE_RX, LOGIN_WALL_RX, NEXT_RX, SUBMIT_RX, SUCCESS_RX, SUCCESS_URL_RX,
                                 intent, is_form_host, title_matches)
from career_apply_js import BLOCKERS_JS, BUTTONS_JS, COLLECT_JS

ROOT = Path(__file__).resolve().parent.parent  # same as career_apply.ROOT; SHOTS is built from it at import, as before


SHOTS = ROOT / "data" / "career_apply"
MAX_STEPS = 6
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
    has_file = any(d["kind"] == "file" for d in descs)
    ident = any(intent(d) in ("email", "first", "last", "name", "phone") for d in fillable)
    return ident and (has_file or len(fillable) >= 3)


def _find_form(page):
    """-> (scope, descs) of the first frame that holds an application form, else (None, [])."""
    for sc in _scopes(page):
        descs = _collect(sc)
        if _looks_like_application(descs):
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


def _click_button(scope, b):
    scope.locator(f'[data-ajsb="{b["i"]}"]').first.click(timeout=8000)


def _dismiss_cookies(page):
    try:
        for b in _buttons(page):
            if COOKIE_RX.match(b["text"]) and b["tag"] != "a":
                _click_button(page, b)
                page.wait_for_timeout(500)
                return
    except Exception:  # noqa: BLE001
        pass


def _open_apply(ctx, page):
    """On a job description: follow its Apply link/button. Returns the page to continue on (a new tab if one opened),
    or None when the page offers several different Apply targets (a job LIST, not one job)."""
    cands = [b for b in _buttons(page) if not b["disabled"] and APPLY_RX.match(b["text"])]
    if len({b["href"] or b["i"] for b in cands}) > 1 and len({b["href"] for b in cands if b["href"]}) != 1:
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
            loc.fill(val, timeout=6000)
            if d.get("role") == "combobox":  # type-ahead dropdown: pick the first suggestion
                scope.page.wait_for_timeout(600) if hasattr(scope, "page") else None
                loc.press("ArrowDown", timeout=3000)
                loc.press("Enter", timeout=3000)
        elif act == "select":
            loc.select_option(index=val, timeout=6000)
        elif act == "choose":  # radio group
            scope.locator(f'[data-ajs="{d["options"][val]["i"]}"]').first.check(timeout=6000, force=True)
        elif act == "check":
            loc.check(timeout=6000, force=True)
        elif act == "upload":
            loc.set_input_files(val, timeout=8000)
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
        if title_matches(title, body) or CLOSED_RX.search(body) or _find_form(page)[0] is not None:
            return
        page.wait_for_timeout(800)


def _reach_form(ctx, page, job: dict, res: dict, check_title: bool = True):
    """Open the application form from where `page` is. -> (page, scope, descs); scope None = res says why."""
    scope, descs = _find_form(page)
    if scope is None and check_title:
        _wait_render(page, job.get("title", ""))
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
        b = _blockers(page)
        if b["challenge"]:
            res.update(status="captcha", reason="CAPTCHA on the page")
            return page, None, []
        nxt = _open_apply(ctx, page)
        if nxt is None:
            res.update(status="no_form", reason="several Apply buttons: this is a job list, not one job")
            return page, None, []
        hops += 1
        if nxt is not page:
            page = nxt
        settle(page)
        _dismiss_cookies(page)
        scope, descs = _find_form(page)
    if scope is None:
        b = _blockers(page)
        if b["password"] or LOGIN_WALL_RX.search(b["body"]):
            res.update(status="login", reason="needs an account / login")
        elif b["challenge"]:
            res.update(status="captcha", reason="CAPTCHA on the page")
        else:
            res.update(status="no_form", reason="no application form found")
    return page, scope, descs


def apply_one(ctx, job: dict, F: dict, dry: bool, ask=None, shot_dir: Path = SHOTS, step_pause_ms: int = 700, human=None,
              account=None, ask_user=None) -> dict:
    """Try to apply to one job. Never raises. Result: {status, reason, filled, steps, screenshot}.

    status: applied | dry_filled | unconfirmed | unresolved | captcha | login | no_form | error
    human(page, kind, reason) -> bool: hand a login wall / CAPTCHA to the user (see attention.py) and wait; True = the user
    finished it and the run continues on the same page. None = stop at such pages, as before.
    account(page) -> 'ok' | 'captcha' | 'failed' | 'skipped': sign up / sign in by itself first (account_step.py).
    ask_user(question, options) -> str | None: a required question nothing else can answer is asked in the app.
    """
    res = {"job_id": job.get("id"), "url": job.get("url"), "status": "error", "reason": "", "filled": 0, "steps": 0, "screenshot": ""}
    page = None
    asked = set()
    opened_pages = set()
    budget = {"left": MAX_USER_QUESTIONS}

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
            b = _blockers(page)
            if b["challenge"]:
                if hand_over("human_check", "CAPTCHA on the form"):
                    continue
                res.update(status="captcha", reason="CAPTCHA on the form")
                return res
            if b["password"]:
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
            plan, bad = [], []
            for d in descs:
                act, val, note = decide(d, F, job, ask)
                if act == "unresolved":
                    bad.append(f"{(d.get('label') or d.get('name') or d['kind'])[:60]} ({note})")
                elif act != "skip":
                    plan.append((d, act, val))
            if bad:
                if ask_user is not None and _ask_missing(descs, F, job, ask_user, budget, ask):
                    continue  # the user answered in the app: plan this step again with the answers
                try:
                    import form_qa
                    for d in descs:
                        if decide(d, F, job, ask)[0] == "unresolved" and d["kind"] not in ("file", "checkbox"):
                            form_qa.record_unanswered(d.get("label") or d.get("name") or "",
                                                      [o.get("text", "") for o in d.get("options") or [] if not o.get("placeholder")],
                                                      job.get("company", ""))
                except Exception:  # noqa: BLE001 - bookkeeping must not change the result
                    pass
                res.update(status="unresolved", reason="required fields not answerable: " + "; ".join(bad[:5]) +
                           " (saved: answer it once in the app under form_questions and it is reused)")
                return res
            for d, act, val in plan:
                if _apply_action(scope, d, act, val):
                    res["filled"] += 1
                else:
                    if d.get("required"):
                        res.update(status="unresolved", reason=f"could not fill required field {(d.get('label') or d['kind'])[:50]}")
                        return res
            page.wait_for_timeout(step_pause_ms)

            btns = [x for x in _buttons(scope) if not x["disabled"]]
            submit = next((x for x in btns if SUBMIT_RX.match(x["text"]) and x["tag"] != "a"), None)
            nxt = next((x for x in btns if NEXT_RX.match(x["text"])), None)
            final = submit is not None and nxt is None
            if final or nxt is None:
                shot_dir.mkdir(parents=True, exist_ok=True)
                shot = shot_dir / f"{job.get('id') or 'job'}-{int(time.time())}.png"
                try:
                    page.screenshot(path=str(shot), full_page=True)
                    res["screenshot"] = str(shot)
                except Exception:  # noqa: BLE001
                    pass
            if dry:
                res.update(status="dry_filled", reason="DRY-RUN: form filled, not submitted" + ("" if final else " (stopped before the last step)"))
                if not final and nxt is None and submit is None:
                    res["reason"] = "DRY-RUN: filled, but no Submit/Next button recognised"
                return res
            if final:
                before = _body_text(page)
                url_before = page.url
                _click_button(scope, submit)
                for _ in range(12):  # wait up to ~12 s for the page's reaction
                    page.wait_for_timeout(1000)
                    after = _body_text(page)
                    if SUCCESS_RX.search(_new_text(before, after)) or (page.url != url_before and SUCCESS_URL_RX.search(page.url)):
                        res.update(status="applied", reason="confirmation shown")
                        return res
                errs = _new_text(before, after)
                hint = re.search(r"(required|invalid|error|please (enter|select|fill|provide)|must)[^\n]{0,80}", errs, re.I)
                res.update(status="unconfirmed", reason="no confirmation after Submit" + (f": {hint.group(0)[:100]}" if hint else ""))
                return res
            if nxt is None:
                res.update(status="no_form", reason="no Next/Submit button found")
                return res
            _click_button(scope, nxt)
            settle(page, 4000, 800)
            sc2, _ = _find_form(page)
            scope = sc2 or scope
        res.update(status="unresolved", reason=f"form has more than {MAX_STEPS} steps")
        return res
    except Exception as e:  # noqa: BLE001 - one broken site must not stop the batch
        res.update(status="error", reason=f"{type(e).__name__}: {str(e)[:150]}")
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
