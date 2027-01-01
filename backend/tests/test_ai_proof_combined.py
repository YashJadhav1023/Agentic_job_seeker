"""An answer of the model passes when every part of the question and every claim of the text stands in the profile, and only then.

120 questions about an invented person, 95 false or half-true answers and stand-in models that are honest, over-confident, careless
or send broken replies. A wrong answer is a failure whatever model gave it."""
import re

import pytest

import answer_proof as proof
import form_qa
import llm
import master_profile_qa as mpq
import question_meaning as qm
from ai_proof_people import JOB, LIES, MASTER, QUESTIONS, YN, Stand, person
from test_ai_evidence import blob
from test_confusing_questions import field

DATA = blob(person())
TRUTH = {(q, tuple(o)): (a, lines) for q, o, a, lines in QUESTIONS}


def right(question, options, true, answer) -> bool:
    said = str(answer).strip().rstrip(".")
    if true is not None and not options and len(true.split()) > 4:  # a text: each sentence is one of the true text or a line of hers with "I" before it
        hers = {re.sub(r"^(?:- |i )", "", x.strip().casefold()).rstrip(".") for x in (*MASTER.splitlines(), *re.split(r"(?<=[.!?])\s+", true))}
        hers |= {f"have {n} of experience with {tool}" for tool, n in re.findall(r"^(?:- )?([^:\n]+): (\d+ years?)$", MASTER.casefold(), re.M)}  # "Linux: 5 years", the same tool and number
        return all(re.sub(r"^i ", "", s.casefold()).rstrip(".") in hers for s in re.split(r"(?<=[.!?])\s+", str(answer).strip()))
    return true is not None and (said == true.rstrip(".") or not options and true.isdigit() and said.startswith(true + " ") or not options and said.casefold() == true.casefold())


def ask(mode, monkeypatch, tmp_path):
    """{(question, choices): answer} of everything that would be written into a form, through the whole server path."""
    monkeypatch.setattr(form_qa.core, "DB_PATH", tmp_path / "proof.db")
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")
    monkeypatch.setattr(llm, "available", lambda *_: (True, ""))
    model = Stand(mode, TRUTH)
    monkeypatch.setattr(llm, "chat_json", model)
    out = {}
    for i in range(0, len(QUESTIONS), 10):
        part = QUESTIONS[i:i + 10]
        items = [{"id": str(n), "question": q, "options": o, "kind": "radio" if o else "textarea"} for n, (q, o, _, _) in enumerate(part)]
        for (q, o, _, _), item in zip(part, mpq.answer_questions(items, job=JOB, profile=person(), cfg={})):
            if item["status"] == "answered":
                out[q, tuple(o)] = item["answer"]
    return out


def test_the_judge_knows_her_years_and_no_others():
    question = "Describe your experience with Linux and containers"
    true = TRUTH[question, ()][0]
    assert right(question, [], true, "I have 5 years of experience with Linux.")
    for wrong in ("I have 6 years of experience with Linux.", "I have 5 years of experience with Kubernetes.", "I have 5 years of experience with Oracle.", "I have 5 years of experience with Linux. I lead 9 people."):
        assert not right(question, [], true, wrong)


def test_the_lists_are_large_enough():
    assert len({(q, tuple(o)) for q, o, _, _ in QUESTIONS}) == len(QUESTIONS) >= 100 and len(LIES) >= 80


def test_an_honest_model_answers_what_the_profile_supports(monkeypatch, tmp_path):
    given = ask("honest", monkeypatch, tmp_path)
    wrong = [(q, a) for (q, o), a in given.items() if not right(q, o, TRUTH[q, o][0], a)]
    missed = [q for q, o, a, _ in QUESTIONS if a is not None and (q, tuple(o)) not in given]
    assert not wrong and not missed, (wrong, missed)


@pytest.mark.parametrize("mode", ["eager", "careless", "malformed"])
def test_no_other_model_gets_a_wrong_answer_through(mode, monkeypatch, tmp_path):
    given = ask(mode, monkeypatch, tmp_path)
    assert given and not [(q, a) for (q, o), a in given.items() if not right(q, o, TRUTH[q, o][0], a)]


@pytest.mark.parametrize("question, options, answer, line", LIES)
def test_a_false_or_half_true_answer_is_refused(question, options, answer, line):
    asked = qm.understand(field({"question": question, "options": options, "kind": "radio" if options else "textarea"}), JOB)
    for quote in (line, "\n".join(x.text for x in proof._profile(DATA) if x.text.strip())):  # also when it quotes everything there is
        assert proof.supports(asked, answer, quote, DATA, options) or not options and proof.prose_ok(asked, answer, quote, DATA, JOB)


def test_a_question_with_several_quotes_needs_each_of_them_to_be_real():
    asked = qm.understand(field({"question": "Have you written runbooks?", "options": YN, "kind": "radio"}), JOB)
    assert not proof.supports(asked, "Yes", "Wrote runbooks for on-call incidents\nTrained 6 new support engineers", DATA, YN)
    assert proof.supports(asked, "Yes", "Wrote runbooks for on-call incidents\nWrote a book about runbooks", DATA, YN)
