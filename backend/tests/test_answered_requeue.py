"""A job that stopped only for answers is retried once they all exist: automatically, once per change, never after a
possible submission. Synthetic people and companies only."""
import json
import uuid

import pytest

import autopilot
import career_apply_select
import core
import form_qa
import selected_apply as sa

URL = "https://jobs.lever.co/acme/1b2c3d4e-0000-4000-8000-000000000001"
Q1, Q2 = "Have you led an on-call rotation?", "Which observability tool do you like most?"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4\n")
    profile = {"applicant": {"name": "Asha Rao", "resume_path": str(cv)}, "autopilot": {}, "limits": {}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "")
    return profile


def stop(jid=1, *, fields=(Q1, Q2), attempts=2, **over):
    """Two live attempts, the last one stopped on `fields`, exactly as the worker records it."""
    now = core.now_iso()
    result = {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "required Lever fields not answerable",
              "submission_attempted": False, "submission_confirmed": False,
              "missing_questions": list(fields), "missing_fields": [{"label": q, "kind": "text", "options": []} for q in fields], **over}
    job = {"id": jid, "url": URL, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}
    sa.stamp_answers(job, result, False)
    with core.db() as db:
        db.execute("INSERT OR IGNORE INTO jobs(id,source,ext_id,url,apply_url,title,company,location,score,status,reason,found_at,updated_at) "
                   "VALUES(?,'career',?,?,'',?,?,?,80,'scored','',?,?)", (jid, str(jid), URL, job["title"], job["company"], job["location"], now, now))
        for _ in range(attempts):
            db.execute("INSERT INTO form_attempts(job_id,at,status,reason,screenshot,dry) VALUES(?,?,'unresolved','','',0)", (jid, now))
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'r','career',?,0,?,'scored',?,?,?)",
                   (uuid.uuid4().hex, jid, URL, sa.result_state(result), now, now, json.dumps(result)))
    sa.remember_route("career", URL, False, result, company="Acme", job_id=jid)


def last_task():
    with core.db() as db:
        row = db.execute("SELECT state,result FROM application_tasks ORDER BY id DESC LIMIT 1").fetchone()
    return row["state"], json.loads(row["result"])


def eligible(profile):
    return [j["id"] for j in career_apply_select.eligible(profile, None, None, dry=True)[0]]


def test_job_is_reopened_only_when_every_question_is_answered(env):
    stop()
    form_qa.remember(Q1, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [] and eligible(env) == []
    form_qa.remember(Q2, "Grafana", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1]
    state, result = last_task()
    assert state == "retryable" and result["reason_code"] == "answers_ready" and result["stopped_code"] == "ats_unanswered"
    # The used-up attempts and retry days of the unanswered form no longer block it, and its hold is gone.
    assert eligible(env) == [1]
    with core.db() as db:
        assert sa.hold_reason(db, "career", URL, False) == ""


def test_live_run_plans_it_as_a_retry(env):
    stop()
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    queue = autopilot.cleanup_and_retry_phase(env, autopilot.cfg(env), False)
    assert queue["retry_ids"] == [1] and queue["deferred_ids"] == []


def test_same_answers_never_reopen_it_twice(env):
    stop()
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1]
    stop(attempts=1)  # the retry failed on the same questions although they are answered
    assert sa.requeue_answered_jobs() == [] and eligible(env) == []
    form_qa.remember(Q2, "Prometheus", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1]


@pytest.mark.parametrize("over", [
    {"submission_attempted": True}, {"submission_attempted": None}, {"reason_code": "step_stuck"},
    {"status": "unconfirmed", "submission_attempted": True}, {"reason_code": "extra_document_required"},
])
def test_never_reopened_when_something_may_have_been_sent_or_it_is_no_question(env, over):
    stop(**over)
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == []


def test_never_reopened_after_an_uncertain_application_of_the_same_posting(env):
    stop()
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career','DevOps Engineer','Acme','Pune',?,'unconfirmed',?)",
                   (URL, core.now_iso()))
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == []


def test_sensitive_question_needs_its_own_answer(env):
    stop(fields=("Will you require visa sponsorship to work in Germany?",))
    form_qa.remember(Q1, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == []


def test_tasks_stopped_before_this_build_are_understood(env):
    stop(missing_fields=None)
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    with core.db() as db:
        row = db.execute("SELECT id,result FROM application_tasks").fetchone()
        old = {k: v for k, v in json.loads(row["result"]).items() if k not in ("missing_fields", "answers_sig")}
        db.execute("UPDATE application_tasks SET result=? WHERE id=?", (json.dumps(old), row["id"]))
    assert sa.requeue_answered_jobs() == [1]


def test_country_answers_do_not_release_a_fresh_hold(env):
    form_qa.remember("Are you willing to relocate for this role?", "Yes", "Acme", location="Pune, India")
    stop()
    with core.db() as db:
        assert "Held for missing information" in sa.hold_reason(db, "career", URL, False)
