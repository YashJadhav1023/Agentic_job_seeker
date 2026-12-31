"""Shared world of the test_flow_* recovery tests: synthetic profile, jobs, tasks, mails. No site, mail or model is contacted."""
import imaplib
import json
import time
import uuid
from datetime import datetime, timezone
from email.utils import format_datetime

import pytest

import autopilot
import core
import notify
import selected_apply as sa


LI = "https://www.linkedin.com/jobs/view/12345678{}"


@pytest.fixture
def prof(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir(exist_ok=True)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 synthetic")
    p = {
        "applicant": {"name": "Asha Rao", "email": "asha@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 100, "max_applies_per_run_per_platform": 100},
        "hr_outreach": {"gmail_user": "asha@example.test", "min_confidence": "medium", "max_emails_per_day": 10,
                        "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
        "search": {"keywords": ["Engineer"], "locations": ["Pune"]},
        "autopilot": {"career_apply_max_per_run": 10, "career_apply_max_per_day": 40},
    }
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "data" / "STOP")
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "")
    monkeypatch.setattr("notify.push", lambda *a, **k: True)
    with core.db():
        pass
    return p


def job(n=1, status="scored", company="Acme", title="DevOps Engineer"):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('linkedin',?,?,?,'Pune, India',?,80,'[]')",
                          (LI.format(n), f"{title} {n}", f"{company} {n}", status)).lastrowid


def task(jid):
    with core.db() as db:
        r = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,)).fetchone())
        r["job_status"] = db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    r["result"] = json.loads(r["result"])
    return r


@pytest.fixture
def spawned(monkeypatch):
    calls = []

    def spawn(kind, argv, cwd, env, dry_run, args):
        rid = f"run-{len(calls) + 1}"
        calls.append({"rid": rid, "kind": kind, "argv": argv, "env": env, "args": args})
        with core.db() as db:  # registered like core._launch does; the process id is one that does not exist
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (rid, kind, json.dumps(args), core.now_iso(),
                                                                  str(core.RUNS / f"{rid}.log"), 0, int(dry_run)))
        return {"run_id": rid, "dry_run": dry_run}
    monkeypatch.setattr(core, "spawn", spawn)
    return calls


class Killed(BaseException):
    """The container goes away (redeploy, OOM kill): no Python handler of the worker writes anything afterwards."""


def run_until_killed(ids, prof, spawned, monkeypatch, at):
    """Start a real selected run and kill the worker inside job 1. at(job) -> what the worker had done by then."""
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert sa.enqueue(prof, ids, False)["jobs"] == len(ids)
    batch = json.loads(spawned[-1]["argv"][2])["task_id"]

    def execute(j, method, dry):
        at(j)
        raise Killed
    with pytest.raises(Killed):
        sa.run(batch, profile=prof, execute=execute, emit=lambda *a, **k: None)
    monkeypatch.undo_status()  # the run is dead from here on
    sa.reconcile()


@pytest.fixture(autouse=True)
def _undo(monkeypatch):
    real = core.run_status
    monkeypatch.undo_status = lambda: monkeypatch.setattr(core, "run_status", real)


ME = {"hr_outreach": {"gmail_user": "me@example.org", "max_emails_per_day": 50, "min_confidence": "medium",
      "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
      "applicant": {"name": "Asha Rao", "resume_path": "x.pdf", "email": "me@example.org"},
      "search": {"title_include": "", "title_exclude": "zzz", "keywords": ["Engineer"], "locations": []},
      "safety": {"dry_run_default": False}, "notifications": {}}


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word" if n == "gmail_app_password" else None)
    monkeypatch.setattr(core, "load_profile", lambda: json.loads(json.dumps(ME)))
    monkeypatch.setattr(autopilot, "stopped", lambda: False)


@pytest.fixture
def pushes(monkeypatch):
    out = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: out.append((title, text)) or True)
    return out


def raw(sender, subject, body, at=None, extra=b"", charset="utf-8"):
    at = at or time.time()
    h = (f"From: {sender}\r\nTo: me@example.org\r\nMessage-ID: <{uuid.uuid4().hex}@x.example>\r\n"
         f"Date: {format_datetime(datetime.fromtimestamp(at, timezone.utc))}\r\n").encode()
    s = subject if isinstance(subject, bytes) else subject.encode("ascii")
    return h + b"Subject: " + s + b"\r\n" + extra + f"Content-Type: text/plain; charset={charset}\r\n\r\n".encode() + body.encode("utf-8")


class Imap:
    def __init__(self, inbox): self.m = {"INBOX": list(inbox), "[Gmail]/Spam": []}
    def login(self, u, p): pass
    def select(self, box, readonly=False): self.box = box; return "OK", [b"1"]
    def search(self, c, *a): return "OK", [" ".join(str(i + 1) for i in range(len(self.m[self.box]))).encode()]
    def fetch(self, n, w): return "OK", [(b"1", self.m[self.box][int(n) - 1])]
    def logout(self): pass


class Revoked(Imap):
    def __init__(self): super().__init__([])
    def login(self, u, p): raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials (Failure)")


def use_imap(monkeypatch, box):
    monkeypatch.setattr(imaplib, "IMAP4_SSL", lambda *a, **k: box)


START_FAILED = {"status": "error", "reason_code": "browser_start_failed", "reason": "The browser could not start (RuntimeError). Check Chromium installation and close any other window using this account.",
                "filled": 0, "submission_attempted": False, "submission_confirmed": False}


def _tasks(n, method, url):
    batch = uuid.uuid4().hex
    with core.db() as db:
        for i in range(n):
            u = url.format(i=100000000 + i)
            jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES(?,?,?,?,'queued',80,'[]')", (method, u, f"Engineer {i}", f"Firm{i}")).lastrowid
            db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,?,?,0,'queued','scored',?,?,'{}')",
                       (batch, jid, method, u, core.now_iso(), core.now_iso()))
    return batch


@pytest.fixture
def live(monkeypatch, tmp_path):
    cv = tmp_path / "cv.pdf"; cv.write_bytes(b"%PDF-1.4")
    p = {**ME, "applicant": {**ME["applicant"], "resume_path": str(cv)}, "safety": {"dry_run_default": False, "confirmed_by_user": True}, "limits": {"max_applies_per_day_total": 100, "delay_between_jobs_sec": [0, 0]}, "autopilot": {"career_apply_max_per_day": 100}}
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(core, "live_apply_allowed", lambda p: (True, ""))
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a: "")
    return p
