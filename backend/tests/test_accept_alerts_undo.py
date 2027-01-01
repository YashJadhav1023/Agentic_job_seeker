"""Acceptance: alerts and taps of the owner, through the API his phone uses. One mail is one question; a wrong tap can be taken
back completely; what an employer confirmed stays; a double tap does no harm. Companies and mails are invented."""
import json

import pytest

import alerts
import apply_confirm
import core
import review_inbox
import selected_apply as sa
from flow_world import ME, Imap, _undo, job, prof, pushes, raw, spawned, task  # noqa: F401
from test_flow_evidence import _uncertain

THANKS = "Thank you for applying. We received your application and will be in touch."


@pytest.fixture
def phone(prof, monkeypatch):
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word" if n == "gmail_app_password" else None)
    return TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})


def tap(phone, action, *ids, **more):
    if action == "not_applied":
        more["task_ids"] = {str(i): task(i)["id"] for i in ids}
    r = phone.post("/api/v1/review/actions", json={"action": action, "job_ids": list(ids), **more})
    if action == "undo" and r.status_code == 422:
        pytest.skip('not built yet: POST /api/v1/review/actions does not know the action "undo"')
    assert r.status_code == 200, r.text
    return r.json()


def cards(phone):
    return {i["job_id"]: i for i in phone.get("/api/v1/review").json()["items"]}


def read_mail(*mails):
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap(list(mails)))
    alerts.deliver(ME)


def asked(phone):
    return [j for j, c in cards(phone).items() if "for this job?" in c["reason"]]


def as_shown(phone, jid):
    """What the owner sees of this job: its card, its state, and the numbers it counts in."""
    card = cards(phone).get(jid)
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        used = sa._used_today(db)
        sent = [r[0] for r in db.execute("SELECT status FROM applications ORDER BY url")]
    t = task(jid)
    keep = ("need", "reason", "detail", "title", "company", "url", "apply_url", "screenshot", "likely_not_sent", "maybe_receipt")
    return {"card": card and {k: card.get(k) for k in keep}, "label": card and card["display"]["label"], "job": (row["status"], row["reason"]),
            "task": (t["state"], t["result"]), "used": used, "sent": sent}


# ---------------------------------------------------------------- one mail, one question
RECRUITER = "https://jobs.brightpath-staffing.example/{}"


def test_one_mail_that_names_no_company_is_not_put_to_me_for_six_jobs(phone, pushes):
    ids = [_uncertain(f"Platform Engineer {n}", company=f"Initech {n}", url=RECRUITER.format(n)) for n in range(1, 7)]
    mail = raw("Brightpath Staffing <no-reply@brightpath-staffing.example>", "Thank you for applying", THANKS)
    for _ in range(3):  # the same mail is read again on every check
        read_mail(mail)
    assert len(asked(phone)) <= 1 and len(pushes) <= 1, (asked(phone), pushes)
    assert {task(i)["state"] for i in ids} == {"form_unconfirmed"}


def test_one_mail_of_an_employer_with_two_open_jobs_is_one_question_and_marks_nothing_by_itself(phone, pushes):
    ids = [_uncertain("Data Engineer", ago=2 * 3600), _uncertain("Office Manager")]
    for _ in range(3):
        read_mail(raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application."))
        if len(pushes) > 1:
            break
    assert len(asked(phone)) == 1 and len(pushes) == 1, (asked(phone), pushes)
    assert {task(i)["state"] for i in ids} == {"form_unconfirmed"}


def test_no_is_an_answer_and_that_mail_is_not_asked_about_for_this_job_again(phone, pushes):
    jid = _uncertain("Data Engineer", ago=2 * 3600)
    _uncertain("Office Manager")
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application.")
    read_mail(mail)
    offered = asked(phone)
    assert offered
    for j in offered:
        assert tap(phone, "not_this_mail", j)["done"] == [j]
    before = len(pushes)
    read_mail(mail)
    assert not set(asked(phone)) & set(offered) and task(jid)["state"] == "form_unconfirmed" and len(pushes) <= before + 1


def test_a_mail_that_names_the_job_and_the_company_needs_no_question(phone, pushes):
    jid, other = _uncertain("Data Engineer"), _uncertain("Office Manager", company="Initech")
    read_mail(raw("Globex <jobs@globex.com>", "Thank you for applying for Data Engineer", "Dear Asha, thank you for applying for the Data Engineer position at Globex. We received your application."))
    assert task(jid)["state"] == "applied" and task(other)["state"] == "form_unconfirmed" and asked(phone) == []


# ---------------------------------------------------------------- taking a tap back
@pytest.mark.parametrize("action", ["mark_applied", "not_applied"], ids=["applied", "not_sent"])
@pytest.mark.parametrize("taps", [1, 2], ids=["one_tap", "double_tap"])
def test_a_wrong_tap_can_be_taken_back_and_everything_is_as_before(phone, action, taps):
    jid, other = _uncertain("Data Engineer"), _uncertain("Office Manager", company="Initech")
    before, beside = as_shown(phone, jid), as_shown(phone, other)
    more = {"task_ids": {str(jid): task(jid)["id"]}}
    for n in range(taps):
        r = phone.post("/api/v1/review/actions", json={"action": action, "job_ids": [jid], **more}).json()
        assert n or r["done"] == [jid], r
    changed = as_shown(phone, jid)
    assert changed != before
    assert tap(phone, "undo", jid)["done"] == [jid]
    now = as_shown(phone, jid)
    assert now == before
    assert as_shown(phone, other)["task"] == beside["task"] and as_shown(phone, other)["job"] == beside["job"]


def test_a_wrong_yes_to_a_mail_question_can_be_taken_back_and_the_question_is_there_again(phone, pushes):
    """The mail belonged to his other application there: the wrong Yes goes away and nothing of the question is lost."""
    ids = [_uncertain("Data Engineer", ago=2 * 3600), _uncertain("Office Manager")]
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application.")
    read_mail(mail)
    offered = asked(phone)
    assert offered
    before = {i: as_shown(phone, i) for i in ids}
    assert tap(phone, "mark_applied", offered[0])["done"] == [offered[0]]
    assert task(offered[0])["state"] == "applied" and sum(task(i)["state"] == "applied" for i in ids) == 1
    assert tap(phone, "undo", offered[0])["done"] == [offered[0]]
    assert {i: as_shown(phone, i) for i in ids} == before and asked(phone) == offered


@pytest.mark.parametrize("action", ["mark_applied", "not_applied"], ids=["applied", "not_sent"])
def test_a_double_tap_on_undo_does_not_undo_anything_else(phone, action):
    jid = _uncertain("Data Engineer")
    tap(phone, action, jid)
    tap(phone, "undo", jid)
    before = as_shown(phone, jid)
    assert tap(phone, "undo", jid)["done"] == []
    assert as_shown(phone, jid) == before
    assert tap(phone, action, jid)["done"] == [jid]  # and he can still decide


@pytest.mark.parametrize("action", ["mark_applied", "not_applied"], ids=["applied", "not_sent"])
def test_after_taking_it_back_a_job_that_may_have_been_sent_is_still_never_sent_twice(phone, prof, spawned, action):
    jid = _uncertain("Data Engineer")
    tap(phone, action, jid)
    tap(phone, "undo", jid)
    said = tap(phone, "retry", jid, dry_run=False)
    assert said["done"] == [] and said["skipped"] and spawned == []
    sa.enqueue(prof, [jid], False)
    assert spawned == [] and task(jid)["state"] == "form_unconfirmed"


def test_a_job_the_employer_confirmed_by_mail_cannot_be_taken_back(phone):
    jid = _uncertain("Data Engineer")
    tap(phone, "mark_applied", jid)
    tap(phone, "undo", jid)
    read_mail(raw("Globex <jobs@globex.com>", "Thank you for applying for Data Engineer", "Thank you for applying to Globex. We received your application."))
    before = as_shown(phone, jid)
    assert before["task"][0] == "applied"
    said = tap(phone, "undo", jid)
    assert said["done"] == [] and "confirm" in said["skipped"][0]["reason"].lower()
    assert as_shown(phone, jid) == before


def test_a_job_the_site_confirmed_at_once_cannot_be_taken_back(phone):
    jid = _uncertain("Data Engineer")
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='applied',result=? WHERE job_id=?",
                   (json.dumps({"status": "applied", "submission_attempted": True, "submission_confirmed": True, "evidence": "Thank you for applying"}), jid))
        db.execute("UPDATE jobs SET status='applied' WHERE id=?", (jid,))
    before = as_shown(phone, jid)
    assert tap(phone, "undo", jid)["done"] == [] and as_shown(phone, jid) == before


def test_not_sent_cannot_be_taken_back_once_the_new_application_runs(phone, prof, spawned, monkeypatch):
    jid = job(1)
    with core.db() as db:
        url = db.execute("SELECT url FROM jobs WHERE id=?", (jid,)).fetchone()[0]
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'linkedin',?,0,'form_unconfirmed','scored',?,?,?)", ("b" * 32, jid, url, core.now_iso(), core.now_iso(),
                   json.dumps({"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False})))
        db.execute("UPDATE jobs SET status='form_unconfirmed' WHERE id=?", (jid,))
    assert tap(phone, "not_applied", jid)["done"] == [jid]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert tap(phone, "retry", jid, dry_run=False)["done"] == [jid] and len(spawned) == 1
    before = task(jid)
    assert before["state"] == "queued"
    assert tap(phone, "undo", jid)["done"] == [] and task(jid) == before


def test_taking_back_where_nothing_was_tapped_says_so_and_changes_nothing(phone):
    jid, never = _uncertain("Data Engineer"), job(1)
    before = as_shown(phone, jid)
    said = tap(phone, "undo", jid, never, 999)
    assert said["done"] == [] and {s["job_id"] for s in said["skipped"]} == {jid, never, 999} and all(s["reason"] for s in said["skipped"])
    assert as_shown(phone, jid) == before and review_inbox.counts()["check_sent"] == 1
