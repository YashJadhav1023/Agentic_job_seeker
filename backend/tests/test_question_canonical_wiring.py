"""question_canonical inside the running app: every path that answers or asks reads a question the same way, asks the
translation model at most once, and never lets another language slip past the rules for sensitive questions."""
import json

import pytest

import core
import form_qa
import llm
import master_profile_qa
import question_canonical as qc
import question_english
import question_own_employer as own
from career_apply_decide import decide
from career_apply_fields import facts as profile_facts

PROFILE = {"applicant": {"master_prompt": "I work with Docker and Kubernetes on Linux servers every day."},
           "smart_answers": {"enabled": True},
           "llm": {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"}}
ENGLISH = {
    "Quel est votre outil de déploiement favori ?": "What is your favourite deployment tool?",
    "Welche Schichtmodelle kennen Sie aus der Praxis?": "Which shift models do you know from practice?",
    "Proszę opisać swoje największe osiągnięcie": "Please describe your greatest achievement",
}
ACHIEVED_PL = "Proszę opisać swoje największe osiągnięcie"


@pytest.fixture
def model(monkeypatch):
    """Records every prompt; translates the questions above; `answers` are the replies of the Master Profile model."""
    class Model:
        prompts, answers, down = [], {}, False

        def translations(self):
            return [p for p in self.prompts if '"english"' in p or '"translations"' in p]

        def chat_json(self, prompt, *a, **k):
            self.prompts.append(prompt)
            if self.down:
                raise llm.LLMError("timed out")
            if '"translations"' in prompt:
                known = {qc._clean(q): en for q, en in ENGLISH.items()}
                asked = json.loads(prompt[prompt.rindex("Questions: ") + 11:])
                return {"translations": {i: known.get(q, "") for i, q in asked.items()}}
            if '"english"' in prompt:
                return {"english": next((en for q, en in ENGLISH.items() if repr(qc._clean(q)) in prompt), "")}
            if '"match"' in prompt:
                return {"match": -1}
            return {"answers": [dict(id=i, status="answered", mode="direct", confidence=.97, missing_reason="", **a)
                                for i, a in self.answers.items()]}
    m = Model()
    m.prompts, m.answers = [], {}
    monkeypatch.setattr(core, "load_profile", lambda *a, **k: json.loads(json.dumps(PROFILE)))
    monkeypatch.setattr(llm, "available", lambda *a, **k: (True, ""))
    monkeypatch.setattr(llm, "chat_json", m.chat_json)
    qc._LEARNED.clear()
    return m


def fill(label, options=(), company="Beta", location="Pune, India", ask=lambda *a: None, kind=""):
    opts = [{"text": o, "value": o} for o in options]
    F = profile_facts(core.load_profile())
    F["qa"] = form_qa.answers(company=company, location=location)
    d = {"label": label, "kind": kind or ("radio" if opts else "text"), "required": True, "options": opts}
    act, value, _ = decide(d, F, {"company": company, "location": location}, ask)
    return options[value] if act in ("choose", "select") else value if act == "fill" else None


# ---------------------------------------------------------------- translation: once, together, only when needed
def test_an_english_or_locally_known_question_is_never_sent_for_translation(model):
    form_qa.remember("What is your notice period in days?", "30", "Acme", "Pune, India")
    assert fill("Notice period (days)") == "30"
    assert fill("Okres wypowiedzenia w dniach") == "30"
    assert fill("Which cloud certifications do you plan next year?") is None
    assert not model.translations()


def test_the_questions_of_a_page_are_translated_in_one_request_and_only_once(model):
    from career_apply_browser import _read_foreign_labels
    page = [{"label": q, "kind": "text", "value": ""} for q in [*ENGLISH, "Vorname", "First name"]]
    _read_foreign_labels(page, {"company": "Beta"})
    assert len(model.translations()) == 1 and "Vorname" not in model.prompts[0]
    for q in ENGLISH:
        assert qc.cached_translation(q) == ENGLISH[q]
        fill(q)
        assert question_english.english(q, allow_model=True) == ENGLISH[q]  # the display uses the same translation
    _read_foreign_labels(page, {"company": "Beta"})
    assert len(model.translations()) == 1


def test_a_failed_translation_is_not_repeated_for_every_question(model):
    model.down = True
    pairs = [(q, "Beta") for q in ENGLISH]
    assert qc.translate_missing(pairs) == 0 and qc.translate_missing(pairs) == 0
    for q in ENGLISH:
        assert qc.canonical(q, (), {"allow_model": True}).usable is False
    assert len(model.prompts) == 1


def test_translation_stops_at_its_time_limit(model):
    assert qc.translate_missing([(q, "") for q in ENGLISH], seconds=0) == 0
    assert not model.prompts


def test_a_job_that_is_nearly_out_of_time_does_not_wait_for_a_translation(model, monkeypatch):
    import selected_apply
    monkeypatch.setattr(selected_apply, "owner_time_left", lambda: 25.0)
    assert form_qa.translate_saved_questions([(q, "") for q in ENGLISH]) == 0 and not model.prompts
    monkeypatch.setattr(selected_apply, "owner_time_left", lambda: 300.0)
    assert form_qa.translate_saved_questions([(q, "") for q in ENGLISH]) == 3


def test_questions_saved_before_are_translated_when_they_are_first_needed(model):
    form_qa.remember(ACHIEVED_PL, "Skróciłem czas wdrożenia", "Acme", "Pune, India")
    form_qa.remember("Quel est votre outil de déploiement favori ?", "Argo", "Acme", "Pune, India")
    assert not model.prompts  # saving never waits for a model
    assert fill("What is your favourite deployment tool?") == "Argo"
    assert len(model.translations()) == 1
    assert {r["question"] for r in form_qa.all_questions()} == {ACHIEVED_PL, "Quel est votre outil de déploiement favori ?"}


def test_private_text_is_never_part_of_a_batch(model):
    qc.translate_missing([("Ihre Kennung ist max@example.com, stimmt das so?", ""), *[(q, "") for q in ENGLISH]])
    assert model.prompts and all("example.com" not in p for p in model.prompts)


# ---------------------------------------------------------------- the answering model and other languages
@pytest.mark.parametrize("question, options", [
    ("Haben Sie eine gültige Arbeitserlaubnis für Deutschland?", ["Ja", "Nein"]),
    ("Czy wyrażasz zgodę na przetwarzanie danych osobowych?", ["Tak", "Nie"]),
    ("¿Tiene alguna discapacidad?", ["Sí", "No"]),
    ("Çalışma izniniz var mı?", ["Evet", "Hayır"]),
    ("Do you require visa sponsership?", ["Yes", "No"]),
])
def test_a_sensitive_question_in_another_language_or_with_a_typo_never_reaches_the_answering_model(model, question, options):
    model.answers = {"0": {"answer": options[0], "source_quote": "I work with Docker and Kubernetes on Linux servers every day."}}
    out = master_profile_qa.answer_questions([{"question": question, "kind": "radio", "options": options}],
                                             profile=PROFILE, job={"company": "Beta"})[0]
    assert out["status"] != "answered"
    assert len(model.prompts) == len(model.translations())


def test_a_foreign_choice_is_answered_with_the_choice_of_the_form(model):
    form_qa.remember("Do you have a valid passport?", "Yes", "Acme", "Pune, India")
    out = master_profile_qa.answer_questions(
        [{"id": "a", "question": "Haben Sie einen gültigen Reisepass?", "kind": "radio", "options": ["Nein", "Ja"]},
         {"id": "b", "question": "Czy posiadasz ważny paszport?", "kind": "text"}], profile=PROFILE, job={"company": "Beta"})
    assert [(o["id"], o["status"], o["answer"]) for o in out] == [("a", "answered", "Ja"), ("b", "answered", "Tak")]


def test_english_prose_is_never_written_into_a_form_in_another_language(model):
    model.answers = {"0": {"answer": "I work with Docker and Kubernetes on Linux servers every day.",
                           "source_quote": "I work with Docker and Kubernetes on Linux servers every day."}}
    q = {"question": ACHIEVED_PL, "kind": "textarea"}
    assert master_profile_qa.answer_questions([q], profile=PROFILE, job={"company": "Beta"})[0]["status"] != "answered"
    asked = []
    assert fill(ACHIEVED_PL, ask=lambda *a: asked.append(a[0]) or "I work with Docker and Kubernetes on Linux servers every day.") is None
    assert all(a == ENGLISH[ACHIEVED_PL] for a in asked)  # the rules of the asker see English, never the foreign text


# ---------------------------------------------------------------- questions that stay with one employer
@pytest.mark.parametrize("a, b", [
    ("Are you legally authorized to work in Canada?", "Do you have the legal right to work in Canada?"),
    ("Will you now or in the future require visa sponsorship?", "Do you need visa sponsorship now, or will you need it in the future?"),
    ("Expected CTC in INR per year", "What is your expected annual CTC in INR?"),
    ("Current CTC (LPA)", "What is your current CTC in lakhs per annum INR?"),
    ("Are you willing to relocate to Bangalore?", "Would you be open to relocating to Bengaluru?"),
])
def test_the_same_closed_form(a, b):
    assert own.form(a) == own.form(b) is not None


@pytest.mark.parametrize("a, b", [
    ("Are you legally authorized to work in Canada?", "Are you legally authorized to work in Germany?"),
    ("Are you legally authorized to work in Canada?", "Are you authorized to work in Canada without sponsorship?"),
    ("Are you legally authorized to work in Canada?", "Is your spouse authorized to work in Canada?"),
    ("Are you legally authorized to work in Canada?", "Are you not authorized to work in Canada?"),
    ("Are you legally authorized to work in Canada?", "Do you have a valid work permit for Canada?"),
    ("Are you authorized to work in Canada?", "Are you authorized to work in Canada or Germany?"),
    ("Will you now or in the future require visa sponsorship?", "Do you currently require visa sponsorship?"),
    ("Expected CTC in INR per year", "Expected CTC in INR per month"),
    ("Expected CTC in INR per year", "Current CTC in INR per year"),
    ("Expected CTC in INR per year", "Expected CTC in lakhs INR per year"),
    ("Expected salary in EUR per year gross", "Expected salary in EUR per year net"),
    ("Expected salary in EUR per year", "Expected salary in USD per year"),
    ("Expected salary in EUR", "Expected salary"),
    ("Current CTC in LPA", "Current fixed CTC in LPA"),
    ("Are you willing to relocate to Pune?", "Are you willing to relocate to Pune at your own cost?"),
    ("Are you willing to relocate to Pune?", "Are you willing to relocate to Pune or Mumbai?"),
    ("Are you willing to work night shifts?", "Are you willing to work rotational shifts?"),
    ("Are you willing to work night shifts?", "Are you unwilling to work night shifts?"),
    ("Are you open to working from the office 5 days a week?", "Are you open to working from the office 3 days a week?"),
    ("What is your gender?", "What is your gender at birth?"),
])
def test_a_different_question_never_has_the_same_form(a, b):
    assert own.form(a) != own.form(b) or own.form(a) is None


def test_consent_has_no_form():
    for text in ("I agree to the privacy policy", "Do you consent to a background check?", "I accept the terms", "I certify that my answers are true"):
        assert own.form(text) is None


def test_an_answer_of_one_employer_is_not_used_for_another_or_another_country(model):
    form_qa.remember("Will you now or in the future require visa sponsorship?", "No", "Acme", "Pune, India", options=["Yes", "No"])
    again = "Do you need visa sponsorship now, or will you need it in the future?"
    assert fill(again, ["Yes", "No"], company="Acme") == "No"
    assert fill(again, ["Yes", "No"], company="Beta") is None
    assert fill(again, ["Yes", "No"], company="Acme", location="Berlin, Germany") is None


def test_the_country_of_the_job_counts_in_both_wordings(model):
    form_qa.remember("Are you willing to relocate to Hyderabad?", "Yes", "Acme", "Pune, India", options=["Yes", "No"])
    moved = "Would you be willing to move to Hyderabad for this role?"
    assert fill(moved, ["Yes", "No"], company="Acme") == "Yes"
    assert fill(moved, ["Yes", "No"], company="Acme", location="Berlin, Germany") is None
    assert fill("Would you be willing to move to Hyderabad at your own expense?", ["Yes", "No"], company="Acme") is None


def test_a_question_about_the_total_is_stored_as_asked_and_not_as_a_skill(model):
    asked = "What is your total work experience in years?"
    form_qa.remember(asked, "5", "Acme", "Pune, India")
    assert form_qa.all_questions()[0]["question"] == asked
    assert fill("How many years of total work experience do you have?") == "5"
    form_qa.remember("What is your Docker experience in years?", "3", "Acme", "Pune, India")
    assert fill("How many years have you been using Docker professionally?") == "3"


@pytest.mark.parametrize("unit", ["weeks", "days", "hours", "months"])
def test_saved_years_never_answer_another_unit_in_the_naukri_chat(model, unit):
    import naukri_questions
    form_qa.remember("How many years of experience do you have with Docker?", "3", "Acme", "Pune, India")
    F = profile_facts(core.load_profile())
    F["qa"] = form_qa.answers(company="Acme", location="Pune, India")
    d = {"label": f"How many {unit} of experience do you have with Docker?", "kind": "text", "required": True, "options": []}
    got = naukri_questions._decide(d, F, {"company": "Acme", "location": "Pune, India"}, None)
    assert got is None or unit == "months" and got[1] == "36"


def test_never_having_worked_somewhere_means_never_an_employee_but_a_yes_is_asked(model):
    asked = "Have you ever been an employee of Acme?"
    form_qa.remember("Have you previously worked for Acme?", "No", "Acme", "Pune, India")
    assert fill(asked, ["Yes", "No"], company="Acme") == "No"
    form_qa.remember("Have you previously worked for Acme?", "Yes", "Acme", "Pune, India")
    assert fill(asked, ["Yes", "No"], company="Acme") is None


def test_a_translated_consent_is_asked(model):
    form_qa.remember("I agree to the processing of my personal data.", "Yes", "Acme", "Pune, India")
    assert fill("Ich willige in die Verarbeitung meiner personenbezogenen Daten ein.", ["Ja", "Nein"], company="Acme") is None


@pytest.mark.parametrize("saved, answer, asked", [
    ("When can you start?", "2030-03-15", "When did you start your current job?"),
    ("Are you open to hybrid work?", "Yes", "Are you open to fully onsite work?"),
    ("Do you have a valid driving licence?", "Yes", "Do you have a valid forklift licence?"),
    ("Where are you currently based?", "Pune", "Where is your current employer based?"),
])
def test_a_model_that_wrongly_says_the_same_is_not_believed(model, monkeypatch, saved, answer, asked):
    form_qa.remember(saved, answer, "Acme", "Pune, India")
    monkeypatch.setattr(llm, "chat_json", lambda p, *a, **k: {"match": 0} if '"match"' in p else {})
    assert fill(asked) is None and fill(asked, company="Acme") is None


# ---------------------------------------------------------------- the reading itself
def test_a_date_format_is_kept_and_never_read_as_part_of_the_question():
    read = qc.canonical("Letzter Arbeitstag (TT.MM.JJJJ)")
    assert (read.text, read.usable) == ("Last working day (DD.MM.YYYY)", True)
    form_qa.remember("What is your last working day?", "2030-03-15", "Acme", "Pune, India")
    assert fill("Letzter Arbeitstag (TT.MM.JJJJ)", ask=None) == "15.03.2030"


@pytest.mark.parametrize("source, english, language, ok", [
    ("Czy pracujesz z Dockerem?", "Do you work with Docker?", "pl", True),
    ("Czy pracujesz z Dockerem?", "Do you work with Kubernetes?", "pl", False),
    ("Dockerの経験はありますか?", "Do you have experience with Docker?", "ja", True),
    ("Qual é o seu aviso prévio?", "What is your notice period?", "pt", True),
    ("Qual era o seu salário anterior?", "What is your salary?", "pt", False),
    ("Você aceita trabalhar à noite?", "Are you willing to work at night?", "pt", True),
    ("Hoeveel jaar werkt u al met Azure?", "How many years have you been working with Azure?", "nl", True),
    ("Welchen höchsten Abschluss haben Sie?", "What is your highest degree?", "de", True),
    ("Haben Sie bereits bei uns gearbeitet?", "Do you work with us?", "de", False),
    ("Höchstens wie viele Tage?", "How many days?", "de", False),
    ("Você aceita os termos?", "Are you interested in the role?", "pt", False),
    ("È disposto a trasferirsi a Monaco di Baviera?", "Are you willing to relocate to Munich?", "it", True),
    ("È disposto a trasferirsi a Milano?", "Are you willing to relocate to Munich?", "it", False),
])
def test_a_correct_translation_is_accepted_and_a_changed_one_is_not(source, english, language, ok):
    assert (not qc.conflicts(source, english, language)) is ok
