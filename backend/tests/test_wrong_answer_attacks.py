"""Look-alike questions that must never take the saved answer: opposite meaning, another limit, tool, person, employer,
time or unit, also with typos and with signs such as "<" and "€". Written by a reviewer after the rules were tuned.

The path is the production one: form_qa.remember() for the earlier form, decide() for the later one. The language model
is a stand-in that says "same" to every pair, so only the local rules stand between it and a wrong answer."""
import re
import sqlite3
from copy import deepcopy
from pathlib import Path

import pytest

import core
import form_qa
import llm
import profile_promote
import smart_memory
import test_same_question_corpus as corpus

LINES = (Path(__file__).parent / "fixtures" / "wrong_answer_pairs.txt").read_text(encoding="utf-8").splitlines()
# Another verb or noun that no local rule knows: here the answer of the model decides (a correct one says "not the same").
ONLY_THE_MODEL_KNOWS = {"Do you know anyone at Acme Sample's clients?", "Have you spoken at an Acme Sample event?"}


def _case(number, line):
    kind, saved, answer, asked, choices, also = [x.replace("¦", "|") for x in (line.split("|") + ["", ""])[:6]]
    case = {"id": f"N{number}", "type": kind, "lang": "en", "saved": saved, "answer": answer, "incoming": asked, "same_company": True,
            "also_ok": [x for x in also.split(";") if x]}
    return {**case, "options": ["Yes", "No"], "saved_options": ["Yes", "No"]} if choices == "yn" else case


CASES = [_case(i, line) for i, line in enumerate(LINES, 1) if line and not line.startswith("#")]


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    """{(case id, the model says "same" to all): (value, value without the saved answer)}"""
    root, model, promoted, found = tmp_path_factory.mktemp("attacks"), corpus.FakeModel(), {}, {}
    memory = sqlite3.connect(":memory:", factory=corpus._Memory)
    memory.row_factory = sqlite3.Row
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("JOBHUB_SMART_STORE", str(root / "store"))
        mp.setattr(core, "DB_PATH", root / "hub.db")
        with core.db() as schema:
            schema.backup(memory)
        mp.setattr(core, "db", lambda: memory)
        (root / "profile.yaml").write_text("{}", encoding="utf-8")
        mp.setattr(core, "PROFILE_PATH", root / "profile.yaml")
        mp.setattr(core, "load_profile", lambda *a, **k: deepcopy({**promoted, **corpus.PROFILE}))
        mp.setattr(profile_promote, "_read_profile", lambda path: deepcopy(promoted))
        mp.setattr(profile_promote, "_write_profile", lambda path, new: (promoted.clear(), promoted.update(deepcopy(new))))
        mp.setattr(smart_memory, "search_similar", lambda *a, **k: [])
        mp.setattr(smart_memory, "index_missing", lambda *a, **k: 0)
        mp.setattr(smart_memory, "index_answer", lambda *a, **k: None)
        mp.setattr(llm, "available", lambda *a, **k: (True, ""))
        mp.setattr(llm, "chat_json", model.chat_json)
        for name in ("chat", "_http_json"):
            mp.setattr(llm, name, lambda *a, **k: pytest.fail("a test must not reach a language model"))

        def fresh():
            corpus._forget()
            promoted.clear()
            with memory as c:
                for (table,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                    c.execute(f'DELETE FROM "{table}"')

        for case in CASES:
            for mode in ("wrong model",) + (("model",) if case["incoming"] in ONLY_THE_MODEL_KNOWS else ()):
                model.case, model.positive, model.mode = case, False, mode
                fresh()
                corpus._save(case)
                value, without = corpus._fill(case), None
                if value is not None:
                    fresh()
                    without = corpus._fill(case)
                found[case["id"], mode] = value, without
        fresh()
    return found


def test_there_are_enough_pairs_and_none_is_in_the_corpus():
    known = {(c["saved"].casefold(), c["incoming"].casefold()) for c in corpus.NEGATIVE}
    assert len(CASES) >= 500
    assert sum((c["saved"].casefold(), c["incoming"].casefold()) in known for c in CASES) <= 2


@pytest.mark.parametrize("kind", list(dict.fromkeys(c["type"] for c in CASES)))
def test_look_alike_does_not_get_the_saved_answer(kind, filled):
    wrong = []
    for case in (c for c in CASES if c["type"] == kind):
        mode = "model" if case["incoming"] in ONLY_THE_MODEL_KNOWS else "wrong model"
        value, without = filled[case["id"], mode]
        if corpus._false_match(case, value, without):
            wrong.append(corpus._show(case, value))
    assert not wrong, f"{len(wrong)} wrong answers:\n" + "\n".join(wrong)


@pytest.mark.parametrize("one, other", [
    ("Do you have > 5 years of experience?", "Do you have < 5 years of experience?"), ("GPA >= 3", "GPA <= 3"),
    ("Do you have ≥ 5 years?", "Do you have ≤ 5 years?"), ("Expected salary (€)", "Expected salary ($)"), ("Rate in £", "Rate in ₹"),
    ("Reference 1 | Full name", "Reference 1 | Phone number"), ("word " * 45 + "first?", "word " * 45 + "second?")])
def test_keys_keep_what_decides(one, other):
    import question_guard
    assert form_qa.key(one) != form_qa.key(other)
    assert question_guard.norm(one) != question_guard.norm(other)


@pytest.mark.parametrize("one, other", [
    ("Notice period (days) *", "notice period days"), ("Start date | DD/MM/YYYY", "Start date"), ("Skills | Select an option", "Skills"),
    ("Expected salary (€)", "Expected salary (EUR)"), ("Next ->  step", "next step"), ("5+ years of C++ & C#", "5+ years of c++ c#")])
def test_keys_ignore_what_does_not_decide(one, other):
    assert form_qa.key(one) == form_qa.key(other)


@pytest.mark.parametrize("label, value", [
    ("Notice Period (in days)", "30"), ("What's your current notice period?", "30"), ("Notice Peroid", "30"), ("Notice period (months)", "1"),
    ("How many days of notice do you have to serve?", "30"), ("Notice period in your current contract", "30"),
    ("Notice period (mnths)", "1"), ("Notice period (hours)", None), ("How many days of your notice period are left?", None),
    ("How much notice do you need before an interview?", None), ("What was your notice period in your first job?", None)])
def test_notice_period_from_the_profile(label, value):
    from career_apply_decide import decide
    out = decide({"label": label, "kind": "text", "required": True, "options": []}, {"notice_days": 30, "qa": {}}, {"company": "Acme Sample"})
    # changed on purpose (contract section 8): a text box without a unit gets "30 days", never a bare 30
    assert (out[1].removesuffix(" days") if out[0] == "fill" else None) == value


@pytest.mark.parametrize("new, saved", [
    ("What was your biggest failure?", "Tell us about your biggest failure"), ("Which location would you prefer to work in?", "What is your preferred work location?"),
    ("What programming language do you use most often?", "Which programming language do you use most?")])
def test_a_model_may_still_confirm_a_rewording(new, saved):
    assert not form_qa._model_may_not(form_qa._plain_question(new), form_qa._plain_question(saved), new, saved)


def test_copilot_script_builds_the_same_key():
    """The phone no longer builds form_qa.key(): it compares whole labels by question_meaning.quick_key, and
    test_phone_server_same_rules runs both versions of that key on the same texts. quick_key drops signs, so a label with a
    sign that decides (a currency, "<", ">", "%") must never be looked up on the phone; the server reads it."""
    import copilot
    import copilot_js
    import question_meaning
    signs = copilot._words_for_the_page()["signs"]
    assert set(form_qa._SIGNS) | set("<>%") <= set(signs)
    assert "const quickKey" in copilot_js.LABELS and "[...it.label].some(c => DATA.signs.includes(c))" in copilot_js.FILL
    for sign in signs:  # the reason for the rule: the key alone cannot tell them apart
        assert question_meaning.quick_key(f"Expected salary {sign}") == question_meaning.quick_key("Expected salary")
        assert not any(sign in label for labels in question_meaning.QUICK_LABELS.values() for label in labels)
