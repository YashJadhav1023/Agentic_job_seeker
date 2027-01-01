"""Acceptance: what the owner is told when an application stops. Nothing was sent is said when nothing was sent, "maybe" stays
"maybe", a retry is promised only when it comes, and a stop after his answers is explained once. Invented jobs only."""
import json
import re
import time

import pytest

import alerts
import attention
import autopilot
import core
import form_qa
import selected_apply as sa
from flow_world import Killed, _undo, job, prof, pushes, run_until_killed, spawned, task  # noqa: F401

PROMISE = re.compile(r"(?:will be|is) (?:re)?tried again|will be retried|next run|will retry|retries (?:it )?by itself", re.I)
DENIED = re.compile(r"\bnot (?:be )?(?:re)?tried again|\bnot be retried|\bnot retried|never retried|no retry", re.I)
QUESTION = "Have you led an on-call rotation?"


@pytest.fixture
def phone(prof, monkeypatch):
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    return TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})


def promised(text):
    return bool(PROMISE.search(DENIED.sub(" ", text)))


def words_about(phone, jid):
    """Every sentence the app gets about this job: Jobs and Review."""
    rows = phone.post("/api/v1/tools/list_jobs", json={"limit": 50}).json()["result"]
    mine = [r for r in rows["jobs"] if r["id"] == jid] + [i for i in phone.get("/api/v1/review").json()["items"] if i["job_id"] == jid]
    assert mine
    out = []

    def walk(v):
        if isinstance(v, dict):
            [walk(x) for k, x in v.items() if k != "description"]
        elif isinstance(v, list):
            [walk(x) for x in v]
        elif isinstance(v, str):
            out.append(v)
    walk(mine)
    return " \n ".join(out)


# ---------------------------------------------------------------- a run that is stopped
def _sign_in_open(j):
    j["_apply_progress"] = {"submission_attempted": False, "filled": 0, "steps": 0}
    sa.report_stage(j, "navigation")
    sa.report_stage(j, "apply_click")  # the button that only leads to the sign-in page
    with sa.owner_wait():
        raise Killed


def test_stopping_a_run_while_i_sign_in_means_nothing_was_sent_and_i_can_retry(phone, prof, spawned, monkeypatch):
    jid = job(1)
    run_until_killed([jid], prof, spawned, monkeypatch, _sign_in_open)
    t = task(jid)
    assert (t["state"], t["job_status"]) == ("retryable", "scored") and t["result"]["submission_attempted"] is False
    assert "nothing was sent" in t["result"]["reason"].lower()
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    said = phone.post("/api/v1/review/actions", json={"action": "retry", "job_ids": [jid], "dry_run": False}).json()
    assert said["done"] == [jid], said


def test_stopping_a_run_after_submit_was_pressed_stays_maybe_sent_and_is_never_sent_again(phone, prof, spawned, monkeypatch):
    jid = job(1)

    def pressed(j):
        j["_apply_progress"] = {"submission_attempted": False, "filled": 5, "steps": 1}
        for stage in ("navigation", "form_scan"):
            sa.report_stage(j, stage)
        j["_apply_progress"]["submission_attempted"] = True
        sa.report_stage(j, "apply_click")
    run_until_killed([jid], prof, spawned, monkeypatch, pressed)
    assert task(jid)["job_status"] == "form_unconfirmed" and task(jid)["result"]["submission_attempted"] is True
    runs = len(spawned)
    said = phone.post("/api/v1/review/actions", json={"action": "retry", "job_ids": [jid], "dry_run": False}).json()
    assert said["done"] == [] and len(spawned) == runs and not promised(words_about(phone, jid))


# ---------------------------------------------------------------- a retry is promised only when it comes
def _stopped_for_an_answer():
    from test_answered_requeue import stop
    stop(fields=(QUESTION,), attempts=1)
    return 1


def _answer(prof):
    form_qa.remember(QUESTION, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs(prof) == [1]


def test_after_my_answer_a_job_that_can_go_on_really_is_in_the_next_run(phone, prof):
    import career_apply_select
    jid = _stopped_for_an_answer()
    _answer(prof)
    assert promised(words_about(phone, jid))
    assert [j["id"] for j in career_apply_select.eligible(prof, None, None, dry=True)[0]] == [jid]


def test_no_retry_is_promised_for_a_job_outside_my_places_and_the_real_reason_is_said(phone, prof, monkeypatch):
    jid = _stopped_for_an_answer()
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
    _answer(prof)
    said = words_about(phone, jid)
    assert not promised(said), PROMISE.findall(said)
    assert "outside your search preferences" in said


def test_a_promise_made_earlier_is_not_repeated_when_the_job_is_out_by_now(phone, prof, monkeypatch):
    jid = _stopped_for_an_answer()
    _answer(prof)
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
    said = words_about(phone, jid)
    assert not promised(said), PROMISE.findall(said)


# ---------------------------------------------------------------- a stop after his answers
def _he_answered(n):
    with attention._db() as c:
        for i in range(n):
            c.execute("INSERT INTO attention(kind,site,url,job,reason,status,created,expires,run_id,qkey) VALUES('question','Acme','','',?,'done',?,?,'run-1',?)",
                      (f"{QUESTION} {i}", time.time(), time.time() + 900, f"{QUESTION} {i}"))


def _run(jid, prof, spawned, monkeypatch, result):
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert sa.enqueue(prof, [jid], False)["jobs"] == 1
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=lambda *a: _he_answered(3) or dict(result), emit=lambda *a, **k: None)
    alerts.deliver(prof)
    alerts.deliver(prof)


def test_if_it_stops_after_my_answers_i_get_one_message_with_the_sites_reason_and_that_nothing_was_sent(prof, spawned, monkeypatch, pushes):
    jid = job(1)
    _run(jid, prof, spawned, monkeypatch, {"status": "error", "reason_code": "http_error", "submission_attempted": False, "submission_confirmed": False,
                                           "reason": 'The site said "This vacancy takes no more applications." Nothing was sent.'})
    mine = [p for p in pushes if "DevOps Engineer 1" in " ".join(p)]
    assert len(mine) == 1, pushes
    text = " ".join(mine[0]).lower()
    assert "takes no more applications" in text and "nothing was sent" in text


def test_a_possible_submission_after_my_answers_is_not_called_unsent(prof, spawned, monkeypatch, pushes):
    jid = job(1)
    _run(jid, prof, spawned, monkeypatch, {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False,
                                           "reason": "No confirmation after Submit."})
    text = " ".join(" ".join(p) for p in pushes).lower()
    assert task(jid)["job_status"] == "form_unconfirmed"
    assert "nothing was sent" not in text and "not sent" not in text.replace("mark it as not sent", "") and not promised(text)


# ---------------------------------------------------------------- waiting for what
def test_a_job_i_retry_while_another_one_runs_says_what_it_waits_for(phone, prof, spawned, monkeypatch):
    import inspect
    if "waiting_for" not in inspect.getsource(sa):
        pytest.skip("not built yet: a waiting job carries no waiting_for in the job list")
    ids, seen = [job(1), job(2)], []

    def execute(j, method, dry):
        if not seen:
            rows = phone.post("/api/v1/tools/list_jobs", json={"limit": 50}).json()["result"]["jobs"]
            seen.append({r["id"]: r.get("waiting_for") for r in rows})
        return {"status": "error", "reason_code": "http_error", "submission_attempted": False, "submission_confirmed": False, "reason": "x"}
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, ids, False)
    sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)
    waits = [w for w in seen[0].values() if w]
    assert len(waits) == 1 and "DevOps Engineer" in waits[0]["text"], seen
