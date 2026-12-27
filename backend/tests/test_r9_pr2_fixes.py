"""Second pull request: fixes for the findings of the independent review (Chat On Steroids, 17 Dec 2026)."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_r9_notify import _expire, _question, client, env, sent  # noqa: E402,F401  (shared fixtures and helpers)

import attention  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import phone_alerts  # noqa: E402
import selected_apply  # noqa: E402


# ---------------------------------------------------------------- V2-01: the board lane's company fallback has its own profile
def test_board_lane_company_fallback_never_shares_the_career_1_profile_dir():
    board = selected_apply.executor_profile_dir("career", "board")
    career1 = selected_apply.executor_profile_dir("career", "career-1")
    career2 = selected_apply.executor_profile_dir("career", "career-2")
    career3 = selected_apply.executor_profile_dir("career", "career-3")
    assert len({board, career1, career2, career3}) == 4
    assert board.name == "career-board" and career1.name == "career" and career2.name == "career-2"
    assert career3.name == "career-3"
    # board sites keep their own saved sign-in profiles
    assert selected_apply.executor_profile_dir("linkedin", "board").name == "linkedin"
    assert selected_apply.executor_profile_dir("naukri", "board").name == "naukri"
    # an old run without a lane keeps the old directory
    assert selected_apply.executor_profile_dir("career", "").name == "career"


# ---------------------------------------------------------------- V2-02: a late answer is saved once, inside a grace window
def test_late_answer_is_saved_once_and_the_capability_is_consumed(client, sent):
    rid, _ = _question(sent, reason="Notice period (days)?")
    k = _expire(rid)
    first = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "30"})
    assert first.status_code == 200 and "saved" in first.text.lower()
    assert form_qa.answers()["notice period days"] == "30"
    second = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "45"})
    assert second.status_code == 200 and "nothing was changed" in second.text.lower()
    assert form_qa.answers()["notice period days"] == "30"  # the same link cannot rewrite the saved answer


def test_late_answer_after_the_grace_window_is_not_saved(client, sent):
    rid, _ = _question(sent, reason="Notice period (days)?")
    with attention._db() as c:
        c.execute("UPDATE attention SET expires=? WHERE id=?", (time.time() - attention.LATE_ANSWER_GRACE_SEC - 60, rid))
    k = attention.sign(rid, attention.get(rid)["expires"], "answer")
    r = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "30"})
    assert r.status_code == 200 and "nothing was changed" in r.text.lower()
    assert form_qa.all_questions() == []


def test_late_answer_inside_the_grace_window_is_still_saved(client, sent):
    rid, _ = _question(sent, reason="Notice period (days)?")
    with attention._db() as c:
        c.execute("UPDATE attention SET expires=? WHERE id=?", (time.time() - attention.LATE_ANSWER_GRACE_SEC + 600, rid))
    k = attention.sign(rid, attention.get(rid)["expires"], "answer")
    assert "saved" in client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "30"}).text.lower()


# ---------------------------------------------------------------- OpenQodex on PR2: a rejected late answer does not burn the one-time claim
def test_invalid_late_answer_gets_a_message_and_keeps_the_claim(client, sent):
    rid, _ = _question(sent, reason="How many years of experience do you have with Ansible?")
    k = _expire(rid)
    bad = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "lots"})
    assert bad.status_code == 200 and "does not fit" in bad.text.lower()  # no 500
    assert not attention.get(rid).get("late_answered")
    assert form_qa.all_questions() == []
    good = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "5"})
    assert good.status_code == 200 and "saved" in good.text.lower()
    assert attention.get(rid)["late_answered"] == 1


# ---------------------------------------------------------------- V2-03: one answer length everywhere
def test_answer_length_is_the_same_in_page_api_and_storage(client, sent):
    assert phone_alerts.MAX_ANSWER == attention.MAX_ANSWER == 1000
    rid, (_, _, url) = _question(sent)
    k = url.split("k=")[1]
    page = client.get(f"/api/v1/attention/answer?id={rid}&k={k}")
    assert 'maxlength="1000"' in page.text
    too_long = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": "x" * 1001})
    assert too_long.status_code == 422 and attention.get(rid)["status"] == "open"
    full = "y" * 1000
    ok = client.post("/api/v1/attention/answer", data={"id": rid, "k": k, "value": full})
    assert ok.status_code == 200 and attention.get(rid)["value"] == full  # nothing is silently cut
