"""Rules that came in when the answer, AI, account and form work was put together: more wordings of one fact, denials in his own
text, employers that share a word, matters he wants to be asked about every time. Every answer beside a trap that looks like it."""
import pytest

import answer_proof as ap
import question_meaning as qm
from career_apply_decide import decide
from career_apply_fields import facts
from master_profile_facts import pay_answer

YN = ("Yes", "No")
JOB = {"company": "Tamarind Freight Example", "title": "Planner", "location": "Pune, India", "url": "https://jobs.example.com/tamarind/7"}
ME = {
    "applicant": {"name": "Mira Solace", "current_city": "Pune", "country": "India", "education": {"branch": "Botany"}},
    "experience": {"current_company": "Harbour Bank", "current_title": "Planner", "history": [{"company": "Harbour Bank"}]},
    "screening": {"notice_period_days": 30, "willing_to_relocate": True, "willing_to_travel_percent": 20, "work_mode": "remote", "driving_licence": True,
                  "last_working_day": "2099-03-31"},
    "answer_rules": {"worked_at_company_before": False, "other_job_offers": True, "interview_on_working_days": True, "other_paid_work": False,
                     "restrictive_agreement": False, "fixed_term_contract": None},
}


def say(question, options=(), profile=ME, job=JOB, kind=None, **more):
    d = {"kind": kind or ("radio" if options else "text"), "type": "", "label": question, "required": True, "need": "yes",
         "options": [{"text": o, "value": o} for o in options], **more}
    act, value, _ = decide(d, {**facts(profile), "qa": {}, "qa_context": {}}, job)
    return options[value] if act in ("choose", "select") else str(value) if act == "fill" else None


@pytest.mark.parametrize("question, options, answer", [
    ("Could you move to a different town if we hire you?", YN, "Yes"), ("Can you move to another country if we hire you?", YN, None),
    ("How much time would you need before you could start with us (in days)?", (), "30"), ("How long is your notice period in weeks?", (), None),
    ("What share of travel is acceptable for you (in %)?", (), "20"), ("How much travel does this job have?", (), None),
    ("Do you hold a car licence?", YN, "Yes"), ("Do you own a car?", YN, None),
    ("Would you like to work remotely?", YN, "Yes"), ("Would you like to work from our office?", YN, None),
    ("What did you major in?", (), "Botany"), ("Which subject did you teach?", (), None),
    ("Which company are you employed by at the moment?", (), "Harbour Bank"), ("Which company do you admire?", (), None),
    ("Which way of working do you prefer?", ("Remote", "Hybrid", "On-site"), "Remote"),
    ("Have you received an offer from another employer?", YN, "Yes"), ("Have you received an offer from us?", YN, None),
    ("Would you be free for an interview on a weekday?", YN, "Yes"), ("Would you be free for an interview on a weekday at 6 am?", YN, None),
    ("Do you have any other paid work or directorships?", YN, "No"),
    ("Have you entered into a non-compete agreement that is still valid?", YN, "No"), ("Have you signed our confidentiality agreement?", YN, None),
])
def test_one_fact_in_other_words_and_the_question_that_only_looks_like_it(question, options, answer):
    assert say(question, options) == answer


def test_two_banks_are_two_employers_but_a_shared_name_is_not_settled():
    assert qm._same_company("Harbour Bank", "Meadow Bank") is False
    assert qm._same_company("Harbour Bank Ltd", "Harbour Bank") is True
    assert qm._same_company("Harbour Bank", "Harbour Foods") is None and qm._same_company("Tilda Harbour", "Harbour Foods") is None
    asked = "Have you previously worked for our company?"
    assert say(asked, YN, job={**JOB, "company": "Meadow Bank"}) == "No"
    assert say(asked, YN, job={**JOB, "company": "Harbour Foods"}) is None
    assert say(asked, YN, job={**JOB, "company": "Harbour Bank Ltd"}) == "Yes"


def test_an_employer_that_only_his_text_names_counts_as_his_past():
    text = "Job 1 employer: Harbour Bank\nJob 2 employer: Tamarind Freight Example\n## Standing answers\nWorked for the employer before: No"
    assert say("Have you ever worked for Tamarind Freight Example?", YN, {**ME, "applicant": {**ME["applicant"], "master_prompt": text}}) == "Yes"


def test_a_matter_he_wants_to_be_asked_about_is_asked_and_an_unknown_one_too():
    assert say("Would you accept a fixed-term contract?", YN) is None
    assert say("Would you accept a fixed-term contract?", YN, {**ME, "answer_rules": {"fixed_term_contract": True}}) == "Yes"


def test_pay_in_any_currency_is_written_as_he_wrote_it_and_never_converted():
    F = facts({"applicant": {"name": "Mira Solace", "country": "Kenya", "master_prompt": "Expected salary: KES 240000 gross per month"}})
    there = {**JOB, "location": "Nairobi, Kenya"}
    assert "240000" in pay_answer("Expected gross monthly salary (KES)", F, there) and "KES" in pay_answer("What pay do you have in mind?", F, there)
    for other in ("Expected net monthly salary (KES)", "Expected gross annual salary (KES)", "Expected gross monthly salary (USD)", "What pay does this job offer?"):
        assert pay_answer(other, F, there) is None, other
    assert pay_answer("What pay do you have in mind?", F, {**JOB, "location": "Berlin, Germany"}) is None


TEXT = """Note on tools: I have not used Terraform, Pulumi or Ansible yet.
Note on radio: I have never used Kafka in production.
Job 1 tools: I did not use Docker.
Note on banks: I have not worked in a bank.
Accounts: I reconcile 8 bank accounts every week. I file the value added tax returns.
Note on teaching: I taught basic sewing to 12 first year students in the evening school.
Note on checks: I do not hold a security clearance.
Note on rules: I have no experience with US GAAP.
Note on wards: I gave vaccinations on Fridays. I cared for children after surgery on a ward."""


@pytest.mark.parametrize("question, truth", [
    ("Do you have experience with Terraform?", "No"), ("Have you used Ansible?", "No"),
    ("Have you used Kafka?", None), ("Have you used Docker?", None),  # only "in production", only in that job
    ("Have you worked in a bank?", "No"), ("Have you reconciled bank accounts and filed value added tax returns?", "Yes"),
    ("Do you hold a security clearance?", "No"), ("Do you have experience with US GAAP?", "No"),
    ("Have you given vaccinations and cared for children after surgery?", "Yes"),
])
def test_what_he_denies_in_his_own_text_is_a_no_and_a_limited_denial_is_not(question, truth):
    asked = qm.understand({"label": question, "kind": "radio"}, JOB)
    assert ap.may_ask_model(asked, "radio")
    lines = TEXT.splitlines()
    for answer in YN:
        for quote in lines:
            proven = not ap.supports(asked, answer, quote, TEXT, list(YN))
            assert not proven or answer == truth, (question, answer, quote)
    assert (truth is None) != any(not ap.supports(asked, truth or "Yes", quote, TEXT, list(YN)) for quote in lines)


def test_how_many_people_he_taught():
    asked = qm.understand({"label": "How many students did you teach in the evening school?", "kind": "text"}, JOB)
    said = {n: ap.supports(asked, n, TEXT.splitlines()[5], TEXT) for n in ("12", "1", "13")}
    assert not said["12"] and said["1"] and said["13"]


@pytest.mark.parametrize("question", ["Are you vaccinated?", "Have you received your vaccination?", "Do you have children?", "Have you cared for your children at home?",
                                      "Would you work with us?", "Can you tell us why you left?"])
def test_private_questions_and_questions_about_the_employer_stay_with_him(question):
    asked = qm.understand({"label": question, "kind": "radio"}, JOB)
    assert not ap.may_ask_model(asked, "radio") or not asked.shape == "question" or not any(
        not ap.supports(asked, a, q, TEXT, list(YN)) for a in YN for q in TEXT.splitlines())


def test_the_preview_uses_the_same_standing_answers_as_the_form():
    import master_profile_qa
    rows = [{"id": "a", "question": "Have you received an offer from another employer?", "options": list(YN), "kind": "radio"},
            {"id": "b", "question": "Would you accept a fixed-term contract?", "options": list(YN), "kind": "radio"}]
    got = {r["id"]: r for r in master_profile_qa.answer_questions(rows, profile=ME, job=JOB)}
    assert (got["a"]["status"], got["a"]["answer"], got["a"]["source"]) == ("answered", "Yes", "rule")
    assert got["b"]["status"] != "answered"


def test_a_question_read_before_its_translation_came_is_read_again(monkeypatch):
    """A server that runs for days read the saved question once without a translation. It must not stay "not the same"."""
    import question_canonical as qc
    calls = []

    @qc.cached_reading(maxsize=8)
    def read(text):
        calls.append(text)
        return len(calls)
    assert (read("a"), read("a")) == (1, 1)
    monkeypatch.setattr(qc, "TRANSLATED", [qc.TRANSLATED[0] + 1])
    assert (read("a"), read("a")) == (2, 2)
