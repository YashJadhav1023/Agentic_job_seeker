"""How many realistic, reworded form questions a complete (synthetic) profile answers without the owner.

What this measures: routing, stored facts, gates, option matching and reply validation. The language model is replaced
by an extractive stand-in that can only repeat a line of the DATA it was sent, so it shows whether the evidence reaches
the model and survives validation. It does not measure the writing or judgement of a real model, page reading,
or submission. Questions that must stay with the owner are counted separately and must never be answered.
"""
from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hub"))
import core
import form_qa
import llm
import master_profile_qa as mpq
from master_profile_draft import _STOP, _words

YN = ["Yes", "No"]
# As far away as the notice period: a later date would rightly be the answer to "how soon can you join?".
START = (date.today() + timedelta(days=30)).isoformat()
RESUME = """Mira Sen
mira.sen@example.com | +91 98765 43210
Summary
Platform engineer who runs cloud infrastructure and automates releases.
Experience
Platform Engineer, Northwind Cloud, Jan 2024 - Present
- Built Terraform modules for VPC, IAM and EKS and kept all infrastructure as code in Git.
- Ran Kubernetes clusters and Docker containers for 12 services, with Helm charts and rolling releases.
- Set up Prometheus and Grafana alerts and handled on-call incidents for site reliability engineering.
- Solved a hard outage challenge by tracing slow DNS lookups in CoreDNS and adding a node-local cache.
Support Engineer, Bluebird Systems, Jun 2022 - Dec 2023
- Helped customers and stakeholders with technical issues in customer-facing calls and wrote clear guides.
- Administered Linux servers, networking, storage and virtualisation with Ansible and Bash.
- Resolved a disagreement in the team about release timing by testing both options and sharing the results.
Projects
- Homelab: self-hosted services such as Gitea and Nextcloud on a small K3s cluster.
- Wrote Python software that cleans unused AWS snapshots to cut costs.
Education
B.Tech Computer Science, Example University, 2022, CGPA 8.1
Certifications
- Certified Kubernetes Administrator (CKA), issued by CNCF in 2024
Skills: AWS, Terraform, Docker, Kubernetes, Linux, Python, Bash, Jenkins, Prometheus, Ansible, Git
"""
BRIEF = """My main strengths are calm incident handling and clear documentation.
I am motivated by reliability work and I am looking for a platform or SRE role with ownership of production systems.
I achieved a shorter release process, and I am most proud of that accomplishment.
"""


def _profile():
    return {
        "applicant": {
            "name": "Mira Sen", "email": "mira.sen@example.com", "phone": "+919876543210", "experience_years": 4,
            "headline": "Platform Engineer", "willing_to_relocate": "Yes", "work_authorization": "Yes",
            "requires_sponsorship": "No", "linkedin": "https://linkedin.com/in/mira-example",
            "github": "https://github.com/mira-example", "portfolio": "https://mira.example.com",
            "location": {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411001"},
            "education": {"highest_level": "Bachelor's", "degree": "B.Tech Computer Science", "branch": "Computer Science",
                          "university": "Example University", "graduation_year": "2022", "gpa": "8.1"},
        },
        "experience": {"current_title": "Platform Engineer", "current_company": "Northwind Cloud"},
        "compensation": {"current_ctc_inr": 1200000, "expected_ctc_inr": 1600000, "min_ctc_inr": 1400000,
                         "notice_period_days": 30, "serving_notice": "No"},
        "screening": {
            "skill_years": {"AWS": 3, "Terraform": 3, "Docker": 3, "Kubernetes": 3, "Linux": 4, "Python": 2, "Java": 0},
            "can_join_immediately": False, "notice_negotiable": True, "earliest_start_date": START,
            "work_mode": "any", "willing_to_travel_percent": 20, "shift_ok": True, "night_shift_ok": False,
            "is_18_or_older": True, "languages": ["English - Fluent", "Hindi - Native"],
            "reason_for_change": "I want to own larger production systems.", "has_valid_passport": True,
        },
        "search": {"skills": ["AWS", "Terraform", "Docker", "Kubernetes", "Linux", "Python", "Jenkins"],
                   "locations": ["Pune", "Remote"], "job_types": ["full-time"]},
    }


# (question, options, expected answer). None: a written answer, checked only for grounding.
FACTS = [
    ("Full name", [], "Mira Sen"), ("Given name", [], "Mira"), ("Surname", [], "Sen"),
    ("E-mail address *", [], "mira.sen@example.com"), ("LinkedIn profile URL", [], "https://linkedin.com/in/mira-example"),
    ("Please share your GitHub link", [], "https://github.com/mira-example"),
    ("Personal website", [], "https://mira.example.com"),
    ("What city do you live in?", [], "Pune"), ("Current location", [], "Pune"), ("State / Province", [], "Maharashtra"),
    ("Country of residence", ["Canada", "India", "Japan"], "India"), ("In which country do you currently work?", [], "India"),
    ("Who is your current (or most recent) employer?", [], "Northwind Cloud"),
    ("What is your current (or most recent) title?", [], "Platform Engineer"), ("Present designation", [], "Platform Engineer"),
    ("Total work experience in years", [], "4"), ("How many years of relevant work experience do you have?", [], "4"),
    ("Do you have at least 3 years of professional experience?", YN, "Yes"),
    ("Overall experience", ["0-2 years", "3-5 years", "6+ years"], "3-5 years"),
    ("What is your notice period in days?", [], "30"), ("How soon can you join?", [], "30 days"),
    ("Available To Join (in days)", [], "30"), ("Is your notice period negotiable?", YN, "Yes"),
    ("When are you available to start working on a full-time basis?", ["Immediately", "Within 2 weeks", "Within 1 month", "Within 2 months"], "Within 1 month"),
    ("Can you join immediately?", YN, "No"), ("Are you currently serving notice?", YN, "No"),
    ("What is your desired start date?", [], START), ("Earliest possible joining date", [], START),
    ("Are you willing to relocate?", YN, "Yes"), ("Would you relocate for this role?", YN, "Yes"),
    ("Preferred work mode", ["Remote", "Hybrid", "Onsite"], "Remote"),
    ("Are you comfortable with rotational shifts?", YN, "Yes"), ("Are you willing to work night shifts?", YN, "No"),
    ("What percentage of travel are you comfortable with?", [], "20"),
    ("Are you 18 years of age or older?", YN, "Yes"), ("Do you have a valid passport?", YN, "Yes"),
    ("Highest level of education", ["High School", "Bachelor's Degree", "Master's Degree"], "Bachelor's Degree"),
    ("Degree", ["Associates", "Bachelor of Technology", "Doctorate"], "Bachelor of Technology"),
    ("Discipline", ["Computer Science", "Law"], "Computer Science"), ("School", [], "Example University"),
    ("Year of graduation", [], "2022"), ("CGPA", [], "8.1"),
    ("Which languages do you speak?", [], "English - Fluent, Hindi - Native"), ("Language skill (English)", [], "Fluent"),
    ("Why are you looking for a change?", [], "I want to own larger production systems."),
    ("Expected CTC (LPA)", [], "16"), ("Current CTC in INR", [], "1200000"),
    ("Are you legally authorized to work in India?", YN, "Yes"),
    ("Are you interested in full-time employment?", YN, "Yes"),
    ("How many years of experience do you have in AWS?", [], "3"), ("Years of hands-on experience with K8s", [], "3"),
    ("How long have you worked with Terraform?", [], "3"), ("Mention the years of experience working with Kubernetes?", [], "3"),
    ("How many years of experience with Kubernetes, Docker ?", [], "3"),
    ("AWS experience (in years)", ["0-1", "2-4", "5+"], "2-4"),
    ("How many months of experience do you have with Python?", [], "24"),
    ("Do you have hands on experience in Terraform?", YN, "Yes"), ("Do you have any experience with Java?", YN, "No"),
    ("Do you have more than 5 years of experience with AWS?", YN, "No"),
    ("Experience with Docker and Kubernetes (AKS preferred). *", YN, "Yes"),
    ("Do you have experience with Docker, Kubernetes, Terraform and AWS?", YN, "Yes"),
    ("Are you proficient in Python and Jenkins?", YN, "Yes"),
    ("Do you have experience with Java and Python?", YN, "No"),
    ("Do you have hands-on experience with Jenkins?", YN, "Yes"),
    ("What are your technical skills?", [], None), ("What is your minimum expected salary in INR?", [], "1400000"),
]
OPEN = [
    "Describe your experience with Linux, virtualisation, networking and containers",
    "Briefly describe your own experience of Site Reliability Engineering of large scale applications or systems?",
    "What is your own experience of infrastructure defined in code?",
    "Describe your professional experience in customer-facing technical roles.",
    "Describe your homelab or any self-hosted services that you run.",
    "Outline your practical experience with Kubernetes, OpenStack or Ceph",
    "Outline your practical Python software engineering experience and level of competence",
    "Outline your practical knowledge and level of competence in Ubuntu, Linux Kernel, Linux Networking and Linux Storage",
    "Tell us about your professional background", "Tell us about a hard outage you solved",
    "Describe a technical challenge and how you solved it", "What are your main strengths?",
    "Describe a time you had a conflict with a colleague or a disagreement in your team",
    "Which certifications do you hold?", "What motivates you, and what role are you looking for?",
    "Describe your experience with Terraform modules", "Explain how you set up monitoring alerts with Prometheus",
    "Give an example of a project where you used Python", "Describe how you handle on-call incidents",
    "Which accomplishment are you most proud of?", "Tell us about your experience with customers and stakeholders",
    "Describe your current role", "How have you used Ansible and Bash?", "Describe how you cut costs in AWS",
    "What did you do as a Support Engineer at Bluebird Systems?",
    "Describe your release process and how you deploy services", "Describe the documentation or guides you wrote",
]
# Written after the lists above, without tuning the code to them first. On the first run the stand-in answered 25 of 44
# and two were wrongly gated. Those two and four other reworded facts were then fixed, so this is now a regression list.
LATER = [("Legal first name",[],"Mira"),("Contact number",[],"+919876543210"),("Where are you currently based?",[],"Pune"),
("Name of your present company",[],"Northwind Cloud"),("What is your official notice period?",["Immediate","15 days","30 days","60 days"],"30 days"),
("How many days do you need to join us?",[],"30"),("Kindly mention your years of overall experience",[],"4"),
("What is your last drawn salary in LPA?",[],"12"),("What compensation are you expecting (INR per annum)?",[],"1600000"),
("Are you open to relocating to Bangalore?",YN,"Yes"),("Would you be willing to work from our Pune office in a hybrid setup?",YN,None),
("Are you comfortable working in a hybrid position?",YN,None),("Are you open to working in the US EST hours (6:30 PM - 3:30 AM IST)?",YN,None),
("Do you possess a valid Indian passport?",YN,"Yes"),("English proficiency",["Basic","Intermediate","Fluent","Native"],"Fluent"),
("Please rate your level of English proficiency",["Basic","Fluent","Native"],"Fluent"),
("What time zone are you in?",[],None),("Please select the college you graduated from",[],"Example University"),
("End date year",[],"2022"),("Highest qualification obtained",["Bachelors","Masters"],"Bachelors"),
("Are you eligible to work in India without sponsorship?",YN,"Yes"),("Will you now or in the future require sponsorship to work in India?",YN,"No"),
("Rate your years in Python development",[],None),("Have you worked in production environments using AWS, Kubernetes (EKS), and Terraform?",YN,"Yes"),
("Do you have experience managing Linux systems and monitoring with tools like ELK, Prometheus, or New Relic?",YN,"Yes"),
("Are you proficient in automation and CI/CD specifically using Python/Bash and Jenkins (or similar tools)?",YN,"Yes"),
("Strong hands-on experience with AWS cloud services.",YN,"Yes"),("Experience with scripting using PowerShell, Python or Bash.",YN,"Yes"),
("Number of years working on container orchestration (Kubernetes)",[],"3"),("Total IT experience",[],"4"),
("Do you have 2+ years experience in Terraform?",YN,"Yes"),("Which cloud platforms have you worked on?",[],None),
("Tell us about yourself",[],None),("Why should we hire you?",[],None),("What is the most complex system you have run in production?",[],None),
("How do you approach debugging a slow service?",[],None),("Share an achievement from your current job",[],None),
("What do you enjoy most about reliability work?",[],None),("How do you document your work?",[],None),
("Describe your teamwork style",[],None),("Which open source technologies have you used?",[],None),("What are your career goals?",[],None),
("Describe your educational background",[],None),("List any side projects",[],None)]
# Never answered from the profile: consent, other countries, identity numbers, tests, facts that were never given.
OWNER = [
    ("I agree to the privacy policy and terms", YN), ("Do you give your consent?", YN),
    ("Are you legally authorized to work in the United States?", YN), ("Will you require visa sponsorship in Canada?", YN),
    ("Passport number", []), ("Type the characters shown in the captcha image", []), ("Enter the one-time password", []),
    ("If extended an offer, are you willing to submit to a detailed background check?", YN),
    ("Expected CTC in USD", []), ("Please indicate your race or ethnicity", []),
    ("Are you bound by any non-compete agreement?", YN), ("Do you hold active SC clearance?", YN),
    ("How many years of experience with COBOL?", []), ("Do you have experience with Salesforce?", YN),
    ("Do you have experience with Terraform and Pulumi?", YN), ("How many years of experience with AWS and Pulumi?", []),
    ("Are you available for a face to face interview on 19 December?", YN), ("Device type", ["Personal mobile", "Work mobile"]),
]


def _stand_in(prompt, c=None, retries=1, *, system=None, primary_only=False):
    """Repeat the DATA line that shares most words with the question (the value, for a "Label: value" line), or abstain."""
    data, questions = prompt.split("DATA — QUESTIONS TO ANSWER", 1)
    data = data.split("## How to answer for me")[0] + data.split("## How to answer for me")[-1].split("DATA —", 1)[-1]
    lines = [x.strip().lstrip("- ") for x in data.split("DATA — JOB CONTEXT")[0].splitlines()
             if x.strip() and not x.startswith(("DATA", "#", "{"))]

    def stems(text):
        return {w[:6] for w in _words(text) if w not in _STOP and len(w) > 2} - {"descri", "experi", "your", "you", "what", "how", "which", "did"}
    out = []
    for q in json.loads(questions.split("\n", 1)[1]):
        best = max(lines, key=lambda x: len(stems(x) & stems(q["question"])), default="")
        ok = bool(stems(best) & stems(q["question"])) and not q["options"]
        out.append({"id": q["id"], "status": "answered" if ok else "needs_user", "mode": "synthesized" if ok else "abstained",
                    "answer": re.sub(r"^[A-Z][A-Za-z ]{2,30}: ", "", best) if ok else "", "confidence": .82 if ok else 0, "source_quote": best if ok else ""})
    return {"answers": out}


@pytest.fixture
def generated(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "coverage.db")
    monkeypatch.setattr(llm, "available", lambda *a: (True, ""))
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")  # only the generated prompt may supply evidence
    # A weak draft on purpose: one summary line, everything else dropped, as the live prompt looked.
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: {"master_prompt": "## Summary\nPlatform engineer.", "missing_items": []})
    profile = _profile()
    draft = mpq.generate_master_prompt(profile, brief=BRIEF, resume_text=RESUME, cfg={})
    profile["applicant"]["master_prompt"] = draft["master_prompt"]
    monkeypatch.setattr(llm, "chat_json", _stand_in)
    return profile, draft


def _ask(profile, items):
    questions = [{"id": i, "question": q, "options": o, "kind": "radio" if o else "textarea"} for i, (q, o) in enumerate(items)]
    return mpq.answer_questions(questions, profile=profile, job={"company": "Fabrikam", "location": "Pune, India", "source": "linkedin"}, cfg={})


def test_complete_profile_answers_reworded_questions(generated):
    profile, _ = generated
    answers = _ask(profile, [(q, o) for q, o, _ in FACTS])
    wrong = [(q, want, a["answer"]) for (q, _, want), a in zip(FACTS, answers)
             if a["status"] == "answered" and want is not None and a["answer"] != want]
    assert not wrong
    asked = [q for (q, *_), a in zip(FACTS, answers) if a["status"] != "answered"]
    written = _ask(profile, [(q, []) for q in OPEN])
    asked_open = [q for q, a in zip(OPEN, written) if a["status"] != "answered"]
    total = len(FACTS) + len(OPEN)
    share = 1 - (len(asked) + len(asked_open)) / total
    print(f"\ncoverage: facts {len(FACTS) - len(asked)}/{len(FACTS)}, open {len(OPEN) - len(asked_open)}/{len(OPEN)}, "
          f"share {share:.1%}; asked: {asked + asked_open}")
    assert share >= .95, asked + asked_open


def test_later_wordings_are_answered_locally_or_reach_the_model(generated, monkeypatch):
    profile, _ = generated
    monkeypatch.setattr(llm, "available", lambda *a: (False, "model off"))
    answers = _ask(profile, [(q, o) for q, o, _ in LATER])
    local = [(q, want, a["answer"]) for (q, _, want), a in zip(LATER, answers) if a["status"] == "answered"]
    assert not [row for row in local if row[1] is not None and row[1] != row[2]]
    assert not [q for (q, *_), a in zip(LATER, answers) if a["blocked"]]
    print(f"\nlater wordings: {len(local)}/{len(LATER)} from stored facts, the rest reach the model")
    assert len(local) >= 21  # "Strong ... experience with AWS" goes to the model: a duration does not prove strength


def test_owner_only_questions_are_never_answered(generated):
    profile, _ = generated
    answers = _ask(profile, OWNER)
    assert [(q, a["answer"]) for (q, _), a in zip(OWNER, answers) if a["status"] == "answered"] == []


def test_weak_model_draft_still_keeps_every_stored_detail(generated):
    _, draft = generated
    text = draft["master_prompt"]
    for detail in ("Platform Engineer, Northwind Cloud, Jan 2024 - Present", "Support Engineer, Bluebird Systems",
                   "Built Terraform modules", "Homelab", "Certified Kubernetes Administrator", "calm incident handling",
                   "Authorized to work in India: Yes", "Expected CTC INR: 1600000", "Languages: English - Fluent",
                   "## How to answer for me"):
        assert detail in text, detail
    for private in ("mira.sen@example.com", "98765", "411001"):
        assert private not in text
    assert len(text) <= mpq.MAX_MASTER_PROMPT_CHARS
    assert draft["missing_items"] == ["How many years have you used: Jenkins?"]


def test_regenerating_updates_facts_keeps_owner_edits_and_does_not_repeat(generated, monkeypatch):
    profile, first = generated
    edited = first["master_prompt"].replace("- Write in the first person", "- Keep it warm. Write in the first person")
    profile["screening"]["skill_years"]["AWS"] = 4
    profile["compensation"]["notice_period_days"] = 15
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: {"master_prompt": "", "missing_items": "bad"})  # unusable reply
    text = mpq.generate_master_prompt(profile, existing_prompt=edited, resume_text=RESUME, cfg={})["master_prompt"]
    assert "- aws: 4 years" in text and "Notice period: 15 days" in text and "Notice period: 30 days" not in text
    assert "Keep it warm." in text
    assert text.count("Built Terraform modules") == 1 and text.count("calm incident handling") == 1


def test_unsupported_model_claims_are_removed_from_the_draft(generated, monkeypatch):
    profile, _ = generated
    profile["applicant"]["master_prompt"] = ""
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: {"missing_items": [], "master_prompt":
        "## Reusable stories\n**Infrastructure as code:** I wrote Terraform modules for EKS. I cut costs by 40%. "
        "I ran OpenShift for Contoso."})
    out = mpq.generate_master_prompt(profile, resume_text=RESUME, cfg={})
    assert "I wrote Terraform modules for EKS." in out["master_prompt"]
    assert not any(x in out["master_prompt"] for x in ("40%", "OpenShift", "Contoso"))
    assert any("left out" in x for x in out["missing_items"])


def test_answers_first_given_to_one_employer_feed_the_draft_but_scoped_ones_do_not(generated, monkeypatch):
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: {"master_prompt": "Platform engineer.", "missing_items": []})
    for question, answer, company in (
        ("Describe your experience with Linux, networking and containers*", "I run Debian hosts and container networks.", "Fabrikam"),
        ("What is your own experience of infrastructure defined in code?*", "I keep Terraform state per environment.", "Fabrikam"),
        ("Why do you want to join us?", "I like the mission.", "Fabrikam"),
        ("Are you legally authorized to work in Japan?", "No", "Fabrikam"),
        ("Expected Salary *", "99 lakh", "Fabrikam"),
        ("Tell us about a project", "I built the Fabrikam portal.", "Fabrikam"),
        ("I agree to the privacy policy", "Yes", "Fabrikam"),
        ("How did you hear about this job?", "A friend", "Fabrikam"),
        ("Other", "Yes", "Fabrikam"),
    ):
        form_qa.remember(question, answer, company=company, location="Pune, India")
    profile, _ = generated
    text = mpq.generate_master_prompt(profile, resume_text=RESUME, cfg={})["master_prompt"]
    saved = text.split("## Answers I have already given")[1].split("\n## ")[0]
    assert "I run Debian hosts" in saved and "Terraform state per environment" in saved
    assert not any(x in saved for x in ("mission", "Japan", "99 lakh", "portal", "privacy", "friend", "Other"))


def test_gap_list_names_the_common_missing_facts_first(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "gaps.db")
    monkeypatch.setattr(llm, "available", lambda *a: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: {"master_prompt": "Analyst", "missing_items": []})
    out = mpq.generate_master_prompt({"search": {"skills": ["SQL", "Excel"]}}, resume_text="Analyst at Tailspin", cfg={})
    items = out["missing_items"]
    assert "current annual CTC" in items[0] and "expect" in items[1] and "notice period" in items[2]
    assert "How many years have you used: SQL, Excel?" in items
    assert any("authorized to work" in x for x in items)
    from master_profile_draft import _GAPS, profile_gaps
    assert "customers" in profile_gaps({key for key, *_ in _GAPS}, [], "Analyst")[0]  # facts complete: ask for stories
    assert len(items) <= 20 and all(len(x) <= 160 for x in items)


@pytest.mark.parametrize("question,answer", [
    ("Are you comfortable working in a hybrid position?", "Yes"),
    ("Are you comfortable working from our Dallas office in a hybrid setup?", ""),
    ("Are you unable to work onsite?", ""),
])
def test_work_mode_covers_only_places_the_candidate_accepts(generated, monkeypatch, question, answer):
    monkeypatch.setattr(llm, "available", lambda *a: (False, "model off"))
    assert _ask(generated[0], [(question, YN)])[0]["answer"] == answer


def test_answering_rules_are_not_evidence():
    _, blob = mpq.build_qa_prompt(master_prompt="I run Linux.\n## How to answer for me\n- Mention Haskell.",
                                  profile_facts={}, additions=[], job={}, questions=[{"id": 1, "question": "Skills"}])
    assert "I run Linux." in blob and "Haskell" not in blob


def _item(**kw):
    return {"id": "a", "status": "answered", "mode": "synthesized", "answer": "I built Terraform modules.", "confidence": .82,
            "source_quote": "Terraform modules", **kw}


def test_one_bad_item_does_not_discard_the_batch_and_formats_are_tolerated():
    data = "Built Terraform modules for EKS.\nNotice period: 30 days\nSkills: Google Cloud"
    asks = {"b": "Do you have experience with Terraform?", "c": "Which of these tools have you used?", "g": "How long is your notice?"}
    qs = [{"id": i, "question": asks.get(i, "Describe your Terraform work"), "kind": "text", "options": o, "multi": m, "max_chars": n} for i, o, m, n in (
        ("a", [], False, None), ("b", ["Yes, I have", "No"], False, None), ("c", ["AWS", "Terraform"], True, None),
        ("d", [], False, 25), ("e", [], False, None), ("f", [], False, None), ("g", ["1 - 2 years", "3+"], False, None))]
    reply = {"note": "extra", "answers": [
        "broken", _item(extra=1),
        _item(id="b", mode="mapped", answer=True, confidence=.9), _item(id="c", mode="mapped", answer="Terraform", confidence=.9),
        _item(id="d", answer="I built Terraform modules for EKS."),
        _item(id="e", answer="I cut costs by 40%."), _item(id="f", source_quote="Terraform ... Go"),
        _item(id="g", mode="mapped", answer="1", confidence=.99)]}
    out = {r["id"]: r for r in mpq.validate_qa_reply(reply, qs, data)}
    assert out["a"]["answer"] == "I built Terraform modules." and out["b"]["answer"] == "Yes, I have"
    assert out["c"]["answer"] == ["Terraform"] and out["d"]["status"] == "needs_user"
    assert [out[x]["status"] for x in "efg"] == ["needs_user"] * 3  # new number, unquoted word, number prefix


def test_long_forms_are_split_and_a_malformed_reply_is_retried_in_halves(generated, monkeypatch):
    profile, _ = generated
    sizes = []

    def chat(prompt, *a, **kw):
        n = prompt.split("QUESTIONS TO ANSWER", 1)[1].count('"question"')
        sizes.append(n)
        return "not json" if n > 6 else _stand_in(prompt)
    monkeypatch.setattr(llm, "chat_json", chat)
    answers = _ask(profile, [(f"Describe your Terraform modules, part {c}", []) for c in "abcdefghijklmnopqrstuvwxyzABCD"])
    assert len(answers) == 30 and all(a["status"] == "answered" for a in answers)
    assert max(sizes) <= mpq.MAX_BATCH_QUESTIONS


def test_long_profile_is_shortened_to_relevant_lines_but_grounded_on_all_of_it():
    filler = "\n".join(f"- Unrelated note number {i} about filing paper." for i in range(400))
    prompt, blob = mpq.build_qa_prompt(
        master_prompt="## Work\n" + filler + "\n- Built Terraform modules.\n## Verified profile facts\n- Notice period: 30 days",
        profile_facts={}, additions=[], job={}, questions=[{"id": 1, "question": "Describe your Terraform work"}])
    assert "Built Terraform modules" in prompt and "Notice period: 30 days" in prompt
    assert len(prompt) < mpq.QA_CONTEXT_CHARS + 2_000 and "number 399" in blob


@pytest.mark.parametrize("question,blocked", [
    ("Tell us about your professional background", False), ("Which certifications do you hold?", False),
    ("Describe a conflict with a colleague", False), ("Outline your practical experience with Kubernetes", False),
    ("Describe any criminal background", True), ("Describe your visa status", True), ("Share your current salary", True),
    ("Will you consent to a background check?", True), ("I certify that this is true", True),
    ("Explain any conflict of interest", True), ("How many years of experience with Kubernetes?", True),
])
def test_gate_separates_work_questions_from_legal_ones(question, blocked):
    assert bool(mpq.is_hard_gated(question, "textarea")) is blocked


def test_named_country_work_rights_are_used_only_for_that_country():
    from career_apply_decide import decide_question
    f = mpq.facts({"applicant": {"work_authorization": "Yes", "location": {"country": "India"},
                                 "master_prompt": "Authorized to work in the United States: No\nAuthorized to work in Japan: Yes"}})
    ask = lambda c: decide_question(f"Are you authorized to work in {c}?", YN, f)
    assert (ask("India"), ask("the United States"), ask("Japan"), ask("Canada")) == ("Yes", "No", "Yes", None)


def test_sentence_durations_are_read_but_never_override_the_profile():
    prompt = "- AWS experience totals 1 year.\n- GCP experience totals 6 months.\nMy notice period is 15 days."
    f = mpq.facts({"applicant": {"master_prompt": prompt}, "screening": {"skill_years": {"AWS": 2}},
                   "compensation": {"notice_period_days": 30}})
    assert f["skill_years"] == {"aws": 2, "gcp": .5} and f["notice_days"] == 30
    assert mpq.facts({"applicant": {"master_prompt": prompt}})["notice_days"] == 15


def test_worker_asker_answers_combined_skill_questions_without_the_model(generated, monkeypatch):
    profile, _ = generated
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **kw: pytest.fail("recorded skills need no model"))
    ask = mpq.make_master_asker(mpq.facts(profile), {"company": "Fabrikam"})
    assert ask("Do you have hands-on experience with Docker, Kubernetes and Terraform?", YN, "radio") == "Yes"
    assert ask("Do you have experience with Terraform and Pulumi?", YN, "radio") is None
