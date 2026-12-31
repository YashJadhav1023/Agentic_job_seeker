"""One decision path for career forms, ATS adapters, Naukri's drawer and the bots: the owner's exact saved answer, a fact of
the profile, an answer a line of the profile proves, else one question to the owner. What a form already shows is checked."""
import io
import re
import sys
import tokenize
from pathlib import Path
from types import SimpleNamespace

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import form_qa
import naukri_questions as nq

ROOT = Path(__file__).resolve().parents[1]
BOTS = ROOT / "tools" / "multi-platform-job-apply-bot"
YN = ("Yes", "No")
ME = {"name": "Asha Rao", "first": "Asha", "last": "Rao", "city": "Pune", "state": "Maharashtra", "country": "India", "nationality": "Indian",
      "postal_code": "411001", "phone": "+919800000000", "company": "Sample Systems", "past_employers": ["Example Labs"], "title": "DevOps Engineer",
      "notice_days": 30, "years": 5, "current_ctc": 1200000, "expected_ctc": 1800000, "min_ctc": 650000, "work_auth": "Yes",
      "sponsorship": "No", "relocate": "Yes", "shift_ok": True, "willing_to_travel_percent": 25, "skill_years": {"docker": 3}, "skills": "Docker, Python"}
PUNE = {"company": "Acme", "location": "Pune, India", "url": "https://example.test/jobs/1"}


def field(label, options=(), kind="", **more):
    return {"label": label, "kind": kind or ("select" if options else "text"), "required": True, "options": [{"text": o, "value": o} for o in options], **more}


def answered(label, options=(), facts=None, job=None, ask=None, **more):
    d = field(label, options, **more)
    act, value, _ = cad.decide(d, dict(ME if facts is None else facts), PUNE if job is None else job, ask)
    return d["options"][value]["text"] if act in ("select", "choose") else value if act == "fill" else None


# ---------------------------------------------------------------- the order
def test_the_owners_exact_answer_comes_before_a_fact_and_a_fact_before_any_model():
    never = lambda *a: pytest.fail("a known answer must not reach a model")  # noqa: E731
    saved = dict(ME, qa={form_qa.answer_key("What is your notice period?"): "45 days"})
    assert answered("What is your notice period?", facts=saved, ask=never) == "45 days"
    assert answered("What is your notice period?", ask=never) == "30 days"
    assert answered("What is your biggest strength at work?", ask=lambda *a: "Calm releases.") == "Calm releases."
    assert answered("What is your biggest strength at work?", ask=lambda *a: None) is None


def test_what_the_profile_keeps_up_to_date_is_not_replaced_by_an_old_copy():
    old = dict(ME, qa={form_qa.answer_key("Postal code"): "999999", form_qa.answer_key("Years of experience with Docker"): "1"})
    assert answered("Postal code", facts=old) == "411001" and answered("Eircode", facts=old) == "411001"
    assert answered("Years of experience with Docker", facts=old) == "3"


# ---------------------------------------------------------------- a value that is already there
@pytest.mark.parametrize("d, action, value", [
    (field("Current city", value="Pune"), "skip", None),
    (field("Current city", value="Mumbai"), "fill", "Pune"),
    (field("Phone number", value="+91 98000 00000"), "skip", None),
    (field("What is your notice period?", ("15 days", "30 days", "60 days"), value="60 days"), "select", 1),
    (field("Are you willing to relocate?", YN, kind="radio", value="No"), "choose", 0),
    (field("Employee badge colour", value="Blue"), "unresolved", None),
    (field("Employee badge colour", value="Blue", required=False), "fill", ""),
    (field("Employee badge colour", value="Blue", origin="owner"), "skip", None),
    (field("I would like a parking space", kind="checkbox", checked=True, required=False), "uncheck", None),
])
def test_a_prefilled_value_is_compared_never_trusted(d, action, value):
    assert cad.decide(d, dict(ME), PUNE)[:2] == (action, value)


def test_an_unknown_value_is_asked_once_and_shown_to_the_owner():
    asked = []
    d, F = field("Employee badge colour", value="Blue"), dict(ME, qa={})
    assert cad._ask_missing([d], F, PUNE, lambda q, o: asked.append(q) or "Green", {"left": 3}) == 1
    assert len(asked) == 1 and asked[0].startswith("Employee badge colour") and "Blue" in asked[0]
    assert cad.decide(d, F, PUNE)[:2] == ("fill", "Green")


# ---------------------------------------------------------------- places
@pytest.mark.parametrize("location, permission", [
    ("Pune, India", "Yes"), ("Pune, IN", "Yes"), ("Bangalore", "Yes"), ("Gary, IN", None), ("Dublin, CA", None), ("Remote", None), ("", None),
    ("London", "No"), ("Albuquerque, New Mexico", "No"), ("Austin, TX, United States", "No"),
])
def test_the_right_to_work_needs_a_certain_country(location, permission):
    rules = dict(ME, answer_rules={"sponsorship_needed_outside_authorized_countries": True})
    job = dict(PUNE, location=location)
    assert answered("Are you legally authorized to work in the country where this job is located?", YN, rules, job) == permission
    assert answered("Will you require sponsorship?", YN, rules, job) == {"Yes": "No", "No": "Yes", None: None}[permission]
    if permission == "No":  # without the owner's rule nobody says No for him
        assert answered("Will you require sponsorship?", YN, None, job) is None


def test_pay_needs_a_known_country_and_is_never_rounded_up():
    assert answered("Current CTC") == "1200000" and answered("Current CTC in lakhs") == "12"
    for job in ({}, {"location": "Gary, IN"}, {"location": "Austin, TX, United States"}):
        assert answered("Current CTC", job=dict(job, company="Acme")) is None
    assert answered("Lowest monthly pay") == "54166"


# ---------------------------------------------------------------- the same question in other words
@pytest.mark.parametrize("label, options, expected", [
    ("What percentage are you willing to travel?", (), "25"),
    ("Are you comfortable to shift your base to Bengaluru?", YN, "Yes"),
    ("Are you willing to relocate or shift to Nagpur?", YN, "Yes"),
    ("Can you work in UK shift timings?", YN, "Yes"),
    ("Can you work in US shift timings?", YN, None),  # that is a night shift in India, which the profile does not name
    ("Based out of Bangalore", (), "No"),
    ("Have you worked for Gamma Corp in the past?", YN, "No"),
    ("Have you worked for the Big Four?", YN, None),
    ("Have you worked at Acme in the past in a Full-time, Part-time, contractor or Intern capacity?", YN, "No"),
    ("Have you worked at Acme in the past as an intern?", YN, None),
    ("Notice period in your current contract", (), "30 days"),
    ("Start date", (), None),
    ("How did you hear about us?", ("Corporate Website", "Employee Referral", "Job Board"), None),
])
def test_other_wordings_of_known_facts(label, options, expected):
    assert answered(label, options) == expected


def test_a_job_board_is_the_job_board_choice_unless_a_social_network_is_offered_too():
    F = dict(ME, how_did_you_hear="LinkedIn")
    assert answered("How did you hear about us?", ("Corporate Website", "Employee Referral", "Job Board"), F) == "Job Board"
    assert answered("How did you hear about us?", ("Social Media", "Job Board"), F) is None
    assert answered("How did you hear about us?", ("LinkedIn", "Job Board"), F) == "LinkedIn"


def test_a_choice_needs_exactly_one_option_that_says_it():
    options = [{"text": "Bachelor's degree in Arts"}, {"text": "Bachelor's degree in Science"}]
    assert cad.match_option(options, "Bachelor's degree") is None
    assert cad.match_option([{"text": "Yes, I do"}, {"text": "No, I do not"}], "Yes") == 0


# ---------------------------------------------------------------- facts() carries the owner's decisions
def test_facts_carry_the_owners_rules_and_wishes():
    F = caf.facts({"applicant": {"name": "Asha Rao"}, "answer_rules": {"notice_takes_next_longer_option": True}, "screening": {"follow_company": "no", "driving_licence": "Yes"}})
    assert F["answer_rules"]["notice_takes_next_longer_option"] is True and F["follow_company"] is False and F["driving_licence"] == "Yes"
    assert caf.facts({})["replace_old_resume"] is None
    assert F["cover_note"].startswith("Hello, I am Asha Rao")


# ---------------------------------------------------------------- the same decision at every entry point
@pytest.fixture
def bots(monkeypatch):
    monkeypatch.syspath_prepend(str(BOTS))
    import hub_answers
    hub_answers._FORMS.clear()
    monkeypatch.setattr(hub_answers, "_form", lambda company, location, title: (dict(ME), {"company": company, "location": location, "title": title}, None))
    yield hub_answers
    hub_answers._FORMS.clear()


@pytest.mark.parametrize("label, options", [
    ("What is your notice period?", ()), ("Current CTC in lakhs", ()), ("Are you willing to relocate?", YN), ("Do you have 5+ years of COBOL?", YN),
    ("What does your current company do?", ()), ("Father's name", ()), ("Are you legally authorized to work in India?", YN), ("Years of experience with Docker", ()),
    ("Do you have any relatives at Acme?", YN), ("When did your notice period start?", ()),
])
def test_forms_drawer_and_bots_give_the_same_answer(bots, label, options):
    form = answered(label, options)
    got = nq._decide(nq._descriptor({"kind": "radio" if options else "text", "question": label, "options": list(options)}), dict(ME), PUNE, None)
    drawer = None if got is None else options[got[1]] if got[0] == "choose" else got[1]
    bot = bots.answer({"label": label, "kind": "radio" if options else "text", "options": list(options)}, "Acme", "Pune, India", "Engineer")
    assert (form or "") == (drawer or "") == bot


def test_the_bots_compare_what_the_form_shows(bots):
    ask = {"label": "Are you willing to relocate?", "kind": "radio", "options": list(YN)}
    assert bots.answer(dict(ask, value="Yes"), "Acme", "Pune, India") == "Yes"
    assert bots.answer(dict(ask, value="No"), "Acme", "Pune, India") == "Yes"
    assert bots.answer({"label": "Employee badge colour", "kind": "text", "value": "Blue"}, "Acme", "Pune, India") == ""
    assert bots.question({"label": "Are you willing to relocate? Are you willing to relocate?"}) == "Are you willing to relocate?"


def test_the_bots_own_config_goes_through_the_same_rules(bots):
    config = SimpleNamespace(PERSONAL={"country": "India", "city": "Pune"}, WORK_AUTH={"authorized_to_work": "Yes", "notice_period": "45"}, EDUCATION={},
                             EXPERIENCE={"total_years": "3", "expected_salary": "900000"}, SAVED_ANSWERS={"Preferred shift": "Night"}, SEARCH={"location": "India"})
    say = lambda label: bots.from_config(config, {"label": label, "kind": "text"})  # noqa: E731
    assert say("Expected salary") == "900000" and say("Preferred shift") == "Night"
    assert say("How many years of experience do you have with COBOL?") == "" and say("Is the preferred shift negotiable for you?") == ""
    assert say("Expected salary (USD)") == ""


def test_a_question_the_bot_could_not_settle_waits_in_the_app_with_the_shown_value_and_its_answer_is_found_again(bots):
    ask = {"label": "Employee badge colour", "kind": "text", "value": "Blue"}
    bots.ask_owner([ask], "Acme", "Pune, India", "Engineer")
    [row] = form_qa.pending()
    assert row["question"].startswith("Employee badge colour") and "Blue" in row["question"]
    form_qa.save_answer(row["id"], "Green")
    assert form_qa.saved({"qa": form_qa.answers(company="Acme", location="Pune, India")}, ask, {"company": "Acme"}) == "Green"


# ---------------------------------------------------------------- the source keeps to one path
def _code(path):
    """The file without comments and strings, so a sentence about the old way is no finding."""
    kept = []
    for t in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
        kept.append('""' if t.type == tokenize.STRING and not re.fullmatch(r"""[rbu]*["'](?:qa|maxlength)["']""", t.string) else "" if t.type == tokenize.COMMENT else t.string)
    return " ".join(kept)


CALLERS = [ROOT / "hub" / n for n in ("career_apply_decide.py", "career_apply_fields.py", "career_apply.py", "naukri_questions.py", "selected_apply.py")]
CALLERS += [*(ROOT / "hub" / "ats").glob("*.py"), *(BOTS / n for n in ("hub_answers.py", "linkedin_bot.py", "naukri_bot.py"))]


_RAW_READ = re.compile(r"""\bqa \. get \(|["']qa["'] \] \[|["']qa["'] \) or \{ \} \) (?:\. get|\[)""")
_CUT = re.compile(r"\[ : \w*(?:max_?length|limit)\w* \]", re.I)


def test_the_source_check_sees_what_it_looks_for(tmp_path):
    for n, line in enumerate(('x = (F.get("qa") or {}).get(k)', 'x = F["qa"][k]', "x = qa.get(k)", "x = text[:maxlength]")):
        (tmp_path / f"{n}.py").write_text(line + "\n", encoding="utf-8")
        code = _code(tmp_path / f"{n}.py")
        assert _RAW_READ.search(code) or _CUT.search(code), line


@pytest.mark.parametrize("path", CALLERS, ids=lambda p: p.name)
def test_nobody_reads_a_saved_answer_past_form_qa_or_cuts_an_answer(path):
    code = _code(path)
    assert not _RAW_READ.search(code) and not _CUT.search(code)
    for gone in ("nearest_numeric", "best_overlap", "containing_range"):
        assert not re.search(rf"\b{gone}\b", code)
