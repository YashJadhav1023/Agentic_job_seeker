"""File uploads of the career form filler, and the readback that keeps verified answers in the form.

attach(): put one file into one slot (its own input, the file chooser its button opens, or its drop zone), wait until the
site has finished with it, and prove that the slot took it. A failure carries the exact reason.
FormState / recheck(): sites clear or overwrite fields after they parse a resume. What was filled and verified is read
again before the bot moves on and filled again when it is gone, a bounded number of times."""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path

EVAL_MS = 2000
SHOW_MS = 5000       # how long an idle page may take to show the file
FALLBACK_MS = 2500   # the same for the chooser and drop-zone attempts
UPLOAD_LIMIT_MS = 45000  # how long the file itself may still be on its way; Submit before that sends the form without it
OTHER_WORK_MS = 8000  # longest wait for ordinary requests that follow an upload (the resume parser)
QUIET_AFTER_UPLOAD_S = 3.0  # Submit is pressed no sooner after an upload: a parser may still rewrite the fields
MAX_REFILLS = 2      # rounds per step
MAX_UPLOADS = 2      # verified uploads into one slot per step
PARSER_SLOT_RX = re.compile(r"auto-?\s?fill|\bpars|\bimport|pre-?fill|quick apply|easy ?resume", re.I)

MIME = {".pdf": "application/pdf", ".doc": "application/msword", ".rtf": "application/rtf", ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
_SIZE = r"(\d+(?:[.,]\d+)?)\s*(kb|mb)\b"
_SIZE_RX = re.compile(r"(?:max(?:imum)?|up to|less than|under|below|(?:larger|bigger|more) than|exceed|limit)[^\d\n]{0,30}" + _SIZE
                      + r"|" + _SIZE + r"\s*(?:max|limit|or (?:less|smaller))", re.I)
_TELEMETRY_RX = re.compile(r"datadog|sentry|segment\.|hotjar|fullstory|clarity\.ms|newrelic|nr-data|logrocket|google-analytics|googletagmanager|doubleclick|"
                           r"facebook|bing\.|mixpanel|amplitude|/(?:collect|beacon|telemetry|analytics|rum|metrics)\b", re.I)


def type_problem(accept: str, suffix: str) -> str:
    """Why this file type is outside the input's own accept list ("" = allowed, or the list is not understood)."""
    tokens = [t.strip().lower() for t in (accept or "").split(",") if t.strip()]
    suffix = suffix.lower()
    if not tokens or suffix not in MIME or not all(re.fullmatch(r"\.\w+|[\w-]+/[\w.+*-]+", t) for t in tokens):
        return ""
    if any(suffix[1:] in t or t in (MIME[suffix], MIME[suffix].split("/")[0] + "/*", "*/*") for t in tokens):
        return ""
    return f"the form accepts only {', '.join(tokens)[:120]} files and the saved file is {suffix}"


def size_limit(text: str) -> float | None:
    m = _SIZE_RX.search(text or "")
    if not m:
        return None
    number, unit = (m[1], m[2]) if m[1] else (m[3], m[4])
    return float(number.replace(",", ".")) * (1024 if unit.lower() == "kb" else 1048576)


def file_problem(path: str, accept: str = "", text: str = "") -> str:
    p = Path(str(path))
    if not p.is_file():
        return "the saved file is missing on the server"
    size = p.stat().st_size
    if not size:
        return "the saved file is empty"
    limit = size_limit(text)
    if limit and size > limit:
        shown = f"{limit / 1048576:g} MB" if limit >= 1048576 else f"{limit / 1024:g} KB"
        return f"the saved file is {size / 1024:.0f} KB and the form allows at most {shown}"
    return type_problem(accept, p.suffix)


# ---------------------------------------------------------------- page-side scripts
# Tag the slot of an upload button or drop zone (it has no file input of its own).
_MARK_CONTROL_JS = """e => {
  document.querySelectorAll('[data-ajs-upbox],[data-ajs-ctrlbox]').forEach(x => { x.removeAttribute('data-ajs-upbox'); x.removeAttribute('data-ajs-ctrlbox'); });
  const shown = x => x.type !== 'hidden' && x.getClientRects().length > 0;
  let box = e;
  for (let w = e.parentElement, i = 0; i < 5 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
    if ([...w.querySelectorAll('input,select,textarea')].some(shown)) break;
    box = w;
  }
  box.setAttribute('data-ajs-upbox', '1'); box.setAttribute('data-ajs-ctrlbox', '1');
}"""

# What the page shows about this file: the slot's text, how often the page shows the file name, and problem lines.
_STATE_JS = r"""name => {
  const seen = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const squeeze = s => (s || '').toLowerCase().replace(/[\s_-]+/g, '');
  const box = document.querySelector('[data-ajs-upbox]'), slot = document.querySelector('[data-ajs-ctrlbox]') || box;
  const bad = /fail|error|too (?:large|big)|exceed|not (?:supported|allowed|accepted|permitted)|unsupported|invalid|corrupt|could ?n.?t|could not|unable|try again|went wrong|fehl|ungültig|zu groß|échou|erreur|trop volumineux|no se pudo|demasiado grande/i;
  const file = /file|resume|résumé|\bcv\b|upload|attachment|document|datei|lebenslauf|fichier|archivo/i;
  const parser = /pars|auto-?(?:read|fill)|pre-?fill|extract|read your|pull (?:any )?(?:data|information)/i;  // attached, only not read
  const lines = (e, strict) => (e?.innerText || '').split('\n').map(t => t.replace(/\s+/g, ' ').trim())
    .filter(t => t && t.length <= 240 && bad.test(t) && !parser.test(t) && (!strict || file.test(t)));
  const alerts = [...document.querySelectorAll('[role=alert],[aria-live],[class*=error i],[class*=toast i],[class*=invalid i]')]
    .filter(e => seen(e) && !e.querySelector('input,select,textarea'));
  // "Asha_Rao_Seni...2026.pdf": a long name is often shown cut. The start and the end must both be this file's
  // (a start alone only when it is long: "Uploading resume..." is no file name).
  const cut = t => { const m = /^(.*?)(?:\u2026|\.{3})\s*(\S*)/.exec(t.toLowerCase());
    if (!m) return false;
    let head = Math.min(m[1].length, name.length - 1);
    while (head > 0 && !m[1].endsWith(name.slice(0, head))) head--;
    let tail = Math.min(m[2].length, name.length - 1);
    while (tail > 0 && !name.endsWith(m[2].slice(0, tail))) tail--;
    return head >= 4 && tail >= 3 || head >= 10 && !m[2]; };
  const slotLines = (slot?.innerText || '').split('\n').map(t => t.replace(/\s+/g, ' ').trim()).filter(t => t && t.length <= 160);
  const did = /\bupload(?:ed)? (?:is )?(?:complete[d]?|success\w*)|\bsuccessfully (?:uploaded|attached|added)|\b(?:file|resume|résumé|cv|document) (?:has been |was |is )?(?:uploaded|attached|added|selected|received)\b|\b(?:1|one) (?:file|document) (?:uploaded|attached|added|selected)\b/i;
  const notYet = /\b(?:no|not|once|after|when|will|must|should|until|if|please|can|be|max(?:imum)?|only)\b|n't\b|\?/i;
  return {box: !!box, text: (slot?.innerText || '').slice(0, 1500), done: slotLines.filter(t => did.test(t) && !notYet.test(t) && !bad.test(t)),
          count: name ? squeeze(document.body?.innerText).split(squeeze(name)).length - 1 + slotLines.filter(cut).length : 0,
          problems: [...new Set([...lines(slot, false), ...lines(box, true), ...alerts.flatMap(e => lines(e, true))])].slice(0, 20)};
}"""

_FIELDS_JS = """() => [...document.querySelectorAll('input,select,textarea')].filter(e => e.type !== 'hidden')
  .map(e => [e.id, e.name, e.type === 'file' ? e.files.length : e.value, e.checked].join('\\u0001')).join('\\u0002')
  + (document.querySelector('[data-ajs-ctrlbox]')?.innerText || '')"""

_LABEL_SHOWS_JS = r"""(e, name) => [...(e.labels || [])].some(l => { const t = (l.innerText || '').toLowerCase();
  return t.includes(name) && /\b(?:replace|remove|delete|change)\b|[×✕]/.test(t); })"""

# The slot's own upload button (never a cloud picker, a manual box or a button that submits the form).
_TAG_BUTTON_JS = r"""() => {
  document.querySelectorAll('[data-ajs-upbtn]').forEach(e => e.removeAttribute('data-ajs-upbtn'));
  document.querySelectorAll('input[type=file]').forEach(e => e.setAttribute('data-ajs-oldfile', '1'));
  const box = document.querySelector('[data-ajs-upbox]');
  if (!box) return false;
  const b = [box, ...box.querySelectorAll('button,[role=button],a,label')].find(e => {
    if (!e.matches('button,[role=button],a,label') || !e.getClientRects().length || e.disabled || e.getAttribute('aria-disabled') === 'true') return false;
    if (e.tagName === 'BUTTON' && e.type === 'submit' && e.form || e.tagName === 'LABEL' && e.control
        || e.tagName === 'A' && !/^(?:#|javascript:|$)/i.test(e.getAttribute('href') || '')) return false;
    const t = (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    return t.length < 80 && /\b(?:upload|attach|browse|choose|select|add|hochladen|auswählen|parcourir|adjuntar)\b/i.test(t)
      && !/dropbox|google|drive|onedrive|linkedin|indeed|manual|paste|type|remove|delete|another|more|experience|education|skill|next|submit|apply/i.test(t);
  });
  if (b) b.setAttribute('data-ajs-upbtn', '1');
  return !!b;
}"""

_TAG_DEVICE_JS = r"""() => {
  const rx = /^(?:(?:upload|choose|select|browse|add|import) )?(?:a file )?(?:from )?(?:(?:my|this|your|local) )?(?:device|computer|local files?|files?)$/i;
  const b = [...document.querySelectorAll('[role=menuitem],[role=option],[role=menu] button,[role=menu] a,[class*=menu i] button,[class*=menu i] li,[class*=dropdown i] button,[class*=dropdown i] li')]
    .find(e => e.getClientRects().length && rx.test((e.innerText || '').replace(/\s+/g, ' ').trim()));
  document.querySelectorAll('[data-ajs-upitem]').forEach(e => e.removeAttribute('data-ajs-upitem'));
  if (b) b.setAttribute('data-ajs-upitem', '1');
  return !!b;
}"""

_DROP_JS = r"""([b64, name, type]) => {
  const box = document.querySelector('[data-ajs-upbox]');
  if (!box) return false;
  const all = [box, ...box.querySelectorAll('*')].filter(e => e.getClientRects().length);
  const zone = all.find(e => /drop-?_?zone|file-?drop|drag-?drop|drop-?area/i.test(typeof e.className === 'string' ? e.className : ''))
    || all.filter(e => /\bdrag\b|\bdrop\b/i.test(e.innerText || '')).pop();
  if (!zone) return false;
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0)), dt = new DataTransfer();
  dt.items.add(new File([bytes], name, {type}));
  for (const kind of ['dragenter', 'dragover', 'drop']) zone.dispatchEvent(new DragEvent(kind, {bubbles: true, cancelable: true, dataTransfer: dt}));
  return true;
}"""


class _Traffic:
    """Requests in flight since the upload began: the file itself, and what the page asks for after it."""

    def __init__(self, page):
        self.page, self.files, self.other, self.ok, self.status, self.failed = page, [], [], False, 0, ""
        self._hooks = [("request", self._start), ("response", self._answer), ("requestfinished", self._end), ("requestfailed", self._fail)]
        for event, fn in self._hooks:
            try:
                page.on(event, fn)
            except Exception:  # noqa: BLE001 - without traffic the page itself is still watched
                pass

    def close(self):
        for event, fn in self._hooks:
            try:
                self.page.remove_listener(event, fn)
            except Exception:  # noqa: BLE001
                pass

    def _start(self, r):
        try:
            if r.resource_type not in ("xhr", "fetch") or _TELEMETRY_RX.search(r.url):
                return
            key = (r.method, r.url)
            kind = (r.headers.get("content-type") or "").lower()
            body = 0
            if r.method != "GET" and "json" in kind:
                body = len(r.post_data or "")
            upload = r.method != "GET" and (re.match(r"multipart/form-data|application/(?:x-)?(?:pdf|rtf|msword|vnd|(?:offset\+)?octet-stream)", kind) or body > 20000)
            (self.files if upload else self.other).append(key)
        except Exception:  # noqa: BLE001 - an unreadable request is not waited for
            pass

    def _answer(self, response):
        try:
            if (response.request.method, response.url) in self.files:
                self.status = response.status
                self.ok = self.ok or response.status < 400
        except Exception:  # noqa: BLE001
            pass

    def _fail(self, r):
        try:
            if (r.method, r.url) in self.files:
                self.failed = re.sub(r"[^\w:. -]", "", str(r.failure or ""))[:60] or "connection lost"
        except Exception:  # noqa: BLE001
            pass
        self._end(r)

    def _end(self, r):
        for bucket in (self.files, self.other):
            if (r.method, r.url) in bucket:
                bucket.remove((r.method, r.url))
                return


def _state(scope, name: str) -> dict:
    try:
        return scope.evaluate(_STATE_JS, name) or {}
    except Exception:  # noqa: BLE001 - the page is navigating or re-rendering
        return {}


def _fields(scope) -> str:
    try:
        return scope.evaluate(_FIELDS_JS)
    except Exception:  # noqa: BLE001
        return ""


def _settle(page, scope, traffic=None, most_ms: int | None = None) -> None:
    """Until the upload, the requests after it and the form fields are quiet (bounded; a stuck status never blocks)."""
    import career_apply_browser as cb
    start, last, quiet = time.monotonic(), None, 0
    most = (cb.RESUME_SETTLE_MS if most_ms is None else most_ms) / 1000
    while ((spent := time.monotonic() - start) < most or most_ms is None and traffic and traffic.files and spent < UPLOAD_LIMIT_MS / 1000) and not (cb.ROOT / "data" / "STOP").exists():
        now = _fields(scope)
        working = bool(traffic and (traffic.files or traffic.other and spent < OTHER_WORK_MS / 1000)) or bool(cb._upload_busy(scope))
        quiet = 0 if working or now != last else quiet + 1
        if quiet >= 2:
            return
        last = now
        page.wait_for_timeout(200)


def _use_chooser(page, scope, button, path) -> bool:
    """Press the upload button and answer the file chooser it opens: at once, from its "My device" entry, or through the
    file input it adds to the page."""
    def ask(control, ms):
        try:
            with page.expect_file_chooser(timeout=ms) as chooser:
                control.click(timeout=min(ms, 3000))
            chooser.value.set_files(path, timeout=8000)
            return True
        except Exception:  # noqa: BLE001 - this control opens no chooser
            return False
    if ask(button, 2500):
        return True
    try:
        if scope.evaluate(_TAG_DEVICE_JS) and ask(scope.locator("[data-ajs-upitem]").first, 2500):
            return True
        added = scope.locator("input[type=file]:not([data-ajs-oldfile])")
        if added.count() == 1:
            added.first.set_input_files(path, timeout=8000)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _drop(scope, path) -> bool:
    p = Path(path)
    if p.stat().st_size > 8 * 1048576:
        return False
    try:
        return bool(scope.evaluate(_DROP_JS, [base64.b64encode(p.read_bytes()).decode(), p.name, MIME.get(p.suffix.lower(), "")]))
    except Exception:  # noqa: BLE001
        return False


def attach(scope, d: dict, path, why: dict | None = None) -> bool:
    """True only when the slot took the file and the site finished with it; else why["reason"] says what went wrong."""
    import career_apply_browser as cb
    why = {} if why is None else why
    path = str(path)
    name = Path(path).name.strip().lower()
    loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
    page = loc.page
    own_input = not d.get("chooser")
    loc.evaluate(cb._MARK_UPLOAD_BOX_JS if own_input else _MARK_CONTROL_JS, timeout=4 * EVAL_MS)
    before = _state(scope, name) or _state(scope, name) or {"count": 1_000_000}  # unreadable: proves nothing later
    d["upload_problems"] = before.get("problems")
    problem = file_problem(path, d.get("accept") or "", f"{d.get('label') or ''}\n{before.get('text') or ''}")
    if problem:
        why["reason"] = problem
        return False
    allow_box = not cb._box_shows(scope, name)
    traffic = _Traffic(page)

    def refused(now) -> str:
        fresh = [p for p in now.get("problems") or [] if p not in before["problems"]] if "problems" in before else []
        return f'the site said "{fresh[0][:160]}"' if fresh else ""

    def holds() -> bool:
        try:
            return bool(own_input and loc.count() and loc.evaluate("e => e.files.length > 0", timeout=EVAL_MS))
        except Exception:  # noqa: BLE001
            return False

    def taken(now, unreadable=False) -> bool:
        try:
            if own_input and cb._upload_shown(scope, loc, name, allow_box=allow_box):
                return True
            if own_input and loc.count() and loc.evaluate(_LABEL_SHOWS_JS, name, timeout=EVAL_MS):
                return True
        except Exception:  # noqa: BLE001 - a page busy with the file answers late: that is not a refusal
            if unreadable:
                return True
        if "done" in before and any(t not in before["done"] for t in now.get("done") or []):
            return True  # "File uploaded successfully", "1 file attached": no name is shown
        return (now.get("count") or 0) > (before.get("count") or 0) or (traffic.ok and not traffic.files)

    def watch(window_ms) -> bool | None:
        """True: attached. False: nothing happened (another way may be tried). None: refused, with the reason."""
        start, checked, tick, shown = time.monotonic(), False, 0, False
        while True:
            now = _state(scope, name)
            if tick >= 2 and not checked:  # a Data Privacy dialog often opens right after an upload
                checked = bool(cb._dismiss_blocking_modal(page))
            problem = refused(now)
            if problem:
                why["reason"] = problem
                return None
            shown = taken(now)
            if shown:
                break
            spent = (time.monotonic() - start) * 1000
            working = traffic.files or cb._upload_busy(scope)
            if spent > (UPLOAD_LIMIT_MS if traffic.files else cb.RESUME_SETTLE_MS if working else window_ms):
                break
            tick += 1
            page.wait_for_timeout(200)
        if shown:
            _settle(page, scope, traffic)
        now = _state(scope, name)
        problem = refused(now)
        if not problem and traffic.status >= 400 and not traffic.ok and not holds():
            problem = f"the site answered the upload with HTTP {traffic.status}"
        elif not problem and traffic.files and not holds():
            problem = f"the upload did not finish within {(time.monotonic() - start):.0f} seconds"
        elif not problem and traffic.failed and not traffic.ok and not holds():
            problem = f"the upload was cut off ({traffic.failed})"
        if problem:
            why["reason"] = problem
            return None
        if not shown:
            return False
        # A slot that shows neither the file nor any other change after the wait has dropped it again.
        if taken(now, unreadable=True) or not now.get("box") or now.get("text") != before.get("text"):
            return True
        why["reason"] = "the site removed the file right after the upload"
        return None

    try:
        if own_input:
            loc.set_input_files(path, timeout=8000)
            done = watch(SHOW_MS)
            if done is not None:
                if done:
                    return True
            else:
                return False
        button = None
        if not own_input:
            scope.evaluate(_TAG_BUTTON_JS)  # also remembers the file inputs that exist already
            button = loc
        elif scope.evaluate(_TAG_BUTTON_JS):
            button = scope.locator("[data-ajs-upbtn]").first
        for send in ((lambda: button is not None and _use_chooser(page, scope, button, path)), (lambda: _drop(scope, path))):
            if not send():
                continue
            done = watch(FALLBACK_MS if own_input else SHOW_MS)
            if done is not None:
                if done:
                    return True
                continue
            return False
        why.setdefault("reason", "the upload box did not take the file")
        return False
    except Exception as e:
        why.setdefault("reason", f"the upload box did not respond ({type(e).__name__})")
        raise
    finally:
        traffic.close()


# A resume input that is still switched off: the scan of the form leaves it out, so it must not be forgotten.
_OFF_JS = r"""() => {
  const rx = /resume|résumé|curriculum|\bcv\b|lebenslauf/i, txt = e => (e?.innerText || '').replace(/\s+/g, ' ').trim();
  for (const e of document.querySelectorAll('input[type=file]')) {
    if (!e.matches(':disabled') || e.closest('[hidden],[inert]')) continue;
    let t = [e.id, e.name, e.getAttribute('aria-label'), ...[...(e.labels || [])].map(txt)].join(' ').replace(/_/g, ' '), box = null;
    for (let w = e.parentElement, i = 0; i < 4 && w && w.tagName !== 'FORM' && w !== document.body; i++, w = w.parentElement) {
      if (w.querySelectorAll('input:not([type=hidden]),select,textarea').length > 1 || txt(w).length > 250) break;
      box = w;
    }
    t += ' ' + txt(box);
    if (/[\w)]\.(?:pdf|docx?|rtf|txt)\b/i.test(txt(box))) continue;  // it is switched off because it holds a file
    if (!rx.test(t) || /cover[ _-]?letter/i.test(t) || !(box?.getClientRects().length || [...(e.labels || [])].some(l => l.getClientRects().length))) continue;
    return {label: t.trim().slice(0, 120), required: e.required || e.getAttribute('aria-required') === 'true' || /[*\u2731]|\brequired\b/i.test(t)};
  }
  return null;
}"""


def wait_for_switched_off_resume(page, scope, most_ms: int = 8000) -> tuple[str, dict]:
    """("none", {}) no such input, ("ready", d) it came to life: plan the step again, ("off", d) it stays switched off."""
    found, start = {}, time.monotonic()
    while True:
        try:
            now = scope.evaluate(_OFF_JS)
        except Exception:  # noqa: BLE001 - the page is re-rendering
            now = found or None
        if not now:
            return ("ready", found) if found else ("none", {})
        found = now
        if (time.monotonic() - start) * 1000 >= most_ms:
            return "off", found
        page.wait_for_timeout(250)


# ---------------------------------------------------------------- readback
def _name(d: dict) -> str:
    import career_apply_browser as cb
    return cb._field_name(d)


def _slot(d: dict) -> str:
    return str(d.get("id") or d.get("name") or _name(d))


def _same_control(new: dict, old: dict) -> int:
    """How surely two scans describe one control: 3 same id and label .. 0 not the same."""
    if new.get("kind") != old.get("kind") or bool(new.get("chooser")) != bool(old.get("chooser")):
        return 0
    label = _name(new) == _name(old) and str(new.get("group") or "") == str(old.get("group") or "")
    if new.get("id") and new.get("id") == old.get("id"):
        return 3 if label else 2
    if new.get("id") and old.get("id") and not label:
        return 0
    if new.get("name") and new.get("name") == old.get("name") and (label or old.get("kind") != "checkbox"):
        return 2
    return 1 if label and _name(old) else 0


def _find(old: dict, fresh: list[dict]) -> dict | None:
    scored = [(s, d) for d in fresh if (s := _same_control(d, old))]
    best = max((s for s, _ in scored), default=0)
    hits = [d for s, d in scored if s == best]
    return hits[0] if len(hits) == 1 else None


def _plain(v) -> str:
    return re.sub(r"[\W_]+", "", str(v or "")).casefold()


def _is_lost(new: dict, act: str, val) -> bool:
    """The control no longer holds the verified answer. Reformatting (phone, amount, date) is not a loss."""
    if act == "fill":
        if not str(new.get("value") or "").strip():
            return True
        if new.get("widget") or new.get("role") == "combobox":
            return False
        a, b = _plain(new.get("value")), _plain(val)
        digits_a, digits_b = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
        return not (a == b or a in b or b in a or sorted(a) == sorted(b)
                    or digits_a and digits_b and (digits_a.endswith(digits_b[-7:]) or digits_a.startswith(digits_b)))
    if act == "select":
        options = new.get("options") or []
        if new.get("tag") != "select" and new.get("role") != "listbox" and new.get("widget") != "popup_list" or not isinstance(val, int) or val >= len(options):
            return False
        return str(new.get("value") or "") != str(options[val].get("value") or "")
    if act == "choose":
        options = new.get("options") or []
        if new.get("widget") not in (None, "", "yesno_buttons") or not isinstance(val, int) or val >= len(options):
            return False
        return not options[val].get("checked")
    if act == "check":
        return not new.get("checked")
    return False


class FormState:
    """What the bot has put into the current step of a form."""

    def __init__(self):
        self.answers: list[tuple[dict, str, object]] = []
        self.uploads: dict[str, dict] = {}   # slot -> {ok, failed, path, desc}
        self.refills = 0
        self.rerenders = 0
        self.last_upload = 0.0

    def wait_after_upload(self, page) -> None:
        left = self.last_upload + QUIET_AFTER_UPLOAD_S - time.monotonic() if self.last_upload else 0
        if left > 0:
            try:  # on the page's own clock, so its earlier timers have run even when the machine is busy
                page.evaluate("ms => new Promise(done => setTimeout(done, ms))", int(left * 1000))
            except Exception:  # noqa: BLE001 - the page moved on
                pass

    def refusal(self, scope) -> str:
        """A message about the last file that appeared only after the upload had looked complete."""
        slot = next((s for s in self.uploads.values() if s["ok"] and s["at"] == self.last_upload), None)
        known = (slot or {}).get("problems")
        fresh = [p for p in _state(scope, "").get("problems") or [] if p not in known] if known is not None else []
        return f'the site said "{fresh[0][:160]}"' if fresh else ""

    def remember(self, d, act, val) -> None:
        if act == "upload":
            return
        def replaced(old):
            same = _same_control(old, d)
            return same == 3 or same == 2 and old.get("i") == d.get("i")
        self.answers = [x for x in self.answers if not replaced(x[0])] + [(d, act, val)]

    def uploaded(self, d, path, ok: bool) -> None:
        slot = self.uploads.setdefault(_slot(d), {"ok": 0, "failed": 0, "at": 0.0})
        slot["ok" if ok else "failed"] += 1
        if ok:
            slot["at"] = self.last_upload = time.monotonic()
        slot.update(path=str(path), desc=d, problems=d.get("upload_problems"))

    def turn(self, scope, d, path) -> str:
        """"go", "held" (the page still shows the file), "failed" (this slot refused it) or "dropped" (twice taken, gone)."""
        slot = self.uploads.get(_slot(d))
        name = Path(str(path)).name.strip().lower()
        if any(s["ok"] and s["path"] == str(path) for s in self.uploads.values()) and name in str(d.get("label") or "").lower():
            return "held"  # the slot was rebuilt around the file it took
        if not slot:
            return "go"
        if slot["ok"]:
            now = {} if d.get("uploaded") or d.get("resume_done") else _state(scope, name)
            if not now or now.get("count") or now.get("done"):
                return "held"
            return "go" if slot["ok"] < MAX_UPLOADS else "dropped"
        return "failed" if slot["failed"] else "go"

    def changed(self, before: list[dict], after: list[dict]) -> bool:
        """The page changed other fields (or rebuilt them) while it handled the file: plan the step again."""
        import career_apply_browser as cb
        def view(descs):
            return [(d.get("i"), d.get("value"), d.get("checked")) for d in descs if d.get("kind") != "file"]
        return cb._field_structure(before) != cb._field_structure(after) or view(before) != view(after)


def recheck(scope, state: FormState, F=None) -> dict:
    """Read every verified answer again and restore what the page cleared. {} = the form holds them; else the required
    control that keeps losing its answer: {field, resume}."""
    import career_apply_browser as cb

    def missing(fresh):
        out = []
        for old, act, val in state.answers:
            new = _find(old, fresh)
            if new and _is_lost(new, act, val):
                out.append((new, act, val))
        for slot in state.uploads.values():
            new = _find(slot["desc"], fresh) if slot["ok"] else None
            if new and state.turn(scope, new, slot["path"]) in ("go", "dropped"):
                out.append((new, "upload", slot["path"]))
        return out

    while True:
        lost = missing(cb._collect(scope))
        if not lost:
            return {}
        if state.refills >= MAX_REFILLS:
            for d, act, _ in lost:
                if act == "upload" and cb.intent(d) == "resume":
                    return {"field": _name(d), "resume": True}
                if d.get("required") and cb._field_empty(d):
                    return {"field": _name(d), "resume": False}
            return {}  # an optional field, or a value the site insists on
        state.refills += 1
        page = getattr(scope, "page", scope)
        _settle(page, scope, most_ms=3000)
        for d, act, val in missing(cb._collect(scope)):
            print(f"FIELD_REFILL kind={d.get('kind')} act={act} round={state.refills}", flush=True)  # never the answer
            ok = cb._apply_action(scope, d, act, val, F)
            if act == "upload":
                state.uploaded(d, val, ok)
                if ok:
                    cb._mark_resume_done(scope, d)
        page.wait_for_timeout(800)  # long enough to see a field that is cleared again at once
