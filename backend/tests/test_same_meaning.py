"""question_meaning.same_question: do two questions ask the same? A wrong SAME sends a wrong answer, a wrong DIFFERENT makes
the owner answer twice, UNKNOWN leaves it to the model or the owner. Data: fixtures/same_meaning_pairs.txt (rewordings and
look-alikes), wrong_answer_pairs.txt (attacks) and same_question_corpus.json."""
import json
import re
from pathlib import Path

import pytest

from question_meaning import DIFFERENT, SAME, UNKNOWN, same_question

FIXTURES = Path(__file__).parent / "fixtures"
ACME, BETA = {"company": "Acme Sample"}, {"company": "Beta Sample"}
YN = ("Yes", "No")


def _pairs():
    parts, now = {}, None
    for line in (FIXTURES / "same_meaning_pairs.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            now = parts.setdefault(line[1:line.index("]")], [])
        elif line and not line.startswith("#"):
            now.append(tuple(line.split("|")))
    return parts


PAIRS = _pairs()
CORPUS = json.loads((FIXTURES / "same_question_corpus.json").read_text(encoding="utf-8"))
# How many of each part are recognised without a model. May only go up.
FLOOR = {"same known": 24, "same 1": 80, "same 2": 84, "same 3": 86, "same 4": 70, "same 5": 55}


def field(label, options=(), **more):
    return {"label": label, "options": [{"text": o} for o in options], **more}


@pytest.mark.parametrize("part", FLOOR)
def test_other_words_for_one_question(part):
    found = {pair: same_question(*pair, ACME) for pair in PAIRS[part]}
    assert not [p for p, r in found.items() if r == DIFFERENT], "asked twice for certain"
    assert sum(r == SAME for r in found.values()) >= FLOOR[part], [p for p, r in found.items() if r != SAME]


def test_the_known_rewordings_also_at_another_employer():
    assert [p for p in PAIRS["same known"] if same_question(*p, ACME, BETA) != SAME] == []


@pytest.mark.parametrize("part", [p for p in PAIRS if p.startswith("diff")])
def test_look_alikes_are_never_the_same(part):
    assert len(PAIRS[part]) >= 80
    wrong = [p for p in PAIRS[part] for o in ((), YN) if SAME in (same_question(field(p[0], o), field(p[1], o), ACME), same_question(field(p[1], o), field(p[0], o), ACME))]
    assert not wrong


def test_attack_pairs_are_never_the_same():
    wrong = []
    for line in (FIXTURES / "wrong_answer_pairs.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and line[0] != "#":
            x = [part.replace("\u00a6", "|") for part in line.split("|")]
            options = YN if len(x) > 4 and x[4] == "yn" else ()
            if same_question(field(x[1], options), field(x[3], options), ACME) == SAME:
                wrong.append((x[1], x[3]))
    assert not wrong


# These ask literally the same; only the employer or the choices of the later form differ, which the caller decides (also that
# an answer about gender stays with its employer).
SAME_WORDS_OTHER_FORM = {"answer_does_not_fit", "company_specific", "protected"}


def _corpus(case):
    return (field(case["saved"], case.get("saved_options", ())), field(case["incoming"], case.get("options", ())), ACME, ACME if case["same_company"] else BETA)


def test_corpus_look_alikes():
    same = [c for c in CORPUS["negative"] if same_question(*_corpus(c)) == SAME]
    assert not [(c["saved"], c["incoming"], c["type"]) for c in same if c["type"] not in SAME_WORDS_OTHER_FORM]
    assert len(same) <= 10


def test_corpus_rewordings():
    found = [same_question(*_corpus(c)) for c in CORPUS["positive"]]
    assert found.count(DIFFERENT) == 0 and found.count(SAME) >= 320


@pytest.mark.parametrize("one,other", [
    ("Do you have a valid passport?", "Do you not have a valid passport?"), ("Are you willing to travel?", "Are you unwilling to travel?"),
    ("How many years of experience do you have with Docker?", "How many months of experience do you have with Docker?"),
    ("Current CTC in INR", "Current CTC in USD"), ("Current CTC", "Expected CTC"), ("Have you managed more than 5 people?", "Have you managed more than 10 people?"),
    ("Is your GPA > 3?", "Is your GPA > 4?"), ("Do you have experience with AWS?", "Do you have experience with Azure?"), ("Do you smoke?", "Did you smoke?"),
    ("Phone number", "Phone number of your doctor"), ("Are you authorized to work in Canada?", "Are you authorized to work in the US?"),
])
def test_a_part_that_decides(one, other):
    assert same_question(one, other, ACME) == DIFFERENT


@pytest.mark.parametrize("one,other", [
    ("Are you familiar with Kafka?", "Do you have experience with Kafka?"),    # knowing is less than having used
    ("Have you worked in a bank?", "Have you worked with a bank?"), ("Have you ever worked for us?", "Have you ever worked with us?"),
    ("Have you previously worked for Acme Sample?", "Have you ever been an employee of Acme Sample?"),  # a contractor was not
    ("Do you have a valid passport?", "Do you have a passport?"),
    ("NIE", "Nie"), ("Title", "Title of your thesis"), ("Do you not lack a visa?", "Do you have a visa?"),
    ("Do you have a work permit for Poland?", "Are you authorized to work in Poland?"),  # a citizen has no permit and may work
])
def test_what_nobody_can_tell(one, other):
    assert same_question(one, other, ACME) == UNKNOWN


@pytest.mark.parametrize("one,other", [
    ("Do you drink alcohol?", "Do you sell alcohol?"), ("Have you migrated from AWS to Azure?", "Have you migrated from Azure to AWS?"), ("Do you have experience with Python or Java?", "Do you have experience with Python and Java?"),
    ("Can you work overtime?", "Do you work overtime?"), ("How many years of experience with Terraform and AKS ?", "How many years of experience with Terraform or AKS ?"),
])
def test_a_wrong_model_cannot_overrule_these(one, other):
    assert same_question(one, other, ACME) == DIFFERENT


def test_what_is_about_this_employer_stays_with_it():
    ask = "Have you previously worked for us?"
    assert same_question(ask, ask, ACME) == SAME
    assert same_question(ask, ask, ACME, BETA) == DIFFERENT
    assert same_question("Have you worked for Acme Sample before?", "Have you worked for Beta Sample before?", ACME, BETA) == DIFFERENT


def test_the_choices_and_the_helper_text_belong_to_the_question():
    ask = "Do you have experience with Docker?"
    assert same_question(field(ask, YN), field(ask, ("No", "Yes, 1-2 years", "Yes, more")), ACME) == UNKNOWN
    assert same_question(field("What is your preferred tool?"), field("What is your preferred tool?", hint="for testing"), ACME) != SAME
    assert same_question(field("Company name", section="Work experience 1", entry=1), field("Company name", section="Work experience 2", entry=2), ACME) != SAME


def test_consent_is_only_given_to_the_same_text():
    one = "I agree to the processing of my data for this application"
    assert same_question(one, one, ACME) == SAME
    assert same_question(one, "I agree to the processing of my data for all applications", ACME) != SAME
    assert same_question("I consent to receiving messages", "I agree to receive messages", ACME) == UNKNOWN


# Change one thing in every question of the fixtures: the changed one never asks the same.
_CHANGES = [(re.compile(rf"(?<!\\w){a}(?!\\w)", re.I), b) for a, b in (
    ("your", "your wife's"), ("you", "they"), ("current", "previous"), ("last", "next"), ("most", "least"), ("biggest", "smallest"), ("without", "with"), ("before", "after"), ("have", "need"), ("have", "want"),
    ("how many", "which"), ("years", "months"), ("day", "week"), ("two", "three"), ("willing", "required"), ("company", "school"), ("start", "end"), ("India", "Canada"), ("Pune", "Delhi"), ("Docker", "Podman"),
    ("Terraform", "Pulumi"), ("Python", "Perl"), ("use", "build"), ("used", "sold"), ("like", "hate"), ("led", "joined"))]
_NOT = re.compile(r"^(do|are|have|can|will|would|did|could|were) you\b", re.I)


@pytest.mark.parametrize("part", [p for p in PAIRS if p.startswith("same")])
def test_one_changed_word_is_another_question(part):
    wrong = []
    for ask in dict.fromkeys(q for pair in PAIRS[part] for q in pair):
        changed = [rx.sub(b, ask, count=1) for rx, b in _CHANGES] + [_NOT.sub(r"\1 you not", ask), ask.rstrip("?") + " in Germany?", ask.rstrip("?") + " for your spouse?", ask.rstrip("?") + " after 2020?"]
        wrong += [(ask, c) for c in changed if c != ask and same_question(ask, c, ACME) == SAME]
    assert not wrong
