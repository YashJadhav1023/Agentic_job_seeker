"""Confirm uncertain live applications from the employer's confirmation email (read-only Gmail)."""
import json
import time
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime

import pytest

import core

PROFILE = {"hr_outreach": {"gmail_user": "me@example.com"}}
T0 = time.time() - 3 * 3600  # when the uncertain attempt was reserved


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


def _task(title, company, url, state="form_unconfirmed", dry=0, attempted=True, created=T0, method="career"):
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) "
                         "VALUES('career',?,?,?,?,80,'[]',?)",
                         (url, title, company, "form_unconfirmed" if not dry else "new", url)).lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
                   "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, jid, method, url, dry, state, "new", _iso(created), _iso(created + 60),
                    json.dumps({"status": "unconfirmed", "submission_attempted": attempted,
                                "submission_confirmed": False})))
        if not dry:
            db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                       (method, title, company, "", url, "unconfirmed", _iso(created + 60)))
    return jid


def _mail(sender, subject, body, sent_at, msg_id=None):
    m = EmailMessage()
    m["From"] = sender
    m["To"] = "me@example.com"
    m["Subject"] = subject
    m["Message-ID"] = msg_id or f"<{uuid.uuid4().hex}@mail.example>"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m.set_content(body)
    return m.as_bytes()


class FakeImap:
    def __init__(self, inbox, spam=()):
        self.boxes = {"INBOX": list(inbox), "[Gmail]/Spam": list(spam)}
        self.box = None
        self.readonly = []
        self.calls = []

    def login(self, user, pw):
        self.user = user

    def select(self, box, readonly=False):
        self.box = box
        self.readonly.append(readonly)
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        n = len(self.boxes[self.box])
        return "OK", [" ".join(str(i + 1) for i in range(n)).encode()]

    def fetch(self, num, what):
        self.calls.append(what)
        return "OK", [(b"1", self.boxes[self.box][int(num) - 1])]

    def store(self, *a):  # pragma: no cover - must never be called
        raise AssertionError("read-only access must never change flags")

    def logout(self):
        pass


@pytest.fixture(autouse=True)
def gmail(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "app pass word" if name == "gmail_app_password" else None)


def _state(jid):
    with core.db() as db:
        t = db.execute("SELECT state,result FROM application_tasks WHERE job_id=?", (jid,)).fetchone()
        j = db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
        a = db.execute("SELECT status FROM applications WHERE url=(SELECT url FROM jobs WHERE id=?)", (jid,)).fetchone()
    return t["state"], json.loads(t["result"]), j["status"], a["status"] if a else None


def test_keka_receipt_matches_only_the_correct_live_employer_and_role():
    import apply_confirm
    jid = _task("Platform Engineer", "Acme", "https://acme.keka.com/careers/jobdetails/101")
    other = _task("Platform Engineer", "Beta", "https://beta.keka.com/careers/jobdetails/102")
    subject = "Application for Platform Engineer received - Thank you"
    invalid = [
        _mail("jobs@kekamail.com.invalid", subject, "Application received by Acme", T0 + 10),
        _mail("jobs@kekamail.com", subject, "Application received by Example", T0 + 20),
        _mail("jobs@kekamail.com", subject.replace("Platform", "Cloud"), "Application received by Acme", T0 + 30),
        _mail("jobs@kekamail.com", subject, "Application received by Acme. Unfortunately declined.", T0 + 40),
    ]
    assert not apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap(invalid))["confirmed"]
    receipt = _mail("Acme <jobs@kekamail.com>", subject, "Application received by Acme", T0 + 60)
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([receipt]))["confirmed"] == [jid]
    assert _state(jid)[1]["confirmed_by"] == "email"
    assert _state(other)[0] == "form_unconfirmed"


def test_keka_receipt_ambiguous_across_two_requisitions():
    import apply_confirm
    for number in (101, 102):
        _task("Platform Engineer", "Acme", f"https://acme.keka.com/careers/jobdetails/{number}")
    receipt = _mail("jobs@kekamail.com", "Application for Platform Engineer received",
                    "Application received by Acme", T0 + 60)
    assert not apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([receipt]))["confirmed"]


def test_rebranded_workday_requires_exact_tenant_and_named_role():
    import apply_confirm
    url = "https://acme.wd5.myworkdayjobs.com/en-US/newname_careers/job/Cloud-Engineer_R1"
    jid = _task("Cloud Engineer", "Acme", url)
    subject = "Application Received - Newname"
    text = "Thank you for applying for Cloud Engineer."
    sender = "acme@myworkday.com"
    for frm, body in [
        ("other@myworkday.com", text),
        ("acme@myworkday.com.example", text),
        ("Newname <jobs@myworkday.com>", text),
        (sender, "Thank you for applying."),
        (sender, "Thank you for applying for Senior Cloud Engineer."),
        (sender, text + " Unfortunately, we cannot proceed."),
    ]:
        message = _mail(frm, subject, body, T0 + 90)
        assert not apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([message]))["confirmed"]
    receipt = _mail(sender, subject, text, T0 + 60)
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([receipt]))["confirmed"] == [jid]
    assert _state(jid)[1]["confirmed_by"] == "email"


def test_workday_sender_does_not_select_between_identical_open_roles():
    import apply_confirm
    for number in (1, 2):
        _task("Cloud Engineer", "Acme", f"https://acme.wd5.myworkdayjobs.com/External/job/R{number}")
    receipt = _mail("acme@myworkday.com", "Application Received - Newname",
                    "Thank you for applying for Cloud Engineer.", T0 + 60)
    assert not apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([receipt]))["confirmed"]


def test_workday_mixed_fits_and_tenant_or_multiple_tenants_stays_ambiguous():
    import apply_confirm
    # Candidate A matches displayed name "Newname" (fits), while B matches sender tenant acme@myworkday.com (tenant).
    _task("Cloud Engineer", "Newname", "https://other.wd5.myworkdayjobs.com/External/job/R1")
    _task("Cloud Engineer", "Acme", "https://acme.wd5.myworkdayjobs.com/External/job/R2")
    receipt = _mail("acme@myworkday.com", "Application Received - Newname",
                    "Thank you for applying for Cloud Engineer.", T0 + 60)
    assert not apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([receipt]))["confirmed"]

    # Multiple tenants with identical titles: exact sender selects only its own tenant when name is not competing.
    _task("Platform Engineer", "Gamma", "https://gamma.wd5.myworkdayjobs.com/External/job/R3")
    beta_id = _task("Platform Engineer", "Beta", "https://beta.wd5.myworkdayjobs.com/External/job/R4")
    beta_receipt = _mail("beta@myworkday.com", "Application Received - RebrandedBeta",
                         "Thank you for applying for Platform Engineer.", T0 + 60)
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([beta_receipt]))["confirmed"] == [beta_id]

    # One already-applied role + one open role with the same title on the same tenant stays ambiguous.
    applied_id = _task("Site Reliability Engineer", "Delta", "https://delta.wd5.myworkdayjobs.com/External/job/R5",
                       state="applied")
    open_id = _task("Site Reliability Engineer", "Delta", "https://delta.wd5.myworkdayjobs.com/External/job/R6")
    delta_receipt = _mail("delta@myworkday.com", "Application Received - DeltaNew",
                          "Thank you for applying for Site Reliability Engineer.", T0 + 60)
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([delta_receipt]))
    assert applied_id not in out["confirmed"] and open_id not in out["confirmed"]


def test_confirmation_mail_marks_unconfirmed_applied():
    import apply_confirm
    jid = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1")
    mail = _mail("Acme Careers <no-reply@acme.com>", "Thank you for applying",
                 "We have received your application for the DevOps Engineer position.", T0 + 600)
    imap = FakeImap([mail])
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: imap)
    assert out["confirmed"] == [jid] and out["checked"] == 1 and out["skipped"] == 0
    state, result, job_status, app_status = _state(jid)
    assert (state, job_status, app_status) == ("applied", "applied", "applied")
    assert result["confirmed_by"] == "email" and result["confirmation_at"]
    assert result["submission_confirmed"] is True
    assert all(imap.readonly), "mailboxes are opened read-only"


def test_confirmed_application_keeps_its_original_attempt_time():
    import apply_confirm
    jid = _task("SRE", "Globex", "https://careers.globex.com/jobs/7")
    with core.db() as db:
        before = db.execute("SELECT at FROM applications WHERE url=?", ("https://careers.globex.com/jobs/7",)).fetchone()["at"]
    mail = _mail("Globex <jobs@globex.com>", "Application received", "Thanks for applying to the SRE role.", T0 + 900)
    apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail]))
    with core.db() as db:
        row = db.execute("SELECT status, at FROM applications WHERE url=?", ("https://careers.globex.com/jobs/7",)).fetchone()
    assert row["status"] == "applied"
    assert row["at"] == before, "the application happened at the attempt, not when the mail was read"


def test_ats_sender_naming_the_employer_confirms_and_rejections_do_not():
    import apply_confirm
    wd = _task("Cloud Engineer", "Globex Pvt Ltd", "https://globex.wd5.myworkdayjobs.com/en-US/jobs/job/2")
    li = _task("SRE", "Initech", "https://www.linkedin.com/jobs/view/3", method="linkedin")
    rej = _task("Platform Engineer", "Hooli", "https://careers.hooli.com/4")
    mails = [_mail("Workday <noreply@myworkday.com>", "Globex: application received",
                   "Thank you for applying to Globex. We have received your application for Cloud Engineer.", T0 + 300),
             _mail("LinkedIn <jobs-noreply@linkedin.com>", "Yash, your application was sent to Initech",
                   "Your application was sent to Initech.", T0 + 400),
             _mail("Hooli <talent@hooli.com>", "Your application",
                   "Thank you for applying. Unfortunately we have decided to move forward with other candidates.",
                   T0 + 500),
             _mail("Workday <noreply@myworkday.com>", "Application received",
                   "Thank you for applying to Umbrella.", T0 + 600)]
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap(mails))
    assert sorted(out["confirmed"]) == sorted([wd, li])
    assert _state(rej)[0] == "form_unconfirmed"


def test_mail_before_attempt_is_ignored():
    import apply_confirm
    jid = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1")
    old = _mail("no-reply@acme.com", "Thank you for applying",
                "We have received your application for the DevOps Engineer position.", T0 - 3600)
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([old]))
    assert out["confirmed"] == [] and out["skipped"] == 1
    assert _state(jid)[0] == "form_unconfirmed"


def test_same_company_two_jobs_title_must_match():
    import apply_confirm
    devops = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1")
    analyst = _task("Data Analyst", "Acme", "https://careers.acme.com/jobs/2", created=T0 + 60)
    vague = _mail("no-reply@acme.com", "Thank you for applying to Acme", "We have received your application.", T0 + 900)
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([vague]))
    assert out["confirmed"] == [], "a mail that fits both attempts confirms nothing"

    named = _mail("no-reply@acme.com", "Application received",
                  "Thank you for applying. We have received your application for the Data Analyst role.", T0 + 1000)
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([vague, named]))
    assert out["confirmed"] == [analyst]
    assert _state(devops)[0] == "form_unconfirmed"

    # Only the DevOps attempt is still open. The vague mail still fits the confirmed Data Analyst attempt too, and
    # the named mail names another job, so neither confirms DevOps on a later run.
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([vague, named]))
    assert out["confirmed"] == [] and _state(devops)[0] == "form_unconfirmed"
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([named]))
    assert out["confirmed"] == [] and _state(devops)[0] == "form_unconfirmed"


def test_dry_run_and_unattempted_tasks_are_never_touched():
    import apply_confirm
    dry = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1", dry=1)
    unattempted = _task("Data Analyst", "Globex", "https://careers.globex.com/2", state="needs_review", attempted=False)
    failed = _task("SRE", "Initech", "https://careers.initech.com/3", state="failed")
    old = _task("QA Engineer", "Hooli", "https://careers.hooli.com/4", created=time.time() - 30 * 86400)
    calls = []
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: calls.append(1) or FakeImap([]))
    assert out == {"checked": 0, "confirmed": [], "skipped": 0}
    assert calls == [], "no candidates: Gmail is not even opened"
    for jid in (dry, unattempted, failed, old):
        state, result, _, _ = _state(jid)
        assert "confirmed_by" not in result and state != "applied"


def test_gmail_not_linked_skips_cleanly(monkeypatch):
    import apply_confirm
    monkeypatch.setattr(core, "read_secret", lambda name: None)
    jid = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1")
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: pytest.fail("must not connect"))
    assert out["confirmed"] == [] and out["skipped"] == 1
    assert _state(jid)[0] == "form_unconfirmed"


def test_no_pii_stored(capsys):
    import apply_confirm
    jid = _task("DevOps Engineer", "Acme", "https://careers.acme.com/jobs/1")
    mail = _mail("Priya Recruiter <priya.recruiter@acme.com>", "Thank you for applying, Yash Secretname",
                 "We have received your application for the DevOps Engineer position. Ref ZX-99812.", T0 + 600,
                 msg_id="<unique-message-77@acme.com>")
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail]))
    assert out["confirmed"] == [jid]
    with core.db() as db:
        dump = json.dumps([[list(r) for r in db.execute(f"SELECT * FROM {t}")]
                           for t in ("jobs", "application_tasks", "applications", "form_attempts", "kv")])
    printed = capsys.readouterr()
    for secret in ("priya", "Secretname", "ZX-99812", "unique-message-77", "me@example.com", "Thank you for applying"):
        assert secret.lower() not in dump.lower(), secret
        assert secret.lower() not in (printed.out + printed.err).lower(), secret
    assert len(_state(jid)[1]["confirmation_ref"]) <= 16


def test_scheduler_runs_reconcile_at_most_every_30_minutes(monkeypatch):
    import apply_confirm
    import scheduler
    monkeypatch.setattr(core, "load_profile", lambda: {})
    calls = []
    monkeypatch.setattr(apply_confirm, "reconcile",
                        lambda p, **kw: calls.append(1) or {"checked": 1, "confirmed": [], "skipped": 1})
    day = datetime(2026, 12, 14)
    out = scheduler.tick(day.replace(hour=10, minute=0))
    assert out["apply_confirm"]["checked"] == 1 and len(calls) == 1
    scheduler.tick(day.replace(hour=10, minute=10))
    scheduler.tick(day.replace(hour=10, minute=29))
    assert len(calls) == 1
    scheduler.tick(day.replace(hour=10, minute=30))
    assert len(calls) == 2
    monkeypatch.setattr(apply_confirm, "reconcile", lambda p, **kw: {"checked": 0, "confirmed": [], "skipped": 0})
    assert scheduler.tick(day.replace(hour=11, minute=0)) == {}, "nothing to check adds nothing to the tick output"
