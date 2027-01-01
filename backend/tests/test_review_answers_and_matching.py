"""Defects found when reviewing the master profile and question matching work. Synthetic people and employers only."""
import json

import pytest

import core
import form_qa
import llm
import master_profile_qa as qa
from career_apply_decide import decide

YN = ("Yes", "No")
F = {"adult": True, "country": "India", "city": "Pune", "work_auth": True, "sponsorship": False, "notice_days": 30,
     "skill_years": {"docker": 3}, "past_employers": ["Sample Systems"], "company": "Sample Systems"}


def answered(question, options=YN, facts=None, company="Beta Corp"):
    d = {"label": question, "kind": "radio" if options else "text", "required": True, "group": "",
         "options": [{"text": x, "value": x} for x in options]}
    act, value, _ = decide(d, dict(F if facts is None else facts), {"company": company, "location": "Pune, India"})
    return options[value] if act in ("choose", "select") else value if act == "fill" else None


@pytest.fixture(autouse=True)
def no_profile(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {})


# ---------------------------------------------------------------- facts must cover the whole question
@pytest.mark.parametrize("question", [
    "Are you over 18 and legally authorized to work in the United States?",
    "Are you at least 18 years old and eligible to work in the UK without sponsorship?",
    "Are you at least 18 years of age and willing to relocate to Berlin?",
    "Are you over 18 years of age and hold a valid driving licence?",
    "I confirm I am over 18 and have no criminal convictions",
    "I confirm that I am 18 years or older and I accept the terms",
    "Are you under 18 years of age?",
    "Are you 18 years or younger?",
])
def test_the_18_plus_fact_never_says_yes_to_a_second_or_opposite_question(question):
    assert answered(question) != "Yes"


@pytest.mark.parametrize("question", [
    "Are you 18 years of age or older?", "Are you at least 18 years old?", "Are you 18+?", "Are you over the age of 18?",
    "I confirm that I am 18 years or older",
])
def test_plain_18_plus_questions_are_still_answered(question):
    assert answered(question) == "Yes"


@pytest.mark.parametrize("question", [
    "Have you worked for a competitor in the past?", "Have you been employed by a government agency before?",
    "Have you worked at a startup before?", "Have you worked for the Government in the past?", "Are you an ex-military employee?",
])
def test_a_kind_of_employer_is_not_ruled_out_by_the_list_of_past_employers(question):
    assert answered(question) is None


def test_named_former_employers_are_still_answered():
    assert answered("Are you an ex-Beta employee?") == "No"
    assert answered("Have you worked for Gamma Corp in the past?") == "No"
    assert answered("Have you worked for Sample Systems in the past?") == "Yes"


def test_negated_sponsorship_question_is_not_answered_the_wrong_way_round():
    assert answered("Do you not require sponsorship to work in India?") == "Yes"
    assert answered("Do you require sponsorship to work in India?") == "No"


def test_when_can_you_start_is_not_a_bare_number():
    assert answered("When can you start?", ()) == "In 30 days"
    assert answered("When can you start?", (), dict(F, notice_days=0)) == "Immediately"
    assert answered("Notice period in days", ()) == "30"


# ---------------------------------------------------------------- saved answers
def test_an_experience_question_does_not_crash_next_to_other_saved_answers():
    for question, answer in (("Are you 18 years of age or older?", "Yes"), ("What is your desired start date?", "2099-01-05"),
                             ("Salutation", "Mr."), ("Experience with Ansible", "Yes")):
        form_qa.remember(question, answer, "Acme Ltd")
    assert answered("Do you have experience with Ansible?") == "Yes"
    assert answered("Do you have experience with Puppet?") is None


def test_a_newer_no_about_one_skill_wins_over_an_older_combined_yes(monkeypatch):
    clock = iter(f"2030-01-01T00:00:{i:02d}+00:00" for i in range(60))
    monkeypatch.setattr(core, "now_iso", lambda: next(clock))
    form_qa.remember("Do you have experience with Puppet and Chef?", "Yes", "Acme Ltd")
    assert answered("Do you have experience with Chef?") == "Yes"
    form_qa.remember("Do you have experience with Chef?", "No", "Gamma")
    assert answered("Experience with Chef and Puppet. *", company="Delta") == "Yes"  # the very same statement
    assert answered("Do you have experience with Chef?", company="Delta") == "No"
    form_qa.remember("Do you have experience with Salt?", "Yes", "Gamma")
    assert answered("Do you have experience with Chef and Salt?", company="Delta") is None


def test_a_conviction_answer_is_a_legal_declaration_of_one_employer():
    form_qa.remember("Have you ever been convicted of a felony?", "No", "Acme Ltd")
    assert answered("Have you ever been convicted of a felony?") is None


@pytest.mark.parametrize("answer,options,index", [
    ("Bachelor's degree", ("High School", "Bachelors", "Masters"), 1), ("Bachelor\u2019s", ("Bachelor", "Master"), 0),
    ("Bachelor's degree", ("Bachelor of Technology", "Bachelor of Arts"), None), ("Master's degree", ("Bachelors", "Postgraduate"), None),
])
def test_a_degree_level_matches_its_short_option_only(answer, options, index):
    from career_apply_decide import match_option
    assert match_option([{"text": o} for o in options], answer) == index


# ---------------------------------------------------------------- model answers
BLOB = "Docker: 3 years\nMigrated 4 services to EKS with Terraform at Sample Systems.\nI use Kubernetes daily."


def check(question, answer, quote="Migrated 4 services to EKS with Terraform", options=(), multi=False, job=None):
    item = {"id": "a", "status": "answered", "mode": "mapped" if options else "synthesized", "answer": answer,
            "confidence": .97, "source_quote": quote, "missing_reason": ""}
    out = qa.validate_qa_reply({"answers": [item]}, [{"id": "a", "question": question, "options": list(options), "multi": multi}],
                               BLOB, job)[0]
    return out["answer"] if out["status"] == "answered" else None


def test_yes_about_an_unknown_skill_is_refused_even_with_a_true_quote():
    assert check("Strong experience with Rust", "Yes", options=YN) is None
    assert check("Do you have experience with Rust?", "Yes, I have used it at work.") is None
    k8s = "I use Kubernetes daily."
    assert check("Do you have experience with Kubernetes?", "Yes", k8s, YN) == "Yes" and check("Do you have experience with K8s and Terraform?", "Yes", k8s, YN) == "Yes"
    # The model points to another true line: the answer is proven from the profile itself ("I use Kubernetes daily."), never from the quote.
    assert check("Do you have experience with Kubernetes?", "Yes", options=YN) == "Yes" and check("Do you have experience with Helm?", "Yes", options=YN) is None
    assert check("Strong experience with Kubernetes", "Yes", k8s, YN) is None  # how strong is his to say


def test_a_written_answer_with_a_claim_the_profile_does_not_contain_is_asked():
    job = {"company": "Beta Corp", "title": "SRE", "description": "You will run Istio and Kafka."}
    good = "I migrated 4 services to EKS with Terraform."
    assert check("Describe a project", f"{good} I also deployed Istio with Helm.", job=job) is None and check("Describe a project", good, job=job) == good
    assert check("Do you meet our requirement of 7+ years?", "I have 7 years of experience.", job=job) is None
    assert check("Describe your Docker work", "I have 4 years of experience with Docker.", "Docker: 3 years") is None  # 4 is a number of services
    assert check("Describe your Docker work", "I have 3 years of experience with Docker.", "Docker: 3 years")
    assert check("Why Beta Corp?", f"{good} I want to bring this to Beta Corp.", job=job).endswith("Beta Corp.")
    for claim in ("I'm part of the team that built CI/CD for EKS.", "I use Infrastructure as Code (IaC) with Terraform."):
        assert check("Describe your work", claim, job=job) is None  # no line says so
    assert check("Describe a project", f"{good} I used Datadog too.", job=job) is None
    assert check("Have you used Kafka?", "I have not used Kafka.", job=job) is None  # a No needs a line that says no


def test_only_tools_from_the_profile_are_ticked():
    tools = ("Ceph", "Kubernetes", "Terraform", "Juju")
    question = "Which technologies do you have experience with?"
    assert check(question, ["Kubernetes", "Terraform"], "I use Kubernetes daily.", tools, True) == ["Kubernetes", "Terraform"]
    assert check(question, ["Kubernetes", "Ceph", "Terraform"], "I use Kubernetes daily.", tools, True) is None
    assert check(question, ["Ceph"], options=tools, multi=True) is None


CFG = {"provider": "openai", "model": "example", "timeout_sec": 5}
PROFILE = {"applicant": {"name": "Asha Sample", "master_prompt": BLOB, "location": {"city": "Pune", "country": "India"}},
           "experience": {"current_title": "Engineer"}}


def test_a_reply_that_is_not_json_only_costs_the_questions_that_caused_it(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    questions = [{"id": f"q{i}", "question": f"Describe a project you are proud of, part {'one two three four'.split()[i]}",
                  "kind": "textarea"} for i in range(4)]
    calls = []

    def chat(prompt, c, **kw):
        ids = [q["id"] for q in json.loads(prompt.rsplit("INSTRUCTIONS):\n", 1)[1])]
        calls.append(ids)
        if "q2" in ids:
            raise llm.LLMError("no JSON in model reply: 'Sorry'", transient=True)
        return {"answers": [{"id": i, "status": "answered", "mode": "synthesized", "answer": "I migrated 4 services to EKS.",
                             "confidence": .9, "source_quote": "Migrated 4 services to EKS", "missing_reason": ""} for i in ids]}

    monkeypatch.setattr(llm, "chat_json", chat)
    out = qa.answer_questions(questions, profile=PROFILE, cfg=CFG)
    assert [o["status"] for o in out] == ["answered", "answered", "needs_user", "answered"]
    assert len(calls) <= 7

    def limited(*a, **k):
        calls.append("limited")
        raise llm.LLMError("HTTPError 429", status=429, transient=True)

    calls.clear()
    monkeypatch.setattr(llm, "chat_json", limited)
    assert {o["status"] for o in qa.answer_questions(questions, profile=PROFILE, cfg=CFG)} == {"needs_user"}
    assert calls == ["limited"]  # a rate limit is not retried question by question


def test_one_question_answered_without_the_wrapper_is_read(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {
        "id": "q0", "status": "answered", "mode": "synthesized", "answer": "I migrated 4 services to EKS.", "confidence": .9,
        "source_quote": "Migrated 4 services to EKS", "missing_reason": ""})
    out = qa.answer_questions([{"id": "q0", "question": "Describe a project you are proud of", "kind": "textarea"}],
                              profile=PROFILE, cfg=CFG)
    assert out[0]["status"] == "answered"


def test_generation_without_json_still_gives_a_draft_and_a_provider_error_does_not(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))

    def fail(message, **kw):
        def chat(*a, **k):
            raise llm.LLMError(message, **kw)
        return chat

    monkeypatch.setattr(llm, "chat_json", fail("no JSON in model reply: 'Sure!'", transient=True))
    draft = qa.generate_master_prompt(PROFILE, resume_text="Migrated 4 services to EKS with Terraform.", cfg=CFG)
    assert "Migrated 4 services to EKS" in draft["master_prompt"]
    monkeypatch.setattr(llm, "chat_json", fail("HTTPError 401", status=401))
    with pytest.raises(llm.LLMError):
        qa.generate_master_prompt(PROFILE, resume_text="Migrated 4 services.", cfg=CFG)
