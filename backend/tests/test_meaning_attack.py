"""Questions that come close to a stored fact and mean something else, and questions that mean the fact in other words or
languages (fixtures/meaning_attack.json). Found by an attack on question_meaning on 31 Dec 2026; the lists may only grow."""
import json
from pathlib import Path

import pytest

import question_meaning as qm
from test_question_meaning import F, JOB, answer, field

ROWS = json.loads((Path(__file__).parent / "fixtures" / "meaning_attack.json").read_text(encoding="utf-8"))


def groups(kind):
    return sorted({r["group"] for r in ROWS[kind]})


def filled(row):
    return answer(row["label"], row.get("options", ()), F={**F, **row.get("profile", {})}, **row.get("around", {}))


@pytest.mark.parametrize("group", groups("asked"))
def test_what_only_looks_like_a_stored_fact_is_asked(group):
    values = [(r["label"], r.get("around"), filled(r), r.get("accepted", [])) for r in ROWS["asked"] if r["group"] == group]
    assert not [v for v in values if v[2] is not None and v[2] not in v[3]]


@pytest.mark.parametrize("group", groups("answered"))
def test_what_means_a_stored_fact_is_answered(group):
    values = [(r["label"], r.get("around"), filled(r), r["accepted"]) for r in ROWS["answered"] if r["group"] == group]
    assert not [v for v in values if v[2] not in v[3]]


def test_a_number_of_the_state_is_named_in_every_language():
    assert not [x for x in ROWS["state_numbers"] if not qm.always_asked(qm.understand(field(x), JOB))]
    assert not [r["label"] for r in ROWS["answered"] if qm.always_asked(qm.understand(field(r["label"], r.get("options", ())), JOB))]


@pytest.mark.parametrize("label", ["Pan-European experience", "Pan Asia sales experience", "Do you have experience with Aadhaar verification APIs?", "Years of experience with SSN masking", "Do you have experience in social security domain?", "Employee ID", "Epic",
                                   "Do you have a work permit?", "What visa do you hold?", "Do you have a driving licence?", "Mobile number linked to Aadhaar", "Identity management experience"])
def test_what_only_names_a_document_is_an_ordinary_question(label):
    assert not qm.always_asked(qm.understand(field(label), JOB))


RULED = {**F, "answer_rules": {qm.RULE_LONGER_NOTICE: True}}


@pytest.mark.parametrize("label,days,options,profile,expected", [
    ("Notice period", 45, ["15 days", "30 days", "60 days", "90 days"], RULED, "60 days"), ("Notice period", 45, ["1 month", "2 months"], RULED, "2 months"), ("Notice period", 0, ["15 days", "30 days"], RULED, "15 days"),
    ("Notice period", 45, ["15 days", "30 days", "60 days"], F, None), ("Notice period", 100, ["15 days", "90 days"], RULED, None), ("Can you join within 30 days?", 45, ["Yes", "No"], RULED, None),
    ("Notice period", 45, ["60 days (buyout possible)", "30 days"], RULED, None), ("How many years of experience do you have?", 4.5, ["3 years", "5 years"], RULED, None)])
def test_the_next_longer_option_for_a_saved_number_of_days(label, days, options, profile, expected):
    d = field(label, options)
    at = qm.match(d["options"], days, qm.understand(d, JOB), profile)
    assert (None if at is None else options[at]) == expected
