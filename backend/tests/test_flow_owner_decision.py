"""Skip and Mark applied win until Submit is pressed, whatever the worker is doing at that moment."""
import json

import pytest

import core
import review_inbox
import selected_apply as sa
from flow_world import _undo, job, prof, spawned, task  # noqa: F401

APPLIED = {"status": "applied", "submission_attempted": True, "submission_confirmed": True}


def start(ids, prof, spawned, monkeypatch, execute):
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert sa.enqueue(prof, ids, False)["jobs"] == len(ids)
    return sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)


def test_skip_takes_a_waiting_application_out_of_the_queue(prof, spawned, monkeypatch):
    ids, opened, said = [job(n) for n in range(1, 4)], [], []

    def execute(j, m, d):
        if not opened:
            said.append(review_inbox.act("skip", [ids[2]]))
        opened.append(j["id"])
        return APPLIED
    start(ids, prof, spawned, monkeypatch, execute)
    assert said[0]["done"] == [ids[2]] and opened == ids[:2]
    assert task(ids[2])["job_status"] == "skip" and task(ids[2])["state"] == "cancelled"


def test_mark_applied_takes_a_waiting_application_out_of_the_queue(prof, spawned, monkeypatch):
    ids, opened = [job(1), job(2)], []

    def execute(j, m, d):
        if not opened:
            review_inbox.act("mark_applied", [ids[1]])
        opened.append(j["id"])
        return APPLIED
    start(ids, prof, spawned, monkeypatch, execute)
    assert opened == ids[:1] and task(ids[1])["job_status"] == "applied"


@pytest.mark.parametrize("action,status", [("skip", "skip"), ("mark_applied", "applied")])
def test_a_decision_while_the_form_is_filled_is_kept(prof, spawned, monkeypatch, action, status):
    jid = job(1)

    def execute(j, m, d):
        sa.report_stage(j, "form_scan")
        assert review_inbox.act(action, [jid])["done"] == [jid]
        return {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "needs answers: X", "submission_attempted": False}
    start([jid], prof, spawned, monkeypatch, execute)
    assert task(jid)["job_status"] == status and review_inbox.items() == []


def test_a_decision_during_the_form_stops_it_before_submit(prof, spawned, monkeypatch):
    jid, clicked = job(1), []

    def execute(j, m, d):
        sa.report_stage(j, "form_scan")
        review_inbox.act("skip", [jid])
        j["_apply_progress"] = {"submission_attempted": True}  # as the form filler does right before the click
        sa.report_stage(j, "apply_click")
        clicked.append(1)
        return APPLIED
    start([jid], prof, spawned, monkeypatch, execute)
    t = task(jid)
    assert not clicked and t["state"] == "cancelled" and t["job_status"] == "skip" and t["result"]["submission_attempted"] is False


def test_too_late_after_submit_and_the_sent_application_stays_recorded(prof, spawned, monkeypatch):
    jid, said = job(1), []

    def execute(j, m, d):
        sa.report_stage(j, "form_scan")
        j["_apply_progress"] = {"submission_attempted": True}
        sa.report_stage(j, "apply_click")
        said.append(review_inbox.act("skip", [jid]))
        return APPLIED
    start([jid], prof, spawned, monkeypatch, execute)
    assert said[0]["done"] == [] and "already being sent" in said[0]["skipped"][0]["reason"]
    assert task(jid)["state"] == "applied" and task(jid)["job_status"] == "applied"


def test_a_new_apply_replaces_an_old_skip(prof, spawned, monkeypatch):
    jid, opened = job(1), []
    review_inbox.act("skip", [jid])
    with core.db() as db:
        db.execute("UPDATE jobs SET status='scored' WHERE id=?", (jid,))  # selected again on purpose
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: opened.append(j["id"]) or APPLIED)
    assert opened == [jid] and task(jid)["state"] == "applied"
