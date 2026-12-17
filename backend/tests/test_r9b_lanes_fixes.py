"""Round 9b fixes for the apply lanes: one consistent cap read (L1), one vacancy per lane (L2), unconfirmed
submissions hold their slot (L5), failed lane spawns (L6), the account store (L8), emailed codes (L9), the last free
slot (L10), the split career budget (L12) and the per-job run ids (A1). Fake executors, isolated DBs, no network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime
import json
import sys
import threading
import time
import types

import pytest

import autopilot
import career_apply
import core
import selected_apply
from test_r9_lanes import _add_job, candidate  # noqa: F401 - pytest fixture

REAL_APPLIED_TODAY = core.applied_today
APPLIED = {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}


def _add_application(url, *, platform="career", status="applied"):
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                   (platform, "Eng", "Co", "IN", url, status, core.now_iso()))


def _vacancy_job(url, *, source="career", company="Acme Corp", title="Platform Engineer", location="Pune, India"):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) "
                          "VALUES(?,?,?,?,?,'scored',80,'[]')", (source, url, title, company, location)).lastrowid


def _quiet(**kw):
    return dict(emit=lambda *a, **k: None, session_ok=lambda *a: True, **kw)


def _race(monkeypatch, *, late_method: str):
    """Old code read today's applications and the other running tasks in two queries. Pause the late lane between
    them (inside its _other_running_live_tasks call for `late_method`) until the early lane has finished."""
    early_executing, late_read, early_done = threading.Event(), threading.Event(), threading.Event()
    real = getattr(selected_apply, "_other_running_live_tasks", None)

    def paused(db, **kw):
        if threading.current_thread().name == "late" and kw.get("method", "") == late_method and not late_read.is_set():
            late_read.set()
            early_done.wait(timeout=5)
        return real(db, **kw)

    if real is not None:
        monkeypatch.setattr(selected_apply, "_other_running_live_tasks", paused)

    def execute(job, method, dry):
        if threading.current_thread().name == "early":
            early_executing.set()
            late_read.wait(timeout=2)
        return dict(APPLIED)
    return early_executing, early_done, execute


def _run_race(candidate, early_task, late_task, events):
    early_executing, early_done, execute = events
    out = {}

    def early():
        try:
            out["early"] = selected_apply.run(early_task, profile=candidate, execute=execute, **_quiet())
        finally:
            early_done.set()

    def late():
        out["late"] = selected_apply.run(late_task, profile=candidate, execute=execute, **_quiet())

    t1 = threading.Thread(target=early, name="early")
    t1.start()
    assert early_executing.wait(timeout=5)
    t2 = threading.Thread(target=late, name="late")
    t2.start()
    t1.join(10)
    t2.join(10)
    return out["early"], out["late"]


# ---------------------------------------------------------------- L1
def test_l1_total_cap_counts_a_lane_that_finishes_between_the_two_reads(candidate, monkeypatch):
    monkeypatch.setattr(core, "applied_today", REAL_APPLIED_TODAY)
    candidate["limits"]["max_applies_per_day_total"] = 5
    for i in range(4):
        _add_application(f"https://careers.example.com/past/{i}")
    company = selected_apply.enqueue(candidate, [_add_job("https://careers.example.com/jobs/1101")], False)
    board = selected_apply.enqueue(candidate, [_add_job("https://www.linkedin.com/jobs/view/1102", source="linkedin")], False)
    early, late = _run_race(candidate, company["task_id"], board["task_id"], _race(monkeypatch, late_method=""))
    assert early["applied"] + late["applied"] == 1, (early, late)
    assert late["cancelled"] == 1


def test_l1_career_cap_counts_a_lane_that_finishes_between_the_two_reads(candidate, monkeypatch):
    candidate["limits"]["max_applies_per_day_total"] = 20
    candidate["autopilot"]["career_apply_max_per_day"] = 5
    for i in range(4):
        _add_application(f"https://careers.example.com/past-c/{i}")
    queued = selected_apply.enqueue(candidate, [_add_job("https://careers.example.com/jobs/1111"),
                                                _add_job("https://careers.example.com/jobs/1112")], False)
    t1, t2 = (lane["task_id"] for lane in queued["lanes"])
    early, late = _run_race(candidate, t1, t2, _race(monkeypatch, late_method="career"))
    assert early["applied"] + late["applied"] == 1, (early, late)
    assert late["results"][0]["reason"] == "Career application cap reached."


# ---------------------------------------------------------------- L2
def test_l2_two_copies_of_one_vacancy_in_two_company_lanes_submit_once(candidate, monkeypatch):
    j1 = _vacancy_job("https://careers.acme.example/jobs/1")
    j2 = _vacancy_job("https://jobs.lever.co/acme/2")
    first = selected_apply.enqueue(candidate, [j1], False)
    # The second copy is refused at enqueue time already: the first copy has a live run in progress.
    refused = selected_apply.enqueue(candidate, [j2], False)
    assert "error" in refused and refused["skipped"][0]["job_id"] == j2
    # Even when both copies are already queued in two lanes (e.g. an older server queued them), only one runs.
    now = core.now_iso()
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
                   "VALUES(?,?,'career',?,0,'queued','scored',?,?)", ("f" * 32, j2, "https://jobs.lever.co/acme/2", now, now))
    barrier = threading.Barrier(2)
    real_allowed = core.real_actions_allowed

    def synced(p):
        try:
            barrier.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return real_allowed(p)

    monkeypatch.setattr(core, "real_actions_allowed", synced)
    calls = []

    def execute(job, method, dry):
        calls.append(job["id"])
        time.sleep(0.05)
        return dict(APPLIED)

    with ThreadPoolExecutor(max_workers=2) as pool:
        later = pool.submit(selected_apply.run, "f" * 32, profile=candidate, execute=execute, **_quiet())
        earlier = pool.submit(selected_apply.run, first["task_id"], profile=candidate, execute=execute, **_quiet())
        r_late, r_early = later.result(timeout=10), earlier.result(timeout=10)
    assert calls == [j1], "the earlier task wins; the later copy never reaches the executor"
    assert r_early["applied"] == 1 and r_late["cancelled"] == 1
    assert "Another copy of this vacancy" in r_late["results"][0]["reason"]


def test_l2_a_running_copy_blocks_the_claim_of_an_earlier_queued_copy(candidate):
    j1 = _vacancy_job("https://careers.acme.example/jobs/11")
    j2 = _vacancy_job("https://jobs.lever.co/acme/12")
    queued = selected_apply.enqueue(candidate, [j1], False)
    now = core.now_iso()
    with core.db() as db:  # another worker already runs the other copy
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
                   "VALUES(?,?,'career',?,0,'running','scored',?,?)", ("e" * 32, j2, "https://jobs.lever.co/acme/12", now, now))
    out = selected_apply.run(queued["task_id"], profile=candidate, execute=lambda *a: pytest.fail("duplicate ran"), **_quiet())
    assert out["cancelled"] == 1
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (j1,)).fetchone()[0] == "scored"


# ---------------------------------------------------------------- L5
def test_l5_unconfirmed_live_submission_holds_its_slot_until_resolved(candidate, monkeypatch):
    import apply_confirm
    candidate["limits"]["max_applies_per_day_total"] = 1
    first = _add_job("https://careers.example.com/jobs/1501")
    queued = selected_apply.enqueue(candidate, [first], False)
    unconfirmed = {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "filled": 3}
    selected_apply.run(queued["task_id"], profile=candidate, execute=lambda *a: dict(unconfirmed), **_quiet())
    second = _add_job("https://careers.example.com/jobs/1502")
    assert "error" in selected_apply.enqueue(candidate, [second], False)
    with core.db() as db:
        assert selected_apply.career_cap_available(candidate, db, False) is False
        task = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=?", (first,)).fetchone())
    # The employer confirms the first one later: still one application today, never two.
    cand = {"task_id": task["id"], "job_id": first, "state": task["state"], "method": "career",
            "target_url": task["target_url"], "result": json.loads(task["result"])}
    assert apply_confirm._confirm(cand, {"sent_at": time.time(), "message_id": "<m1@example.test>"})
    with core.db() as db:
        assert selected_apply._cap_usage(db) == (1, 1)


def test_l5_an_interrupted_live_attempt_counts_until_reviewed(candidate):
    candidate["limits"]["max_applies_per_day_total"] = 1
    jid = _add_job("https://careers.example.com/jobs/1511")
    now = core.now_iso()
    with core.db() as db:
        tid = db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
            "VALUES(?,?,'career',?,0,'needs_review','scored',?,?,?)",
            ("d" * 32, jid, "https://careers.example.com/jobs/1511", now, now,
             json.dumps({"status": "needs_review", "reason": "The run stopped during an application.",
                         "submission_confirmed": False}))).lastrowid
        assert selected_apply._cap_usage(db) == (1, 1)
    selected_apply.review(jid, tid, "not_submitted")
    with core.db() as db:
        assert selected_apply._cap_usage(db) == (0, 0)


# ---------------------------------------------------------------- L6 + A1
def test_l6_failed_lane_jobs_are_listed_in_skipped_and_a1_maps_each_job_to_its_lane(candidate, monkeypatch):
    c1 = _add_job("https://careers.example.com/jobs/1601")
    c2 = _add_job("https://careers.example.com/jobs/1602")
    l1 = _add_job("https://www.linkedin.com/jobs/view/1603", source="linkedin")

    def flaky(kind, argv, cwd, env, dry_run, args):
        if args["lane"] == "career-1":
            raise OSError("could not exec")
        return {"run_id": f"ok-{args['lane']}", "dry_run": dry_run}

    monkeypatch.setattr(core, "spawn", flaky)
    res = selected_apply.enqueue(candidate, [c1, c2, l1], False)
    assert res["jobs"] == 2 and res["run_ids"] == ["ok-board", "ok-career-2"] and res["run_id"] == "ok-board"
    failed = [s for s in res["skipped"] if s["job_id"] == c1]
    assert failed and "could not start" in failed[0]["reason"]
    assert res["job_run_ids"] == {str(l1): "ok-board", str(c2): "ok-career-2"}


def test_a1_single_lane_response_has_job_run_ids(candidate):
    jid = _add_job("https://careers.example.com/jobs/1611")
    res = selected_apply.enqueue(candidate, [jid], True)
    assert res["job_run_ids"] == {str(jid): res["run_id"]}


# ---------------------------------------------------------------- L10
def test_l10_board_fallback_may_use_the_last_free_slot(candidate, monkeypatch):
    import career_resolve
    candidate["limits"]["max_applies_per_day_total"] = 1
    target = "https://boards.greenhouse.io/example/jobs/1001"
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, url: url)
    jid = _add_job("https://www.linkedin.com/jobs/view/1001", source="linkedin")
    queued = selected_apply.enqueue(candidate, [jid], False)
    seen = []

    def execute(job, method, dry):
        seen.append(method)
        if method == "linkedin":
            return {"status": "no_form", "reason_code": "external_route", "external_evidence": "explicit_apply_link",
                    "external_url": target, "submission_attempted": False, "submission_confirmed": False}
        return dict(APPLIED)

    out = selected_apply.run(queued["task_id"], profile=candidate, execute=execute, **_quiet())
    assert seen == ["linkedin", "career"] and out["applied"] == 1


def test_l10_assisted_retry_may_use_the_last_free_slot(candidate, monkeypatch, tmp_path):
    candidate["limits"]["max_applies_per_day_total"] = 1
    jid = _add_job("https://careers.example.com/jobs/1021")
    jobs = [{"id": jid, "url": "https://careers.example.com/jobs/1021", "title": "Software Engineer", "company": "ExampleCo"}]

    class PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False

    class Ctx:
        def __init__(self, mode):
            self.mode, self.pages = mode, [object()]

        def set_default_timeout(self, ms):
            pass

        set_default_navigation_timeout = set_default_timeout

        def close(self):
            pass

    class Browser:
        def new_context(self, **k):
            return Ctx("headless")

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: PW()))
    monkeypatch.setattr(career_apply, "ROOT", tmp_path)
    ran = []

    def apply_one(ctx, job, F, dry, ask=None, human=None, account=None, ask_user=None, **k):
        ran.append(ctx.mode)
        if ctx.mode == "headless":
            return {"job_id": job["id"], "status": "captcha", "reason": "x", "submission_attempted": False,
                    "submission_confirmed": False}
        return {"job_id": job["id"], **APPLIED}

    monkeypatch.setattr(career_apply, "apply_one", apply_one)
    monkeypatch.setattr(career_apply, "make_human", lambda profile, job: (lambda page, kind, reason: True))
    monkeypatch.setattr(career_apply, "make_account", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    out = career_apply.run_batch(candidate, jobs, False, emit=lambda *a: None, pause=(0, 0),
                                 launch_fn=lambda p, headless=True: Browser(), visible_fn=lambda p: Ctx("visible"))
    assert ran == ["headless", "visible"]
    assert out[0]["status"] == "applied"


# ---------------------------------------------------------------- L12
def test_l12_split_lanes_share_the_career_run_budget(candidate, monkeypatch):
    import career_resolve
    candidate["autopilot"]["career_apply_max_per_run"] = 1
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, url: url)
    native = _add_job("https://careers.example.com/jobs/1201")
    board = _add_job("https://www.linkedin.com/jobs/view/1202", source="linkedin")
    res = selected_apply.enqueue(candidate, [native, board], True)
    params = {lane["lane"]: json.loads(s["argv"][2]) for lane, s in zip(res["lanes"], candidate["_spawned"])}
    seen = []

    def execute(job, method, dry):
        seen.append(method)
        if method == "linkedin":
            return {"status": "no_form", "reason_code": "external_route", "external_evidence": "explicit_apply_link",
                    "external_url": "https://boards.greenhouse.io/example/jobs/1202",
                    "submission_attempted": False, "submission_confirmed": False}
        return {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False}

    for lane in ("career-1", "board"):  # what the worker's __main__ passes on
        p = params[lane]
        selected_apply.run(p["task_id"], profile=candidate, execute=execute, lane=p.get("lane") or "",
                           career_reserved=int(p.get("career_reserved") or 0), **_quiet())
    assert seen == ["career", "linkedin"], "the board lane must not start a second employer attempt"


# ---------------------------------------------------------------- L8
@pytest.fixture
def secrets_dir(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    monkeypatch.setattr(core, "SECRETS", d)
    return d


def test_l8_two_lanes_creating_accounts_keep_both(secrets_dir, monkeypatch):
    import site_accounts
    real_load = site_accounts._load
    barrier = threading.Barrier(2)

    def slow_load():
        data = real_load()
        try:
            barrier.wait(timeout=0.5)
        except threading.BrokenBarrierError:
            pass
        return data

    monkeypatch.setattr(site_accounts, "_load", slow_load)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(site_accounts.create, "careers.alpha.example", "me@example.com")
        b = pool.submit(site_accounts.create, "careers.beta.example", "me@example.com")
        pa, pb = a.result(timeout=10), b.result(timeout=10)
    monkeypatch.setattr(site_accounts, "_load", real_load)
    assert site_accounts.get("careers.alpha.example")["password"] == pa
    assert site_accounts.get("careers.beta.example")["password"] == pb


def test_l8_a_pending_signup_on_the_same_host_is_not_replaced_by_another_lane(secrets_dir):
    import site_accounts
    pw = site_accounts.create("careers.acme.example", "me@example.com", pending=True)
    other = []

    def lane_two():
        try:
            other.append(site_accounts.create("careers.acme.example", "me@example.com", pending=True))
        except site_accounts.SignUpInProgress:
            other.append("refused")

    t = threading.Thread(target=lane_two)
    t.start()
    t.join(10)
    assert other == ["refused"]
    # The lane that started the sign-up can still retry it (simple password) and confirm it.
    pw2 = site_accounts.create("careers.acme.example", "me@example.com", simple=True, pending=True)
    site_accounts.confirm("careers.acme.example")
    assert pw2 != pw and site_accounts.get("careers.acme.example")["password"] == pw2


# ---------------------------------------------------------------- L9
def _gh_mail(company, code, sent_at, msg_id):
    m = EmailMessage()
    m["From"] = "Greenhouse <no-reply@us.greenhouse-mail.io>"
    m["Subject"] = f"Security code for your application to {company}"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m["Message-ID"] = msg_id
    m.set_content(f"Copy and paste this code into the security code field on your application: # {code}")
    return m.as_bytes()


class _Imap:
    def __init__(self, inbox):
        self.inbox = inbox

    def login(self, user, pw):
        pass

    def select(self, box, readonly=False):
        self.box = box
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        n = len(self.inbox) if self.box == "INBOX" else 0
        return "OK", [" ".join(str(i + 1) for i in range(n)).encode()]

    def fetch(self, num, what):
        return "OK", [(b"1", self.inbox[int(num) - 1])]

    def logout(self):
        pass


PROFILE_MAIL = {"hr_outreach": {"gmail_user": "me@example.com"}}


def test_l9_two_lanes_on_one_ats_each_get_their_own_code(monkeypatch):
    import verify_mail
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    # Beta's mail is the newest: before the fix both lanes took it.
    inbox = [_gh_mail("Alpha Labs", "AAAA1111", since + 1, "<a@gh>"), _gh_mail("Beta Works", "BBBB2222", since + 2, "<b@gh>")]
    barrier = threading.Barrier(2)

    def waiter(company):
        barrier.wait(timeout=5)
        return verify_mail.wait_for(PROFILE_MAIL, "job-boards.greenhouse.io", since, timeout=0, company=company,
                                    imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(waiter, "Alpha Labs")
        b = pool.submit(waiter, "Beta Works")
        assert a.result(timeout=10)["code"] == "AAAA1111"
        assert b.result(timeout=10)["code"] == "BBBB2222"


def test_l9_an_unbound_code_is_used_once(monkeypatch):
    import verify_mail
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    m = EmailMessage()
    m["From"] = "no-reply@myworkday.com"
    m["Subject"] = "Verify"
    m["Date"] = format_datetime(datetime.fromtimestamp(since + 1, timezone.utc))
    m["Message-ID"] = "<w@wd>"
    m.set_content("Your verification code is 482913")
    inbox = [m.as_bytes()]
    got = [verify_mail.wait_for(PROFILE_MAIL, "acme.wd5.myworkdayjobs.com", since, timeout=0,
                                imap_factory=lambda: _Imap(inbox), sleep=lambda s: None) for _ in range(2)]
    assert got == [{"code": "482913", "link": None}, {}]


def test_l9_without_the_vendor_wait_lock_only_a_bound_code_is_taken(monkeypatch):
    import site_accounts
    import verify_mail
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    inbox = [_gh_mail("Gamma", "GGGG3333", since + 1, "<g@gh>")]
    unbound = EmailMessage()
    unbound["From"] = "no-reply@greenhouse-mail.io"
    unbound["Subject"] = "Your verification code"
    unbound["Date"] = format_datetime(datetime.fromtimestamp(since + 2, timezone.utc))
    unbound["Message-ID"] = "<u@gh>"
    unbound.set_content("Your verification code is 551177")
    inbox.append(unbound.as_bytes())
    holding, release = threading.Event(), threading.Event()

    def other_lane():
        with site_accounts.file_lock(verify_mail._wait_lock_path("job-boards.greenhouse.io"), 5):
            holding.set()
            release.wait(5)

    t = threading.Thread(target=other_lane)
    t.start()
    assert holding.wait(5)
    try:
        got = verify_mail.wait_for(PROFILE_MAIL, "job-boards.greenhouse.io", since, timeout=0, company="Delta",
                                   imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)
        assert got == {}, "Gamma's code is another employer's; the unbound code waits for the lane holding the lock"
    finally:
        release.set()
        t.join(5)
