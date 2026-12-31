"""Variants of the break points that the first tests of the fixes did not try: the same causes at another place or moment."""
import imaplib
import json
import smtplib
import sqlite3
import time

import pytest

import alerts
import apply_confirm
import autopilot
import core
import durable
import form_qa  # noqa: F401
import keys
import mail_reader
import notify
import retention
import review_inbox
import scheduler
import selected_apply as sa
import services
import unsure
import verify_mail
import whatsapp
from flow_world import ME, START_FAILED, Imap, _tasks, _undo, job, live, prof, pushes, raw, run_until_killed, spawned, task, use_imap, world  # noqa: F401
from test_flow_decisions import OLD, attempt, folders, mail_row, old_file, run_row  # noqa: F401
from test_flow_evidence import _state, _uncertain
from test_flow_intent_first import emails, mailbox, rows  # noqa: F401
from test_flow_owner_decision import APPLIED, start
from test_flow_phone_api import H, client, edit  # noqa: F401
from test_flow_phone_api import prof as saved_profile  # noqa: F401


# ---------------------------------------------------------------- the owner's decision
@pytest.mark.parametrize("end", ["error", "timeout"])
def test_a_skip_never_turns_a_possible_submission_into_nothing_was_sent(prof, spawned, monkeypatch, end):
    """The Next click has no stage of its own. Skip came before it, the click followed, then the page broke."""
    jid = job(1)

    def execute(j, m, d):
        sa.report_stage(j, "form_scan")
        assert review_inbox.act("skip", [jid])["done"] == [jid]
        j["_apply_progress"] = {"submission_attempted": True}
        if end == "error":
            raise ValueError("Target page crashed")
        raise sa.JobTimedOut()
    start([jid], prof, spawned, monkeypatch, execute)
    t = task(jid)
    assert t["state"] in ("form_unconfirmed", "needs_review") and "othing was sent" not in t["result"]["reason"]


def test_a_job_skipped_while_other_mails_go_out_gets_no_mail(prof, mailbox, monkeypatch):
    a, b = job(1), job(2, company="Beta")
    monkeypatch.setattr(autopilot, "known_contact", lambda j: {"email": f"hr@firm{j['id']}-corp.example", "confidence": "high", "source": "jd"})
    real = mailbox.send_message

    def send(self, m, *x, **k):
        review_inbox.act("skip", [b if m["To"].startswith(f"hr@firm{a}-") else a])
        return real(self, m)
    monkeypatch.setattr(mailbox, "send_message", send)
    mailbox.got.clear()
    emails(prof)
    assert len(mailbox.got) == 1


def test_practice_mode_switched_on_after_the_crash_holds_the_selected_jobs(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    run_until_killed(ids, prof, spawned, monkeypatch, lambda j: sa.report_stage(j, "navigation"))
    prof["safety"]["dry_run_default"] = True
    assert sa.continue_selected(prof) == {} and len(spawned) == 1
    prof["safety"]["dry_run_default"] = False
    assert sa.continue_selected(prof)["continued"] == ids


# ---------------------------------------------------------------- messages
def test_not_sent_also_returns_the_job_that_was_skipped_because_of_that_mail(world, monkeypatch):
    """The process died before it could write the job. The next run met the open message and skipped the job as a duplicate."""
    rid, jid, other = mail_row("uncertain"), job(1, status="skip"), job(2, status="skip")
    with core.db() as db:
        db.execute("UPDATE jobs SET contact='hr@acme.example',reason='already emailed acme.example within 60d' WHERE id=?", (jid,))
        db.execute("UPDATE jobs SET reason='already emailed other.example within 60d' WHERE id=?", (other,))
    assert unsure.decide("email", rid, False)["ok"]
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY id")] == ["scored", "skip"]


QUOTA = b"5.4.5 Daily user sending limit exceeded. For more information on Gmail sending limits go to https://support.google.com"


@pytest.mark.parametrize("exc", [
    smtplib.SMTPDataError(550, QUOTA), smtplib.SMTPRecipientsRefused({"hr@acme-firm.example": (550, QUOTA)}),
    smtplib.SMTPSenderRefused(550, QUOTA, "me@x"), smtplib.SMTPSenderRefused(530, b"5.7.0 Authentication Required", "me@x"),
    smtplib.SMTPRecipientsRefused({"hr@acme-firm.example": (421, b"4.7.0 Try again later, closing connection")})],
    ids=["data", "recipient", "sender", "signed_out", "closing"])
def test_a_limit_of_the_mail_account_costs_no_job(prof, mailbox, exc):
    ids = [job(1), job(2, company="Beta")]
    mailbox.got.clear()
    mailbox.answer = exc
    emails(prof)
    with core.db() as db:
        assert {r[0] for r in db.execute("SELECT status FROM jobs")} == {"scored"}
    assert len(mailbox.got) == 1 and services.state("mail")


def test_a_refused_address_is_still_the_jobs_own_fault(prof, mailbox):
    jid = job(1)
    mailbox.answer = smtplib.SMTPRecipientsRefused({"hr@acme-firm.example": (550, b"5.1.1 The email account does not exist")})
    emails(prof)
    assert task_status(jid) == "error" and not services.state("mail")


def task_status(jid):
    with core.db() as db:
        return db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]


def _wa(monkeypatch, n=3):
    monkeypatch.setattr(whatsapp, "settings", lambda: {"recipients_expect_my_message": True, "daily_cap": 9, "template": "Hi", "delay_sec": [0, 0]})
    with core.db() as c:
        for i in range(n):
            c.execute("INSERT INTO wa_contacts(number,name,status,added_at) VALUES(?,'A','new',?)", (f"91123456789{i}", core.now_iso()))


def _numbers():
    with core.db() as c:
        return [r[0] for r in c.execute("SELECT status FROM wa_contacts ORDER BY number")]


class Evo:
    def __init__(self, send): self.send, self.sent = send, []
    def status(self): return {"logged_in": True}
    def check(self, n): return {x: True for x in n}
    def send_document(self, number, *a): self.sent.append(number); return self.send(number)


def test_a_gateway_that_goes_down_costs_no_contact(prof, monkeypatch):
    _wa(monkeypatch)

    def send(number):
        err = whatsapp.EvoError("cannot reach the WhatsApp gateway: ConnectionError")
        err.delivery = "service"
        raise err
    evo = Evo(send)
    whatsapp.send_batch(3, evo=evo, sleep=lambda s: None)
    assert _numbers() == ["new"] * 3 and len(evo.sent) == 1


def test_a_contact_who_opts_out_during_the_batch_gets_nothing(prof, monkeypatch):
    import contacts  # noqa: F401
    _wa(monkeypatch, 2)

    def send(number):
        with core.db() as c:
            c.execute("INSERT OR REPLACE INTO suppression(key,reason,at) VALUES('wa:911234567891','stop','2026-01-01')")
            c.execute("UPDATE wa_contacts SET status='opted_out' WHERE number='911234567891'")
    evo = Evo(send)
    whatsapp.send_batch(2, evo=evo, sleep=lambda s: None)
    assert evo.sent == ["911234567890"]


def test_a_whatsapp_message_that_could_not_be_noted_keeps_its_contact(prof, monkeypatch):
    _wa(monkeypatch, 1)
    monkeypatch.setattr(durable, "recorded_send", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    try:
        whatsapp.send_batch(1, evo=Evo(lambda n: None), sleep=lambda s: None)
    except sqlite3.OperationalError:
        pass
    assert _numbers() == ["new"]


# ---------------------------------------------------------------- services
def test_an_outage_that_is_over_is_not_announced_afterwards(world, monkeypatch):
    """The network is down: neither the mail nor the alert about it gets out. Later both work."""
    said, up = [], [False]
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: up[0] and (said.append(title) or True))
    services.down("mail", "Gmail did not take mail (gaierror).", ME)
    up[0] = True
    services.up("mail")
    alerts.deliver(ME, now=lambda: time.time() + 7200)
    assert said == []


@pytest.mark.parametrize("how", ["raises", "handoffs_between"])
def test_the_browser_is_given_up_after_two_starts_in_every_form(live, monkeypatch, pushes, how):
    batch = _tasks(8, "linkedin", "https://www.linkedin.com/jobs/view/{i}")
    starts = []

    def execute(j, m, d):
        if how == "handoffs_between" and len(starts) % 2 == 1:
            starts.append("no browser needed")
            return {"status": "no_form", "reason_code": "posting_unavailable", "reason": "gone", "submission_attempted": False, "submission_confirmed": False, "filled": 0}
        starts.append("start")
        sa.report_stage(j, "browser_start")
        if how == "raises":  # Playwright itself does not start: outside the executor's own handling
            raise RuntimeError("Playwright driver could not start")
        return dict(START_FAILED)
    sa.run(batch, profile=live, execute=execute, emit=lambda *a, **k: None)
    assert starts.count("start") == 2 and len([p for p in pushes if "browser" in p[0]]) == 1


# ---------------------------------------------------------------- mail reading
def test_a_long_first_reading_is_not_a_dead_scheduler(world, monkeypatch):
    """The first scan can hold 500 mails. While it goes on, /health must not call the scheduler dead (deploy rolls back)."""
    clock = [1000.0]
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    monkeypatch.setattr(scheduler, "_started_at", 1.0)
    monkeypatch.setattr(scheduler, "_tick_heartbeat", 1000.0)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", 10**9)

    class Alive:
        def is_alive(self): return True
    import threading
    monkeypatch.setattr(scheduler, "_thread", threading.current_thread())
    monkeypatch.setattr(scheduler, "_queue_thread", Alive())
    monkeypatch.setattr(scheduler.time, "monotonic", lambda: clock[0])
    health = []

    class Slow(Imap):
        def fetch(self, n, w):
            clock[0] += 30
            health.append(scheduler.health_status()[0])
            return super().fetch(n, w)
    use_imap(monkeypatch, Slow([raw("News <n@x.example>", f"Hello {i}", "text") for i in range(60)]))
    scheduler._isolated("inbox_scan", lambda: scheduler._inbox(ME, scheduler.datetime.now(), {}), scheduler.datetime.now(), {})
    assert len(health) >= 60 and all(health)


def test_an_error_while_handling_one_mail_does_not_end_the_reading(world):
    seen = []

    def handle(msg):
        seen.append(msg["Subject"])
        if msg["Subject"] == "b":
            raise FileNotFoundError("resume.pdf")
    with mail_reader.session(ME, lambda: Imap([raw("X <x@x.example>", s, "t") for s in "abc"])) as m:
        for msg in mail_reader.messages(m, "INBOX", time.time() - 3600):
            mail_reader.guarded(handle, msg, "test")
    assert sorted(seen) == ["a", "b", "c"] and not services.state("mail_read")


# ---------------------------------------------------------------- codes and receipts
@pytest.mark.parametrize("body,code", [
    ("Dear Asha, your code for the registration is:\n\n  482913\n\nAcme Ltd, Baner Road, Pune, Maharashtra. Pin Code: 411045", "482913"),
    ("Your OTP to continue with the registration is 482913. Acme, Hinjawadi, Pune, Maharashtra, India, PIN - 411057", "482913"),
    ("Use this one-time password to verify your email address: 482913\nJob code: 77120 DevOps Engineer", "482913"),
    ("Your verification code for the DevOps Engineer application is 482913. Requisition code 90210", "482913"),
    ("Acme, ZIP code 94105. Enter the verification code that you see here: 482913", "482913"),
    ("Your code is valid for 10 minutes. 4821 is the code.", "4821"),
    ("Your PIN: 482913", "482913"),
    ("Acme, Baner Road, Pune, Maharashtra. Pin Code: 411045. Open the link to verify.", None)])
def test_a_postal_or_job_code_is_not_the_verification_code(body, code):
    assert verify_mail.extract("Verify your email", body, "careers.acme.com", "Acme <no-reply@acme.com>")["code"] == code


@pytest.mark.parametrize("subject,body", [
    ("Office Manager - your application", "We have received your application. Globex Talent Team"),
    ("Your application: Office Manager", "Thank you for applying to Globex. We received your application."),
    ("Thank you for applying", "We received your application.\n\nJob: Office Manager\nLocation: Pune\n\nGlobex"),
    ("Application received", "Hi Asha, thank you for your interest in Office Manager at Globex. We have received your application."),
    ("Thank you for your application", "Your application for \"Office Manager\" has been received. Globex")])
def test_a_receipt_that_names_another_job_in_other_places_confirms_nothing(world, subject, body):
    jid = _uncertain("Data Engineer")
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([raw("Globex <jobs@globex.com>", subject, body)]))
    assert _state(jid) == "form_unconfirmed"


@pytest.mark.parametrize("subject,body", [
    ("Your application to Globex", "Hi Asha, we have received your application. Regards, Talent Acquisition Team"),
    ("Globex Careers - Application Received", "Thank you for applying. Best regards, Globex Recruiting"),
    ("Thank you for your interest in Globex", "We have received your application and will be in touch.")])
def test_a_receipt_that_names_no_job_still_confirms(world, subject, body):
    jid = _uncertain("Data Engineer")
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([raw("Globex <jobs@globex.com>", subject, body)]))
    assert _state(jid) == "applied"


# ---------------------------------------------------------------- the AI provider
@pytest.mark.parametrize("status,text,kind", [
    (403, '{"error":{"message":"The model `openai/gpt-oss-120b` is blocked at the organization level. Please ask an admin to enable it.","type":"permissions_error","code":"model_permission_blocked_org"}}', "model_gone"),
    (403, '{"error":{"message":"Invalid API Key"}}', "invalid"),
    (403, "", "invalid"),
    (400, '{"error":{"message":"Your credit balance is too low to access the API."}}', "credits"),
    (503, '{"error":{"message":"upstream returned 401"}}', "")])
def test_a_refused_model_is_not_a_bad_key(status, text, kind):
    assert keys.classify(status, text) == kind


# ---------------------------------------------------------------- the profile
YAML = {**H, "Content-Type": "application/x-yaml"}


def test_an_old_app_never_switches_practice_mode_off_from_an_old_copy(client, saved_profile):
    """Another screen loads the profile again before the old editor is saved."""
    import yaml
    edit(saved_profile, lambda d: d["safety"].update(dry_run_default=False))
    text = client.get("/api/v1/profile", headers=H).json()["yaml"]
    client.patch("/api/v1/profile", headers=H, json={"safety": {"dry_run_default": True}})
    client.get("/api/v1/profile", headers=H)
    assert client.put("/api/v1/profile", headers=YAML, content=text.replace("headline:", "headline: x #").encode()).status_code == 200
    assert yaml.safe_load(saved_profile.read_text())["safety"]["dry_run_default"] is True


def test_an_old_app_can_set_a_value_back_and_remove_a_new_skill(client, saved_profile):
    """What comes back may look like an earlier copy: it is still what the owner wants now."""
    import yaml
    edit(saved_profile, lambda d: (d["applicant"].update(headline="one"), d.setdefault("screening", {}).update(skill_years={"Python": 3})))
    first = client.get("/api/v1/profile", headers=H).json()["yaml"]
    edit(saved_profile, lambda d: (d["applicant"].update(headline="two"), d["screening"]["skill_years"].update(Docker=4)))
    client.get("/api/v1/profile", headers=H)
    assert client.patch("/api/v1/profile", headers=H, json={"screening": {"skill_years": {"Python": 3}}}).status_code == 200
    client.get("/api/v1/profile", headers=H)
    assert client.put("/api/v1/profile", headers=YAML, content=first.encode()).status_code == 200
    saved = yaml.safe_load(saved_profile.read_text())
    assert saved["screening"]["skill_years"] == {"Python": 3} and saved["applicant"]["headline"] == "one"


@pytest.mark.parametrize("name,value", [("apiKey", "synthetic"), ("API_KEY", "synthetic"), ("Password", "synthetic"), ("portal_password", 918273), ("accessToken", "synthetic")])
def test_a_secret_setting_is_hidden_however_it_is_written(client, saved_profile, name, value):
    edit(saved_profile, lambda d: d.setdefault("extra", {}).update({name: value}))
    shown = client.get("/api/v1/profile", headers=H).json()["profile"]["extra"]
    assert shown == {name: "***"}
    assert client.patch("/api/v1/profile", headers=H, json={"extra": shown}).status_code == 200
    import yaml
    assert yaml.safe_load(saved_profile.read_text())["extra"] == {name: value}


# ---------------------------------------------------------------- old files
def test_files_of_an_uncertain_application_the_owner_skipped_are_kept(folders):
    runs, shots = folders
    jid = job(1, status="form_unconfirmed")
    attempt(jid, "form_unconfirmed", "r1", method="linkedin")
    with core.db() as db:
        db.execute("UPDATE application_tasks SET result=?", (json.dumps({"status": "unconfirmed", "submission_attempted": True}),))
    assert review_inbox.act("skip", [jid])["done"] == [jid]
    kept = [old_file(shots / f"{jid}-{int(OLD)}.png"), run_row("r1", runs)]
    retention.clean(delete=True)
    assert all(p.exists() for p in kept)


# ---------------------------------------------------------------- a repeated tap
def tap(client, path, key, body):
    return client.post(path, headers={**H, "Idempotency-Key": key}, json=body)


def test_stop_after_a_lost_reply_and_a_resume_really_stops(client, saved_profile, monkeypatch, tmp_path):
    """The reply to STOP was lost, so the app keeps its id. The owner resumes, then presses STOP again."""
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    path = "/api/v1/tools/autopilot_stop"
    tap(client, path, "stop", {"on": True})
    tap(client, path, "go", {"on": False})
    assert not autopilot.STOP_FILE.exists()
    assert tap(client, path, "stop", {"on": True}).status_code == 200
    assert autopilot.STOP_FILE.exists(), "the owner reads 'stopped' and nothing is stopped"


def test_skip_after_a_lost_reply_and_a_new_apply_really_skips(client, saved_profile, monkeypatch):
    asked = []
    monkeypatch.setattr(review_inbox, "act", lambda action, ids, *a, **k: asked.append(action) or {"action": action, "done": ids, "skipped": []})
    path = "/api/v1/review/actions"
    for key, action in (("s", "skip"), ("r", "retry"), ("s", "skip"), ("r", "retry"), ("r", "retry")):
        assert tap(client, path, key, {"action": action, "job_ids": [3]}).status_code == 200
    assert asked == ["skip", "retry", "skip", "retry"]


def test_a_setting_that_was_changed_back_is_set_again(client, saved_profile):
    import yaml
    for key, on in (("a", True), ("b", False), ("a", True)):
        assert client.patch("/api/v1/profile", headers={**H, "Idempotency-Key": key}, json={"safety": {"dry_run_default": on}}).status_code == 200
    assert yaml.safe_load(saved_profile.read_text())["safety"]["dry_run_default"] is True


def test_the_last_answer_to_a_question_is_the_one_that_stays(client, saved_profile):
    form_qa.record_unanswered("How many days is your notice period?", [], "Acme")
    qid = client.get("/api/v1/form-questions", headers=H).json()["questions"][0]["id"]
    for key, answer in (("a", "15 days"), ("b", "30 days"), ("a", "15 days")):
        assert tap(client, "/api/v1/form-questions/answer", key, {"id": qid, "answer": answer}).status_code == 200
    assert next(q for q in form_qa.all_questions() if q["id"] == qid)["answer"] == "15 days"


def test_a_question_that_is_live_and_saved_is_listed_once(client, saved_profile, monkeypatch):
    import attention
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)
    form_qa.record_unanswered("Which cloud regions have you operated?", [], "Beta")
    form_qa.record_unanswered("Which on-call tools have you used?", [], "Beta")
    with attention.question_meta("Which cloud regions have you operated?"):
        attention.request("question", "Beta", "https://jobs.example.test/1", "Engineer @ Beta asks: Which cloud regions have you operated?", "Engineer @ Beta",
                          {"human_help": {"enabled": True}})
    listed = client.get("/api/v1/form-questions", headers=H).json()["questions"]
    assert [q.get("live", False) for q in listed] == [True, False] and "on-call" in listed[1]["question"]


def test_a_stranger_writes_nothing_into_the_list_of_taps(client, saved_profile, monkeypatch, tmp_path):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    path, body = "/api/v1/tools/alarm_set", {"time": "09:15", "tasks": ["bulk_email"]}
    first = tap(client, path, "a", body).json()
    for target, data in (("/api/v1/tools/autopilot_stop", {"on": True}), (path, {"time": "10:15", "tasks": ["bulk_email"]})):
        assert client.post(target, headers={"Authorization": "Bearer " + "x" * 40, "Idempotency-Key": "z"}, json=data).status_code == 401
        assert client.post(target, headers={"Idempotency-Key": "z"}, json=data).status_code == 401
    assert tap(client, path, "a", body).json() == first, "a refused STOP ended the owner's tap: a second alarm"
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM client_taps").fetchone()[0] == 1


def test_a_refused_request_is_tried_again(client, saved_profile):
    """A refusal did nothing, so the same tap may work a moment later."""
    path = "/api/v1/form-questions/answer"
    assert tap(client, path, "a", {"id": 10 ** 20, "answer": "x"}).status_code == 422
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM client_taps").fetchone()[0] == 0


def _status(jid):
    with core.db() as db:
        return db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]


@pytest.mark.parametrize("result", ["sending", "uncertain"])
def test_an_address_with_an_undecided_mail_gets_no_other_one_whatever_the_window(prof, mailbox, result):
    prof["hr_outreach"]["one_email_per_company_days"] = 0
    jid, rid = job(1), mail_row(result, minutes=60 * 24 * 90, to="hr@acme-firm.example")
    emails(prof)
    assert mailbox.got == [] and _status(jid) == "skip"
    if result == "uncertain":
        assert unsure.decide("email", rid, False)["ok"]
        assert _status(jid) == "scored", "the owner said it did not arrive, so this job may be written to"


def test_replies_an_older_version_saved_are_not_drafted_again(world, monkeypatch, pushes):
    import email_scanner
    mail_row("sent", to="hr@acme.example")
    use_imap(monkeypatch, Imap([raw("Priya <hr@acme.example>", "Interview invitation", "We would like to invite you to an interview for your application")]))
    email_scanner.scan_inbox(ME)
    with core.db() as db:
        assert db.execute("UPDATE email_replies SET message_id=char(13)||char(10)||' '||message_id").rowcount == 1
        db.execute("DELETE FROM kv WHERE key LIKE '%inbox%' OR key LIKE '%mail%'")
    email_scanner.scan_inbox(ME)
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM email_replies").fetchone()[0] == 1


@pytest.mark.parametrize("chosen,by_owner", [(1, 1), (0, 0)])
def test_after_a_sign_in_a_job_is_the_owners_only_when_he_chose_it(prof, monkeypatch, chosen, by_owner):
    import session_check
    jid = job(1)
    with core.db() as db:
        for run, state, who in (("old", "login_required", chosen), ("new", "queued", 1)):
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,by_owner) "
                       "VALUES(?,?,?,'linkedin','https://jobs.example.test/1',0,?,'scored','2026-01-01','2026-01-01',?)", (run, jid, run, state, who))
    monkeypatch.setattr(session_check, "_stopped_jobs", lambda *a: [jid])
    monkeypatch.setattr(sa, "enqueue", lambda *a, **k: {"run_id": "new"})
    session_check.record_sign_in("linkedin")
    session_check.resume_pending()
    with core.db() as db:
        assert db.execute("SELECT by_owner FROM application_tasks WHERE run_id='new'").fetchone()[0] == by_owner
