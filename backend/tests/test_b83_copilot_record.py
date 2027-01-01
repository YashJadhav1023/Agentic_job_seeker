"""Build 83: recording an owner-submitted Copilot application."""
from __future__ import annotations

import json
import uuid

import pytest

import apply_confirm
import career_apply
import copilot
import core
from test_b81_funnel_copilot import _seed_job

POSTING = "https://careers.example.com/jobs/1"
OLD = "2020-01-01T00:00:00+00:00"


@pytest.fixture
def records(monkeypatch):
    calls = []
    monkeypatch.setattr(career_apply, "record", lambda job, *a, **k: calls.append(job["url"]))
    return calls


def _sql(query, *args):
    with core.db() as db:
        return [dict(r) for r in db.execute(query, args).fetchall()]


def _tasks(jid):
    return _sql("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id", jid)


def _seed(state="needs_review"):
    return _seed_job("SRE", "Acme", POSTING, state=state)


def _add_task(jid, dry_run):
    with core.db() as db:
        return db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,'career',?,?,'needs_review','new',?,?,'{}')",
            (uuid.uuid4().hex, jid, POSTING, dry_run, core.now_iso(), core.now_iso()),
        ).lastrowid


def test_repeat_mark_keeps_one_task_timestamp_and_metadata(records):
    jid, tid = _seed()
    first = copilot.mark_submitted(jid, url="https://other.example.org/x", task_id=tid)
    before = _tasks(jid)
    assert copilot.mark_submitted(jid, task_id=tid) == first == {"ok": True, "task_id": tid, "state": "form_unconfirmed"}
    assert _tasks(jid) == before and len(before) == 1
    result = json.loads(before[0]["result"])
    assert result["prior_reason_code"] == "company_site_manual" and result["owner_submitted_at"]
    assert before[0]["target_url"] == POSTING and records == [POSTING]


@pytest.mark.parametrize("gate", [
    "https://careers.example.com/login?next=/jobs/1",
    "https://sso.example.com/start",
    "https://careers.example.com/redirect.php?u=1",
])
def test_login_or_redirect_url_is_never_recorded(records, gate):
    jid, _ = _seed()
    _sql("UPDATE application_tasks SET target_url=? WHERE job_id=?", gate, jid)
    copilot.mark_submitted(jid, url=gate)
    assert _tasks(jid)[0]["target_url"] == POSTING and records == [POSTING]


@pytest.mark.parametrize(("state", "stage", "offset"), [
    ("running", '{"stage":"confirmation","attempted":true}', 0),
    ("running", '{"stage":"apply_click","attempted":true}', 0),
    ("needs_review", "", 999),
])
def test_sending_or_mismatched_task_is_rejected_without_writes(records, state, stage, offset):
    jid, tid = _seed(state)
    if stage:
        _sql("UPDATE application_tasks SET stage=? WHERE id=?", stage, tid)
    before = _tasks(jid)
    with pytest.raises(ValueError):
        copilot.mark_submitted(jid, task_id=tid + offset)
    assert _tasks(jid) == before and records == []


def test_queued_task_is_cancelled_when_owner_marks_submitted(records):
    jid, tid = _seed("queued")
    res = copilot.mark_submitted(jid, task_id=tid)
    assert res == {"ok": True, "task_id": tid, "state": "form_unconfirmed"}
    assert _tasks(jid)[0]["state"] == "form_unconfirmed"
    assert _sql("SELECT status FROM jobs WHERE id=?", jid)[0]["status"] == "form_unconfirmed"
    assert records == [POSTING]


def test_stale_live_task_id_is_rejected(records):
    jid, tid = _seed()
    _add_task(jid, 0)
    before = _tasks(jid)
    with pytest.raises(ValueError):
        copilot.mark_submitted(jid, task_id=tid)
    assert _tasks(jid) == before and records == []


@pytest.mark.parametrize("has_live", [True, False])
def test_dry_run_id_from_payload_can_be_marked_twice(records, has_live):
    jid, tid = _seed()
    if not has_live:
        _sql("DELETE FROM application_tasks WHERE id=?", tid)
    dry = _add_task(jid, 1)
    first = copilot.mark_submitted(jid, task_id=dry)
    assert copilot.mark_submitted(jid, task_id=dry) == first
    assert len([t for t in _tasks(jid) if not t["dry_run"]]) == 1 and len(records) == 1


def test_applied_job_status_is_not_downgraded(records):
    jid, _ = _seed()
    _sql("UPDATE jobs SET status='applied' WHERE id=?", jid)
    before = _tasks(jid)
    assert copilot.mark_submitted(jid)["already_applied"] is True
    assert _tasks(jid) == before and records == []
    assert _sql("SELECT status FROM jobs WHERE id=?", jid)[0]["status"] == "applied"


def test_candidates_use_owner_submission_time(records):
    jid, _ = _seed()
    _sql("UPDATE application_tasks SET created_at=? WHERE job_id=?", OLD, jid)
    copilot.mark_submitted(jid)
    stamp = json.loads(_tasks(jid)[0]["result"])["owner_submitted_at"]
    [cand] = [c for c in apply_confirm.candidates(14) if c["job_id"] == jid]
    assert cand["attempt_at"] == apply_confirm._ts(stamp) > apply_confirm._ts(OLD)
