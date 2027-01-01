"""Acceptance: a question the owner answered at one employer is not asked again at the next one, whatever its words, spelling,
language or choices. Pairs: fixtures/answer_reuse_pairs.txt, invented people and employers (answer_people.py). The model of the
server is switched on and honest, as in ordinary operation: it translates and compares, and never sees what the code hides."""
from collections import Counter

import pytest

from answer_people import FIRST, NEXT, job_of, read_blocks, shown_id, world  # noqa: F401 - the fixture

PAIRS = read_blocks("answer_reuse_pairs.txt", ("kind", "asked", "options", "expected", "english"))
FOREIGN = {"german", "french", "spanish", "hinglish"}


def test_the_pairs_are_many_and_well_formed():
    assert len(PAIRS) >= 150 and len({(p["person"], p["saved"], p["asked"], *p["options"]) for p in PAIRS}) == len(PAIRS)
    kinds = Counter(p["kind"] for p in PAIRS)
    assert set(kinds) == FOREIGN | {"wording", "spelling", "options"} and min(kinds.values()) >= 10, kinds
    assert len({p["person"] for p in PAIRS}) == 5
    for p in PAIRS:
        assert p["expected"] and (not p["options"] or set(p["expected"]) <= set(p["options"])), p
        assert (p["kind"] in FOREIGN) == bool(p["english"]), p


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("pair", PAIRS, ids=shown_id)
def test_an_answer_given_once_is_not_asked_again_at_the_next_employer(world, pair, way):  # noqa: F811
    w = world(pair["person"])
    w.pair(positive=True, **pair)
    w.save(pair["saved"], pair["answer"], FIRST[pair["person"]])
    got = w.at(pair["asked"], pair["options"], job_of(NEXT[pair["person"]]), way)
    what = f'saved {pair["saved"]!r} = {pair["answer"]!r}, then {pair["asked"]!r} {pair["options"] or ""}'
    assert got is not None, f"ASKED AGAIN: {what}, right would be {pair['expected']}"
    assert got in pair["expected"], f"WRONG ANSWER {got!r}: {what}, right would be {pair['expected']}"


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person, saved, options, old, new", [
    ("ira", "Do you have your own laptop?", ("Yes", "No"), "No", "Yes"), ("lukas", "Do you own a car?", ("Yes", "No"), "Yes", "No"),
    ("grace", "Which accounting software do you know best?", (), "Sage", "QuickBooks")])
def test_the_answer_he_corrected_is_never_used_again(world, person, saved, options, old, new, way):  # noqa: F811
    """He answered, then answered the same question of the same employer again: only the new answer goes to the next one."""
    w = world(person)
    w.no_model()
    for answer in (old, new):
        w.save(saved, answer, FIRST[person], options)
    assert w.at(saved, options, job_of(NEXT[person]), way) == new
