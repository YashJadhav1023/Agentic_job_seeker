"""The owner's finished sign-ins appear in the app: the shape of the live data of 30 Dec 2026 (four bot accounts, one own
account, about 40 domains of tracking cookies), a hand sign-in, a restart, and the API answer. Synthetic data only."""
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import launch_chromium

import account_step
import attention
import autopilot
import career_apply_browser as cab
import career_sessions
import core
import login_helper
import selected_apply
import session_check
import site_accounts

EMAIL = "synthetic@example.invalid"
NEXT, NTT, LBG = "nextwave.wd5.myworkdayjobs.com", "nttlimited.wd3.myworkdayjobs.com", "lbg.wd3.myworkdayjobs.com"
TAPPED, NEW = "northgate.avature.net", "acme.avature.net"
WALL = "<h1>Sign in</h1><form><input type=email><input type=password><button type=submit>Sign In</button></form>"
APPLICATION = "<h1>My application</h1><button>Sign out</button>"
TRACKERS = [f"tracker{i}.example" for i in range(36)] + ["stripe.com", "doubleclick.net", "beta.wd5.myworkdayjobs.com", "shop.avature.net"]
# A new process, as after a deploy: only the files on the volumes are left.
RESTARTED = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import core
core.ROOT, core.SECRETS = Path(sys.argv[2]), Path(sys.argv[2]) / "secrets"
from fastapi.testclient import TestClient
import api, career_sessions
r = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40}).get("/api/v1/site-accounts")
assert r.status_code == 200, r.text
class Browser:
    def add_cookies(self, items): self.jar = items
b = Browser(); career_sessions.load_into(b)
print(json.dumps({"accounts": r.json()["accounts"], "restored": sorted(c["domain"] for c in b.jar if c["expires"] < 0)}))
"""


@pytest.fixture(autouse=True)
def volumes(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(login_helper, "ROOT", tmp_path)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(career_sessions, "_seen_at", 0.0)
    return tmp_path


@pytest.fixture
def page():
    for browser in launch_chromium():
        ctx = browser.new_context()
        tab = ctx.new_page()
        tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<p>x</p>"))
        yield tab
        ctx.close()


def cookie(name, domain, expires=-1):
    return {"name": name, "value": "secret-" + name, "domain": domain, "path": "/", "expires": expires, "httpOnly": True,
            "secure": True, "sameSite": "Lax"}


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat(timespec="seconds")


def board_profile(root, platform, domain, name, written=None):
    db = root / ".profiles" / platform / "Default" / "Cookies"
    db.parent.mkdir(parents=True, exist_ok=True)
    at = int(((written or time.time() - 3600) + login_helper.CHROME_EPOCH) * 1_000_000)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS cookies(host_key TEXT, name TEXT, value TEXT, expires_utc INTEGER, creation_utc INTEGER, "
                "last_update_utc INTEGER, has_expires INTEGER, is_persistent INTEGER)")
    con.execute("INSERT INTO cookies VALUES(?,?,'secret-board',?,?,?,1,1)", (domain, name, at + 86400_000_000 * 90, at, at))
    con.commit()
    con.close()


def finished_request(url, resolved, job, status="done"):
    rid = attention.request("login", "Workday", url, "sign in", job=job, profile={}, notify=False)
    with core.db() as c:
        c.execute("UPDATE attention SET status=?, resolved_at=? WHERE id=?", (status, resolved, rid))


def live_like_data(root):
    for host in ("dice.com", LBG, NEXT, NTT):
        site_accounts.create(host, EMAIL, pending=host != LBG)
    f = core.SECRETS / site_accounts.FILE
    data = json.loads(f.read_text())
    for acct in data.values():
        acct["created"] = ago(days=4)
        if acct.get("pending"):
            acct["owner"] = "1:1"  # the process that started the sign-up is long gone
    f.write_text(json.dumps(data))
    os.chmod(f, 0o600)
    finished_request(f"https://{NEXT}/en-US/x/job/1", ago(hours=30), "Engineer @ Nextwave")
    finished_request(f"https://{NTT}/en-US/x/job/1", ago(hours=5), "Engineer @ Tandem Data")
    finished_request(f"https://{TAPPED}/careers/Login?jobId=1", ago(days=2), "Engineer @ Northgate")
    finished_request("https://skipped.avature.net/careers/Login", ago(days=2), "Engineer @ Skipped", status="skipped")
    with core.db() as c:
        c.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,"
                  "result) VALUES('b',1,'career',?,0,'applied','scored',?,?,?)",
                  (f"https://{NEXT}/en-US/x/job/1", ago(hours=29), ago(hours=29), json.dumps({"submission_confirmed": True})))
    future = time.time() + 90 * 86400
    career_sessions._save([cookie("_ga", "." + d, future) for d in TRACKERS])
    board_profile(root, "linkedin", ".www.linkedin.com", "li_at")
    board_profile(root, "naukri", ".naukri.com", "nauk_rt")
    board_profile(root, "indeed", ".indeed.com", "CTK")  # Indeed's visitor cookie: nobody signed in
    core.kv_set("session_check:linkedin", {"platform": "linkedin", "state": "ok", "checked_at": time.time() - 3600, "fp": []})
    core.kv_set("session_check:naukri", {"platform": "naukri", "state": "ok", "checked_at": time.time() - 4 * 86400, "fp": []})


def after_restart(root):
    env = {**os.environ, "JOBHUB_DB": str(core.DB_PATH), "JOBHUB_API_TOKEN": "t" * 40, "JOBHUB_SCHEDULER": "0"}
    out = subprocess.run([sys.executable, "-c", RESTARTED, str(Path(core.__file__).parent), str(root)], env=env, text=True,
                         capture_output=True, timeout=240)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1]), out.stdout + out.stderr


def test_finished_sign_ins_appear_after_a_restart_and_nothing_else_does(volumes, page, monkeypatch):
    live_like_data(volumes)
    passwords = [a["password"] for a in site_accounts._load().values()]
    # Today the owner signs in by hand on one more site, with an own account and a session cookie.
    page.goto(f"https://{NEW}/careers/Login?jobId=7")
    page.set_content(WALL)

    def owner_signs_in(kind, site, url, reason, cleared, **kw):
        assert not cleared()
        page.context.add_cookies([cookie("sid", NEW), cookie("sibling", "shop.avature.net"), cookie("li_at", "www.linkedin.com")])
        page.goto(f"https://{NEW}/careers/ApplicationForm")
        page.set_content(APPLICATION)
        return cleared()
    monkeypatch.setattr(attention, "available", lambda _p: True)
    monkeypatch.setattr(attention, "ask_and_wait", owner_signs_in)
    assert cab.make_human({}, {"title": "Engineer", "company": "Acme Robotics"})(page, "login", "needs login") is True

    seen, text = after_restart(volumes)
    rows = {r["host"]: r for r in seen["accounts"]}
    assert {h: (r["kind"], r["status"], r["source"], r["state"]) for h, r in rows.items()} == {
        "linkedin.com": ("board", "confirmed", "signed_in_by_you", "signed_in"),
        "naukri.com": ("board", "confirmed", "signed_in_by_you", "saved"),
        "indeed.com": ("board", "pending", "signed_in_by_you", "needs_sign_in"),
        NEW: ("employer", "confirmed", "signed_in_by_you", "signed_in"),
        TAPPED: ("employer", "pending", "signed_in_by_you", "unfinished"),
        NEXT: ("employer", "confirmed", "created_by_app", "saved"),
        NTT: ("employer", "confirmed", "created_by_app", "saved"),
        LBG: ("employer", "confirmed", "created_by_app", "saved"),
        "dice.com": ("employer", "pending", "created_by_app", "unfinished"),
    }
    assert rows[NEW]["last_signed_in"] and rows[NEXT]["last_signed_in"] and not rows[TAPPED]["last_signed_in"]
    assert [rows[h]["label"] for h in (NEXT, NTT, TAPPED, NEW)] == [
        "Nextwave (Workday)", "Tandem Data (Workday)", "Northgate (Avature)", "Acme Robotics (Avature)"]
    assert "went through" in rows[NEXT]["detail"] and "went through" not in rows[NTT]["detail"]
    assert all("saved login once" in rows[h]["detail"] for h in (NEXT, NTT)) and "never saw" in rows[TAPPED]["detail"]
    assert seen["restored"] == [NEW]  # the hand sign-in survives the restart; no neighbour tenant and no board cookie
    for secret in (*passwords, EMAIL, "secret-", "li_at", "nauk_rt", "CTK", "_ga", "sibling", "password", "example.invalid"):
        assert secret not in json.dumps(seen["accounts"]) and (secret == "password" or secret not in text)
    assert after_restart(volumes)[0]["accounts"] == seen["accounts"]  # a second look changes nothing


def test_a_later_wall_asks_the_owner_and_never_loops_on_a_password(volumes, page):
    """The saved password gets one try after a hand sign-in; the wall that follows is the owner's, every time."""
    live_like_data(volumes)
    site_accounts.backfill_once()
    page.goto(f"https://{NEXT}/en-US/x/login")
    page.set_content(WALL.replace("<form>", "<form onsubmit=\"event.preventDefault();window.tries=(window.tries||0)+1\">"))
    for _ in range(3):
        assert account_step.run(page, {"email": EMAIL, "first": "Test"}, NEXT, False) == "failed"
    assert page.evaluate("window.tries") == 1
    row = next(r for r in site_accounts.employer_overview() if r["host"] == NEXT)
    assert row["state"] == "needs_sign_in" and "Only you" in row["detail"]
    other = next(r for r in site_accounts.employer_overview() if r["host"] == NTT)
    assert other["state"] == "saved"


def test_a_slow_site_does_not_cost_the_saved_password(volumes, page):
    """A wall that needs some seconds to go away is not a refused password."""
    live_like_data(volumes)
    site_accounts.backfill_once()
    page.goto(f"https://{NEXT}/en-US/x/login")
    page.set_content(WALL.replace("<form>", "<form onsubmit=\"event.preventDefault();setTimeout(() => {document.body.innerHTML="
                                  "'<h1>My application</h1><button>Sign out</button>'}, 9000)\">"))
    assert account_step.run(page, {"email": EMAIL, "first": "Test"}, NEXT, False) == "ok"
    assert site_accounts.get(NEXT) and "password_unproven" not in site_accounts.get(NEXT)


def test_an_owner_sign_in_beside_a_dropped_sign_up_is_never_signed_up_again():
    site_accounts.create(NEW, EMAIL, pending=True)
    f = core.SECRETS / site_accounts.FILE
    data = json.loads(f.read_text())
    data[NEW]["owner"] = "1:1"  # another lane is on its sign-up form right now
    f.write_text(json.dumps(data))
    os.chmod(f, 0o600)
    site_accounts.record_sign_in(f"https://{NEW}/careers/x", f"https://{NEW}/careers/Login")
    data = json.loads(f.read_text())
    del data[NEW]  # that lane never pressed the button and released its claim
    f.write_text(json.dumps(data))
    os.chmod(f, 0o600)
    assert site_accounts.owner_managed(f"https://{NEW}/careers/Login")
    assert next(r for r in site_accounts.employer_overview() if r["host"] == NEW)["source"] == "signed_in_by_you"


PORTALS = [
    ("https://acme.csod.com/login", "https://beta.csod.com/login"),  # one subdomain per employer, a portal nobody listed
    ("https://recruiting.ultipro.com/ACME/JobBoard/1", "https://recruiting.ultipro.com/BETA/JobBoard/1"),
    ("https://jobs.smartrecruiters.com/oneclick-ui/company/Acme/x", "https://jobs.smartrecruiters.com/oneclick-ui/company/Beta/x"),
    ("https://sjobs.brassring.com/x?partnerid=1", "https://sjobs.brassring.com/x?partnerid=2"),
    ("https://ats.rippling.com/en-GB/acme/jobs/1", "https://ats.rippling.com/en-GB/beta/jobs/1"),
    ("https://us2.dayforcehcm.com/CandidatePortal/en-US/acme", "https://us2.dayforcehcm.com/CandidatePortal/en-US/beta"),
]


@pytest.mark.parametrize("acme,beta", PORTALS)
def test_a_sign_in_at_one_employer_says_nothing_about_another_on_the_same_portal(acme, beta):
    key = site_accounts.record_sign_in(acme)
    assert key and site_accounts.owner_managed(acme)
    assert not site_accounts.owner_managed(beta) and not site_accounts.signed_in(beta)
    assert site_accounts.mark_needs_sign_in(beta) is False and site_accounts.signed_in(acme)
    assert site_accounts.record_sign_in(beta, acme) == ""  # a sign-in that ended at another employer


def test_sites_of_one_employer_still_belong_together():
    assert site_accounts.record_sign_in("https://careers.acme.com/apply", "https://login.acme.com/x") == "careers.acme.com"
    assert site_accounts.owner_managed("https://login.acme.com/x")
    assert site_accounts.mark_needs_sign_in("https://login.acme.com/x") and not site_accounts.signed_in("https://careers.acme.com/")


def test_a_password_is_never_typed_at_another_employer_of_a_shared_portal(volumes, page):
    host = "career5.successfactors.eu"
    url = "https://" + host + "/career?company={}&career_ns=job_application"
    who = {"email": EMAIL, "first": "Test"}
    done = "event.preventDefault();window.typed=[...document.querySelectorAll('input[type=password]')].map(e=>e.value);" \
           "document.body.innerHTML='<h1>My application</h1><button>Sign out</button>'"
    signup = (f"<h1>Create an account</h1><form onsubmit=\"{done}\"><label>Email<input type=email></label><label>Password"
              "<input type=password></label><label>Confirm password<input type=password></label><button>Create account</button></form>")
    passwords = {}
    for tenant in ("AcmeT", "BetaT"):
        page.goto(url.format(tenant))
        page.set_content(signup)
        assert account_step.run(page, who, host, False) == "ok", tenant
        passwords[tenant] = page.evaluate("window.typed[0]")
    assert passwords["AcmeT"] != passwords["BetaT"]
    for tenant, pw in passwords.items():
        page.goto(url.format(tenant))
        page.set_content(WALL.replace("<form>", f'<form onsubmit="{done}">'))
        assert account_step.run(page, who, host, False) == "ok"
        assert page.evaluate("window.typed[0]") == pw
    rows = [r for r in site_accounts.employer_overview() if r["host"] == host]
    assert sorted((r["label"], r["state"], r["source"]) for r in rows) == [
        ("Acmet (SuccessFactors)", "signed_in", "created_by_app"), ("Betat (SuccessFactors)", "signed_in", "created_by_app")]


def test_a_slow_page_after_done_is_recorded_when_the_application_goes_through():
    """The owner tapped Done, but the page was still loading when the program looked: the confirmed application proves it."""
    site_accounts.backfill_once()  # nothing to add yet; it never runs again
    url = f"https://{TAPPED}/careers/ApplicationForm?jobId=9"
    assert site_accounts.note_application(url) is False
    finished_request(f"https://{TAPPED}/careers/Login?jobId=9", ago(days=3), "Engineer @ Northgate")
    assert site_accounts.note_application(url) is False  # another day, another job: not this sign-in
    finished_request(f"https://{TAPPED}/careers/Login?jobId=9", ago(minutes=20), "Engineer @ Northgate")
    assert site_accounts.note_application("https://shop.avature.net/careers/ApplicationForm") is False
    assert site_accounts.note_application(url) is True
    (row,) = site_accounts.employer_overview()
    assert (row["host"], row["state"], row["source"], row["label"]) == (TAPPED, "signed_in", "signed_in_by_you", "Northgate (Avature)")
    assert row["last_signed_in"] and row["last_checked"]


# ------------------------------------------------------------ boards
def test_an_old_proof_is_not_reused_after_the_site_ended_the_session(volumes):
    """Signed in yesterday, ended by the site today, then an unchecked newer cookie: nobody has seen that one work."""
    board_profile(volumes, "linkedin", ".www.linkedin.com", "li_at")
    session_check.record_sign_in("linkedin", now=lambda: time.time() - 86400)
    login = {"url": "https://www.linkedin.com/login", "status": 200, "title": ""}
    session_check.check("linkedin", open_page=lambda *a: login, now=lambda: time.time() - 60)
    row = session_check.board_accounts()[0]
    assert row["state"] == "needs_sign_in"
    board_profile(volumes, "linkedin", ".www.linkedin.com", "li_at", written=time.time() + 5)
    row = session_check.board_accounts()[0]
    assert row["state"] == "saved" and "last worked" not in row["detail"]


def test_timeouts_never_sign_a_board_out(volumes, monkeypatch):
    import notify
    pushes = []
    monkeypatch.setattr(notify, "push", lambda *a, **k: pushes.append(a) or True)

    def timeout(*a):
        raise TimeoutError("Timeout 30000ms exceeded")
    for platform, domain, name in (("linkedin", ".www.linkedin.com", "li_at"), ("naukri", ".naukri.com", "nauk_rt"),
                                   ("indeed", ".indeed.com", "PPID")):
        board_profile(volumes, platform, domain, name)
        session_check.record_sign_in(platform)
        for _ in range(5):
            assert session_check.ensure(platform, {}, open_page=timeout) is True
        assert session_check.has_session(platform)
    assert [r["state"] for r in session_check.board_accounts()] == ["signed_in"] * 3 and pushes == []


def _waiting(url, state="login_required", source="linkedin"):
    now = core.now_iso()
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,found_at,updated_at) VALUES(?,?,'Engineer',?,'scored',80,?,?)",
                         (source, url, url[-3:], now, now)).lastrowid
        if state:
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,"
                       "updated_at,result) VALUES('b',?,'r',?,?,0,?,'scored',?,?,?)",
                       (jid, source, url, state, now, now, json.dumps({"status": "login", "submission_attempted": False})))
    return jid


@pytest.fixture
def live(volumes, monkeypatch):
    pdf = volumes / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    p = {"applicant": {"resume_path": str(pdf)}, "safety": {"dry_run_default": False},
         "limits": {"max_applies_per_day_total": 50, "max_applies_per_run_per_platform": None},
         "autopilot": {"career_apply_max_per_day": 10}}
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(core, "live_apply_allowed", lambda _p: (True, ""))
    started = []
    monkeypatch.setattr(core, "spawn", lambda kind, *a, **k: started.append(kind) or {"run_id": f"r{len(started)}"})
    return p, started


def test_waiting_work_really_passes_the_queue_once(live):
    """The real queue, not a stand-in: a job stopped for the sign-in is accepted again, once."""
    _, started = live
    jid = _waiting("https://www.linkedin.com/jobs/view/1000000101")
    session_check.record_sign_in("linkedin")
    assert session_check.resume_pending()["linkedin"].get("run_id") and len(started) == 1
    with core.db() as db:
        assert [r["state"] for r in db.execute("SELECT state FROM application_tasks WHERE job_id=? ORDER BY id", (jid,))] == [
            "login_required", "queued"]
    assert session_check.resume_pending() == {} and len(started) == 1


@pytest.mark.parametrize("limit,jobs", [(0, 0), (1, 1), (None, 3)])
def test_continuing_keeps_the_owners_limit_for_the_board(live, limit, jobs):
    p, _ = live
    p["autopilot"]["apply_limits"] = {"linkedin": limit}
    for i in range(3):
        _waiting(f"https://www.linkedin.com/jobs/view/100000020{i}", state="login_required" if i == 0 else "")
    session_check.work_waits("linkedin")
    session_check.record_sign_in("linkedin")
    session_check.resume_pending()
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM application_tasks WHERE state='queued'").fetchone()[0] == jobs


def test_continuing_waits_for_a_pause_that_is_not_about_the_sign_in(live):
    url = "https://www.naukri.com/job-listings-engineer-acme-mumbai-2-to-5-years-100000000301"
    _waiting(url, source="naukri")
    autopilot.block_platform("naukri", 24, "HTTP 403 Access Denied")
    session_check.record_sign_in("naukri")
    assert session_check.resume_pending() == {}
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM application_tasks WHERE state='queued'").fetchone()[0] == 0
    assert selected_apply.route({"id": 1, "url": url})["application_method"] == "naukri"
