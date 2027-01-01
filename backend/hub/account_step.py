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
from career_apply_js import HIDE_PASSWORDS_JS
import form_layouts

# Per application, including concurrent accounts that use the same portal.
_actions = ContextVar("account_layout_actions", default=None)
# What this run really did to get in (password accepted, account made, code or link used); empty = nothing proven.
_proof = ContextVar("account_sign_in_proof", default=None)
_account_key = ContextVar("account_store_key", default="")  # set once per run: later pages may not name the employer
_site_words = ContextVar("account_site_words", default="")  # what the site itself said when it did not make the account
# What a sign-up form may need beyond the profile: {"job", "ask", "ask_user", "budget"} (career_apply_browser.make_account).
form_help = ContextVar("account_form_help", default=None)
WRONG_PASSWORD_RX = re.compile(
    r"\b(?:wrong|incorrect|invalid)\b[^.\n]{0,40}\b(?:password|credentials)\b|"
    r"\b(?:password|credentials)\b[^.\n]{0,40}\b(?:(?:is|are|was|were) (?:wrong|incorrect|invalid|not (?:correct|valid|recogni[sz]ed)))",
    re.I)

FIELDS_JS = r"""
() => {
""" + HIDE_PASSWORDS_JS + r"""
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
    if (!lab) lab = (el.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => (i && document.getElementById(i)?.innerText) || '').join(' ').trim();
    lab = lab || el.getAttribute('aria-label') || el.placeholder || '';
    // A box whose text only stands beside it: the nearest wrapper that holds this one field and some words.
    for (let p = el.parentElement, k = 0; !lab.trim() && t === 'checkbox' && p && k < 4; p = p.parentElement, k++) {
      if (p.querySelectorAll('input:not([type=hidden]),select,textarea').length > 1) break;
      lab = (p.innerText || '').slice(0, 600);
    }
    el.setAttribute('data-ajsa', 'a' + (++n));
    out.push({form: el.form ? [...document.forms].indexOf(el.form) : -1, foreign, i: 'a' + n, tag: el.tagName.toLowerCase(), type: t, name: el.name || '', id: el.id || '', ac: el.autocomplete || '',
              label: lab.replace(/\s+/g, ' ').trim(), checked: !!el.checked, max: el.maxLength > 0 ? el.maxLength : 0});
  }
  return out;
}
"""

# The same actions in the other languages the form filler reads.
_SIGNUP_WORDS = (r"konto (?:erstellen|anlegen)|registrieren|cr[ée]er (?:un |mon |votre )?(?:compte|profil)|s['’]inscrire|crear (?:una |mi |tu )?cuenta|"
                 r"registrarse|reg[íi]strate|criar (?:uma |minha )?conta|cadastr(?:ar|e)|crea (?:un |il tuo )?account|registrati|"
                 r"account (?:aanmaken|maken)|registreren|(?:utw[óo]rz|za[łl][óo][żz]) konto|zarejestruj|skapa (?:ett )?konto|registrera|"
                 r"opret (?:en )?(?:konto|profil)|opprett (?:en )?(?:konto|profil)")
_SIGNIN_WORDS = (r"anmelden|einloggen|se connecter|connexion|iniciar sesi[óo]n|inicia sesi[óo]n|entrar|acessar|accedi|inloggen|"
                 r"zaloguj(?: si[ęe])?|logga in|log ind|logg inn")
SIGNUP_BTN_RX = re.compile(r"create( an?| your| my)?(?: new)? (?:candidate )?(?:account|profile)|sign[ -]?up|register|join|get started|" + _SIGNUP_WORDS, re.I)
SIGNIN_BTN_RX = re.compile(r"sign ?in|log ?in|continue|next|weiter|continuer|continuar|" + _SIGNIN_WORDS, re.I)
SIGNIN_SUBMIT_RX = re.compile(r"sign ?in|log ?in|" + _SIGNIN_WORDS, re.I)
# A button that names no action. It counts only as the submit button of the account form itself.
GENERIC_SUBMIT_RX = re.compile(r"^(?:submit|continue|next|save(?: (?:and|&) continue)?|confirm|ok|done|finish|proceed|go|complete(?: registration)?|"
                               r"absenden|weiter|speichern|envoyer|continuer|suivant|valider|enviar|continuar|siguiente|guardar|avan[çc]ar|seguinte|"
                               r"invia|continua|avanti|verzenden|doorgaan|volgende|wy[śs]lij|dalej|skicka|forts[äa]tt|n[äa]sta|send|n[æe]ste|neste)\W*$", re.I)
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
SIGNUP_LINK_RX = re.compile(r"create (?:an? |your )?(?:candidate )?(?:account|profile)|create one|sign[ -]?up|register|new (?:user|candidate|applicant)|join now|" + _SIGNUP_WORDS, re.I)
SIGNIN_LINK_RX = re.compile(r"sign ?in|log ?in|already have an account|" + _SIGNIN_WORDS, re.I)
SIGNIN_HEADING_RX = re.compile(r"\b(?:sign|log)[ -]?in\b", re.I)
SIGNUP_HEADING_RX = re.compile(r"\b(?:create (?:an |your )?account|sign[ -]?up|register)\b", re.I)
LOGIN_PATH_RX = re.compile(r"/(?:authwall|checkpoint|login|signin|nlogin|sso|auth)(?:[/.]|$)", re.I)
APP_FORM_ROLES = {"first", "last", "name", "phone", "linkedin", "country", "state", "city", "postal_code"}
PW_RULE_RX = re.compile(r"password (must|should|cannot|can't|may not|needs?|does not|doesn't)|special characters?|invalid password|(?:weak|stronger) password|"
                        r"password (is )?(too|not)|(?:passwort|kennwort) (?:muss|darf|ist zu|entspricht)|mot de passe (?:doit|ne|est trop)|"
                        r"contrase[ñn]a (?:debe|no)|senha (?:deve|n[ãa]o)|password (?:deve|non)|wachtwoord (?:moet|mag)|has[łl]o (?:musi|nie)|"
                        r"l[öo]senordet (?:m[åa]ste|f[åa]r)|(?:adgangskoden|passordet) (?:skal|m[åa])", re.I)
# The site's answer to a sign-up. "Already have an account? Sign in" stands on every sign-up page and says nothing.
EXISTS_RX = re.compile(r"already (?:exists?|registered|in use|taken|been (?:used|registered|taken))|(?:have|has) an existing account|"
                       r"already (?:have|has) an account (?:with|for|under|using|associated)|account (?:with|for) (?:this|that|the same) (?:e-?mail|user)|"
                       r"existiert bereits|(?:bereits|schon) (?:registriert|vorhanden|vergeben|verwendet)|existe d[ée]j[àa]|d[ée]j[àa] (?:utilis|enregistr|associ)|"
                       r"\bya (?:existe|est[áa] (?:registrad|en uso))|\bj[áa] (?:existe|est[áa] (?:em uso|registrad|cadastrad))|esiste gi[àa]|gi[àa] (?:registrat|in uso|esistente)|"
                       r"bestaat al|al in gebruik|ju[żz] istnieje|finns redan|findes allerede|finnes allerede", re.I)
# Something the site asks to correct on the sign-up form: then it made no account.
FORM_ERROR_RX = re.compile(r"\b(?:required|invalid|incorrect|not valid|do(?:es)? not match|must|please (?:enter|select|choose|provide|fill|accept|correct|complete)|"
                           r"can(?:not|'t) be (?:empty|blank))\b|pflichtfeld|ung[üu]ltig|obligatoire|invalide|obligatori|inv[áa]lid|verplicht|ongeldig|wymagan", re.I)
# The site cannot say anything about the password right now.
LATER_RX = re.compile(r"try again (?:later|in )|temporar(?:ily|y)|too many (?:attempts|requests|failed)|(?:account|user) (?:is |has been )?(?:temporarily )?locked|"
                      r"something went wrong|service (?:is )?unavailable|unexpected error", re.I)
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


GOOGLE_NOTE = "Google sign-in does not work in this window; use an email and password."


def sign_in_request(reason: str, issue: str = "", offer: bool = False) -> str:
    """What the owner reads when only he can go on. Short: the request keeps 300 characters."""
    why = {"account_exists": "This site says your email already has an account. Sign in, or use Forgot Password here.",
           "owner_account": "The saved sign-in for your own account here has ended. Sign in again.",
           "unconfirmed_registration": "The app signed up here, but the site does not accept that login. Sign in, or use Forgot Password here.",
           "mail_timeout": "The site sent a confirmation mail that the app could not read. Open the mail, confirm, then sign in here.",
           }.get(issue) or (reason[:1].upper() + reason[1:]).rstrip(".") + "."
    return " ".join(x for x in (why, 'No account here? Tap "I have no account here, create one for me".' if offer else "", GOOGLE_NOTE,
                                "Keep this window open until the application appears.") if x)


# A page that ends the way: the mailed link is used up, the site refuses or has an error. Nobody is signed in on it.
DEAD_END_RX = re.compile(r"\b(?:link|code|token|url)\b[^.\n]{0,30}\b(?:(?:already |been )*used|expired|invalid|no longer (?:valid|active)|not valid)\b|\b(?:expired|invalid|used) (?:link|token|url)\b|\baccess (?:is )?denied\b|"
                         r"\b(?:not have|no) permission\b|\bsession (?:has |is )?(?:expired|timed out)\b|\b(?:page|site) (?:was |is |could |can )?not (?:be )?(?:found|available)\b|\berror [45]\d\d\b|\bforbidden\b", re.I)
WRONG_CODE_RX = re.compile(r"\b(?:wrong|incorrect|invalid|expired)\b[^.\n]{0,40}\b(?:code|otp|passcode|pin)\b|\b(?:code|otp|passcode|pin)\b[^.\n]{0,40}\b(?:wrong|incorrect|invalid|expired|(?:not|n['\u2019]t) (?:quite )?(?:correct|right|valid|match|recogni[sz]ed|accepted|found|work)|unknown)\b|"
                           r"\btry again\b", re.I)


def _says(rx, text: str) -> bool:
    """A statement of the page matches. A question ("Already have an account?") states nothing."""
    return any(rx.search(part) and not part.rstrip().endswith("?")
               for line in (text or "").splitlines() for part in re.findall(r"[^.!?]+[.!?]*", line))


_NO_ACCOUNT_RX = re.compile(r"\b(?:could ?n[o'\u2019]t|could not|cannot|can['\u2019]t|unable to|not able to|failed to)\b[^.\n]{0,40}\b(?:account|profile|regist\w+|sign(?:ed)? you up)\b|\b(?:registration|sign-?up|account creation)\b[^.\n]{0,20}\b(?:failed|unsuccessful|not possible)\b", re.I)


def _keep_words(said: str, secret: str) -> None:
    """The line in which the site says why there is no account. Never one that repeats the password."""
    lines = [" ".join(x.split()) for x in (said or "").splitlines()]
    _site_words.set(next((x for rx in (_NO_ACCOUNT_RX, LATER_RX, FORM_ERROR_RX) for x in lines
                          if 6 <= len(x) <= 200 and _says(rx, x) and not (secret and secret in x)), "") or _first_sentence(said, secret))  # any language


def site_words() -> str:
    return _site_words.get()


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


# The control that sends the form of the filled boxes, when the plain search found none: a button without a form around it,
# an overlay that takes the click of a button hidden from readers, a control outside the form tag in the same panel, or a
# submit button that names no action. Never one of another form, of another site, of the page header or of another purpose.
_FORM_SUBMIT_JS = r"""([key, want, generic, bad]) => {
  document.querySelectorAll('[data-ajsc]').forEach(e => e.removeAttribute('data-ajsc'));
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const W = new RegExp(want, 'i'), G = new RegExp(generic, 'i'), B = new RegExp(bad, 'i');
  const boxes = [...document.querySelectorAll('[data-ajsa]')];
  const input = key ? boxes.find(e => e.dataset.ajsa === key) : boxes.filter(e => e.type === 'password').pop() || boxes[0];
  if (!input) return '';
  const form = input.form;
  const label = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').replace(/\s+/g, ' ').trim();
  const owner = e => e.form || e.closest('form');
  const hit = e => {
    e.scrollIntoView({block: 'center'});
    const r = e.getClientRects()[0], t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!t && (t === e || e.contains(t));
  };
  const here = e => { const h = (e.getAttribute('href') || '').trim(); return !h || h[0] === '#' || /^javascript:/i.test(h); };
  const all = [...document.querySelectorAll('button,input[type=submit],input[type=button],input[type=image],[role=button],a')].filter(e =>
    vis(e) && !e.closest('[inert],[hidden]') && !e.matches('[role=tab]') && (e.tagName !== 'A' || here(e))
    && (owner(e) === form || (!owner(e) && !(e.hasAttribute('form'))))
    && (owner(e) === form && form || !e.closest('nav,header,footer,[role=banner],[role=navigation]')) && label(e).length <= 60 && !B.test(label(e)));
  const native = e => (e.tagName === 'BUTTON' ? e.type === 'submit' : /^(?:submit|image)$/.test(e.type || ''));
  let off = false;
  for (let n = form || input.parentElement, k = 0; n && k < 8; n = n.parentElement, k++) {
    const inside = all.filter(e => n.contains(e));
    for (const [rx, plain] of [[W, false], [G, true]]) {
      let c = inside.filter(e => rx.test(label(e)) && (!plain || n === form && native(e) || !form && !!(input.compareDocumentPosition(e) & 4)));
      if (c.some(e => e.disabled || e.getAttribute('aria-disabled') === 'true')) off = true;
      c = c.filter(e => !e.disabled && e.getAttribute('aria-disabled') !== 'true' && hit(e));
      c = c.filter(e => !c.some(x => x !== e && x.contains(e)));
      const after = c.filter(e => input.compareDocumentPosition(e) & 4);
      if (c.length > 1 && after.length) c = after;
      if (c.length > 1 && c.filter(native).length === 1) c = c.filter(native);
      if (c.length > 1) return '';
      if (!c.length) continue;
      const act = c[0].getAttribute('formaction') || form?.getAttribute('action');
      if (act && new URL(act, location.href).origin !== location.origin) return '';
      c[0].setAttribute('data-ajsc', '1');
      return 'found';
    }
    if (off || n === document.body) break;
  }
  return off ? 'off' : '';
}"""
_NOT_ACCOUNT_RX = re.compile(r"\b(?:employee|internal|staff|marketing|newsletter|google|linkedin|apple|facebook|indeed|xing|microsoft|sso|social|"
                             r"cancel|withdraw|submit application|apply now|job alerts?|talent community|forgot|reset|back|show|hide|search)\b", re.I)
# Many sign-up forms check a box only when it was visited, so every box of the form gets the events of a visit.
_VISIT_JS = r"""() => { for (const e of document.querySelectorAll('[data-ajsa]')) { try {
  e.focus({preventScroll: true});
  if (!['checkbox', 'radio'].includes(e.type)) for (const [K, n] of [[KeyboardEvent, 'keydown'], [Event, 'input'], [KeyboardEvent, 'keyup'], [Event, 'change']]) e.dispatchEvent(new K(n, {bubbles: true}));
  e.blur();
} catch (_) {} } }"""


def _press_form_submit(scope, rx, field_id="") -> str:
    """-> 'pressed', 'off' (the form's own button is there and disabled) or ''."""
    generic = GENERIC_SUBMIT_RX.pattern if rx in (SIGNUP_BTN_RX, SIGNIN_BTN_RX, EMAIL_LOGIN_BTN_RX, VERIFY_BTN_RX) else "$^"
    found = scope.evaluate(_FORM_SUBMIT_JS, [field_id, rx.pattern, generic, _NOT_ACCOUNT_RX.pattern])
    if found != "found" or _stopped():
        return found if found == "off" else ""
    scope.locator('[data-ajsc="1"]').first.click(timeout=8000)
    return "pressed"


def _submit(scope, rx, field_id="") -> bool:
    if _stopped():
        return False
    btn = _account_button(scope, rx, field_id)
    # Some portals enable or mount the account action after validation on blur.
    # Re-read the controls before a first click. Never retry a click.
    if not btn and rx in (SIGNUP_BTN_RX, SIGNIN_BTN_RX):
        original = scope.url
        scope.evaluate("() => document.activeElement?.blur()")
        for turn, delay in enumerate((200, 400, 700, 1200, 1500, 2000) if rx is SIGNUP_BTN_RX else (200, 400, 700, 1200)):
            scope.wait_for_timeout(delay)
            if _stopped() or scope.url != original:
                return False
            btn = _account_button(scope, rx, field_id)
            if btn:
                break
            if turn and _press_form_submit(scope, rx, field_id) == "pressed":
                return True
            if turn < 2:
                scope.evaluate(_VISIT_JS)
    if not btn:
        return rx not in (SIGNUP_BTN_RX, SIGNIN_BTN_RX) and _press_form_submit(scope, rx, field_id) == "pressed"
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
        new = any(_role(f) == "password" and (f["ac"] == "new-password" or re.search(
            r"\b(?:create|choose|set|new)\b[^.]{0,20}password", f["label"], re.I)) for f in fields)
        return "signup" if new and not signin_btns else "login"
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


# A form with two new-password boxes that also asks for the application: signing up IS its first step.
_APPLICATION_SIGN_UP_JS = r"""() => {
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden],[aria-hidden=true],[inert]');
  const panel = e => e.form || e.closest('[role=dialog],dialog,[role=form],main') || document.body;
  const pw = [...document.querySelectorAll('input[type=password]')].filter(vis);
  const text = e => [e.name, e.id, e.getAttribute('aria-label'), e.placeholder, ...[...(e.labels || [])].map(l => l.innerText)].join(' ').replace(/[_-]+/g, ' ');
  const job = /\b(?:street|address ?(?:line)?|city|zip|postal|salary|compensation|notice|experience|linked ?in|cover ?letter|current (?:company|employer|title|position)|relocat\w*|availab\w*|visa|work (?:permit|authori[sz]ation)|education|university|degree)\b/i;
  return [...new Set(pw.map(panel))].some(p => {
    const mine = pw.filter(e => panel(e) === p);
    if (mine.length < 2 && !mine.some(e => e.autocomplete === 'new-password')) return false;
    if (p.querySelector('input[type=file]')) return true;
    const asked = [...p.querySelectorAll('input:not([type=hidden]):not([type=password]):not([type=checkbox]):not([type=submit]):not([type=button]),select,textarea')]
      .filter(e => vis(e) && !/e-?mail/i.test(text(e)));
    return asked.filter(e => e.tagName === 'TEXTAREA' || job.test(text(e))).length >= 2;
  });
}"""


def application_sign_up(page) -> bool:
    """The application form itself asks for a new password. It is filled as an application, never taken for a login wall."""
    import career_apply as ca
    try:
        return any(sc.evaluate(_APPLICATION_SIGN_UP_JS) is True for sc in ca._scopes(page) if sc is page or _same_site(page.url, sc.url))
    except Exception:  # noqa: BLE001 - the page moved on
        return False


class FormAccount:
    """The account that an application form makes on its way (application_sign_up): its password is typed here, kept as an
    open sign-up before the form is sent on, and confirmed only by what the site shows then."""

    def __init__(self):
        self.key = self.password = self.issue = self.said = ""  # said: what the page wrote when it showed the same step again
        self.tries = 0

    def fill(self, page, F: dict) -> str:
        """-> '' (no such form here), 'filled', 'sign_in' (a saved login or the owner's own account is used instead) or 'failed'."""
        host = urlsplit(getattr(page, "url", "") or "").hostname or ""
        if not application_sign_up(page):
            return ""
        sc, fields = _new_password_boxes(page)
        self.key = site_accounts.account_key(page.url, host)
        if not self.key:
            self.issue = "employer_unknown"
            return "failed"
        if site_accounts.get(self.key) or site_accounts.owner_managed(page.url):
            return "sign_in"
        claim = site_accounts.open_claim(self.key)
        if sc is None or not F.get("email") or not _account_origin(sc, host):
            self.issue = "no_password_field"
            return "failed"
        if claim and claim["sign_ups"] >= site_accounts.MAX_SIGN_UPS:
            self.issue = "unconfirmed_registration"
            return "failed"
        try:
            self.password = self.password or site_accounts.reserve(self.key, F["email"], _rules(page, fields))
        except site_accounts.SignUpInProgress:
            self.issue = "signup_in_progress"
            return "failed"
        for f in fields:
            _fill(sc, f, self.password)
        return "filled"

    def pressed(self) -> None:
        if self.password:
            site_accounts.mark_sent(self.key, self.password)

    def after(self, page, before: str) -> str:
        """What the site answered: 'exists', 'rule' (a new password is ready to be typed), 'failed' or ''."""
        self.said = ""
        if not self.password or not application_sign_up(page):
            return ""
        said = _new_text(before, _blockers(page)["body"])
        self.said = _first_sentence(said, self.password)
        if _says(EXISTS_RX, said):
            claim = site_accounts.open_claim(self.key) or {}
            if claim.get("tested") or claim.get("sign_ups", 0) < 2:  # else an earlier, cut-off run may have made it: tested first
                site_accounts.mark_exists(self.key, self.password)
            self.password = ""
            return "exists"
        if _says(PW_RULE_RX, said):
            site_accounts.mark_refused(self.key, self.password)
            if self.tries:
                self.issue = "password_rule"
                return "failed"
            self.tries += 1
            self.password = _next_password(self.key, said, self.password)
            return "rule"
        if _says(_NO_ACCOUNT_RX, said):  # pressing again would only be refused again
            site_accounts.mark_refused(self.key, self.password)
            _keep_words(said, self.password)
            self.issue = "still_signup_form"
            return "failed"
        return ""

    def refused(self) -> None:
        """The form was not accepted and stayed where it was: no account came out of it."""
        if self.password:
            site_accounts.mark_refused(self.key, self.password)

    def accepted(self, page) -> None:
        """The form went on. The account exists; its password is proven only by a signed-in page."""
        if self.password:
            site_accounts.confirm(self.key, proven=signed_in_page(page))
            self.password = ""


def _new_password_boxes(page):
    """-> (scope, password fields) of the form application_sign_up() saw; a sign-in form beside it is left alone."""
    import career_apply as ca
    for sc in ca._scopes(page):
        if sc is not page and not _same_site(page.url, sc.url):
            continue
        try:
            fields = [f for f in sc.evaluate(FIELDS_JS) if f["type"] == "password" and not f["foreign"]]
        except Exception:  # noqa: BLE001 - frame navigated away
            continue
        for form in dict.fromkeys(f["form"] for f in fields):
            mine = [f for f in fields if f["form"] == form]
            if len(mine) >= 2 or mine[0]["ac"] == "new-password":
                return sc, mine
    return None, []


def _rules(page, fields: list) -> dict:
    limits = [f["max"] for f in fields if f["type"] == "password" and f.get("max")]
    return site_accounts.password_rules(_blockers(page)["body"], min(limits) if limits else 0)


def _next_password(key: str, said: str, old: str) -> str:
    """Another password after the site refused `old`: by what the message says, else with symbols left out (or put in)."""
    rules = site_accounts.password_rules(said)
    if "symbols" not in rules and not re.search(r"at least|minimum|\blong|characters? (?:or more|long)|upper|lower|digit", said, re.I):
        rules["symbols"] = "" if re.search(r"[^A-Za-z0-9]", old) else site_accounts.SYMBOLS
    elif "symbols" not in rules and re.search(r"[^A-Za-z0-9]", old) and re.search(r"\b(?:invalid|not allowed|unsupported)\b", said, re.I):
        rules["symbols"] = ""
    return site_accounts.reserve(key, "", rules, replace=True)


def _new_text(before: str, after: str) -> str:
    import career_apply as ca
    return ca._new_text(before, after)


def _first_sentence(said: str, secret: str) -> str:
    """The first new line of the page that is a sentence, for the owner. A line that repeats the password is never told."""
    lines = (" ".join(line.split()) for line in str(said or "").splitlines())
    return next((x for x in lines if 12 <= len(x) <= 200 and x.count(" ") >= 2 and not x.endswith("?") and not (secret and secret in x)), "")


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


def _tick_consent(sc, f: dict) -> None:
    import career_apply as ca
    if not f["checked"] and ca.CONSENT_RX.search(f["label"]) and not ca.MARKETING_RX.search(f["label"]):
        sc.locator(f'[data-ajsa="{f["i"]}"]').first.check(timeout=6000, force=True)


# The boxes of the application reader that stand in the form of the filled account boxes.
_SAME_FORM_JS = r"""ids => { const pw = [...document.querySelectorAll('[data-ajsa]')].find(e => e.type === 'password');
  return !pw ? [] : ids.filter(i => { const e = document.querySelector('[data-ajs="' + CSS.escape(i) + '"]'); return !!e && (e.form || null) === (pw.form || null); }); }"""


def _fill_rest(sc, F: dict, host: str, log) -> list:
    """The other required fields of a sign-up form, answered like those of an application: from the profile and the saved
    answers, else by the owner. -> the labels that stay open."""
    import career_apply as ca
    from career_apply_blanks import name
    more = form_help.get()
    if not more:
        return []
    job, ask, ask_user = more.get("job") or {}, more.get("ask"), more.get("ask_user")

    def open_fields() -> list:
        descs = ca._collect(sc)
        mine = set(sc.evaluate(_SAME_FORM_JS, [d["i"] for d in descs if d.get("i")]))
        return [d for d in descs if d.get("i") in mine and d.get("required") and (d.get("type") or "").lower() != "password"
                and d.get("kind") != "file" and not str(d.get("value") or "").strip() and not d.get("checked") and not d.get("group_checked")]
    try:
        for turn in range(2):
            todo = open_fields()
            if not todo:
                return []
            for d in todo:
                act, val, _ = ca.decide(d, F, job, ask)
                if act not in ("skip", "unresolved", "upload"):
                    ca._apply_action(sc, d, act, val, F)
            left = [d for d in open_fields() if ca.decide(d, F, job, ask)[0] == "unresolved"]
            if not left or turn or ask_user is None or not ca._ask_missing(left, F, job, ask_user, more["budget"], all_descs=left):
                return [name(d)[:80] for d in left]
    except Exception as exc:  # noqa: BLE001 - the site then says itself what it misses
        log(f"  account step: extra sign-up fields on {host} not read ({type(exc).__name__})")
    return []


def _after_press(page, before: str, timeout_s: float = 8.0) -> tuple[dict, str]:
    """Wait for the site's answer to a sign-up. -> (blockers, the text that is new since the press)."""
    _settle(page)
    deadline = time.monotonic() + timeout_s
    while True:
        b = _blockers(page)
        said = _new_text(before, b["body"])
        if (not b["password"] and b["body"].strip() or b["challenge"] or VERIFY_TEXT_RX.search(said) or _scope(page, "code")[0] is not None
                or any(_says(rx, said) for rx in (EXISTS_RX, PW_RULE_RX, FORM_ERROR_RX)) or time.monotonic() >= deadline
                or b["password"] and kind(page) != "signup"):
            return b, said
        page.wait_for_timeout(400)


def _fill_sign_up(sc, fields: list, F: dict, pw: str, host: str, log) -> None:
    for f in fields:
        role = _role(f)
        try:
            if role == "password":
                _fill(sc, f, pw)
            elif role in ("email", "first", "last", "phone", "name", "linkedin", "country", "state", "city", "postal_code") and F.get(role):
                _fill(sc, f, F[role])
            elif role == "checkbox":
                _tick_consent(sc, f)
        except Exception as exc:  # noqa: BLE001 - one box that takes no text: the site says so if it matters
            if role == "password":
                raise
            log(f"  account step: a sign-up box on {host} took no value ({type(exc).__name__})")


def _sign_up(page, F: dict, host: str, log) -> str:
    if application_sign_up(page):
        log(f"  account step: signing up is part of the application form on {host}")
        return "ok"  # apply_one fills it: FormAccount
    sc, fields = _scope(page)
    if sc is None or not _account_origin(sc, host) or _stopped() or not F.get("email"):
        return "failed"
    key = _account(host)
    claim = site_accounts.open_claim(key)
    if claim and claim["sign_ups"] >= site_accounts.MAX_SIGN_UPS:
        log(f"  account step: sign-up already sent {claim['sign_ups']} times on {host} (unconfirmed_registration)")
        return "failed"
    try:
        pw = site_accounts.reserve(key, F["email"], _rules(page, fields))
    except site_accounts.SignUpInProgress:  # another lane signs up / signed up on this site: never replace its password
        log(f"  account step: another application signed up or is signing up on {host}; not creating a second account (signup_in_progress)")
        return "failed"
    _fill_sign_up(sc, fields, F, pw, host, log)
    still_open = _fill_rest(sc, F, host, log)
    if still_open:
        site_accounts.unsent(key, pw, pressed=False)
        log(f"  account step: sign-up on {host} still asks for {len(still_open)} answer(s) (signup_question)")
        return "failed"
    for attempt in range(2):
        before = _blockers(page)["body"]
        site_accounts.mark_sent(key, pw)  # before the press: whatever happens now, this password may be the account's
        if not _submit(sc, SIGNUP_BTN_RX):
            if _account_origin(sc, host) and kind(page) == "signup":
                site_accounts.unsent(key, pw, pressed=True)
            log(f"  account step: sign-up stopped on {host} (no_submit_button)")
            return "failed"
        b, said = _after_press(page, before)
        if b["challenge"]:
            log(f"  account step: sign-up paused on {host} (captcha)")
            return "captcha"  # not confirmed: after the user's CAPTCHA the sign-up runs again
        if _says(EXISTS_RX, said):
            mine = site_accounts.open_claim(key) or {}
            if mine.get("tested") or mine.get("sign_ups", 0) < 2:
                site_accounts.mark_exists(key, pw)  # this password was never set there
            elif _follow_link(page, SIGNIN_LINK_RX) and _wait_kind(page, "login") == "login":  # an earlier, cut-off run may have made it
                log(f"  account step: the account on {host} may be the app's own; signing in with it")
                return _sign_in(page, {"email": mine.get("email") or F["email"], "password": pw, "password_unproven": True}, host=host, log=log)
            log(f"  account step: sign-up stopped on {host} (account_exists)")
            return "failed"  # an account we do not know the password of: the user signs in
        verify = VERIFY_TEXT_RX.search(said) or _scope(page, "code")[0] is not None
        if verify or not b["password"] or kind(page) != "signup":
            break
        if not _says(PW_RULE_RX, said):
            if _says(FORM_ERROR_RX, said):
                site_accounts.mark_refused(key, pw)
            _keep_words(said, pw)
            log(f"  account step: sign-up stopped on {host} (still_signup_form)")
            return "failed"  # still the sign-up form (a field the site rejected): no account was made
        site_accounts.mark_refused(key, pw)
        sc, fields = _scope(page)
        if attempt or sc is None or not _account_origin(sc, host) or _stopped():
            log(f"  account step: sign-up stopped on {host} ({'password_rule' if attempt else 'retry_scope_lost'})")
            return "failed"
        try:  # the site refuses this password: one more, by its rules
            pw = _next_password(key, said, pw)
        except site_accounts.SignUpInProgress:
            log(f"  account step: sign-up stopped on {host} (signup_in_progress)")
            return "failed"
        _fill_sign_up(sc, fields, F, pw, host, log)  # many sites give the form back empty
        _fill_rest(sc, F, host, log)
    proven = signed_in_page(page)
    if site_accounts.confirm(key, proven=proven):
        log(f"  🔑 created an account on {host}")
        if proven:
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
    before = _blockers(page).get("body", "") if host else ""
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
    said = _new_text(before, after.get("body", "")) if host else ""
    if not host or after.get("challenge"):
        return "ok"
    if not after.get("password"):
        if after.get("denied") or _says(DEAD_END_RX, said) or _says(LATER_RX, said) or VERIFY_TEXT_RX.search(said) or _scope(page, "code")[0] is not None \
                or _email_only_scope(page)[0] is not None:
            return "ok"  # a code is asked, or the site has an error: that says nothing about the password
        _proven()
        site_accounts.confirm(_account(host), proven=True)
        site_accounts.prove_password(_account(host), acct["password"])
    elif VERIFY_TEXT_RX.search(said):
        pass  # the site wants the mail address confirmed first: that says nothing against the password
    elif LATER_RX.search(said) and not WRONG_PASSWORD_RX.search(said):
        if log:
            log(f"  account step: sign-in not possible now on {host} (sign_in_unavailable)")
        return "failed"
    elif acct.get("password_unproven") or WRONG_PASSWORD_RX.search(after.get("body", "")):
        if (urlsplit(page.url).hostname or "").removeprefix("www.") != _account(host).partition("/")[0] and _account(host) != host:
            site_accounts.keep_apart(urlsplit(page.url).hostname or "")  # the login of the employer's other host stays as good as it was
            return "ok"
        site_accounts.refuse_password(_account(host), acct["password"])  # one try only: never lock the owner's account
    return "ok"


def _account(host: str) -> str:
    return _account_key.get() or ("" if site_accounts.shared_portal(host) else host)


def _proven() -> None:
    if _proof.get() is not None:
        _proof.get().append(True)


# The whole document: the page header, where most portals keep this control, is outside the form surface.
SIGN_IN_OFFERED_JS = r"""() => {
  const all = (root, out) => { for (const e of root.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) all(e.shadowRoot, out); } return out; };
  return all(document, []).some(e => e.matches('button,a,[role=button],input[type=submit],input[type=button]')
    && !e.disabled && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'
    && /^\s*(?:(?:sign|log)[ -]?in|anmelden|einloggen|se connecter|connexion|iniciar sesi[óo]n|entrar|accedi|inloggen|zaloguj(?: si[ęe])?|logga in|log ind|logg inn)\s*$/i.test(e.innerText || e.value || e.getAttribute('aria-label') || ''));
}"""


_SIGN_OUT_JS = r"""() => {
  const all = (root, out) => { for (const e of root.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) all(e.shadowRoot, out); } return out; };
  const says = e => (e.innerText || e.textContent || e.value || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  const out_ = /^(?:(?:sign|log)[ -]?(?:out|off)|abmelden|ausloggen|(?:se )?d[ée]connecter|d[ée]connexion|cerrar sesi[óo]n|salir|sair|terminar sess[ãa]o|esci|disconnetti|uitloggen|afmelden|wyloguj(?: si[ęe])?|logga ut|log ud|logg ut)$/i;
  const in_ = /(?:^|[^\p{L}])(?:(?:sign|log)[ -]?in|anmelden|einloggen|registrieren|se connecter|connexion|iniciar sesi[óo]n|entrar|accedi|inloggen|zaloguj(?: si[ęe])?|logga in|log ind|logg inn|register|sign[ -]?up|create (?:an |your )?account)(?![\p{L}])/iu;
  const about = /settings|details|history|security|preferences|activity|methods?|einstellungen|sicherheit/i;
  const controls = all(document, []).filter(e => e.matches('button,a,[role=button],[role=menuitem],input[type=submit],input[type=button]'));
  const shown = e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  if (controls.some(e => shown(e) && (out_.test(says(e)) || /^candidate home$/i.test(says(e))))) return true;
  // An account menu that is folded shut keeps the control hidden; a page that also holds a sign-in control proves nothing.
  return controls.some(e => out_.test(says(e))) && !controls.some(e => in_.test(says(e)) && says(e).length < 80 && !about.test(says(e))) ? 'folded' : false;
}"""


def signed_in_page(page) -> bool:
    """Somebody is signed in on this page: it offers to sign out, and it offers no sign-in. The only proof of an account."""
    import career_apply as ca
    try:
        b = _blockers(page)
        if b.get("password") or b.get("challenge") or b.get("denied") or _sign_in_offered(page):
            return False
        seen = [sc.evaluate(_SIGN_OUT_JS) for sc in ca._scopes(page) if sc is page or _same_site(page.url, sc.url)]
        # A hidden "Sign out" stands in the header of many pages for everybody: a page that wants an email address first is a sign-in page.
        return True in seen or "folded" in seen and not _asks_email_first(page) and not VERIFY_TEXT_RX.search(b.get("body") or "")
    except Exception:  # noqa: BLE001 - the page moved on: not seen, so not proven
        return False


def _asks_email_first(page) -> bool:
    """A box for an email address alone with a button that goes on with it: nobody is signed in. A newsletter has another button."""
    sc, fields = _scope(page, "email")
    return _email_only_scope(page)[0] is not None or len(fields) == 1 and bool(_account_button(sc, EMAIL_LOGIN_BTN_RX, fields[0]["i"]))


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
    """The owner's sign-in request ended. A tap on Done is not proof: record it only once the page shows that somebody is
    signed in (signed_in_page). A wall that went away without that is kept as nothing. Never raises."""
    try:
        clear = 0
        for left in range(wait_s, -1, -1):
            if cleared():
                clear += 1
                if signed_in_page(page):
                    return _remember(page, wall_url, True, company)
                if _sign_in_offered(page) or clear > 3:
                    return False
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
        return _enter_code(page, host, "", ask_value, f"Enter the SMS / phone OTP code {host} sent", "sms_otp_empty", log)
    mail = wait_mail(host, since) or {}
    if _stopped():  # N1: STOP turned on during the mail wait (up to 180 s): no link is followed, no code typed
        return "skipped"
    if mail.get("link"):
        page.goto(mail["link"], wait_until="domcontentloaded")
        _settle(page)
        sc, fields = _scope(page, "code")
        if sc is None:
            if signed_in_page(page):
                _proven()
            return "ok"
    if sc is None:
        if log:
            log(f"  account step: verification stopped on {host} (mail_timeout)")
        return "failed"  # "check your inbox" but no mail came
    return _enter_code(page, host, mail.get("code") or "", ask_value, f"Enter the code {host} sent to your email or phone", "otp_empty", log)


def _enter_code(page, host: str, code: str, ask_value, wanted: str, empty: str, log) -> str:
    """Type the code of the mail, else the one he reads out. A refused code is not the end: he is asked for the newest one, once
    more when he mistyped it, and is told when no code was accepted."""
    for left in (2, 1, 0) if code else (1, 0):
        sc, fields = _scope(page, "code")
        code = code or ask_value("otp", host, page.url, wanted)
        if not code:
            if log:
                log(f"  account step: verification stopped on {host} ({empty})")
            return "failed"
        if _stopped():  # N1: the owner's answer can arrive after STOP
            return "skipped"
        if sc is None or not _account_origin(sc, host):
            return "failed"
        before = _blockers(page).get("body", "")
        _fill(sc, next(f for f in fields if _role(f) == "code"), code)
        if not _submit(sc, VERIFY_BTN_RX, next(f["i"] for f in fields if _role(f) == "code")):
            return "failed"
        _settle(page)
        body = _blockers(page).get("body", "")
        said = _new_text(before, body)
        if _scope(page, "code")[0] is None or not _says(WRONG_CODE_RX, said):
            if signed_in_page(page):  # a code can also confirm the address only
                _proven()
            return "ok"
        if left:
            code, wanted = "", f"{host} did not accept that code. Enter the newest code it sent to your email or phone"
    if log:
        log(f"  account step: verification stopped on {host} (wrong_code)")
    return "failed"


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
    if _blockers(page).get("denied") or _says(DEAD_END_RX, _blockers(page)["body"]) or _says(LATER_RX, _blockers(page)["body"]):
        log(f"  account step: sign-in stopped on {host} (sign_in_unavailable)")
        return "failed"  # the link was used up or the site has an error
    _proven()  # the code or link of an email sign-in was accepted
    log(f"  signed in with email verification on {host}")
    return "ok"


def run(page, F: dict, host: str, dry: bool, ask_value=None, wait_mail=None, log=print) -> str:
    """Remember only account controls that completed a verified same-site transition."""
    actions, proof = [], []
    wall_url = "" if dry or _stopped() else getattr(page, "url", "") or ""  # under STOP the page is not touched
    _site_words.set("")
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


def _epoch(when) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(when)).timestamp()
    except ValueError:
        return 0.0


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
    key = _account(host)
    if not _account_key.get() and site_accounts.shared_portal(host):
        log(f"  account step: {host} serves several employers and this page does not name the one it is for (employer_unknown)")
        return "failed"  # another employer's password must not be typed here, and a new account could not be found again
    acct = site_accounts.get(key)
    if not acct and _account_origin(page, host) and site_accounts.other_lane_signing_up(key):
        log(f"  account step: another application is signing up on {host} right now (signup_in_progress)")
        return "failed"
    # A sign-up of this app that nobody saw confirmed: the account may exist with exactly this password. It is tested once
    # at the sign-in, and only if the site refuses it the same sign-up is sent again. Never a second account.
    claim = None if acct else site_accounts.open_claim(key)
    if claim and claim["sent"] and not claim["tested"] and _account_origin(page, host):
        site_accounts.reserve(key, claim["email"])  # this lane goes on with it
        acct = {"email": claim["email"], "password": claim["password"], "created": claim["created"], "password_unproven": True, "claim": True}
    # Where the owner has an own account only he can sign in: a second account is never made.
    if (not acct and _account_origin(page, host) and site_accounts.owner_managed(page.url)
            and (k is not None or _email_only_scope(page)[0] is None)):
        if k != "login":
            _follow_link(page, SIGNIN_LINK_RX)
        log(f"  account step: sign-in needed on {host} ({'account_exists' if site_accounts.account_exists(key) else 'owner_account'})")
        return "failed"
    ask = ask_value or (lambda *a, **k: None)
    mail = wait_mail or (lambda *a, **k: {})
    if k is None and _email_only_scope(page)[0] is None and _account_origin(page, host):
        # Some portals start with a chooser, before showing an email or password.
        if not _follow_link(page, SIGNIN_LINK_RX if acct else SIGNUP_LINK_RX):
            if not (acct and acct.get("claim") and _follow_link(page, SIGNUP_LINK_RX)):
                return "failed"
        blocked = _blockers(page)
        if blocked["challenge"]:
            return "captcha"
        if blocked.get("denied") or _stopped():
            return "failed"
        k = kind(page)
    if k is None:
        return _email_only_step(page, F, host, since, acct, ask, mail, log)
    if acct and acct.get("claim") and k == "signup" and not (_follow_link(page, SIGNIN_LINK_RX) and _wait_kind(page, "login") == "login"):
        acct, k = None, kind(page)  # no way to a sign-in here: the sign-up form itself says whether the account exists
        if k is None:
            log(f"  account step: sign-in stopped on {host} (no_signin_link)")
            return "failed"
    elif acct and acct.get("claim") and k == "signup":
        k = "login"
    st = _password_step(page, F, host, acct, k, log)
    if st == "ok" and acct and acct.get("password_unproven") and _blockers(page)["password"] and (site_accounts.open_claim(key) or {}).get("tested"):
        # The site does not know this login, so that sign-up never came to an end: send it once more.
        log(f"  account step: the unconfirmed sign-up for {host} is not accepted; signing up again")
        acct, k = None, kind(page)
        st = _password_step(page, F, host, None, k or "login", log)
    if st != "ok":
        return st
    if application_sign_up(page):
        return "ok"
    if _blockers(page)["challenge"]:
        return "captcha"
    if acct and acct.get("password_unproven") and _scope(page, "code")[0] is None:
        since = min(since, _epoch(acct.get("created")) or since)  # the confirmation mail of that sign-up counts too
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
    if signed_in_page(page):  # the sign-up of this run, or the sign-in with its mailed code, ended signed in
        if acct and acct.get("claim"):
            site_accounts.confirm(key, proven=True)
        site_accounts.prove_password(key, (acct or {}).get("password") or (site_accounts.get(key) or {}).get("password") or "")
    return "ok"
