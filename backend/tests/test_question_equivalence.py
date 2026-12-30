"""One saved answer must serve the same question in other words, and never a different question.

CASES go through decide(), the function every form, ATS adapter and the Naukri chat use: the first question is answered
once for one (invented) employer, then the second is asked by another employer."""
from datetime import date, timedelta

import pytest

import core
import form_qa
from career_apply_decide import _ask_missing, decide
from naukri_questions import _decide as naukri_decide
from screening_answers import experience_skills, skill_presence, skill_question

YN = ("Yes", "No")
SOON = (date.today() + timedelta(days=20)).isoformat()


def field(question, options=(), kind=None, group=""):
    return {"label": question, "kind": kind or ("radio" if options else "text"), "required": True, "group": group,
            "options": [{"text": x, "value": x} for x in options]}


# saved question, saved answer, reworded question, options, expected answer
SAME = [
    ("Are you 18 years of age or older?", "Yes", "Are you at least 18 years old? *", YN, "Yes"),
    ("Are you 18 years of age or older?", "Yes", "Are you 18 or older?", YN, "Yes"),
    ("Are you over the age of 18?", "Yes", "Are you 18+?", YN, "Yes"),
    ("If extended a job offer, are you willing to submit to a detailed background check?", "Yes",
     "Are you willing to undergo a background check?", YN, "Yes"),
    ("Are you willing to complete a background verification?", "Yes",
     "Would you be willing to submit to a background check if hired?*", YN, "Yes"),
    ("Salutation", "Mr.", "Title", ("Miss", "Mr", "Mrs", "Ms"), "Mr"),
    ("Title", "Mr.", "Title | No selection", ("Miss", "Mr.", "Mrs.", "Ms.", "Mx."), "Mr."),
    ("What is your last working date?*", "15 March 2030", "Last working day", (), "15 March 2030"),
    ("When is your last working day?", "15 March 2030",
     "What is your official last working day at your current company?", (), "15 March 2030"),
    ("What is your desired start date?*", SOON, "Earliest start date", (), SOON),
    ("Available start date", SOON, "What is your desired start date?", (), SOON),
    ("How many years of experience with Kubernetes, Docker ?", "2",
     "How many years of hands-on experience do you have with Docker and Kubernetes?", (), "2"),
    ("How many years of experience with Terraform and AKS ?", "1", "Years of experience in AKS & Terraform", (), "1"),
    ("Skill experience years: saas", "3",
     "How many years of work experience do you have with Software as a Service (SaaS)?", (), "3"),
    ("How many years of work experience do you have with Google Cloud (GCP)?", "1",
     "How many years of experience do you have in GCP?", ("0", "1", "2", "3+"), "1"),
    ("How much years of experience do you have working on Selenium? *", "0", "Selenium experience in years", (), "0"),
    ("Mention the years of experience working with Kubernetes?*", "2",
     "How many years of experience do you have in Kubernetes?", (), "2"),
    ("Experience with Docker and Kubernetes (AKS preferred). *", "Yes",
     "Do you have hands-on experience with Kubernetes and Docker?", YN, "Yes"),
    ("Experience with Docker and Kubernetes. *", "Yes", "Do you have experience with Docker?", YN, "Yes"),
    ("Strong hands-on experience with Microsoft Azure cloud services. *", "Yes",
     "Do you have experience with Azure?", YN, "Yes"),
    ("Do you have hands on experience in Terraform?*", "Yes", "Experience with Terraform", YN, "Yes"),
    ("Experience with scripting using PowerShell, Python or Bash. *", "Yes",
     "Do you have experience with Python, PowerShell or Bash scripting?", YN, "Yes"),
    ("Based out of Bangalore", "No", "Are you currently based in Bengaluru?", YN, "No"),
    ("Are you based out of Bangalore ? ✱", "No", "Do you currently live in Bangalore?", YN, "No"),
    ("Describe your homelab or any self-hosted services that you run.*", "A two node cluster.",
     "Please describe your homelab or self-hosted services you run", (), "A two node cluster."),
    ("School*", "Example Institute", "School", (), "Example Institute"),
    ("Do you have a valid driving licence?", "Yes", "Do you have a valid driving license? *", YN, "Yes"),
    ("What is your preferred programming language?*", "Python", "Preferred programming language", (), "Python"),
]

# saved question, saved answer, a DIFFERENT question that must stay unanswered, options
DIFFERENT = [
    ("Are you 18 years of age or older?", "Yes", "Are you under 18 years of age?", YN),
    ("Are you 18 years of age or older?", "Yes", "Are you at least 21 years old?", YN),
    ("Are you 18 years of age or older?", "Yes", "Are you not yet 18 years of age or older?", YN),
    ("Are you willing to undergo a background check?", "Yes", "Are you willing to undergo a drug test?", YN),
    ("Are you willing to undergo a background check?", "Yes", "Are you unwilling to undergo a background check?", YN),
    ("Are you willing to undergo a background check?", "Yes", "Do you authorize Beta to run a background check?", YN),
    ("Are you willing to undergo a background check?", "Yes", "Have you ever failed a background check?", YN),
    ("Title", "DevOps Engineer", "Title", ("Mr.", "Ms.")),
    ("Salutation", "Mr.", "Title", ()),
    ("What is your last working date?", "15 March 2030", "What is your desired start date?", ()),
    ("What is your desired start date?", "2020-01-05", "Earliest start date", ()),
    ("How many years of experience with Docker?", "2", "How many years of experience with Kubernetes?", ()),
    ("How many years of experience with Docker?", "2", "How many years of experience with Docker and Podman?", ()),
    ("How many years of experience with Java?", "2", "How many years of experience with JavaScript?", ()),
    ("How many years of experience with Kubernetes, Docker ?", "2", "How many years of experience with Kubernetes?", ()),
    ("How many years of experience with Kubernetes, Docker ?", "2",
     "How many months of experience with Kubernetes, Docker ?", ()),
    ("How many years of experience with AKS?", "1", "How many years of experience with EKS?", ()),
    ("Experience with Docker and Kubernetes. *", "Yes", "Experience with Docker, Kubernetes and Helm", YN),
    ("Experience with PowerShell, Python or Bash. *", "Yes", "Do you have experience with PowerShell?", YN),
    ("Experience with Docker", "Yes", "Strong experience with Docker", YN),
    ("Experience with Docker", "Yes", "Do you have no experience with Docker?", YN),
    ("Experience with Docker and Kubernetes. *", "No", "Do you have experience with Docker?", YN),
    ("Based out of Bangalore", "No", "Based out of Chennai", YN),
    ("Based out of Bangalore", "No", "Are you willing to relocate to Bangalore?", YN),
    ("Current Salary *", "900000", "Expected Salary *", ()),
    ("Current Salary *", "900000", "Current Salary *", ()),
    ("What are your salary expectations?*", "900000", "What are your salary expectations?", ()),
    ("Are you legally authorized to work in India?*", "Yes", "Are you legally authorized to work in the United States?", YN),
    ("Are you legally authorized to work in India?*", "Yes", "Are you legally authorized to work in Canada?", YN),
    ("Will you require sponsorship?", "No", "Will you now or in the future require visa sponsorship?", YN),
    ("I agree to the privacy policy of Acme", "Yes", "I agree to the privacy policy of Beta", YN),
    ("Do you give your consent?", "Yes", "Do you give your consent?", YN),
    ("Have you previously worked for Acme?", "No", "Have you previously worked for Beta?", YN),
    ("Which gender do you identify as?*", "Male", "What is your gender?", ("Male", "Female")),
    ("Please indicate your race or ethnicity:*", "Asian", "Race", ("Asian", "White")),
    ("Why do you want to join us?", "Your products", "Why do you want to join us?", ()),
    ("What excites you about Acme?", "The products", "What excites you about Beta?", ()),
    ("Do you have a valid driving licence?", "Yes", "Do you have a valid pilot licence?", YN),
    ("Do you have any certifications?", "Yes", "Which certifications do you have?", ()),
    ("What is your father's name?", "John Sample", "What is your mother's name?", ()),
    ("Are you available for F2F interview on 19th Dec'26?", "Yes", "Are you available for F2F interview on 26th Dec'26?", YN),
    ("Are you comfortable working in a hybrid position?", "Yes", "Are you comfortable working in a hybrid position?", YN),
    ("4,00,000 to 6,00,000 per year", "No", "4,00,000 to 6,00,000 per year", YN),
]


def answered(question, options=(), facts=None, company="Beta Corp", ask=None):
    act, value, _ = decide(field(question, options), facts or {}, {"company": company, "location": "Pune, India"}, ask)
    if act in ("choose", "select"):
        return options[value]
    return value if act == "fill" else None


def save(question, answer, company="Acme Ltd"):
    form_qa.remember(question, answer, company, "Pune, India")


@pytest.fixture(autouse=True)
def no_profile(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {})


@pytest.mark.parametrize("saved,answer,question,options,expected", SAME)
def test_reworded_question_uses_the_saved_answer_of_another_employer(saved, answer, question, options, expected):
    save(saved, answer)
    assert answered(question, options) == expected


@pytest.mark.parametrize("saved,answer,question,options", DIFFERENT)
def test_a_different_question_is_still_asked(saved, answer, question, options):
    save(saved, answer)
    assert answered(question, options) is None


def test_naukri_chat_uses_the_same_equivalence():
    save("How many years of experience with Kubernetes, Docker ?", "2")
    save("Are you 18 years of age or older?", "Yes")
    job = {"company": "Beta Corp", "location": "Pune, India"}
    assert naukri_decide(field("How many years of experience do you have in Docker and Kubernetes?"), {}, job, None)[:2] == ("fill", "2")
    assert naukri_decide(field("Are you above 18?", YN), {}, job, None)[:2] == ("choose", 0)


def test_combined_skills_use_the_lowest_recorded_duration_and_need_every_skill():
    f = {"skill_years": {"kubernetes": 1, "docker": 3, "terraform": 2}}
    assert answered("How many years of experience with Kubernetes, Docker ?", facts=f) == "1"
    assert answered("Years of experience with Docker and Terraform", ("0-1", "2-3", "4+"), f) == "2-3"
    assert answered("How many years of experience with Terraform and AKS ?", facts=f) is None
    save("Skill experience years: aks", "1")
    assert answered("How many years of experience with Terraform and AKS ?", facts={}) is None
    save("Skill experience years: terraform", "4")
    assert answered("How many years of experience with Terraform and AKS ?", facts={}) == "1"


def test_experience_statements_use_recorded_durations():
    f = {"skill_years": {"kubernetes": 1, "docker": 3, "java": 0, "python": 2}}
    assert answered("Experience with Docker and Kubernetes. *", YN, f) == "Yes"
    assert answered("Experience with Docker and Java", YN, f) == "No"
    assert answered("Experience with PowerShell, Python or Bash. *", YN, f) == "Yes"
    assert answered("Experience with Docker and Helm", YN, f) is None
    assert answered("Strong experience with Docker", YN, f) is None
    save("Experience with Ansible", "Yes")
    for skill in ("Docker", "Ansible"):  # these choices also ask how much
        assert answered(f"Do you have experience with {skill}?", ("Yes, 1-2 years", "Yes, 10+ years", "No"), f) is None


def test_current_city_answers_based_out_of_questions():
    f = {"city": "Pune", "state": "Maharashtra", "country": "India"}
    assert answered("Based out of Bangalore", facts=f) == "No"
    assert answered("Are you based out of Pune ?", YN, f) == "Yes"
    assert answered("Are you currently located in India?", YN, f) == "Yes"
    assert answered("Are you currently residing in Maharashtra?", YN, f) == "Yes"
    assert answered("Are you based in Smallville?", YN, f) is None
    assert answered("Are you based out of Bangalore or willing to relocate?", YN, f) is None
    assert answered("Are you based in Navi Mumbai?", YN, dict(f, city="Mumbai")) is None


def test_start_date_follows_the_notice_period_when_no_current_date_is_saved():
    first = (date.today() + timedelta(days=15)).isoformat()
    assert answered("What is your desired start date?*", facts={"notice_days": 15}) == first
    assert answered("What is your desired start date?*",
                    facts={"notice_days": 15, "qa": {"what is your desired start date": "2020-01-05"}}) == first
    assert answered("What is your desired start date?*",
                    facts={"notice_days": 15, "qa": {"what is your desired start date": SOON}}) == SOON
    assert answered("What is your desired start date?*") is None


def test_source_and_former_employer_wording():
    boards = ("Campus Campaign", "Corporate Website", "Employee Referral", "Job Board", "Social Referral")
    assert answered("How Did You Hear About Us?*", boards, {"how_did_you_hear": "LinkedIn"}) == "Job Board"
    assert answered("How did you get to know about this role? ✱", ("Linkedin", "Naukri", "Others"),
                    {"how_did_you_hear": "Naukri"}) == "Naukri"
    past = {"past_employers": ["Sample Systems"], "company": "Sample Systems"}
    every_type = "Have you worked at Beta Corp in the past in a Full-time, Part-time, contractor or Intern capacity?"
    assert answered(every_type, YN, past) == "No"
    assert answered("Have you worked at Beta Corp in the past as an intern?", YN, past) is None
    assert answered("Are you an ex-Beta employee? If Yes: Please provide your Employee ID, If No: Mention NA", facts=past) == "NA"
    assert answered("Have you worked at Sample Systems in the past?", YN, past) == "Yes"


def test_same_employer_rewording_of_previous_employment():
    save("Have you previously worked for Beta?", "No", "Beta")
    assert answered("Have you ever been employed by Beta?", YN, company="Beta") == "No"


def test_different_answers_from_two_employers_are_asked_again():
    save("Do you have a valid driving licence?", "Yes", "Acme Ltd")
    save("Do you have a valid driving licence?", "No", "Gamma")
    assert answered("Do you have a valid driving licence?", YN) is None


def test_checkbox_group_answer_is_reused_only_for_options_the_owner_saw():
    group = "Which key open source technologies do you have experience with? *"
    first = [field(o, kind="checkbox", group=group) for o in ("Ceph", "Debian", "Kubernetes")]
    assert _ask_missing(first, {}, {"company": "Acme Ltd"}, lambda *a: '["Kubernetes"]', {"left": 3}) == 1
    job = {"company": "Beta Corp"}
    assert decide(field("Kubernetes", kind="checkbox", group=group), {}, job)[0] == "check"
    assert decide(field("Ceph", kind="checkbox", group=group), {}, job)[0] == "uncheck"
    assert decide(field("Juju", kind="checkbox", group=group), {}, job)[0] == "unresolved"


def test_model_may_only_confirm_an_existing_question(monkeypatch):
    import llm
    import smart_memory
    monkeypatch.setattr(core, "load_profile", lambda: {"smart_answers": {"enabled": True}})
    monkeypatch.setattr(smart_memory, "search_similar", lambda *a, **k: [])
    monkeypatch.setattr(smart_memory, "index_missing", lambda *a, **k: 0)
    monkeypatch.setattr(llm, "cfg", lambda *a: {"provider": "openai", "timeout_sec": 60})
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    form_qa._LLM_CHECKS.clear()
    save("Which cloud platforms do you like best?", "Example Cloud")
    prompts = []
    reply = {"match": 0}

    def chat(prompt, cfg, **kwargs):
        prompts.append(prompt)
        return reply

    monkeypatch.setattr(llm, "chat_json", chat)
    ask = lambda *a: None  # noqa: E731
    assert answered("Name the cloud platforms you prefer most", ask=ask) == "Example Cloud"
    assert "Example Cloud" not in prompts[0]  # the model never sees an answer
    assert answered("Name the cloud platforms you prefer most", ask=ask) and len(prompts) == 1
    for reply in ({"match": -1}, {"match": 7}, {"match": True}, {"answer": "AWS"}, {"match": 0, "answer": "AWS"}):
        form_qa._LLM_CHECKS.clear()
        assert answered("Name the cloud platforms you prefer most", ask=ask) is None
    form_qa._LLM_CHECKS.clear()
    count = len(prompts)
    for gated in ("Which cloud platforms do you not like?", "Do you require visa sponsorship for cloud work?",
                  "What is your expected salary for cloud work?"):
        assert answered(gated, ask=ask) is None
    assert len(prompts) == count


def test_similar_meaning_with_a_different_word_is_not_enough(monkeypatch):
    import smart_memory
    monkeypatch.setattr(core, "load_profile", lambda: {"smart_answers": {"enabled": True}})
    monkeypatch.setattr(smart_memory, "index_missing", lambda *a, **k: 0)
    save("Do you have a valid driving licence?", "Yes")
    qkey = form_qa.all_questions()[0]["qkey"]
    monkeypatch.setattr(smart_memory, "search_similar", lambda *a, **k: [{"score": .99, "metadata": {"qkey": qkey}}])
    assert answered("Do you have a valid pilot licence?", YN) is None


def test_index_missing_adds_old_answers_once(monkeypatch):
    import smart_memory

    class Vector(list):
        def tolist(self):
            return list(self)

    class Client:
        stored = {}

        def retrieve(self, name, ids, with_payload):
            return [type("P", (), {"id": i}) for i in ids if i in self.stored]

        def upsert(self, collection_name, points):
            self.stored.update({p.id: p for p in points})

    if not smart_memory.AVAILABLE:
        monkeypatch.setattr(smart_memory, "PointStruct", lambda **k: type("P", (), k), raising=False)
    embedder = type("E", (), {"embed": lambda self, texts: [Vector([.1, .2]) for _ in texts]})()
    monkeypatch.setattr(smart_memory, "get_memory", lambda profile=None: (Client(), embedder))
    rows = [{"qkey": "a", "question": "School", "answer": "Example", "scope": ""}]
    assert smart_memory.index_missing(rows) == 1
    assert smart_memory.index_missing(rows) == 0
    smart_memory._indexed.clear()  # a new process finds it in the store
    assert smart_memory.index_missing(rows) == 0


def test_question_parsing():
    assert skill_question("How many years of experience with cloud operations? (0-50)") == "cloud operations"
    assert skill_question("Years of hands-on experience") is None
    assert experience_skills("How many years of experience with CI/CD and Azure DevOps?") == ("azure devops", "ci/cd")
    assert experience_skills("How many years of experience in our team and company?") is None
    assert skill_presence("Do you have experience with Docker?")["asks"] is True
    assert skill_presence("Do you have 3+ years of experience with Docker?") is None
    assert form_qa.canonical_question("x" * 300) is None
