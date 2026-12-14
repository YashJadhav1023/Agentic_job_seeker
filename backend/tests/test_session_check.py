"""Login check before LinkedIn/Naukri runs. Fake pages only: no browser, no network."""
import json
import sqlite3
import time

import pytest

import attention
import autopilot
import career_apply
import core
import selected_apply
import session_check


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)  # the queue loop sends the alert; no real push here
    return tmp_path


def signed_in(root, platform="linkedin"):
    d = root / ".profiles" / platform / "Default"
    d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(d / "Cookies")
    con.execute("CREATE TABLE IF NOT EXISTS cookies(name TEXT, value TEXT, expires_utc INTEGER, creation_utc INTEGER, "
                "last_update_utc INTEGER)")
    con.execute("INSERT INTO cookies VALUES(?,?,0,1,1)", ({"linkedin": "li_at", "naukri": "nauk_rt"}[platform], "fixture-cookie-value"))
    con.commit()
    con.close()


def page(url, status=200, title=""):
    calls = []

    def open_page(platform, target):
        calls.append((platform, target))
        return {"url": url, "status": status, "title": title}

    open_page.calls = calls
    return open_page


def login_requests():
    return [r for r in attention.pending() if r["kind"] == "login"]


def test_check_ok(root):
    signed_in(root)
    fake = page("https://www.linkedin.com/feed/")
    r = session_check.check("linkedin", {}, open_page=fake, now=lambda: 1000.0)
    assert r["state"] == "ok" and r["platform"] == "linkedin" and r["checked_at"] == 1000.0
    assert fake.calls == [("linkedin", session_check.SIGNED_IN_PAGE["linkedin"])]
    again = session_check.check("linkedin", {}, open_page=fake, now=lambda: 1000.0 + 3600)
    assert again["state"] == "ok" and len(fake.calls) == 1  # cached in kv
    session_check.check("linkedin", {}, open_page=fake, now=lambda: 1000.0 + 7 * 3600)
    assert len(fake.calls) == 2  # older than 6 h: checked again


@pytest.mark.parametrize("platform,url", [
    ("linkedin", "https://www.linkedin.com/uas/login?session_redirect=%2Ffeed%2F"),
    ("linkedin", "https://www.linkedin.com/authwall?trk=feed"),
    ("linkedin", "https://www.linkedin.com/checkpoint/challenge/abc"),
    ("naukri", "https://www.naukri.com/nlogin/login?URL=https://www.naukri.com/mnjuser/homepage"),
])
def test_check_expired_on_login_redirect(root, platform, url):
    signed_in(root, platform)
    r = session_check.check(platform, {}, open_page=page(url), now=lambda: 50.0)
    assert r["state"] == "expired"
    assert "fixture-cookie-value" not in json.dumps(core.kv_get(f"session_check:{platform}"))  # no cookies cached


@pytest.mark.parametrize("fake", [
    "raise", page("https://www.linkedin.com/feed/", status=503), page("https://www.linkedin.com/feed/", status=429)])
def test_check_unknown_on_network_error_no_ping(root, fake):
    signed_in(root)
    if fake == "raise":
        def fake(platform, target):
            raise TimeoutError("net::ERR_TIMED_OUT")
    r = session_check.check("linkedin", {}, open_page=fake)
    assert r["state"] == "unknown"
    assert session_check.ensure("linkedin", {}, open_page=fake) is True  # the run is not skipped
    assert login_requests() == []  # and nobody is pinged


def test_ensure_pings_once_per_open_request(root, monkeypatch):
    signed_in(root)
    pushes = []
    monkeypatch.setattr(attention, "_notify", lambda rid, profile=None: pushes.append(rid) or True)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    expired = page("https://www.linkedin.com/authwall")
    assert session_check.ensure("linkedin", {}, open_page=expired) is False
    assert session_check.ensure("linkedin", {}, open_page=expired) is False
    reqs = login_requests()
    assert len(reqs) == 1 and len(pushes) == 1
    assert reqs[0]["site"] == "LinkedIn" and reqs[0]["url"] == "https://www.linkedin.com/login"
    attention.resolve(reqs[0]["id"], "skipped")
    assert session_check.ensure("linkedin", {}, open_page=expired) is False
    assert len(pushes) == 1  # closed, but pinged less than 6 hours ago: no repeat on every run


def test_ping_at_most_every_6_hours_and_rearmed_by_a_working_sign_in(root, monkeypatch):
    signed_in(root)
    pushes = []
    monkeypatch.setattr(attention, "_notify", lambda rid, profile=None: pushes.append(rid) or True)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    t = [time.time()]
    clock = lambda: t[0]  # noqa: E731
    expired = page("https://www.linkedin.com/authwall")
    assert session_check.ensure("linkedin", {}, open_page=expired, now=clock) is False
    attention.resolve(login_requests()[-1]["id"], "skipped")
    t[0] += 3600
    assert session_check.ensure("linkedin", {}, open_page=expired, now=clock) is False
    assert len(pushes) == 1
    t[0] += 6 * 3600
    assert session_check.ensure("linkedin", {}, open_page=expired, now=clock) is False
    assert len(pushes) == 2
    attention.resolve(login_requests()[-1]["id"], "skipped")
    t[0] += 6 * 3600 + 60
    assert session_check.ensure("linkedin", {}, open_page=page("https://www.linkedin.com/feed/"), now=clock) is True
    assert not core.kv_get("session_check:ping:linkedin", 0)  # the next expiry pings straight away


def test_cache_survives_the_cookie_refresh_of_its_own_visit(root):
    signed_in(root)
    calls = []

    def refreshing(platform, target):
        calls.append(target)
        signed_in(root)  # loading the signed-in page refreshes the saved cookies
        return {"url": "https://www.linkedin.com/feed/", "status": 200, "title": ""}
    assert session_check.check("linkedin", {}, open_page=refreshing, now=lambda: 1000.0)["state"] == "ok"
    assert session_check.check("linkedin", {}, open_page=refreshing, now=lambda: 1060.0)["state"] == "ok"
    assert len(calls) == 1  # the second check used the 6-hour cache instead of opening a browser again


def test_missing_profile_dir(root):
    fake = page("https://www.naukri.com/mnjuser/homepage")
    r = session_check.check("naukri", {}, open_page=fake)
    assert r["state"] == "missing" and fake.calls == []  # nothing is opened
    assert session_check.ensure("naukri", {}, open_page=fake) is False
    assert [x["site"] for x in login_requests()] == ["Naukri"]
    (root / ".profiles" / "linkedin").mkdir(parents=True)  # a profile without the sign-in cookie is missing too
    assert session_check.check("linkedin", {}, open_page=fake)["state"] == "missing"


def test_autopilot_skips_expired_platform(root, monkeypatch):
    signed_in(root)
    monkeypatch.setattr(session_check, "_open_page", page("https://www.linkedin.com/authwall"))
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(selected_apply, "enqueue", lambda *a: pytest.fail("an expired platform must not run"))
    profile = {"autopilot": {}}
    assert autopilot.apply_platform(profile, autopilot.cfg(profile), "linkedin", True) == {
        "platform": "linkedin", "skipped": "login expired"}


def test_selected_apply_marks_login_required_without_attempt(root, monkeypatch):
    signed_in(root)
    resume = root / "resume.pdf"
    resume.write_bytes(b"fixture document")
    profile = {"applicant": {"name": "Example Applicant", "resume_path": str(resume)},
               "safety": {"dry_run_default": True, "confirmed_by_user": True},
               "limits": {"max_applies_per_day_total": 20}, "autopilot": {}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(core, "spawn", lambda *a: {"run_id": "selected-1", "dry_run": True})
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES(?,?,?,?,?,80,'[]')",
                         ("linkedin", "https://www.linkedin.com/jobs/view/123456789", "Engineer", "Example",
                          "scored")).lastrowid
    queued = selected_apply.enqueue(profile, [jid], True)
    expired = page("https://www.linkedin.com/uas/login")
    out = selected_apply.run(queued["task_id"], profile=profile,
                             execute=lambda *a: pytest.fail("nothing may be opened"),
                             session_ok=lambda platform, prof: session_check.ensure(platform, prof, open_page=expired),
                             emit=lambda *a, **kw: None)
    with core.db() as db:
        task = dict(db.execute("SELECT * FROM application_tasks").fetchone())
    result = json.loads(task["result"])
    assert task["state"] == "login_required"
    assert result["submission_attempted"] is False and result["submission_confirmed"] is False
    assert out["needs_review"] == 1 and out["applied"] == 0
    assert len(login_requests()) == 1
