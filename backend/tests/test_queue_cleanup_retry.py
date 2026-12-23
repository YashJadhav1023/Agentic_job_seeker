"""Queue cleanup, route-specific retry policy and Jobs/Review visibility."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

import ats_preflight
import autopilot
import core
import review_inbox
import selected_apply
import server_apply


def _insert_job(db, jid: int, *, status="scored", source="linkedin", url=None, apply_url="", title="DevOps Engineer", company="Acme", score=80.0):
    now = core.now_iso()
    u = url or f"https://www.linkedin.com/jobs/view/{4500000000 + jid}"
    db.execute(
        "INSERT INTO jobs(id,source,ext_id,url,apply_url,title,company,location,score,status,reason,found_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (jid, source, str(jid), u, apply_url, title, company, "Pune, India", score, status, "", now, now),
    )
    return u


def _insert_task(db, jid: int, *, method="linkedin", target_url, state="needs_review", result=None, dry_run=0, updated_at=None, run_id="run-1"):
    now = updated_at or core.now_iso()
    db.execute(
        "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (f"b-{jid}-{run_id}", jid, run_id, method, target_url, dry_run, state, "scored", now, now, json.dumps(result or {})),
    )


def test_linkedin_resume_hold_is_30_minutes_and_question_hold_is_7_days():
    with core.db() as db:
        u = _insert_job(db, 101)
    selected_apply.remember_route(
        "linkedin", u, False,
        {"status": "unresolved", "reason_code": "resume_not_selected", "reason": "Failed to upload resume.", "submission_attempted": False},
        profile={}, company="Acme", job_id=101,
    )
    hold = core.kv_get(selected_apply._hold_key("linkedin", u, False))
    held_at = datetime.fromisoformat(hold["held_at"])
    until = datetime.fromisoformat(hold["until"])
    assert until - held_at == timedelta(minutes=30)
    with core.db() as db:
        assert "30 minutes" in selected_apply.retry_reason(db, "linkedin", u, False, profile={})

    with core.db() as db:
        u2 = _insert_job(db, 102)
    selected_apply.remember_route(
        "linkedin", u2, False,
        {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "Notice period?", "submission_attempted": False},
        profile={}, company="Acme", job_id=102,
    )
    hold2 = core.kv_get(selected_apply._hold_key("linkedin", u2, False))
    assert (datetime.fromisoformat(hold2["until"]) - datetime.fromisoformat(hold2["held_at"])).total_seconds() / 3600 >= 24 * 6.9


def test_sync_closed_jobs_updates_only_safe_statuses_and_latest_closed():
    with core.db() as db:
        u1 = _insert_job(db, 201, status="scored")
        _insert_task(db, 201, target_url=u1, state="closed", result={"status": "closed"})
        u2 = _insert_job(db, 202, status="scored")
        _insert_task(db, 202, target_url=u2, state="closed", result={"status": "closed"}, run_id="r1")
        _insert_task(db, 202, target_url=u2, state="needs_review", result={"status": "no_form"}, run_id="r2")
        u3 = _insert_job(db, 203, status="applied")
        _insert_task(db, 203, target_url=u3, state="closed", result={"status": "closed"})
        u4 = _insert_job(db, 204, status="form_unconfirmed")
        _insert_task(db, 204, target_url=u4, state="closed", result={"status": "closed"})
        u5 = _insert_job(db, 205, status="emailed")
        _insert_task(db, 205, target_url=u5, state="closed", result={"status": "closed"})

    changed = selected_apply.sync_closed_jobs()
    assert changed == 1
    with core.db() as db:
        statuses = {r["id"]: r["status"] for r in db.execute("SELECT id, status FROM jobs WHERE id BETWEEN 201 AND 205")}
    assert statuses == {201: "closed", 202: "scored", 203: "applied", 204: "form_unconfirmed", 205: "emailed"}


def test_selected_apply_run_marks_job_closed_when_live_task_closes(monkeypatch):
    batch_id = "a" * 32
    with core.db() as db:
        u = _insert_job(db, 250, status="queued")
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
            "VALUES(?,250,'run-closed','linkedin',?,0,'queued','scored',?,?,?)",
            (batch_id, u, core.now_iso(), core.now_iso(), "{}"),
        )
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(core, "real_actions_allowed", lambda *a: (True, ""))
    res = selected_apply.run(
        batch_id,
        profile={},
        execute=lambda *a, **kw: {"status": "closed", "reason": "No longer accepting applications", "submission_attempted": False},
        session_ok=lambda *a: True,
    )
    assert res["closed"] == 1
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=250").fetchone()["status"] == "skip"
    assert server_apply.list_jobs({"active_only": True})["total"] == 0
    assert [j["id"] for j in server_apply.list_jobs({"status": "closed"})["jobs"]] == [250]


def test_resume_repeat_failure_and_legacy_holds_cannot_freeze_a_job():
    with core.db() as db:
        u = _insert_job(db, 290)
    result = {"status": "unresolved", "reason_code": "resume_not_selected", "submission_attempted": False}
    key = selected_apply._hold_key("linkedin", u, False)
    for _ in range(2):
        selected_apply.remember_route("linkedin", u, False, result, profile={}, company="Acme", job_id=290)
        hold = core.kv_get(key)
        hold["held_at"] = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
        hold["until"] = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        hold["max_hold_retried"] = True
        core.kv_set(key, hold)
        with core.db() as db:
            assert not selected_apply.retry_reason(db, "linkedin", u, False, profile={})
        assert not selected_apply.held_jobs(profile={})


@pytest.mark.parametrize("dry", [False, True])
def test_career_missing_form_and_linkedin_redirect_can_be_retried_immediately(dry):
    keka = "https://coditude.keka.com/careers/jobdetails/172989"
    result = {"status": "no_form", "reason_code": "route_unverified", "submission_attempted": False,
              "external_url": keka, "external_evidence": "explicit_apply_link", "verify_detail": "no_endpoint"}
    with core.db() as db:
        li = _insert_job(db, 826, company="Coditude")
        db.execute("UPDATE jobs SET apply_type='external' WHERE id=826")
        _insert_task(db, 826, target_url=li, dry_run=int(dry), result=result)
        career = _insert_job(db, 827, source="career", url="https://careers.example.com/jobs/12")
        _insert_task(db, 827, method="career", target_url=career, dry_run=int(dry),
                     result={"status": "no_form", "submission_attempted": False})
    for method, target in (("career", career), ("linkedin", li)):
        # Pre-upgrade rows lack a reason_code. Both the KV and task-history paths must agree.
        key = selected_apply._retry_key(method, target, dry)
        core.kv_set(key, {"status": "no_form", "until": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()})
        with core.db() as db:
            job = dict(db.execute("SELECT * FROM jobs WHERE url=?", (target,)).fetchone())
            assert not selected_apply.retry_reason(db, method, target, dry, job=job)
            db.execute("DELETE FROM kv WHERE key=?", (key,))
        with core.db() as db:
            assert not selected_apply.retry_reason(db, method, target, dry, job=job)
    by_id = {item["job_id"]: item for item in review_inbox.items()}
    assert by_id[826]["apply_url"] == keka
    assert "retry_after" not in by_id[826] and "retry_after" not in by_id[827]
    with core.db() as db:
        assert not db.execute("SELECT apply_url FROM jobs WHERE id=826").fetchone()[0]


def test_old_redirect_cooldown_uses_explicit_evidence_even_with_unknown_apply_type():
    link = "https://coditude.keka.com/careers/jobdetails/172989"
    with core.db() as db:
        url = _insert_job(db, 820, apply_url="https://careers.example.org/old-guess")
        db.execute("UPDATE jobs SET resolve_note='fuzzy company guess' WHERE id=820")
        _insert_task(db, 820, target_url=url, result={
            "status": "no_form", "reason_code": "route_unverified", "submission_attempted": False,
            "external_url": link, "external_evidence": "explicit_apply_link"})
    core.kv_set(selected_apply._retry_key("linkedin", url, False), {
        "status": "no_form", "until": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()})
    item = review_inbox.items()[0]
    assert item["apply_url"] == link and item["manual_employer_link"]
    assert "retry_after" not in item
    with core.db() as db:
        assert not selected_apply.retry_reason(db, "linkedin", url, False)


def test_review_uses_current_canonical_target_and_native_resume_timer():
    with core.db() as db:
        li = _insert_job(db, 291)
        _insert_task(db, 291, target_url=li, state="requires_input",
                     result={"status": "unresolved", "reason_code": "resume_not_selected", "submission_attempted": False})
        other = _insert_job(db, 292, apply_url="https://careers.example.com/jobs/12")
        _insert_task(db, 292, target_url=other, result={"status": "no_form", "submission_attempted": False})
    selected_apply.remember_route("linkedin", li + "?trk=old", False,
                                  {"status": "unresolved", "reason_code": "resume_not_selected",
                                   "submission_attempted": False}, company="Acme", job_id=291)
    selected_apply.remember_route("linkedin", other, False, {"status": "no_form", "submission_attempted": False})
    items = {item["job_id"]: item for item in review_inbox.items()}
    assert "30 minutes" in items[291]["retry_blocked_reason"]
    assert items[291]["retry_after"]
    assert "retry_after" not in items[292]


def test_review_inbox_exposes_retry_cooldown_only_when_blocked():
    with core.db() as db:
        u_cool = _insert_job(db, 301, status="scored")
        _insert_task(db, 301, target_url=u_cool, state="needs_review",
                     result={"status": "no_form", "reason_code": "manual_review", "submission_attempted": False})
        u_open = _insert_job(db, 302, status="scored")
        _insert_task(db, 302, target_url=u_open, state="needs_review",
                     updated_at=(datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                     result={"status": "error", "reason_code": "manual_review", "submission_attempted": False})
        u_chk = _insert_job(db, 303, status="form_unconfirmed")
        _insert_task(db, 303, target_url=u_chk, state="form_unconfirmed",
                     result={"status": "unconfirmed", "submission_attempted": True})

    selected_apply.remember_route("linkedin", u_cool, False, {"status": "no_form", "submission_attempted": False})
    by_id = {x["job_id"]: x for x in review_inbox.items()}
    assert "24-hour cooldown" in (by_id[301].get("retry_blocked_reason") or "")
    assert by_id[301].get("retry_after")
    assert not by_id[302].get("retry_blocked_reason")
    assert not by_id[303].get("retry_blocked_reason")


def test_cleanup_and_retry_phase_archives_only_confirmed_dead_ats_and_caps_retries(monkeypatch):
    gh_404 = "https://boards.greenhouse.io/acme/jobs/111"
    gh_403 = "https://boards.greenhouse.io/acme/jobs/222"
    gh_err = "https://boards.greenhouse.io/acme/jobs/333"
    keka = "https://coditude.keka.com/careers/jobdetails/172989"
    with core.db() as db:
        u_closed = _insert_job(db, 401, status="scored")
        _insert_task(db, 401, target_url=u_closed, state="closed", result={"status": "closed"})
        for jid, ext in ((402, gh_404), (403, gh_403), (404, gh_err), (405, keka)):
            u = _insert_job(db, jid, status="scored")
            _insert_task(db, jid, target_url=u, state="needs_review",
                         result={"status": "no_form", "reason_code": "route_unverified", "external_url": ext, "submission_attempted": False})
        u_r1 = _insert_job(db, 406, status="scored")
        _insert_task(db, 406, target_url=u_r1, state="retryable", result={"status": "error", "submission_attempted": False})
        u_r2 = _insert_job(db, 407, status="scored")
        _insert_task(db, 407, target_url=u_r2, state="requires_input", result={"status": "unresolved", "reason_code": "resume_not_selected", "submission_attempted": False})
        u_r3 = _insert_job(db, 408, status="scored")
        _insert_task(db, 408, target_url=u_r3, state="retryable", result={"status": "error", "submission_attempted": False})
        u_r4 = _insert_job(db, 409, status="scored")
        _insert_task(db, 409, target_url=u_r4, state="retryable", result={"status": "error", "submission_attempted": False})
        u_skip_q = _insert_job(db, 410, status="scored")
        _insert_task(db, 410, target_url=u_skip_q, state="requires_input", result={"status": "unresolved", "reason_code": "ats_unanswered", "submission_attempted": False})
        u_skip_unc = _insert_job(db, 411, status="form_unconfirmed", company="Unrelated")
        _insert_task(db, 411, target_url=u_skip_unc, state="form_unconfirmed", result={"status": "unconfirmed", "submission_attempted": True})
        u_skip_man = _insert_job(db, 412, status="scored")
        _insert_task(db, 412, target_url=u_skip_man, state="needs_review", result={"status": "no_form", "reason_code": "company_site_manual", "submission_attempted": False})
        u_skip_nau = _insert_job(db, 413, status="scored", source="naukri", url="https://www.naukri.com/job-listings-devops-999")
        _insert_task(db, 413, method="naukri", target_url=u_skip_nau, state="retryable", result={"status": "error", "submission_attempted": False})

    class _Resp:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {}

    def fake_get(url, **kw):
        if "/111" in url:
            return _Resp(404)
        if "/222" in url:
            return _Resp(403)
        raise ats_preflight.requests.Timeout("boom")

    monkeypatch.setattr(ats_preflight.requests, "get", fake_get)
    monkeypatch.setattr(selected_apply, "job_ineligible_reason", lambda *a, **kw: ("", {}))
    enqueued = []
    monkeypatch.setattr("session_check.gate", lambda *a, **kw: True)
    monkeypatch.setattr(selected_apply, "enqueue", lambda profile, ids, dry, **kw: enqueued.append(list(ids)) or {
        "run_id": "ap-retry-1", "jobs": len(ids), "routes": [{"job_id": jid} for jid in ids]})
    monkeypatch.setattr(core, "run_status", lambda rid, tail=40: {"running": False, "queued": False, "state": "ok"})

    out = autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), False, max_check=5, max_retry=3)
    assert out["closed_synced"] == 1
    assert out["dead_archived"] == 1
    assert out["retry_ids"] == [406, 407, 408]
    assert enqueued == []  # No extra worker, session or cap allowance in cleanup.
    autopilot.apply_platform({}, autopilot.cfg({}), "linkedin", False, queue=out)
    assert enqueued == [[406, 407, 408]]
    assert out["retried_ids"] == [406, 407, 408]

    with core.db() as db:
        st = {r["id"]: r["status"] for r in db.execute("SELECT id, status FROM jobs WHERE id BETWEEN 401 AND 413")}
    assert st[401] == "closed"
    assert st[402] == "closed"
    assert st[403] == "scored"
    assert st[404] == "scored"
    assert st[405] == "scored"
    assert st[411] == "form_unconfirmed"

    # Re-running within 24h skips re-checking 403/404.
    called = []
    monkeypatch.setattr(ats_preflight.requests, "get", lambda url, **kw: called.append(url) or _Resp(404))
    out2 = autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), False, max_check=5, max_retry=0)
    assert called == []
    assert out2["dead_archived"] == 0

    notes = autopilot._phase_notes({"cleanup_retry": out}, False)
    assert any("Queue cleanup:" in n and "1 closed synced" in n and "1 dead posting archived" in n and "3 retried" in n for n in notes)


def test_cleanup_skips_preview_and_never_archives_changed_task_or_whole_board(monkeypatch):
    with core.db() as db:
        for jid, link in [(600, "https://boards.greenhouse.io/abc/jobs/123"),
                          (601, "https://boards.greenhouse.io/abc/jobs/456"),
                          (602, "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111")]:
            u = _insert_job(db, jid)
            _insert_task(db, jid, target_url=u, result={"status": "no_form", "reason_code": "route_unverified",
                         "external_url": link, "submission_attempted": False})
        for jid in (603, 604):
            u = _insert_job(db, jid)
            _insert_task(db, jid, state="closed", dry_run=int(jid == 603), target_url=u)
    # Naive ISO timestamps used by older workers are UTC.
    core.kv_set("deadcheck:600", datetime.now(timezone.utc).replace(tzinfo=None).isoformat())
    calls = []

    def response(url, **kwargs):
        calls.append(url)
        with core.db() as db:
            _insert_task(db, 601, target_url="https://example.com/job", state="running", run_id="new")
        return type("Gone", (), {"status_code": 410})()

    monkeypatch.setattr(ats_preflight.requests, "get", response)
    preview = autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), True)
    assert not calls and not preview["closed_synced"] and not preview["dead_archived"]
    out = autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), False)
    assert calls == ["https://boards-api.greenhouse.io/v1/boards/abc/jobs/456"]
    assert not out["dead_archived"]
    assert out["closed_synced"] == 1
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY id")] == ["scored"] * 4 + ["closed"]


def test_cleanup_respects_platforms_and_pre_submit_proof(monkeypatch):
    with core.db() as db:
        for jid, attempted in [(701, True), (702, None), (703, False)]:
            u = _insert_job(db, jid)
            _insert_task(db, jid, state="retryable", target_url=u, result={"status": "error", "submission_attempted": attempted})
    monkeypatch.setattr(selected_apply, "enqueue", lambda *a, **kw: pytest.fail("cleanup must never spawn a second lane"))
    monkeypatch.setattr(selected_apply, "job_ineligible_reason", lambda *a, **kw: ("", {}))
    assert autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), False, platforms=["naukri"])["retry_ids"] == []
    assert autopilot.cleanup_and_retry_phase({}, autopilot.cfg({}), False, platforms=["linkedin"])["retry_ids"] == [703]


def test_archived_route_is_not_a_review_or_active_job():
    with core.db() as db:
        u = _insert_job(db, 750, status="closed")
        _insert_task(db, 750, target_url=u, result={"status": "no_form", "reason_code": "route_unverified"})
    assert not review_inbox.items()
    assert server_apply.list_jobs({"active_only": True})["total"] == 0
    rows = server_apply.list_jobs({"status": "closed"})["jobs"]
    assert len(rows) == 1 and rows[0]["application_state"] == "closed"


def test_list_jobs_active_only_and_archived_group():
    with core.db() as db:
        _insert_job(db, 501, status="scored")
        _insert_job(db, 502, status="skip")
        _insert_job(db, 503, status="closed")
        _insert_job(db, 504, status="applied")

    all_legacy = server_apply.list_jobs({})
    assert all_legacy["total"] == 4
    active = server_apply.list_jobs({"active_only": True})
    assert active["total"] == 2
    assert {j["id"] for j in active["jobs"]} == {501, 504}
    archived = server_apply.list_jobs({"statuses": ["skip", "closed"]})
    assert archived["total"] == 2
    assert {j["id"] for j in archived["jobs"]} == {502, 503}
