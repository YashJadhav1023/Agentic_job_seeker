"""B45: how the review screen and retry treat a refused Submit and an uncertain one."""
import core
import review_inbox
import selected_apply
from test_review_inbox import _add_job, _add_task, client, tmp_profile  # noqa: F401

REFUSED = {"status": "unresolved", "reason_code": "submit_rejected", "submission_attempted": False,
           "submission_confirmed": False,
           "reason": "The employer's form refused Submit and stayed open, so nothing was sent: Portfolio is required."}


def _fake_enqueue(called):
    return lambda p, ids, dry, fresh_preview=False: called.append(ids) or {
        "run_id": "applications-selected-1", "routes": [{"job_id": i} for i in ids], "skipped": []}


def test_refused_submit_is_not_shown_as_check_sent_or_missing_answers(tmp_profile):
    jid = _add_job(70)
    _add_task(jid, state="requires_input", result=REFUSED)
    item = next(i for i in review_inbox.items() if i["job_id"] == jid)
    assert item["need"] == "error", item
    assert "nothing was sent" in item["reason"] and "answer" not in item["reason"], item
    assert "Portfolio is required" in item["detail"], item


def test_refused_submit_can_be_retried_without_not_sent(monkeypatch, tmp_profile):
    jid = _add_job(71)
    _add_task(jid, state="requires_input", result=REFUSED)
    called = []
    monkeypatch.setattr(selected_apply, "enqueue", _fake_enqueue(called))
    r = review_inbox.act("retry", [jid], dry_run=True)
    assert r["done"] == [jid] and called == [[jid]], r


def test_retry_of_uncertain_job_explains_the_not_sent_step_in_plain_words(monkeypatch, tmp_profile):
    jid = _add_job(72, status="form_unconfirmed")
    _add_task(jid, state="form_unconfirmed", result={"status": "unconfirmed", "submission_attempted": True})
    monkeypatch.setattr(selected_apply, "enqueue", _fake_enqueue([]))
    reason = review_inbox.act("retry", [jid])["skipped"][0]["reason"]
    assert "not_applied" not in reason and "_" not in reason, reason
    assert "Not sent" in reason, reason


def test_after_not_sent_the_real_submission_guard_lets_a_new_attempt_start(tmp_profile):
    jid = _add_job(73, status="form_unconfirmed")
    tid = _add_task(jid, state="form_unconfirmed", result={"status": "unconfirmed", "submission_attempted": True})
    done = review_inbox.act("not_applied", [jid], task_ids={str(jid): tid})
    assert done["done"] == [jid], done
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        assert selected_apply._submission_guard(db, job, f"https://example.com/apply/{jid}") is None
