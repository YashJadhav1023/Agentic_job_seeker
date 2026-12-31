"""Wrong answers the attackers of 31 December got past the rules, and look-alikes on both sides of each rule.

Synthetic people only. Every rule is about the parts of a place, a unit, a date or a title, never about one employer."""
from __future__ import annotations

import copy
from datetime import date, timedelta

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import core
import form_qa
import naukri_questions
import question_meaning as qm

YN = ("Yes", "No")
RULES = dict.fromkeys(qm.ANSWER_RULES, True)
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha.rao@example.com", "phone": "+919876543210", "experience_years": "4",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}, "work_authorization": {"India": "Yes"}, "willing_to_relocate": "Yes"},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"notice_period_days": 45}, "screening": {"nationality": "Indian", "skill_years": {"AWS": 4}}, "search": {"skills": ["AWS"]}, "answer_rules": RULES,
}
JOB = {"title": "DevOps Engineer", "company": "Orion Systems", "location": "Pune, India", "url": "https://jobs.example.com/1"}


@pytest.fixture(autouse=True)
def own_database(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")


def person(**parts):
    out = copy.deepcopy(PROFILE)
    for name, value in parts.items():
        out[name] = {**out.get(name, {}), **value}
    return out


def answer(label, options=(), profile=None, job=JOB, path="career", **field):
    F = {**caf.facts(profile or PROFILE), "qa": {}}
    opts = [{"text": o, "value": o} for o in options]
    d = {"kind": "radio" if opts else "text", "label": label, "options": opts, "required": True, **field}
    if path == "naukri":
        said = naukri_questions._decide(d, F, job, None)
        if said is None:
            return None
        act, value = said[0], said[1]
    else:
        act, value, _ = cad.decide(d, F, job)
    return opts[value]["text"] if act in ("choose", "select") and isinstance(value, int) else value if act != "unresolved" else None


# ------------------------------------------------------------------------------------------------ (1) places
MIXED = ["United States, India", "India, United States", "US, India", "India, US", "Berlin, Germany, Pune, India", "Pune, India, Berlin, Germany", "Remote, India, US", "India & Germany", "Pune, India & London, UK",
         "Bengaluru, Singapore", "Mumbai, Singapore, Hong Kong", "Pune + Berlin, Germany", "Pune\nBerlin, Germany", "India, Berlin", "Austin, TX, Pune, India", "Pune, India, Austin, TX", "Pune, India, Texas", "Pune, IN, Berlin, Germany",
         "Pune, IN, Austin, US", "Pune, IN, USA", "Austin, TX, India", "Boise, ID, Pune, India", "Remote (India), Remote (Germany)", "Pune - Berlin", "Europe, India", "India, EMEA", "Worldwide, India", "Worldwide", "Pune, Berlin",
         "Pune, India; Berlin, Germany", "India / Germany", "India or Germany", "India | Germany", "New York, United States, London, United Kingdom, Bangalore, India", "Germany, IN, France", "Pune, Gotham City", "US, IN", "Gary, IN"]
HOME = ["Pune, India", "India", "Pune, Maharashtra, India", "Maharashtra, India", "Pune, MH, India", "Chennai, TN", "TN, India", "Pune, IN", "Bengaluru, KA, IN", "Pune, Mumbai, Bangalore, India", "Pune / Bangalore", "India, Hinjewadi", "Hinjewadi, Pune, India",
        "APAC, India", "Remote - India", "Remote (India)", "Delhi, India / Remote", "Pune & Mumbai", "Pune\nMumbai"]
ABROAD = ["Berlin, Germany", "Albuquerque, New Mexico, United States", "Austin, TX, United States", "Hyderabad, Pakistan", "Gary, IN, United States", "Lebanon, NH, USA", "Peru, IN, USA", "Dublin, CA, USA", "Milan, MI, Italy", "Perth, WA, Australia",
          "Berlin, Germany, Paris, France", "Germany & France", "Singapore, Singapore", "Toronto, ON", "New York, NY, USA", "London, England, United Kingdom", "Europe, Germany", "Berlin, DE"]


@pytest.mark.parametrize("path", ["career", "naukri"])
@pytest.mark.parametrize("place, sponsor, allowed", [(p, None, None) for p in MIXED] + [(p, "No", "Yes") for p in HOME] + [(p, "Yes", "No") for p in ABROAD])
def test_only_a_posting_on_one_side_is_answered(place, sponsor, allowed, path):
    job = dict(JOB, location=place)
    assert answer("Will you now or in the future require visa sponsorship?", YN, job=job, path=path) == sponsor
    assert answer("Are you legally authorized to work in the country where this job is located?", YN, job=job, path=path) == allowed


def test_the_side_depends_on_the_owner_not_on_india():
    german = person(applicant={"location": {"city": "Berlin", "state": "", "country": "Germany"}, "work_authorization": {"Germany": "Yes"}}, screening={"nationality": "German"})
    for place, sponsor in (("Germany", "No"), ("Pune, India", "Yes"), ("India, Germany", None), ("Berlin, Germany, Pune, India", None), ("India, United States", "Yes"), ("London, Berlin, New York", None), ("London, United States", "Yes")):
        assert answer("Will you require visa sponsorship?", YN, german, dict(JOB, location=place)) == sponsor, place


# ------------------------------------------------------------------------------------------------ (2) units
MONTHS = ["How many months of work experience do you have in total?", "How many months of experience do you have overall?", "Total work experience (months)", "Total exp in mnths"]
YEARS = ["How many years of work experience do you have in total?", "Total experience in years", "Total experience (years)"]
NO_YEARS = person(applicant={"experience_years": ""})


@pytest.mark.parametrize("path", ["career", "naukri"])
@pytest.mark.parametrize("company", ["Orion Systems", "Vega Labs"])
@pytest.mark.parametrize("saved, value, asked, right", [(s, "5", a, {"60"}) for s in YEARS for a in MONTHS] + [(s, "60", a, {"5"}) for s in MONTHS for a in YEARS]
                         + [("Total experience", "5", a, set()) for a in MONTHS] + [(s, "60", "Total experience", set()) for s in MONTHS] + [(MONTHS[2], "55", YEARS[1], set())])
def test_years_never_stand_in_a_months_box(saved, value, asked, right, company, path):
    form_qa.remember(saved, value, "Orion Systems", location="Pune, India")
    assert answer(asked, profile=NO_YEARS, job=dict(JOB, company=company), path=path) in {None, *right}


def test_the_same_unit_is_still_reused_and_a_stored_fact_converted():
    form_qa.remember(YEARS[0], "5", "Orion Systems", location="Pune, India")
    assert answer(YEARS[1], profile=NO_YEARS) == "5"
    assert answer(MONTHS[0]) == "48" and answer(YEARS[0]) == "4"
    assert cad._in_asked_unit("5", YEARS[1], qm.understand({"label": MONTHS[0]}), JOB) == "60"
    assert cad._in_asked_unit("5 years", YEARS[1], qm.understand({"label": MONTHS[0]}), JOB) == "5 years"  # says its unit itself
    assert cad._in_asked_unit("5", "How many years of experience do you have with AWS?", qm.understand({"label": MONTHS[0]}), JOB) is None


# ------------------------------------------------------------------------------------------------ (3) the first free day
def serving(days, **more):
    return person(compensation={"serving_notice": True, "last_working_day": (date.today() + timedelta(days=days)).isoformat()}, screening=more)


def test_he_starts_on_the_day_after_his_last_working_day():
    for days in (1, 9, 20, 40):
        free = date.today() + timedelta(days=days + 1)
        for label in ("Earliest start date", "Available from", "Frühestmöglicher Eintrittstermin"):
            assert answer(label, profile=serving(days)) in ((None, free.isoformat()) if label != "Earliest start date" else (free.isoformat(),)), label
        assert answer("Earliest start date (MM/YYYY)", profile=serving(days)) == free.strftime("%m/%Y")
        assert answer("Earliest start date (DD/MM/YYYY)", profile=serving(days)) == free.strftime("%d/%m/%Y")
        assert cad._notice_start(caf.facts(serving(days))) == free.isoformat()


def test_the_month_turns_with_the_day(monkeypatch):
    class Today(date):
        @classmethod
        def today(cls):
            return cls(2027, 1, 11)
    monkeypatch.setattr(qm, "date", Today)
    F = {"serving_notice": True, "last_working_day": "2027-01-31"}
    said = [qm.render(d, a, qm.fact_for(a, F, JOB)) for d in ({"label": "Earliest start date (MM/YYYY)"}, {"label": "Earliest start date"}) for a in [qm.understand(d, JOB)]]
    assert said == ["02/2027", "2027-02-01"]


def test_limits_count_to_the_first_free_day_and_not_serving_is_unchanged():
    assert answer("Can you join within 15 days?", YN, serving(14)) == "Yes" and answer("Can you join within 15 days?", YN, serving(15)) == "No"
    assert answer("Can you join immediately?", YN, serving(0)) == "No"
    early = (date.today() + timedelta(days=5)).isoformat()
    assert answer("Earliest start date", profile=serving(9, earliest_start_date=early)) == (date.today() + timedelta(days=10)).isoformat()  # not while he still works there
    assert answer("Earliest start date") == (date.today() + timedelta(days=45)).isoformat()
    assert answer("What is your last working day?", profile=serving(9)) == (date.today() + timedelta(days=9)).isoformat()


# ------------------------------------------------------------------------------------------------ (4) the next longer notice
@pytest.mark.parametrize("path", ["career", "naukri"])
@pytest.mark.parametrize("days, options, right", [
    (75, ("15 Days or less", "1 Month", "2 Months", "3 Months", "More than 3 Months"), "3 Months"), (30, ("15 days", "60 days", "60+ days"), "60 days"), (30, ("15 days", "2 months", "More than 2 months"), "2 months"),
    (30, ("15 days", "sixty days", "90 days"), "sixty days"), (45, ("Fifteen days", "Thirty days", "Sixty days", "Ninety days"), "Sixty days"), (45, ("one month", "two months", "three months"), "two months"),
    (30, ("Fifteen days", "Forty-five days", "Sixty days"), "Forty-five days"),
    (120, ("15 Days or less", "1 Month", "2 Months", "3 Months", "More than 3 Months"), "More than 3 Months"), (90, ("1 Month", "2 Months", "3 Months", "More than 3 Months"), "3 Months"),
    (45, ("30 days", "60 days", "Other"), "60 days"),
    (30, ("15 days", "a couple of months", "90 days"), None), (30, ("15 days", "a fortnight and a half", "90 days"), None), (100, ("30 days", "60 days", "90 days"), None)])
def test_the_next_longer_notice(days, options, right, path):
    assert answer("What is your notice period?", options, person(compensation={"notice_period_days": days}), path=path) == right


def test_without_the_rule_a_longer_notice_is_asked():
    mine = person(compensation={"notice_period_days": 75})
    mine["answer_rules"] = {}
    assert answer("What is your notice period?", ("1 Month", "2 Months", "3 Months", "More than 3 Months"), mine) is None


# ------------------------------------------------------------------------------------------------ (5) the role in a title, and a box for one skill
@pytest.mark.parametrize("title, his", [(t, True) for t in (
    "DevOps Engineer", "Senior DevOps Engineer II (Remote) - AWS", "DevOps Engineer - AWS (Remote)", "DevOps Engineer, Pune", "DevOps Engineer (3-5 years)", "DevOps Engineer - Req 1234", "DevOps Engineer [Contract]", "DevOps Engineer (AWS/Azure)",
    "DevOps Engineer - Pune, India", "DevOps Engineer - Night Shift", "DevOps Engineer (m/f/d)")] + [(t, False) for t in (
        "DevOps Engineer - Java Developer", "DevOps Engineer | Data Engineer", "DevOps Engineer (Sales)", "DevOps Engineer – Team Lead", "DevOps Engineer (Support)", "DevOps Engineer: Data Engineer", "DevOps Engineer, Java Developer",
        "Java Developer / DevOps Engineer", "Java Developer (DevOps Engineer)", "DevOps Manager", "DevOps Engineer - Unknown Thing", "")])
def test_a_second_role_in_the_title_is_not_simply_his_role(title, his):
    assert answer("How many years of relevant experience do you have?", job=dict(JOB, title=title)) == ("4" if his else None)


@pytest.mark.parametrize("label, one", [("Skill 1", True), ("Skill #2", True), ("Skill", True), ("Primary skill", True), ("Key skill 3", True), ("Tool 1", True), ("Skill name", True), ("Skills", False), ("Key skills", False), ("What are your key technical skills?", False)])
def test_a_box_for_one_skill_gets_no_sentence(label, one, monkeypatch):
    import llm
    calls = []
    monkeypatch.setattr(llm, "cfg", lambda: {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"})
    monkeypatch.setattr(llm, "available", lambda *a: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: calls.append(1) or {"ids": [0]})
    ask = cad.make_asker({**caf.facts(PROFILE), "master_prompt": ""}, JOB)
    said = ask(label, [], "text")
    assert (said is None and not calls) if one else bool(calls)


# ------------------------------------------------------------------------------------------------ questions that need not be asked
@pytest.mark.parametrize("label, right", [
    ("Can you join us within 45 days of the offer?", "Yes"), ("Can you join within 30 days of receiving the offer letter?", "No"), ("Are you an Indian citizen?", "Yes"),
    ("Do you have more than 3 years of AWS experience?", "Yes"), ("Do you have more than 5 years of AWS experience?", "No"),
    # look-alikes
    ("Can you join us within 45 days of your resignation?", None), ("Can you join us within 45 days of the interview?", None), ("Can your colleague join us within 45 days of the offer?", None),
    ("Are you a German citizen?", None), ("Are you a US citizen?", None), ("Is your spouse an Indian citizen?", None), ("Are you an Indian citizen living abroad?", None), ("Are you a senior citizen?", None),
    ("Do you have more than 3 years of sales experience?", None), ("Do you have more than 3 years of AWS sales experience?", None), ("Do you have more than 3 years of relevant AWS team lead experience?", None), ("Does your team have more than 3 years of AWS experience?", None)])
def test_a_known_answer_is_given_and_its_look_alike_asked(label, right):
    assert answer(label, YN) == right
