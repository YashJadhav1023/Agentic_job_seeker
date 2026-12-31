"""Employer sign-ins are recorded when the program sees the wall go away, kept between runs, and shown honestly.
Synthetic pages, hosts and accounts only."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import launch_chromium

import account_step
import attention
import career_apply_browser as cab
import career_sessions
import core
import site_accounts

HOST = "acme.avature.net"
LOGIN = f"https://{HOST}/en_US/careers/Login?jobId=2345"
F = {"email": "synthetic@example.invalid", "first": "Test"}
WALL = "<h1>Sign in</h1><form onsubmit=\"event.preventDefault();%s\"><input type=email><input type=password id=pw><button type=submit>Sign In</button></form>"
IN = "document.body.innerHTML='<h1>My application</h1><button>Sign out</button>'"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(career_sessions, "_seen_at", 0.0)


@pytest.fixture(scope="module")
def chromium():
    yield from launch_chromium()


@pytest.fixture
def page(chromium):
    ctx = chromium.new_context()
    tab = ctx.new_page()
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<p>x</p>"))
    tab.goto(LOGIN)
    yield tab
    ctx.close()


class Ctx:
    def __init__(self, cookies=()):
        self.jar, self.added = list(cookies), []

    def cookies(self):
        return list(self.jar)

    def add_cookies(self, items):
        self.added.extend(items)


def cookie(name, domain, expires=-1):
    return {"name": name, "value": "v-" + name, "domain": domain, "path": "/", "expires": expires, "httpOnly": True,
            "secure": True, "sameSite": "Lax"}


def row(host):
    return next((r for r in site_accounts.employer_overview() if r["host"] == host), None)


def edit(name, change):
    f = core.SECRETS / name
    data = json.loads(f.read_text())
    change(data)
    f.write_text(json.dumps(data))


def human_for(monkeypatch, answer):
    monkeypatch.setattr(attention, "available", lambda _p: True)
    monkeypatch.setattr(attention, "ask_and_wait", answer)
    return cab.make_human({}, {"title": "Engineer", "company": "Acme Robotics"})


# ------------------------------------------------------------ hand sign-ins
def test_hand_sign_in_confirms_the_pending_account_of_another_process(page, monkeypatch):
    site_accounts.create(HOST, F["email"], pending=True)

    def older_owner(d):
        d[HOST].update(owner="1:1", created=(datetime.now(timezone.utc) - timedelta(hours=5)).isoformat())
    edit(site_accounts.FILE, older_owner)
    assert row(HOST)["state"] == "unfinished" and not site_accounts.confirm(HOST)
    page.set_content(WALL % "")

    def owner_signs_in(kind, site, url, reason, cleared, **kw):
        assert not cleared()
        page.goto(LOGIN.replace("Login", "ApplicationForm"))
        page.set_content("<h1>My application</h1><button>Sign out</button>")
        return cleared()
    assert human_for(monkeypatch, owner_signs_in)(page, "login", "needs login") is True
    got = row(HOST)
    assert (got["status"], got["state"], got["source"]) == ("confirmed", "signed_in", "created_by_app")
    assert got["last_signed_in"] and got["label"] == "Acme Robotics (Avature)"


def test_tapping_done_while_the_wall_is_still_there_records_nothing(page, monkeypatch):
    page.set_content(WALL % "")
    monkeypatch.setattr(page, "wait_for_timeout", lambda ms: None)
    assert human_for(monkeypatch, lambda *a, **k: True)(page, "login", "needs login") is True
    assert row(HOST) is None


def test_a_guest_form_that_still_offers_sign_in_is_not_a_sign_in(page):
    page.set_content("<header><button>Sign In</button></header><h1>Apply</h1><input name=first>")
    assert account_step.note_hand_sign_in(page, LOGIN, lambda: True) is False
    assert row(HOST) is None


def test_own_account_is_listed_and_never_gets_a_second_sign_up(page, monkeypatch):
    page.set_content("<h1>My application</h1><button>Sign out</button>")
    assert account_step.note_hand_sign_in(page, LOGIN, lambda: True)
    got = row(HOST)
    assert (got["source"], got["state"], got["status"]) == ("signed_in_by_you", "signed_in", "confirmed")
    assert site_accounts.get(HOST) is None and site_accounts.hosts() == []
    # The session ends: the wall is back.
    monkeypatch.setattr(site_accounts, "create", lambda *a, **k: pytest.fail("second account"))
    page.set_content(WALL % "" + '<a href="Register?jobId=2345">Create account</a>')
    notes = []
    assert account_step.run(page, F, HOST, False, log=notes.append) == "failed"
    assert "(owner_account)" in " ".join(notes)
    got = row(HOST)
    assert got["state"] == "needs_sign_in" and "Only you" in got["detail"] and got["last_signed_in"]


def test_a_sign_in_that_ends_on_another_site_is_not_recorded():
    assert site_accounts.record_sign_in("https://other.example.org/home", LOGIN) == ""
    assert site_accounts.record_sign_in("https://www.linkedin.com/feed/", LOGIN) == ""
    assert site_accounts.record_sign_in(LOGIN, "https://login.microsoftonline.com/x") == HOST
    assert site_accounts.record_sign_in("https://careers.acme.com/me", "https://login.acme.com/") == "careers.acme.com"
    assert site_accounts.mark_needs_sign_in("https://login.acme.com/") and row("careers.acme.com")["state"] == "needs_sign_in"


def test_another_lane_signing_up_right_now_keeps_its_claim():
    site_accounts.create(HOST, F["email"], pending=True)
    edit(site_accounts.FILE, lambda d: d[HOST].update(owner="1:1"))
    assert site_accounts.record_sign_in(LOGIN) == HOST
    assert site_accounts.pending(HOST) and row(HOST)["state"] == "signed_in"


def test_confirming_from_many_processes_keeps_every_site(tmp_path):
    code = ("import sys;sys.path.insert(0,sys.argv[1]);import core;from pathlib import Path;core.SECRETS=Path(sys.argv[2]);"
            "import site_accounts;"
            "[site_accounts.record_sign_in(f'https://s{sys.argv[3]}{i}.example.org/') for i in range(5)]")
    hub = str(Path(site_accounts.__file__).parent)
    procs = [subprocess.Popen([sys.executable, "-c", code, hub, str(core.SECRETS), str(n)], env=dict(os.environ)) for n in range(3)]
    assert [p.wait(60) for p in procs] == [0, 0, 0]
    assert len(site_accounts._load_sessions()["sites"]) == 15


# ------------------------------------------------------------ the bot's own sign-ins
def test_bot_sign_in_is_recorded_and_saves_the_session(page):
    site_accounts.create(HOST, F["email"])
    assert row(HOST)["state"] == "saved"
    page.context.add_cookies([cookie("sid", HOST)])
    page.set_content(WALL % IN)
    assert account_step.run(page, F, HOST, False) == "ok"
    assert row(HOST)["state"] == "signed_in" and row(HOST)["source"] == "created_by_app"
    later = Ctx()
    assert career_sessions.load_into(later) == 1 and later.added[0]["name"] == "sid"


def test_unproven_password_gets_one_try_then_only_the_owner_signs_in(page):
    pw = site_accounts.create(HOST, F["email"], pending=True)
    site_accounts.record_sign_in(LOGIN)
    assert site_accounts.get(HOST)["password"] == pw
    page.set_content(WALL % "window.tries=(window.tries||0)+1")
    assert account_step.run(page, F, HOST, False) == "failed"
    assert page.evaluate("window.tries") == 1 and site_accounts.get(HOST) is None
    assert account_step.run(page, F, HOST, False) == "failed"
    assert page.evaluate("window.tries") == 1 and site_accounts.owner_managed(LOGIN)
    assert row(HOST)["state"] == "needs_sign_in"


def test_a_working_unproven_password_is_kept(page):
    site_accounts.create(HOST, F["email"], pending=True)
    site_accounts.record_sign_in(LOGIN)
    page.set_content(WALL % IN)
    assert account_step.run(page, F, HOST, False) == "ok"
    assert "password_unproven" not in site_accounts.get(HOST)


# ------------------------------------------------------------ session cookies
def test_session_cookies_only_for_the_exact_signed_in_host():
    a, b = "https://acme.wd3.myworkdayjobs.com/x/job/1", "https://beta.wd3.myworkdayjobs.com/x/job/1"
    jar = [cookie("PLAY_SESSION", "acme.wd3.myworkdayjobs.com"), cookie("p", ".myworkdayjobs.com"),
           cookie("other", "beta.wd3.myworkdayjobs.com"), cookie("li_at", ".linkedin.com"), cookie("SID", ".google.com")]
    assert career_sessions.save_from(Ctx(jar), a) == 0  # nobody was seen signing in
    site_accounts.record_sign_in(a)
    assert career_sessions.save_from(Ctx(jar), a) == 1 and career_sessions.save_from(Ctx(jar), b) == 0
    later = Ctx()
    career_sessions.load_into(later)
    assert [c["name"] for c in later.added] == ["PLAY_SESSION"]
    assert not {"session_site", "saved_at"} & set(later.added[0]) and later.added[0]["expires"] == -1
    # The site asks again: the dead session is dropped, not replayed.
    career_sessions.forget_session(a)
    assert career_sessions.load_into(Ctx()) == 0


def test_a_newer_session_of_another_lane_is_not_dropped(monkeypatch):
    url = "https://acme.wd3.myworkdayjobs.com/x"
    site_accounts.record_sign_in(url)
    career_sessions.save_from(Ctx([cookie("s", "acme.wd3.myworkdayjobs.com")]), url)
    monkeypatch.setattr(career_sessions, "_seen_at", time.time() - 60)  # this lane loaded before that sign-in
    assert career_sessions.forget_session(url) == 0 and career_sessions.load_into(Ctx()) == 1


def test_old_session_cookies_expire_and_www_hosts_work():
    url = "https://www.acme-jobs.example/apply"
    site_accounts.record_sign_in(url)
    assert career_sessions.save_from(Ctx([cookie("s", "www.acme-jobs.example")]), url) == 1
    f = core.SECRETS / career_sessions.FILE
    data = json.loads(f.read_text())
    data[0]["saved_at"] -= 8 * 86400
    f.write_text(json.dumps(data))
    assert career_sessions.load_into(Ctx()) == 0


def test_shared_portal_hosts_never_mix_employers():
    acme = "https://career5.successfactors.eu/career?company=AcmeT&career_job_req_id=1"
    beta = "https://career5.successfactors.eu/career?company=BetaT&career_job_req_id=2"
    site_accounts.create("career5.successfactors.eu", F["email"], pending=True)
    assert site_accounts.record_sign_in(acme) == "career5.successfactors.eu/acmet"
    assert site_accounts.pending("career5.successfactors.eu")  # whose sign-up it was is not known
    assert site_accounts.signed_in(acme) and not site_accounts.signed_in(beta) and not site_accounts.owner_managed(beta)
    assert career_sessions.save_from(Ctx([cookie("JSESSIONID", "career5.successfactors.eu")]), acme) == 0
    assert site_accounts.record_sign_in("https://career5.successfactors.eu/career") == ""
    assert site_accounts.record_sign_in("https://career5.successfactors.eu/career", beta) == ""
    assert site_accounts.site_key("https://wd5.myworkdaysite.com/en-US/recruiting/acme/Jobs/job/1") == "wd5.myworkdaysite.com/acme"


# ------------------------------------------------------------ backfill
def _past(host_url, resolved, status="done", kind="login", job="Engineer @ Next Robotics"):
    rid = attention.request(kind, "Workday", host_url, "sign in", job=job, profile={}, notify=False)
    with core.db() as c:
        c.execute("UPDATE attention SET status=?, resolved_at=? WHERE id=?", (status, resolved, rid))


def _applied(url, at, confirmed=True):
    with core.db() as c:
        n = c.execute("SELECT COUNT(*) FROM application_tasks").fetchone()[0]
        c.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,"
                  "updated_at,result) VALUES('b',?,'career',?,0,'applied','new',?,?,?)",
                  (n + 1, url, at, at, json.dumps({"submission_confirmed": confirmed})))


def test_backfill_adds_past_sign_ins_once_as_saved():
    wd = "https://{}.wd5.myworkdayjobs.com/x/job/1"
    for name in ("next", "ntt", "idle"):
        site_accounts.create(f"{name}.wd5.myworkdayjobs.com", F["email"], pending=True)
    edit(site_accounts.FILE, lambda d: [a.update(owner="1:1", created="2026-12-27T08:00:00+00:00") for a in d.values()])
    _past(wd.format("next"), "2026-12-29T10:00:00+00:00")
    _applied(wd.format("next"), "2026-12-29T10:20:00+00:00")
    _past(wd.format("ntt"), "2026-12-30T10:00:00+00:00")
    _past(wd.format("idle"), "2026-12-30T10:00:00+00:00", status="expired")
    _past("https://northgate.avature.net/careers/Login?jobId=1", "2026-12-28T10:00:00+00:00", job="Engineer @ Northgate")
    _past("https://www.linkedin.com/login", "2026-12-28T10:00:00+00:00")
    _applied("https://boards.greenhouse.io/acme/jobs/1", "2026-12-28T10:00:00+00:00")  # needs no account
    rows = {r["host"]: r for r in site_accounts.employer_overview()}
    assert set(rows) == {"next.wd5.myworkdayjobs.com", "ntt.wd5.myworkdayjobs.com", "idle.wd5.myworkdayjobs.com", "northgate.avature.net"}
    states = {h.split(".")[0]: (r["status"], r["state"], bool(r["last_signed_in"])) for h, r in rows.items()}
    assert states == {"next": ("confirmed", "saved", True), "ntt": ("confirmed", "saved", False),
                      "idle": ("pending", "unfinished", False), "northgate": ("pending", "unfinished", False)}
    assert rows["northgate.avature.net"]["source"] == "signed_in_by_you" and rows["northgate.avature.net"]["label"] == "Northgate (Avature)"
    assert "28 Dec 2026" in rows["northgate.avature.net"]["detail"]
    before = (core.SECRETS / site_accounts.SESSIONS_FILE).read_text()
    _past(wd.format("idle"), "2026-12-30T11:00:00+00:00")
    assert site_accounts.backfill_once() is False
    assert (core.SECRETS / site_accounts.SESSIONS_FILE).read_text() == before


def test_a_sign_in_from_before_the_sign_up_does_not_confirm_it():
    site_accounts.create("next.wd5.myworkdayjobs.com", F["email"], pending=True)
    _past("https://next.wd5.myworkdayjobs.com/x", "2020-01-01T10:00:00+00:00")
    site_accounts.backfill_once()
    assert site_accounts.pending("next.wd5.myworkdayjobs.com")


def test_confirmed_application_proves_the_session_of_a_known_account_portal():
    url = "https://next.wd5.myworkdayjobs.com/x/job/1"
    assert not site_accounts.note_application(url)
    site_accounts.create("next.wd5.myworkdayjobs.com", F["email"], pending=True)
    assert site_accounts.note_application(url)
    got = row("next.wd5.myworkdayjobs.com")
    assert (got["status"], got["state"], got["last_signed_in"]) == ("confirmed", "signed_in", "")


# ------------------------------------------------------------ the API
def test_api_lists_employers_and_boards_without_secrets(monkeypatch):
    from fastapi.testclient import TestClient
    import api
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    pw = site_accounts.create(HOST, F["email"])
    site_accounts.record_sign_in(LOGIN)
    career_sessions.save_from(Ctx([cookie("secretname", HOST)]), LOGIN)
    # A proof from long ago is history, not a live session.
    site_accounts.record_sign_in("https://old.avature.net/x")
    edit(site_accounts.SESSIONS_FILE, lambda d: d["sites"]["old.avature.net"].update(last_checked="2020-01-01T00:00:00+00:00"))
    r = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40}).get("/api/v1/site-accounts")
    assert r.status_code == 200
    rows = {x["host"]: x for x in r.json()["accounts"]}
    fields = {"host", "status", "created", "label", "kind", "source", "state", "last_signed_in", "last_checked", "detail", "can_sign_in"}
    assert all(set(x) == fields for x in rows.values())
    assert {h: x["state"] for h, x in rows.items()} == {
        HOST: "signed_in", "old.avature.net": "saved", "linkedin.com": "needs_sign_in", "naukri.com": "needs_sign_in",
        "indeed.com": "needs_sign_in"}  # test_board_sign_ins.py covers the boards
    assert [x["kind"] for x in rows.values()].count("board") == 3
    for secret in (pw, F["email"], "secretname", "v-secretname", "password", "owner"):
        assert secret not in r.text
    if os.name != "nt":
        assert all((core.SECRETS / f).stat().st_mode & 0o077 == 0 for f in (site_accounts.FILE, site_accounts.SESSIONS_FILE))
