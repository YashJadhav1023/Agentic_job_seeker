"""Look-alikes of the questions that a standing answer settles. One word changes what is asked, so each must reach the owner,
and the answer he gave one employer beats his standing answer there. Invented people, employers and wordings only."""
from __future__ import annotations

import copy

import pytest

import career_apply_fields as caf
import form_qa
import career_apply_decide as cad
from test_reuse_wordings import ASHA, ASK, GAMMA, HAMBURG, JONAS, PUNE, REMOTE, YN, answered

# Every decision made, so that nothing below is asked only because a decision is missing.
DECIDED = {**copy.deepcopy(ASHA), "answer_rules": {**dict.fromkeys(ASHA["answer_rules"], True), "relatives_at_company": False, "worked_at_company_before": False, "other_paid_work": False, "restrictive_agreement": False}}
TRAPS = """Do you have relatives working in the same industry as Bluepeak Systems?
Do any of your friends or relatives work at Bluepeak Systems?
Have any of your relatives ever worked at Bluepeak Systems?
Do you have relatives working at Bluepeak Systems or Orchid Retail?
Do you manage relatives working at Bluepeak Systems?
Do you have no relatives working at Bluepeak Systems?
Do you live with relatives working at Bluepeak Systems?
Are you related to a customer of Bluepeak Systems?
Are any of your relatives applying to Bluepeak Systems?
Have you ever worked with Bluepeak Systems products?
Have you worked with Bluepeak Systems as a client?
Have you ever worked for a vendor of Bluepeak Systems?
Have you worked for Bluepeak Systems for more than one year?
Have you ever been dismissed by Bluepeak Systems?
Have you ever worked for any company in the group of Bluepeak Systems?
Have you worked for Bluepeak Systems and left on good terms?
Would you work for Bluepeak Systems again?
Has a member of your family ever been employed by Bluepeak Systems?
Are you able to work from our Pune office at night 3 days a week?
Are you able to work from our Pune office 3 days a week without transport?
Are you able to work from our Pune office from tomorrow?
Are you able to work from our Pune office 6 months a year?
Are you able to work from our Pune office on weekends?
Are you able to work from our Pune office and travel to Delhi every week?
Are you unable to work from our Pune office 3 days a week?
Are you able to work from our Lucknow office 2 days a week?
Are you able to work from our Pune or Lucknow office 2 days a week?
Are you able to work from our office in Hyderabad, Pakistan 2 days a week?
Do you have your own transport to our Pune office?
How many days a week can you work from our Pune office?
Do you prefer a hybrid work arrangement?
Are you able to work remotely instead of from our Pune office?
Are you available for an interview this week on a weekday?
Are you available for an interview on weekdays after 6 pm?
Are you available for an interview next Tuesday during business days?
Are you available for an interview at our Pune office on a weekday?
Are you not available for interviews on weekdays?
Are you available for a paid trial on working days?
Would you leave your other paid work before joining?
Do you plan to take up other paid work?
Have you ever been a director of a company that went bankrupt?
Do you have other work authorization?
Do you report to the board of directors?
Do you have any other business experience?
Are you willing to take on other paid work for our clients?
Do you want an offer from another company?
Would you decline other job offers?
Do you have any other job offers with a higher salary?
Do you hold any other offers that expire this week?
Have you ever accepted a fixed-term contract?
Are you open to a fixed-term contract at half pay?
Are you open to a fixed-term contract in Lucknow?
Is your current job a fixed-term contract?
Are you willing to work night shifts at weekends?
Are you unwilling to work night shifts?
Do you have experience working night shifts?
Are you willing to work night shifts without extra pay?
Are you bound by a non-compete that covers our products?
Would you sign a restrictive covenant?
Has a former employer ever sued you over a non-compete agreement?
Are you not bound by any non-compete agreement?
Do you accept that Bluepeak Systems uses non-compete agreements?
Have you read our restrictive covenants?
Do you meet the salary requirements for this role?
Do you meet the work experience and location requirements for this role?""".splitlines()


@pytest.mark.parametrize("label", TRAPS)
def test_a_look_alike_is_asked(label):
    assert answered(DECIDED, PUNE, label, YN) is ASK
    assert answered(DECIDED, PUNE, label, ()) is ASK


@pytest.mark.parametrize("person, place, label", [
    (DECIDED, "Hyderabad, Pakistan", "Are you able to work from the office 3 days a week?"), (DECIDED, "Hyderabad, Pakistan", "Are you able to work from our Hyderabad office 3 days a week?"),
    (DECIDED, "Pune / Lucknow", "Are you able to work from the office 3 days a week?"), (DECIDED, "India", "Are you able to work from the office 3 days a week?")])
def test_an_office_in_an_uncertain_place_is_asked(person, place, label):
    assert answered(person, {**PUNE, "location": place}, label, YN) is ASK


RULE_QUESTIONS = {
    "relatives_at_company": "Do you have any relatives working at Bluepeak Systems?", "office_days_in_my_cities": "Can you work from our Pune office 3 days a week?",
    "interview_on_working_days": "Are you available for interviews on weekdays?", "other_paid_work": "Do you have any other paid work?", "other_job_offers": "Do you have any other job offers?",
    "fixed_term_contract": "Are you open to a fixed-term contract?", "night_or_overseas_shift": "Are you willing to work night shifts?", "restrictive_agreement": "Are you bound by any non-compete agreement?"}


@pytest.mark.parametrize("rule", RULE_QUESTIONS)
def test_yes_no_and_undecided(rule):
    for value, said in ((True, "Yes"), (False, "No"), (None, ASK), ("perhaps", ASK)):
        assert answered({**DECIDED, "answer_rules": {rule: value}}, PUNE, RULE_QUESTIONS[rule], YN) == said, value
    assert answered({k: v for k, v in DECIDED.items() if k != "answer_rules"}, PUNE, RULE_QUESTIONS[rule], YN) is ASK


def test_worked_there_needs_a_work_history_and_no_similar_name():
    label = "Have you previously worked for Bluepeak Systems (including as a contractor or intern)?"
    assert answered(DECIDED, PUNE, label, YN) == "No"
    assert answered({**DECIDED, "experience": {}}, PUNE, label, YN) is ASK
    assert answered({**DECIDED, "experience": {"current_company": "Bluepeak Networks"}}, PUNE, label, YN) is ASK
    assert answered({**DECIDED, "answer_rules": {}}, PUNE, label, YN) is ASK
    was_there = {**DECIDED, "experience": {"current_company": "Beta Corp", "history": [{"company": "Bluepeak Systems Pvt Ltd"}]}}
    assert answered(was_there, PUNE, label, YN) == "Yes"
    assert answered(was_there, PUNE, "Have you ever worked for Bluepeak Systems as an intern?", YN) is ASK


def test_a_details_box_is_not_answered_with_a_bare_yes():
    label = "Do you have any other job offers? If yes, please give details"
    assert answered(DECIDED, PUNE, label, ()) is ASK and answered(DECIDED, PUNE, label, YN) == "Yes"


SAVED = [("Do any of your relatives work for our company?", "Yes", "Do you have any relatives working at Bluepeak Systems?"),
         ("Do you currently have other paid work?", "Yes", "Do you have any other paid work?"), ("Do you have any pending job offers?", "No", "Do you have any other job offers?")]


@pytest.mark.parametrize("asked, reply, label", SAVED)
def test_an_answer_for_one_employer_beats_the_standing_answer_there(asked, reply, label):
    standing = answered(DECIDED, PUNE, label, YN)
    form_qa.remember(asked, reply, PUNE["company"], location=PUNE["location"], options=list(YN))

    def said(job):
        F = {**caf.facts(copy.deepcopy(DECIDED)), "qa": form_qa.answers(job["company"], location=job["location"])}
        d = {"kind": "radio", "label": label.replace("Bluepeak Systems", job["company"]), "options": [{"text": o, "value": o} for o in YN], "required": True, "need": "yes"}
        return YN[cad.decide(d, F, dict(job))[1]]
    assert said(PUNE) == reply != standing and said({**PUNE, "company": "Orchid Retail"}) == standing


@pytest.mark.parametrize("field", [{"type": "number"}, {"maxlength": 10}, {"unit": "$"}, {"kind": "select", "options": [{"text": "1500000"}, {"text": "1800000"}]}, {"hint": "in USD"}, {"hint": "per hour"}])
def test_no_bare_or_cut_amount_reaches_an_employer_abroad(field):
    F = {**caf.facts(copy.deepcopy(ASHA)), "qa": {}}
    d = {"kind": "text", "label": "Desired Salary:", "options": [], "required": True, "need": "yes"}
    assert cad.decide(d, F, dict(REMOTE))[:2] == ("fill", "1800000 INR per year")
    assert cad.decide({**d, **field}, F, dict(REMOTE))[0] == "unresolved"
    F["answer_rules"] = {**F["answer_rules"], "salary_without_currency": False}
    assert cad.decide(d, F, dict(REMOTE))[0] == "unresolved"


def test_the_other_person_and_his_rules():
    assert answered(JONAS, HAMBURG, "Are you open to a fixed-term contract?", YN) == "Yes" and answered(JONAS, HAMBURG, "Do you have any relatives working at Elbe Hospital?", YN) is ASK


@pytest.mark.parametrize("asked, reply, label", [("Are you available for a 3 month contract?", "No", "Are you available for a 3 year contract?"), ("Are you willing to work in our office 3 days a week?", "No", "Are you willing to work in our office at least 3 days a week?"),
                                                 ("Can you work in our office two days a week?", "No", "Can you work in our office four days a week?"),
                                                 ("Do you do any freelance work outside your main job?", "Yes", "Are you a director of another company?")])
def test_a_nearly_same_question_he_answered_against_the_rule_is_asked(asked, reply, label):
    person = {**DECIDED, "answer_rules": {**DECIDED["answer_rules"], "fixed_term_contract": True}}
    standing = answered(person, PUNE, label, YN)
    assert standing not in (ASK, reply)
    for told, expected in ((reply, "unresolved"), (standing, "choose")):
        form_qa.remember(asked, told, PUNE["company"], location=PUNE["location"], options=list(YN))
        F = {**caf.facts(copy.deepcopy(person)), "qa": form_qa.answers(PUNE["company"], location=PUNE["location"])}
        assert cad.decide({"kind": "radio", "label": label, "options": [{"text": o, "value": o} for o in YN], "required": True, "need": "yes"}, F, dict(PUNE))[0] == expected


@pytest.mark.parametrize("label, expected", [("Are you currently an employee of Gamma Works?", "No"), ("Have you ever been a contractor of Gamma Works?", ASK), ("Have you ever been an intern at Gamma Works?", ASK), ("Have you ever been employed by Gamma Works?", "Yes"),
                                             ("Were you previously employed by Gamma Works?", "Yes")])
def test_where_he_works_now_and_as_what_are_other_questions_than_where_he_ever_worked(label, expected):
    assert answered(DECIDED, GAMMA, label, YN) == expected
