"""Open the bundled Chromium as a NORMAL browser (no automation flags, so Google sign-in works) on the platform's
profile dir so the USER can log in. Cookies stay in .profiles/<platform>; the hub never sees credentials.

The window closes by itself a few seconds after the sign-in cookie appears (LinkedIn, Naukri); for other sites, or if
you prefer, just close the window. The run fails with a clear message if Chrome cannot start (e.g. a locked profile)."""
import contextlib, os, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_runtime  # noqa: E402
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", browser_runtime.subprocess_browsers_path(ROOT))
URLS = {"naukri": "https://www.naukri.com/nlogin/login", "indeed": "https://secure.indeed.com/auth?hl=en_IN&co=IN",
        "linkedin": "https://www.linkedin.com/login"}
# Cookies that only exist once you are signed in (any one is enough). Indeed sets PPID (its login passport) after
# every sign-in method; Naukri's nauk_at lives one hour and is renewed from the one-year nauk_rt.
SIGNED_IN = {"linkedin": ("li_at",), "naukri": ("nauk_at", "nauk_rt"), "indeed": ("PPID", "SHOE")}
DOMAIN = {"linkedin": "linkedin.com", "naukri": "naukri.com", "indeed": "indeed.com"}
KEEP_DAYS = 180  # how long keep_session() lets a "until the browser closes" cookie live on disk; the site can end it sooner
WAIT_MAX = 15 * 60
CHROME_EPOCH = 11644473600  # Chrome stores times as microseconds since 1601-01-01


def in_container() -> bool:
    if os.environ.get("JOBHUB_CHROME_SANDBOX") == "1":
        return False
    return Path("/.dockerenv").exists() or os.environ.get("JOBHUB_TRUST_PROXY") == "1"


def _cookie_dbs(profile: Path) -> list[Path]:
    return [db for db in (profile / "Default" / "Network" / "Cookies", profile / "Default" / "Cookies") if db.exists()]


def cookie_state(profile: Path, name, since: float = 0) -> str:
    """Is any of `name` (a name or tuple of names) stored and not expired? -> "yes", "no", or "unreadable" when the
    cookie store cannot be read right now (a browser is writing to it): that says nothing about the sign-in. With
    `since` (unix time) the cookie must also have been written after it, so an old session is not a new sign-in."""
    names = (name,) if isinstance(name, str) else tuple(name)
    now_c = int((time.time() + CHROME_EPOCH) * 1_000_000)
    since_c = int((since + CHROME_EPOCH) * 1_000_000) if since else 0
    q = (f"SELECT 1 FROM cookies WHERE name IN ({','.join('?' * len(names))}) AND (expires_utc=0 OR expires_utc>?) "
         "AND MAX(creation_utc, last_update_utc)>=? LIMIT 1")
    unreadable = False
    for db in _cookie_dbs(profile):
        for attempt in range(3):
            tmp = Path(tempfile.mkdtemp(prefix="ck-")) / "c.db"
            try:
                shutil.copyfile(db, tmp)  # Chrome keeps the live file locked
                for suffix in ("-journal", "-wal"):  # without it a copy made during a write looks damaged
                    if db.with_name(db.name + suffix).exists():
                        shutil.copyfile(db.with_name(db.name + suffix), tmp.with_name(tmp.name + suffix))
                con = sqlite3.connect(tmp)
                try:
                    if con.execute(q, (*names, now_c, since_c)).fetchone() is not None:
                        return "yes"
                finally:
                    con.close()
                break
            except (OSError, sqlite3.Error):
                if attempt == 2:
                    unreadable = True
                else:
                    time.sleep(0.2)
            finally:
                shutil.rmtree(tmp.parent, ignore_errors=True)
    return "unreadable" if unreadable else "no"


def has_cookie(profile: Path, name, since: float = 0) -> bool:
    return cookie_state(profile, name, since) == "yes"


def keep_session(platform: str, profile: Path | None = None) -> int:
    """Keep a sign-in made without "stay signed in". Such cookies are stored as "until the browser closes" and Chrome
    deletes them the next time it opens the profile, so the owner had to sign in again for every run. Call this after a
    browser closed and before one opens. Only the site's own cookies, only while a sign-in is stored, and never while a
    browser uses the profile. The site still decides how long the session is valid. -> cookies kept."""
    names, domain = SIGNED_IN.get(platform), DOMAIN.get(platform)
    d = Path(profile) if profile is not None else ROOT / ".profiles" / platform
    if not names or not _cookie_dbs(d) or not has_cookie(d, names):
        return 0
    import core
    kept = 0
    try:
        with core.profile_lock(d.resolve(), timeout=2):
            if str(d.resolve()) in core._active_browser_profile_dirs():
                return 0
            until = int((time.time() + KEEP_DAYS * 86400 + CHROME_EPOCH) * 1_000_000)
            for db in _cookie_dbs(d):
                con = sqlite3.connect(db, timeout=0.5)
                try:
                    with con:
                        kept += con.execute(
                            "UPDATE cookies SET expires_utc=?, has_expires=1, is_persistent=1 "
                            "WHERE is_persistent=0 AND (host_key=? OR host_key LIKE ?)",
                            (until, domain, "%." + domain)).rowcount
                finally:
                    con.close()
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        print(f"note: could not keep the {platform} session: {type(exc).__name__}", flush=True)
    return kept


def saved(profile: Path) -> bool:
    return profile.exists() and any(profile.rglob("Cookies"))


LOGIN_BLOCK_REASONS = (
    "link or refresh",
    "refresh your ",
    "needs an account / login",
    "sign in",
    "log in",
    "login required",
    "session expired",
)


def _clear_login_block(platform: str) -> None:
    """Clear a stale login-reason cooldown and cached session_check entry after a fresh sign-in.
    Non-login cooldowns (rate limit, captcha, manual pause) are left untouched."""
    sys.path.insert(0, str(ROOT / "hub"))
    import core
    with core.db() as db:
        row = db.execute("SELECT reason FROM platform_state WHERE platform=?", (platform,)).fetchone()
        reason = (row[0] or "").strip().lower() if row else ""
        if row and (reason == "login" or any(tok in reason for tok in LOGIN_BLOCK_REASONS)):
            db.execute("DELETE FROM platform_state WHERE platform=?", (platform,))
            print(f"cleared stale {platform} sign-in cooldown", flush=True)
        db.execute("DELETE FROM kv WHERE key=?", (f"session_check:{platform}",))


def _ctx_signed_in(ctx, names, site="") -> set[tuple[str, str]]:
    """Return unexpired matching `(name, value)` auth cookies from a live Playwright context."""
    if not names:
        return set()
    now = time.time()
    out: set[tuple[str, str]] = set()
    try:
        for c in (ctx.cookies([site]) if site else ctx.cookies()):
            name = c.get("name")
            if name not in names:
                continue
            exp = c.get("expires")
            if isinstance(exp, (int, float)) and exp > 0 and exp <= now:
                continue
            val = str(c.get("value") or "")
            if val:
                out.add((name, val))
    except Exception:  # noqa: BLE001
        return set()
    return out


def _finish_login_success(platform: str) -> None:
    print("login session saved", flush=True)
    try:
        keep_session(platform)
        _clear_login_block(platform)
        # One store per sign-in: an exported copy of the cookies only goes stale, and two browsers then compete.
        (ROOT / ".profiles" / f"{platform}_state.json").unlink(missing_ok=True)
    except Exception as e:
        print(f"note: could not finish saving the sign-in: {type(e).__name__}", flush=True)
    try:
        import session_check
        session_check.record_sign_in(platform)
    except Exception as e:
        print(f"note: could not record the sign-in: {type(e).__name__}", flush=True)


def _page_state(page, platform: str, visit: bool = False) -> str:
    """session_check's verdict on the page in the open sign-in window ("ok", "expired", "challenge", "unknown").
    visit=True first opens the page only a signed-in user can see."""
    import session_check
    try:
        status = None
        if visit:
            resp = page.goto(session_check.SIGNED_IN_PAGE[platform], wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(2500)  # client-side redirects to the login page
            status = resp.status if resp else None
        return session_check.classify(platform, {"url": page.url, "status": status, "title": page.title()})[0]
    except Exception:  # noqa: BLE001 - mid-navigation, a timeout, a closed page: not known
        return "unknown"


def run_inapp(platform: str) -> int:
    """Open the platform login inside Playwright + `remote_view` so the mobile APK never needs VNC."""
    sys.path.insert(0, str(ROOT / "hub"))
    import attention
    import remote_view
    from playwright.sync_api import sync_playwright

    d = ROOT / ".profiles" / platform
    d.mkdir(parents=True, exist_ok=True)
    keep_session(platform, d)
    names = tuple(SIGNED_IN.get(platform) or ())
    run_id = os.environ.get("JOBHUB_RUN_ID", "").strip()
    rid = attention.request(
        "login",
        platform,
        URLS[platform],
        f"Sign in to {platform} directly inside the app with an email or phone and a password. Google sign-in does not work in this window.",
        run_id=run_id,
        notify=False,
    )
    signed_in = False
    still_valid = False  # the saved session works, so the site has no new cookie to give
    ctx = None
    started = time.time()
    try:
        with sync_playwright() as p:
            exe = browser_runtime.executable(p)
            args = browser_runtime.launch_args(platform, base=("--password-store=basic",))
            if in_container():
                args = [*args, "--no-sandbox", "--test-type"]
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(d),
                executable_path=exe,
                headless=not bool(os.environ.get("DISPLAY")),
                args=list(args),
                viewport={"width": 1280, "height": 880},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            initial = _ctx_signed_in(ctx, names, URLS[platform])
            started = time.time()
            # A signed-in user is never shown the sign-in form again, so waiting for a new cookie would end in
            # "sign-in could not be confirmed" although the account works.
            first = _page_state(page, platform, visit=True) if initial else "expired"
            if first == "ok":
                still_valid = True
                print(f"you are already signed in to {platform}; the saved session works", flush=True)
            elif first != "challenge":  # the site's own check is already on screen: leave it there for the owner
                try:
                    page.goto(URLS[platform], wait_until="domcontentloaded", timeout=30_000)
                except Exception as exc:  # noqa: BLE001 - still show frame / allow reload in RemoteView
                    print(f"note: initial navigation warning: {type(exc).__name__}", flush=True)
            t0 = time.time()
            seen_at = None
            with (contextlib.nullcontext() if still_valid else remote_view.session(rid, page)) as tick:
                while not still_valid and time.time() - t0 < WAIT_MAX:
                    active = tick()
                    row = attention.get(rid)
                    status = (row or {}).get("status")
                    if status not in ("open", "done"):
                        break
                    cur = _ctx_signed_in(ctx, names, URLS[platform])
                    fresh = cur - initial
                    if status == "done":  # the owner says it is finished: a new cookie or the signed-in page proves it
                        still_valid = bool(cur) and not fresh and _page_state(page, platform, visit=True) == "ok"
                        signed_in = bool(fresh)
                        break
                    if not fresh and cur and _page_state(page, platform) == "ok":
                        still_valid = True
                        break
                    if not fresh:
                        seen_at = None
                    if fresh and seen_at is None:
                        seen_at = time.time()
                        print(f"signed in to {platform} - saving the session", flush=True)
                    if seen_at is not None and time.time() - seen_at >= 2.5:
                        signed_in = True
                        break
                    # tick.nap keeps serving the app while it waits
                    getattr(tick, "nap", time.sleep)(remote_view.ACTIVE_NAP_SEC if active else 1.0)
            # Closing the context writes the cookies to the profile.
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
            ctx = None
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: in-app sign-in browser failed: {type(exc).__name__}", flush=True)
        signed_in = still_valid = False
    finally:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
        if signed_in and not has_cookie(d, names, since=started):
            signed_in = False
        signed_in = signed_in or still_valid
        row = attention.get(rid)
        if row and row.get("status") == "open":
            if not attention.resolve(rid, "done" if signed_in else "expired"):
                signed_in = False
        elif not row or row.get("status") != "done":
            signed_in = False

    if not signed_in:
        print(f"ERROR: no new sign-in confirmed for {platform}. Try again.", flush=True)
        return 1
    if not saved(d):
        print("ERROR: no login session was saved. Try again.", flush=True)
        return 1
    _finish_login_success(platform)
    return 0


def _saved_session_works(platform: str) -> bool:
    try:
        import session_check
        return session_check.check(platform, force=True)["state"] == "ok"
    except Exception:  # noqa: BLE001 - not proven
        return False


def main(platform: str, *, inapp: bool = False) -> int:
    if inapp:
        return run_inapp(platform)
    import browser_runtime
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = browser_runtime.executable(p)
    d = ROOT / ".profiles" / platform
    d.mkdir(parents=True, exist_ok=True)
    keep_session(platform, d)
    print(f"Log in to {platform} in the window; it closes by itself once you are signed in.", flush=True)
    t0 = time.time()
    args = [exe, f"--user-data-dir={d}", "--password-store=basic", "--no-first-run",
            "--no-default-browser-check", "--window-position=0,0", "--window-size=1280,880", "--new-window"]
    args += browser_runtime.launch_args(platform, base=())
    if in_container():
        # Docker's default seccomp profile blocks the user namespaces Chrome's sandbox needs, so Chrome aborts with
        # "No usable sandbox" and the remote browser shows an empty desktop. The container is the isolation boundary
        # here (same default Playwright uses when it launches Chromium).
        args += ["--no-sandbox", "--test-type"]
    proc = subprocess.Popen(args + [URLS[platform]], stdin=subprocess.DEVNULL)
    cookie, seen_at = SIGNED_IN.get(platform), None
    if cookie and has_cookie(d, cookie):
        print(f"you are already signed in to {platform}; sign in again in the window to refresh the session, "
              "or close it", flush=True)
    start_c = t0 - 2  # only a cookie written during THIS window counts as signing in (an old one closed it at once)
    while proc.poll() is None and time.time() - t0 < WAIT_MAX:
        time.sleep(2)
        if cookie and seen_at is None and has_cookie(d, cookie, since=start_c):
            seen_at = time.time()
            print(f"signed in to {platform} - saving the session", flush=True)
        if seen_at and time.time() - seen_at > 8:  # let Chrome flush the cookie store, then close the window
            proc.terminate()
            break
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    if time.time() - t0 < 5 and (proc.returncode not in (0, None) or not saved(d)):
        # An old saved session must not hide a crash: before, a Chrome abort still reported success.
        print("ERROR: Chrome closed immediately - the browser profile may be locked or the display is not running. "
              "Try again; if it repeats, check hub_status.chromium_installed.", flush=True)
        return 1
    if cookie and not has_cookie(d, cookie, since=start_c) and not (
            has_cookie(d, cookie) and _saved_session_works(platform)):  # closed without signing in: is the old one valid?
        print(f"ERROR: no new sign-in confirmed for {platform}. Sign in again in the browser window.", flush=True)
        return 1
    if not saved(d):
        print("ERROR: no login session was saved (window closed before signing in?). Try again.", flush=True)
        return 1
    _finish_login_success(platform)
    return 0


if __name__ == "__main__":
    _args = sys.argv[1:]
    _inapp = "--inapp" in _args
    _pl = next((a for a in _args if a != "--inapp"), "")
    sys.exit(main(_pl, inapp=_inapp))
