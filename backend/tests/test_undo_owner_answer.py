"""A wrong tap on "applied" or "not sent" can be taken back: everything it changed returns, the history stays, and
nothing is sent afterwards until the owner himself starts the job."""
import json
import uuid

import pytest

import apply_confirm
import career_apply_select
import core
import durable
import review_inbox
import selected_apply as sa
from flow_world import ME, Imap, _undo, job, prof, raw, spawned, task  # noqa: F401
from test_flow_evidence import _uncertain

TABLES = ("jobs", "application_tasks", "applications", "phone_handoffs", "form_attempts")


def state_of_everything():
    with core.db() as db:
        out = {t: [dict(r) for r in db.execute(f"SELECT * FROM {t}")] for t in TABLES}
        out["kv"] = {r[0]: r[1] for r in db.execute("SELECT key,value FROM kv WHERE key NOT LIKE 'owner_hold:%' AND key NOT LIKE 'owner_history:%'")}
    for row in out["jobs"]:
        row.pop("updated_at")
    for row in out["applications"]:
        row.pop("id")
    return out


def uncertain():
    """A job whose Submit was pressed without an answer, with everything the worker stores about it."""
    jid = _uncertain("Data Engineer", company="Globex", ago=3600)
    with core.db() as db:
        j = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        db.execute("UPDATE jobs SET reason='no confirmation after Submit' WHERE id=?", (jid,))
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career',?,?,'',?,'unconfirmed',?)",
                   (j["title"], j["company"], j["url"], core.now_iso()))
        db.execute("INSERT INTO kv(key,value) VALUES(?,'{}')", (sa._hold_key("career", j["url"], False),))
    return jid


def not_sent(jid):
    return review_inbox.act("not_applied", [jid], task_ids={str(jid): task(jid)["id"]})


def shown(jid):
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    return sa.decorate([row])[0]


@pytest.mark.parametrize("tap,action", [(lambda j: review_inbox.act("mark_applied", [j]), "applied"), (not_sent, "not_sent")],
                         ids=["applied", "not_sent"])
def test_everything_the_tap_changed_is_put_back(prof, tap, action):
    jid = uncertain()
    before = state_of_everything()
    assert tap(jid)["done"] == [jid] and state_of_everything() != before
    assert shown(jid)["undo"]["action"] == action
    assert review_inbox.act("undo", [jid]) == {"done": [jid], "skipped": [], "run_id": None}
    assert state_of_everything() == before
    assert [i["job_id"] for i in review_inbox.items()] == [jid] and "undo" not in shown(jid)
    with core.db() as db:
        history = json.loads(db.execute("SELECT value FROM kv WHERE key=?", (f"owner_history:{jid}",)).fetchone()[0])
    assert history[0]["action"] == action and history[0]["undone_at"]
    assert not review_inbox.act("undo", [jid])["done"]  # only once


def test_after_an_undo_only_the_owner_starts_the_job(prof, spawned):
    jid = job(1)
    review_inbox.act("mark_applied", [jid])
    review_inbox.act("undo", [jid])
    assert shown(jid)["status"] == "scored" and shown(jid)["waiting_for"]["kind"] == "your_choice"
    by_itself = sa.enqueue(prof, [jid], False)
    assert "took back" in by_itself["skipped"][0]["reason"] and not spawned
    import server_apply
    assert server_apply.apply_to_jobs({"job_ids": [jid], "dry_run": False})["jobs"] == 1
    with core.db() as db:
        assert not durable.held_for_owner(db, jid)


def test_the_company_site_lane_and_the_email_lane_leave_it_alone_too(prof, monkeypatch):
    import autopilot
    url = "https://jobs.lever.co/acme/1b2c3d4e-0000-4000-8000-000000000001"
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,jd_emails) VALUES('career',?,'Data Engineer','Acme','Pune, India','scored',80,'[]','[]')",
                         (url,)).lastrowid
    assert [j["id"] for j in career_apply_select.eligible(prof, None, None, dry=True)[0]] == [jid]
    review_inbox.act("mark_applied", [jid])
    review_inbox.act("undo", [jid])
    opened = []
    with core.db() as db:
        guard = sa._submission_guard(db, dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()), url)
    assert guard["reason_code"] == "owner_hold" and guard["submission_attempted"] is False
    monkeypatch.setattr(autopilot, "process_inbox", lambda p: {})
    monkeypatch.setattr(core, "dispatch_outreach", lambda *a, **k: opened.append(1))
    autopilot.email_phase(prof, {**autopilot.cfg(prof), "polish_model": ""}, False)
    assert not opened


def test_a_waiting_application_the_tap_had_stopped_does_not_start_again(prof, spawned, monkeypatch):
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)
    review_inbox.act("mark_applied", [jid])
    assert review_inbox.act("undo", [jid])["done"] == [jid]
    assert task(jid)["state"] == "cancelled" and task(jid)["job_status"] == "scored"


@pytest.mark.parametrize("by,who", [("email", "employer"), ("", "site")])
def test_a_confirmed_application_is_never_taken_back(prof, by, who):
    jid = uncertain()
    result = {"status": "applied", "submission_attempted": True, "submission_confirmed": True, **({"confirmed_by": by} if by else {})}
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='applied',result=?", (json.dumps(result),))
        db.execute("UPDATE jobs SET status='applied'")
    before = state_of_everything()
    out = review_inbox.act("undo", [jid])
    assert out["done"] == [] and who in out["skipped"][0]["reason"].lower() and "stays applied" in out["skipped"][0]["reason"]
    assert state_of_everything() == before and "undo" not in shown(jid)


def test_the_employers_mail_after_an_undo_confirms_the_job_for_good(prof, monkeypatch):
    jid = uncertain()
    review_inbox.act("mark_applied", [jid])
    review_inbox.act("undo", [jid])
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying for Data Engineer", "Thank you for applying. We received your application.")
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([mail]))
    assert task(jid)["state"] == "applied" and not review_inbox.act("undo", [jid])["done"]


def test_a_newer_application_ends_the_undo(prof, spawned):
    jid = uncertain()
    not_sent(jid)
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'career','https://careers.globex.com/new',0,'requires_input','scored',?,?,'{}')", (uuid.uuid4().hex, jid, core.now_iso(), core.now_iso()))
    out = review_inbox.act("undo", [jid])
    assert not out["done"] and "newer application" in out["skipped"][0]["reason"] and "undo" not in shown(jid)


def test_nothing_to_take_back(prof):
    jid = job(1)
    assert "no answer of yours" in review_inbox.act("undo", [jid])["skipped"][0]["reason"]


@pytest.mark.parametrize("tap", [lambda j: review_inbox.act("mark_applied", [j]), not_sent,
                                 lambda j: sa.review(j, task(j)["id"], "applied")], ids=["applied", "not_sent", "reviewed"])
def test_an_answer_given_before_this_version_can_be_taken_back_too(prof, tap):
    jid = uncertain()
    tap(jid)
    with core.db() as db:
        db.execute("DELETE FROM kv WHERE key LIKE 'owner_tap:%'")
    assert shown(jid)["undo"]
    assert review_inbox.act("undo", [jid])["done"] == [jid]
    t = task(jid)
    assert t["state"] == "form_unconfirmed" and t["job_status"] == "form_unconfirmed" and t["result"]["submission_attempted"] is True
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT status FROM applications")] == ["unconfirmed"]
        assert sa._submission_guard(db, dict(db.execute("SELECT * FROM jobs").fetchone()), t["target_url"])["status"] == "unresolved"


def test_the_route_takes_undo_and_the_phone_count_of_another_job_stays(prof):
    a, b = job(1), job(2)
    with core.db() as db:
        db.execute("INSERT INTO phone_handoffs VALUES(?,'confirmed','x')", (b,))
        with durable.owner_tap(db, a, "applied"):
            db.execute("INSERT INTO phone_handoffs VALUES(?,'confirmed','y')", (a,))
    review_inbox.act("undo", [a])
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT job_id FROM phone_handoffs")] == [b]
