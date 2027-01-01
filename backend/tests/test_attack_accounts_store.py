"""Attack on accounts, undo, taps and restarts, without a browser. Every person, employer and page is invented."""
import json
import threading
from pathlib import Path

import pytest

import alerts
import apply_confirm
import autopilot
import career_apply_select
import core
import durable
import review_inbox
import selected_apply as sa
import site_accounts as acc
from flow_world import ME, Imap, _undo, job, prof, pushes, raw, spawned, task  # noqa: F401
from test_flow_evidence import _uncertain
from test_undo_owner_answer import not_sent, shown, state_of_everything, uncertain

MAIL = ("Globex <jobs@globex.com>", "Thank you for applying for Data Engineer", "Thank you for applying. We received your application.")


@pytest.fixture
def secrets_dir(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    monkeypatch.setattr(core, "SECRETS", d)
    return d


# ---------------------------------------------------------------- undo: who may start the job afterwards
def _undone(jid):
    assert review_inbox.act("mark_applied", [jid])["done"] == [jid]
    assert review_inbox.act("undo", [jid])["done"] == [jid]
    with core.db() as db:
        assert durable.held_for_owner(db, jid)


def test_the_scheduled_post_scan_leaves_an_undone_job_alone(prof, spawned, monkeypatch):
    """post_scan with "apply to good matches" runs by itself every few hours. It finds the job again in a hiring post."""
    import post_scanner
    url = "https://jobs.lever.co/acme/1b2c3d4e-0000-4000-8000-000000000001"
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,jd_emails) VALUES('post',?,'Data Engineer','Acme','Pune, India','scored',80,'[]','[]')", (url,)).lastrowid
    _undone(jid)
    assert not sa.enqueue(prof, [jid], False).get("jobs") and not spawned  # held for every other automatic run
    monkeypatch.setattr(autopilot, "save_job", lambda j: False)  # known already
    lead = {"role": "Data Engineer", "company": "Acme", "location": "Pune, India", "excerpt": "We are hiring", "links": [url], "apply_links": [url], "emails": []}
    out = post_scanner.auto_apply(prof, [lead], False, log=lambda *a: None)
    with core.db() as db:
        held = durable.held_for_owner(db, jid)
    assert not spawned and held, (out, [c["args"] for c in spawned])


def test_another_copy_of_an_undone_vacancy_is_not_applied_to_by_itself(prof, spawned):
    jid = job(1)
    with core.db() as db:
        r = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        other = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('naukri',"
                           "'https://www.naukri.com/job-listings-devops-engineer-1-acme-1-pune-1-to-3-years-010125000001',?,?,?,'scored',80,'[]')",
                           (r["title"], r["company"], r["location"])).lastrowid
    _undone(jid)
    out = sa.enqueue(prof, [other], False)
    assert not spawned, out


# ---------------------------------------------------------------- undo and mail
def test_mark_applied_then_mail_then_undo_ends_as_applied_again(prof, monkeypatch):
    jid = uncertain()
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    mail = raw(*MAIL)
    review_inbox.act("mark_applied", [jid])
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([mail]))
    out = review_inbox.act("undo", [jid])
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([mail]))
    assert task(jid)["job_status"] == "applied", (out, task(jid))


def test_not_sent_then_the_employers_mail_arrives(prof, monkeypatch, spawned):
    """He tapped "not sent" although it had gone out; then the receipt comes. A second application must not be possible."""
    jid = uncertain()
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    not_sent(jid)
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([raw(*MAIL)]))
    out = sa.enqueue(prof, [jid], False)
    assert task(jid)["job_status"] in ("applied", "form_unconfirmed") or out.get("error"), (out, task(jid)["state"])


# ---------------------------------------------------------------- double taps at the same moment
@pytest.mark.parametrize("round_", range(4))
def test_many_taps_at_once_leave_one_consistent_answer(prof, round_):
    jid = uncertain()
    before = state_of_everything()
    t = task(jid)["id"]
    gate, errors = threading.Barrier(9), []

    def tap(action):
        gate.wait()
        try:
            review_inbox.act(action, [jid], task_ids={str(jid): t})
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{action}: {exc!r}")
    threads = [threading.Thread(target=tap, args=(a,)) for a in ("mark_applied", "not_applied", "undo") * 3]
    [x.start() for x in threads]
    [x.join(60) for x in threads]
    assert not errors
    row, now = task(jid), None
    pairs = {("form_unconfirmed", "form_unconfirmed"), ("applied", "applied"), ("reviewed_not_submitted", "new"), ("reviewed_not_submitted", "scored"),
             ("reviewed_not_submitted", "applied")}  # the last: first "not sent", then "applied"
    assert (row["state"], row["job_status"]) in pairs
    for _ in range(4):
        if not review_inbox.act("undo", [jid])["done"]:
            break
    now = state_of_everything()
    assert [r["status"] for r in now["jobs"]] == [r["status"] for r in before["jobs"]]
    assert [r["status"] for r in now["applications"]] == [r["status"] for r in before["applications"]]
    assert task(jid)["state"] == "form_unconfirmed"


# ---------------------------------------------------------------- an account another job is just creating
BUSY = {"status": "login", "account_issue": "signup_in_progress", "reason": "needs an account / login", "submission_attempted": False,
        "submission_confirmed": False}


def _career_job():
    url = "https://jobs.lever.co/acme/1b2c3d4e-0000-4000-8000-000000000001"
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,jd_emails) VALUES('career',?,'Data Engineer','Acme','Pune, India','scored',80,'[]','[]')",
                          (url,)).lastrowid


def _run_once(jid, prof, spawned, monkeypatch, result):
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    out = sa.enqueue(prof, [jid], False)
    assert out.get("jobs") == 1, out
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=lambda *a: dict(result), emit=lambda *a, **k: None)


def test_a_job_that_met_a_busy_sign_up_is_really_tried_again(prof, spawned, monkeypatch):
    jid = _career_job()
    _run_once(jid, prof, spawned, monkeypatch, BUSY)
    t = task(jid)
    assert t["result"]["reason_code"] == "signup_in_progress" and t["state"] == "retryable"
    outlook = shown(jid)["retry"]
    ready = [j["id"] for j in career_apply_select.eligible(prof, None, None, dry=False)[0]]
    assert outlook["automatic"] and (ready == [jid]), f"the app says {outlook['text']!r}, the next run takes {ready}"


def test_two_busy_sign_ups_do_not_use_up_the_attempts_of_a_job(prof, spawned, monkeypatch):
    jid = _career_job()
    for _ in range(2):
        _run_once(jid, prof, spawned, monkeypatch, BUSY)
    assert shown(jid)["retry"]["automatic"], shown(jid)["retry"]


# ---------------------------------------------------------------- the store of the accounts
def test_a_damaged_store_is_not_overwritten_by_the_next_sign_up(secrets_dir):
    """A cut-off or damaged file: the passwords in it are the only copy. The next sign-up must not replace the whole file."""
    acc.create("careers.one.example", "asha@example.com")
    acc.create("careers.two.example", "asha@example.com")
    f = secrets_dir / acc.FILE
    whole = f.read_text()
    f.write_text(whole[:-3])  # the end is missing
    try:
        acc.create("careers.three.example", "asha@example.com", pending=True)
    except Exception:  # noqa: BLE001 - refusing is right
        pass
    kept = [p for p in secrets_dir.iterdir() if p.is_file() and "careers.one.example" in p.read_text(errors="replace")]
    assert kept, "both saved logins are gone for good"


def test_the_store_is_forced_to_disk_before_a_sign_up_is_sent(secrets_dir, monkeypatch):
    """mark_sent promises: after a crash the password is known. Without fsync a power cut leaves an empty file."""
    import os
    synced = []
    monkeypatch.setattr(os, "fsync", lambda fd: synced.append(fd))
    pw = acc.reserve("careers.one.example", "asha@example.com")
    acc.mark_sent("careers.one.example", pw)
    assert synced


@pytest.mark.parametrize("a,b", [
    ("https://careers.smartrecruiters.com/login?next=1", "https://careers.smartrecruiters.com/login"),
    ("https://career5.successfactors.eu/career?career_ns=login", "https://career5.successfactors.eu/career?career_ns=login&x=2"),
    ("https://apply.workable.com/login", "https://apply.workable.com/login/"),
])
def test_a_shared_portal_page_without_the_employers_name_never_shares_one_password(secrets_dir, a, b):
    """Employer one signs up on a wall that does not name it; later employer two shows the same kind of wall."""
    from urllib.parse import urlsplit
    one = acc.account_key(a, urlsplit(a).hostname)
    pw = acc.reserve(one, "asha@example.com")
    acc.mark_sent(one, pw)
    acc.confirm(one, proven=True)
    two = acc.account_key(b, urlsplit(b).hostname)
    assert not acc.get(two), f"the password of the first employer is typed at the second one ({two})"


def test_the_saved_account_is_found_on_the_employers_other_sign_in_host(secrets_dir):
    pw = acc.reserve("careers.nordwind.example", "asha@example.com")
    acc.mark_sent("careers.nordwind.example", pw)
    acc.confirm("careers.nordwind.example", proven=True)
    assert acc.known_key("login.nordwind.example") == "careers.nordwind.example"
    used = [p for p in Path(core.__file__).parent.glob("*.py") if p.read_text(encoding="utf-8").count("known_key(") > (p.name == "site_accounts.py")]
    assert used, "known_key() is built and nobody calls it: the wall on login.nordwind.example starts a second sign-up"


def test_two_taps_on_done_and_create_account_are_not_lost(prof, tmp_path, monkeypatch):
    """He taps "create one for me" and, impatient, Done at once: his wish must reach the page before the window closes."""
    import attention
    import remote_view
    monkeypatch.setattr(attention, "available", lambda p=None: True)
    made = []
    rid = attention.request("login", "Nordwind", "https://careers.nordwind.example/login", "Sign in", "", ME)

    class Page:
        url, viewport_size = "https://careers.nordwind.example/login", {"width": 800, "height": 600}
        def title(self): return "x"
        def is_closed(self): return False
        def screenshot(self, **k): return b"\xff\xd8\xff\xe0" + b"0" * 64
        def wait_for_timeout(self, ms): pass
    remote_view.on_create_account(rid, lambda: made.append(1))

    def hook(r):
        return remote_view.session(r, Page())
    tapped = []

    def cleared():
        if not tapped:
            tapped.append(1)
            remote_view.enqueue_batch(rid, [{"type": "create_account"}])
            attention.resolve(rid, "done")
        return False
    attention.wait(rid, cleared, poll=0.01, sleep=lambda s: None, wait_hook=hook)
    assert made


# ---------------------------------------------------------------- alerts
def test_a_captcha_he_solved_is_not_called_his_answer(prof, spawned, monkeypatch, pushes):
    """He typed nothing: "Your answer is kept" is not true."""
    import attention
    import time
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)

    def execute(j, m, d):
        with attention._db() as c:
            c.execute("INSERT INTO attention(kind,site,url,job,reason,status,created,expires,run_id) VALUES('human_check','Acme','',?,'CAPTCHA','done',?,?,'run-1')",
                      (f"{j['title']} @ {j['company']}", time.time(), time.time() + 900))
        return {"status": "error", "reason_code": "http_error", "submission_attempted": False, "submission_confirmed": False, "reason": "The page did not open."}
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)
    alerts.deliver(prof)
    text = " ".join(" ".join(p) for p in pushes)
    assert "answer is kept" not in text and "after your answers" not in text, text


# ---------------------------------------------------------------- the live version's database
@pytest.mark.parametrize("stage", ["claimed", "navigation", "form_scan", "drawer", "confirmation"])
@pytest.mark.parametrize("attempted", [False, True])
def test_a_task_the_live_version_left_running_is_judged_as_it_judges_it(prof, spawned, monkeypatch, stage, attempted, tmp_path):
    """453e976 stored this row and the server was replaced. What was uncertain for the version that wrote it stays uncertain.
    ("apply_click" without an attempt is left out: there 453e976 had only opened a form, its two unannounced presses leave "form_scan".)"""
    import subprocess
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)
    raw_stage = json.dumps({"stage": stage, "attempted": attempted})
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='running',stage=?", (raw_stage,))
    old = subprocess.run(["git", "show", "453e976:backend/hub/durable.py"], capture_output=True, text=True, encoding="utf-8", cwd=core.__file__.rsplit("core.py", 1)[0])
    if old.returncode:
        pytest.skip("the live version's source is not in this checkout")
    ns: dict = {"__name__": "old_durable"}
    exec(compile(old.stdout, "old_durable.py", "exec"), ns)
    was_uncertain = ns["may_be_sent"](json.loads(raw_stage)) or stage == "form_scan"
    monkeypatch.undo_status()
    sa.reconcile()
    now = task(jid)["state"]
    assert (now == "needs_review") == was_uncertain, (stage, attempted, now)
