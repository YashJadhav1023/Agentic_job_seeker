"""Get past a company career site's account wall by itself: sign in with the account saved for that site, or create one
(profile email + a generated password, terms ticked, marketing left off), then verify it with the code or link the site
emails. Only what a person must do goes to the user: a phone/email code that never arrives by mail (typed in the app)
and CAPTCHAs (remote browser, by the caller). Never on job boards, never in dry runs."""
from __future__ import annotations

import re
import time
from contextvars import ContextVar
from urllib.parse import urljoin, urlsplit

import site_accounts
import form_layouts

# Per application, including concurrent accounts that use the same portal.
_actions = ContextVar("account_layout_actions", default=None)
# What this run really did to get in (password accepted, account made, code or link used); empty = nothing proven.
_proof = ContextVar("account_sign_in_proof", default=None)
_account_key = ContextVar("account_store_key", default="")  # set once per run: later pages may not name the employer
WRONG_PASSWORD_RX = re.compile(
    r"\b(?:wrong|incorrect|invalid)\b[^.\n]{0,40}\b(?:password|credentials)\b|"
    r"\b(?:password|credentials)\b[^.\n]{0,40}\b(?:(?:is|are|was|were) (?:wrong|incorrect|invalid|not (?:correct|valid|recogni[sz]ed)))",
    re.I)

FIELDS_JS = r"""
() => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  document.querySelectorAll('[data-ajsa]').forEach(e => e.removeAttribute('data-ajsa'));
  const out = []; let n = 0;
  for (const el of document.querySelectorAll('input,select,textarea')) {
    const t = (el.type || '').toLowerCase();
    if (!vis(el) || el.disabled || el.closest("[hidden],[aria-hidden=true],[inert]") || ['hidden','submit','button','image','reset','file'].includes(t)) continue;
    const action = el.form?.getAttribute('action');
    const foreign = !!action && new URL(action, location.href).origin !== location.origin;
    let lab = '';
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) lab = l.innerText; }
    if (!lab && el.closest('label')) lab = el.closest('label').innerText;
    lab = lab || el.getAttribute('aria-label') || el.placeholder || '';
    el.setAttribute('data-ajsa', 'a' + (++n));
    out.push({form: el.form ? [...document.forms].indexOf(el.form) : -1, foreign, i: 'a' + n, tag: el.tagName.toLowerCase(), type: t, name: el.name || '', id: el.id || '', ac: el.autocomplete || '',
              label: lab.replace(/\s+/g, ' ').trim(), checked: !!el.checked});
  }
  return out;
}
"""

SIGNUP_BTN_RX = re.compile(r"create( an?| your)? (?:candidate )?(?:account|profile)|sign[ -]?up|register|join|get started", re.I)
SIGNIN_BTN_RX = re.compile(r"sign ?in|log ?in|continue|next", re.I)
SIGNIN_SUBMIT_RX = re.compile(r"sign ?in|log ?in", re.I)
EMAIL_LOGIN_BTN_RX = re.compile(
    r"continue with e-?mail|e-?mail me (?:a |the )?(?:code|link|magic link|one[- ]time)|"
    r"send (?:me )?(?:a |the )?(?:code|otp|link|magic link|verification|pin)|"
    r"get (?:a )?(?:code|link)|sign ?in|log ?in|continue|next|verify",
    re.I,
)
EMAIL_LOGIN_WALL_RX = re.compile(
    r"(?:sign|log)[ -]?in (?:with|using) (?:your )?e-?mail|one[- ]time (?:code|passcode|password|link)|"
    r"magic link|email (?:me )?(?:a |your )?(?:sign[- ]?in|verification|login) (?:code|link)",
    re.I,
)
VERIFY_BTN_RX = re.compile(r"verify|confirm|submit|continue|next|activate", re.I)
SIGNUP_LINK_RX = re.compile(r"create (?:an? |your )?(?:candidate )?(?:account|profile)|create one|sign[ -]?up|register|new (?:user|candidate|applicant)|join now", re.I)
SIGNIN_LINK_RX = re.compile(r"sign ?in|log ?in|already have an account", re.I)
SIGNIN_HEADING_RX = re.compile(r"\b(?:sign|log)[ -]?in\b", re.I)
SIGNUP_HEADING_RX = re.compile(r"\b(?:create (?:an |your )?account|sign[ -]?up|register)\b", re.I)
LOGIN_PATH_RX = re.compile(r"/(?:authwall|checkpoint|login|signin|nlogin|sso|auth)(?:[/.]|$)", re.I)
APP_FORM_ROLES = {"first", "last", "name", "phone", "linkedin", "country", "state", "city", "postal_code"}
PW_RULE_RX = re.compile(r"password (must|should|cannot|can't|may not|needs?)|special characters?|invalid password|password (is )?(too|not)",
                        re.I)
EXISTS_RX = re.compile(r"already (exists|registered|in use|have an account)|account with (this|that) e-?mail", re.I)
VERIFY_TEXT_RX = re.compile(
    r"verify your (e-?mail|account|phone|mobile)|check your (e-?mail|inbox|messages|phone)|"
    r"we(?:'ve| have)? sent|enter the (code|otp)|"
    r"(?:\ban?\s+)?(?:verification|confirmation|activation)?\s*e-?mail\s+(?:has\s+been|was)\s+sent|"
    r"confirm\s+your\s+e-?mail",
    re.I,
)
SMS_OTP_RX = re.compile(r"\b(?:sms|text message|mobile(?: number)?|phone(?: number)?|whatsapp)\b", re.I)
EMAIL_OTP_RX = re.compile(r"\b(?:e-?mail|inbox|mailbox)\b", re.I)
CODE_RX = re.compile(r"\b(code|otp|passcode|pin)\b|verif|one.?time", re.I)
NOT_CODE_RX = re.compile(r"country|zip|postal|area|promo|referr|coupon|invite|pin[\s_-]*code", re.I)


def in_account_recovery(url: str, body: str) -> bool:
    """A reset form, its email notice and its confirmation are still part of sign-in."""
    if re.search(r"/(?:forgot[-_]?password|reset[-_]?password|password[-_/]?(?:reset|recovery|forgot))"
                 r"(?:[/.]|$)", urlsplit(url).path, re.I):
        return True
    text = " ".join((body or "").lower().split())
    return bool(
        re.search(r"\b(?:password reset (?:link|email|request|sent|instructions)|"
                  r"reset (?:your |my )?password link|link to reset your password|create a new password|"
                  r"password (?:has been |was )?(?:successfully )?reset|passwort zurücksetzen|"
                  r"réinitialiser (?:votre |le )?mot de passe|restablecer (?:la |tu )?contraseña)\b", text)
        or (re.search(r"\breset (?:your |my )?password\b", text)
            and not re.search(r"\b(?:email address|username)\s*\*?\s*password\b", text))
        or re.search(r"\bforgot (?:your )?password\?? (?:enter |email address|we will |request |check your )", text)
    )


def _blob(f: dict) -> str:
    return " ".join([f["name"], f["id"], f["ac"], f["label"]]).lower()


def _role(f: dict) -> str:
    from career_apply_fields import is_captcha_text
    b, t = _blob(f), f["type"]
    if t == "password":
        return "password"
    if t == "checkbox":
        return "checkbox"
    if t == "radio":
        return "other"
    if is_captcha_text(b):
        return "captcha"
    if CODE_RX.search(b) and not NOT_CODE_RX.search(b) and t != "email":
        return "code"
    if t == "email" or re.search(r"e-?mail|user ?name", b):
        return "email"
    if re.search(r"first.?name|given", b):
        return "first"
    if re.search(r"last.?name|surname|family", b):
        return "last"
    if t == "tel" or re.search(r"phone|mobile", b):
        return "phone"
    if f.get("tag") == "textarea":
        return "other"
    if re.search(r"linked ?in", b):
        return "linkedin"
    if re.search(r"postal|zip.?code|\bzip\b|pin[\s_-]*code", b):
        return "postal_code"
    if re.search(r"\bcountry\b|\bnation\b", b) and not re.search(r"country[\s_-]*code", b):
        return "country"
    if re.search(r"\bstate\b(?!\s+your\b)|province", b):
        return "state"
    if re.search(r"\bcity\b|town|current.?location", b) and not re.search(r"(?:company|preferred)[\s_-]*city", b):
        return "city"
    if re.search(r"(^|\s)name($|\s)|full.?name", b):
        return "name"
    return "other"


def _same_site(source, target):
    try:
        a, b = urlsplit(source), urlsplit(urljoin(source, target))
        return (a.scheme == b.scheme and a.hostname and a.hostname == b.hostname
                and a.port == b.port and b.username is None and b.password is None
                and (a.scheme == "https" or (a.scheme == "http" and a.hostname in ("127.0.0.1", "localhost"))))
    except ValueError:
        return False


def _account_link(source, target):
    if not _same_site(source, target):
        return False
    from ats import portals
    return portals.consistent(source, urljoin(source, target))


def _account_origin(scope, host):
    url = getattr(scope, "url", "")
    return _same_site(url, url) and urlsplit(url).hostname == host


def _account_action(b):
    label = b.get("text") or b.get("aria") or ""
    return not (b.get("disabled") or b.get("cookie")
                or re.search(r"\b(?:employee|internal|staff|marketing|newsletter|google|linkedin|apple|"
                             r"facebook|indeed|xing|microsoft|sso|social|cancel|withdraw|submit application|"
                             r"apply now|job alerts?|talent community|forgot|reset)\b", label, re.I))


def _scope(page, want: str = "password"):
    """-> (scope, fields) of the first frame holding a field with role `want`, else (None, [])."""
    import career_apply as ca
    for sc in ca._scopes(page):
        if sc is not page and not _same_site(page.url, sc.url):
            continue
        try:
            fields = sc.evaluate(FIELDS_JS)
        except Exception:  # noqa: BLE001 - frame navigated away
            continue
        matches = [f for f in fields if _role(f) == want]
        if matches:
            forms = {f["form"] for f in matches}
            if len(forms) != 1 or any(f["foreign"] for f in matches):
                return None, []
            return sc, [f for f in fields if f["form"] in forms and not f["foreign"]]
    return None, []


def _blockers(page) -> dict:
    import career_apply as ca
    return ca._blockers(page)


def _buttons(scope, rx=None, links: bool = False) -> list:
    import career_apply as ca
    out = [b for b in ca._buttons(scope) if _account_action(b) and (b["tag"] == "a") == links]
    return [b for b in out if rx.search(b["text"])] if rx else out


def _click(scope, b) -> None:
    import career_apply as ca
    ca._click_button(scope, b)


def _settle(page) -> None:
    import career_apply as ca
    ca.settle(page, 4000, 500)


def _fill(scope, f: dict, value: str) -> None:
    loc = scope.locator(f'[data-ajsa="{f["i"]}"]').first
    text = str(value)
    if f.get("tag") == "select":
        target = text.strip().casefold()
        options = loc.evaluate("el => [...el.options].map(o => ({v: o.value, l: o.text.trim()}))")
        match = next(
            (o["v"] for o in options if o["v"].strip().casefold() == target or o["l"].casefold() == target),
            None,
        )
        if match is not None:
            loc.select_option(match, timeout=6000)
        return
    loc.fill(text, timeout=6000)


def _account_button(scope, rx, field_id=""):
    btns = _buttons(scope, rx)
    # A header Sign In, a registration toggle and the submit button can coexist.
    # Only submit the form containing the field we filled.
    scoped = []
    for b in btns:
        if scope.evaluate("""([id, key]) => {
          const button = document.querySelector('[data-ajsb="' + CSS.escape(id) + '"]');
          const input = key ? document.querySelector('[data-ajsa="' + CSS.escape(key) + '"]') :
              document.querySelector('[data-ajsa][type=password]') || document.querySelector('[data-ajsa]');
          if (!button || !input || button.closest('[inert],[aria-hidden=true],[hidden]')) return false;
          // Custom role=button controls have no .form property. Only accept the
          // containing form, or a shared account panel when both are formless.
          const owner = button.form || button.closest('form');
          if (owner !== input.form || (!button.form && button.hasAttribute('form'))) return false;
          if (!owner) {
            const boundary = '[role=dialog],dialog,[role=form],main,[data-automation-id=signInContent]';
            if (button.closest(boundary) !== input.closest(boundary) ||
                button.closest('nav,header,footer,[role=banner]')) return false;
          }
          const action = button.getAttribute('formaction') || input.form?.getAttribute('action');
          return !action || new URL(action, location.href).origin === location.origin;
        }""", [b["i"], field_id]):
            scoped.append(b)
    choices = [b for b in scoped if _is_submit_btn(b)] or scoped
    step = {SIGNIN_BTN_RX: "login", SIGNUP_BTN_RX: "signup", EMAIL_LOGIN_BTN_RX: "email_first"}.get(rx)
    if not step or not choices:
        return choices[0] if len(choices) == 1 else None
    # Only equivalent native submits on this form can be disambiguated by memory.
    roles = scope.evaluate("""() => [...document.querySelectorAll('[data-ajsa]')].map(e => e.type)""")
    for b in choices:
        if _is_submit_btn(b):
            b["same_account_submit"] = scope.evaluate("""id => {
              const el = document.querySelector('[data-ajsb="' + CSS.escape(id) + '"]');
              return !!el && !el.name && !el.hasAttribute('formaction') && !el.hasAttribute('onclick')
                && !el.hasAttribute('formmethod') && !el.hasAttribute('formtarget');
            }""", b["i"])
    choice, plan = form_layouts.select_account_control(scope.url, step, choices, roles)
    if choice and plan:
        choice["_layout_plan"] = plan
    return choice


def _submit(scope, rx, field_id="") -> bool:
    if _stopped():
        return False
    btn = _account_button(scope, rx, field_id)
    # Some portals enable or mount the account action after validation on blur.
    # Re-read the controls before a first click. Never retry a click.
    if not btn and rx in (SIGNUP_BTN_RX, SIGNIN_BTN_RX):
        original = scope.url
        scope.evaluate("() => document.activeElement?.blur()")
        for delay in (200, 400, 700):
            scope.wait_for_timeout(delay)
            if _stopped() or scope.url != original:
                return False
            btn = _account_button(scope, rx, field_id)
            if btn:
                break
    if not btn:
        return False
    if _actions.get() is not None and btn.get("_layout_plan"):
        _actions.get().append(btn["_layout_plan"])
    _click(scope, btn)
    return True


def _is_submit_btn(b: dict) -> bool:
    return bool(b.get("form")) and (b.get("type") or "").lower() == "submit"


def _heading_text(scope) -> str:
    try:
        return str(scope.evaluate(
            "() => [document.title || '', ...[...document.querySelectorAll('h1,h2,[role=heading]')]"
            ".filter(e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length))"
            ".slice(0, 6).map(e => e.innerText || '')].join(' ')"
        ) or "")
    except Exception:  # noqa: BLE001 - frame navigated away
        return ""


def _has_file_input(scope) -> bool:
    try:
        return scope.locator("input[type=file]").count() > 0
    except Exception:  # noqa: BLE001 - frame navigated away
        return True


def _email_only_scope(page):
    """-> (scope, fields, button) for a passwordless / email-first auth wall, else (None, [], None)."""
    from urllib.parse import urlparse
    from career_apply_fields import LOGIN_WALL_RX
    if _scope(page, "password")[0] is not None:
        return None, [], None
    sc, fields = _scope(page, "email")
    if sc is None:
        return None, [], None
    body = _blockers(page)["body"]
    path = urlparse(getattr(page, "url", "") or "").path
    if not (LOGIN_WALL_RX.search(body) or EMAIL_LOGIN_WALL_RX.search(body)
            or VERIFY_TEXT_RX.search(body) or LOGIN_PATH_RX.search(path)):
        return None, [], None
    if _has_file_input(sc):
        return None, [], None
    if any(_role(f) in APP_FORM_ROLES or f.get("tag") in ("textarea", "select") for f in fields):
        return None, [], None
    if sum(_role(f) == "email" for f in fields) > 2:
        return None, [], None
    field = next(f for f in fields if _role(f) == "email")
    btn = _account_button(sc, EMAIL_LOGIN_BTN_RX, field["i"])
    if not btn:
        return None, [], None
    return sc, fields, btn


def kind(page) -> str | None:
    """'signup' (two password fields, or a signup submit control), 'login' (one password field), or None."""
    sc, fields = _scope(page)
    if sc is None:
        return None
    if sum(_role(f) == "password" for f in fields) >= 2:
        return "signup"
    signup_btns = _buttons(sc, SIGNUP_BTN_RX)
    signin_btns = _buttons(sc, SIGNIN_SUBMIT_RX)
    if not signup_btns:
        return "login"
    if not signin_btns:
        return "signup"
    submit_in = [b for b in signin_btns if _is_submit_btn(b)]
    submit_up = [b for b in signup_btns if _is_submit_btn(b)]
    if submit_in and not submit_up:
        return "login"
    if submit_up and not submit_in:
        return "signup"
    non_btn_in = [b for b in signin_btns if (b.get("type") or "").lower() != "button"]
    non_btn_up = [b for b in signup_btns if (b.get("type") or "").lower() != "button"]
    if non_btn_in and not non_btn_up:
        return "login"
    if non_btn_up and not non_btn_in:
        return "signup"
    heading = _heading_text(sc)
    if SIGNUP_HEADING_RX.search(heading) and not SIGNIN_HEADING_RX.search(heading):
        return "signup"
    return "login"


def _follow_link(page, rx) -> bool:
    import career_apply as ca
    if _stopped():
        return False
    source = page.url
    for sc in ca._scopes(page):
        if sc is not page and not _same_site(source, sc.url):
            continue
        links = [b for b in _buttons(sc, rx, links=True) + _buttons(sc, rx)
                 if not _is_submit_btn(b) and (not b.get("href") or _account_link(source, b["href"]))]
        signup = rx is SIGNUP_LINK_RX
        choice, plan = form_layouts.select_account_control(sc.url, "open_signup" if signup else "open_login", links)
        if choice:
            _click(sc, choice)
            _settle(page)
            same = _account_link(source, page.url)
            verified = same and kind(page) == ("signup" if signup else "login")
            form_layouts.record_account_action(plan, verified)
            return same
    return False


def _sign_up(page, F: dict, host: str, log) -> str:
    import career_apply as ca
    sc, fields = _scope(page)
    if sc is None or not _account_origin(sc, host) or _stopped() or not F.get("email"):
        return "failed"
    try:
        pw = site_accounts.create(_account(host), F.get("email", ""), pending=True)
    except site_accounts.SignUpInProgress:  # another lane signs up / signed up on this site: never replace its password
        log(f"  account step: another application signed up or is signing up on {host}; not creating a second account")
        return "failed"
    for f in fields:
        role = _role(f)
        if role == "password":
            _fill(sc, f, pw)
        elif role in (
            "email",
            "first",
            "last",
            "phone",
            "name",
            "linkedin",
            "country",
            "state",
            "city",
            "postal_code",
        ) and F.get(role):
            _fill(sc, f, F[role])
        elif role == "checkbox" and not f["checked"] and ca.CONSENT_RX.search(f["label"]) and not ca.MARKETING_RX.search(f["label"]):
            sc.locator(f'[data-ajsa="{f["i"]}"]').first.check(timeout=6000, force=True)
    if not _submit(sc, SIGNUP_BTN_RX):
        if _account_origin(sc, host) and kind(page) == "signup":
            site_accounts.release_unsent(_account(host), pw)
        log(f"  account step: sign-up stopped on {host} (no_submit_button)")
        return "failed"
    _settle(page)
    b = _blockers(page)
    if b["password"] and PW_RULE_RX.search(b["body"]):  # the site rejects symbols / length: one retry, letters + digits
        sc, fields = _scope(page)
        if sc is None or not _account_origin(sc, host) or _stopped():
            log(f"  account step: sign-up stopped on {host} (retry_scope_lost)")
            return "failed"
        try:
            pw = site_accounts.create(_account(host), F.get("email", ""), simple=True, pending=True)
        except site_accounts.SignUpInProgress:
            log(f"  account step: sign-up stopped on {host} (signup_in_progress)")
            return "failed"
        for f in fields:
            if _role(f) == "password":
                _fill(sc, f, pw)
        _submit(sc, SIGNUP_BTN_RX)
        _settle(page)
        b = _blockers(page)
    if b["password"] and EXISTS_RX.search(b["body"]):
        site_accounts.reject_password(_account(host), pw)  # this password was never set there
        log(f"  account step: sign-up stopped on {host} (account_exists)")
        return "failed"  # an account we do not know the password of: the user signs in
    if b["password"] and PW_RULE_RX.search(b["body"]):
        log(f"  account step: sign-up stopped on {host} (password_rule)")
        return "failed"
    if b["challenge"]:
        log(f"  account step: sign-up paused on {host} (captcha)")
        return "captcha"  # not confirmed: after the user's CAPTCHA the sign-up runs again
    if b["password"] and kind(page) == "signup" and not VERIFY_TEXT_RX.search(b["body"]):
        log(f"  account step: sign-up stopped on {host} (still_signup_form)")
        return "failed"  # still the sign-up form (a field the site rejected): no account was made
    if site_accounts.confirm(_account(host)):
        log(f"  🔑 created an account on {host}")
        _proven()
    else:  # N12: another lane's claim replaced this one meanwhile; its saved password is left as it is
        log(f"  account step: the saved sign-up for {host} belongs to another application; not confirming it")
    return "ok"


def _wait_leave_password(page, timeout_s: float = 4.0) -> None:
    """Wait briefly for slow SPA sign-in dialogs (e.g. Workday) to unmount after submit."""
    wait = getattr(page, "wait_for_timeout", None)
    if not callable(wait):
        return
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        b = _blockers(page)
        body = b.get("body", "")
        if not b.get("password") or b.get("challenge") or VERIFY_TEXT_RX.search(body) or WRONG_PASSWORD_RX.search(body):
            return
        wait(400)


def _sign_in(page, acct: dict, host: str = "", log=None) -> str:
    sc, fields = _scope(page)
    if sc is None or (host and not _account_origin(sc, host)) or _stopped():
        if log:
            log(f"  account step: sign-in stopped on {host} (no_password_field)")
        return "failed"
    for f in fields:
        role = _role(f)
        if role == "password":
            _fill(sc, f, acct["password"])
        elif role == "email":
            _fill(sc, f, acct["email"])
    if not _submit(sc, SIGNIN_BTN_RX):
        if log:
            log(f"  account step: sign-in stopped on {host} (no_signin_button)")
        return "failed"
    _settle(page)
    # An unproven password gets one try only, so a slow site must not look like a refusal.
    _wait_leave_password(page, 15.0 if acct.get("password_unproven") else 4.0)
    after = _blockers(page) if host else {}
    if host and not after.get("password") and not after.get("challenge"):
        _proven()
        site_accounts.prove_password(_account(host), acct["password"])
    elif host and after.get("password") and not after.get("challenge") and (
            acct.get("password_unproven") or WRONG_PASSWORD_RX.search(after.get("body", ""))):
        site_accounts.reject_password(_account(host), acct["password"])  # one try only: never lock the owner's account
    return "ok"


def _account(host: str) -> str:
    return _account_key.get() or host


def _proven() -> None:
    if _proof.get() is not None:
        _proof.get().append(True)


# The whole document: the page header, where most portals keep this control, is outside the form surface.
SIGN_IN_OFFERED_JS = r"""() => {
  const all = (root, out) => { for (const e of root.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) all(e.shadowRoot, out); } return out; };
  return all(document, []).some(e => e.matches('button,a,[role=button],input[type=submit],input[type=button]')
    && !e.disabled && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'
    && /^\s*(?:sign|log)[ -]?in\s*$/i.test(e.innerText || e.value || e.getAttribute('aria-label') || ''));
}"""


def _sign_in_offered(page) -> bool:
    """A plain "Sign in" control is still on the page, so nobody is signed in (a guest form, a finished sign-up)."""
    import career_apply as ca
    return any(sc.evaluate(SIGN_IN_OFFERED_JS) for sc in ca._scopes(page) if sc is page or _same_site(page.url, sc.url))


def _wall_gone(page) -> bool:
    b = _blockers(page)
    body = b.get("body") or ""
    return bool(body.strip()) and not (
        b.get("password") or b.get("challenge") or b.get("denied") or VERIFY_TEXT_RX.search(body)
        or in_account_recovery(page.url, body) or _scope(page, "code")[0] is not None
        or _email_only_scope(page)[0] is not None or _sign_in_offered(page))


def _remember(page, wall_url: str, by_owner: bool, company: str = "") -> bool:
    """Record a sign-in the program just saw, and save its session at once (the run may still be stopped)."""
    import career_sessions
    key = site_accounts.record_sign_in(page.url, wall_url, by_owner=by_owner, company=company)
    if key:
        career_sessions.save_from(page.context, page.url)
        print(f"  account step: signed in on {key.partition('/')[0]}; saved for later applications", flush=True)
    return bool(key)


def note_hand_sign_in(page, wall_url: str, cleared, company: str = "", wait_s: int = 10) -> bool:
    """The owner's sign-in request ended. A tap on Done is not proof: record it only once cleared() says the wall is
    gone and the page no longer offers a sign-in. Never raises."""
    try:
        for left in range(wait_s, -1, -1):
            if cleared():
                return False if _sign_in_offered(page) else _remember(page, wall_url, True, company)
            if left:
                page.wait_for_timeout(1000)
    except Exception as exc:  # noqa: BLE001 - bookkeeping must never stop the application
        print(f"  account step: sign-in not recorded ({type(exc).__name__})", flush=True)
    return False


def _after_run(page, wall_url: str, result: str, proven: bool) -> None:
    """Keep what the app shows in step with what this run met on the site. Never raises."""
    try:
        if result == "ok":
            if proven and _wall_gone(page):
                _remember(page, wall_url, False)
        elif result in ("failed", "captcha") and not _stopped() and (
                _blockers(page).get("password") or _email_only_scope(page)[0] is not None):
            import career_sessions
            site_accounts.mark_needs_sign_in(wall_url)
            career_sessions.forget_session(wall_url)
    except Exception as exc:  # noqa: BLE001 - bookkeeping must never stop the application
        print(f"  account step: site state not recorded ({type(exc).__name__})", flush=True)


def _stopped() -> bool:
    import career_apply as ca
    return (ca.ROOT / "data" / "STOP").exists()


def _verify(page, host: str, since: float, ask_value, wait_mail, log=None) -> str:
    sc, fields = _scope(page, "code")
    body = _blockers(page)["body"]
    if sc is None and not VERIFY_TEXT_RX.search(body):
        return "ok"  # nothing to verify
    sms_only = bool(sc is not None and SMS_OTP_RX.search(body) and not EMAIL_OTP_RX.search(body))
    if sms_only:
        # Skip waiting 180s on Gmail IMAP when the site explicitly asks for an SMS/phone OTP.
        if log:
            log(f"  account step: requesting SMS/phone OTP in app for {host}")
        code = ask_value("otp", host, page.url, f"Enter the SMS / phone OTP code {host} sent")
        if not code:
            if log:
                log(f"  account step: verification stopped on {host} (sms_otp_empty)")
            return "failed"
        if _stopped():
            return "skipped"
        if not _account_origin(sc, host):
            return "failed"
        _fill(sc, next(f for f in fields if _role(f) == "code"), code)
        if not _submit(sc, VERIFY_BTN_RX, next(f["i"] for f in fields if _role(f) == "code")):
            return "failed"
        _settle(page)
        _proven()
        return "ok"
    mail = wait_mail(host, since) or {}
    if _stopped():  # N1: STOP turned on during the mail wait (up to 180 s): no link is followed, no code typed
        return "skipped"
    if mail.get("link"):
        page.goto(mail["link"], wait_until="domcontentloaded")
        _settle(page)
        sc, fields = _scope(page, "code")
        if sc is None:
            _proven()
            return "ok"
    if sc is None:
        if log:
            log(f"  account step: verification stopped on {host} (mail_timeout)")
        return "failed"  # "check your inbox" but no mail came
    code = mail.get("code") or ask_value("otp", host, page.url, f"Enter the code {host} sent to your email or phone")
    if not code:
        if log:
            log(f"  account step: verification stopped on {host} (otp_empty)")
        return "failed"
    if _stopped():  # N1: the owner's answer can arrive after STOP
        return "skipped"
    if not _account_origin(sc, host):
        return "failed"
    _fill(sc, next(f for f in fields if _role(f) == "code"), code)
    if not _submit(sc, VERIFY_BTN_RX, next(f["i"] for f in fields if _role(f) == "code")):
        return "failed"
    _settle(page)
    _proven()
    return "ok"


def _wait_kind(page, want: str, timeout_s: float = 3.0) -> str | None:
    cur = kind(page)
    wait = getattr(page, "wait_for_timeout", None)
    if cur == want or not callable(wait):
        return cur
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        wait(300)
        cur = kind(page)
        if cur == want:
            return cur
    return cur


def _password_step(page, F: dict, host: str, acct: dict | None, k: str, log) -> str:
    if acct and acct.get("password"):
        if k == "signup" and not (_follow_link(page, SIGNIN_LINK_RX) and _wait_kind(page, "login") == "login"):
            log(f"  account step: sign-in stopped on {host} (no_signin_link)")
            return "failed"
        return _sign_in(page, acct, host=host, log=log)
    if k == "login" and not (_follow_link(page, SIGNUP_LINK_RX) and _wait_kind(page, "signup") == "signup"):
        if _blockers(page)["challenge"]:
            log(f"  account step: paused on {host} (captcha)")
            return "captcha"
        log(f"  account step: sign-up stopped on {host} (no_signup_link)")
        return "failed"
    if _blockers(page)["challenge"]:
        log(f"  account step: paused on {host} (captcha)")
        return "captcha"
    return _sign_up(page, F, host, log)


def _email_only_step(page, F: dict, host: str, since: float, acct: dict | None, ask_value, wait_mail, log) -> str:
    """Handle passwordless email OTP/magic-link walls and 2-step email-first password walls without saving a fake password."""
    import career_apply as ca
    sc, fields, _ = _email_only_scope(page)
    if sc is None or not _account_origin(sc, host):
        return "failed"
    if any(_role(f) == "captcha" for f in fields):
        return "captcha"
    email = (acct.get("email") if acct and acct.get("email") else F.get("email")) or ""
    if not email:
        return "failed"
    if _stopped():
        return "skipped"
    for f in fields:
        role = _role(f)
        if role == "email":
            _fill(sc, f, email)
        elif role == "checkbox" and not f["checked"] and ca.CONSENT_RX.search(f["label"]) and not ca.MARKETING_RX.search(f["label"]):
            sc.locator(f'[data-ajsa="{f["i"]}"]').first.check(timeout=6000, force=True)
    if not _submit(sc, EMAIL_LOGIN_BTN_RX, next(f["i"] for f in fields if _role(f) == "email")):
        return "failed"
    _settle(page)
    if _stopped():
        return "skipped"
    if _blockers(page)["challenge"]:
        return "captcha"
    k2 = kind(page)
    if k2 is not None:  # 2-step email-first portal revealed a password field
        st = _password_step(page, F, host, acct, k2, log)
        if st != "ok":
            return st
        if _blockers(page)["challenge"]:
            return "captcha"
        st = _verify(page, host, since, ask_value, wait_mail, log=log)
        if st != "ok":
            return st
        return "failed" if _blockers(page)["password"] else "ok"
    code_sc, _ = _scope(page, "code")
    if code_sc is None and not VERIFY_TEXT_RX.search(_blockers(page)["body"]):
        return "failed" if _email_only_scope(page)[0] is not None else "ok"
    st = _verify(page, host, since, ask_value, wait_mail, log=log)
    if st != "ok":
        return st
    if _blockers(page)["password"] or _email_only_scope(page)[0] is not None or _scope(page, "code")[0] is not None:
        return "failed"
    log(f"  signed in with email verification on {host}")
    return "ok"


def run(page, F: dict, host: str, dry: bool, ask_value=None, wait_mail=None, log=print) -> str:
    """Remember only account controls that completed a verified same-site transition."""
    actions, proof = [], []
    wall_url = "" if dry or _stopped() else getattr(page, "url", "") or ""  # under STOP the page is not touched
    token, proof_token = _actions.set(actions), _proof.set(proof)
    key_token = _account_key.set(site_accounts.account_key(wall_url, host) if wall_url and host else "")
    try:
        result = _run(page, F, host, dry, ask_value, wait_mail, log)
        if actions and not dry:
            verified = result == "ok" and _account_origin(page, host)
            if verified:
                gate = _blockers(page)
                verified = not (gate.get("denied") or gate["challenge"] or gate["password"]
                                or _scope(page, "code")[0] is not None or _email_only_scope(page)[0] is not None)
            for plan in set(actions):
                form_layouts.record_account_action(plan, verified)
        if not dry and wall_url:
            _after_run(page, wall_url, result, bool(proof))
        return result
    finally:
        _actions.reset(token)
        _proof.reset(proof_token)
        _account_key.reset(key_token)


def _run(page, F: dict, host: str, dry: bool, ask_value=None, wait_mail=None, log=print) -> str:
    """-> 'ok' (past the wall: look for the form again) | 'captcha' (caller hands it to the user) | 'failed' | 'skipped'.

    ask_value(kind, site, url, reason) -> str|None (attention.ask_value); wait_mail(host, since) -> {"code","link"}."""
    import career_apply as ca
    if (ca.ROOT / "data" / "STOP").exists():  # an employer account cannot be undone: never create one after STOP
        log("  account step skipped: STOP is on, no account is created or signed in")
        return "skipped"
    if dry or not host or ca.BOARD_RX.search(host):
        return "skipped"
    gate = _blockers(page)
    if gate["challenge"]:
        return "captcha"
    if gate.get("denied"):
        return "failed"
    if in_account_recovery(getattr(page, "url", "") or "", gate.get("body", "")):
        log(f"  account step: waiting for sign-in on {host} (password_recovery)")
        return "failed"
    sc, fields = _scope(page)
    if sc is not None and any(_role(f) == "captcha" for f in fields):
        return "captcha"
    since = time.time()
    k = kind(page)
    acct = site_accounts.get(_account(host))
    # A previous manual handoff may already have created the employer account.
    # Do not rotate a pending password, treat it as verified, or start a duplicate signup.
    # The same holds where the owner has an own account: only the owner can sign in, a second account is never made.
    unconfirmed = not acct and site_accounts.pending(_account(host))
    if (not acct and _account_origin(page, host) and (unconfirmed or site_accounts.owner_managed(page.url))
            and (k is not None or _email_only_scope(page)[0] is None)):
        if k != "login":
            _follow_link(page, SIGNIN_LINK_RX)
        log(f"  account step: sign-in needed on {host} ({'unconfirmed_registration' if unconfirmed else 'owner_account'})")
        return "failed"
    ask = ask_value or (lambda *a, **k: None)
    mail = wait_mail or (lambda *a, **k: {})
    if k is None and _email_only_scope(page)[0] is None and _account_origin(page, host):
        # Some portals start with a chooser, before showing an email or password.
        if not _follow_link(page, SIGNIN_LINK_RX if acct else SIGNUP_LINK_RX):
            return "failed"
        blocked = _blockers(page)
        if blocked["challenge"]:
            return "captcha"
        if blocked.get("denied") or _stopped():
            return "failed"
        k = kind(page)
    if k is None:
        return _email_only_step(page, F, host, since, acct, ask, mail, log)
    st = _password_step(page, F, host, acct, k, log)
    if st != "ok":
        return st
    if _blockers(page)["challenge"]:
        return "captcha"
    st = _verify(page, host, since, ask, mail, log=log)
    if st != "ok":
        return st
    if _blockers(page)["password"]:
        # Many portals land back on a Sign In form after creating/verifying an account: sign in once with the saved credentials.
        saved = site_accounts.get(_account(host))
        if not (acct and acct.get("password")) and saved and saved.get("password") and kind(page) == "login" and not _stopped():
            st2 = _sign_in(page, saved, host=host, log=log)
            if st2 != "ok":
                return st2
            if _blockers(page)["challenge"]:
                return "captcha"
            st2 = _verify(page, host, since, ask, mail, log=log)
            if st2 != "ok":
                return st2
            if not _blockers(page)["password"]:
                log(f"  signed in with newly created account on {host}")
                return "ok"
        log(f"  account step: login stopped on {host} (password_still_present)")
        return "failed"
    return "ok"
