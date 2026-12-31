"""One receipt mail is one question, for one job, and only when it can really be about that job's employer."""
import json

import pytest

import alerts
import apply_confirm
import core
import review_inbox
from flow_world import ME, Imap, pushes, raw, world  # noqa: F401
from test_flow_evidence import _state, _uncertain

AGENCY = "https://careers.brightpath-recruiting.example/{}"
THANKS = "Thank you for applying. We received your application and will contact you."


def check(*mails):
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap(list(mails)))


def offered():
    return [i["job_id"] for i in review_inbox.items() if i.get("maybe_receipt")]


def agency_mail(subject="Thank you for applying", body=THANKS):
    return raw("Brightpath <no-reply@brightpath-recruiting.example>", subject, body)


def test_a_recruiters_mail_that_names_no_employer_is_offered_for_none_of_its_jobs(world, pushes):
    ids = [_uncertain(f"Platform Engineer {n}", company=f"Initech {n}", url=AGENCY.format(n)) for n in range(1, 7)]
    check(agency_mail())
    alerts.deliver(ME)
    assert offered() == [] and pushes == [] and {_state(i) for i in ids} == {"form_unconfirmed"}


def test_that_mail_does_not_confirm_a_single_job_either(world):
    jid = _uncertain("Platform Engineer", company="Initech", url=AGENCY.format(1))
    check(agency_mail())
    assert _state(jid) == "form_unconfirmed" and offered() == []


@pytest.mark.parametrize("subject,body", [
    ("Thank you for applying for Platform Engineer", THANKS),
    ("Thank you for applying", THANKS + "\nYour application for the Platform Engineer position at Initech was received."),
])
def test_a_recruiters_mail_that_names_the_job_still_confirms_it(world, subject, body):
    jid = _uncertain("Platform Engineer", company="Initech", url=AGENCY.format(1))
    _uncertain("Office Manager", company="Hooli", url=AGENCY.format(2))
    check(agency_mail(subject, body))
    assert _state(jid) == "applied"


def test_a_mail_that_names_one_employer_is_asked_about_there_only(world, pushes):
    a = _uncertain("Data Engineer", company="Initech", url=AGENCY.format(1))
    _uncertain("Data Engineer", company="Hooli", url=AGENCY.format(2))
    b = _uncertain("Cloud Engineer", company="Initech", url=AGENCY.format(3), ago=2 * 3600)
    mail = agency_mail(body="Thank you for applying to Initech. We received your application.")
    for _ in range(3):
        check(mail)
        alerts.deliver(ME)
    assert offered() == [b] and len(pushes) == 1
    review_inbox.act("not_this_mail", [b])
    check(mail)
    assert offered() == [] and _state(a) == _state(b) == "form_unconfirmed"


def test_a_mail_already_put_to_several_jobs_stays_with_the_one_it_can_fit(world, pushes):
    ids = [_uncertain(f"Platform Engineer {n}", company=f"Initech {n}", url=AGENCY.format(n)) for n in range(1, 4)]
    mail = agency_mail()
    import verify_mail
    key = apply_confirm._mail_key(verify_mail.fetch_since(ME, 0, imap_factory=lambda: Imap([mail]))[0])
    with core.db() as db:  # as an older version stored it
        for jid in ids:
            result = json.loads(db.execute("SELECT result FROM application_tasks WHERE job_id=?", (jid,)).fetchone()[0])
            db.execute("UPDATE application_tasks SET result=? WHERE job_id=?",
                       (json.dumps({**result, "maybe_receipt": {"key": key, "subject": "x", "from": "y", "at": "2026-01-01T00:00:00+00:00"}}), jid))
    assert sorted(offered()) == ids
    check(mail)
    assert offered() == [] and {_state(i) for i in ids} == {"form_unconfirmed"}


def test_an_answered_question_does_not_move_to_the_next_job(world):
    a, b = _uncertain("Data Engineer", ago=2 * 3600), _uncertain("Platform Engineer")
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application.")
    check(mail)
    assert offered() == [a]
    review_inbox.act("mark_applied", [a])
    check(mail)
    assert offered() == [] and _state(b) == "form_unconfirmed"
