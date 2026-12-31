"""Wrong answers found while reviewing question matching and the Master Profile answers. Synthetic data only."""
from datetime import date, timedelta

import pytest

import core
import form_qa
import llm
import master_profile_qa as mpq
from career_apply_decide import decide
from career_apply_fields import facts, intent

YN = ["Yes", "No"]


@pytest.fixture(autouse=True)
def no_profile(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {})


def answer(question, options=(), F=None, company="Beta Corp", kind=None):
    field = {"label": question, "kind": kind or ("radio" if options else "text"), "required": True,
             "options": [{"text": o, "value": o} for o in options]}
    act, value, _ = decide(field, F or {}, {"company": company, "location": "Pune, India"})
    return options[value] if act in ("choose", "select") else value if act == "fill" else None


@pytest.mark.parametrize("saved,reply,question,options", [
    ("Have you worked with us before?", "No", "Have you worked with us before?", YN),
    ("Have you worked with us?", "No", "Have you worked with us?", YN),
    ("Have you worked with Acme?", "No", "Have you worked with Acme?", YN),
    ("Do you have experience with Oracle?", "Yes", "Do you have experience with Oracle Cloud Infrastructure?", YN),
    ("Do you have experience with Azure?", "Yes", "Do you have experience with Azure Pipelines?", YN),
    ("Current state and country", "Maharashtra, India", "Current country", ()),
    ("May we contact your references?", "Yes", "May we contact your references?", YN),
    ("Can we keep your data on file?", "Yes", "Can we keep your data on file?", YN),
    ("Do you give permission to store your data?", "Yes", "Do you give permission to store your data?", YN),
    ("Do you accept SMS messages?", "Yes", "Do you accept SMS messages?", YN),
    ("Subscribe to job alerts", "Yes", "Subscribe to job alerts", YN),
    ("Are you Hispanic or Latino?", "No", "Are you Hispanic or Latino?", YN),
    ("Do you identify as LGBTQ?", "No", "Do you identify as LGBTQ?", YN),
    ("Do you need accommodations?", "No", "Do you need accommodations?", YN),
    ("Do you hold a green card?", "No", "Do you hold a green card?", YN),
    ("Are you the holder of an H1B?", "No", "Are you the holder of an H1B?", YN),
    ("Are you related to any employee?", "No", "Are you related to any employee?", YN),
    ("Are you bound by a non-solicitation clause?", "No", "Are you bound by a non-solicitation clause?", YN),
    ("What is the minimum hourly amount you would accept?", "20", "What is the minimum hourly amount you would accept?", ()),
    ("I understand that false statements lead to dismissal", "Yes", "I understand that false statements lead to dismissal", YN),
])
def test_consent_status_and_employer_answers_never_reach_another_employer(saved, reply, question, options):
    form_qa.remember(saved, reply, "Acme Ltd", "Pune, India")
    assert answer(question, options) is None


def test_worked_with_a_tool_is_still_reused():
    form_qa.remember("Have you worked with Docker?", "Yes", "Acme Ltd", "Pune, India")
    assert answer("Do you have experience with Docker?", YN) == "Yes"


def candidate(**applicant):
    F = facts({"applicant": {"master_prompt": "Skills: Docker, AWS, Oracle, Helm", "location": {"city": "Pune", "country": "India"}, **applicant},
               "screening": {"work_mode": "any", "skill_years": {"docker": 2, "oracle": 3, "aws": 1}},
               "search": {"skills": ["Docker", "AWS", "Oracle", "Helm"]}})
    F["qa"] = {}
    return F


@pytest.mark.parametrize("question,options", [
    ("Do you have strong experience with AWS?", YN), ("Do you have proven experience with AWS?", YN),
    ("Do you have experience with Docker?", ["Yes, 1-2 years", "Yes, 3+ years", "No"]),
    ("Do you have experience with Docker?", ["Yes, more than 5 years", "No"]),
    ("Do you have experience with Oracle cloud services?", YN), ("Experience with Docker", []),
])
def test_recorded_skills_do_not_prove_strength_amount_or_another_product(question, options):
    assert mpq._experience_answer(question, options, candidate()) is None


@pytest.mark.parametrize("question,location,expected", [
    ("Are you comfortable working onsite 5 days a week?", "Pune", "Yes"),
    ("Are you willing to work in a hybrid setup?", "Pune", "Yes"),
    ("Are you willing to work hybrid and rotate through night shifts?", "Pune", None),
    ("Are you comfortable with hybrid work and 50% travel?", "Pune", None),
    ("Are you willing to work onsite and sign a two year bond?", "Pune", None),
    ("Are you open to attending an on-site interview tomorrow?", "Pune", None),
    ("Are you okay with a hybrid role at a lower salary?", "Pune", None),
    ("Are you willing to work onsite in our mumbai office?", "Pune", None),
    ("Are you willing to work on-site?", "", None),
])
def test_work_mode_answers_only_the_work_mode(question, location, expected):
    found = mpq._work_mode_answer(question, YN, candidate(), {"location": location})
    assert (found and found[0]) == expected


def test_notice_period_never_fills_a_start_date_from_the_work_history():
    F = {"notice_days": 30}
    assert answer("What is your desired start date?", F=F) == (date.today() + timedelta(days=30)).isoformat()
    for label in ("Start date", "Start date of your current job", "Education start date"):
        assert answer(label, F=F) is None
    assert answer("Start date of your previous job", F={"earliest_start_date": "2099-01-01"}) is None


def test_listed_skill_without_a_duration_answers_a_plain_yes_no():
    F = candidate()
    assert answer("Do you have hands on experience in Helm?", YN, F) == "Yes"
    assert answer("Do you have experience with Helm and Podman?", YN, F) is None
    assert answer("How many years of experience do you have with Helm?", F=F) is None


def test_intents_that_hid_a_stored_fact():
    text = lambda q: intent({"kind": "text", "label": q})
    assert text("Are you 18 years of age or older?") == "adult"
    assert text("What is your age?") == "demographic"
    assert text("Will you require sponsorship to work in India?") == "sponsorship"
    assert text("Are you authorized to work in India?") == "work_auth"
    assert text("Describe how you trace a slow request") != "demographic"
    assert text("Outline your practical experience with Kubernetes, OpenStack or Ceph") is None


def test_own_words_promise_keeps_model_text_out(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "available", lambda c=None: (True, ""))
    monkeypatch.setattr(llm, "cfg", lambda *a, **k: {"provider": "openai"})
    monkeypatch.setattr(mpq, "answer_questions", lambda qs, **k: calls.append(qs) or [
        {"id": "q0", "status": "answered", "answer": "I run Docker hosts."}])
    F = candidate()
    question = "Describe a hard problem you solved"
    promise = ("During this application process I agree to use only my own words. I understand that plagiarism, the use of AI "
               "or other generated content will disqualify my application.")
    form_qa.remember(promise, "Yes", "Acme Ltd")
    F["qa"] = form_qa.answers("Acme Ltd")
    assert mpq.make_master_asker(F, {"company": "Acme Ltd"})(question, [], "textarea") is None and not calls
    F["qa"] = form_qa.answers("Beta Corp")
    assert mpq.make_master_asker(F, {"company": "Beta Corp"})(question, [], "textarea") == "I run Docker hosts."


def test_model_check_cannot_answer_an_open_question_with_yes(monkeypatch):
    monkeypatch.setattr(form_qa, "_smart_profile", lambda: {"smart_answers": {}})
    monkeypatch.setattr(form_qa, "_index_missing", lambda *a: None)
    import smart_memory
    monkeypatch.setattr(smart_memory, "search_similar", lambda *a, **k: [])
    monkeypatch.setattr(form_qa, "_model_picks", lambda q, c: 0)
    form_qa.remember("Do you play a musical instrument?", "Yes", "Acme Ltd")
    assert form_qa.semantic_match("Which musical instrument do you play?", "Beta Corp", allow_model=True) is None


@pytest.mark.parametrize("saved,reply,question,options,expected", [
    ("What is your notice period in days?", "30", "How many days of notice do you have to serve?", (), "30"),
    ("How many years of experience do you have with Terraform?", "4", "Number of years you have used Terraform", (), "4"),
    ("How many years of experience do you have with Kubernetes?", "2", "Yrs of exp in K8s?", (), "2"),
    ("How many years of experience do you have with Docker?", "3", "Wie viele Jahre Erfahrung haben Sie mit Docker?", (), "3"),
    ("Do you have a valid driving licence?", "Yes", "Czy posiada Pan/Pani ważne prawo jazdy?", ["Tak", "Nie"], "Tak"),
    ("Do you have a valid driving licence?", "No", "Avez vous le permis de conduire valide", (), "Non"),
    ("Do you have a valid driving licence?", "Yes", "Do you currently hold a valid driver's license?", YN, "Yes"),
    ("What is your current city?", "Pune", "Which city do you currently live in?", (), "Pune"),
    ("What is your highest level of education?", "Bachelor's degree", "Highest qualification attained", ["Diploma", "Bachelor's degree"], "Bachelor's degree"),
    ("What is your earliest start date?", "2099-03-15", "Earliest start date (MM/DD/YYYY)", (), "03/15/2099"),
])
def test_typos_abbreviations_languages_and_fixed_facts_reuse_the_saved_answer(saved, reply, question, options, expected):
    form_qa.remember(saved, reply, "Acme Ltd", "Pune, India")
    assert answer(question, options) == expected


@pytest.mark.parametrize("saved,reply,question,options", [
    ("Do you have experience with Docker?", "Yes", "Do you have experience with Docker?", ["Yes, 1-2 years", "Yes, 3-5 years", "No"]),
    ("What is your current city?", "Pune", "What is your city of birth?", ()),
    ("What is your current city?", "Pune", "What is your preferred city?", ()),
    ("University name", "Example Institute", "High school name", ()),
    ("What is your notice period in days?", "30", "What is your notice period in weeks?", ()),
    ("Do you have a valid driving licence?", "Yes", "Do you have a valid pilot licence?", YN),
    ("What is your earliest start date?", "03/04/2099", "Earliest start date (DD.MM.YYYY)", ()),
    ("AWSの使用経験はありますか？", "はい", "AWSの認定資格はありますか？", ["はい", "いいえ"]),
])
def test_close_but_different_questions_stay_open(saved, reply, question, options):
    form_qa.remember(saved, reply, "Beta Corp", "Pune, India")
    F = {"qa": form_qa.answers("Beta Corp", location="Pune, India")}
    assert answer(question, options, F) is None


def test_foreign_question_keeps_its_own_key_and_bilingual_keys_do_not_change():
    assert form_qa.key("AWSの使用経験はありますか？") != form_qa.key("AWSの認定資格はありますか？")
    assert len(form_qa.key("आपकी नोटिस अवधि")) >= 3  # was empty, so such a question was never saved at all
    assert form_qa.key("日本での就労資格はありますか？Are you authorized to work in Japan? *") == "are you authorized to work in japan"


def test_notice_options_in_an_unknown_unit_are_not_read_as_days():
    from career_apply_fields import parse_days
    assert parse_days("3 Monate") is None and parse_days("30") == 30 and parse_days("Less than 15") == 15
    assert answer("Kündigungsfrist", ["Sofort verfügbar", "1 Monat", "3 Monate"], {"notice_days": 30}) == "1 Monat"
    assert answer("Notice period in weeks", F={"notice_days": 28}) == "4"
    assert answer("Notice period in weeks", F={"notice_days": 30}) is None


@pytest.mark.parametrize("question, expected", [
    ("Do you lack authorization to work in India?", "No"),  # changed on purpose: the turned question is understood now, and "No" is true
    ("Is your spouse authorized to work in India?", None),
])
def test_work_rights_are_not_turned_around_or_given_for_someone_else(question, expected):
    F = facts({"applicant": {"location": {"country": "India"}, "work_authorization": {"India": "Yes"}}})
    assert answer(question, YN, F) == expected


def test_naukri_months_question_is_not_answered_with_years():
    from naukri_questions import _decide
    field = {"label": "How many months of experience do you have with Docker?", "kind": "text", "required": True, "options": []}
    found = _decide(field, {"skill_years": {"docker": 3}}, {"company": "Beta Corp"}, None)
    assert found is None or found[1] == "36"


def test_model_check_respects_words_that_change_the_question(monkeypatch):
    monkeypatch.setattr(form_qa, "_smart_profile", lambda: {"smart_answers": {}})
    monkeypatch.setattr(form_qa, "_index_missing", lambda *a: None)
    import smart_memory
    monkeypatch.setattr(smart_memory, "search_similar", lambda *a, **k: [])
    monkeypatch.setattr(form_qa, "_model_picks", lambda q, c: 0)
    form_qa.remember("Do you own a laptop?", "Yes", "Acme Ltd")
    form_qa.remember("Can you attend training on two days?", "Yes", "Acme Ltd")
    form_qa.remember("What is your father's name?", "Ravi Sample", "Acme Ltd")
    for question in ("Do you need a laptop?", "Can you attend training on four days?", "What is your mother's name?"):
        assert form_qa.semantic_match(question, "Beta Corp", allow_model=True) is None
