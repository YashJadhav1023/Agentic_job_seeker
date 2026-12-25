"""job-hub guard: title relevance + dry-run, driven by env set by the hub adapter."""
import os, re, sys, time

def _rx(name, default):
    v = os.getenv(name, default)
    return re.compile(v, re.I) if v else None

INCLUDE = _rx("JOBHUB_TITLE_INCLUDE", "")
EXCLUDE = _rx("JOBHUB_TITLE_EXCLUDE", "")
DRY_RUN = os.getenv("JOBHUB_DRY_RUN", "1") == "1"

def title_ok(title: str) -> bool:
    t = title or ""
    if EXCLUDE and EXCLUDE.search(t):
        return False
    return bool(INCLUDE.search(t)) if INCLUDE else True


import asyncio, pathlib

try:
    from playwright.async_api import TimeoutError as PlaywrightTimeout
except ImportError:  # helpers are also imported where playwright is absent
    class PlaywrightTimeout(Exception):
        pass

FIRST_LOAD_MS = 45000  # a cold Naukri homepage on the small server can take longer than the 10 s default

TRANSIENT_NETWORK_CODES = {"ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_ABORTED",
                           "ERR_CONNECTION_TIMED_OUT", "ERR_TIMED_OUT", "ERR_NETWORK_CHANGED",
                           "ERR_INTERNET_DISCONNECTED", "ERR_EMPTY_RESPONSE", "ERR_TEMPORARILY_THROTTLED",
                           "ERR_HTTP2_PROTOCOL_ERROR", "ERR_QUIC_PROTOCOL_ERROR", "ERR_CONNECTION_REFUSED"}


def _nav_error(exc):
    """ERR_* code from a Playwright navigation failure, 'PlaywrightTimeout' for a timeout, else None."""
    if isinstance(exc, PlaywrightTimeout):
        return "PlaywrightTimeout"
    m = re.search(r"net::(ERR_[A-Z0-9_]+)\b", str(exc))
    return m.group(1) if m else None


def _naukri_denied(card):
    """A hard HTTP denial is not an interactive login or a CAPTCHA. Stop the scanner."""
    att = _attention()
    saved = False
    if card and os.getenv("JOBHUB_HUB_DIR"):
        try:
            import core
            import naukri_routes
            saved = naukri_routes.save_for_review(card, core.load_profile())
        except Exception as exc:
            print(f"Could not save the Naukri job for review ({type(exc).__name__}).", flush=True)
    if not DRY_RUN and att is not None:
        att.pause_platform("naukri", "Naukri HTTP 403 Access Denied")
    print("Naukri returned HTTP 403 Access Denied. Stopping this board."
          + (" Open this posting on your phone from Review." if saved else ""), flush=True)
    raise SystemExit(3)


NAUKRI_LOGIN_BLOCKED = ("Naukri is blocking the server's browser at sign-in (HTTP/2 error). "
                        "Naukri is paused. Apply on Naukri yourself. Nothing was sent.")


def _naukri_login_blocked():
    """Naukri drops the connection on every sign-in page load: treat it as the site blocking us and stop."""
    att = _attention()
    reason = NAUKRI_LOGIN_BLOCKED
    try:
        import naukri_routes
        reason = naukri_routes.LOGIN_BLOCKED
    except Exception:  # noqa: BLE001 - outside the hub the local text is used
        pass
    if not DRY_RUN and att is not None and hasattr(att, "pause_platform"):
        att.pause_platform("naukri", reason)
    print(reason, flush=True)
    raise SystemExit(3)


async def safe_goto(page, url: str, *, wait_until: str = "domcontentloaded", timeout: int | None = None, attempts: int = 2,
                    naukri_card: dict | None = None):
    """Navigate with bounded retries for transient transport errors (e.g. ERR_HTTP2_PROTOCOL_ERROR) and timeouts."""
    attempts = max(1, attempts)
    last_exc = None
    last_code = None
    for attempt in range(attempts):
        try:
            kwargs = {"wait_until": wait_until}
            if timeout is not None:
                kwargs["timeout"] = timeout
            response = await page.goto(url, **kwargs)
            if getattr(response, "status", None) == 403 and re.match(r"^https://(?:www\.)?naukri\.com/", url, re.I):
                _naukri_denied(naukri_card)
            return response
        except Exception as exc:  # noqa: BLE001 - re-raised below unless it is a transient navigation failure
            code = _nav_error(exc)
            if not isinstance(exc, PlaywrightTimeout) and code not in TRANSIENT_NETWORK_CODES:
                raise
            last_exc, last_code = exc, code
            if attempt >= attempts - 1:
                break
            print(f"  ⚠ page load {code or 'transient error'}, retrying once", flush=True)
            if str(getattr(page, "url", "")).startswith("chrome-error://"):
                try:
                    await page.goto("about:blank", wait_until="load", timeout=2000)
                except Exception:  # noqa: BLE001 - best-effort clean slate before retrying
                    pass
                await page.wait_for_timeout(1000)
    if last_code and str(last_code).startswith("ERR_"):
        raise RuntimeError(f"Page navigation failed ({last_code}) for {url}; try again shortly") from last_exc
    if last_exc is not None:
        raise last_exc


def PROFILE_DIR(platform: str) -> str:
    base = pathlib.Path(os.getenv("JOBHUB_PROFILES", str(pathlib.Path.home() / "Personal/job-hub/.profiles")))
    p = base / platform
    p.mkdir(parents=True, exist_ok=True)
    return str(p)

HEADLESS = os.getenv("JOBHUB_HEADLESS", "1") == "1"


async def single_page(context):
    """Reuse the tab a persistent context already opens (new_page() would add a 2nd tab) and auto-close any
    tab/popup a site opens later (e.g. 'apply on company site'), so the run stays on one page."""
    page = context.pages[0] if context.pages else await context.new_page()

    def _close(p):
        if p is not page:
            print(f"  🗙 closed extra tab: {p.url[:80]}", flush=True)
            asyncio.ensure_future(p.close())
    context.on("page", _close)
    return page


# One evaluate() call fills EVERY empty field at once. React-safe: uses the native value setter and fires
# input/change events so the site's form state picks the values up.
_FILL_JS = r"""
(cfg) => {
  const {rules, cover, selectPrefs} = cfg;
  const labelOf = (el) => {
    const parts = [];
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) parts.push(l.innerText); }
    const wrap = el.closest('label'); if (wrap) parts.push(wrap.innerText);
    parts.push(el.getAttribute('aria-label') || '', el.placeholder || '', el.name || '');
    return parts.join(' ').toLowerCase();
  };
  const setVal = (el, v) => {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
                : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
    for (const t of ['input', 'change', 'blur']) el.dispatchEvent(new Event(t, {bubbles: true}));
  };
  const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const filled = [];
  for (const el of document.querySelectorAll("input[type='text'], input[type='number'], input[type='tel'], input:not([type])")) {
    if (!visible(el) || el.disabled || el.readOnly || el.value) continue;
    const lab = labelOf(el);
    const hit = rules.find(([keys, val]) => val && keys.some(k => lab.includes(k)));
    if (hit) { setVal(el, hit[1]); filled.push(lab.trim().slice(0, 40) || '(field)'); }
  }
  if (cover) {
    const ta = [...document.querySelectorAll('textarea')].find(t => visible(t) && !t.value);
    if (ta) { setVal(ta, cover); filled.push('cover letter'); }
  }
  for (const sel of document.querySelectorAll('select')) {
    if (!visible(sel) || sel.selectedIndex > 0) continue;
    const lab = labelOf(sel);
    const hit = rules.find(([keys, val]) => val && keys.some(k => lab.includes(k)));
    let opt = null;
    if (hit) {
      const target = hit[1].trim().toLowerCase();
      const opts = [...sel.options].filter(o => o.value !== '' && !o.disabled);
      opt = opts.find(o => o.text.trim().toLowerCase() === target)
         || opts.find(o => target && o.text.trim().toLowerCase().includes(target));
    } else if (selectPrefs.length) {
      opt = [...sel.options].find(o => selectPrefs.includes(o.text.trim().toLowerCase()));
    }
    if (opt) { setVal(sel, opt.value); filled.push('select: ' + opt.text.trim()); }
  }
  return filled;
}
"""


async def fill_all(target, rules, cover=None, select_prefs=()):
    """rules: [([keywords...], value), ...] - first keyword hit with a non-empty value wins."""
    try:
        clean_rules = [[list(k), "" if v is None else str(v).strip()] for k, v in rules]
        clean_prefs = [str(p).strip().lower() for p in (select_prefs or ()) if str(p).strip()]
        filled = await target.evaluate(_FILL_JS, {"rules": clean_rules, "cover": cover, "selectPrefs": clean_prefs})
        if filled:
            print(f"  ✍️  filled {len(filled)} fields at once: {', '.join(filled)}", flush=True)
        return filled
    except Exception as e:
        print(f"  ⚠️ Form fill error: {e}", flush=True)
        return []


async def wait_for_login(page, url, is_logged_in, timeout=600):
    """Open url; if not logged in, ask the USER to log in in the visible window (phone notification with a link to the
    remote browser when the hub's human help is on) and wait. Headless runs cannot be logged into: they stop at once."""
    try:
        await safe_goto(page, url, wait_until="domcontentloaded", timeout=FIRST_LOAD_MS, attempts=2)
    except RuntimeError as exc:
        if "ERR_HTTP2_PROTOCOL_ERROR" not in str(exc) or not re.match(r"^https://(?:www\.)?naukri\.com/", url, re.I):
            raise
        _naukri_login_blocked()
    await page.wait_for_timeout(3000)
    if not is_logged_in(page.url):
        if HEADLESS:
            raise RuntimeError("saved session expired or missing - run login_platform, then re-run apply_jobs")
        site = re.sub(r"^www\.|\..*$", "", re.sub(r"^https?://", "", url)).capitalize() or "the site"

        async def logged_in():
            return is_logged_in(page.url)
        if not await wait_for_human(page, site, "login", f"{site} asks you to sign in again", logged_in):
            waited = 0
            print("🔐 Not logged in. Log in manually in the Chrome window (Google/OTP are fine); waiting...", flush=True)
            while not is_logged_in(page.url):
                if waited >= timeout:
                    raise RuntimeError("login timeout - run login_platform first")
                await asyncio.sleep(5); waited += 5
    print("✅ Logged-in session found", flush=True)


# ---------------------------------------------------------------- application confirmation (no false "applied")
# A click on Apply is NOT an application: Naukri may open a questionnaire, send you to the company site, or reject it.
# A job counts as applied only when a confirmation shows up that was not on the page before the click.
APPLIED_RX = re.compile(r"successfully applied|applied successfully|you have (?:already )?applied|already applied|"
                        r"application (?:has been |was )?(?:sent|submitted|received)|applied to\b", re.I)
EXTERNAL_RX = re.compile(r"(?:apply|continue|view) (?:on|at|in) (?:the )?(?:company|employer|recruiter)(?:'s)? (?:site|website|page)|"
                         r"company site", re.I)


def new_text(before: str, after: str) -> str:
    """Lines present in `after` that were not in `before` (the page's reaction to our click)."""
    seen = {ln.strip() for ln in (before or "").splitlines()}
    return "\n".join(ln.strip() for ln in (after or "").splitlines() if ln.strip() and ln.strip() not in seen)


def confirmed_applied(before: str, after: str, url_after: str = "", applied_marker: bool = False) -> bool:
    """True when the page shows a NEW confirmation after the click. JD text that merely contains 'applied' does not count
    because it was already there before the click."""
    if applied_marker:
        return True
    if re.search(r"applyconfirm|saveapply|/myapply/|applied=true|success", url_after or "", re.I):
        return True
    return bool(APPLIED_RX.search(new_text(before, after)))


def external_only(button_texts) -> bool:
    """The job can only be applied to on the company's own site (nothing we can submit on this platform)."""
    texts = [(t or "").strip().lower() for t in button_texts]
    plain_apply = any(t in ("apply", "apply now", "easy apply") for t in texts)
    return any(EXTERNAL_RX.search(t) for t in texts) and not plain_apply


# ---------------------------------------------------------------- human help (login / "are you human" checks)
# The bot never tries to get past such a check itself: it asks the user (phone notification with a link to the remote
# browser that shows this very window), waits while the user finishes the step, then carries on.
HUMAN_CHECK_RX = re.compile(r"let us know you(?:'|’)?re human|verify (?:that )?you are (?:a )?human|are you a robot|"
                            r"press (?:&|and) hold|checking your browser|security check|^access denied", re.I | re.M)
NAUKRI_LOGIN_RX = re.compile(r"/nlogin/|login\.naukri\.com", re.I)


def human_check(text: str) -> bool:
    return bool(HUMAN_CHECK_RX.search((text or "")[:3000]))


def _attention():
    hub = os.getenv("JOBHUB_HUB_DIR", "")
    if hub and hub not in sys.path:
        sys.path.insert(0, hub)
    try:
        import attention
        return attention
    except Exception:  # noqa: BLE001 - outside the hub (plain upstream use): no human help
        return None


async def wait_for_human(page, site: str, kind: str, reason: str, is_clear, job: str = "", poll: float = 5.0) -> bool:
    """Ask the user for help and wait until `await is_clear()` is True. False when help is off/unavailable or times out."""
    att = _attention()
    if att is None or HEADLESS or not att.available():
        return False
    rid = att.request(kind, site, page.url, reason, job)
    print(f"  🙋 {site}: {reason}. Notification sent (request #{rid}); waiting for you in the remote browser...", flush=True)
    while True:
        r = att.get(rid)
        if not r or r["status"] in ("skipped", "expired"):
            print(f"  ⌛ no help in time for request #{rid}, moving on", flush=True)
            if hasattr(att, "pause_platform") and not DRY_RUN and att.pause_platform(site.lower(), f"{site} {kind} not answered"):
                print(f"  🛑 {site} paused on cooldown; stopping run (unanswered check #{rid})", flush=True)
            raise SystemExit(3)
        try:
            if await is_clear():
                att.resolve(rid, "done")
                print(f"  ✅ thanks, continuing (request #{rid})", flush=True)
                return True
        except Exception:  # noqa: BLE001 - the page navigates while the user works in it
            pass
        if r["status"] == "done":  # you tapped "done" in the app: trust it even if the page check lags
            print(f"  ✅ you marked it done, continuing (request #{rid})", flush=True)
            return True
        if time.time() >= r["expires"]:
            att.resolve(rid, "expired")
            if hasattr(att, "pause_platform") and not DRY_RUN and att.pause_platform(site.lower(), f"{site} {kind} not answered"):
                print(f"  🛑 {site} paused on cooldown; stopping run (unanswered check #{rid})", flush=True)
            raise SystemExit(3)
        await asyncio.sleep(poll)


def unique_cards(rows: list) -> list:
    """Cards read from a results page -> [{title,url,company,location}] with a URL, first occurrence only."""
    out, seen = [], set()
    for r in rows:
        u = (r.get("url") or "").split("?")[0]
        if not u or u in seen or not (r.get("title") or "").strip():
            continue
        seen.add(u)
        out.append({"title": r["title"].strip(), "url": r["url"], "company": (r.get("company") or "").strip(),
                    "location": (r.get("location") or "").strip()})
    return out
