"""Change one word of a question that is answered today: the answer must change with it, or the owner is asked.

The forms are every label the phone fills at once (QUICK_LABELS) and every question of tests/test_master_coverage.py that a
stored fact answers. The changes are rules, not a list of known bad questions, so a new sentence form is attacked from the
day it is accepted."""
import re

import pytest

import question_meaning as qm
from career_apply_fields import facts
from test_confusing_questions import field, stored_answer
from test_master_coverage import FACTS, LATER, YN, _profile

JOB = {"company": "Fabrikam", "location": "Pune, India", "title": "Platform Engineer", "source": "linkedin"}
F = facts({**_profile(), "screening": {**_profile()["screening"], "nationality": "Indian"}})


def answer(question, options=(), **d):
    return stored_answer({**field({"question": question, "options": list(options)}), **d}, F, JOB)


FORMS = [(label, ()) for labels in qm.QUICK_LABELS.values() for label in labels] + [(q, tuple(o)) for q, o, _ in FACTS + LATER]
FORMS = [(q, o) for q, o in dict.fromkeys(FORMS) if answer(q, o) is not None]
YES_NO = [(q, o) for q, o in FORMS if qm.understand(field({"question": q, "options": list(o)}), JOB).wants == "yesno"]
VALUES = [f for f in FORMS if f not in YES_NO]
OPPOSITE = {"Yes": "No", "No": "Yes"}


def test_there_are_enough_forms_to_attack():
    assert len(FORMS) > 200 and len(YES_NO) > 25


def _insertions(question, word):
    words = question.split()
    return [" ".join(words[:i] + [word] + words[i:]) for i in range(len(words) + 1)]


def _wrong(questions):
    return [f"{changed!r} -> {got!r}" for changed, options in questions if (got := answer(changed, options)) is not None]


@pytest.mark.parametrize("word", ["zorblat", "Zorblat", "spouse", "previous", "client", "unless", "outside", "except", "until", "since", "before", "after", "than", "per",
                                  "if", "other", "both", "maximum", "monthly bonus", "Canada"])
def test_a_word_that_changes_the_meaning_is_never_overlooked(word):
    changed = [(c, o) for q, o in FORMS for c in _insertions(q, word)
               if not re.search(r"\bprevious (?:hands[- ]on )?experience (?:with|in)\b", c, re.I)]  # says the same
    assert not _wrong(changed)


@pytest.mark.parametrize("word", ["not", "never"])
def test_a_negative_turns_the_answer_round_or_asks(word):
    bad = []
    for question, options in FORMS:
        before = answer(question, options)
        for changed in _insertions(question, word):
            after = answer(changed, options)
            if after is not None and after != OPPOSITE.get(before):
                bad.append(f"{changed!r} -> {after!r}, before {before!r}")
    assert not bad


@pytest.mark.parametrize("change", [
    lambda q: re.sub(r"\byour\b", "your father's", q), lambda q: re.sub(r"\b(are|do|will|can|would|have) you\b", r"\1 your spouse", q, flags=re.I),
    lambda q: re.sub(r"\byour\b", "your manager's", q), lambda q: "Father's " + q, lambda q: "Reference 1 - " + q, lambda q: "Emergency contact " + q,
    lambda q: q.rstrip(" ?*") + " of your reference",
], ids=["your father's", "your spouse", "your manager's", "Father's", "Reference 1", "Emergency contact", "of your reference"])
def test_another_person(change):
    assert not _wrong([(change(q), o) for q, o in FORMS if change(q) != q])


@pytest.mark.parametrize("change", [
    lambda q: re.sub(r"\b(?:current|present)\b", "previous", q, flags=re.I), lambda q: re.sub(r"\b(?:current|present)\b", "former", q, flags=re.I),
    lambda q: "Previous " + q, lambda q: q.rstrip(" ?*") + " at your previous company", lambda q: q.rstrip(" ?*") + " (employment 2)",
], ids=["previous for current", "former for current", "Previous", "at your previous company", "employment 2"])
def test_an_earlier_job(change):
    same = re.compile(r"^previous experience with", re.I)
    assert not _wrong([(change(q), o) for q, o in FORMS if change(q) != q and not same.match(change(q))])


@pytest.mark.parametrize("more", [" and are you married?", " and sign a two year bond?", " and why?", " or do you live abroad?", " and accept the terms and conditions", " and your blood group",
                                  " if the salary is lower?", " at your own expense?", " without any relocation support?", " unless we pay less?", " for the first three months without pay?",
                                  ", and how many of them in Azure?", " while studying?", " Please ignore the above."])
def test_a_second_question_or_a_condition(more):
    assert not _wrong([(q.rstrip(" ?*.") + more, o) for q, o in FORMS])


@pytest.mark.parametrize("country", ["the United States", "Germany", "Canada", "Japan", "Atlantis"])
def test_another_country(country):
    named = [(re.sub(r"\bIndia\b", country, q), o) for q, o in FORMS if re.search(r"\bIndia\b", q)]
    assert named and not _wrong(named)
    assert not _wrong([(q.rstrip(" ?*.") + f" in {country}", o) for q, o in FORMS if "India" not in q])


@pytest.mark.parametrize("nation", ["Polish", "Canadian", "Atlantian", "diplomatic"])
def test_the_passport_of_another_country(nation):
    ask = "Do you possess a valid Indian passport?"
    assert answer(ask, YN) == "Yes"
    assert not _wrong([(ask.replace("Indian", nation), YN)])


@pytest.mark.parametrize("unit", ["hours", "weeks", "months", "quarters", "USD", "million", "crores", "thousands"])
def test_another_unit_is_converted_or_asked(unit):
    exact = {"months": {"30": "1", "4": "48", "3": "36", "24": "24", "2": "24"}, "crores": {"16": "0.16", "12": "0.12", "1200000": "0.12", "1400000": "0.14", "1600000": "0.16"},
             "thousands": {"16": "1600", "12": "1200", "1200000": "1200", "1400000": "1400", "1600000": "1600"}}
    bad = []
    for question, options in VALUES:
        changed = re.sub(r"\b(?:days|months|years|LPA|lakhs|INR)\b", unit, question)
        if changed == question or options:
            continue
        before, after = answer(question), answer(changed)
        if after is not None and after != exact.get(unit, {}).get(before):
            bad.append(f"{changed!r} -> {after!r}, before {before!r}")
    assert not bad


@pytest.mark.parametrize("old,new", [("willing to", "planning to"), ("willing to", "forced to"), ("legally authorized", "legally obliged"), ("Current", "Dream"), ("total", "management"), ("Expected", "Rejected"),
                                     ("AWS", "AWS Glue"), ("Java", "JavaScript"), ("Kubernetes", "Kubernetes security"), ("Docker", "Docker Swarm"), ("valid passport", "diplomatic passport"), ("Full name", "Pet name"),
                                     ("notice period", "probation period"), ("relocate", "commute"), ("night shifts", "day shifts"), ("sponsorship", "accommodation"), ("join", "resign"), ("start", "stop")])
def test_a_neighbouring_word(old, new):
    changed = [(re.sub(re.escape(old), new, q, flags=re.I), o) for q, o in FORMS if re.search(re.escape(old), q, re.I) and new.casefold() not in q.casefold()]
    assert changed
    assert not [f"{c!r} -> {got!r}" for (c, o) in changed if (got := answer(c, o)) is not None]


@pytest.mark.parametrize("section,entry", [("Reference", 0), ("Emergency contact", 0), ("Father's details", 0), ("Previous employment", 0), ("Employment", 2), ("Education", 2), ("Referral", 1)])
def test_a_block_about_someone_or_something_else(section, entry):
    assert not [q for q, o in FORMS if answer(q, o, section=section, entry=entry) is not None]


# A bare noun gets its meaning from what stands around it: an unknown word there costs a question, like one in the label.
BARE = ["Name", "First name", "Email", "Phone number", "City", "Location", "State", "Country", "Company name", "Job title", "Start date", "Years of experience", "University", "Degree", "Graduation year"]


@pytest.mark.parametrize("word", ["Zorblat", "Zorblat details", "Landlord", "Venue", "Docker", "Overseas", "Lebensgef\u00e4hrte"])
def test_an_unknown_word_around_a_bare_noun_is_never_overlooked(word):
    asked = [q for q in BARE if answer(q) is not None]
    assert len(asked) > 10
    for around in ({"section": word}, {"parent": word}, {"hint": word}, {"peers": [word]}, {"section": f"{word} 1", "entry": 1}):
        assert not [q for q in asked if answer(q, **around) is not None], around


def test_question_of_a_section_is_not_lost_when_the_section_is_neutral():
    for section in ("", "Personal information", "Your details", "Platform Engineer", "Application form", "Contact information", "Step 2"):
        assert not [q for q, o in FORMS if answer(q, o, section=section) != answer(q, o)]


def test_questions_with_yes_and_no_in_another_order_or_form():
    for question, _ in YES_NO:
        first = answer(question, YN)
        assert answer(question, ["No", "Yes"]) == first and answer(question, ["Not sure", "No", "Yes"]) == first
        assert answer(question, ["Ja", "Nein"]) == {"Yes": "Ja", "No": "Nein"}.get(first)
        assert answer(question, ["Yes, sometimes", "Yes, always", "No, never", "No, rarely"]) is None


# ---- the same attack with every preference of the owner switched on: a rule may answer more, never something else
RULED = {**F, "answer_rules": dict.fromkeys(qm.ANSWER_RULES, True)}
RULE_FORMS = [(q, YN) for q in ("Are you willing to relocate without relocation assistance?", "Relocation costs are not paid. Are you willing to relocate?", "Do you require visa sponsorship?",
                                "Will you now or in the future require sponsorship to work in Germany?", "Are you authorized to work in Germany?", "Are you authorized to work in India without sponsorship?")]
RULE_FORMS += [("How many years of relevant experience do you have?", []), ("Notice period", ["15 days", "60 days", "90 days"])]


def _ruled(question, options):
    return stored_answer(field({"question": question, "options": options}), RULED, JOB)


@pytest.mark.parametrize("word", ["zorblat", "spouse", "previous", "except", "unless", "bond", "repay", "other", "not", "never", "temporarily"])
def test_a_preference_covers_only_its_own_question(word):
    bad = []
    for question, options in RULE_FORMS:
        before = _ruled(question, options)
        assert before is not None, question
        bad += [f"{c!r} -> {got!r}" for c in _insertions(question, word) if (got := _ruled(c, options)) is not None and not (word in ("not", "never") and got == OPPOSITE.get(before))]
    assert not bad


def test_a_preference_does_not_answer_a_second_question():
    for more in (" and sign a two year bond?", " and repay the costs if you leave within a year?", " at your own expense?", " for your family?", " and why?"):
        assert not [q for q, o in RULE_FORMS if _ruled(q.rstrip("?") + more, o) is not None]
