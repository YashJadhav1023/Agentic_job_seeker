"""Break points on the first day and with settings the app accepts: every value is either refused with a clear message
when it is saved, or the search, the scoring, the forms and the mails go on. Invented people only."""
import copy
from pathlib import Path

import pytest
import yaml

import api
import autopilot
import career_apply
import composer
import core
import llm
import resume
from flow_world import _undo, prof, world  # noqa: F401

EXAMPLE = Path(__file__).resolve().parents[1] / "profile.example.yaml"


@pytest.fixture
def fresh(prof, monkeypatch):
    p = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    p["applicant"]["resume_path"] = prof["applicant"]["resume_path"]
    monkeypatch.setattr(composer, "resume_text", lambda path: "Docker Kubernetes AWS Terraform Linux")
    return p


def _job(title="DevOps Engineer"):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,description,status) VALUES('linkedin','https://jobs.example/1',?,"
                          "'Acme','Pune, India','Docker Kubernetes AWS.','new')", (title,)).lastrowid


def _accepted(p, section, name, value):
    p[section][name] = value
    try:
        api._validate_profile(p, p["applicant"]["resume_path"])
    except api.HTTPException as exc:
        assert exc.status_code == 422
        return False
    return True


PHASES = {
    "scoring": lambda p: autopilot.score_new(p, autopilot.cfg(p)),
    "forms": lambda p: career_apply.eligible(p, None, None, True),
    "email": lambda p: autopilot.email_phase(p, autopilot.cfg(p), True, None),
}


@pytest.mark.parametrize("phase", PHASES)
def test_the_settings_of_a_new_user_work(fresh, phase):
    _job()
    PHASES[phase](fresh)


@pytest.mark.parametrize("phase,section,name,value", [
    ("scoring", "search", "title_include", None), ("scoring", "search", "title_include", "c++ (senior"),
    ("scoring", "search", "title_exclude", None), ("scoring", "search", "locations", None),
    ("scoring", "autopilot", "min_score", None), ("scoring", "autopilot", "company_blocklist", None),
    ("forms", "autopilot", "career_apply_company_days", None), ("forms", "autopilot", "career_apply_retry_days", None),
    ("forms", "autopilot", "career_apply_max_attempts", None),
    ("email", "hr_outreach", "max_emails_per_day", None), ("email", "hr_outreach", "one_email_per_company_days", None),
    ("email", "hr_outreach", "min_confidence", "very high"), ("email", "autopilot", "max_emails_per_run", None),
])
def test_a_setting_is_refused_when_saved_or_the_phase_still_runs(fresh, phase, section, name, value):
    _job()
    if _accepted(fresh, section, name, value):
        PHASES[phase](fresh)


def test_an_empty_exclude_filter_excludes_nothing(fresh):
    jid = _job()
    if not _accepted(fresh, "search", "title_exclude", ""):
        return
    autopilot.score_new(fresh, autopilot.cfg(fresh))
    with core.db() as db:
        assert db.execute("SELECT reason FROM jobs WHERE id=?", (jid,)).fetchone()[0] != "title filter"


# ---------------------------------------------------------------- the first resume
def _ai(monkeypatch, reply):
    monkeypatch.setattr(llm, "available", lambda c: (reply is not None, "" if reply is not None else "no key"))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: copy.deepcopy(reply))


def _every_cut_point():
    """Phrases of two words whose space falls on each place around the 40 characters that are kept."""
    return ["n" * n + " care nurse" for n in range(36, 42)]


def test_title_words_the_ai_reads_from_a_resume_make_a_filter_that_works(fresh, monkeypatch):
    for phrase in ["nurse", *_every_cut_point()]:
        _ai(monkeypatch, {"job_titles": ["Nurse"], "title_keywords": [phrase]})
        resume.apply_suggestion(fresh, resume.suggest_profile(fresh), True)
        fresh["search"]["title_exclude"] = "(?!)"
        assert autopilot.title_ok(fresh, phrase), phrase


def test_the_exclusions_of_the_sample_do_not_stay_for_a_senior_person(fresh, monkeypatch):
    """The AI reads the resume of a manager and names nothing to exclude; the sample file excludes 'manager' and 'senior'."""
    _ai(monkeypatch, {"job_titles": ["Ward Manager"], "title_keywords": ["ward manager"], "exclude_title_words": []})
    resume.apply_suggestion(fresh, resume.suggest_profile(fresh), True)
    assert autopilot.title_ok(fresh, "Ward Manager")


@pytest.mark.parametrize("ai", [True, False], ids=["ai-works", "ai-down"])
def test_a_new_user_is_never_left_with_the_job_titles_of_the_example(fresh, monkeypatch, ai):
    """A nurse uploads her resume. Without the AI her searches must not stay on the DevOps titles of the sample file."""
    monkeypatch.setattr(composer, "resume_text", lambda path: "ANNA BERG\nRegistered Nurse\nWard care, medication, patient safety")
    _ai(monkeypatch, {"job_titles": ["Registered Nurse"], "title_keywords": ["nurse"], "exclude_title_words": ["director"]} if ai else None)
    sugg = resume.suggest_profile(fresh)
    changed = resume.apply_suggestion(fresh, sugg, True)
    told = sugg.get("error") or sugg.get("llm_error") or changed.get("warning")
    assert told or "DevOps Engineer" not in fresh["search"]["keywords"]


@pytest.mark.parametrize("title", ["DevOps Engineer", "Registered Nurse"])
def test_the_job_titles_chosen_in_the_app_decide_what_fits(fresh, title):
    """The app's field 'Target job titles' saves search.keywords and nothing else; it shows no other title setting."""
    assert _accepted(fresh, "search", "keywords", [title])
    jid = _job(title)
    autopilot.score_new(fresh, autopilot.cfg(fresh))
    with core.db() as db:
        assert db.execute("SELECT reason FROM jobs WHERE id=?", (jid,)).fetchone()[0] != "title filter"
