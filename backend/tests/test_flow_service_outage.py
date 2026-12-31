"""A shared service that fails (mail, the server's browser, a site, a search) pauses that service. It never uses up jobs,
the owner is told once, and the work goes on afterwards."""
import json
import smtplib
import time
import types
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

import apply_confirm
import autopilot
import career_apply_select
import contacts
import core
import email_scanner
import notify
import scheduler
import selected_apply
import services
import session_check
import subprocess
import verify_mail
from flow_world import ME, START_FAILED, Imap, Revoked, _tasks, live, pushes, raw, use_imap, world  # noqa: F401

pytestmark = pytest.mark.usefixtures("world")


def job(company, **kw):
    row = {"source": "indeed", "url": f"https://jobs.example/{uuid.uuid4().hex}", "title": "Engineer", "company": company,
           "status": "scored", "apply_type": "external", "jd_emails": "[]", "score": 80, **kw}
    with core.db() as db:
        return db.execute(f"INSERT INTO jobs({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid


def jobs_status():
    with core.db() as db:
        return [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY id")]


@pytest.fixture
def outreach(monkeypatch):
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.setattr(autopilot, "process_inbox", lambda p: {})
    monkeypatch.setattr(autopilot, "location_mismatch", lambda p, j: "")
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda *a: True)
    monkeypatch.setattr(autopilot, "known_contact", lambda j: {"email": f"hr@{j['company'].lower()}.example", "confidence": "high", "source": "jd"})
    import composer
    monkeypatch.setattr(composer, "compose", lambda *a, **k: {"subject": "s", "body": "b"})
    for c in ("Alpha", "Bravo", "Carol", "Delta"):
        job(c)
    return {"max_lookups": 15, "max_emails_per_run": 5, "polish_model": ""}


def test_an_unreachable_mail_server_keeps_every_job(outreach, monkeypatch, pushes, tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(smtplib, "SMTP_SSL", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("timed out")))
    for _ in range(3):
        autopilot.email_phase(ME, outreach, False)
    assert jobs_status() == ["scored"] * 4 and len(pushes) == 1 and services.state("mail")
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda p, to, *a, **k: sent.append(to))
    autopilot.email_phase(ME, outreach, False)
    assert len(sent) == 4 and not services.state("mail")


def test_revoked_app_password_keeps_jobs_and_tells_owner(outreach, monkeypatch, pushes):
    def refuse(*a, **k): raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
    monkeypatch.setattr(core, "send_via_gmail", refuse)
    for _ in range(3): autopilot.email_phase(ME, outreach, False)
    assert jobs_status() == ["scored"] * 4 and len(pushes) == 1


def test_bulk_hr_mail_outage_keeps_contacts(outreach, monkeypatch):
    import server_outreach
    with core.db() as db:
        for c in ("a", "b", "c"):
            db.execute("INSERT INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at,status) VALUES(?,?,?,?,?,?,?,?,?,?,'new')",
                       (f"hr@{c}{c}{c}.example", "", "Engineer", c * 3, f"{c}{c}{c}.example", "", "high", "", "post", core.now_iso()))
        rows = [dict(r) for r in db.execute("SELECT * FROM hr_contacts")]
    monkeypatch.setenv("JOBHUB_RUN_ID", "r1")
    monkeypatch.setattr(core, "eligible_contacts", lambda *a, **k: rows)
    def refuse(*a, **k): raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
    monkeypatch.setattr(core, "send_via_gmail", refuse)
    r = server_outreach.send_hr_emails({"dry_run": False, "limit": 3})
    with core.db() as db: st = [x[0] for x in db.execute("SELECT status FROM hr_contacts")]
    assert "error" not in st


def test_a_missing_resume_file_keeps_every_job(outreach, monkeypatch, pushes, tmp_path):
    monkeypatch.chdir(tmp_path)  # x.pdf is not here: no mail can be written, so nothing was sent
    monkeypatch.setattr(smtplib, "SMTP_SSL", lambda *a, **k: pytest.fail("must not connect"))
    autopilot.email_phase(ME, outreach, False)
    assert jobs_status() == ["scored"] * 4 and len(pushes) == 1 and core.sent_today() == 0


# ---------------------------------------------------------------- one unreadable mail


BAD = [("raw 8-bit subject", raw("Shop <news@shop.example>", "Angebot für dich – 50 €".encode("utf-8"), "hi")),
       ("unknown charset subject", raw("Shop <news@shop.example>", "=?x-unknown?B?aGVsbG8=?=", "hi")),
       ("unknown charset body", raw("Shop <news@shop.example>", "hello", "hi", charset="x-user-defined"))]


@pytest.mark.parametrize("name,bad", BAD, ids=[b[0] for b in BAD])
def test_one_bad_mail_does_not_blind_the_receipt_reader(name, bad):
    good = raw("Acme <jobs@acme.example>", "Thank you for applying", "Thank you for applying")
    mails = verify_mail.fetch_since(ME, time.time() - 3600, imap_factory=lambda: Imap([good, bad]))
    assert any("Thank" in m["subject"] for m in mails)


@pytest.mark.parametrize("name,bad", BAD, ids=[b[0] for b in BAD])
def test_one_bad_mail_does_not_lose_the_sign_up_code(name, bad):
    good = raw("Acme <jobs@acme.com>", "Verification code", "Your verification code is 482913")
    got = verify_mail.wait_for(ME, "careers.acme.com", time.time() - 60, timeout=0, imap_factory=lambda: Imap([good, bad]), sleep=lambda s: None)
    assert got.get("code") == "482913"


@pytest.mark.parametrize("name,bad", BAD, ids=[b[0] for b in BAD])
def test_one_bad_mail_does_not_hide_an_interview(name, bad, monkeypatch, pushes):
    good = raw("Priya <priya@acme.example>", "Interview invitation", "We would like to invite you to an interview for your application")
    use_imap(monkeypatch, Imap([good, bad]))
    out = email_scanner.scan_inbox(ME)
    assert out["interviews"] == 1


def test_one_bad_mail_does_not_lose_an_opt_out(monkeypatch, pushes):
    with core.db() as db:
        db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES('hr@acme.example','acme.example','x',?,'sent')", (core.now_iso(),))
    optout = raw("HR <hr@acme.example>", "Re: Application", "Please remove me from your list and do not contact us again")
    b = b"From: M\xc3\xbcller GmbH <x@y.example>\r\nTo: me@example.org\r\nSubject: hi\r\nMessage-ID: <q@q>\r\n\r\nhello"
    use_imap(monkeypatch, Imap([b, optout]))
    out = autopilot.process_inbox(ME)
    assert contacts.is_suppressed("hr@acme.example")


INVITE = ("Priya <priya@acme.example>", "Interview invitation", "We would like to invite you to an interview for your application")


@pytest.mark.parametrize("sent,newer", [(True, 0), (False, 0), (True, 35)], ids=["control", "no_outreach_sent_yet", "35_newer_mails"])
def test_autopilot_finds_the_interview_mail(monkeypatch, pushes, sent, newer):
    if sent:
        with core.db() as db:
            db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES('hr@x.example','x.example','x',?,'sent')", (core.now_iso(),))
    use_imap(monkeypatch, Imap([raw(*INVITE)] + [raw("Shop <n@shop.example>", "Offer", "hi")] * newer))
    print(autopilot.process_inbox(ME), [p[0].encode("ascii", "ignore") for p in pushes])
    assert pushes


# ---------------------------------------------------------------- mail login refused


def _uncertain(title="Data Engineer", company="Globex", url=None, ago=3 * 3600):
    url = url or f"https://careers.{company.lower()}.com/{uuid.uuid4().hex}"
    at = datetime.fromtimestamp(time.time() - ago, timezone.utc).astimezone().isoformat(timespec="seconds")
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES('career',?,?,?,'form_unconfirmed',80,'[]',?)",
                         (url, title, company, url)).lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'career',?,0,'form_unconfirmed','new',?,?,?)", (uuid.uuid4().hex, jid, url, at, at,
                   json.dumps({"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False})))
    return jid


def test_revoked_mail_login_is_not_reported_as_checked(monkeypatch, pushes):
    _uncertain()
    out = apply_confirm.reconcile(ME, imap_factory=Revoked)
    assert out.get("error") or out.get("reason"), f"mail login refused, but the app says it checked the mail: {out}"


def test_revoked_mail_login_reaches_the_owner(monkeypatch, pushes):
    use_imap(monkeypatch, Revoked())
    _uncertain()
    monkeypatch.setattr(core, "load_profile", lambda: {**ME, "inbox_scan": {"schedule_every_hours": 1}})
    monkeypatch.setattr(session_check, "refresh_due", lambda *a, **k: "")
    for d in range(1, 4):
        print(scheduler.tick(datetime(2027, 1, d, 12, 0)))
    assert len(pushes) == 1, "three days of refused mail logins and the owner was never told"


def test_refused_login_is_not_retried_for_three_minutes():
    import imaplib, verify_mail
    t, n = [0.0], []
    class Box(Imap):
        def login(self, u, p): n.append(1); raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials (Failure)")
    verify_mail.wait_for(ME, "careers.acme.com", 0, imap_factory=lambda: Box([]), now=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    assert len(n) <= 2


# ---------------------------------------------------------------- alerts


def test_interview_alert_is_sent_again_when_push_was_down(monkeypatch):
    use_imap(monkeypatch, Imap([raw("Priya <priya@acme.example>", "Interview invitation", "We would like to invite you to an interview for your application")]))
    got, up = [], [False]
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: (got.append(title) or True) if up[0] else False)
    print(email_scanner.scan_inbox(ME)["interviews"])
    up[0] = True
    import alerts
    with core.db() as db:
        db.execute("UPDATE alerts SET next_at=0")  # the retry pause is over
    for _ in range(3): alerts.deliver(ME)
    assert len(got) == 1, "push service was down for one minute: the interview invitation is never announced"


def test_one_bounce_is_no_push(monkeypatch, pushes):
    with core.db() as db:
        db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES('hr@acme.example','acme.example','x',?,'sent')", (core.now_iso(),))
    use_imap(monkeypatch, Imap([raw("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)", "Address not found: hr@acme.example")]))
    for _ in range(5): email_scanner.scan_inbox(ME)
    assert not pushes  # it is a line in the day's summary (test_flow_decisions)


# ---------------------------------------------------------------- the browser or the site


def test_broken_browser_stops_after_a_few_tries_and_is_reported(live, monkeypatch, pushes):
    tries = []
    batch = _tasks(20, "linkedin", "https://www.linkedin.com/jobs/view/{i}")
    out = selected_apply.run(batch, profile=live, execute=lambda j, m, d: tries.append(j["id"]) or dict(START_FAILED), emit=lambda *a, **k: None, session_ok=lambda *a: True)
    assert len(tries) <= 3 and pushes
    with core.db() as db:
        assert {r[0] for r in db.execute("SELECT status FROM jobs")} == {"scored"}  # all of them stay in line


SITE_503 = {**START_FAILED, "reason_code": "http_error", "http_status": 503, "reason": "Posting returned HTTP 503; no application action was taken"}


@pytest.mark.parametrize("n,result", [(0, START_FAILED), (2, START_FAILED), (2, SITE_503)], ids=["control_no_attempt", "browser", "site_503"])
def test_outage_does_not_use_up_a_jobs_attempts(live, monkeypatch, pushes, n, result):
    """Same job, n failed runs in which no page was ever opened, all long ago (the retry pause is over)."""
    monkeypatch.setattr(selected_apply, "wait_between_jobs", lambda *a, **k: None, raising=False)
    url = "https://careers.globex.com/jobs/{i}"
    batch = _tasks(1, "career", url)
    with core.db() as db: jid = db.execute("SELECT id FROM jobs").fetchone()[0]
    for k in range(n):
        if k:
            batch = uuid.uuid4().hex
            with core.db() as db:
                db.execute("UPDATE jobs SET status='queued'")
                db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,'career',?,0,'queued','scored',?,?,'{}')",
                           (batch, jid, url.format(i=100000000), core.now_iso(), core.now_iso()))
        r = selected_apply.run(batch, profile=live, execute=lambda j, m, d: dict(result), emit=lambda *a, **k: None, session_ok=lambda *a: True)
    with core.db() as db:
        db.execute("UPDATE form_attempts SET at='2026-01-01T00:00:00+00:00'")
        if not n: db.execute("UPDATE jobs SET status='scored'")
    ready, why = career_apply_select.eligible(live, None, 10, False)
    assert [j["id"] for j in ready] == [jid], f"the page was never opened, yet the job is not tried again: {why}"


# ---------------------------------------------------------------- searches


def test_throttled_linkedin_details_stop(monkeypatch):
    calls = []
    def bun(args, timeout=75):
        calls.append(args[0])
        if args[0] == "search": return json.dumps({"results": [{"id": f"{len(calls)}{i}", "url": f"https://www.linkedin.com/jobs/view/{len(calls)}{i}", "title": "Engineer", "company": "X"} for i in range(8)]})
        raise RuntimeError('{"error":"Request failed: 429 Too Many Requests","code":"DETAIL_FAILED"}')
    monkeypatch.setattr(autopilot, "_bun", bun); monkeypatch.setattr(time, "sleep", lambda s: None)
    p = {**ME, "search": {**ME["search"], "keywords": ["a", "b", "c"], "locations": ["Pune", "Mumbai"]}}
    autopilot.discover_linkedin(p, autopilot.cfg(p), 30)
    assert calls.count("detail") <= 3 and autopilot.platform_blocked("linkedin_search")


def test_naukri_page_without_known_cards_is_not_a_normal_empty_day(monkeypatch, pushes):
    class R: stdout, stderr, returncode = "", "devops / pune: 0 new cards\ndone: 0 jobs\n", 0
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R)
    for _ in range(10): autopilot.discover_naukri(ME, autopilot.cfg(ME), 30)
    notes = autopilot._phase_notes({"discovered": {"naukri": 0}, "scoring": {"scored": 0, "skipped": 0}, "discovered_jobs": [], "discovered_jobs_total": 0}, False)
    assert len(pushes) == 1 or any("Naukri" in n for n in notes)


def test_crashed_naukri_search_is_visible(monkeypatch, pushes):
    class R: stdout, stderr, returncode = "", "Traceback ...\nplaywright._impl._errors.Error: Executable doesn't exist at /app/.browsers/chromium", 1
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R)
    autopilot._NETWORK_ISSUES.clear()
    autopilot.discover_naukri(ME, autopilot.cfg(ME), 30)
    pause = autopilot.platform_blocked("naukri_search") or autopilot._NETWORK_ISSUES.get("naukri_search", "")
    assert pause or pushes


def test_missing_browser_and_changed_naukri_page(monkeypatch, capsys):
    """The real naukri_discover.main with a page object: full of jobs, but the class names it knows are gone."""
    import naukri_discover, obscura_client, login_helper
    class Page:
        def goto(self, *a, **k): return types.SimpleNamespace(status=200, headers={})
        def wait_for_function(self, *a, **k): pass
        def wait_for_timeout(self, *a): pass
        def title(self): return "DevOps Jobs In Pune - 1248 DevOps Job Vacancies"
        def query_selector_all(self, s): return []
        def query_selector(self, s): return None
    ctx = types.SimpleNamespace(pages=[Page()], close=lambda: None)
    class PW:
        def __enter__(self): return types.SimpleNamespace()
        def __exit__(self, *a): return False
    monkeypatch.setattr(naukri_discover, "sync_playwright", PW)
    monkeypatch.setattr(obscura_client, "sync_obscura_context", lambda *a, **k: ctx)
    monkeypatch.setattr(login_helper, "keep_session", lambda *a, **k: 0)
    naukri_discover.main({"queries": [["devops", "pune"], ["cloud", "pune"]], "per_query": 8, "max_total": 30})
    out = capsys.readouterr()
    assert out.out.strip(), "six pages titled '1248 job vacancies' read as zero jobs, and nothing says the page could not be read"


def test_a_quiet_naukri_day_is_no_outage(monkeypatch, pushes):
    out = 'PAGES {"read": 2, "cards": 0, "unreadable": 0}\n'
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=out, stderr="", returncode=0))
    for _ in range(5):
        autopilot.discover_naukri(ME, autopilot.cfg(ME), 30)
    assert not pushes and not services.state("naukri_search")


def test_a_full_disk_is_told_once_and_shown_but_never_fails_the_health_check(monkeypatch, pushes):
    import server
    example = yaml.safe_load((Path(core.__file__).parents[1] / "profile.example.yaml").read_text(encoding="utf-8"))
    monkeypatch.setattr(core, "load_profile", lambda: example)
    free = [1_000_000]
    monkeypatch.setattr("shutil.disk_usage", lambda p: types.SimpleNamespace(total=3_300_000_000, used=0, free=free[0]))
    for hour in (9, 11, 13):
        scheduler._disk(ME, datetime(2027, 1, 1, hour))
    assert len(pushes) == 1 and services.down_now()["disk"] and '"disk_free_mb": 1' in json.dumps(server.HANDLERS["hub_status"]({}), default=str)
    assert scheduler.health_status()[0] or "disk" not in scheduler.health_status()[1]
    free[0] = 3_000_000_000
    scheduler._disk(ME, datetime(2027, 1, 1, 15))
    assert not services.down_now()
