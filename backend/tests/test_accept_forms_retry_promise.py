"""Item 23, acceptance: "It will be retried in the next run" is said only of a job the next run really takes. A job he does not want
any more (place, employer) says the true reason instead. Invented person and employers; no browser."""
import json
import uuid

import pytest

import autopilot
import core
import form_qa
import selected_apply as sa

ASKED = "Which on-call tool do you like most?"
PROMISE = "next run"


@pytest.fixture
def owner(monkeypatch, tmp_path):
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4\n")
    profile = {"applicant": {"name": "Nila Verran", "resume_path": str(cv)}, "search": {"locations": ["Pune"], "keywords": ["Platform Engineer"]},
               "safety": {"dry_run_default": False, "confirmed_by_user": True}, "limits": {"max_applies_per_day_total": 100}, "autopilot": {"career_apply_max_per_day": 40}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    return profile


def stopped_for_an_answer(place, company="Quillmoor", n=1):
    """A live attempt that stopped at one question, as the worker records it. -> the job's id"""
    url, now = f"https://careers.{company.lower()}.com/jobs/{n}/platform-engineer", core.now_iso()
    field = {"label": ASKED, "kind": "text", "options": []}
    result = {"status": "unresolved", "reason_code": "input_required", "reason": "required fields not answerable", "submission_attempted": False, "submission_confirmed": False,
              "missing_questions": [ASKED], "missing_fields": [field]}
    job = {"url": url, "title": "Platform Engineer", "company": company, "location": place}
    with core.db() as db:
        job["id"] = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,found_at,updated_at) VALUES('career',?,?,?,?,'scored',80,'[]',?,?)",
                               (url, job["title"], company, place, now, now)).lastrowid
    sa.stamp_answers(job, result, False)
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,'r','career',?,0,?,'scored',?,?,?)",
                   (uuid.uuid4().hex, job["id"], url, sa.result_state(result), now, now, json.dumps(result)))
    sa.remember_route("career", url, False, result, company=company, job_id=job["id"])
    return job["id"]


def he_answers_and_the_next_run_starts(profile, *jobs):
    """-> {job: (what the app says, whether the run takes it)}"""
    with core.db() as db:
        companies = [db.execute("SELECT company,location FROM jobs WHERE id=?", (j,)).fetchone() for j in jobs]
    for company, place in companies:
        form_qa.remember(ASKED, "Pagerbell", company, location=place)
    sa.requeue_answered_jobs(profile)
    taken = autopilot.cleanup_and_retry_phase(profile, autopilot.cfg(profile), False)["retry_ids"]
    out = {}
    with core.db() as db:
        for j in jobs:
            result = json.loads(db.execute("SELECT result FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (j,)).fetchone()[0])
            row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (j,)).fetchone())
            why, _ = sa.job_ineligible_reason(db, row, sa.route(row), autopilot.cfg(profile), False, profile=profile)
            out[j] = str(result.get("reason") or ""), j in taken and not why
    return out


@pytest.mark.parametrize("place", ["Pune, India", "Remote", "Remote, Germany"])
def test_a_job_he_still_wants_is_promised_and_taken(owner, place):
    j = stopped_for_an_answer(place)
    said, taken = he_answers_and_the_next_run_starts(owner, j)[j]
    assert taken and PROMISE in said, (said, taken)


@pytest.mark.parametrize("place", ["Lyon, France", "Prague, Czech Republic", "Berlin, Germany (hybrid)"])
def test_a_job_outside_his_places_is_not_promised_and_says_why(owner, place):
    j = stopped_for_an_answer(place)
    said, taken = he_answers_and_the_next_run_starts(owner, j)[j]
    assert not taken, said
    assert PROMISE not in said, f"a promise nobody keeps: {said}"
    assert "location" in said.lower() or place.split(",")[0].lower() in said.lower(), f"the real reason is not told: {said}"


def test_a_job_of_an_employer_he_excluded_is_not_promised(owner):
    owner["autopilot"]["company_blocklist"] = ["Brindlewick"]
    j = stopped_for_an_answer("Pune, India", company="Brindlewick")
    said, taken = he_answers_and_the_next_run_starts(owner, j)[j]
    assert not taken and PROMISE not in said, (said, taken)


def test_only_the_job_he_still_wants_is_promised_when_both_are_answered(owner):
    here, there = stopped_for_an_answer("Pune, India"), stopped_for_an_answer("Lyon, France", company="Osterlune", n=2)
    out = he_answers_and_the_next_run_starts(owner, here, there)
    assert out[here][1] and PROMISE in out[here][0] and not out[there][1] and PROMISE not in out[there][0], out


def test_a_job_that_comes_back_into_his_places_is_promised_then(owner):
    j = stopped_for_an_answer("Lyon, France")
    he_answers_and_the_next_run_starts(owner, j)
    owner["search"]["locations"] = ["Pune", "Lyon"]
    said, taken = he_answers_and_the_next_run_starts(owner, j)[j]
    assert taken, f"he wants it now and it stays behind: {said}"
