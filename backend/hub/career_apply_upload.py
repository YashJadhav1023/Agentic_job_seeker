"""File uploads of the career form filler, and the readback that keeps verified answers in the form.

attach(): put one file into one slot (its own input, the file chooser its button opens, or its drop zone), wait until the
site has finished with it, and prove that the slot took it. A failure carries the exact reason.
FormState / recheck(): sites clear or overwrite fields after they parse a resume. What was filled and verified is read
again before the bot moves on and filled again when it is gone, a bounded number of times."""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

EVAL_MS = 2000
SHOW_MS = 5000       # how long an idle page may take to show the file
FALLBACK_MS = 2500   # the same for the chooser and drop-zone attempts
UPLOAD_LIMIT_MS = 45000  # how long the file itself may still be on its way; Submit before that sends the form without it
OTHER_WORK_MS = 8000  # longest wait for ordinary requests that follow an upload (the resume parser)
QUIET_AFTER_UPLOAD_S = 3.0  # Submit is pressed no sooner after an upload: a parser may still rewrite the fields
LATE_QUESTION_S = 2.0  # the same after the last answer: the question it brings up may come a moment later
MAX_REFILLS = 2      # rounds per step
MAX_UPLOADS = 2      # verified uploads into one slot per step
PARSER_SLOT_RX = re.compile(r"auto-?\s?fill|\bpars|\bimport|pre-?fill|quick apply|easy ?resume", re.I)

MIME = {".pdf": "application/pdf", ".doc": "application/msword", ".rtf": "application/rtf", ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
# Kilo and mega in the ways pages write them; "Mo" and "Ko" are French, a lowercase "mo" is a month.
_SIZE = r"(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)\s*((?:ki|mi|k|m)b|(?-i:Ko|KO|ko|Mo|MO))\b"
_SIZE_RX = re.compile(r"(?:max|m[aá]x|massimo|up to|less than|under|below|(?:larger|bigger|more) than|exceed|limit|bis zu|höchstens|hasta|jusqu['’]à|até|fino a)"
                      r"[^\d\n]{0,30}?" + _SIZE + r"|" + _SIZE + r"\s*(?:max|limit|or (?:less|smaller)|per file|each)", re.I)
_TYPE_ALIASES = {".pdf": ("application/x-pdf",), ".rtf": ("text/rtf",)}
_TELEMETRY_RX = re.compile(r"datadog|sentry|segment\.|hotjar|fullstory|clarity\.ms|newrelic|nr-data|logrocket|google-analytics|googletagmanager|doubleclick|"
                           r"facebook|bing\.|mixpanel|amplitude|/(?:collect|beacon|telemetry|analytics|rum|metrics)\b", re.I)


def type_problem(accept: str, suffix: str) -> str:
    """Why this file type is outside the input's own accept list ("" = allowed, or the list is not understood)."""
    tokens = [t.strip().lower() for t in (accept or "").split(",") if t.strip()]
    suffix = suffix.lower()
    if suffix not in MIME and tokens and suffix and all(re.fullmatch(r"\.\w+", t) for t in tokens) and suffix not in tokens:
        return f"the form accepts only {', '.join(tokens)[:120]} files and the saved file is {suffix}"
    if not tokens or suffix not in MIME or not all(re.fullmatch(r"\.\w+|[\w-]+/[\w.+*-]+", t) for t in tokens):
        return ""
    exact = (suffix, MIME[suffix], MIME[suffix].split("/")[0] + "/*", "*/*", *_TYPE_ALIASES.get(suffix, ()))
    if any(t in exact for t in tokens):
        return ""
    return f"the form accepts only {', '.join(tokens)[:120]} files and the saved file is {suffix}"


def size_limit(text: str) -> float | None:
    m = _SIZE_RX.search(text or "")
    if not m:
        return None
    number, unit = (m[1], m[2]) if m[1] else (m[3], m[4])
    kilo = unit.lower().startswith("k")
    number = re.sub(r"\s", "", number)
    marks = re.findall(r"[.,]", number)
    if len(set(marks)) == 2:  # "1,234.5": the last mark is the decimal one
        number = number.replace(marks[0], "").replace(",", ".")
    elif len(marks) > 1 or kilo and re.fullmatch(r"\d{1,3}[.,]\d{3}", number):  # "1,024 KB"; "1,024 MB" stays the smaller reading
        number = re.sub(r"[.,]", "", number)
    return float(number.replace(",", ".")) * (1024 if kilo else 1048576)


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
    if p.suffix.lower() == ".pdf":
        import resume
        if why := resume.problem(p):
            return f"the saved file {why}"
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

_TAG_CONFIRM_UPLOAD_JS = r"""() => {
  document.querySelectorAll('[data-ajs-confirmup]').forEach(e => e.removeAttribute('data-ajs-confirmup'));
  const box = document.querySelector('[data-ajs-upbox]');
  if (!box) return false;
  const rx = /^(?:upload|attach|hochladen|importer|subir|carica|uploaden)(?: (?:file|resume|r[ée]sum[ée]|cv|document|now))?\W*$/i;
  const b = [...box.querySelectorAll('button,[role=button],input[type=button]')].find(e => {
    if (!e.getClientRects().length || e.disabled || e.getAttribute('aria-disabled') === 'true') return false;
    if (e.tagName === 'BUTTON' && e.type === 'submit' && e.form) return false;
    const t = (e.innerText || e.value || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    return t.length < 40 && rx.test(t);
  });
  if (b) b.setAttribute('data-ajs-confirmup', '1');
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
        self.replies = []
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
            path = urlsplit(r.url).path.casefold()
            upload = r.method != "GET" and (
                re.match(r"multipart/form-data|application/(?:x-)?(?:pdf|rtf|msword|vnd|(?:offset\+)?octet-stream)", kind)
                or body > 20000
                or bool(re.search(r"/(?:upload|attach|files?|resume|cv)(?:/|$)", path))
            )
            (self.files if upload else self.other).append(key)
        except Exception:  # noqa: BLE001 - an unreadable request is not waited for
            pass

    def _answer(self, response):
        try:
            if (response.request.method, response.url) in self.files:
                self.status = response.status
                self.ok = self.ok or response.status < 400
                self.replies.append(response)
        except Exception:  # noqa: BLE001
            pass

    def refusal(self) -> str:
        """The server took the request and its answer still says that the file was not accepted ({"ok": false, "error": ...})."""
        said = []
        for response in self.replies:
            if response.status >= 400:
                continue
            try:
                body = json.loads(response.text()[:20_000])
            except Exception:  # noqa: BLE001 - no JSON, or the page has moved on
                return ""
            if not isinstance(body, dict):
                return ""
            body = {str(k).casefold(): v for k, v in body.items()}
            error = next((body[k] for k in ("error", "errors", "errormessage", "error_message") if body.get(k)), None)
            if error is None and not any(body.get(k) is False for k in ("ok", "success", "succeeded", "valid", "uploaded")) \
                    and str(body.get("status")).casefold() not in ("error", "failed", "failure", "rejected"):
                return ""  # one good answer is enough
            text = error if isinstance(error, str) else body.get("message") if isinstance(body.get("message"), str) else ""
            said.append(" ".join(text.split())[:120] or "the file was not accepted")
        return said[-1] if said else ""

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
    from career_apply_blanks import traffic_of
    whole = traffic_of(page)
    if whole is not None:
        whole.attaching = True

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
        elif not problem and traffic.ok and not holds() and (said := traffic.refusal()):
            problem = f'the site answered the upload with "{said}"'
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
                    now = _state(scope, name)
                    if (not now.get("done") and not traffic.ok and not traffic.files
                            and not re.search(r"\b(?:attached|uploaded)\b", now.get("text") or "", re.I)
                            and scope.evaluate(_TAG_CONFIRM_UPLOAD_JS)):
                        try:
                            scope.locator("[data-ajs-confirmup]").first.click(timeout=3000)
                            _settle(page, scope, traffic)
                        except Exception:  # noqa: BLE001 - file is already in the input; later checks report any error
                            pass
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
        d["named_on_page"] = (_state(scope, name).get("count") or 0) > (before.get("count") or 0)
        if whole is not None:
            whole.attaching = False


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


def _shown(scope, d: dict) -> str | None:
    """What a text box or typed list shows now; None for every other control."""
    import career_apply_browser as cb
    if d.get("kind") not in ("text", "textarea") or d.get("widget"):
        return None
    try:
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        return cb._combobox_value(loc) if d.get("role") == "combobox" else loc.input_value(timeout=EVAL_MS)
    except Exception:  # noqa: BLE001 - rebuilt in this moment
        return None


def _unspaced(v) -> str:
    return re.sub(r"[\s\-_/().,'\u2019]+", "", str(v or "")).casefold()


def _same_number(now: str, val: str, near: str) -> bool:
    """One phone number written in another way. A code that left the box must stand beside it: +91 is never assumed."""
    from locale_options import calling_code
    a, b = re.sub(r"\D", "", now), re.sub(r"\D", "", str(val))
    if a.lstrip("0") == b.lstrip("0"):
        return len(a) >= 6
    code, _ = calling_code(val, "")
    return bool(code and b.startswith(code) and len(b) - len(code) >= 6 and a in (b[len(code):], "0" + b[len(code):])
                and re.search(rf"\+\s?{code}(?!\d)", near))


def _is_lost(new: dict, act: str, val, shown: str | None = None, now: str | None = None, near: str = "", F=None) -> bool:
    """The control no longer holds the verified answer. Another way to write the same phone, amount, date or place is no
    loss; anything that only contains our answer is. shown: what the box showed when the answer was verified; now: what it
    shows today; near: the text around it."""
    import career_apply_browser as cb
    from question_meaning import same_value
    if act == "fill":
        value = now if now is not None else str(new.get("value") or "")
        if not value.strip():
            return shown != ""  # an entry that became a chip leaves its box empty from the start
        if new.get("widget"):
            return False
        if shown and " ".join(value.split()) == " ".join(shown.split()):
            return False
        if new.get("role") == "combobox":
            return shown is not None
        if same_value(dict(new, value=value), "fill", val):
            return False
        if cb.intent(new) == "phone":
            return not _same_number(value, val, near)
        if cb.intent(new) == "city" and F:  # "Pune" became "Pune, Maharashtra, India": every part is the owner's own place
            places = {_unspaced(F.get(k)) for k in ("city", "state", "country")} - {""}
            parts = [_unspaced(x) for x in value.split(",")]
            return not (parts[0] == _unspaced(val) and all(x in places for x in parts))
        # Only spaces or punctuation differ. In a number a point or comma can change the amount, so there it counts.
        return not (_unspaced(value) == _unspaced(val) and not re.search(r"\d[.,]\d", f"{value} {val}"))
    if act == "select" and new.get("multi") and new.get("tag") == "select":
        return sorted(new.get("selected") or []) != sorted(val if isinstance(val, list) else [val])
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
    if act in ("check", "uncheck"):
        return bool(new.get("checked")) != (act == "check")
    return False


def _holds_another(new: dict, act: str, now: str | None) -> bool:
    """The site put something else in the place of our answer (a field it only emptied is a different case)."""
    if act == "fill":
        return bool(str(now if now is not None else new.get("value") or "").strip())
    if act == "select":
        chosen = next((o for o in new.get("options") or [] if str(o.get("value") or "") == str(new.get("value") or "")), {})
        return bool(str(new.get("value") or "").strip()) and not chosen.get("placeholder")
    if act == "choose":
        return any(o.get("checked") for o in new.get("options") or [])
    return act == "uncheck" or act == "check" and bool(new.get("group"))


def _copied(scope, d: dict) -> bool:
    """A page that writes its own HTML back copies our mark with it, but not the file: the new box is empty. The mark goes."""
    try:
        return scope.locator(f'[data-ajs="{d["i"]}"]').first.evaluate("""e => { if (e.__ajsTook || !e.hasAttribute('data-ajs-resume-done') || e.files?.length) return false;
          e.removeAttribute('data-ajs-resume-done'); return true; }""", timeout=EVAL_MS)
    except Exception:  # noqa: BLE001 - unread: the mark keeps its meaning
        return False


REFUSED = "\0"   # stands for "what the box showed" when the site did not take the answer


class FormState:
    """What the bot has put into the current step of a form."""

    def __init__(self):
        self.answers: list[tuple[dict, str, object, str | None]] = []   # control, action, answer, what the box showed then
        self.uploads: dict[str, dict] = {}   # slot -> {ok, failed, path, desc}
        self.refills = 0
        self.rerenders = 0
        self.last_upload = 0.0
        self.last_answer = 0.0
        self.old_resume: dict = {}   # what replace_old_resume() did in this step
        self.still_here = None   # set while a step is filled: may the page that is open now be filled?

    def wait_after_answer(self, page) -> None:
        """A question that depends on the last answer may need a moment to appear: Submit is not pressed sooner."""
        left = self.last_answer + LATE_QUESTION_S - time.monotonic() if self.last_answer else 0
        if left > 0:
            page.wait_for_timeout(int(left * 1000))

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

    def remember(self, d, act, val, failed=False) -> None:
        """What the box showed is the text the filler itself verified, never a later look at the page: a resume parser may
        write in between, and its value would pass as ours. failed: the box shows something else than this answer;
        recheck() tries again and otherwise stops the form."""
        if act == "upload":
            return
        self.last_answer = time.monotonic()
        shown = REFUSED if failed else "" if d.get("became_chip") else d.get("verified_text") if act == "fill" else None
        def replaced(old):
            same = _same_control(old, d)
            return same == 3 or same == 2 and old.get("i") == d.get("i")
        self.answers = [x for x in self.answers if not replaced(x[0])] + [(d, act, val, shown)]

    def forget(self, d) -> None:
        """Another answer has to be found for this box: the one it did not take is not tried again."""
        self.answers = [x for x in self.answers if x[0] is not d and _same_control(x[0], d) != 3]

    def uploaded(self, d, path, ok: bool) -> None:
        slot = self.uploads.setdefault(_slot(d), {"ok": 0, "failed": 0, "at": 0.0})
        slot["ok" if ok else "failed"] += 1
        if ok:
            slot["at"] = self.last_upload = time.monotonic()
        slot.update(path=str(path), desc=d, problems=d.get("upload_problems"), named=bool(ok and d.get("named_on_page")))

    def turn(self, scope, d, path) -> str:
        """"go", "held" (the page still shows the file), "failed" (this slot refused it) or "dropped" (twice taken, gone)."""
        slot = self.uploads.get(_slot(d))
        name = Path(str(path)).name.strip().lower()
        if any(s["ok"] and s["path"] == str(path) for s in self.uploads.values()) and name in str(d.get("label") or "").lower():
            return "held"  # the slot was rebuilt around the file it took
        if not slot:
            return "go"
        if slot["ok"]:
            # A slot that showed the file's name must go on showing it; one that never did is trusted once.
            sure = d.get("uploaded") or d.get("resume_done") and not _copied(scope, d) and not slot.get("named")
            now = {} if sure else _state(scope, name)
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
    """Read every verified answer again and restore what the page cleared or changed. {} = the form holds them; else the
    control that cannot be kept: {field, resume, kept}. kept = the site puts a value of its own there: never sent.
    {moved} = the page went to an address where nothing may be filled."""
    import career_apply_browser as cb

    def missing(fresh):
        out = []
        for old, act, val, shown in state.answers:
            new = _find(old, fresh)
            if not new:
                continue
            now = _shown(scope, new) if act == "fill" else None
            near = _around(scope, new) if act == "fill" and cb.intent(new) == "phone" else ""
            if _is_lost(new, act, val, shown, now, near, F):
                out.append((new, act, val, _holds_another(new, act, now)))
        for slot in state.uploads.values():
            new = _find(slot["desc"], fresh) if slot["ok"] else None
            if new and state.turn(scope, new, slot["path"]) in ("go", "dropped"):
                out.append((new, "upload", slot["path"], False))
        return out

    while True:
        lost = missing(cb._collect(scope))
        if not lost:
            return {}
        if state.refills >= MAX_REFILLS:
            for d, act, _, other in lost:
                if act == "upload" and cb.intent(d) == "resume":
                    return {"field": _name(d), "resume": True, "kept": False}
                if other:
                    return {"field": _name(d) or str(d.get("group") or ""), "resume": False, "kept": True}
                if d.get("required") and cb._field_empty(d):
                    return {"field": _name(d), "resume": False, "kept": False}
            return {}  # an optional field the site emptied: nothing wrong is sent
        state.refills += 1
        page = getattr(scope, "page", scope)
        _settle(page, scope, most_ms=3000)
        for d, act, val, _ in missing(cb._collect(scope)):
            if state.still_here and not state.still_here():
                return {"moved": True}  # the empty boxes are those of another page
            print(f"FIELD_REFILL kind={d.get('kind')} act={act} round={state.refills}", flush=True)  # never the answer
            ok = cb._apply_action(scope, d, act, val, F)
            if act == "upload":
                state.uploaded(d, val, ok)
                if ok:
                    cb._mark_resume_done(scope, d)
            elif ok:
                state.remember(d, act, val)
        cb._leave_field(scope)  # many sites change a value only when its field is left
        page.wait_for_timeout(800)  # long enough to see a field that is cleared again at once


def _around(scope, d: dict) -> str:
    """The text beside a phone box: its country code may stand there, or in a list next to it."""
    try:
        return scope.locator(f'[data-ajs="{d["i"]}"]').first.evaluate("""e => { let w = e.parentElement, t = '';
          for (let i = 0; i < 3 && w && w.tagName !== 'FORM' && w !== document.body; i++, w = w.parentElement) {
            t = (w.innerText || '') + ' ' + [...w.querySelectorAll('select')].map(s => s.selectedOptions[0]?.text || '').join(' ')
              + ' ' + [...w.querySelectorAll('[title*="+"],[aria-label*="+"]')].map(x => (x.title || '') + ' ' + (x.getAttribute('aria-label') || '')).join(' ');
            if (/\\+\\s?\\d/.test(t)) break; }
          return t.slice(0, 400); }""", timeout=EVAL_MS)
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- an older resume the employer's site already holds
# The owner's yes (contract 12.8): the resume saved in NextRole replaces it, only in the resume slot of this application.
# Every slot of the application that shows a file name under a resume heading, with its own controls. A slot that is also,
# or rather, about another document (cover letter, certificate, ID) is never returned.
_OLD_RESUME_JS = r"""() => {
  document.querySelectorAll('[data-ajs-old]').forEach(e => e.removeAttribute('data-ajs-old'));
  const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden],[aria-hidden=true],[inert]');
  const txt = e => ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim();
  const fileRx = /[^\s\/\\:*?"<>|][^\/\\:*?"<>|\n]{0,120}?\.(?:pdf|docx?|rtf|odt|txt)\b/i;
  const resumeRx = /\bresum[eé]s?\b|résumé|curriculum|\bcvs?\b|lebenslauf/i;
  const otherRx = /cover|motivation|certificate|transcript|portfolio|passport|payslip|salary slip|\bid (?:card|proof)|photo|reference|degree|offer letter|relieving|anschreiben|zeugnis|lettre/i;
  const removeRx = /\b(?:remove|delete|discard|trash|entfernen|löschen|supprimer|eliminar|borrar|quitar|verwijderen|rimuovi|excluir|remover)\b|^\s*[×✕✖x]\s*$/i;
  const replaceRx = /\b(?:replace|change|update|upload|choose|select|attach|browse|add|ersetzen|hochladen|remplacer|reemplazar|subir|sostituisci|vervangen)\b/i;
  const notRx = /dropbox|google|drive|onedrive|linkedin|indeed|manual|paste|cover|preview|view|download|next|submit|continue|experience|education|skill/i;
  const say = e => [txt(e), e.getAttribute('aria-label') || '', e.getAttribute('title') || '', e.value && e.tagName === 'INPUT' && e.type !== 'file' ? e.value : ''].join(' ').trim();
  const names = e => { const own = txt(e), m = fileRx.exec(own); return m && own.length <= 200 ? m[0].trim() : ''; };
  const leaves = [...document.querySelectorAll('span,a,div,p,li,td,label,strong,b,button,h4,h5')].filter(e => seen(e) && names(e)
    && ![...e.children].some(c => seen(c) && names(c)) && !e.closest('nav,header,footer,[data-ajs-li-resume]'));
  const inputWords = b => [...b.querySelectorAll('input[type=file]')].map(f => [f.id, f.name, f.getAttribute('aria-label') || ''].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]/g, ' ')).join(' ');
  // Take the file names out of a text, never the words before them ("Resume asha.pdf" is a heading and a file).
  const known = [...new Set(leaves.map(names))].sort((a, b) => b.length - a.length);
  const strip = t => known.reduce((s, n) => s.split(n).join(' '), t).replace(/\S{1,120}\.(?:pdf|docx?|rtf|odt|txt)\b/gi, ' ');
  const heads = 'h1,h2,h3,h4,h5,h6,legend,label,strong,b,dt,th,[class*=label i],[class*=title i],[class*=heading i]';
  // A heading that only describes the file itself ("Uploaded file", "Current", "Name") does not say which document it is.
  const plainRx = /^(?:(?:your|the|my|a|current(?:ly)?|uploaded|attached|selected|saved|chosen|existing|last|latest|new|file|files|name|attachment|document|on|at|in|date|size|types?|formats?|accepted|allowed|supported|only|maximum|up|to|you|have|already|this|was|is|been|we|upload|choose|select|attach|browse|replace|change|remove|delete|view|download|or|and|drag|drop|here|max|kb|mb|pdf|docx?|required|optional)\b|[\W\d_]+)+$/i;
  const elsewhereRx = /\b(?:other|another|previous|past|earlier|different|all) (?:job )?applications?\b|\b(?:saved|stored|all|my) (?:resum[eé]s|résumés|cvs|files|documents)\b|\b(?:andere[nr]?|frühere[nr]?|bisherige[nr]?|vorherige[nr]?|eerdere|vorige|autres?|anciennes?|otras?|otros|outras?|altre|precedenti|anteriores) (?:bewerbung|candidature|candidatura|solicitud|sollicitatie|postulacion)|\b(?:candidatures?|candidaturas?|solicitudes?|postulaciones) (?:précédent|antérieur|anterior|precedent|passad|pasad)|\b(?:gespeicherte|opgeslagen|enregistrés?|guardados?|salvos|salvati)\b/i;
  // Many sites draw a heading as a plain line: a short text of its own counts as one too.
  const line = h => h.matches(heads) || !h.children.length && txt(h).length <= 40 && txt(h).split(' ').length <= 4;
  const headOf = (w, leaf) => [...w.querySelectorAll(heads + ',div,span,p')].filter(h => line(h) && !h.contains(leaf) && !leaf.contains(h) && seen(h) && !h.closest('button,[role=button]')
    && (h.compareDocumentPosition(leaf) & Node.DOCUMENT_POSITION_FOLLOWING) && /\p{L}/u.test(strip(txt(h))) && !names(h) && !plainRx.test(strip(txt(h)).trim())).pop();
  const slots = new Map();
  for (const leaf of leaves) {
    let box = null;
    for (let w = leaf, i = 0; i < 8 && w && w !== document.body; i++, w = w.parentElement) {
      // The nearest heading above the file names its document. Any heading but the resume's own means: not ours.
      const head = headOf(w, leaf), said = head ? strip(txt(head)) : '';
      if (head && (!resumeRx.test(said) || otherRx.test(said) || elsewhereRx.test(said))) break;
      if ([...w.querySelectorAll('input,select,textarea')].some(x => !['file', 'hidden', 'radio', 'button', 'submit', 'checkbox'].includes(x.type) && seen(x))) break;
      const words = strip(txt(w)) + ' ' + inputWords(w);
      if (words.length > 1200) break;
      if (!resumeRx.test(words) && !otherRx.test(words)) { if (w.tagName === 'FORM') break; continue; }
      // A box that also holds the file of another document is no resume slot: only this file's own row is.
      const mixed = leaves.some(l => l !== leaf && w.contains(l) && (h => h && !resumeRx.test(strip(txt(h))))(headOf(w, l)));
      if (mixed) { if (head) box = leaf.closest('li,tr,[class*=item i],[class*=file i],[class*=row i]') || leaf.parentElement; break; }
      if (!otherRx.test(words)) { box = w; break; }
      if (!resumeRx.test(words)) break;                       // another document's own slot
      // Both in one box: the last heading before the file says which one it is.
      const before = [...w.querySelectorAll(heads)].filter(h => !h.contains(leaf) && !leaf.contains(h) && seen(h)
        && (h.compareDocumentPosition(leaf) & Node.DOCUMENT_POSITION_FOLLOWING) && (resumeRx.test(strip(txt(h))) || otherRx.test(strip(txt(h))))).pop();
      if (before && resumeRx.test(strip(txt(before))) && !otherRx.test(strip(txt(before)))) box = leaf.closest('li,tr,[class*=item i],[class*=file i],[class*=row i]') || leaf.parentElement;
      break;
    }
    if (box) (slots.get(box) || slots.set(box, []).get(box)).push(leaf);
  }
  let n = 0;
  const tag = e => { e.setAttribute('data-ajs-old', String(++n)); return String(n); };
  const out = [];
  for (const [box, found] of slots) {
    const nameOf = e => { for (let w = e, i = 0; i < 6 && w; i++, w = w.parentElement) { const hit = found.filter(f => w.contains(f)); if (hit.length === 1) return names(hit[0]); if (hit.length > 1 || w === box) return ''; } return ''; };
    const buttons = [...box.querySelectorAll('button,[role=button],a,input[type=button],label')].filter(e => (seen(e)) && !e.disabled && e.getAttribute('aria-disabled') !== 'true'
      && !(e.tagName === 'A' && !/^(?:#|javascript:|$)/i.test(e.getAttribute('href') || '')) && !(e.tagName === 'BUTTON' && e.type === 'submit' && e.form && !removeRx.test(say(e)))
      && !(e.tagName === 'LABEL' && e.control && e.control.type !== 'file'));
    const icon = e => /remove|delete|trash/i.test((typeof e.className === 'string' ? e.className : '') + ' ' + (e.getAttribute('data-automation-id') || ''));
    const words = e => strip(say(e)).replace(/\s+/g, ' ').trim();
    const removes = buttons.filter(e => removeRx.test(words(e)) || !txt(e) && icon(e));
    const input = [...box.querySelectorAll('input[type=file]')].filter(f => !f.matches(':disabled'));
    const more = buttons.filter(e => !removes.includes(e) && e.tagName !== 'LABEL' && words(e).length < 80 && replaceRx.test(words(e)) && !notRx.test(words(e)) && !found.includes(e));
    const radios = [...box.querySelectorAll('input[type=radio],[role=radio]')].map(r => ({i: tag(r.type === 'radio' && !seen(r) && r.labels?.[0] || r), name: nameOf(r) || (fileRx.exec(txt(r.labels?.[0])) || [''])[0].trim(),
      checked: r.checked === true || r.getAttribute('aria-checked') === 'true'})).filter(r => r.name);
    if (!removes.length && !input.length && !more.length && !radios.length) continue;     // only text about a file
    out.push({label: strip(txt(box)).replace(/\s+/g, ' ').trim().slice(0, 120), text: txt(box).slice(0, 1500), names: [...new Set(found.map(names))],
      accept: box.querySelector('input[type=file]')?.accept || '', file: input.length === 1 ? tag(input[0]) : '', replace: more.length ? tag(more.find(e => /replace|change|update/i.test(words(e))) || more[0]) : '',
      radios, removes: removes.map(e => ({i: tag(e), name: nameOf(e) || (found.length === 1 ? names(found[0]) : '')}))});
  }
  return out;
}"""
_SURE_REMOVE_JS = r"""() => { const d = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]')].filter(e => e.getClientRects().length).pop();
  if (!d || !/remove|delete|entfernen|löschen|supprimer|eliminar/i.test(d.innerText || '') || !/resume|résumé|\bcv\b|file|document|attachment|datei|lebenslauf|fichier|archivo/i.test(d.innerText || '')
      || /account|application|profile|cover|all /i.test(d.innerText || '')) return false;
  const b = [...d.querySelectorAll('button,[role=button]')].filter(e => /^(?:yes(?:, .*)?|(?:yes, )?(?:remove|delete)(?: (?:it|file|resume|cv|document))?|ok|confirm|entfernen|löschen|supprimer|eliminar)\W*$/i.test((e.innerText || '').trim()));
  if (b.length !== 1) return false;
  b[0].setAttribute('data-ajs-old', 'sure'); return true; }"""
_SELECT_ONLY_RX = re.compile(r"(?:^|\.)(?:linkedin|naukri|indeed)\.[a-z.]+$", re.I)   # job boards: their resumes serve every application


def preference(F: dict, name: str):
    """An owner preference: True, False, or None when he never decided."""
    rules = F.get("answer_rules") if isinstance(F.get("answer_rules"), dict) else {}
    value = F.get(name) if F.get(name) not in (None, "") else rules.get(name)
    word = str(value).strip().casefold()
    return True if word in ("true", "yes", "1", "on") else False if word in ("false", "no", "0", "off") else None


def _same_file(shown: str, name: str) -> bool:
    """The page names our file, whole or shortened in the middle."""
    a, b = shown.strip().casefold(), name.strip().casefold()
    if re.sub(r"[\s_-]+", "", a) == re.sub(r"[\s_-]+", "", b):
        return True
    m = re.match(r"^(.{4,}?)(?:…|\.{3})\s*(\S{3,})$", a)
    return bool(m and b.startswith(m[1].strip()) and b.endswith(m[2]))


def resume_slots(scope) -> list[dict]:
    try:
        return scope.evaluate(_OLD_RESUME_JS) or []
    except Exception:  # noqa: BLE001 - the page is re-rendering
        return []


def _site_key(scope) -> str:
    from urllib.parse import urlsplit
    return "resume_on_site:" + (urlsplit(getattr(scope, "url", "") or "").hostname or "")


def _digest(path) -> str:
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def note_resume_on_site(scope, path) -> None:
    """The name alone cannot tell two versions of one resume apart, so what this site last took is remembered."""
    import core
    try:
        core.kv_set(_site_key(scope), {"name": Path(path).name, "sha256": _digest(path)})
    except Exception as e:  # noqa: BLE001
        print(f"resume note skipped: {type(e).__name__}", flush=True)


def _older(scope, shown: str, path) -> bool:
    """This file on the site is not the current resume: another name, or our own name with content we sent before."""
    import core
    if not _same_file(shown, Path(path).name):
        return True
    known = core.kv_get(_site_key(scope)) or {}
    return bool(isinstance(known, dict) and known.get("name") == Path(path).name and known.get("sha256") != _digest(path))


def old_resume(scope, path) -> dict | None:
    """The one resume slot that holds an older resume and not the current one, else None."""
    if not path or not Path(str(path)).is_file():
        return None
    hits = []
    for slot in resume_slots(scope):
        current = [n for n in slot["names"] if not _older(scope, n, path)]
        chosen = [r for r in slot["radios"] if r["checked"]]
        if current and (not slot["radios"] or any(r["name"] in current for r in chosen)):
            continue
        hits.append(dict(slot, old=[n for n in slot["names"] if n not in current], current=current))
    return hits[0] if hits else None


def is_file_choice(d: dict) -> bool:
    """A choice between files the site has saved ("asha_2019.pdf / resume.pdf"): no question about the owner."""
    options = [str(o.get("text") or "") for o in d.get("options") or [] if not o.get("placeholder")]
    return d.get("kind") in ("radio", "select") and bool(options) and all(re.search(r"\.(?:pdf|docx?|rtf|odt|txt)\b", t, re.I) for t in options)


def in_current_slot(scope, d: dict, path) -> bool:
    """This upload control belongs to the slot that already shows the current resume."""
    for slot in resume_slots(scope):
        if any(_same_file(n, Path(str(path)).name) for n in slot["names"]):
            try:
                tag = scope.locator(f'[data-ajs="{d["i"]}"]').first.get_attribute("data-ajs-old", timeout=EVAL_MS)
            except Exception:  # noqa: BLE001
                return False
            return bool(tag) and tag in (slot["file"], slot["replace"])
    return False


def replace_old_resume(scope, slot: dict, path, state: FormState, why: dict) -> str:
    """Put the current resume into this slot. -> "selected", "replaced", "added" or "removed_and_uploaded"; "" = failed and
    why["reason"] says what happened. Nothing is removed while the site offers any other way, and never before the current
    file was checked. A slot that lost its old file stays marked (state.old_resume) until the current one is shown."""
    from urllib.parse import urlsplit
    import career_apply_browser as cb
    page, path, name = getattr(scope, "page", scope), str(path), Path(str(path)).name
    select_only = bool(_SELECT_ONLY_RX.search(urlsplit(page.url).hostname or ""))
    at = lambda i: scope.locator(f'[data-ajs-old="{i}"]').first

    def now() -> dict:
        """The slot as it is now: the one that shows our file or one of the old ones."""
        known = {n.casefold() for n in slot["names"]}
        found = [s for s in resume_slots(scope) if any(_same_file(n, name) or n.casefold() in known for n in s["names"])]
        return next((s for s in found if any(_same_file(n, name) for n in s["names"])), found[0] if found else {})

    def holds_current(s: dict) -> bool:
        ours = [n for n in s.get("names") or [] if _same_file(n, name)]
        radios = s.get("radios") or []
        return bool(ours) and (not radios or any(r["checked"] and _same_file(r["name"], name) for r in radios))

    def pick(s: dict) -> bool:
        mine = [r for r in s.get("radios") or [] if _same_file(r["name"], name)]
        if not mine:
            return False
        if not mine[-1]["checked"]:
            at(mine[-1]["i"]).click(timeout=4000)
            page.wait_for_timeout(300)
        return holds_current(now())

    def upload(d: dict) -> bool:
        ok = attach(scope, d, path, why)
        state.uploaded(d, path, ok)
        return ok

    def tagged(i: str, chooser: bool) -> dict:
        at(i).evaluate("(e, v) => e.setAttribute('data-ajs', v)", "old" + i)
        return {"i": "old" + i, "kind": "file", "label": slot["label"], "chooser": chooser, "accept": slot["accept"], "id": "", "name": ""}

    def gone(old: str) -> bool:
        end = time.monotonic() + SHOW_MS / 1000
        while time.monotonic() < end:
            if scope.evaluate(_SURE_REMOVE_JS):
                at("sure").click(timeout=3000)
            if old.casefold() not in {n.casefold() for s in resume_slots(scope) for n in s["names"]}:
                return True
            page.wait_for_timeout(200)
        return False

    def drop_old(s: dict) -> bool:
        """The current file is attached and stands beside the old one, without a choice between them."""
        if len(slot["old"]) > 1:
            return False  # which of them is the old resume is not clear
        for old in slot["old"]:
            control = next((r for r in s.get("removes") or [] if r["name"].casefold() == old.casefold() and not _same_file(old, name)), None)
            if control is None:
                continue
            at(control["i"]).click(timeout=4000)
            if not gone(old):
                return False
            s = now()
        return True

    try:
        if slot["current"] and slot["radios"] and pick(slot):
            return "selected"
        if select_only and not (slot["radios"] and (slot["file"] or slot["replace"])):
            why["reason"] = "the current resume is not among the saved ones and nothing is deleted on this site"
            return ""
        problem = file_problem(path, slot["accept"], slot["text"])
        if problem:
            why["reason"] = problem
            return ""
        with open(path, "rb") as f:
            f.read(1)
        if cb._stop_requested():
            why.update(stopped=True, reason="stopped")
            return ""
        for i, chooser in ((slot["file"], False), (slot["replace"], True)):
            if not i or not at(i).count():
                continue
            if not upload(tagged(i, chooser)):
                continue
            s = now()
            if s.get("radios"):
                if pick(s):
                    return "added"
                why["reason"] = "the new resume was uploaded but could not be selected"
                return ""
            if s and not holds_current(s):
                why["reason"] = "the site still shows the older resume after the upload"
                continue
            left = [o for o in slot["old"] if not _same_file(o, name) and o.casefold() in {n.casefold() for n in (s.get("names") or [])}]
            if left and not select_only and not drop_old(s):
                why["reason"] = "the older resume could not be taken out of the form"
                return ""
            return "added" if left else "replaced"
        slot_now = now() or slot
        controls = [r for r in slot_now.get("removes") or [] if r["name"].casefold() in {o.casefold() for o in slot["old"]}]
        if select_only or not controls:
            why.setdefault("reason", "the site offers no way to replace the older resume")
            return ""
        if len(slot["old"]) > 1:
            why["reason"] = "the site holds several files there and it is not clear which one is the old resume, so none was removed"
            return ""
        if cb._stop_requested():
            why.update(stopped=True, reason="stopped")
            return ""
        for r in controls:
            state.old_resume["removed"] = True
            at(r["i"]).click(timeout=4000)
            if not gone(r["name"]):
                state.old_resume["removed"] = False
                why["reason"] = "the older resume could not be removed"
                return ""
        end, d = time.monotonic() + SHOW_MS / 1000, None
        while d is None and time.monotonic() < end:
            d = next((x for x in cb._collect(scope) if x.get("kind") == "file" and cb.intent(x) == "resume" and not x.get("disabled")), None)
            if d is None:
                page.wait_for_timeout(250)
        if d is None:
            why["reason"] = "the older resume was removed and the site then offered no upload"
            return ""
        if not upload(d):
            why["reason"] = "the older resume was removed and the new one did not attach: " + why.get("reason", "")
            return ""
        s = now()
        if s and not holds_current(s):
            why["reason"] = "the older resume was removed and the page does not show the new one"
            return ""
        state.old_resume["removed"] = False
        return "removed_and_uploaded"
    except Exception as e:  # noqa: BLE001
        why.setdefault("reason", f"the resume box did not respond ({type(e).__name__})")
        return ""
