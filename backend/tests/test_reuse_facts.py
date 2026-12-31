"""What the owner said about himself at one employer holds at the next one, one form never asks the same thing twice, lengths of
time are written exactly, and "Required" goes only where it is a mark. Invented people and employers only."""
from __future__ import annotations

import copy

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import form_qa
import master_profile_facts
import profile_promote
import question_meaning as qm
import question_standing
import screening_answers
from test_reuse_wordings import ASHA, REMOTE, YN

HERE = {"title": "DevOps Engineer", "company": "Bluepeak", "location": "Pune, India", "url": "https://jobs.example.com/1"}
THERE = {**HERE, "company": "Orchid Retail", "url": "https://jobs.example.com/9"}


def told(question, reply, options=(), label="", job=HERE, before=THERE):
    """What the form of `job` gets after he answered `question` for another employer."""
    form_qa.remember(question, reply, before["company"], location=before["location"], job_url=before["url"], options=list(options) or None)
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": form_qa.answers(job["company"], location=job["location"])}
    act, value, _ = cad.decide({"kind": "radio" if options else "text", "label": label or question, "options": [{"text": o, "value": o} for o in options], "required": True}, F, dict(job))
    return options[value] if act == "choose" else value if act == "fill" else None


@pytest.mark.parametrize("question, reply, options", [
    ("Have you resigned from your present company?", "No", YN), ("Do you have experience managing Linux servers and monitoring them with tools like Nagios, Zabbix, or Datadog?", "Yes", YN),
    ("Do you have practical experience with any scripting language? If yes, which one? We ask this because of our tooling.", "Yes, Python", ()),
    ("If you have worked abroad on projects, please list the countries and months.", "None so far", ()),
    ("Briefly describe your own experience of running large scale applications or services", "I ran the on-call rota of a payments platform.", ()),
    ("Have you worked in an agile team?", "Yes", YN), ("Which programming languages do you use with confidence?", "Python and Go", ())])
def test_a_fact_about_him_is_not_asked_by_the_next_employer(question, reply, options):
    assert told(question, reply, options) == reply


@pytest.mark.parametrize("question, reply, options", [
    ("Why do you want to work for us?", "I like the product.", ()), ("Have you resigned from your position on our board?", "No", YN), ("Relevant skill related to this job?", "Terraform", ()),
    ("Do you agree to our privacy policy?", "Yes", YN), ("Do you have any relatives working for our company in the finance team?", "Yes", YN), ("Will you accept our offer?", "Yes", YN), ("Please specify", "Two", ()),
    ("If yes, please list the countries and months.", "Asia", ())])
def test_an_answer_about_one_employer_stays_there(question, reply, options):
    assert told(question, reply, options) is None


def test_the_city_he_lives_in_answers_a_list_of_cities_only_when_it_is_there():
    label = "Select the city where you live or are willing to relocate to"
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}}
    for options, expected in ((("Delhi", "Pune"), ("choose", 1)), (("Delhi", "Chennai"), ("unresolved", None))):
        assert cad.decide({"kind": "radio", "label": label, "options": [{"text": o, "value": o} for o in options], "required": True}, F, dict(HERE))[:2] == expected


# ---- one form, one question
def ask_until_settled(fields, replies):
    """The rounds of one form: fields[i] is how the page reads the box in round i. -> (questions shown, last decision)"""
    F, asked, replies, budget = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}, "answer_rules": {}}, [], list(replies), {"left": 12}

    def ask(question, options):
        asked.append(question)
        return replies.pop(0) if replies else ""
    for d in fields:
        cad._ask_missing([dict(d)], F, dict(REMOTE), ask, budget, all_descs=[dict(d)])
    return asked, cad.decide(dict(fields[-1]), F, dict(REMOTE))[:2]


BOX = {"kind": "text", "label": "Desired Salary:", "required": True, "need": "yes", "i": "1", "options": []}


@pytest.mark.parametrize("again", [{}, {"section": "Compensation"}, {"section": "Step 2", "unit": "$"}, {"label": "Desired Salary*"}, {"label": "Desired Salary: Required"}, {"value": "$85,000.00", "origin": "page"}])
def test_a_box_that_is_read_again_is_not_asked_again(again):
    first = {**BOX, **({"unit": "$"} if "unit" in again else {})}
    asked, last = ask_until_settled([first, {**BOX, **again}, {**BOX, **again}], ["85000", "90000"])
    assert len(asked) == 1 and last == ("fill", "85000")


def test_a_reply_the_box_cannot_take_is_asked_again_only_with_the_reason():
    asked, last = ask_until_settled([{**BOX, "type": "number"}] * 4, ["15 LPA", "1500000", "7"])
    assert last == ("fill", "1500000") and len(asked) == len(set(asked)) == 2 and "numbers only" in asked[0] and '"15 LPA"' in asked[1]


def test_the_same_label_under_two_references_is_two_questions():
    asked, _ = ask_until_settled([{**BOX, "label": "Name", "section": "Reference 1"}, {**BOX, "label": "Name", "section": "Reference 2"}], ["Mira Sen", "Tom Berg"])
    assert len(asked) == 2


# ---- lengths of time
@pytest.mark.parametrize("years, label, expected", [
    (4.4, "Total experience (in years)", "4.4"), (8 / 12, "Total experience (in years)", "0.67"), (8 / 12, "Total experience (in months)", "8"), (53 / 12, "Total experience (in months)", "53"), (4.42, "Total experience (in months)", "53"),
    (53 / 12, "Total experience (in years)", "4.42"), (4.5, "Total experience (in months)", "54"), (4.5, "Total experience (in years)", "4.5"), (10.5, "Total experience (in years)", "10.5"), (6, "Total experience (in months)", "72")])
def test_every_length_of_experience_is_written(years, label, expected):
    person = copy.deepcopy(ASHA)
    person["applicant"]["experience_years"] = years
    F = {**caf.facts(person), "qa": {}}
    assert cad.decide({"kind": "text", "label": label, "options": [], "required": True}, F, dict(HERE))[:2] == ("fill", expected)


def test_thirty_days_are_still_no_number_of_weeks():
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}}
    assert cad.decide({"kind": "text", "label": "Notice period (in weeks)", "options": [], "required": True}, F, dict(HERE))[0] == "unresolved"


# ---- labels
@pytest.mark.parametrize("label, bare", [
    ("EmailRequired", "Email"), ("Phone Required", "Phone"), ("Legal First NameRequired", "Legal First Name"), ("LinkedIn URLRequired", "LinkedIn URL"), ("ZIP Code Required *", "ZIP Code"), ("Street AddressBegin typing to search", "Street Address"),
    ("City Start typing your city", "City"), ("Are you over 18? Required", "Are you over 18?"), ("Email: This field is required", "Email"), ("Middle NameOptional", "Middle Name"), ("Desired Salary Required", "Desired Salary"), ("email required", "email")])
def test_a_glued_mark_is_removed(label, bare):
    assert qm.bare_label(label) == bare


@pytest.mark.parametrize("label", ["Required", "Is sponsorship required?", "Visa Required", "Notice required", "Relocation Required", "Accommodation required", "Skills Required", "Days required to join", "Number of days required", "What training is required", "Degree required",
                                   "When did you start typing?", "Required documents", "Optional", "Is travel required", "Salary required", "Do you know what is Required", "Select one option", "Work permit required"])
def test_a_label_where_the_word_means_something_is_untouched(label):
    assert qm.bare_label(label) == label


# ---- the settings
def test_every_new_setting_is_offered_undecided_checked_and_stored(tmp_path, monkeypatch):
    import core
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    core.PROFILE_PATH.write_text("applicant: {name: Asha Rao}\n", encoding="utf-8")
    names = master_profile_facts.answer_rule_names()
    assert set(qm.STANDING_RULES) <= set(names) and len(qm.STANDING_RULES) == 10
    for name in qm.STANDING_RULES:
        assert screening_answers.validate({"answer_rules": {name: "sometimes"}}) and all(screening_answers.validate({"answer_rules": {name: v}}) is None for v in (True, False, None))
    assert profile_promote.save_owner_decisions().keys().isdisjoint(qm.STANDING_RULES)  # nobody decides these for him
    assert profile_promote.save_answer_rules({"other_paid_work": False, "other_job_offers": True}).items() >= {("other_paid_work", False), ("other_job_offers", True)}
    assert "other_paid_work" not in profile_promote.save_answer_rules({"other_paid_work": None})
    assert {r for r in question_standing._MATTERS} | {"worked_at_company_before", qm.RULE_SALARY} == set(qm.STANDING_RULES)


# ---- consent: nothing is ticked that was not ticked before
@pytest.mark.parametrize("label, need, act", [
    ("I agree to the processing of my personal data", "yes", "check"), ("I agree to the processing of my personal data", "no", "skip"), ("I agree to the terms of service and to the privacy policy", "yes", "unresolved"),
    ("I agree to be contacted about other openings", "yes", "unresolved"), ("I consent to the collection of video and audio material of me", "yes", "unresolved"), ("I certify that I completed this application myself", "yes", "unresolved"),
    ("I am not bound by any non-compete agreement", "yes", "unresolved")])
def test_what_happens_to_a_consent_box(label, need, act):
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}}
    F["answer_rules"] = {**F["answer_rules"], "restrictive_agreement": False}
    assert cad.decide({"kind": "checkbox", "label": label, "options": [], "required": need == "yes", "need": need}, F, dict(HERE))[0] == act


# ---- what the AI and the Master Prompt get to see
def test_facts_told_to_one_employer_reach_the_ai_for_every_other_one():
    for question, reply, job in (("Do you have your own laptop?", "Yes", THERE), ("Why do you want to work for us?", "I like the product.", THERE), ("What is your expected salary?", "1700000", THERE),
                                 ("Which programming language do you prefer?", "Python", THERE), ("Which programming language do you prefer?", "Go", {**THERE, "company": "Fernhill Group"}), ("Are you willing to relocate?", "Yes", THERE)):
        form_qa.remember(question, reply, job["company"], location=job["location"], job_url=job["url"])
    for more in ({}, {"global_only": True}):
        seen = {x["question"]: x for x in form_qa.verified_additions(HERE["company"], HERE["location"], **more)}
        assert list(seen) == ["Do you have your own laptop?"] and seen["Do you have your own laptop?"]["scope_label"] == "global"
    assert "Why do you want to work for us?" in {x["question"] for x in form_qa.verified_additions(THERE["company"], THERE["location"])}


def test_consents_and_government_numbers_told_to_one_employer_reach_no_model():
    for question, reply in (("What is your PAN number?", "ABCDE1234F"), ("Do you consent to the processing of your personal data?", "Yes"), ("What is your marital status?", "Single"), ("Do you need visa sponsorship?", "No")):
        form_qa.remember(question, reply, THERE["company"], location=THERE["location"], job_url=THERE["url"])
    assert form_qa.verified_additions(HERE["company"], HERE["location"]) == []


def test_the_gate_of_the_master_prompt_decides_what_reaches_the_model(monkeypatch):
    """One gate, not two that disagree; pay, consent and personal matters stay closed whatever that gate says."""
    import master_profile_qa
    seen = []

    def ask(question, options, kind):
        seen.append(question)
        return "Yes"
    ask.master_prompt = True
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}}

    def send(label):
        cad.decide({"kind": "radio", "label": label, "options": [{"text": o, "value": o} for o in YN], "required": True}, F, dict(HERE), ask)
        return label in seen
    question = "Have you built release pipelines with GitHub Actions?"
    monkeypatch.setattr(master_profile_qa, "is_hard_gated", lambda *a, **k: "closed")
    assert not send(question)
    monkeypatch.setattr(master_profile_qa, "is_hard_gated", lambda *a, **k: "")
    assert send(question)
    assert not any(send(x) for x in ("What is your expected salary?", "What is your gender?", "Do you consent to the processing of your personal data?", "Do you have any other job offers?", "Do you hold a valid passport number?"))


def test_a_common_word_in_the_name_of_an_employer_does_not_bind_a_question_to_it():
    question = "Do you have experience managing Linux systems?"
    assert told(question, "Yes", YN, job={**HERE, "company": "Bluepeak Systems"}) == "Yes"
    assert form_qa.is_portable(question, "Acorn Systems") and not form_qa.is_portable("Do you use Acorn at home?", "Acorn Systems") and not form_qa.is_portable("Have you used Cloud before?", "Cloud Ltd")
