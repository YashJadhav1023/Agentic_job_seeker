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

import re

SKIP_ATTR = "data-ajs-skip"          # ats.kit: an adapter handled this control
REQUIRED_ATTR = "data-ajs-required"  # the site refused a Submit because of this control: required, marked or not
MAX_REFUSALS = 2   # corrected and submitted again at most this often, each time only after a proven refusal
MAX_REPLANS = 3    # how often one step is planned again because a required control is still empty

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

_LOOK_JS = "(ids) => {" + HELD_JS + r"""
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
    out[id] = {held: held(e), invalid: e.getAttribute('aria-invalid') === 'true' || !!(group && group.getAttribute('aria-invalid') === 'true'),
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


def look(scope) -> list[dict]:
    """Every control of the form with d["held"] (True / False / None = unknown), d["invalid"], d["native"], d["said"]."""
    import career_apply_browser as cb
    try:
        scope.evaluate(_SHOW_JS, [SKIP_ATTR, False])
        try:
            descs = cb._collect(scope)
        finally:
            scope.evaluate(_SHOW_JS, [SKIP_ATTR, True])
        seen = scope.evaluate(_LOOK_JS, [d["i"] for d in descs if d.get("i")])
    except Exception as e:  # noqa: BLE001
        _skip(e)
        return []
    ticked = {d["group"] for d in descs if d.get("kind") == "checkbox" and d.get("group") and d.get("checked")}
    for d in descs:
        got = seen.get(d.get("i") or "") or {}
        state = got.get("held")
        if d.get("kind") in ("radio", "checkbox"):
            state = bool(d.get("checked") or d.get("group") in ticked or state is True)
        elif d.get("chooser"):
            state = bool(d.get("uploaded") or d.get("resume_done"))
        elif d.get("kind") == "file":
            state = bool(state or d.get("uploaded") or d.get("resume_done"))
        elif state is None and str(d.get("value") or "").strip():
            state = True
        d.update(held=state, invalid=bool(got.get("invalid")), native=bool(got.get("native")), said=got.get("said") or [])
    return descs


def gaps(scope, *, files: bool = True, uploads: dict | None = None) -> list[dict]:
    """The visible required controls that hold no value now. A control whose state the page does not show is no gap.
    uploads: career_apply_upload.FormState.uploads; a slot that took its file may show nothing afterwards."""
    from career_apply_upload import _slot
    out, groups = [], set()
    for d in look(scope):
        if not d.get("required") or d["held"] is not False or not name(d):
            continue
        if d.get("kind") == "file" and (not files or (uploads or {}).get(_slot(d), {}).get("ok")):
            continue
        if d.get("kind") == "checkbox" and d.get("group"):
            if d["group"] in groups:
                continue
            groups.add(d["group"])
        out.append(d)
    return out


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


class Traffic:
    """The requests of this browser context, from before the form is opened."""

    def __init__(self, ctx):
        self.ctx, self.seen, self.scripted, self.writes, self.pages = ctx, 0, False, None, 0
        self.remote = getattr(getattr(ctx, "browser", None), "via_obscura", False) is True
        try:
            ctx.on("request", self._request)
            ctx.on("page", self._page)
            for page in ctx.pages:
                self._page(page)
            self.on = True
        except Exception:  # noqa: BLE001 - a context without events proves nothing
            self.on = False

    def _request(self, r):
        try:
            self.seen += 1
            self.scripted = self.scripted or r.resource_type in ("xhr", "fetch")
            if self.writes is None or r.method in ("GET", "HEAD", "OPTIONS"):
                return
            from career_apply_upload import _TELEMETRY_RX
            if not _TELEMETRY_RX.search(r.url) and not _CHECK_RX.search(r.url):
                self.writes.append(r)
        except Exception:  # noqa: BLE001 - an unreadable request could be the application
            if self.writes is not None:
                self.writes.append(None)

    def _page(self, page) -> None:
        """A form can also be sent over an open socket (Blazor, LiveView): no request shows it, so a sent frame is no proof."""
        def frame(_data):
            if self.writes is not None:
                self.writes.append(None)
        try:
            page.on("websocket", lambda ws: ws.on("framesent", frame))
        except Exception:  # noqa: BLE001 - a browser without this event is judged by its requests
            pass

    def start(self) -> None:
        self.writes, self.pages = [], len(self.ctx.pages)

    def nothing_sent(self) -> bool:
        """True only when every request of this browser was visible and none of them can have carried the application."""
        # Obscura reports what it implements: without one script request seen before, silence means nothing.
        if not self.on or not self.seen or self.writes is None or (self.remote and not self.scripted) or len(self.ctx.pages) > self.pages:
            return False
        for r in self.writes:
            try:
                answer = r.response() if r is not None and r.failure is None else None
                if answer is None or answer.status not in _REFUSED_STATUS:
                    return False
            except Exception:  # noqa: BLE001
                return False
        return True

    def close(self) -> None:
        try:
            self.ctx.remove_listener("request", self._request)
            self.ctx.remove_listener("page", self._page)
        except Exception:  # noqa: BLE001
            pass


class Submission:
    """One press of Submit (or Next): the form as it was right before, compared with what the page shows afterwards."""

    def __init__(self, page, scope, traffic: Traffic):
        self.page, self.scope, self.traffic = page, scope, traffic
        self.before = {key(d): d for d in look(scope)}
        self.url = page.url.split("#", 1)[0]
        self.token = f"{id(self)}"
        try:
            scope.evaluate("t => { window.__ajsPressed = t; }", self.token)
        except Exception:  # noqa: BLE001
            self.token = ""
        traffic.start()

    def maybe_sent(self) -> bool:
        """Something speaks for a sent application: a request the server did not refuse, a new tab, or the form is gone."""
        try:
            if (self.traffic.writes and not self.traffic.nothing_sent()) or len(self.traffic.ctx.pages) > self.traffic.pages:
                return True
            if self.page.url.split("#", 1)[0] != self.url or self.token and self.scope.evaluate("() => window.__ajsPressed || ''") != self.token:
                return True
            now = {key(d) for d in look(self.scope)}
            return any(old["held"] is True and k not in now for k, old in self.before.items())
        except Exception:  # noqa: BLE001 - an unreadable page proves nothing
            return True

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
            told = [s for s in d["said"] if s not in old["said"]]
            label = re.sub(r"[\s*:\u2731]+$", "", name(d).split(" | ")[0]).casefold()
            empty = d["held"] is False
            listed = empty and len(label) >= 4 and any(label in ln and len(ln) <= len(label) + 80 for ln in lines) and _ERROR_RX.search(new_text)
            if told or (d["invalid"] and (empty or not old["invalid"])) or (d["native"] and empty) or listed:
                out.append(d)
        return out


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
