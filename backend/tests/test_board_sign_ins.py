"""LinkedIn, Naukri and Indeed sign-ins: a working one is kept, trouble is never shown as "signed out", one reminder is
sent when a site ended it, and waiting jobs continue after a new sign-in. Synthetic cookies and fake pages only."""
import json
import sqlite3
import threading
import time
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

import attention
import autopilot
import core
import login_helper
import obscura_client
import remote_view
import scheduler
import selected_apply
import server
import session_check

NAMES = {"linkedin": "li_at", "naukri": "nauk_rt", "indeed": "PPID"}
FEED = "https://www.linkedin.com/feed/"
LOGIN = "https://www.linkedin.com/uas/login?session_redirect=%2Ffeed%2F"


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(login_helper, "ROOT", tmp_path)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    return tmp_path


@pytest.fixture
def pushes(monkeypatch):
    import notify
    sent = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: sent.append(f"{title}. {text}") or True)
    return sent


def chrome_time(t):
    return int((t + login_helper.CHROME_EPOCH) * 1_000_000)


def store(root, platform="linkedin", written=None, *, session=False, host=None):
    db = root / ".profiles" / platform / "Default" / "Cookies"
    db.parent.mkdir(parents=True, exist_ok=True)
    written = time.time() - 3600 if written is None else written
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS cookies(host_key TEXT, name TEXT, value TEXT, expires_utc INTEGER, creation_utc INTEGER, "
                "last_update_utc INTEGER, has_expires INTEGER, is_persistent INTEGER)")
    con.execute("INSERT INTO cookies VALUES(?,?,?,?,?,?,?,?)",
                (host or f".www.{session_check.HOST[platform]}", NAMES[platform], "fixture-secret",
                 0 if session else chrome_time(time.time() + 86400), chrome_time(written), chrome_time(written),
                 int(not session), int(not session)))
    con.commit()
    con.close()
    return db


def opens(*urls, status=200, title=""):
    seen = []

    def open_page(platform, target):
        seen.append(target)
        return {"url": urls[min(len(seen), len(urls)) - 1], "status": status, "title": title}
    open_page.seen = seen
    return open_page


def row(platform, **kw):
    return next(r for r in session_check.board_accounts(**kw) if r["host"] == session_check.HOST[platform])


# ------------------------------------------------------------ the check
def test_one_stray_redirect_is_not_a_signed_out_account(root):
    store(root)
    fake = opens(LOGIN, FEED)
    assert session_check.check("linkedin", open_page=fake)["state"] == "ok" and len(fake.seen) == 2


@pytest.mark.parametrize("platform,seen,state", [
    ("linkedin", {"url": "https://www.linkedin.com/checkpoint/challenge/x"}, "challenge"),
    ("linkedin", {"url": "https://www.linkedin.com/checkpoint/lg/login-submit"}, "expired"),
    ("linkedin", {"url": "https://www.linkedin.com/"}, "unknown"),  # the public home page
    ("linkedin", {"url": FEED, "title": "Security Verification"}, "challenge"),
    ("naukri", {"url": "https://www.naukri.com/mnjuser/homepage", "title": "Access Denied"}, "unknown"),
    ("indeed", {"url": "https://secure.indeed.com/auth?continue=x"}, "expired"),
    ("indeed", {"url": "https://secure.indeed.com/settings/account", "status": 200}, "ok"),
    ("indeed", {"url": "https://secure.indeed.com/settings", "status": 403, "title": "Just a moment..."}, "challenge"),
    ("indeed", {"url": "https://in.indeed.com/"}, "unknown"),
])
def test_only_the_sites_own_answer_decides(platform, seen, state):
    assert session_check.classify(platform, seen)[0] == state


def test_unreadable_cookies_are_not_a_missing_sign_in(root, monkeypatch, pushes):
    store(root).write_bytes(b"half written by a running browser")
    monkeypatch.setattr(login_helper.time, "sleep", lambda s: None)
    assert session_check.check("linkedin", open_page=opens(FEED))["state"] == "unknown"
    assert session_check.ensure("linkedin", {}, open_page=opens(FEED)) is True and pushes == []
    assert row("linkedin")["state"] == "unknown"


def test_network_trouble_keeps_the_proven_state(root, pushes):
    store(root)
    t = time.time()
    session_check.check("linkedin", open_page=opens(FEED), now=lambda: t)

    def down(*a):
        raise TimeoutError
    assert session_check.check("linkedin", open_page=down, now=lambda: t + 7 * 3600)["state"] == "unknown"
    r = row("linkedin", now=lambda: t + 7 * 3600)
    assert r["state"] == "signed_in" and "could not reach LinkedIn" in r["detail"] and pushes == []


def test_one_reminder_per_ended_sign_in_and_no_empty_window(root, pushes):
    store(root)
    t = [time.time()]
    for _ in range(4):
        assert session_check.ensure("linkedin", {}, open_page=opens(LOGIN), now=lambda: t[0]) is False
        t[0] += 7 * 3600
    assert len(pushes) == 1 and "Only you can renew it" in pushes[0]
    assert attention.pending() == []  # no browser waits, so no request may offer one
    session_check.record_sign_in("linkedin", now=lambda: t[0])
    assert session_check.ensure("linkedin", {}, open_page=opens(LOGIN), now=lambda: t[0] + 60) is False
    assert len(pushes) == 2  # a later expiry is new


# ------------------------------------------------------------ what the app shows
def test_rows_need_evidence_and_never_leak(root):
    store(root, "naukri")
    store(root, "indeed")
    rows = {r["label"]: r for r in session_check.board_accounts()}
    assert rows["LinkedIn"]["state"] == "needs_sign_in" and rows["LinkedIn"]["status"] == "pending"
    assert rows["Naukri"]["state"] == rows["Indeed"]["state"] == "saved"  # a cookie alone proves nothing
    session_check.record_sign_in("indeed")
    r = row("indeed")
    assert r["state"] == "signed_in" and r["last_signed_in"] and r["can_sign_in"] is True and r["kind"] == "board"
    assert row("indeed", now=lambda: time.time() + 9 * 86400)["state"] == "saved"
    text = json.dumps(session_check.board_accounts())
    assert not any(s in text for s in ("fixture-secret", *NAMES.values(), "SHOE", "nauk_at"))


def test_an_ended_session_is_not_linked_until_a_newer_sign_in(root):
    store(root)
    assert server._has_session("linkedin")
    session_check.check("linkedin", open_page=opens(LOGIN))
    assert not server._has_session("linkedin") and row("linkedin")["state"] == "needs_sign_in"
    store(root, written=time.time() + 5)  # signed in again in a window of a run
    assert server._has_session("linkedin") and row("linkedin")["state"] == "saved"


def test_a_check_from_the_version_before_is_kept(root):
    store(root)
    core.kv_set("session_check:linkedin", {"platform": "linkedin", "state": "ok", "checked_at": time.time() - 60, "fp": []})
    assert row("linkedin")["state"] == "signed_in" and row("linkedin")["last_checked"]


def test_removing_a_sign_in_forgets_everything(root, monkeypatch):
    store(root)
    old = root / ".profiles" / "linkedin_state.json"
    old.write_text("{}")
    session_check.record_sign_in("linkedin")
    monkeypatch.setattr(core, "running_conflict", lambda kind, *a: "login-1" if kind == "login-linkedin" else "")
    assert "error" in server.unlink_platform({"platform": "linkedin"}) and server._has_session("linkedin")
    monkeypatch.setattr(core, "running_conflict", lambda *a: "")
    assert server.unlink_platform({"platform": "linkedin"})["session_saved"] is False
    assert not old.exists() and row("linkedin")["state"] == "needs_sign_in" and row("linkedin")["last_signed_in"] == ""


# ------------------------------------------------------------ keeping the session
def test_session_cookies_of_the_site_are_kept(root):
    db = store(root, session=True)
    store(root, session=True, host=".tracker.example")
    store(root, session=True, host=".notlinkedin.com")
    assert login_helper.keep_session("linkedin") == 1
    con = sqlite3.connect(db)
    kept = {h: (p, e > chrome_time(time.time() + 86400)) for h, p, e in con.execute("SELECT host_key,is_persistent,expires_utc FROM cookies")}
    con.close()
    assert kept == {".www.linkedin.com": (1, True), ".tracker.example": (0, False), ".notlinkedin.com": (0, False)}


def test_a_profile_in_use_is_left_alone(root, monkeypatch):
    store(root, session=True)
    monkeypatch.setattr(core, "_active_browser_profile_dirs", lambda: {str((root / ".profiles" / "linkedin").resolve())})
    assert login_helper.keep_session("linkedin") == 0


def test_sign_in_survives_a_browser_restart(root, monkeypatch):
    """Real Chromium and a local page: Chrome drops "until the browser closes" cookies when it opens the profile again."""
    from conftest import _find_chrome
    from playwright.sync_api import sync_playwright
    exe = _find_chrome()
    if not exe:
        pytest.skip("no Chromium available")
    got = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            got.append((self.path, self.headers.get("Cookie") or ""))
            self.send_response(200)
            if self.path == "/login":
                self.send_header("Set-Cookie", "li_at=fixture; Path=/; HttpOnly")
            self.end_headers()
            self.wfile.write(b"<p>page</p>")

        def log_message(self, *a):
            pass
    web = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setitem(login_helper.DOMAIN, "linkedin", "127.0.0.1")
    d = root / ".profiles" / "linkedin"

    def visit(path):
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(str(d), executable_path=exe, headless=True, args=["--headless=new"])
            ctx.pages[0].goto(f"http://127.0.0.1:{web.server_port}{path}", timeout=120_000)
            ctx.close()
        return next(c for u, c in reversed(got) if u == path)
    try:
        visit("/login")
        if not login_helper.has_cookie(d, "li_at"):
            pytest.skip("this Chromium build does not store session cookies")
        assert login_helper.keep_session("linkedin") == 1
        assert "li_at=fixture" in visit("/feed")
    finally:
        web.shutdown()
        web.server_close()


def test_boards_never_use_a_second_browser_with_copied_cookies(root, monkeypatch):
    (root / ".profiles").mkdir()
    (root / ".profiles" / "naukri_state.json").write_text(json.dumps({"cookies": [{"name": "nauk_rt", "value": "old"}]}))
    monkeypatch.setattr(obscura_client, "ROOT", root)
    monkeypatch.setattr(obscura_client, "is_obscura_available", lambda: True)
    p = SimpleNamespace(chromium=SimpleNamespace(connect_over_cdp=lambda url: pytest.fail("a second browser was used")))
    assert obscura_client.sync_obscura_context(p, platform="naukri") is None


# ------------------------------------------------------------ signing in from the app
class Window:
    """The sign-in window. `signed_in` decides what the site answers; it never sets a new cookie for a valid session."""

    def __init__(self, monkeypatch, root, answers):
        import playwright.sync_api
        self.url, self.visits, self.answers, self.cookie = "about:blank", [], answers, "old"
        self.pages = [self]
        pw = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=lambda **kw: self))
        monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: nullcontext(pw))
        monkeypatch.setattr(login_helper.browser_runtime, "executable", lambda p: "test")
        monkeypatch.setattr(login_helper.time, "sleep", lambda s: None)
        monkeypatch.setattr(remote_view, "session", lambda *a: nullcontext(self.tick))

    def tick(self):
        return False

    def cookies(self, sites=None):
        return [{"name": "li_at", "value": self.cookie, "expires": -1}]

    def goto(self, url, **kw):
        self.visits.append(url)
        self.url = self.answers.get(url, url)
        return SimpleNamespace(status=200)

    def title(self):
        return ""

    def wait_for_timeout(self, ms):
        pass

    def close(self):
        pass


def test_already_signed_in_is_a_success_not_a_failed_sign_in(root, monkeypatch):
    store(root)
    win = Window(monkeypatch, root, {})
    assert login_helper.run_inapp("linkedin") == 0
    assert win.visits == [FEED] and row("linkedin")["state"] == "signed_in"
    assert attention.pending() == []


def test_done_without_a_working_session_is_not_a_sign_in(root, monkeypatch):
    store(root)
    win = Window(monkeypatch, root, {FEED: LOGIN})
    win.tick = lambda: attention.resolve(attention.pending()[0]["id"], "done") if attention.pending() else False
    assert login_helper.run_inapp("linkedin") == 1
    assert not row("linkedin")["last_signed_in"] and login_helper.has_cookie(root / ".profiles" / "linkedin", "li_at")


def test_finishing_the_sites_own_check_ends_the_wait(root, monkeypatch):
    store(root)
    win = Window(monkeypatch, root, {FEED: "https://www.linkedin.com/checkpoint/challenge/x"})

    def owner_solves_it():
        win.url = FEED
        return False
    win.tick = owner_solves_it
    assert login_helper.run_inapp("linkedin") == 0 and win.visits == [FEED]  # the check stayed on screen


def test_a_sign_in_ends_the_pause_and_drops_the_old_cookie_copy(root):
    store(root)
    old = root / ".profiles" / "linkedin_state.json"
    old.write_text("{}")
    autopilot.block_platform("linkedin", 24, "Your Linkedin sign-in has expired. Sign in again")
    login_helper._finish_login_success("linkedin")
    assert not autopilot.platform_blocked("linkedin") and not old.exists() and row("linkedin")["state"] == "signed_in"


# ------------------------------------------------------------ continuing, keeping alive
def add_task(state, result, url, dry=0):
    now = core.now_iso()
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,found_at,updated_at) VALUES('linkedin',?,?,?,'scored',80,?,?)",
                         (url, "Engineer", url[-2:], now, now)).lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES('b',?,'r','linkedin',?,?,?,'scored',?,?,?)", (jid, url, dry, state, now, now, json.dumps(result)))
    return jid


def test_waiting_jobs_continue_once_after_the_sign_in(root, monkeypatch):
    base = "https://www.linkedin.com/jobs/view/1000000"
    login = add_task("login_required", {"status": "login", "submission_attempted": False}, base + "01")
    paused = add_task("cancelled", {"reason": "Platform on cooldown", "submission_attempted": False}, base + "02")
    add_task("login_required", {"status": "login", "submission_attempted": True}, base + "03")
    add_task("login_required", {"status": "login", "submission_attempted": False}, base + "04", dry=1)
    profile = {"safety": {"dry_run_default": False}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    started = []
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: started.append((sorted(ids), dry)) or {"run_id": "r1"})
    assert session_check.resume_pending() == {} and started == []
    session_check.record_sign_in("linkedin")
    session_check.resume_pending()
    session_check.resume_pending()
    assert started == [([login, paused], False)]
    profile["safety"]["dry_run_default"] = True  # previews only: nothing may go live
    session_check.record_sign_in("linkedin")
    assert session_check.resume_pending() == {} and len(started) == 1


def test_a_run_skipped_for_the_sign_in_continues_with_ready_jobs(root, monkeypatch, pushes):
    store(root)
    monkeypatch.setattr(session_check, "_open_page", opens(LOGIN))
    now = core.now_iso()
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,found_at,updated_at) VALUES('linkedin',?,'Engineer','X','scored',80,?,?)",
                         ("https://www.linkedin.com/jobs/view/123456789", now, now)).lastrowid
    profile = {"safety": {"dry_run_default": False}, "autopilot": {}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    assert autopilot.apply_platform(profile, autopilot.cfg(profile), "linkedin", False)["skipped"] == "login expired"
    started = []
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: started.append(ids) or {})
    session_check.record_sign_in("linkedin")
    session_check.resume_pending()
    assert started == [[jid]]


def test_unused_sign_ins_are_checked_about_once_a_day(root, monkeypatch):
    store(root, "naukri")
    started = []
    monkeypatch.setattr(core, "spawn", lambda kind, *a: started.append(kind) or {"run_id": "x"})
    t = [time.time()]
    assert session_check.refresh_due(now=lambda: t[0]) == "naukri"
    assert session_check.refresh_due(now=lambda: t[0] + 3600) == ""
    t[0] += 21 * 3600
    autopilot.block_platform("naukri", 24, "HTTP 403 Access Denied")
    assert session_check.refresh_due(now=lambda: t[0]) == ""  # the site refused us: leave it alone
    with core.db() as c:
        c.execute("DELETE FROM platform_state")
    monkeypatch.setattr(core, "running_conflict", lambda kind, *a: "login-1")
    assert session_check.refresh_due(now=lambda: t[0]) == ""
    monkeypatch.setattr(core, "running_conflict", lambda *a: "")
    monkeypatch.setattr(core, "load_profile", lambda: {})
    session_check._note("naukri", last_tried=0)
    scheduler.tick()
    assert started == ["session-check-naukri"] * 2
    assert core._profile_groups("session-check-naukri") == {"naukri"}  # never beside a run on the same profile


def test_a_dead_browser_is_not_a_lost_sign_in(root, monkeypatch):
    store(root)

    def dead(*a):
        raise RuntimeError("Target closed")
    ex = selected_apply.BrowserExecutor({}, lane="board")
    ex.context, ex.method = SimpleNamespace(cookies=dead, close=dead), "linkedin"
    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: SimpleNamespace(start=dead))
    try:
        out = ex({"url": "https://www.linkedin.com/jobs/view/1", "_emit_stage": lambda s: None}, "linkedin", True)
    except RuntimeError:
        return  # it went on to start a new browser
    assert out["status"] != "login"
