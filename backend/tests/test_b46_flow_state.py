"""B46: one application state, label and next action from the backend for Jobs, Review and Runs."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
os.environ.setdefault("JOBHUB_API_TOKEN", "t" * 40)

import core  # noqa: E402
import review_inbox  # noqa: E402
import selected_apply  # noqa: E402

WORKDAY = "https://rackspace.wd1.myworkdayjobs.com/en-US/External/job/X_R-1"


def _job(idx, status="scored", apply_url=None):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,ext_id,url,apply_url,title,company,location,status,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("jobspy-indeed", str(idx), f"https://in.indeed.com/viewjob?jk={idx}", apply_url, "GCP Admin",
             "Rackspace", "Remote", status, "2026-12-26T00:00:00+05:30", "2026-12-26T00:00:00+05:30")).lastrowid


def _task(job_id, state, result, run_id="run-b46"):
    with core.db() as db:
        return db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"b-{job_id}-{state}", job_id, run_id, "career", WORKDAY, 0, state, "scored",
             "2026-12-26T00:39:33+05:30", "2026-12-26T00:39:56+05:30", json.dumps(result))).lastrowid


# ---- the single table ------------------------------------------------------------------------------------------

def test_captcha_result_is_a_human_check():
    d = core.application_display("requires_input", {"status": "captcha", "reason_code": "human_verification"})
    assert (d["state"], d["label"], d["action"]) == ("human_check", "Human check on site", "solve_on_site")


def test_captcha_outcome_maps_to_human_check_state():
    assert selected_apply.result_state({"status": "captcha"}) == "human_check"


def test_no_form_is_apply_on_company_site_with_open_site_action():
    d = core.application_display("needs_review", {"status": "no_form", "reason_code": "manual_review",
                                                  "submission_attempted": False})
    assert (d["state"], d["label"], d["action"]) == ("company_site", "Apply on company site", "open_site")


def test_answer_needed_without_editable_questions_is_not_review_form():
    d = core.application_display("requires_input", {"status": "unresolved", "reason_code": "input_required"},
                                 has_questions=False)
    assert d["action"] != "answer"
    with_q = core.application_display("requires_input", {"status": "unresolved", "reason_code": "input_required"},
                                      has_questions=True)
    assert (with_q["state"], with_q["action"]) == ("requires_input", "answer")


def test_retryable_and_ready_and_applied_rows():
    assert core.application_display("retryable", {"status": "error"})["action"] == "retry"
    assert core.application_display("scored", {})["state"] == "ready"
    assert core.application_display("applied", {"status": "applied"})["label"] == "Applied"


# ---- Workday no_form says apply on company site ----------------------------------------------------------------

def test_workday_no_form_review_reason_says_apply_on_company_site():
    out = selected_apply.review_reason({"status": "no_form", "reason": "no application form found", "ats": "workday",
                                        "submission_attempted": False}, "career", WORKDAY)
    assert out["reason_code"] == "company_site_manual"
    assert WORKDAY in out["reason"]


# ---- Jobs, Review and Runs read the same display -------------------------------------------------------------

def test_jobs_review_and_runs_show_the_same_display_for_one_task():
    jid = _job(9501, apply_url=WORKDAY)
    result = {"status": "no_form", "reason": "no application form found", "reason_code": "manual_review",
              "ats": "workday", "submission_attempted": False, "state": "needs_review"}
    _task(jid, "needs_review", result)
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    jobs_view = selected_apply.decorate([job])[0]["display"]
    review_view = next(i for i in review_inbox.items() if i["job_id"] == jid)["display"]
    runs_view = next(o for o in core.application_outcomes("run-b46") if o["job_id"] == jid)["display"]
    assert jobs_view == review_view == runs_view
    assert jobs_view["action"] == "open_site" and jobs_view["url"] == WORKDAY


def test_review_need_follows_display_for_captcha_task():
    jid = _job(8261)
    _task(jid, "requires_input", {"status": "unresolved", "reason_code": "human_verification",
                                  "reason": "CAPTCHA on the form"}, run_id="run-cap")
    item = next(i for i in review_inbox.items() if i["job_id"] == jid)
    assert item["need"] == "human_check"
    assert item["display"]["state"] == "human_check"


# ---- the job status follows the task's final state -----------------------------------------------------------

def test_job_status_in_api_follows_final_task_state_display():
    jid = _job(9502, apply_url=WORKDAY)
    _task(jid, "needs_review", {"status": "no_form", "reason_code": "manual_review", "submission_attempted": False})
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    out = selected_apply.decorate([job])[0]
    # The raw jobs.status stays 'scored' (autopilot selects on it); the app reads display, which follows the task.
    assert out["status"] == "scored"
    assert out["display"]["state"] == "company_site"
