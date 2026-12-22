"""R17: a Naukri posting the server's browser cannot open must end quickly and say so.

Seen live on 2026-12-22: Naukri's edge answers headless Chromium with HTTP 403 "Access Denied" (plain
HTTP clients get the page). Some jobs then sat in the navigation stage for the full 360 s limit and were
reported as 'form unconfirmed', as if the application might have been sent. Nothing had been sent.
"""
import selected_apply


def test_naukri_default_limit_is_shorter_than_other_boards():
    assert selected_apply.job_time_limit_sec({}) == 360
    assert selected_apply.job_time_limit_sec({}, "linkedin") == 360
    assert selected_apply.job_time_limit_sec({}, "naukri") == 150


def test_explicit_profile_limits_win_for_naukri():
    assert selected_apply.job_time_limit_sec({"limits": {"apply_job_timeout_sec": 90}}, "naukri") == 90
    assert selected_apply.job_time_limit_sec({"limits": {"naukri_job_timeout_sec": 200}}, "naukri") == 200
    assert selected_apply.job_time_limit_sec({"limits": {"naukri_job_timeout_sec": 5000}}, "naukri") == 3600


def test_timeout_before_the_form_was_reached_is_a_blocked_posting_not_an_unconfirmed_application():
    job = {"_last_stage": "navigation", "application_method": "naukri"}
    out = selected_apply.timeout_outcome(job, 150, dry=False)
    assert out["status"] == "error"
    assert out["reason_code"] == "navigation_stalled"
    assert out["submission_attempted"] is False and out["submission_confirmed"] is False
    assert out["last_stage"] == "navigation"
    assert "Naukri" in out["reason"] and "apply yourself" in out["reason"].lower()


def test_other_boards_get_the_same_honest_answer_without_the_naukri_wording():
    out = selected_apply.timeout_outcome({"_last_stage": "session_check"}, 360, dry=False)
    assert out["reason_code"] == "navigation_stalled" and out["submission_attempted"] is False
    assert "Naukri" not in out["reason"]


def test_a_timeout_after_the_form_stage_still_asks_for_review():
    out = selected_apply.timeout_outcome({"_last_stage": "confirmation"}, 150, dry=False)
    assert out["status"] == "unconfirmed" and out["reason_code"] == "job_timeout"


def test_a_timeout_after_an_apply_click_is_never_called_safe():
    job = {"_last_stage": "navigation", "_apply_progress": {"submission_attempted": True}}
    out = selected_apply.timeout_outcome(job, 150, dry=False)
    assert out["reason_code"] == "job_timeout" and out["status"] == "unconfirmed"
