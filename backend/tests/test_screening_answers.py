import pytest

import form_qa
from career_apply_fields import facts
from career_apply_decide import decide, _ask_missing
from api import _validate_profile
from fastapi import HTTPException


PROFILE = {
    "applicant": {"experience_years": 4, "willing_to_relocate": False, "location": {"city": "Example City"}},
    "compensation": {"notice_period_days": 30},
    "experience": {"current_company": "Example Co", "current_title": "Engineer"},
    "search": {"locations": ["Example Town"]},
    "limits": {}, "hr_outreach": {}, "safety": {},
    "screening": {"skill_years": {"Kubernetes": 3, "JS": 0, "SQL": 2.5}, "can_join_immediately": False,
                  "notice_negotiable": True, "earliest_start_date": "2027-02-01", "work_mode": "hybrid",
                  "willing_to_travel_percent": 25, "shift_ok": True, "night_shift_ok": False,
                  "nationality": "Example nationality", "is_18_or_older": True,
                  "previously_employed_here": False, "how_did_you_hear": "Referral",
                  "languages": ["English", "French"], "reason_for_change": "Career growth",
                  "has_valid_passport": False},
}


def field(question, options=(), kind=None):
    return {"label": question, "kind": kind or ("radio" if options else "text"), "required": True,
            "options": [{"text": x, "value": x} for x in options]}


@pytest.mark.parametrize("question,options,expected", [
    ("Total experience in years", (), ("fill", "4")),
    ("Notice period (days)", (), ("fill", "30")),
    ("Current company", (), ("fill", "Example Co")),
    ("Current title", (), ("fill", "Engineer")),
    ("Current location", (), ("fill", "Example City")),
    ("Preferred locations", (), ("fill", "Example Town")),
    ("Can you join immediately?", ("Yes", "No"), ("choose", 1)),
    ("Is your notice period negotiable?", ("Yes", "No"), ("choose", 0)),
    ("Earliest start date", (), ("fill", "2027-02-01")),
    ("Preferred work mode", ("Remote", "Hybrid", "Onsite"), ("choose", 1)),
    ("Are you willing to relocate?", ("Yes", "No"), ("choose", 1)),
    ("What percentage are you willing to travel?", (), ("fill", "25")),
    ("Are you willing to work shifts?", ("Yes", "No"), ("choose", 0)),
    ("Are you willing to work night shifts?", ("Yes", "No"), ("choose", 1)),
    ("Please indicate your nationality", (), ("fill", "Example nationality")),
    ("Are you 18 years or older?", ("Yes", "No"), ("choose", 0)),
    ("Have you previously worked for us?", ("Yes", "No"), ("choose", 1)),
    ("How did you hear about us?", ("LinkedIn", "Referral"), ("choose", 1)),
    ("Languages spoken", (), ("fill", "English, French")),
    ("Reason for change", (), ("fill", "Career growth")),
    ("Do you have a valid passport?", ("Yes", "No"), ("choose", 1)),
    ("How many years of work experience do you have with k8s?", ("0-1", "2-4", "5+"), ("choose", 1)),
    ("Years of experience with JavaScript", (), ("fill", "0")),
    ("Years of experience with SQL", (), ("fill", "2.5")),
])
def test_screening_questions(question, options, expected):
    assert decide(field(question, options), facts(PROFILE), {"company": "Other"})[:2] == expected


def test_missing_skill_asks_once_and_reuses_across_companies():
    q = field("How many years of work experience do you have with ITIL?")
    f = facts(PROFILE)
    llm = lambda *a: None  # resume does not establish ITIL experience
    assert decide(q, f, {}, ask=llm)[0] == "unresolved"
    asked = []
    assert _ask_missing([q, q], f, {"company": "A"}, lambda *a: asked.append(a) or "2", {"left": 3}) == 1
    assert len(asked) == 1
    assert form_qa.answers()
    fresh = dict(facts(PROFILE), qa=form_qa.answers("B"))
    assert decide(field("Years of experience with ITIL", ("0-1", "2-4", "5+")), fresh, {"company": "B"})[:2] == ("choose", 1)


def test_skill_priority_and_grounded_fallback():
    def no_model(*args):
        pytest.fail("known skill must not ask the model")
    f = facts(PROFILE)
    form_qa.remember("Years of experience with SQL", "1", "A")
    form_qa.remember("Years of experience with ITIL", "2", "A")
    f["qa"] = form_qa.answers("B")
    assert decide(field("Years of experience with SQL"), f, {}, ask=no_model)[:2] == ("fill", "2.5")
    assert decide(field("Years of experience with ITIL"), f, {}, ask=no_model)[:2] == ("fill", "2")
    assert decide(field("Years of experience with Python"), f, {}, ask=lambda *a: "1")[0] == "unresolved"  # changed on purpose (contract 4.6): no model number without proof
    assert decide(field("Years of experience with Python"), f, {}, ask=lambda *a: None)[0] == "unresolved"
    assert decide(field("Years of experience with Python"), f, {}, ask=lambda *a: "99")[0] == "unresolved"


def test_screening_checkbox_and_eeo():
    f = facts(PROFILE)
    assert decide(field("I have a valid passport", kind="checkbox"), f, {})[0] == "uncheck"
    for q in ("Race", "Gender", "Disability", "Veteran status"):
        assert decide(field(q, ("Yes", "Prefer not to say")), f, {})[:2] == ("choose", 1)


def test_question_helper():
    from career_apply_decide import decide_question
    assert decide_question("Do you have a valid passport?", ["Yes", "No"], facts(PROFILE)) == "No"


@pytest.mark.parametrize("patch", [
    {"skill_years": {"SQL": 51}}, {"skill_years": {"SQL": -1}}, {"skill_years": {"SQL": True}},
    {"willing_to_travel_percent": 101}, {"work_mode": "somewhere"}, {"night_shift_ok": "maybe"},
    {"earliest_start_date": "tomorrow"}, {"skill_years": {"k8s": 1, "Kubernetes": 2}},
])
def test_screening_validation(patch):
    with pytest.raises(HTTPException):
        _validate_profile(dict(PROFILE, screening=patch))


@pytest.mark.parametrize("question", [
    "Are you willing to shift to Hyderabad?",
    "Are you comfortable to shift your base to Bengaluru?",
    "Are you willing to relocate or shift to Pune?",
])
def test_shift_to_a_city_is_a_relocation_question(question):
    # PROFILE says willing_to_relocate False and shift_ok True: answering from shift_ok would send a false Yes.
    assert decide(field(question, ("Yes", "No")), facts(PROFILE), {"company": "Other"})[:2] == ("choose", 1)


@pytest.mark.parametrize("question", ["Are you okay with rotational shifts?", "Can you work in UK shift timings?"])
def test_shift_work_questions_still_use_shift_ok(question):
    assert decide(field(question, ("Yes", "No")), facts(PROFILE), {"company": "Other"})[:2] == ("choose", 0)


def test_empty_screening_section_is_allowed():
    import screening_answers
    assert screening_answers.validate(dict(PROFILE, screening=None)) is None


def test_empty_skill_years_is_allowed():
    import screening_answers
    assert screening_answers.validate(dict(PROFILE, screening={"skill_years": None})) is None


def test_relocate_and_shifts_in_one_question_is_never_answered_from_one_fact():
    # PROFILE: shift_ok True, willing_to_relocate False. Neither fact alone answers both asks.
    q = "Are you willing to relocate to Pune and work in rotational shifts?"
    assert decide(field(q, ("Yes", "No")), facts(PROFILE), {"company": "Acme"}, ask=lambda *a: "Yes")[0] == "unresolved"
    form_qa.remember(q, "No", "Acme", location="Pune, India")
    f = dict(facts(PROFILE), qa=form_qa.answers("Acme", location="Pune, India"))
    assert decide(field(q, ("Yes", "No")), f, {"company": "Acme", "location": "Pune, India"})[:2] == ("choose", 1)  # the user's own answer
