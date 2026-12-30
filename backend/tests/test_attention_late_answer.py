"""Late form answers are reusable; late verification and login responses are not."""
import time

import attention
import form_qa
import pytest
import server_alarms


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)


def request(kind="question", reason="Notice period (days)?", status="expired", site="Acme"):
    rid = attention.request(kind, site, "https://example.test/job", reason,
                            "Engineer @ Acme", {"human_help": {"wait_minutes": 1}})
    if status != "open":
        attention.resolve(rid, status)
    return rid


def expire(rid):
    with attention._db() as db:
        db.execute("UPDATE attention SET expires=? WHERE id=?", (time.time() - 1, rid))


def test_late_question_answer_is_saved_to_form_qa():
    rid = request()
    assert attention.answer_or_remember(rid, "30") == {
        "closed": False, "saved_for_next_time": True}
    assert form_qa.answers()["notice period days"] == "30"
    assert attention.get(rid)["status"] == "expired"
    assert attention.wait_value(rid) is None


def test_unswept_expired_question_uses_original_question_and_company():
    rid = request(reason="Would you work nights? Options: Yes / No", status="open", site="Job board")
    expire(rid)
    assert server_alarms.attention_resolve({"id": rid, "value": " No "}) == {
        "closed": False, "saved_for_next_time": True}
    assert form_qa.answers("Acme") == {"would you work nights": "No"}
    assert form_qa.answers("Beta") == {}
    assert attention.get(rid)["status"] == "expired"
    assert not attention.get(rid)["value"]


@pytest.mark.parametrize("kind", ["otp", "login", "human_check"])
@pytest.mark.parametrize("status", ["expired", "open"])
def test_late_otp_is_never_saved_to_form_qa(kind, status):
    rid = request(kind, "Verification required", status)
    expire(rid)
    assert attention.answer_or_remember(rid, "fixture response") == {
        "closed": False, "saved_for_next_time": False}
    assert form_qa.all_questions() == []
    assert not attention.get(rid)["value"]


def test_open_question_is_delivered_to_waiting_bot_without_late_save():
    rid = request(status="open")
    assert attention.answer_or_remember(rid, "30") == {
        "closed": True, "saved_for_next_time": False}
    assert attention.wait_value(rid) == "30"
    assert form_qa.all_questions() == []


@pytest.mark.parametrize("status", ["done", "skipped"])
def test_completed_or_skipped_question_is_not_remembered(status):
    rid = request(status=status)
    expire(rid)
    assert attention.answer_or_remember(rid, "30") == {
        "closed": False, "saved_for_next_time": False, **({"already_answered": True} if status == "done" else {})}
    assert form_qa.all_questions() == []


def test_blank_answer_and_missing_request_are_not_saved():
    rid = request()
    for request_id, value in [(rid, "   "), (rid + 1, "30")]:
        assert attention.answer_or_remember(request_id, value) == {
            "closed": False, "saved_for_next_time": False}
    assert form_qa.all_questions() == []
