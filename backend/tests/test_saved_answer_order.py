"""Which source answers a question: his own words for it, a stored fact, the same question in other words, and a model
only where nobody can tell whether two questions are the same. Synthetic people, employers and models only."""
import pytest

import core
import form_qa
import llm
import master_profile_qa as mpq
import profile_promote
import review_inbox

JOB = {"url": "https://jobs.acme.example/roles/1", "company": "Acme", "location": "Pune, India"}
YN = ["Yes", "No"]


@pytest.fixture(autouse=True)
def own_db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "load_profile", lambda *a, **k: {"applicant": {"name": "Asha Rao", "master_prompt": "Asha runs Docker hosts."}})
    monkeypatch.setattr(profile_promote, "_owner_profile_path", lambda: None)
    monkeypatch.setattr(form_qa, "_smart_profile", lambda: {"smart_answers": {}})
    form_qa._LLM_CHECKS.clear()


@pytest.fixture
def model(monkeypatch):
    """A stand-in model that calls every pair the same question."""
    asked = []
    monkeypatch.setattr(llm, "available", lambda *a: (True, ""))
    monkeypatch.setattr(llm, "cfg", lambda *a: {"provider": "synthetic", "timeout_sec": 8})
    monkeypatch.setattr(llm, "chat_json", lambda prompt, *a, **k: asked.append(prompt) or {"match": 0})
    return asked


def test_a_proven_match_needs_no_model(model):
    form_qa.remember("What is your notice period in days?", "30", "Acme")
    assert form_qa.equivalent_answer("Notice period (in days)", "Beta")[0] == "30" and not model


@pytest.mark.parametrize("saved, answer, asked", [
    ("What is your current salary?", "900000", "What is your expected salary?"),
    ("Have you used Kubernetes in production?", "Yes", "Have you used Terraform in production?"),
    ("What is your work email address?", "asha@work.example", "What is your personal email address?")])
def test_a_model_is_never_asked_about_two_questions_known_to_differ(model, saved, answer, asked):
    form_qa.remember(saved, answer, "Acme", location="Pune, India")
    assert form_qa.semantic_match(asked, "Acme", location="Pune, India", allow_model=True) is None and not model


def test_a_job_that_is_nearly_out_of_time_does_not_wait_for_a_model(model, monkeypatch):
    import selected_apply
    pair = ("Which instrument do you play?", ["What instrument can you play?"])
    monkeypatch.setattr(selected_apply, "job_time_left", lambda: 25.0)
    assert form_qa._model_picks(*pair) is None and not model
    monkeypatch.setattr(selected_apply, "job_time_left", lambda: 600.0)
    assert form_qa._model_picks(*pair) == 0 and len(model) == 1  # the refusal was not remembered


def test_his_own_answer_comes_before_the_profile_and_the_model(model):
    question = "Do you have hands on experience in Docker?"
    F = {**mpq.facts({"applicant": {"master_prompt": "Skills: Docker, Helm"}, "search": {"skills": ["Docker"]}}), "qa": {form_qa.answer_key(question): "No"}}
    assert mpq.make_master_asker(F, JOB)(question, YN, "radio") in ("No", None) and not model
    assert mpq.make_master_asker({**F, "qa": {}}, JOB)(question, YN, "radio") == "Yes" and not model


@pytest.mark.parametrize("fact, answer", [(True, "Yes"), (False, "No"), (None, None)])
def test_having_a_driving_licence_is_a_fact_and_its_number_is_not(monkeypatch, fact, answer):
    monkeypatch.setattr(llm, "available", lambda *a: (False, "off"))
    F = {"driving_licence": fact, "skill_years": {}, "qa": {}}
    def local(label, options):
        found = mpq._local_answer({"id": "q0", "question": label, "kind": "radio" if options else "text", "options": options, "multi": False, "max_chars": None}, F, JOB)
        return found and found["answer"]
    assert local("Do you have a driving licence?", YN) == answer
    for other in ("Driving licence number", "Upload a copy of your driving licence", "Has your driving licence ever been suspended?", "Do you have a commercial driving licence?"):
        assert local(other, YN if other.endswith("?") else []) is None, other
    assert mpq.is_hard_gated("Do you have a driving licence?")  # never a question for a model


def test_the_review_inbox_shows_an_unclear_question_with_its_own_posting_only():
    question, context = form_qa.place({"label": "Please specify"}, JOB)
    form_qa.record_unanswered(question, [], "Acme", location=JOB["location"], job_url=JOB["url"], context=context)
    form_qa.record_unanswered("Which instrument do you play?", [], "Acme", location=JOB["location"], job_url=JOB["url"])
    rows = form_qa.pending()
    def shown(url):
        return {q["question"] for q in review_inbox._questions_for(rows, "Acme", "waiting for your answer", all_rows=rows, location=JOB["location"], urls=(url, ""))}
    assert shown(JOB["url"]) == {"Please specify", "Which instrument do you play?"}
    assert shown("https://jobs.acme.example/roles/2") == {"Which instrument do you play?"}


@pytest.mark.parametrize("saved, asked", [
    ("Have you ever worked for Acme?", "Have you ever been an employee of Acme?"), ("Wie viele Jahre Erfahrung haben Sie mit Docker?", "How many months of experience do you have with Docker?")])
def test_a_near_miss_is_asked(saved, asked):
    form_qa.remember(saved, "Yes" if "Acme" in saved else "3", "Acme")
    assert form_qa.equivalent_answer(asked, "Acme") is None


@pytest.mark.parametrize("question", [
    "Are you AWS certified?", "What are your certifications?", "Have you ever worked remotely?", "Have you ever managed a budget?", "Have you earned a master's degree?",
    "What is the largest team you have led?", "What was your role in your last project?", "Please rate your communication skills", "How do you stay up to date with new technology?",
    "What is the start date of your current job?", "Tell us your long-term goals", "What is the size of your current team?"])
def test_a_question_about_his_own_past_holds_for_every_employer(question):
    assert form_qa.is_portable(question, "Acme", "an answer")


@pytest.mark.parametrize("question", [
    "Do you certify that this is true?", "I am certified that the above is correct", "Are you certified to work in Germany?", "Do you hold the certifications we require?", "Are you a certified veteran?",
    "Have you ever worked for us?", "Have you ever worked here remotely?", "What is your daily rate?", "What is your budget for this move?", "What would you change about our team?", "What is the start date you prefer?",
    "What do you earn?", "Which project would you like to join?", "Do you live near our office?", "Tell us why you want this job", "Rate your interest in this role", "Are you up to date with our privacy policy?",
    "How much do you earn in your current team?", "Have you ever worked at Acme from home?"])
def test_a_question_about_this_employer_pay_or_a_declaration_does_not(question):
    assert not form_qa.is_portable(question, "Acme", "an answer")


@pytest.mark.parametrize("question", [
    "Father's name", "Reference 1 - Full name", "Manager's phone number", "Emergency contact number", "Name of your current project", "City of birth", "Previous company name",
    "Company name (employment 2)", "What percentage hike do you expect?", "Please state your reason for leaving your current job", "How many years of experience do you have managing people?"])
def test_a_word_of_the_profile_never_answers_another_question(monkeypatch, question):
    monkeypatch.setattr(llm, "available", lambda *a: (False, "off"))
    prof = {"applicant": {"name": "Asha Rao", "phone": "9000000001", "email": "asha@home.example", "experience_years": 3, "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}},
            "experience": {"current_company": "CloudCo", "current_title": "DevOps Engineer"}}
    result, = mpq.answer_questions([{"question": question, "kind": "text"}], profile=prof, job=JOB)
    assert not result["answer"], result
    form_qa.remember(question, "Synthetic value 7", "Acme", location=JOB["location"])
    result, = mpq.answer_questions([{"question": question, "kind": "text"}], profile=prof, job=JOB)
    assert result["answer"] in ("Synthetic value 7", "", None)  # his own words, or nothing
