"""A form is never submitted with a required field known to be empty, and a refused Submit is recognised as one.

Live, 30 Dec 2026 (a Greenhouse form): two required dropdowns were answered on the phone while the form was open, the
answers never reached the page, Submit was pressed, the page said "This field is required." and the job was stored as
"submitted, no confirmation". Three things live here:
  HELD_JS     does a control hold a value? ats.kit.release() uses it to take an adapter's "handled" mark off a required
              control that is still empty, so an answer given later is applied to it;
  gaps()      what the live page still misses: every visible required control of every kind, handled by an adapter or not;
  Submission  what was on the page and on the wire around one press of Submit/Next. refused() names the fields only when
              it is certain that nothing was sent.
"""
from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import unquote_plus, urlsplit

from career_apply_js import ONE_OF_JS

SKIP_ATTR = "data-ajs-skip"          # ats.kit: an adapter handled this control
REQUIRED_ATTR = "data-ajs-required"  # the site refused a Submit because of this control: required, marked or not
MAX_REFUSALS = 2   # corrected and submitted again at most this often, each time only after a proven refusal
MAX_REPLANS = 3    # how often one step is planned again because a required control is still empty
MAX_PLANS = 12     # and at most this often in all, new questions included
OPEN_REQUEST_S = 5.0  # a request open for longer is a held connection, not an answer the form waits for

# held(e): true = the control holds a value, false = it is empty, null = this page does not say.
HELD_JS = r"""
  const _vis = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const _txt = e => ((e && (e.innerText || e.textContent)) || '').replace(/[\u200b\u25be\u25bc\u2304]/g, '').replace(/\s+/g, ' ').trim();
  const _nothing = /^(?:(?:please )?(?:select|choose(?! not\b)|pick|search(?! engine)|start typing|type (?:to|here|your))\b.*|(?:no|none) (?:selection|selected|option selected)|not selected|[-–—.…: ]*|-1)$/i;
  const _alone = (e, max) => {   // the largest box around e that holds no other field
    let best = null;
    for (let w = e.parentElement, i = 0; i < max && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
      if ([...w.querySelectorAll('input,select,textarea,[role=combobox]')].some(x => x !== e && !x.contains(e) && x.type !== 'hidden'
          && x.getAttribute('aria-hidden') !== 'true' && _vis(x))) break;
      best = w;
    }
    return best;
  };
  const held = e => {
    if (!e) return null;
    if (e.getAttribute('data-ajs-answered') === 'no') return true;   // the owner's answer is to leave this box unticked
    const type = (e.type || '').toLowerCase();
    if (type === 'file' || e.hasAttribute('data-ajs-resumebox')) {
      if (e.files?.length || e.hasAttribute('data-ajs-resume-done')) return true;
      const box = _alone(e, 5);
      return !!box && /[\w)\]-]\.(?:pdf|docx?|rtf|txt|odt)\b/i.test(_txt(box));   // the page shows the file it took
    }
    if (type === 'radio' || type === 'checkbox') return e.checked || e.getAttribute('aria-checked') === 'true';
    if (e.tagName === 'SELECT') {
      const o = e.selectedOptions && e.selectedOptions[0];
      return !!o && !!o.value && o.value !== '-1' && !_nothing.test(_txt(o));
    }
    if (e.tagName === 'TEXTAREA') return !!e.value.trim();
    const picker = e.getAttribute('role') === 'combobox' || /listbox|menu|tree|dialog|true/.test(e.getAttribute('aria-haspopup') || '');
    if (e.tagName !== 'INPUT') {
      if (!picker) return null;
      const list = e.closest('[data-automation-id^=formField]') || e;
      if (list.querySelector('[data-automation-id=selectedItem],[data-automation-id=selectedItemList] li')) return true;
      return !_nothing.test(_txt(e)) && !e.hasAttribute('data-placeholder') && !e.querySelector('[data-placeholder]');
    }
    if (!picker) return !!e.value.trim();
    const box = e.closest('[class*=select__control i],[class*=select-shell i],[class*=select__container i],[class*=value-container i],[class*=valuecontainer i],[class*=-control]')
      || _alone(e, 3) || e.parentElement;
    const own = box && _alone(e, 6) || box;
    if (own && [...own.querySelectorAll('[class*=single-value i],[class*=singlevalue i],[class*=multi-value i],[class*=multivalue i],[class*=selected-value i],[class*=selectedvalue i],[data-automation-id=selectedItem]')]
        .some(v => _vis(v) && !_nothing.test(_txt(v)))) return true;
    // react-select keeps an empty required input next to the box until something is chosen. Typed text is no choice.
    if (own && [...own.querySelectorAll('input[required][aria-hidden=true]')].some(x => x !== e && !x.value)) return false;
    if (e.value.trim()) return !/select__input/.test(typeof e.className === 'string' ? e.className : '');
    if (own && [...own.querySelectorAll('input[type=hidden]')].some(x => x.value && x.value !== '0' && !/^(?:false|null|undefined|\{\}|\[\])$/.test(x.value))) return true;
    if (own && [...own.querySelectorAll('[class*=placeholder i]')].some(_vis)) return false;
    return _nothing.test(_txt(box)) ? false : null;
  };
"""

# The scanner leaves handled controls out. For a look at the whole form the marks are set aside and put back.
_SHOW_JS = """([attr, hide]) => { const from = hide ? attr + '-aside' : attr, to = hide ? attr : attr + '-aside';
  document.querySelectorAll('[' + from + ']').forEach(e => { e.removeAttribute(from); e.setAttribute(to, '1'); }); }"""

_LOOK_JS = "(ids) => {" + HELD_JS + ONE_OF_JS + r"""
  const bad = /\b(?:required|invalid|error|missing|must|cannot|can't|not valid|please|enter|select|choose|provide|complete|fill|incorrect|wrong|too (?:short|long)|pflichtfeld|erforderlich|ungültig|obligatoire|requis|invalide|obligatorio|requerido|obrigat[oó]rio|obbligatorio|verplicht|påkrevd|wymagane|必須|必填|필수)/i;
  const out = {};
  for (const id of ids) {
    const e = document.querySelector('[data-ajs="' + id + '"]');
    if (!e) continue;
    const said = [], seen = new Set(), errors = new Set();
    const lines = n => (n.innerText || n.textContent || '').split('\n').map(x => x.trim()).filter(Boolean);
    const add = n => {
      if (!n || !_vis(n) || seen.has(n)) return;
      seen.add(n); said.push(...lines(n));
      // The page's own error elements count in every language, not only when a known word is in them.
      const mark = '[class*=error i],[class*=invalid i],[role=alert]';
      for (const x of [n, ...n.querySelectorAll(mark)])
        if (x.matches(mark) && _vis(x) && !x.querySelector('input,select,textarea,label')) lines(x).forEach(t => /\p{L}/u.test(t) && errors.add(t));
    };
    for (const a of ['aria-errormessage', 'aria-describedby']) (e.getAttribute(a) || '').split(/\s+/).forEach(x => x && add(document.getElementById(x)));
    const group = ['radio', 'checkbox'].includes((e.type || e.getAttribute('role') || '').toLowerCase()) && e.closest('fieldset,[role=radiogroup],[role=group]');
    let box = group ? (group.parentElement && group.parentElement.querySelectorAll('input:not([type=hidden]),select,textarea').length === group.querySelectorAll('input:not([type=hidden]),select,textarea').length
      && group.parentElement.tagName !== 'FORM' ? group.parentElement : group) : _alone(e, 6);
    add(box);
    // An error line put right after the field, in a form without a box per field.
    for (let s = (group || e).nextElementSibling; s && !s.matches('input,select,textarea,button,label,fieldset') && !s.querySelector('input,select,textarea,button'); s = s.nextElementSibling) add(s);
    const box_ = e.type === 'checkbox';
    out[id] = {own: box_ && (e.required || e.getAttribute('aria-required') === 'true' || /[*\u2731]\s*$/.test((e.labels?.[0]?.innerText || '').trim())),
      one_of: box_ && oneOfMany(e), held: held(e), invalid: e.getAttribute('aria-invalid') === 'true' || !!(group && group.getAttribute('aria-invalid') === 'true'),
      native: e.validity?.valid === false && !!e.form && !e.form.noValidate, said: [...new Set(said)].filter(x => x.length <= 300 && (bad.test(x) || errors.has(x)))};
  }
  return out;
}"""


def _skip(e: Exception) -> None:
    print(f"form check skipped: {type(e).__name__}", flush=True)  # never page text or an answer


def name(d: dict) -> str:
    return " ".join(str(d.get("label") or d.get("name") or d.get("id") or d.get("kind") or "").split())[:300]


def key(d: dict) -> tuple:
    return (d.get("kind"), d.get("id") or "", d.get("name") or "", name(d).casefold(), str(d.get("group") or "").casefold())


def value(d: dict):
    if d.get("kind") == "radio":
        return next((o.get("text") for o in d.get("options") or [] if o.get("checked")), "x" if d.get("checked") else "")
    return bool(d.get("checked")) if d.get("kind") == "checkbox" else str(d.get("value") or "")


def look(scope, strict: bool = False) -> list[dict]:
    """Every control of the form with d["held"] (True / False / None = unknown), d["invalid"], d["native"], d["said"].
    strict: a form that cannot be read is an error, not an empty form."""
    import career_apply_browser as cb
    try:
        scope.evaluate(_SHOW_JS, [SKIP_ATTR, False])
        try:
            descs = cb._this_form(scope)
        finally:
            scope.evaluate(_SHOW_JS, [SKIP_ATTR, True])
        seen = scope.evaluate(_LOOK_JS, [d["i"] for d in descs if d.get("i")])
    except Exception as e:  # noqa: BLE001
        _skip(e)
        if strict:
            raise
        return []
    return settle(descs, seen)


def _stands_alone(d: dict) -> bool:
    """A box required on its own: no other box's tick answers for it."""
    return bool(d.get("own_required") and not d.get("one_of"))


def settle(descs: list[dict], seen: dict | None = None) -> list[dict]:
    seen = seen or {}
    ticked = {d["group"] for d in descs if d.get("kind") == "checkbox" and d.get("group") and d.get("checked")}
    for d in descs:
        got = seen.get(d.get("i") or "") or {}
        state = got.get("held")
        if d.get("kind") == "checkbox":
            d.update(own_required=got.get("own", d.get("own_required")), one_of=got.get("one_of", d.get("one_of")))
        if d.get("kind") in ("radio", "checkbox"):
            state = bool(d.get("checked") or d.get("group") in ticked and not _stands_alone(d) or state is True)
        elif d.get("chooser"):
            state = bool(d.get("uploaded") or d.get("resume_done"))
        elif d.get("kind") == "file":
            state = bool(state or d.get("uploaded") or d.get("resume_done"))
        elif d.get("widget") == "editor_frame":
            state = bool(str(d.get("value") or "").strip())
        elif state is None and str(d.get("value") or "").strip():
            state = True
        d.update(held=state, invalid=bool(got.get("invalid")), native=bool(got.get("native")), said=got.get("said") or [])
    return descs


def gaps(scope, *, files: bool = True, uploads: dict | None = None, strict: bool = False) -> list[dict]:
    """The visible required controls that hold no value now. A control whose state the page does not show is no gap.
    uploads: career_apply_upload.FormState.uploads; a slot that took its file may show nothing afterwards."""
    from career_apply_upload import _slot
    out, groups = [], set()
    for d in look(scope, strict):
        if not d.get("required") or d["held"] is not False or not name(d):
            continue
        if d.get("kind") == "file" and (not files or (uploads or {}).get(_slot(d), {}).get("ok")):
            continue
        if d.get("kind") == "checkbox" and d.get("group") and not _stands_alone(d):
            if d["group"] in groups:
                continue
            groups.add(d["group"])
        out.append(d)
    return out


def standing(scope, strict: bool = False) -> list[dict]:
    """What keeps this form from being complete and no answer can change: a required control nobody here can operate, a
    read-only box that is empty, a closed section with an unanswered required question. Read right before Submit or Next."""
    from page_reader_js import STANDING_JS
    try:
        scope.evaluate(_SHOW_JS, [SKIP_ATTR, False])
        try:
            found = scope.evaluate(STANDING_JS)
            found += [d for d in scope.evaluate(_UNLISTED_JS) if name(d) not in {name(x) for x in found}]
        finally:
            scope.evaluate(_SHOW_JS, [SKIP_ATTR, True])
    except Exception as e:  # noqa: BLE001 - the page moved on; the next look decides
        _skip(e)
        if strict:
            raise
        return []
    # A human check is the owner's and has its own way (career_apply_browser._blocked).
    return [d for d in found if name(d) and not re.search(r"captcha", f"{name(d)} {d.get('id')} {d.get('name')}", re.I)]


def open_section(scope, opened: list) -> bool:
    """Open one closed section that hides an unanswered required question; each one at most twice (an accordion closes the
    others). True: the form shows more than before."""
    from page_reader_js import OPEN_SECTION_JS
    try:
        found = scope.evaluate(OPEN_SECTION_JS, [x for x in opened if opened.count(x) >= 2])
    except Exception as e:  # noqa: BLE001
        _skip(e)
        return False
    if found:
        opened.append(found)
    return bool(found)


# Shared by the two scripts below: the form that holds the fields of the last look, and its required, unanswered controls
# inside one box, by name. A control counts as required by its own attribute or by the star at its label.
_LEFT_JS = r"""
  const seen = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const say = e => ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim();
  const forms = [...document.querySelectorAll('[data-ajs]')].map(e => e.form || e.closest('form')).filter(Boolean);
  const form = forms.sort((a, b) => forms.filter(f => f === b).length - forms.filter(f => f === a).length)[0] || null;
  const nameOf = e => say(e.labels && e.labels[0]) || (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => say(document.getElementById(i))).join(' ').trim()
    || e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.name || '';
  const starred = e => e.required || e.getAttribute('aria-required') === 'true' || /[*\u2731]\s*$/.test(nameOf(e));
  const empty = e => /^(?:radio|checkbox)$/.test(e.type) ? !(e.checked || e.name && [...(e.form || document).querySelectorAll('input')].some(x => x.checked && x.name === e.name)) : !(e.value || '').trim();
  const left = box => [...box.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=password]),select,textarea')]
    .filter(e => !/captcha/i.test(e.name + ' ' + e.id) && starred(e) && empty(e));"""
# A tab whose panel is folded away and holds required, unanswered questions of this same form: its own button opens it. Tabs
# that are two ways to give one thing (upload or paste a resume) are no such steps.
_OPEN_TAB_JS = "(done) => {" + _LEFT_JS + r"""
  for (const t of document.querySelectorAll('[role=tab]')) {
    const id = t.getAttribute('aria-controls') || (t.getAttribute('data-bs-target') || t.getAttribute('data-target') || t.getAttribute('href') || '').replace(/^#/, '');
    const box = id && document.getElementById(id), name = say(t) || id;
    if (!box || seen(box) || !seen(t) || t.disabled || t.getAttribute('aria-disabled') === 'true' || done.includes(name) || (box.closest('form') || box.querySelector('form')) !== form) continue;
    const list = t.closest('[role=tablist]') || t.parentElement;
    if ([...list.querySelectorAll('[role=tab]')].some(x => document.getElementById(x.getAttribute('aria-controls') || '')?.querySelector('input[type=file],input[type=password]'))) continue;
    const open = left(box).filter(e => !e.disabled);
    if (!open.length) continue;
    t.click(); return name;
  }
  return ''; }"""
# Required questions no reader lists: a tab that does not open, a tick box the page keeps locked, a frame inside the form.
_UNLISTED_JS = "() => {" + _LEFT_JS + r"""
  const out = [], add = (e, widget) => nameOf(e) && out.push({kind: 'unknown', widget, label: nameOf(e).slice(0, 300), name: e.name || '', id: e.id || '', required: true});
  for (const t of document.querySelectorAll('[role=tab][aria-controls]')) {
    const box = document.getElementById(t.getAttribute('aria-controls'));
    if (box && !seen(box) && form && box.closest('form') === form) left(box).filter(e => e.willValidate && e.required && !form.noValidate).forEach(e => add(e, 'hidden_tab'));
  }
  for (const e of (form || document).querySelectorAll('input[type=checkbox]:disabled')) if (!e.checked && starred(e) && (seen(e) || seen(e.labels && e.labels[0]))) add(e, 'locked');
  for (const f of form ? form.querySelectorAll('iframe') : []) {
    let inner = null; try { inner = f.contentDocument; } catch (_) {}
    if (inner && inner.body && seen(f)) left(inner).filter(seen).forEach(e => add(e, 'in_frame'));
  }
  return out; }"""


def open_tab(scope, opened: list) -> bool:
    """Open one tab that hides required, unanswered questions of this form; each one at most twice."""
    try:
        found = scope.evaluate(_OPEN_TAB_JS, [x[4:] for x in opened if x.startswith("tab:") and opened.count(x) >= 2])
    except Exception as e:  # noqa: BLE001
        _skip(e)
        return False
    if found:
        opened.append(f"tab:{found}")
    return bool(found)


def require(scope, keys) -> None:
    """The site refused the form because of these controls: from now on they count as required, whatever their label says."""
    if not keys:
        return
    ids = [d["i"] for d in look(scope) if key(d) in keys and d.get("i")]
    try:
        scope.evaluate("([ids, attr]) => ids.forEach(i => document.querySelector('[data-ajs=\"' + i + '\"]')?.setAttribute(attr, '1'))", [ids, REQUIRED_ATTR])
    except Exception as e:  # noqa: BLE001
        _skip(e)


# ---------------------------------------------------------------- after a press of Submit or Next
_CHECK_RX = re.compile(r"^https://(?:[\w-]+\.)*(?:google\.com/recaptcha|recaptcha\.net|hcaptcha\.com|challenges\.cloudflare\.com|gstatic\.com)\b", re.I)
_REFUSED_STATUS = (400, 422)


# A shared worker sends requests no browser event reports: a page that started one can never prove that nothing was sent.
_SHARED_WORKER_JS = """() => { const S = window.SharedWorker; if (S) window.SharedWorker = new Proxy(S, {construct(t, a) { window.__ajsShared = true; return new t(...a); }}); }"""


def _site(host: str) -> str:
    """The site a host belongs to: api.acme.example and careers.acme.example are one. A shared hosting address stands alone."""
    from career_apply_browser import _registrable_domain
    import career_resolve
    if career_resolve.ATS_HOST_RX.search(host):
        return ".".join(host.split(".")[-2:])
    return _registrable_domain(host) or host


# A request that ends the application by its own words, not a draft that is saved while the form is filled.
_ENDS_RX = re.compile(r"[/_-](?:submit|finali[sz]e)(?:application|form)?/?(?:[?\s]|$)|[\"']?\b(?:_?action|operation|event|command|intent|status|state)[\"']?\s*[=:]\s*[\"']?submit(?:ted)?\b|"
                      r"[\"']?\b(?:is_?)?(?:final_?)?submit(?:ted)?[\"']?\s*[=:]\s*[\"']?(?:true|1)\b")
_SAVES_RX = re.compile(r"draft|auto-?_?save|validat|preview|progress|parse|check")
_UNSAFE_SAVE_PATH_RX = re.compile(r"(?:^|[^a-z])(?:submit|finali[sz]e|send|confirm|lodge)(?:[^a-z]|$)")
_UNSAFE_SAVE_SEG_RX = re.compile(r"(?:^|[^a-z])(?:submit|finali[sz]e|final|send|confirm|lodge|apply|complete|application)(?:[^a-z]|$)")
_UNSAFE_SAVE_TEXT_RX = re.compile(
    r"[\"']?\b(?:_?action|operation|event|command|intent|status|state)[\"']?\s*[=:]\s*[\"']?(?:submit(?:ted)?|apply|complete|final(?:i[sz]e)?)\b|"
    r"[\"']?\b(?:is_?)?(?:final_?|complete_?)?(?:submit(?:ted)?|apply|complete|final)\b[\"']?\s*[=:]\s*[\"']?(?:true|1|yes)\b"
)
# A request without any answer of the form that still ends the application: ".../submit", ".../applications", {"action": "submit"}.
_SUBMITS_RX = re.compile(r"\b(?:submit(?:ted)?|finali[sz]e|complete)\b|/(?:apply|applications?)/?(?:[?\s]|$)")


# A request a script sends by GET that asks for the application by its own words. Only for a visitor the site knows: an
# unknown one cannot have applied.
_SAYS_APPLY_RX = re.compile(r"(?<![a-z])(?:apply|applied|submit(?:ted|ting)?|finali[sz]e|application/?(?:$|[?&=]))(?![a-z])")
_FILE_RX = re.compile(r"\.(?:js|mjs|css|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|map)$")
# Who can still send something after the page is left alone.
_WORKER_JS = "() => window.__ajsShared === true || !!navigator.serviceWorker?.controller"


# On the employer's own site an address like "/collect" alone makes no statistics: the content must be one, and not about a candidate.
_EVENT_RX = re.compile(r"\bevents?\b|page_?view|time_?stamp|metric|vital|session_?id|\b(?:page|url|href|referrer|ts|lcp|fid|cls|ttfb|ua)\b|click|impression|beacon|trace|duration|(?:anonymous|client|device)_?id|user_?agent", re.I)
_CANDIDATE_RX = re.compile(r"candidate|applicant|bewerber|candidat|resume", re.I)
# A write that by its own address only opens, looks up, saves or signs in.
_OPENS_RX = re.compile(r"(?<![a-z])(?:search|list|query|lookup|start|begin|init(?:iate)?|create|open|new|session|auth|login|signin|sign-in|token|csrf|consent|cookie|track|view|visit|log|config|settings|suggest|autofill|check|exists|status|"
                       r"draft|auto-?save|save|validate|preview|progress|parse|upload|locale|translate|captcha)s?(?![a-z])")
# The last word of an address that takes an application.
_SENDS_RX = re.compile(r"/(?:send|submit|finali[sz]e|complete)(?:[-_]?(?:application|form))?/?\s*$")
_TAKES_RX = re.compile(r"/(?:send|submit|finali[sz]e|complete|apply|applications?)(?:[-_]?(?:application|form))?/?\s*$")
_NO_WORDS = {"error", "fail", "failed", "failure", "rejected", "refused", "denied", "invalid", "closed", "expired", "ko", "nok", "not_accepted", "unsuccessful"}


def says_no(data, deep: int = 0) -> bool:
    """The server's own answer (JSON) says that it did not work."""
    if not isinstance(data, dict):
        return False
    low = {re.sub(r"[_-]", "", str(k).lower()): v for k, v in data.items()}
    if any(low.get(k) is False or str(low.get(k)).lower() == "false" for k in ("success", "ok", "accepted", "succeeded", "successful", "issuccess", "submitted", "result", "valid", "isvalid")):
        return True
    for k in ("status", "result", "state", "outcome", "code", "statuscode"):
        v = low.get(k)
        if isinstance(v, str) and v.strip().lower() in _NO_WORDS or isinstance(v, (int, str)) and not isinstance(v, bool) and re.fullmatch(r"[45]\d\d", str(v)):
            return True
    if low.get("success") is not True and any(v and str(v).strip().lower() not in ("none", "no", "null", "0", "false") for k in ("error", "errors", "errormessage", "exception") for v in [low.get(k)]):
        return True
    return deep < 1 and any(says_no(low.get(k), deep + 1) for k in ("data", "result", "response"))


def says_apply(url: str) -> bool:
    u = urlsplit(url or "")
    return bool(_SAYS_APPLY_RX.search(unquote_plus(f"{u.path}?{u.query}" if u.query else u.path).casefold()))


def _decoded(body: str) -> str:
    """The readable content of base64 parts: a form can travel as one coded word."""
    out = []
    for part in re.findall(r"[A-Za-z0-9+/_-]{24,}={0,2}", unquote_plus(body or "")[:200_000].replace(" ", "+"))[:20]:
        try:
            text = base64.b64decode(part.replace("-", "+").replace("_", "/").rstrip("=") + "=" * (-len(part.rstrip("=")) % 4)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if text.isprintable() or "\n" in text:
            out.append(unquote_plus(text))
    return " " + " ".join(out) if out else ""


def _opaque(body) -> bool:
    """One long word that says nothing (encrypted): it can be anything."""
    return bool(body and re.fullmatch(r"[\"\s]*[A-Za-z0-9+/=_.-]{200,}[\"\s]*", body) and not _decoded(body))


class Traffic:
    """The requests of this browser context, from before the form is opened."""

    def __init__(self, ctx):
        self.ctx, self.seen, self.scripted, self.writes, self.pages = ctx, 0, False, None, 0
        self.sites, self.values, self.who, self.checks = set(), set(), set(), []
        self.log = []    # every request since the last press, whatever it is: the evidence of what that press did
        self.sockets, self.before = 0, set()
        self.alone = []  # what the page sent while the form was being filled, before any press of this step
        self.attaching, self.ours = False, set()  # requests of an upload this bot makes itself (career_apply_upload.attach)
        self.status, self.open = {}, {}   # request -> HTTP status (0 = failed); request -> when it began
        self._heard, self._answers, self._read = set(), {}, {}  # pages listened to; address -> (session, id of the answer); request -> its JSON
        self.remote = getattr(getattr(ctx, "browser", None), "via_obscura", False) is True
        self._hooks = [("request", self._request), ("response", self._response), ("requestfailed", self._failed),
                       ("requestfinished", self._done), ("page", self._page)]
        try:
            for event, fn in self._hooks:
                ctx.on(event, fn)
            for page in ctx.pages:
                self._page(page)
            self.on = True
        except Exception:  # noqa: BLE001 - a context without events proves nothing
            self.on = False
        try:
            ctx._ajs_traffic = self  # wait_quiet() and the entry step find it here
            ctx.add_init_script(f"({_SHARED_WORKER_JS})()")
        except Exception:  # noqa: BLE001 - a stand-in context in a test
            pass

    def _own(self, url: str) -> bool:
        return _site(urlsplit(url).hostname or "") in self.sites

    def _text(self, r) -> str | None:
        """What the request says, lower case; None when nobody can read it (a file, a blob)."""
        try:
            body = "" if r.method in ("GET", "HEAD", "OPTIONS") else r.post_data
        except Exception:  # noqa: BLE001 - binary
            return None
        return None if body is None or _opaque(body) else (unquote_plus(f"{r.url} {body}") + _decoded(body)).casefold()

    def _names_applicant(self, text: str) -> bool:
        flat = re.sub(r"[\s().+-]", "", text)
        return any(w in text if "@" in w else w in flat for w in self.who)

    def _noise(self, r) -> bool:
        """Statistics and human checks: they never carry the application. On the site itself only the content decides."""
        from career_apply_upload import _TELEMETRY_RX
        own, text = self._own(r.url), self._text(r)
        if not own and (_CHECK_RX.search(r.url) or _TELEMETRY_RX.search(f"https://{urlsplit(r.url).hostname}/")):
            return True
        if not _TELEMETRY_RX.search(r.url) or text is None and own:
            return False
        if own and r.method not in ("GET", "HEAD", "OPTIONS"):
            body = unquote_plus(r.post_data or "")
            if not _EVENT_RX.search(body) or _CANDIDATE_RX.search(body):
                return False
        return text is None or not self._names_applicant(text)

    def _request(self, r):
        try:
            self.seen += 1
            if self.attaching:
                self.ours.add(r)
            script = r.resource_type in ("xhr", "fetch")
            self.scripted = self.scripted or script
            reads = r.method in ("GET", "HEAD", "OPTIONS")
            if script and not self._noise(r):
                self.open[r] = time.monotonic()
            if not reads and not self._noise(r):
                self.alone.append(r)
            if self.writes is None:
                return
            if len(self.log) < 2000:
                self.log.append(r)
            if _CHECK_RX.search(r.url) and not reads:
                self.checks.append(r)  # the form often leaves only after this answer
            if not self._noise(r) and (not reads or self._names_applicant(self._text(r) or "")):  # a form can also travel in an address (method=get)
                self.writes.append(r)
        except Exception:  # noqa: BLE001 - an unreadable request could be the application
            if self.writes is not None:
                self.writes.append(None)

    def _response(self, answer):
        try:
            self.status[answer.request] = answer.status
        except Exception:  # noqa: BLE001
            pass

    def _failed(self, r):
        if not 200 <= (self.status.get(r) or 0) < 300:  # else the server did say yes, and only the rest of its words was cut off
            self.status[r] = 0
        self.open.pop(r, None)

    def _done(self, r):
        self.open.pop(r, None)

    def _page(self, page) -> None:
        """A form can also be sent over an open socket (Blazor, LiveView): no request shows it, so a sent frame is no proof."""
        def frame(data):
            if self.writes is not None:
                self.sockets += 1
                self.writes.append(data if isinstance(data, str) else None)
        try:
            page.on("websocket", lambda ws: ws.on("framesent", frame))
        except Exception:  # noqa: BLE001 - a browser without this event is judged by its requests
            pass

    def start(self, *urls: str, values=()) -> None:
        """A press of Submit, Next or Apply follows. urls: the application's page (and frame); values: what the form holds."""
        self.sites = {_site(urlsplit(u or "").hostname or "") for u in urls} - {""}
        self.values = {v for v in (str(x).strip().casefold() for x in values) if len(v) >= 6}
        for v in self.values:  # kept from step to step: the last step of a form often holds no name
            digits = re.sub(r"\D", "", v)
            if "@" in v or len(digits) >= 8 and not re.search(r"[a-z]", v):
                self.who.add(v if "@" in v else digits[-10:])
        self.writes, self.checks, self.pages, self.log, self.sockets = [], [], len(self.ctx.pages), [], 0
        self.before = set(self.ctx.pages)

    def _reply(self, r) -> int | None:
        """The HTTP status at the end of this request's redirects; 0 = the line was cut, None = no answer so far."""
        while 300 <= (self.status.get(r) or 0) < 400 and r.redirected_to is not None:
            r = r.redirected_to
        return self.status.get(r)

    def accepted(self) -> bool:
        """A write to the application's own site got a success reply."""
        for r in self.writes or []:
            try:
                if r is not None and not isinstance(r, str) and self._own(r.url) and 200 <= (self._reply(r) or 0) < 300:
                    return True
            except Exception:  # noqa: BLE001
                continue
        return False

    def _blind(self) -> bool:
        """Something can have left this browser unseen: no events, a worker, an engine that reports no requests."""
        return not self.on or not self.seen or self.writes is None or (self.remote and not self.scripted) or self._later()

    def carried(self) -> bool:
        """Did any request since the press leave that can have carried the application, or can one have left unseen?"""
        if self._blind():
            return True
        return any(r is None or isinstance(r, str) or self._reply(r) is None or 200 <= (self._reply(r) or 0) < 400 for r in self.writes)

    def overhear(self, page) -> None:
        """A page that never reads its server's answer leaves it unread in the browser, and for Playwright that request never
        ends. The browser itself can show the part that arrived (_unread)."""
        if self.remote or page in self._heard:
            return
        try:
            cdp = self.ctx.new_cdp_session(page)
            cdp.on("Network.responseReceived", lambda e: self._answers.__setitem__(e["response"]["url"].split("#", 1)[0], (cdp, e["requestId"])))
            cdp.send("Network.enable")
            self._heard.add(page)
        except Exception:  # noqa: BLE001 - another engine, or a stand-in in a test: judged by the events alone
            pass

    def _unread(self) -> None:
        """Take the answers that are complete JSON although their request never ended."""
        for r in [r for r in self.open if 200 <= (self.status.get(r) or 0) < 300 and self._own(r.url)]:
            at = self._answers.get(r.url.split("#", 1)[0])
            try:
                if at and (data := at[0].send("Network.streamResourceContent", {"requestId": at[1]}).get("bufferedData")):
                    self._read[r] = json.loads(base64.b64decode(data))
                    self.open.pop(r, None)
            except Exception:  # noqa: BLE001 - not complete yet, no JSON, or the request has ended meanwhile
                continue

    def reading(self) -> bool:
        """The server said "200" to the application, and the text of its answer is still on the way."""
        self._unread()
        now = time.monotonic()
        return any(r in self.open and now - self.open[r] < 4 * OPEN_REQUEST_S and 200 <= (self.status.get(r) or 0) < 300 and self._own(r.url)
                   for r in self.writes or [] if r is not None and not isinstance(r, str))

    def took_something(self, opens: bool = True) -> bool:
        """The site of the press accepted a write (or has not answered it yet). opens: one whose own address says that it only
        opens, searches, saves or signs in is left out."""
        for r in self.writes or []:
            try:
                if r is None or isinstance(r, str):
                    return True
                if r.method in ("GET", "HEAD", "OPTIONS") or not self._own(r.url):
                    continue
                reply = self._reply(r)
                if (reply is None or 200 <= reply < 300) and not (opens and (_OPENS_RX.search(urlsplit(r.url).path.casefold()) or self._half(r))):
                    return True
            except Exception:  # noqa: BLE001 - what nobody can read may be the application
                return True
        return False

    def _half(self, r) -> bool:
        """The server's own answer calls what it took a draft or one step of several."""
        if r in self.open or r not in self.status:
            return False
        try:
            answer = r.response()
            if answer is None or "json" not in str(answer.headers.get("content-type") or "") or int(answer.headers.get("content-length") or 0) > 65536:
                return False
            return bool(re.search(r"(?<![a-z])(?:draft|(?:next|current)?_?step|incomplete|unfinished|in_?progress|remaining)(?![a-z])", answer.text()[:20000], re.I))
        except Exception:  # noqa: BLE001 - the page moved on
            return False

    def sent_whole(self) -> bool:
        """A write since the press went to an address that sends (its last word says so), names the applicant or holds a file
        nobody can read, and the server took it without calling it a draft or a step."""
        for r in self.writes or []:
            try:
                if r is None or isinstance(r, str) or r in self.ours or not self._own(r.url) or not 200 <= (self._reply(r) or 0) < 300:
                    continue
                path, text = urlsplit(r.url).path.casefold(), self._text(r)
                if not _SENDS_RX.search(path) or _OPENS_RX.search(path) or text is not None and not self._names_applicant(text):
                    continue
                if not self._half(r):
                    return True
            except Exception:  # noqa: BLE001 - the page moved on
                continue
        return False

    def answer(self) -> int | None:
        """What the servers said to the requests that carry the application (they name the applicant, or nobody can read
        them): 0 = nothing speaks against it, None = still waiting, else the error status all of them got."""
        replies = []
        for r in self.writes or []:
            try:
                if r is None or isinstance(r, str):
                    return 0
                text = self._text(r)
                if text is None or self._names_applicant(text):
                    replies.append(self._reply(r))
            except Exception:  # noqa: BLE001
                return 0
        if any(x is not None and x < 400 for x in replies):
            return 0
        return None if None in replies else max(replies, default=0)

    def nothing_sent(self) -> bool:
        """True only when every request of this browser was visible and none of them can have carried the application."""
        # Obscura reports what it implements: without one script request seen before, silence means nothing.
        if not self.on or not self.seen or self.writes is None or (self.remote and not self.scripted) or len(self.ctx.pages) > self.pages:
            return False
        if any(r is None or isinstance(r, str) or self.status.get(r) not in _REFUSED_STATUS for r in self.writes):
            return False
        if any(r not in self.status for r in self.checks):
            return False  # a human check is still being answered: the form may leave right after it
        try:
            return not any(f.evaluate("() => window.__ajsShared === true") for p in self.ctx.pages for f in p.frames)
        except Exception:  # noqa: BLE001 - a frame nobody can ask
            return False

    def silent(self, reads: bool = False, own: bool = False) -> bool:
        """Stricter than nothing_sent(), for a press before which no form was filled: no write except statistics and human
        checks (or the site refused it with 400/422), no request that asks for the application by its own words, nobody
        left who can send later, and every tab the press opened was seen from its first request on.
        reads: opening a page whose address says "apply" is reading it (nobody the site knows did it).
        own: only what went to the site of the press itself counts; another site that it opened has requests of its own."""
        if not self.on or not self.seen or self.writes is None or self.sockets or (self.remote and not self.scripted):
            return False
        try:
            if any(r is None or isinstance(r, str) or self.status.get(r) not in _REFUSED_STATUS and not (own and not self._own(r.url)) for r in self.writes):
                return False
            for r in self.log:
                url = urlsplit(r.url)
                if own and not self._own(r.url):
                    continue
                if (r.method in ("GET", "HEAD") and not _FILE_RX.search(url.path.casefold()) and not self._noise(r)
                        and self.status.get(r) not in _REFUSED_STATUS and not (reads and r.is_navigation_request())
                        and says_apply(r.url)):
                    return False
            seen = {r.url.split("#", 1)[0] for r in self.log}
            for page in self.ctx.pages:
                if page not in self.before and page.url.split("#", 1)[0] not in seen | {"", "about:blank"}:
                    return False
            return not any(f.evaluate(_WORKER_JS) for page in self.ctx.pages for f in page.frames if f.url not in ("", "about:blank"))
        except Exception:  # noqa: BLE001 - what nobody can read proves nothing
            return False

    def asks_to_apply(self, sockets: bool = True, refused: bool = True) -> bool:
        """Any request since the press, page or script, whose address or content asks for an application or its Submit.
        `sockets`: a socket frame, which nobody can read, counts as one too. `refused`: so does one the site answered with 400 or 422."""
        if not self.on or self.writes is None or sockets and self.sockets:
            return True
        for r in self.log:
            try:
                url = urlsplit(r.url)
                if not refused and self.status.get(r) in _REFUSED_STATUS or _FILE_RX.search(url.path.casefold()) or r.is_navigation_request() and r.method == "GET" or self._noise(r) and not self._own(r.url):
                    continue
                text = self._text(r)
                if says_apply(r.url) or r.method not in ("GET", "HEAD", "OPTIONS") and (text is None or re.search(r"submit(?:job)?application|\b(?:apply|submit)\b(?!-)", text)):
                    return True
            except Exception:  # noqa: BLE001
                return True
        return False

    def _is_save_target(self, url: str, text: str | None, *, require_text: bool) -> bool:
        if not self._own(url):
            return False
        path = urlsplit(url).path.casefold()
        last = path.rstrip("/").rsplit("/", 1)[-1]
        if _UNSAFE_SAVE_PATH_RX.search(path) or _UNSAFE_SAVE_SEG_RX.search(last) or _ENDS_RX.search(f"{path} "):
            return False
        if require_text and text is None:
            return False
        if text is not None and (_ENDS_RX.search(text) or _UNSAFE_SAVE_TEXT_RX.search(text)):
            return False
        return bool(_SAVES_RX.search(path))

    def has_open_write(self, max_s: float = 45.0) -> bool:
        """A non-noise write request to the application's own site is still open (bounded by max_s)."""
        now = time.monotonic()
        for r, started in list(self.open.items()):
            try:
                if (now - started < max_s and r is not None and not isinstance(r, str)
                        and r.method not in ("GET", "HEAD", "OPTIONS") and self._own(r.url)):
                    return True
            except Exception:  # noqa: BLE001
                continue
        return False

    def has_open_save(self, max_s: float = 25.0) -> bool:
        """A non-noise draft/save write request to the application's own site is still open (bounded by max_s)."""
        now = time.monotonic()
        for r, started in list(self.open.items()):
            try:
                if (now - started < max_s and r is not None and not isinstance(r, str)
                        and r.method not in ("GET", "HEAD", "OPTIONS")
                        and self._is_save_target(r.url, self._text(r), require_text=False)):
                    return True
            except Exception:  # noqa: BLE001
                continue
        return False

    def only_saved(self) -> bool:
        """Every write since the press only saved the open form: its own path says so (draft, autosave,
        validate) and nothing in it says submit/apply/complete/final; or the site refused it / cut the save connection."""
        if not self.on or self.writes is None or self.sockets or len(self.ctx.pages) > self.pages:
            return False
        for r in self.writes:
            try:
                reply = self._reply(r)
                if reply in _REFUSED_STATUS:
                    continue
                text = self._text(r)
                if not self._is_save_target(r.url, text, require_text=True):
                    return False
                if reply == 0 or (reply is not None and reply >= 400):
                    continue
                if not reply or not 200 <= reply < 300:
                    return False
            except Exception:  # noqa: BLE001
                return False
        return bool(self.writes) and all(r in self.status for r in self.checks) and not self._later()

    def _later(self) -> bool:
        try:
            return any(f.evaluate(_WORKER_JS) for page in self.ctx.pages for f in page.frames if f.url not in ("", "about:blank"))
        except Exception:  # noqa: BLE001
            return True

    def refusal(self) -> str:
        """An accepted reply (200) whose own JSON says that it did not work. It takes back a success, it never proves "not
        sent". The reply is read here and kept nowhere."""
        for r in self.writes or []:
            try:
                if r is None or isinstance(r, str) or r in self.open or not self._own(r.url) or not 200 <= (self._reply(r) or 0) < 300:
                    continue
                text = self._text(r)
                if r in self._read and (text is None or self._names_applicant(text)):
                    if says_no(self._read[r]):
                        return "its server answered that it did not work"
                    continue
                answer = r.response() if text is None or self._names_applicant(text) else None
                if answer is None or "json" not in str(answer.headers.get("content-type") or "") or int(answer.headers.get("content-length") or 0) > 65536:
                    continue
                body = answer.body()
                data = json.loads(body) if len(body) <= 65536 else None
            except Exception:  # noqa: BLE001 - the page moved on, or this is no JSON
                continue
            if says_no(data):
                return "its server answered that it did not work"
        return ""

    def evidence(self) -> list[dict]:
        """What left the browser since the press, without anything private: method, host, path with numbers and long words
        masked, status."""
        out = []
        for r in self.log:
            try:
                url = urlsplit(r.url)
                if r.method in ("GET", "HEAD") and (_FILE_RX.search(url.path.casefold()) or r.resource_type in ("image", "font", "stylesheet", "script", "media")):
                    continue
                path = "/".join("*" if "@" in part or "%" in part or len(part) > 40 else re.sub(r"\d+", "#", part) for part in url.path.split("/"))
                out.append({"method": r.method, "host": url.hostname or "", "path": path[:120], "status": self.status.get(r)})
            except Exception:  # noqa: BLE001
                continue
        return out[:20]

    def sent_later(self, values=()) -> bool:
        """After a proven refusal: may the site have sent the application by itself? A request nobody can read may be it, and
        so may one that names the applicant with one more value of the form, or that says "submit" without any value (the
        server then holds a draft). Saving one field while the form is corrected, or a sign of life, is no application.
        values: what the form holds now."""
        known = self.values | {v for v in (str(x).strip().casefold() for x in values) if v}
        for r in self.writes or []:
            if r is not None and not isinstance(r, str) and (r in self.ours or self.status.get(r) in _REFUSED_STATUS):
                continue
            text = r.casefold() if isinstance(r, str) else None if r is None else self._text(r)
            if (text is None or self._names_applicant(text) and sum(v in text for v in self.values) >= 2
                    or _SUBMITS_RX.search(text) and not any(v in text for v in known)):
                return True
        return False

    def left_alone(self, url: str, who=()) -> str:
        """Did the page send the application while it was being filled? "sent" = a request that names the applicant (who: the
        email, then the first and last name) ends the application by its own words; "maybe" = the site took some other request."""
        self.sites = self.sites or {_site(urlsplit(url or "").hostname or "")} - {""}
        names = [w for w in (str(x or "").strip().casefold() for x in who) if w]
        taken = ""
        for r in self.alone:
            try:
                reply, text = self._reply(r), self._text(r)
                if reply == 0 or (reply or 200) >= 400:
                    continue
                path = f"{urlsplit(r.url).path} ".casefold()
                if not _SAVES_RX.search(path) and (
                        text is None and r not in self.ours and (_ENDS_RX.search(path) or _TAKES_RX.search(path) and self._own(r.url))
                        or text is not None and names and all(w in text for w in names) and _ENDS_RX.search(f"{path} {text}")):
                    return "sent"
                taken = "maybe" if reply is not None and reply < 300 and self._own(r.url) else taken
            except Exception:  # noqa: BLE001 - a request nobody can read is judged by what the page says
                taken = "maybe"
        return taken

    def busy(self) -> bool:
        """The page still waits for an answer it asked for. A connection held open for long (chat, live updates) does not count."""
        now = time.monotonic()
        return any(now - began < OPEN_REQUEST_S for began in list(self.open.values()))

    def close(self) -> None:
        for event, fn in self._hooks:
            try:
                self.ctx.remove_listener(event, fn)
            except Exception:  # noqa: BLE001
                pass


def traffic_of(scope) -> Traffic | None:
    try:
        return getattr(getattr(scope, "page", scope).context, "_ajs_traffic", None)
    except Exception:  # noqa: BLE001
        return None


# What decides whether the form is still changing: its visible controls and what the page calls busy. Never the values.
_FORM_VIEW_JS = r"""() => {
  const out = [], walk = (root, deep) => { for (const e of root.querySelectorAll('*')) {
    if (e.shadowRoot && deep < 5) walk(e.shadowRoot, deep + 1);
    if (!e.matches('input,select,textarea,button,[role=combobox],[role=radio],[role=checkbox],[role=listbox],[contenteditable=true],[aria-busy=true]') || !e.getClientRects().length) continue;
    out.push([e.tagName, e.type || e.getAttribute('role'), e.id, e.name, !!e.disabled, e.getAttribute('aria-required') || !!e.required, e.options ? e.options.length : ''].join('|'));
  } };
  walk(document, 0);
  return out.join('\n');
}"""


def wait_quiet(scope, most_ms: int = 3000) -> None:
    """Until the form stops changing and no answer it asked for is still on its way: a question can appear late.
    A page that is never quiet costs at most most_ms."""
    page, traffic = getattr(scope, "page", scope), traffic_of(scope)
    end, last, calm = time.monotonic() + most_ms / 1000, None, 0
    while True:
        try:
            now = scope.evaluate(_FORM_VIEW_JS)
        except Exception:  # noqa: BLE001 - the page is re-rendering
            now = None
        calm = calm + 1 if now is not None and now == last and not (traffic and traffic.busy()) else 0
        if calm >= 2 or time.monotonic() >= end:
            return
        last = now
        page.wait_for_timeout(100)


NONE_LEFT = "no request with the application was seen leaving the browser"  # it may still come: watched until the wait is over


class Submission:
    """One press of Submit (or Next): the form as it was right before, compared with what the page shows afterwards."""

    def __init__(self, page, scope, traffic: Traffic, button: dict | None = None):
        self.page, self.scope, self.traffic, self.button = page, scope, traffic, button or {}
        self.before = {key(d): d for d in look(scope)}
        self.url = page.url.split("#", 1)[0]
        self.token = f"{id(self)}"
        if traffic.on:
            traffic.overhear(page)
        try:
            scope.evaluate("""([t, ids]) => { window.__ajsPressed = t;
              window.__ajsDialogs = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]')]
                .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
              window.__ajsPressedEls = ids.map(i => [i, document.querySelector('[data-ajs="' + i + '"]')]); }""", [self.token, [d["i"] for d in self.before.values() if d.get("i")]])
        except Exception:  # noqa: BLE001
            self.token = ""
        traffic.start(page.url, getattr(scope, "url", ""), values=[d.get("value") for d in self.before.values() if d.get("kind") in ("text", "textarea")])

    def form_gone(self) -> bool:
        """Nothing of the pressed form is on the page any more: no field it had and, for a page without fields, no Submit."""
        import career_apply_browser as cb
        try:
            for sc in cb._scopes(self.page):
                if self.before and {key(d) for d in cb._collect(sc)} & set(self.before):
                    return False
                if not self.before and cb._nav_controls(cb._buttons(sc))[1]:
                    return False
            return bool(cb._body_text(self.page).strip())
        except Exception:  # noqa: BLE001 - an unreadable page proves nothing
            return False

    def _button_gone(self) -> bool:
        """For a page without fields (a review page): the pressed button is not there any more, nor another with its words."""
        import career_apply_browser as cb
        words = [cb._labels(self.button)] if self.button else []
        return bool(words) and not any(cb._labels(b) in words for sc in cb._scopes(self.page) for b in cb._buttons(sc))

    def contradicted(self) -> str:
        """Why the page's own "application submitted" cannot be believed ("" = nothing speaks against it, "wait" = the
        server has not answered yet)."""
        if not self.traffic.on:
            return ""
        reply = self.traffic.answer()
        if reply:
            return f"its server refused the request with the application (HTTP {reply})"
        if reply is None or self.traffic.reading():  # first: an answer that is still being read says nothing yet
            return "wait"
        if reply == 0 and (no := self.traffic.refusal()):
            return no
        if self.traffic.nothing_sent() and not self.maybe_sent():
            return "the form is still open and no request with the application left the browser"
        return "" if self.traffic.carried() else NONE_LEFT

    def maybe_sent(self) -> bool:
        """Something speaks for a sent application: a request the server did not refuse, a new tab, or the form is gone."""
        try:
            if (self.traffic.writes and not self.traffic.nothing_sent()) or len(self.traffic.ctx.pages) > self.traffic.pages:
                return True
            if self.page.url.split("#", 1)[0] != self.url or self.token and self.scope.evaluate("() => window.__ajsPressed || ''") != self.token:
                return True
            # A dialog that opened over the form hides it from every reader; the fields themselves are still there.
            if not self.before and (self.form_gone() or self._button_gone()):
                return True
            there = set(self.scope.evaluate("() => (window.__ajsPressedEls || []).filter(x => x[1] && x[1].isConnected && x[1].getClientRects().length).map(x => x[0])"))
            now = {key(d) for d in look(self.scope)} | {k for k, d in self.before.items() if d.get("i") in there}
            return any(old["held"] is True and k not in now for k, old in self.before.items())
        except Exception:  # noqa: BLE001 - an unreadable page proves nothing
            return True

    def untouched(self) -> bool:
        """Everything that was filled is still in the form. An emptied or rebuilt form also follows an accepted application."""
        now = {key(d): d for d in look(self.scope)}
        return bool(self.before) and all(k in now and value(now[k]) == value(old) for k, old in self.before.items() if old["held"] is True and old.get("kind") != "file")

    def says_missing(self, new_text: str) -> str:
        """The page's own new line that a required answer is missing, "" unless it is certain that nothing was sent. For a
        refusal that names no control the reader knows: the same proof as refused(), without the field."""
        line = next((" ".join(x.split())[:200] for x in new_text.splitlines() if len(x) <= 300 and MISSING_RX.search(x)), "")
        try:
            same = (self.token and self.page.url.split("#", 1)[0] == self.url and self.scope.evaluate("() => window.__ajsPressed || ''") == self.token)
        except Exception:  # noqa: BLE001
            return ""
        return line if line and same and self.traffic.nothing_sent() and not self.maybe_sent() and self.untouched() else ""

    def new_message(self, lines) -> str:
        """What the page shows since the press, whatever its language or wording, "" unless it is certain that nothing was
        sent: the same document, every filled answer still in the form and no request that can have carried it or that speaks
        of a submit itself (an address like "/collect" alone does not make it statistics).
        A page that is still at work, or that says its own sending broke, proves nothing."""
        lines = [t for t in (" ".join(str(x).split()) for x in lines) if re.search(r"[^\W\d_]{2}", t)]
        try:
            same = (self.token and self.page.url.split("#", 1)[0] == self.url and self.scope.evaluate("() => window.__ajsPressed || ''") == self.token)
        except Exception:  # noqa: BLE001
            return ""
        if not lines or not same or not self.traffic.silent() or self.traffic.asks_to_apply(refused=False) or self.maybe_sent() or not self.untouched() or any(_WAIT_RX.search(x) or _BROKE_RX.search(x) for x in lines):
            return ""
        return " ".join(dict.fromkeys(lines))[:240].strip()

    def refused(self, new_text: str = "") -> list[dict]:
        """The fields the page rejected, or [] unless it is certain that nothing was sent: the same document, everything
        that was filled still there, no request that can have carried the form (or the server answered it 400/422), and
        a field that is empty or marked wrong with the page's own new message on it, or a new required field."""
        try:
            if (not self.token or self.page.url.split("#", 1)[0] != self.url
                    or self.scope.evaluate("() => window.__ajsPressed || ''") != self.token or not self.traffic.nothing_sent()):
                return []
        except Exception:  # noqa: BLE001
            return []
        now = {key(d): d for d in look(self.scope)}
        for k, old in self.before.items():
            if old["held"] is True and old.get("kind") != "file" and (k not in now or value(now[k]) != value(old)):
                return []  # the form was emptied or rebuilt: that also happens after an accepted application
        lines = [ln.casefold() for ln in new_text.splitlines() if ln.strip()]
        out = []
        for k, d in now.items():
            old = self.before.get(k)
            if old is None:  # a question that only this press brought up
                if d["held"] is False and name(d) and (d.get("required") or d["invalid"] or d["said"]):
                    out.append(d)
                continue
            # "We could not submit your application" beside a filled box is the site's word about the form, not about the box.
            told = [s for s in d["said"] if s not in old["said"] and (site_refusal([s])[0] in ("", "file") or MISSING_RX.search(s))]
            label = re.sub(r"[\s*:\u2731]+$", "", name(d).split(" | ")[0]).casefold()
            empty = d["held"] is False
            listed = empty and len(label) >= 4 and any(label in ln and len(ln) <= len(label) + 80 for ln in lines) and _ERROR_RX.search(new_text)
            if told or (d["invalid"] and (empty or not old["invalid"])) or (d["native"] and empty) or listed:
                out.append(d)
        return out


# What a site says when it did not take an application. By meaning: the application (or sending it) together with a no, or a
# reason of the site's own. A condition, a question or a piece of advice is none.
_APPLYING = r"(?:application|submission|resume|cv|apply|applying|submit|submitting|request|bewerbung|candidature|solicitud|candidatura|sollicitatie)"
_CANNOT = r"(?:could ?n[o'\u2019]?t|cannot|can ?n[o'\u2019]t|unable to|not able to|failed to|failure to|did ?n[o'\u2019]t|was ?n[o'\u2019]t|were ?n[o'\u2019]t|has ?n[o'\u2019]t been|has not been|konnte(?:n)? (?:leider )?nicht|n['\u2019]a pas pu|no se pudo|no pudimos|n[\u00e3a]o foi poss[i\u00ed]vel|non [\u00e8e] stato possibile|kon(?:den)? niet)"
_REFUSALS = [(kind, re.compile(rx, re.I)) for kind, rx in (
    ("closed", r"\b(?:job|position|role|vacancy|posting|opening|requisition)s?\b[^.\n]{0,40}\b(?:(?:has|have|was|is|may have|might have)(?: just| now| already| been)*) (?:closed|expired|filled|removed|withdrawn)\b|\b(?:this|the) (?:job|position|role|vacancy|posting|opening|requisition) (?:just |already |now )?(?:closed|expired)\b|\bapplications (?:are|have)(?: now| already)? (?:been )?closed\b|\b(?:job|position|role|vacancy|posting|opening|requisition|opportunity|offer)s?\b[^.\n]{0,60}\bno longer (?:available|open|active)\b|\bno longer (?:accepting|taking)\b|\bnot (?:currently )?accepting applications\b"),
    ("already_applied", r"\b(?:you(?:['\u2019]ve| have)? already (?:applied|submitted)|already applied (?:to|for))\b"),
    ("limit", r"\b(?:reached|exceeded)\b[^.\n]{0,40}\b(?:maximum|limit|number)\b|\b(?:maximum|limit) (?:number )?of applications\b[^.\n]{0,30}\b(?:reached|exceeded)\b|\btoo many (?:requests|applications|attempts)\b"),
    ("not_eligible", r"\b(?:you(?:['\u2019]re| are)?|your profile is) (?:not eligible|ineligible|not (?:allowed|permitted|able)) (?:to|for)\b"),
    ("session_ended", r"\b(?:your |the )?(?:session|log-?in) (?:has |is |was )?(?:expired|timed out|ended)\b"),
    ("file", r"\b(?:file|attachment|document|resume|cv)\b[^.\n]{0,30}\b(?:(?:is|was) (?:too (?:large|big)|not supported|corrupt\w*|invalid)|exceeds|could not be (?:read|uploaded|processed))\b"),
    ("human_check", r"\b(?:flagged|detected|identified|blocked|looks?|marked)\b[^.\n]{0,30}\b(?:spam|bot|robot|automated|suspicious)\b|\b(?:captcha|human) (?:verification |check )?(?:failed|was not (?:solved|passed))\b"),
    ("not_accepted", rf"\b{_CANNOT}\b[^.\n]{{0,40}}\b(?:{_APPLYING}|process(?:ed|ing)?|complete your)\b|\b{_APPLYING}\b[^.\n]{{0,50}}\b{_CANNOT}\b(?:[^.\n]{{0,30}}\b(?:be |been )?(?:submit\w*|sent|process\w*|accept\w*|complet\w*|receiv\w*|sav\w*|verschickt|gesendet|\u00fcbermittelt|envoy\w+|enviad\w+|enviar|inviat\w+|verzonden))\b"
                     rf"|\b{_APPLYING}\b (?:was |has been |is )?(?:not (?:submitted|sent|accepted|received|processed)|failed|unsuccessful|rejected|declined)\b"))]
_NO_STATEMENT_RX = re.compile(r"\?|\b(?:if|when|once|unless|until|before|in case|whether|make sure|ensure|should|wenn|falls|si|cuando|quando|se|als)\b[^.!]*$|^\W*(?:please )?(?:make sure|ensure|note)\b", re.I)


def site_refusal(lines) -> tuple[str, str]:
    """(kind, sentence): what the site itself says about an application it did not take, in its own words. ("", "") = none."""
    for line in lines:
        for sentence in re.split(r"(?<=[.!?])\s+|\n", " ".join(str(line).split())):
            if not 6 <= len(sentence) <= 300:
                continue
            for kind, rx in _REFUSALS:
                m = rx.search(sentence)
                if m and not _NO_STATEMENT_RX.search(sentence[:m.start()] + (" ?" if "?" in sentence else "")):
                    whole = " ".join(str(line).split())
                    return kind, whole if len(whole) <= 200 else sentence
    return "", ""


# The page says that an answer is missing. "Required" alone also stands in ordinary text, so it needs a field or a question.
MISSING_RX = re.compile(r"\b(?:required|mandatory|missing)\b[^.\n]{0,40}\b(?:fields?|questions?|answers?|information|items?)\b|\b(?:fields?|questions?|answers?|this|items?)\b[^.\n]{0,40}\b(?:(?:is|are) (?:required|mandatory|missing|empty|blank)|required)\b|"
                        r"\S.{0,120}\b(?:is|are) (?:required|mandatory|missing)\b|\b(?:required|mandatory|missing) *: *\S|\b(?:can(?:not|'t|\u2019t)|must not) be (?:blank|empty|left blank)\b|"
                        r"\bplease (?:enter|select|choose|provide|answer|fill|complete|check|correct|pick|specify)\b|"
                        r"\b(?:pflichtfeld|bitte (?:ausf\u00fcllen|w\u00e4hlen|angeben)|champs? obligatoires?|(?:campos?|campo) (?:obligatorios?|obrigat[o\u00f3]rios?|obbligatori?o?)|verplichte? veld)", re.I)
# The page is still at work, so it may send later: no word about a refusal.
_WAIT_RX = re.compile(r"\b(?:submitting|sending|processing|uploading|loading|saving|please wait|one moment|in progress|working on|bitte warten|wird (?:gesendet|\u00fcbermittelt|verarbeitet)|veuillez patienter|"
                      r"envoi en cours|un momento|espere|aguarde|enviando|attendere|invio in corso|een ogenblik|even geduld)\b|(?:\.\.\.|\u2026)\s*$", re.I)
_BROKE_RX = re.compile(r"\b(?:try again|went wrong|errors? (?:has |have )?occurred|failed|timed? ?out|erneut versuchen|fehlgeschlagen|schiefgegangen|fehler (?:ist )?aufgetreten|r[e\u00e9]essayer|"
                       r"erreur (?:est survenue|s['\u2019]est produite)|(?:se produjo|ha ocurrido) un error|ocorreu um erro|si \u00e8 verificato un errore|opnieuw proberen|er ging iets mis)\b", re.I)
_ERROR_RX = re.compile(r"\b(?:required|invalid|missing|correct|error|must|please)\b", re.I)


class Refusals:
    """Refused presses of one application: what to correct, how often, and what may be pressed again."""

    def __init__(self):
        self.count, self.values = 0, {}

    def add(self, fields: list[dict]) -> None:
        self.count += 1
        self.values = {key(d): value(d) for d in fields}

    def unchanged(self, scope) -> list[dict]:
        """The refused fields that still hold what the site refused. Until this is [] nothing is pressed again."""
        if not self.values:
            return []
        now = look(scope)
        return [d for d in now if key(d) in self.values and value(d) == self.values[key(d)]]

    def live(self, errors: list[str]) -> list[str]:
        """Drop messages of refused fields that hold another value now: many sites clear them only at the next press."""
        labels = [re.sub(r"[\s*:\u2731]+$", "", k[3].split(" | ")[0]) for k in self.values]
        return [e for e in errors if not any(x and e.casefold().startswith(x) for x in labels)]
