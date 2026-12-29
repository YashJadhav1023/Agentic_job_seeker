"""Open the bundled Chromium as a NORMAL browser (no automation flags, so Google sign-in works) on the platform's
profile dir so the USER can log in. Cookies stay in .profiles/<platform>; the hub never sees credentials.

The window closes by itself a few seconds after the sign-in cookie appears (LinkedIn, Naukri); for other sites, or if
you prefer, just close the window. The run fails with a clear message if Chrome cannot start (e.g. a locked profile)."""
import os, shutil, sqlite3, subprocess, sys, tempfile, time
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
WAIT_MAX = 15 * 60
CHROME_EPOCH = 11644473600  # Chrome stores times as microseconds since 1601-01-01


def in_container() -> bool:
    if os.environ.get("JOBHUB_CHROME_SANDBOX") == "1":
        return False
    return Path("/.dockerenv").exists() or os.environ.get("JOBHUB_TRUST_PROXY") == "1"


def has_cookie(profile: Path, name, since: float = 0) -> bool:
    """True if any of `name` (a name or tuple of names) is stored and not expired. With `since` (unix time) the cookie
    must also have been written after it, so an old session does not count as a new sign-in."""
    names = (name,) if isinstance(name, str) else tuple(name)
    now_c = int((time.time() + CHROME_EPOCH) * 1_000_000)
    since_c = int((since + CHROME_EPOCH) * 1_000_000) if since else 0
    q = (f"SELECT 1 FROM cookies WHERE name IN ({','.join('?' * len(names))}) AND (expires_utc=0 OR expires_utc>?) "
         "AND MAX(creation_utc, last_update_utc)>=? LIMIT 1")
    for db in (profile / "Default" / "Network" / "Cookies", profile / "Default" / "Cookies"):
        if not db.exists():
            continue
        tmp = Path(tempfile.mkdtemp(prefix="ck-")) / "c.db"
        try:
            shutil.copyfile(db, tmp)  # Chrome keeps the live file locked
            con = sqlite3.connect(tmp)
            try:
                if con.execute(q, (*names, now_c, since_c)).fetchone() is not None:
                    return True
            finally:
                con.close()
        except (OSError, sqlite3.Error):
            continue
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    return False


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
        _clear_login_block(platform)
    except Exception as e:
        print(f"note: could not clear sign-in cooldown: {e}", flush=True)
    try:
        sys.path.insert(0, str(ROOT / "hub"))
        import obscura_client
        state_file = ROOT / ".profiles" / f"{platform}_state.json"
        if state_file.exists():
            state_file.unlink()
        obscura_client.get_storage_state_path(platform)
        print("obscura session bridge updated", flush=True)
    except Exception as e:
        print(f"note: could not update obscura session bridge: {e}", flush=True)


def run_inapp(platform: str) -> int:
    """Open the platform login inside Playwright + `remote_view` so the mobile APK never needs VNC."""
    sys.path.insert(0, str(ROOT / "hub"))
    import attention
    import remote_view
    from playwright.sync_api import sync_playwright

    d = ROOT / ".profiles" / platform
    d.mkdir(parents=True, exist_ok=True)
    names = tuple(SIGNED_IN.get(platform) or ())
    run_id = os.environ.get("JOBHUB_RUN_ID", "").strip()
    rid = attention.request(
        "login",
        platform,
        URLS[platform],
        f"Sign in to {platform} directly inside the app.",
        run_id=run_id,
        notify=False,
    )
    signed_in = False
    ctx = None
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
            if initial:
                print(f"you are already signed in to {platform}; sign in again to refresh the session", flush=True)
            try:
                page.goto(URLS[platform], wait_until="domcontentloaded", timeout=30_000)
            except Exception as exc:  # noqa: BLE001 - still show frame / allow reload in RemoteView
                print(f"note: initial navigation warning: {type(exc).__name__}", flush=True)
            t0 = time.time()
            seen_at = None
            with remote_view.session(rid, page) as tick:
                while time.time() - t0 < WAIT_MAX:
                    active = tick()
                    row = attention.get(rid)
                    status = (row or {}).get("status")
                    if status not in ("open", "done"):
                        break
                    cur = _ctx_signed_in(ctx, names, URLS[platform])
                    fresh = cur - initial
                    if status == "done":
                        signed_in = bool(fresh)
                        break
                    if not fresh:
                        seen_at = None
                    if fresh and seen_at is None:
                        seen_at = time.time()
                        print(f"signed in to {platform} - saving the session", flush=True)
                    if seen_at is not None and time.time() - seen_at >= 2.5:
                        signed_in = True
                        break
                    time.sleep(remote_view.ACTIVE_POLL_SEC if active else 1.0)
            # Flush cookies cleanly by closing persistent context before checking/updating bridge.
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
            ctx = None
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: in-app sign-in browser failed: {type(exc).__name__}", flush=True)
        signed_in = False
    finally:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
        if signed_in and not has_cookie(d, names, since=started):
            signed_in = False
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


def main(platform: str, *, inapp: bool = False) -> int:
    if inapp:
        return run_inapp(platform)
    import browser_runtime
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = browser_runtime.executable(p)
    d = ROOT / ".profiles" / platform
    d.mkdir(parents=True, exist_ok=True)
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
    if cookie and not has_cookie(d, cookie, since=start_c):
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
