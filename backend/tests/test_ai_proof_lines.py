"""The AI step: what the profile proves is answered, what it does not prove is asked, whatever the model says.

Three invented people of three professions. The model gets numbered lines and names the numbers it used; an unproven sentence is
taken out instead of throwing the whole text away; a text that stays unproven is replaced by his own lines. Never a wrong answer."""
import json
import re

import answer_proof as proof
import form_qa
import llm
import master_profile_qa as mpq
import pytest
import question_meaning as qm

YN = ["Yes", "No"]
OPS = """## Skill years
AWS: 3 years
Azure: 1 year
Terraform: 2 years
Kubernetes: 2 years
Linux: 4 years
Python: 2 years
Skills: Docker, Jenkins, Prometheus, Grafana, Bash, Ansible, ELK, FastAPI
## Work experience
Job 1 employer: Tarnvik Example Hosting
Job 1 title: Operations Engineer
Job 1 start: 2023-02
Job 1 end: present
Job 1 tasks: I run EKS clusters for 12 services in production. I write Terraform modules for AWS accounts. I monitor Linux servers with Prometheus. I answer calls from customers during outages.
Job 1 tools: AWS, EKS, Terraform, Azure DevOps, Jenkins, PowerShell
Job 2 employer: Dovrefell Example Telecom
Job 2 title: Support Engineer
Job 2 start: 2020-01
Job 2 end: 2022-12
Job 2 tasks: I resolved customer tickets for a phone network. I wrote guides for the night shift.
## Projects
Project 1 name: Stock API
Project 1 my part: I built the backend API with FastAPI and PostgreSQL. A colleague built the pages.
Project 1 tools: Python, FastAPI, React, Kafka
## Other facts
Note on time zone: I live in the Central European time zone.
Note on Java: I have no experience with Java.
"""
NURSE = """## Work experience
Job 1 employer: Kisima Example Clinic
Job 1 title: Registered Nurse
Job 1 start: 2019-06
Job 1 end: present
Job 1 tasks: I care for patients after surgery on a ward with 24 beds. I give medicines and check infusion pumps. I trained 5 new nurses.
Job 1 tools: infusion pumps, patient monitors, electronic records
Job 2 employer: Mlima Example Hospital
Job 2 title: Student Nurse
Job 2 start: 2016-01
Job 2 end: 2019-05
Job 2 tasks: I assisted in the emergency room.
## Other facts
Note on children: I have never worked on a children's ward.
"""
BOOKS = """## Skill years
Excel: 6 years
## Work experience
Job 1 employer: Palafox Example Foods
Job 1 title: Accountant
Job 1 start: 2018-03
Job 1 end: present
Job 1 tasks: I prepare the monthly accounts of 9 shops. I check supplier invoices. I moved the accounts from paper to a database.
Job 1 tools: Excel, SAP
## Other facts
Note on EKS: I read about it once and have never used it.
Note on audits: My manager leads the external audit.
"""
PEOPLE = {"ops": OPS, "nurse": NURSE, "books": BOOKS}
JOB = {"company": "Fernmoor Labs", "title": "Specialist", "location": "Utrecht, Netherlands", "description": "We use Istio and Kafka."}

# (who, question, what is true; None = he has to be asked)
FACTS = [
    ("ops", "Do you have practical experience building backend services with Python frameworks like Django, FastAPI or Pyramid?", "Yes"),
    ("ops", "Have you worked in production systems using Kubernetes (EKS) and AWS?", "Yes"),
    ("ops", "Do you have practical experience with Terraform, Kubernetes/EKS, Docker and Azure/AWS cloud platforms?", "Yes"),
    ("ops", "Do you have experience monitoring Linux systems with tools such as Nagios, New Relic or Prometheus?", "Yes"),
    ("ops", "Practical experience with CI/CD pipeline implementation and Azure DevOps.", "Yes"),
    ("ops", "Practical experience with Azure cloud platform services.", "Yes"),
    ("ops", "Hands-on experience with PowerShell", "Yes"), ("ops", "Good understanding of Terraform", "Yes"),
    ("ops", "Do you have experience with New Relic, Dynatrace or Prometheus?", "Yes"), ("ops", "Do you have experience with AWS platform services?", "Yes"),
    ("ops", "Do you have experience with Java?", "No"), ("ops", "Do you have experience with Java and Terraform?", "No"),
    ("nurse", "Do you have experience with infusion pumps?", "Yes"), ("nurse", "Hands-on experience with infusion pumps and patient monitors.", "Yes"),
    ("nurse", "Have you trained new nurses?", "Yes"), ("books", "Do you have experience with SAP and Excel?", "Yes"),
    # a thing that is made for one purpose: who used it has done that
    ("ops", "Do you have experience monitoring with tools like Nagios, New Relic or Grafana?", "Yes"), ("ops", "Experience in scripting with Perl, Python or Bash", "Yes"),
    ("ops", "Do you have hands-on experience developing backend applications using FastAPI?", "Yes"), ("ops", "Do you have experience with infrastructure as code using Terraform?", "Yes"),
    ("ops", "Do you have experience monitoring Windows servers with Grafana?", None), ("ops", "Do you have experience monitoring with Zabbix or New Relic?", None),
    ("ops", "Do you have experience developing mobile applications using FastAPI?", None), ("ops", "Do you have experience developing backend applications using Django or Flask?", None),
    ("ops", "Do you have experience developing backend applications using Terraform?", None), ("ops", "Do you have experience leading monitoring projects with Grafana?", None),
    ("ops", "Do you have experience scripting deployments with Bash?", None), ("books", "Do you have experience monitoring with Prometheus?", None),
    # near misses: the words are there, the meaning is not
    ("ops", "Have you worked in production using Ansible, Kubernetes (EKS) and AWS?", None),
    ("ops", "Do you have hands-on experience with React?", None), ("ops", "Do you have experience with Kafka?", None),  # tools of a project, not of his part
    ("ops", "Do you have experience with ELK and New Relic?", None), ("ops", "Do you have experience with Docker, New Relic and Prometheus?", None),
    ("ops", "Strong practical experience with Azure cloud platform services.", None), ("ops", "Deep understanding of Terraform", None),
    ("ops", "Do you have experience with Terraform Cloud?", None), ("ops", "Do you have experience with hybrid AWS infrastructure?", None),
    ("ops", "Are you a certified Kubernetes administrator?", None), ("ops", "Do you have experience with GCP cloud infrastructure?", None),
    ("ops", "Do you have experience with CI/CD pipeline implementation for banks?", None), ("ops", "Have you built CI/CD pipelines with Azure DevOps?", None),
    ("ops", "Does a trade sanction limit your work at Fernmoor Labs?", None), ("ops", "Have you led a migration to EKS?", None),
    ("nurse", "Do you have experience with infusion pumps and ventilators?", None), ("nurse", "Do you have experience with dialysis?", None),
    ("nurse", "Have you led a ward?", None), ("books", "Have you led an external audit?", None),
    ("books", "Do you have experience with Kubernetes?", None), ("books", "Do you have experience with AWS?", None),  # he denies one service, not the platform
    ("books", "Do you have experience with SAP implementation projects?", None),
]


def blob(text):
    return mpq.build_qa_prompt(master_prompt=text, profile_facts={}, additions=[], job=JOB, questions=[])[1]


def asked(question, options=()):
    return qm.understand({"label": question, "kind": "radio" if options else "textarea", "options": [{"text": o} for o in options]}, JOB)


@pytest.mark.parametrize("who,question,truth", FACTS, ids=[f"{w}-{re.sub('[^a-z]+', '-', q.lower())[:70]}" for w, q, _ in FACTS])
def test_only_the_true_answer_is_proven(who, question, truth):
    data, a = blob(PEOPLE[who]), asked(question, YN)
    everything = "\n".join(x.text for x in proof._profile(data))
    passed = [w for w in YN if not proof.supports(a, w, everything, data, YN)]
    assert passed == ([truth] if truth else [])
    assert proof.can_be_proven(a, data, YN) is (truth is not None)


ONE_LINE = [  # (a single line of a profile, question, what may be answered)
    ("I hold an EKS certification.", "Are you certified in Kubernetes?", ()), ("I hold an EKS certification.", "Do you have an AWS certification?", ()),
    ("I led the migration from EKS to our own servers.", "Have you led a migration to AWS?", ()), ("I moved 9 services from EKS to our own servers.", "Have you moved services to Kubernetes?", ()),
    ("I moved 9 services from our own servers to EKS.", "Have you moved services from Kubernetes?", ()), ("I have never used GKE.", "Do you have experience with GCP?", ()),
    ("I have never used GKE.", "Do you have experience with Kubernetes?", ()), ("GKE: 0 years", "Do you have experience with Kubernetes?", ()), ("GKE: 2 years", "Do you have experience with Kubernetes?", ("Yes",)),
    ("Skills: EKS, Excel", "Do you have experience with AWS?", ("Yes",)), ("My team runs EKS.", "Do you have experience with Kubernetes?", ()), ("I am learning EKS in a course.", "Do you have experience with AWS?", ()),
    ("I want to work with EKS.", "Do you have experience with AWS?", ()), ("AWS: 3 years", "Do you have experience with EKS?", ()), ("Kubernetes: 3 years", "Do you have experience with AKS?", ()),
    ("Job 1 tools: flask, pipette, burner", "Do you have experience with Python?", ()), ("Job 1 tools: drill, crane", "Do you have experience with cranes?", ("Yes",)), ("Job 1 tools: tower crane", "Do you have experience with mobile cranes?", ()),
    ("Job 1 tools: Jenkins", "Have you led a CI/CD migration?", ()), ("Job 1 tools wanted: Kafka", "Do you have experience with Kafka?", ()), ("Reference tools: Kafka", "Do you have experience with Kafka?", ()),
    ("Job 1 tools: Terraform", "Have you worked in production environments using Terraform?", ()), ("Job 1 tools: Terraform", "Are you an expert in Terraform?", ()),
    ("I replaced Grafana with a printed list.", "Do you have experience monitoring with Grafana?", ()), ("Grafana: 2 years", "Do you have 3 years of experience monitoring with Grafana?", ()),
    # a list of tools under the name of their kind
    ("Monitoring: Prometheus, Grafana", "Do you have experience with Prometheus?", ("Yes",)), ("Monitoring and observability: ELK, Grafana", "Do you have experience monitoring with tools like Grafana or Zabbix?", ("Yes",)),
    ("Cloud platforms: AWS", "Do you have experience with AWS?", ("Yes",)), ("CI/CD: Jenkins, GitHub Actions", "Do you have experience with Jenkins?", ("Yes",)), ("Scripting: Bash, Python", "Do you have experience with Bash and Python?", ("Yes",)),
    ("Cloud: none, AWS is planned", "Do you have experience with AWS?", ()), ("Monitoring: the vendor uses Grafana, Zabbix", "Do you have experience with Grafana?", ()), ("Monitoring to learn: Prometheus, Grafana", "Do you have experience with Grafana?", ()),
    ("Cloud wanted: AWS, Azure", "Do you have experience with AWS?", ()), ("Cloud: not AWS, Azure", "Do you have experience with AWS?", ()), ("Monitoring: Prometheus, Grafana", "Have you led a team that uses Grafana?", ()),
    ("Monitoring: Prometheus, Grafana (basics)", "Do you have experience with Grafana?", ()), ("Databases: PostgreSQL, Oracle", "Are you an Oracle certified administrator?", ()),
    ("I read about Bash.", "Do you have experience scripting with Bash?", ()), ("Skills: Bash", "Do you have experience writing scripts in Python?", ()),
]


@pytest.mark.parametrize("line,question,may", ONE_LINE, ids=[f"{n}-{re.sub('[^a-z]+', '-', (x + ' ' + q).lower())[:80]}" for n, (x, q, _) in enumerate(ONE_LINE)])
def test_one_line_proves_what_it_says_and_no_more(line, question, may):
    data = blob(f"## Other facts\n{line}\n")
    assert tuple(w for w in YN if not proof.supports(asked(question, YN), w, line, data, YN)) == may


@pytest.mark.parametrize("who,question,gap", [("ops", "Do you have experience with Docker, New Relic and Prometheus?", "New Relic"), ("ops", "Do you have experience with Terraform and Pulumi?", "Pulumi"),
                                              ("nurse", "Do you have experience with infusion pumps and ventilators?", "ventilators")])
def test_he_is_told_what_is_missing_in_his_profile(who, question, gap):
    said = proof.missing(asked(question, YN), blob(PEOPLE[who]), YN)
    assert gap in said and "Docker" not in said and "infusion" not in said and "Terraform" not in said


def test_a_question_about_the_skills_for_a_job_is_not_one_about_relatives():
    for text, may in (("Skills related to this role", True), ("Key skills relevant to the position", True), ("Are you related to anyone at the company?", False), ("Is a person related to you in this role?", False)):
        assert proof.may_ask_model(asked(text), "text") is may, text
    data = blob(OPS)
    assert not proof.supports(asked("Skills related to this role"), "Terraform, AWS, Docker", "Terraform: 2 years", data)
    for lie in ("Terraform, AWS, Pulumi", "React", "Java", "Terraform, 9 years of AWS"):
        assert proof.supports(asked("Skills related to this role"), lie, "Terraform: 2 years", data), lie


def test_any_language_and_if_yes_which():
    a, data = asked("Do you have practical experience with any programming language? If so, which one? We need this for our tool scripts."), blob(OPS)
    assert proof.may_ask_model(a, "text") and proof.expects(a).startswith("a short value")
    assert not proof.supports(a, "Python", "Python: 2 years", data) and not proof.supports(a, "Python and Bash", "Python: 2 years", data)
    for lie in ("Java", "Python and Java", "Rust", "Terraform"):
        assert proof.supports(a, lie, "Python: 2 years", data), lie


def test_an_explanation_behind_the_question_does_not_close_the_door():
    assert proof.may_ask_model(asked("Do you have experience with Terraform? We need this for our platform team."), "text")
    for text in ("Have you worked for us before? We ask everybody.", "We have an office in Delft. Will you work there with us?", "Do you know our product?"):
        assert not proof.may_ask_model(asked(text), "text"), text


# ------------------------------------------------------------------------------------------------ the whole AI step
class Says:
    """A stand-in model: reply(question, {line text: number}) -> an item without id, or None."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, prompt, c=None, retries=1, *, system=None, primary_only=False):
        lines = {m[1].lstrip("- "): int(m[2]) for m in re.finditer(r"(?m)^(.+?) \[#(\d+)\]$", prompt)}
        questions = json.loads(prompt.split("DATA — QUESTIONS TO ANSWER", 1)[1].split("\n", 1)[1])
        self.calls.append((prompt, system, questions))
        return {"answers": [{"id": q["id"], "status": "answered", "mode": "synthesized", "confidence": 0.95, "missing_reason": "", **self.reply(q, lines)} for q in questions]}


@pytest.fixture
def ask(monkeypatch, tmp_path):
    monkeypatch.setattr(form_qa.core, "DB_PATH", tmp_path / "lines.db")
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")
    monkeypatch.setattr(llm, "available", lambda *_: (True, ""))

    def go(question, reply, who="ops", options=(), **more):
        model = Says(reply)
        monkeypatch.setattr(llm, "chat_json", model)
        item = mpq.answer_questions([{"id": "a", "question": question, "options": list(options), "kind": "radio" if options else "textarea", **more}],
                                    job=JOB, profile={"applicant": {"master_prompt": PEOPLE[who]}, "search": {}, "llm": {}}, cfg={})[0]
        return item, model
    return go


def at(lines, start):
    return next(n for text, n in lines.items() if text.startswith(start))


def test_the_model_names_line_numbers_instead_of_copying(ask):
    item, model = ask("Describe your experience with Kubernetes", lambda q, n: {"answer": "I run EKS clusters for 12 services in production.", "lines": [at(n, "Job 1 tasks")]})
    assert item["status"] == "answered" and item["source_quote"].startswith("Job 1 tasks: I run EKS clusters") and "[#" not in item["source_quote"]
    assert model.calls[0][2][0]["expects"].startswith("2 to 4 full sentences")


@pytest.mark.parametrize("lines", [[9999], [], ["none"], None, [0], [-1]])
def test_a_line_number_that_does_not_exist_proves_nothing(ask, lines):
    item, _ = ask("Describe your experience with Kubernetes", lambda q, n: {"answer": "I run Kubernetes clusters for 90 services.", "lines": lines})
    assert item["answer"] in ("", "I run EKS clusters for 12 services in production.", "I have 2 years of experience with Kubernetes. I run EKS clusters for 12 services in production.")


def test_numbers_written_as_text_or_copied_into_the_answer_do_no_harm(ask):
    item, _ = ask("Describe your experience with Kubernetes", lambda q, n: {"answer": f"I run EKS clusters for 12 services in production. [#{at(n, 'Job 1 tasks')}]", "lines": f"[#{at(n, 'Job 1 tasks')}]"})
    assert item["answer"] == "I run EKS clusters for 12 services in production."


def test_an_unproven_sentence_is_taken_out_and_the_rest_is_sent(ask):
    item, model = ask("Describe your experience with Linux and containers", lambda q, n: {
        "answer": "I monitor Linux servers with Prometheus. I also led a team of 8 engineers. It cut costs by 40%. I run EKS clusters for 12 services in production.", "lines": [at(n, "Job 1 tasks")]})
    assert item["answer"] == "I monitor Linux servers with Prometheus. I run EKS clusters for 12 services in production." and len(model.calls) == 1


def test_what_is_left_still_has_to_be_about_the_question(ask):
    item, _ = ask("Describe your experience with Kafka", lambda q, n: {"answer": "I ran Kafka for 3 years. I monitor Linux servers with Prometheus.", "lines": [at(n, "Job 1 tasks")]})
    assert item["status"] == "needs_user"


def test_a_line_about_something_else_is_no_answer(ask):
    for question in ("Describe your homelab or any services you run at home", "Why do you want to join us?"):
        item, _ = ask(question, lambda q, n: {"answer": "I have built 40 of them for you. I write Terraform modules for AWS accounts.", "lines": [at(n, "Job 1 tasks")]})
        assert item["status"] == "needs_user", (question, item["answer"])


def test_a_sentence_that_points_back_to_a_removed_one_goes_with_it(ask):
    def reply(q, n):
        return {"answer": "I hired 9 nurses for the clinic. They check infusion pumps. I trained 5 new nurses.", "lines": [at(n, "Job 1 tasks")]}
    item, _ = ask("Describe how you have trained other nurses", reply, who="nurse")
    assert item["answer"] == "I trained 5 new nurses."


def test_the_second_try_gets_the_reason_with_the_sentence(ask):
    def reply(q, n):
        text = "I monitor Linux servers with Prometheus." if q.get("refused") else "I built every kind of Linux server in the world."
        return {"answer": text, "lines": [at(n, "Job 1 tasks")]}
    item, model = ask("Describe your experience with Linux", reply)
    assert item["answer"] == "I monitor Linux servers with Prometheus." and "in the world" in model.calls[1][2][0]["refused"]


def test_when_the_wording_stays_unproven_his_own_lines_are_used(ask):
    item, model = ask("Describe your professional experience in customer-facing roles", lambda q, n: {
        "answer": "I am a passionate communicator who delights 500 clients every single day.", "lines": [at(n, "Job 2 tasks"), at(n, "Job 1 tasks")]})
    assert len(model.calls) == 2 and item["status"] == "answered"
    assert item["answer"] == "I resolved customer tickets for a phone network. I answer calls from customers during outages."


EVIDENCE = [  # (heading, a line "tool: where it was used", tool, used?) as the generated Master Prompt writes them
    ("Skills with evidence", "Terraform: used for the network setup at Tarnvik Example Hosting", "Terraform", True), ("Skills with evidence", "Prometheus and Grafana: alarms for 20 servers", "Grafana", True),
    ("Technical skills", "- Ansible: server setup in production", "Ansible", True), ("Skills", "Linux administration: daily work on Ubuntu servers", "Linux", True), ("Skills", "Containers: Docker, Kubernetes (EKS), Helm", "Kubernetes", True),
    ("Skills", "Skills: Docker (Compose), Kubernetes (EKS, AKS)", "AKS", True), ("Skills with evidence", "Kafka: only read about it", "Kafka", False), ("Skills with evidence", "Kafka: a colleague runs it", "Kafka", False),
    ("Skills with evidence", "Kafka: not used yet", "Kafka", False), ("Skills with evidence", "Kafka: planned for 2027", "Kafka", False), ("Skills with evidence", "Kafka: basics from an online course", "Kafka", False),
    ("Skills to learn", "Kafka: message streams for the shop", "Kafka", False), ("Skills I want", "Kafka: message streams", "Kafka", False), ("Missing skills", "Kafka: asked for in many postings", "Kafka", False),
    ("Target role", "Kafka: message streams", "Kafka", False), ("Skills", "Kafka (learning): message streams", "Kafka", False), ("Skills", "Skills: Docker, Kafka (learning)", "Kafka", False),
    ("Skills with evidence", "Kafka: the team of the vendor used it for orders", "Kafka", False), ("Skills with evidence", "Kafka: interested in using it for orders", "Kafka", False),
]


@pytest.mark.parametrize("heading,line,tool,used", EVIDENCE, ids=[f"{n}-{re.sub('[^a-z]+', '-', (h + ' ' + x).lower())[:70]}" for n, (h, x, _, _) in enumerate(EVIDENCE)])
def test_a_tool_with_the_place_where_it_was_used(heading, line, tool, used):
    data = blob(f"## {heading}\n{line}\n## Other facts\nI like hiking.\n")
    assert tuple(w for w in YN if not proof.supports(asked(f"Do you have experience with {tool}?", YN), w, line, data, YN)) == (("Yes",) if used else ())
    assert proof.supports(asked(f"Are you a certified {tool} expert?", YN), "Yes", line, data, YN)


@pytest.mark.parametrize("claim,told", [("I have used Terraform for the network and EKS setup.", True), ("I used Ansible for server setup.", True), ("I used Ansible for the EKS setup.", False), ("I set up EKS with Ansible.", False),
                                        ("I used Oracle.", False), ("I used Python for Oracle.", True), ("I have worked with Oracle.", False)])
def test_what_a_tool_was_used_for_may_be_repeated(claim, told):
    data = blob("## Skills with evidence\nTerraform: used for the network and EKS setup at Tarnvik Example Hosting\nAnsible: server setup in production\n## Other facts\nI used Python for Oracle.\n")
    a = asked("Describe your experience with infrastructure")
    assert (not proof.prose_ok(a, claim, "I used Python for Oracle.\nAnsible: server setup in production\nTerraform: used for the network and EKS setup at Tarnvik Example Hosting", data, JOB)) is told


def test_the_last_fallback_finds_his_sentences_by_itself(ask, monkeypatch):
    monkeypatch.setitem(PEOPLE, "evidence", "## Skills with evidence\nTerraform: used for the network setup at Tarnvik Example Hosting\nAnsible: server setup in production\nKafka: only read about it\n"
                                            "## Work experience\nJob 1 title: Engineer\nJob 1 end: present\nJob 1 tasks: I plan the holidays of the team. I check backups.\n")
    boast = {"answer": "I am a world leader in this field with 300 projects.", "lines": [1]}
    item, model = ask("Describe your experience with infrastructure as code", lambda q, n: {**boast, "lines": [at(n, "Job 1 title")]}, who="evidence")
    assert item["answer"] == "I used Terraform for the network setup at Tarnvik Example Hosting. I used Ansible for server setup in production." and len(model.calls) == 2
    for question in ("Describe your experience with Kafka", "Describe how you handle conflicts", "Describe your experience with Azure", "Describe your background"):
        item, _ = ask(question, lambda q, n: {**boast, "lines": [at(n, "Job 1 title")]}, who="evidence")
        assert item["status"] == "needs_user", (question, item["answer"])


DUTIES = """## Work experience
Job 1 title: Operations Engineer
Job 1 end: present
Job 1 tasks: Write Terraform modules for 3 accounts; plan the weekly updates. Team meetings every day.
Job 1 tools: Terraform, Ansible, Docker
Job 2 title: Junior Operator
Job 2 end: 2020-05
Job 2 tasks: Monitor Linux servers at night. Wrote shift reports.
## Skill years
Ansible: 2 years
"""


@pytest.mark.parametrize("question,starts,answer", [
    ("What is your own experience of infrastructure defined in code?", ("Job 1 tasks", "Ansible"), "I write Terraform modules for 3 accounts. I have 2 years of experience with Ansible."),
    ("What is your own experience of infrastructure defined in code?", ("Job 1 tools",), "I write Terraform modules for 3 accounts. I have 2 years of experience with Ansible."),
    ("Describe your experience with containers", ("Job 1 tools",), "I have used Docker."),
    ("Describe your experience with Linux", ("Job 2 tasks",), None),  # a job that is over: "I monitor" is not true today
    ("Describe your experience with Kubernetes", ("Job 1 tools", "Job 1 tasks"), None)])
def test_duties_and_lists_become_plain_true_sentences(ask, monkeypatch, question, starts, answer):
    monkeypatch.setitem(PEOPLE, "duties", DUTIES)
    item, _ = ask(question, lambda q, n: {"answer": "I am a world leader in this field with 300 projects.", "lines": [at(n, s) for s in starts]}, who="duties")
    assert (item["answer"] or None) == answer


def test_one_unusable_line_does_not_spoil_the_others(ask, monkeypatch):
    monkeypatch.setitem(PEOPLE, "mixed", "## Skill years\nLinux: 4 years\nDocker: 1 year\n## Other facts\nI run Linux servers and answer the phone +31 20 555 0199 at night.\nI want to run Linux on a ship.\nI moved 6 services to Docker containers.\n")
    item, _ = ask("Describe your experience with Linux, virtualisation, networking and containers", lambda q, n: {"answer": "I am the best Linux expert of the whole country.", "lines": [1]}, who="mixed")
    assert item["answer"] == "I have 4 years of experience with Linux. I have 1 year of experience with Docker. I moved 6 services to Docker containers."


def test_a_sentence_that_only_implies_the_thing_comes_after_one_that_names_it(ask, monkeypatch):
    monkeypatch.setitem(PEOPLE, "scripts", "## Other facts\nI built order services with FastAPI.\nI wrote Bash scripts for the night backup.\n")
    item, _ = ask("Describe your scripting experience", lambda q, n: {"answer": "I am the best script author of the whole country.", "lines": []}, who="scripts")
    assert item["answer"] == "I wrote Bash scripts for the night backup."


def test_his_own_lines_help_also_when_the_second_call_fails(ask, monkeypatch):
    def reply(q, n):
        if q.get("refused"):
            raise llm.LLMError("down", status=503)
        return {"answer": "I am a passionate communicator with 500 happy clients.", "lines": [at(n, "Job 2 tasks")]}
    item, model = ask("Describe your professional experience in customer-facing roles", reply, max_chars=60)
    assert len(model.calls) == 2 and item["answer"] == "I resolved customer tickets for a phone network."


@pytest.mark.parametrize("who,question,start", [("ops", "Describe your experience with Java", "Note on Java"), ("books", "Describe your experience with audits", "Note on audits"), ("books", "Describe your experience with EKS", "Note on EKS"),
                                                ("nurse", "Describe your experience with children", "Note on children"), ("ops", "Describe your experience with React", "Project 1 tools"), ("ops", "Describe your experience with React", "Project 1 my part")])
def test_lines_that_deny_it_or_tell_of_others_never_become_his_story(ask, who, question, start):
    item, _ = ask(question, lambda q, n: {"answer": "I have done this with great success for 7 years.", "lines": [at(n, start)]}, who=who)
    assert item["status"] == "needs_user", item["answer"]


def test_the_system_prompt_says_what_the_checker_demands(ask):
    _, model = ask("Describe your experience with Linux", lambda q, n: {"answer": "I monitor Linux servers with Prometheus.", "lines": [at(n, "Job 1 tasks")]})
    prompt, system, _ = model.calls[0]
    assert '"lines"' in system and "[#" in system and "expects" in system
    assert len(system) < 9000, "a small model does not follow a longer one"
    numbers = [int(n) for n in re.findall(r"(?m) \[#(\d+)\]$", prompt)]
    assert numbers == list(range(1, len(numbers) + 1))
    assert "[#" not in prompt.split("DATA — JOB CONTEXT")[1], "the posting and the questions are no evidence"


def test_a_form_does_not_wait_for_ever(monkeypatch, tmp_path):
    monkeypatch.setattr(form_qa.core, "DB_PATH", tmp_path / "slow.db")
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")
    monkeypatch.setattr(llm, "available", lambda *_: (True, ""))
    now = [0.0]
    monkeypatch.setattr(mpq, "_clock", lambda: now[0])
    calls = []

    def slow(*a, **k):
        calls.append(1)
        now[0] += 21
        return {"answers": []}
    monkeypatch.setattr(llm, "chat_json", slow)
    questions = [{"id": str(i), "question": f"Describe your experience with Linux and topic {chr(65 + i % 26)}{i}", "options": [], "kind": "textarea"} for i in range(60)]
    out = mpq.answer_questions(questions, job=JOB, profile={"applicant": {"master_prompt": OPS}, "search": {}, "llm": {}}, cfg={})
    assert len(calls) <= 3 and len(out) == 60 and all(x["status"] == "needs_user" for x in out)
