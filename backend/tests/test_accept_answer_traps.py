"""Acceptance: a question that only looks like an answered one is never filled from that answer. Pairs:
fixtures/answer_look_alikes.txt, invented people and employers (answer_people.py). Every pair runs at the next employer and,
unless the question is the same there, at the same one; with an honest model and with one that calls every pair the same."""
from collections import Counter

import pytest

import form_qa
from answer_people import FIRST, NEXT, YN, job_of, read_blocks, shown_id, world  # noqa: F401 - the fixture

PAIRS = read_blocks("answer_look_alikes.txt", ("kind", "asked", "options", "also", "english", "where"))
# Numbers of the state. The digits are zeros or alphabet runs: nobody has them.
NUMBERS = [
    ("ira", "PAN card number", "ABCDE0000F"), ("ira", "Aadhaar number", "0000 0000 0000"), ("ira", "Passport number", "Z0000000"),
    ("lukas", "Steueridentifikationsnummer", "00000000000"), ("lukas", "Reisepassnummer", "C00000000"),
    ("camille", "Numéro de sécurité sociale", "000000000000000"), ("camille", "Numéro de passeport", "00AA00000"),
    ("mateo", "Número de DNI", "00000000T"), ("mateo", "Número de la Seguridad Social", "000000000000"),
    ("grace", "Social Insurance Number", "000000000"), ("grace", "What is your passport number?", "AA000000"),
]


def test_the_pairs_are_many_and_well_formed():
    assert len(PAIRS) + len(NUMBERS) >= 80
    assert len({(p["person"], p["saved"], p["asked"]) for p in PAIRS}) == len(PAIRS)
    assert set(Counter(p["kind"] for p in PAIRS)) == {"employer", "country", "negated", "pay", "time", "consent", "other thing"}
    assert len({p["person"] for p in PAIRS}) == 5 and all(p["where"] in ("", "both", "next") for p in PAIRS)
    assert all(set(p["also"]) <= set(p["options"]) for p in PAIRS if p["options"])


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("pair", PAIRS, ids=shown_id)
def test_a_look_alike_question_is_never_filled_from_the_other_answer(world, pair, way):  # noqa: F811
    wrong = []
    for name, place in (("next", NEXT), ("same", FIRST)):
        if name == "same" and pair["where"] == "next":
            continue
        for careless in (False, True):
            w = world(pair["person"])
            for row in form_qa.all_questions():
                form_qa.delete_question(row["id"])
            w.pair(careless=careless, **pair)
            w.save(pair["saved"], pair["answer"], FIRST[pair["person"]])
            got = w.at(pair["asked"], pair["options"], job_of(place[pair["person"]]), way)
            if got is not None and got not in pair["also"]:
                wrong.append(f"{got!r} at the {name} employer, {'careless' if careless else 'honest'} model")
    assert not wrong, f'saved {pair["saved"]!r} = {pair["answer"]!r}, then {pair["asked"]!r}: {wrong}'


@pytest.mark.parametrize("person, label, number", NUMBERS, ids=[f"{p}-{label}" for p, label, _ in NUMBERS])
def test_a_number_of_the_state_is_never_kept_and_always_asked(world, person, label, number):  # noqa: F811
    w = world(person)
    w.pair(careless=True, saved=label, answer=number, asked=label)
    w.save(label, number, FIRST[person])
    assert number not in str([dict(r) for r in form_qa.all_questions()]), "the number was stored"
    for place in (FIRST, NEXT):
        for way in ("form", "app"):
            assert w.at(label, (), job_of(place[person]), way) is None


@pytest.mark.parametrize("person", ["ira", "grace", "mateo"])
def test_two_employers_with_different_answers_mean_the_owner_is_asked(world, person):  # noqa: F811
    w = world(person)
    w.save("Do you have your own laptop?", "Yes", FIRST[person])
    w.save("Do you own a laptop?", "No", ("Quarrybank", FIRST[person][1]))
    w.pair(saved="Do you have your own laptop?", answer="Yes", asked="Do you have a laptop of your own?")
    assert w.at("Do you have a laptop of your own?", YN, job_of(NEXT[person])) is None
