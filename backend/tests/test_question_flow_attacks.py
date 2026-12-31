"""Attacks on the flow around "the same question in other words": answers that leave their employer or country, a refusal
that is forgotten, one question changing the translation of another, and a slow model that uses up the time of a job.
Real production functions with a stand-in model."""
import json
import threading
import time

import pytest

import core
import form_qa
import llm
import question_canonical as qc
import question_guard as guard
import selected_apply
from career_apply_decide import decide
from career_apply_fields import facts as profile_facts

PROFILE = {"applicant": {"master_prompt": "I work with Docker."}, "smart_answers": {"enabled": True},
           "llm": {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"}}
TOOL_PL, TOOL_EN = "Jakie narzędzie do wdrożeń najbardziej lubisz?", "Which deployment tool do you like most?"
BOOK_PL, BOOK_EN = "Jaką książkę najbardziej lubisz?", "Which book do you like most?"
CITY_PL, CITY_EN = "Które miasto najbardziej lubisz?", "Which city do you like most?"
PROUD_PL, PROUD_EN = "Proszę opisać swoje największe osiągnięcie zawodowe", "Please describe your greatest professional achievement"
FAV_DE = "Was ist Ihr liebstes Werkzeug für Deployments?"


@pytest.fixture
def model(monkeypatch):
    class Model:
        """Translates `english`; `tamper(asked, reply)` changes the reply to several questions; `same` agrees to every match."""
        def __init__(self):
            self.prompts, self.down, self.delay, self.same, self.tamper = [], False, 0, False, None
            self.english = {TOOL_PL: TOOL_EN, BOOK_PL: BOOK_EN, CITY_PL: CITY_EN, PROUD_PL: PROUD_EN, FAV_DE: TOOL_EN}

        def chat_json(self, prompt, *a, **k):
            self.prompts.append(prompt)
            time.sleep(self.delay)
            if self.down:
                raise llm.LLMError("timed out")
            if '"translations"' in prompt:
                asked = json.loads(prompt[prompt.rindex("Questions: ") + 11:])
                reply = {i: self.english.get(q, "") for i, q in asked.items()}
                return {"translations": self.tamper(asked, reply) if self.tamper else reply}
            if '"english"' in prompt:
                return {"english": next((en for q, en in self.english.items() if repr(q) in prompt), "")}
            return {"match": 0 if self.same else -1} if '"match"' in prompt else {"answers": []}
    m = Model()
    monkeypatch.setattr(core, "load_profile", lambda *a, **k: json.loads(json.dumps(PROFILE)))
    monkeypatch.setattr(llm, "available", lambda *a, **k: (True, ""))
    monkeypatch.setattr(llm, "chat_json", m.chat_json)
    import notify
    import smart_memory
    monkeypatch.setattr(notify, "push", lambda *a, **k: None)
    monkeypatch.setattr(smart_memory, "is_enabled", lambda *a, **k: True)
    for name, value in (("search_similar", []), ("index_missing", None), ("index_answer", None), ("remove_answer", None)):
        monkeypatch.setattr(smart_memory, name, lambda *a, _v=value, **k: _v)
    for held in (qc._LEARNED, guard._READINGS, guard._UNSURE, guard._READ_AT, form_qa._LLM_CHECKS):
        held.clear()
    return m


def fill(label, options=(), company="Beta", location="Pune, India"):
    opts = [{"text": o, "value": o} for o in options]
    F = profile_facts(core.load_profile())
    F["qa"] = form_qa.answers(company=company, location=location)
    d = {"label": label, "kind": "radio" if opts else "text", "required": True, "options": opts}
    act, value, _ = decide(d, F, {"company": company, "location": location}, lambda *a: None)
    return options[value] if act in ("choose", "select") else value if act == "fill" else None


# ---------------------------------------------------------------- answers stay in their country and with their employer
@pytest.mark.parametrize("question, options, answer", [
    ("Haben Sie eine gültige Arbeitserlaubnis?", ["Ja", "Nein"], "Ja"),
    ("Benötigen Sie ein Visum?", ["Ja", "Nein"], "Nein"),
    ("Czy posiadasz pozwolenie na pracę?", ["Tak", "Nie"], "Tak"),
    ("Sind Sie bereit umzuziehen?", ["Ja", "Nein"], "Ja"),
    ("就労ビザは必要ですか？", ["はい", "いいえ"], "いいえ"),
    ("Are you eligble to work in this contry?", ["Yes", "No"], "Yes"),
])
def test_a_country_bound_answer_is_not_used_for_a_job_in_another_country(model, question, options, answer):
    form_qa.remember(question, answer, "Acme", "Berlin, Germany", options=options)
    assert fill(question, options, "Acme", "Munich, Germany") == answer
    assert fill(question, options, "Acme", "Zurich, Switzerland") is None
    assert fill(question, options, "Other", "Berlin, Germany") is None
    form_qa.record_unanswered(question, options, "Acme", location="Zurich, Switzerland")
    assert [r["location"] for r in form_qa.pending()] == ["Zurich, Switzerland"]  # and the owner is really asked


def test_the_country_scope_of_a_question_does_not_change_when_a_translation_arrives(model):
    question = "Benötigen Sie ein Visum?"
    before = form_qa.scope_for(question, "Acme", "Berlin, Germany")
    model.english[question] = "Do you need a visa?"
    assert qc._translate(question)
    form_qa.is_location_dependent.cache_clear()
    assert form_qa.scope_for(question, "Acme", "Berlin, Germany") == before == "acme@germany"


def test_a_question_that_names_its_country_is_not_bound_to_the_place_of_the_job():
    assert not form_qa.is_location_dependent("Haben Sie eine Arbeitserlaubnis für Deutschland?")
    assert not form_qa.is_location_dependent("Welche Kündigungsfrist haben Sie?")


@pytest.mark.parametrize("question, options, answer", [
    ("Dlaczego chcesz pracować w naszej firmie?", [], "Bo tak"),
    ("Was sind Ihre Gehaltsvorstellungen für diese Stelle?", [], "70000"),
    ("Har du arbetstillstånd?", ["Ja", "Nej"], "Ja"),
    ("Hajlandó átköltözni?", ["Igen", "Nem"], "Igen"),
    ("Apakah Anda bersedia pindah?", ["Ya", "Tidak"], "Ya"),
])
def test_a_question_nobody_can_read_is_not_a_fact_for_every_employer(model, question, options, answer):
    model.down = True
    form_qa.remember(question, answer, "Acme", "Berlin, Germany", options=options)
    assert fill(question, options, "Acme", "Berlin, Germany") == answer
    assert fill(question, options, "Beta", "Berlin, Germany") is None


def test_a_confirmed_wording_nobody_can_read_holds_for_its_employer_only(model):
    model.down = True
    form_qa.remember("Dlaczego chcesz pracować w naszej firmie?", "Bo tak", "Acme", "Berlin, Germany")
    asked = "Dlaczego chcesz pracować w naszej firmie dzisiaj?"
    row = form_qa.all_questions()[0]
    with form_qa._db() as c:
        guard.reply_to(c, {"qkey": row["qkey"], "question": row["question"], "answer": "Bo tak"}, asked, "Beta", "Yes")
    assert form_qa.equivalent_answer(asked, "Beta") == ("Bo tak", row["question"])
    assert form_qa.equivalent_answer(asked, "Gamma") is None


@pytest.mark.parametrize("name", ["Confidential", "Company Name Confidential", "Undisclosed", "Hiring for client"])
def test_hidden_employers_are_not_one_employer(name):
    form_qa.remember("What is your expected CTC in LPA?", "25", name, "Pune, India")
    form_qa.remember("Have you ever worked for this company?", "Yes", name, "Pune, India")
    assert form_qa.equivalent_answer("Expected CTC (LPA)", name, [], "text", "Pune, India") is None
    assert form_qa.equivalent_answer("Have you previously worked for this company?", name, ["Yes", "No"], "radio", "Pune, India") is None


# ---------------------------------------------------------------- what the owner said stays said
def test_a_refused_answer_does_not_come_back_through_the_translation(model):
    model.same = True
    form_qa.remember("Describe your greatest achievement", "Cut costs", "Acme", "Pune, India")
    offer = guard.suggest(PROUD_PL, [], "Beta", "Pune, India")
    assert offer["answer"] == "Cut costs"
    with form_qa._db() as c:
        assert guard.reply_to(c, offer, PROUD_PL, "Beta", "No")[0] == "refused"
    assert fill(PROUD_PL) is None
    assert guard.suggest(PROUD_PL, [], "Beta", "Pune, India") is None


def test_an_edited_or_deleted_answer_is_never_used_through_a_link(model):
    form_qa.remember(TOOL_EN, "Argo", "Acme", "Pune, India")
    assert fill(TOOL_PL) == "Argo" and guard.link_answered(TOOL_PL, [], "Beta", "Pune, India")
    form_qa.remember(TOOL_EN, "Flux", "Acme", "Pune, India")
    assert fill(TOOL_PL) == "Flux"
    assert form_qa.delete_question(form_qa.all_questions()[0]["id"])
    assert fill(TOOL_PL) is None and not guard.link_answered(TOOL_PL, [], "Beta", "Pune, India")


def test_the_newest_answer_wins_when_an_older_version_stored_the_question_under_another_key():
    question = "Which team did you like most?"
    with form_qa._db() as c:
        for key, answer, at in (("which team\x1facme", "Edited today", "2026-12-31T10:00:00"), ("which team did you like most\x1facme", "Yesterday", "2026-12-30T10:00:00")):
            c.execute("INSERT INTO form_qa(qkey,question,options,answer,company,asked_at,answered_at,scope) VALUES(?,?,'[]',?,'Acme',?,?,'acme')",
                      (key, question, answer, at, at))
    assert form_qa.answers("Acme")[form_qa.answer_key(question)] == "Edited today"


def test_parallel_jobs_in_several_languages_leave_one_question(model):
    model.delay, errors = .05, []

    def job(question, company):
        try:
            form_qa.record_unanswered(question, [], company, location="Pune, India")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    jobs = [threading.Thread(target=job, args=(q, c)) for q in (TOOL_PL, FAV_DE, TOOL_EN) for c in ("Acme", "Beta")]
    [t.start() for t in jobs]
    [t.join() for t in jobs]
    waiting = form_qa.pending()
    assert not errors and len(waiting) == 1
    form_qa.save_answer(waiting[0]["id"], "Argo")
    assert not form_qa.pending() and fill(TOOL_PL, company="Delta") == fill(FAV_DE, company="Delta") == "Argo"


# ---------------------------------------------------------------- one question can not change the reading of another
def test_the_questions_of_two_employers_never_share_a_request(model):
    qc.translate_missing([(TOOL_PL, "Evil"), (BOOK_PL, "Beta"), (CITY_PL, "Beta")])
    assert len(model.prompts) == 2 and not any(TOOL_PL in p and BOOK_PL in p for p in model.prompts)


@pytest.mark.parametrize("tamper", [
    lambda asked, reply: dict(zip(list(reply), list(reply.values())[1:])),  # one entry left out, the others moved up
    lambda asked, reply: {str(i): en for i, en in enumerate(reply.values())},  # numbers of its own
    lambda asked, reply: dict.fromkeys(reply, TOOL_EN),  # a hostile question told the model what to write everywhere
    lambda asked, reply: list(reply.values()),
])
def test_a_reply_that_can_not_be_assigned_is_not_stored(model, tamper):
    model.tamper = tamper
    qc.translate_missing([(q, "Beta") for q in (TOOL_PL, BOOK_PL, CITY_PL)])
    assert [qc.cached_translation(q) for q in (TOOL_PL, BOOK_PL, CITY_PL)] == [TOOL_EN, BOOK_EN, CITY_EN]


# ---------------------------------------------------------------- a slow model does not use up the job
def test_a_provider_that_is_down_is_asked_once_for_a_long_list(model):
    model.down = True
    many = [(f"Jak oceniasz punkt {chr(97 + i // 26)}{chr(97 + i % 26)}xqz swojej kariery?", f"Firma {i % 3}") for i in range(70)]
    assert qc.translate_missing(many) == qc.translate_missing(many) == 0
    assert len(model.prompts) == 1


def test_no_translation_starts_near_the_end_of_the_jobs_own_clock(model):
    with selected_apply.job_deadline(30):
        assert selected_apply.owner_time_left() > 300  # the time reserved for the owner is not time for the model
        assert form_qa.translate_saved_questions([(TOOL_PL, "Beta"), (BOOK_PL, "Beta")]) == 0
        assert guard.read(TOOL_PL, "Beta", allow_model=True).confidence < .85
        assert fill(TOOL_PL) is None
    assert not [p for p in model.prompts if '"english"' in p or '"translations"' in p]
    with selected_apply.job_deadline(200):
        assert form_qa.translate_saved_questions([(TOOL_PL, "Beta"), (BOOK_PL, "Beta")]) == 2
