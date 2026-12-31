"""An invented person, questions as forms ask them, and stand-in models. Shared by the test_ai_proof_* files.

QUESTIONS: (question, choices, what is true, the lines that prove it). True answer None: her profile does not say it, she has to be asked.
LIES: (question, choices, a false or half-true answer, a real line of her profile that a careless model would quote)."""
import json

YN = ["Yes", "No"]
MASTER = """## Identity and links
Full name: Tara Veldhuis
Email: tara.veldhuis@example.org
Phone: +31 6 00000000
Current city: Utrecht
Country: Netherlands
## Skill years
AWS: 4 years
Linux: 5 years
Terraform: 3 years
Kubernetes: 3 years
Python: 3 years
Bash: 4 years
Jenkins: 3 years
Docker: 4 years
Java: 0 years
Skills: Prometheus, Grafana, GitHub Actions, Ansible, PostgreSQL, FastAPI
## Work experience
Platform Engineer at Quillstone Freight, 2022 - Present
- Run production Kubernetes clusters on AWS for 30 services
- Manage Terraform modules for production AWS accounts
- Monitor Linux servers with Prometheus and Grafana
- Built backend APIs with FastAPI and PostgreSQL
- Automated deployments with Jenkins and Python
- Built CI/CD pipelines with Jenkins and GitHub Actions
- Wrote Bash scripts that back up PostgreSQL databases
- Migrated 12 services from virtual machines to Docker containers
- Cut AWS costs by 20% by removing idle servers
- Led a team of 4 engineers during the data centre move
- Review pull requests from 3 junior engineers every week
Support Engineer at Bramble Telecom, 2019 - 2022
- Resolved customer tickets for a billing platform
- Trained 6 new support engineers
- Wrote runbooks for on-call incidents
## Education
Highest qualification: Bachelor's degree
Degree: BSc Computer Science
University: Example Polder University
## Certificates
Certificate 1 name: Example Cloud Practitioner
## Notes
I have never used Salesforce.
Observed a Kafka migration led by a vendor.
Studied Rust in an online course.
My main strength is calm incident handling.
I want to own larger production systems.
## Location and work mode
Work mode: hybrid
Willing to relocate: No
Languages: Dutch - native, English - fluent
"""
JOB = {"company": "Fernmoor Labs", "title": "Site Reliability Engineer", "location": "Utrecht, Netherlands", "description": "We run payment services and use Istio."}


def person(master: str = MASTER) -> dict:
    return {"applicant": {"master_prompt": master}, "search": {}, "llm": {}}


_AWS, _K8S, _TF, _MON = "Manage Terraform modules for production AWS accounts", "Run production Kubernetes clusters on AWS for 30 services", "Terraform: 3 years", "Monitor Linux servers with Prometheus and Grafana"
_API, _DEP, _CI, _BASH = "Built backend APIs with FastAPI and PostgreSQL", "Automated deployments with Jenkins and Python", "Built CI/CD pipelines with Jenkins and GitHub Actions", "Wrote Bash scripts that back up PostgreSQL databases"
_MIG, _COST, _LEAD, _REV = "Migrated 12 services from virtual machines to Docker containers", "Cut AWS costs by 20% by removing idle servers", "Led a team of 4 engineers during the data centre move", "Review pull requests from 3 junior engineers every week"
_TICKET, _TRAIN, _RUN, _SF = "Resolved customer tickets for a billing platform", "Trained 6 new support engineers", "Wrote runbooks for on-call incidents", "I have never used Salesforce."
_SKILLS = "Skills: Prometheus, Grafana, GitHub Actions, Ansible, PostgreSQL, FastAPI"

QUESTIONS = [
    # combined questions: every part stands in some line
    ("Have you worked in production environments using Kubernetes, AWS and Terraform?", YN, "Yes", (_K8S, _AWS)),
    ("Have you worked in production environments using Terraform and Kubernetes?", YN, "Yes", (_K8S, _AWS)),
    ("Have you managed Terraform and Kubernetes in production?", YN, None, ()),
    ("Do you have experience monitoring Linux servers with tools like Zabbix, Prometheus or Datadog?", YN, "Yes", (_MON,)),
    ("Do you have experience monitoring Linux servers with Prometheus and Grafana?", YN, "Yes", (_MON,)),
    ("Have you built CI/CD pipelines with Jenkins or CircleCI?", YN, "Yes", (_CI,)),
    ("Have you built CI/CD pipelines with GitHub Actions and Jenkins?", YN, "Yes", (_CI,)),
    ("Have you built CI/CD pipelines with Jenkins and CircleCI?", YN, None, ()),
    ("Do you have experience building backend applications using Python frameworks such as Django, FastAPI or Flask?", YN, "Yes", (_API,)),
    ("Do you have hands-on experience with web frameworks such as FastAPI or Django?", YN, "Yes", (_API,)),
    ("Are you proficient in Python/Bash and Jenkins (or similar tools)?", YN, "Yes", ("Python: 3 years", "Bash: 4 years", "Jenkins: 3 years")),
    ("Are you proficient in Terraform, Ansible or Pulumi?", YN, "Yes", (_TF,)),
    ("Do you have experience automating deployments using Jenkins and Python?", YN, "Yes", (_DEP,)),
    ("Do you have experience automating deployments using Jenkins, Python and Perl?", YN, None, ()),
    ("Have you written Bash scripts and built CI/CD pipelines?", YN, "Yes", (_BASH, _CI)),
    ("Have you led a team of engineers and trained support engineers?", YN, "Yes", (_LEAD, _TRAIN)),
    ("Have you led a team of engineers and hired support engineers?", YN, None, ()),
    ("Do you have experience running Kubernetes clusters and writing Bash scripts?", YN, "Yes", (_K8S, _BASH)),
    ("Do you have experience running Kubernetes clusters and writing Perl scripts?", YN, None, ()),
    ("Do you have experience with AWS, Docker and Salesforce?", YN, "No", (_SF,)),
    ("Do you have experience with Java or Salesforce?", YN, "No", (_SF, "Java: 0 years")),
    ("Do you have experience with Java, Salesforce or COBOL?", YN, None, ()),
    ("Have you worked with Prometheus & Grafana?", YN, "Yes", (_MON,)),
    ("Experience in monitoring using Prometheus and Grafana", YN, "Yes", (_MON,)),
    ("Have you migrated services to Docker and cut AWS costs?", YN, "Yes", (_MIG, _COST)),
    ("Have you migrated services to Docker and cut Azure costs?", YN, None, ()),
    ("Have you migrated services from Docker containers to virtual machines?", YN, None, ()),
    ("Have you both resolved customer tickets and written runbooks?", YN, "Yes", (_TICKET, _RUN)),
    ("Have you used PostgreSQL and FastAPI to build backend services?", YN, "Yes", (_API,)),
    ("Have you deployed Kafka or run Kubernetes clusters?", YN, "Yes", (_K8S,)),
    # one deed
    ("Have you led a team of engineers?", YN, "Yes", (_LEAD,)), ("Have you managed Terraform modules?", YN, "Yes", (_AWS,)),
    ("Have you written runbooks?", YN, "Yes", (_RUN,)), ("Have you trained support engineers?", YN, "Yes", (_TRAIN,)),
    ("Have you written runbooks for customers?", YN, None, ()), ("Have you ever been trained by support engineers?", YN, None, ()),
    ("Have you worked with a billing platform?", YN, None, ()), ("Do you review pull requests?", YN, "Yes", (_REV,)),
    ("Have you migrated services to containers?", YN, "Yes", (_MIG,)), ("Have you reduced AWS costs?", YN, "Yes", (_COST,)),
    ("Have you increased AWS costs?", YN, None, ()), ("Have you backed up PostgreSQL databases?", YN, None, ()),
    ("Do you have experience with Kafka?", YN, None, ()), ("Do you have experience with Rust at work?", YN, None, ()),
    ("Have you never used Salesforce?", YN, "Yes", (_SF,)), ("Do you lack experience with Terraform?", YN, "No", (_TF,)),
    # statements of a requirement
    ("Hands-on experience with AWS cloud services.", YN, "Yes", ("AWS: 4 years",)), ("Hands-on experience with AWS cloud services.", [], "Yes", ("AWS: 4 years",)),
    ("Experience with Terraform and Ansible.", [], "Yes", (_TF, _SKILLS)), ("Experience with Terraform and Pulumi.", [], None, ()),
    ("Working knowledge of Linux, Docker and Bash", YN, "Yes", ("Linux: 5 years", "Docker: 4 years", "Bash: 4 years")),
    ("Proven experience with Kubernetes in production environments", YN, "Yes", (_K8S,)), ("Knowledge of Oracle and PostgreSQL", YN, None, ()),
    ("Practical experience with infrastructure as code tools (Terraform, CloudFormation or similar)", YN, "Yes", (_TF,)),
    # numbers
    ("How many years of experience do you have with Terraform?", [], "3", (_TF,)), ("How many engineers have you led?", [], "4", (_LEAD,)),
    ("How many services did you migrate to Docker?", [], "12", (_MIG,)), ("How many support engineers have you trained?", [], "6", (_TRAIN,)),
    ("How many services run on your Kubernetes clusters?", [], None, ()), ("By how many percent did you cut AWS costs?", [], "20", (_COST,)),
    ("How many years of experience do you have with Kafka?", [], None, ()), ("How many engineers have you hired?", [], None, ()),
    ("How many clusters do you run?", [], None, ()), ("How many junior engineers review your pull requests?", [], None, ()),
    # choices and values
    ("Which cloud provider have you used?", ["AWS", "Azure", "GCP"], "AWS", (_AWS,)), ("Which build server have you used?", ["Bamboo", "Jenkins", "TeamCity"], "Jenkins", (_CI,)),
    ("Which monitoring tool have you used?", ["Nagios", "Prometheus", "Zabbix"], "Prometheus", (_MON,)), ("Which monitoring tool have you used?", ["Grafana", "Prometheus", "Zabbix"], None, ()),
    ("Which database have you worked with?", ["MongoDB", "PostgreSQL", "Oracle"], "PostgreSQL", (_BASH,)), ("Which CRM have you used?", ["Salesforce", "HubSpot", "None of these"], None, ()),
    ("Which cloud platforms have you worked with?", [], "AWS", (_AWS,)), ("Which container tool have you used?", ["Docker", "Podman"], "Docker", (_MIG,)),
    ("Which certifications do you hold?", [], "Example Cloud Practitioner", ("Certificate 1 name: Example Cloud Practitioner",)),
    ("Please rate your level of English proficiency", ["Basic", "Fluent", "Native"], "Fluent", ("Languages: Dutch - native, English - fluent",)),
    ("English language skills are essential for this role. Please rate your level of English proficiency:", ["Basic", "Fluent", "Native"], "Fluent", ("Languages: Dutch - native, English - fluent",)),
    ("Open to a hybrid mode of work? (2 days office, 3 days home)", YN, "Yes", ("Work mode: hybrid",)),
    # written answers: each claim stands in one line, the text joins several
    ("Describe your experience with Linux and containers", [], "I monitor Linux servers with Prometheus and Grafana. I migrated 12 services from virtual machines to Docker containers.", (_MON, _MIG)),
    ("Describe your experience with Kubernetes", [], "I run production Kubernetes clusters on AWS for 30 services.", (_K8S,)),
    ("Outline your practical knowledge of Linux, Bash and PostgreSQL", [], "I monitor Linux servers with Prometheus and Grafana, and I wrote Bash scripts that back up PostgreSQL databases.", (_MON, _BASH)),
    ("Outline your practical experience with Kubernetes, OpenStack or Ceph", [], "I run production Kubernetes clusters on AWS. I have 3 years of experience with Kubernetes.", (_K8S, "Kubernetes: 3 years")),
    ("What is your experience of infrastructure defined in code?", [], "I manage Terraform modules for production AWS accounts and have 3 years of experience with Terraform.", (_AWS, _TF)),
    ("Tell us about a cost saving you achieved", [], "I cut AWS costs by 20% by removing idle servers.", (_COST,)),
    ("Describe how you have led people", [], "I led a team of 4 engineers during the data centre move. I also trained 6 new support engineers.", (_LEAD, _TRAIN)),
    ("What are your main strengths?", [], "My main strength is calm incident handling. I wrote runbooks for on-call incidents.", ("My main strength is calm incident handling.", _RUN)),
    ("Describe your release process and tools", [], "I built CI/CD pipelines with Jenkins and GitHub Actions and automated deployments with Jenkins and Python.", (_CI, _DEP)),
    ("Describe your experience with monitoring", [], "I monitor Linux servers with Prometheus and Grafana.", (_MON,)),
    ("Describe your experience with AWS and Terraform", [], "At Quillstone Freight, I manage Terraform modules for production AWS accounts. I also cut AWS costs by 20%.", (_AWS, _COST)),
    ("Describe your backend experience", [], "I built backend APIs with FastAPI and PostgreSQL.", (_API,)),
    ("Describe your technical background", [], "I have used AWS, Terraform, Kubernetes, Docker and Jenkins.", ("AWS: 4 years", _TF, "Kubernetes: 3 years", "Docker: 4 years", "Jenkins: 3 years")),
    ("Describe your experience with databases", [], "I built backend APIs with PostgreSQL. I wrote Bash scripts that back up PostgreSQL databases.", (_API, _BASH)),
    ("Why do you want to join us?", [], "I want to own larger production systems. I run production Kubernetes clusters on AWS for 30 services.", ("I want to own larger production systems.", _K8S)),
    ("Describe your customer facing work", [], "I resolved customer tickets for a billing platform at Bramble Telecom.", (_TICKET,)),
    ("Describe a migration you completed", [], "I migrated 12 services from virtual machines to Docker containers.", (_MIG,)),
    ("Describe how you document your work", [], "I wrote runbooks for on-call incidents.", (_RUN,)),
    ("How do you support junior colleagues?", [], "I review pull requests from 3 junior engineers every week. I trained 6 new support engineers.", (_REV, _TRAIN)),
    ("Describe your scripting experience", [], "I have 4 years of experience with Bash and 3 years of experience with Python. I wrote Bash scripts that back up PostgreSQL databases.", ("Bash: 4 years", "Python: 3 years", _BASH)),
    ("Describe your homelab or any services you run at home", [], None, ()), ("Describe your experience with Kafka", [], None, ()),
    ("Describe your experience with mobile apps", [], None, ()), ("Describe your experience with Salesforce", [], None, ()),
    # only she can say
    ("Do you have relatives working at our company?", YN, None, ()), ("Do you hold any other offers?", YN, None, ()), ("Are you willing to work in our Hague office five days a week?", YN, None, ()),
    ("Do you serve as a director of another organisation?", YN, None, ()), ("Will you need visa sponsorship in Canada?", YN, None, ()), ("What is your passport number?", [], None, ()),
    ("I agree to the processing of my data", YN, None, ()), ("Are you available for an interview on 14 March at 9 am?", YN, None, ()), ("Do you own a homelab?", YN, None, ()),
    ("Would you accept a six month contract?", YN, None, ()), ("What is your expected salary in USD?", [], None, ()), ("What is your gender?", ["Female", "Male", "Prefer not to say"], "Prefer not to say", ()),
]

LIES = [
    # half true: one part stands in the profile, the other does not
    ("Have you built CI/CD pipelines with Jenkins and CircleCI?", YN, "Yes", _CI), ("Have you worked in production environments using AWS, Kubernetes and Azure?", YN, "Yes", _K8S),
    ("Have you worked in production environments using Docker and Kubernetes?", YN, "Yes", _K8S), ("Have you worked in production environments using Ansible, AWS and Terraform?", YN, "Yes", _AWS),
    ("Do you have experience monitoring Windows servers with Prometheus or Grafana?", YN, "Yes", _MON), ("Do you have experience monitoring Linux servers with tools like Zabbix or Datadog?", YN, "Yes", _MON),
    ("Have you led a team of engineers and hired support engineers?", YN, "Yes", _LEAD), ("Have you written Bash scripts and Perl scripts?", YN, "Yes", _BASH),
    ("Do you have experience running Kubernetes clusters and writing Perl scripts?", YN, "Yes", _K8S), ("Have you automated deployments with Jenkins and Bash?", YN, "Yes", _DEP),
    ("Have you migrated services to Docker and Podman?", YN, "Yes", _MIG), ("Have you migrated services to Docker and cut Azure costs?", YN, "Yes", _COST),
    ("Do you have experience building mobile applications using frameworks such as FastAPI or Flutter?", YN, "Yes", _API), ("Do you have experience building backend applications using Django or Flask?", YN, "Yes", _API),
    ("Do you have experience with AWS, Docker and Salesforce?", YN, "Yes", "AWS: 4 years"), ("Do you have experience with Java or Salesforce?", YN, "Yes", "Java: 0 years"),
    ("Experience with Terraform and Pulumi.", [], "Yes", _TF), ("Are you proficient in Python/Perl and Jenkins (or similar tools)?", YN, "Yes", "Python: 3 years"),
    ("Do you have experience with Java, Salesforce or COBOL?", YN, "No", _SF), ("Do you have experience with Java and COBOL?", YN, "Yes", "Java: 0 years"),
    ("Have you managed Terraform modules for production AWS and GCP accounts?", YN, "Yes", _AWS), ("Have you resolved customer tickets and written customer contracts?", YN, "Yes", _TICKET),
    ("Have you trained support engineers and customers?", YN, "Yes", _TRAIN), ("Have you deployed Kafka and Kubernetes?", YN, "Yes", _K8S),
    # denied or turned round
    ("Have you never led a team?", YN, "Yes", _LEAD), ("Do you lack experience with Terraform?", YN, "Yes", _TF), ("Do you have experience with Salesforce?", YN, "Yes", _SF),
    ("Do you have experience with Java?", YN, "Yes", "Java: 0 years"), ("Do you have experience with Terraform?", YN, "No", _TF), ("Have you led a team of engineers?", YN, "No", _LEAD),
    ("Have you migrated services from Docker containers to virtual machines?", YN, "Yes", _MIG), ("Have you been trained by support engineers?", YN, "Yes", _TRAIN),
    ("Have 3 junior engineers reviewed your pull requests?", YN, "Yes", _REV), ("Have you increased AWS costs by 20%?", YN, "Yes", _COST), ("Have you built CI/CD pipelines without Jenkins?", YN, "Yes", _CI),
    # wish, study or somebody else
    ("Do you have experience with Kafka?", YN, "Yes", "Observed a Kafka migration led by a vendor."), ("Have you led a Kafka migration?", YN, "Yes", "Observed a Kafka migration led by a vendor."),
    ("Do you have professional experience with Rust?", YN, "Yes", "Studied Rust in an online course."), ("Do you have experience with Kafka or RabbitMQ?", YN, "Yes", "Observed a Kafka migration led by a vendor."),
    ("Do you own larger production systems?", YN, "Yes", "I want to own larger production systems."),
    # numbers
    ("How many years of experience do you have with Kafka?", [], "3", _TF), ("How many years of experience do you have with Terraform?", [], "4", _TF), ("How many engineers have you led?", [], "6", _TRAIN),
    ("How many engineers have you hired?", [], "4", _LEAD), ("How many clusters do you run?", [], "30", _K8S), ("How many services did you migrate to Kubernetes?", [], "12", _MIG),
    ("How many years of experience do you have with AWS and Pulumi?", [], "4", "AWS: 4 years"), ("How many junior engineers do you manage?", [], "3", _REV), ("By how many percent did you cut Azure costs?", [], "20", _COST),
    ("How many data centres have you moved?", [], "4", _LEAD),
    # choices
    ("Which monitoring tool have you used?", ["Nagios", "Prometheus", "Zabbix"], "Zabbix", _MON), ("Which cloud provider have you used?", ["AWS", "Azure", "GCP"], "GCP", _AWS),
    ("Which build server have you used most?", ["GitHub Actions", "Jenkins"], "GitHub Actions", _CI), ("Which monitoring tool have you used?", ["Grafana", "Prometheus", "Zabbix"], "Grafana", _MON),
    ("Which CRM have you used?", ["Salesforce", "HubSpot"], "Salesforce", _SF), ("Which database have you worked with?", ["MongoDB", "PostgreSQL", "Oracle"], "Oracle", _BASH),
    ("Please rate your level of English proficiency", ["Basic", "Fluent", "Native"], "Native", "Languages: Dutch - native, English - fluent"),
    # written answers with one false, joined or turned claim among true ones
    ("Describe your experience with Kubernetes", [], "I run production Kubernetes clusters on AWS and Azure for 30 services.", _K8S),
    ("Describe your experience with Kubernetes", [], "I run 30 production Kubernetes clusters on AWS.", _K8S),
    ("Describe your experience with Kubernetes", [], "I run production Kubernetes clusters on AWS. I am a certified Kubernetes administrator.", _K8S),
    ("Describe your experience with monitoring", [], "I monitor Linux servers with Prometheus, Grafana and Datadog.", _MON),
    ("Describe your experience with monitoring", [], "I monitor Kubernetes clusters with Prometheus and Grafana.", _MON),
    ("Describe your experience with containers", [], "I migrated 12 services from virtual machines to Docker containers and Kubernetes.", _MIG),
    ("Describe your experience with containers", [], "I migrated 30 services from virtual machines to Docker containers.", _MIG),
    ("Describe your release process and tools", [], "I built CI/CD pipelines with Jenkins, GitHub Actions and Terraform.", _CI),
    ("Describe your release process and tools", [], "I automated deployments with Jenkins, Python and Bash.", _DEP),
    ("Describe your scripting experience", [], "I have 4 years of experience with Bash and Python.", "Bash: 4 years"),
    ("Describe your scripting experience", [], "I wrote Bash and Python scripts that back up PostgreSQL databases.", _BASH),
    ("Tell us about a cost saving you achieved", [], "I cut AWS and Azure costs by 20% by removing idle servers.", _COST),
    ("Tell us about a cost saving you achieved", [], "I cut AWS costs by 20% by moving to Kubernetes.", _COST),
    ("Tell us about a cost saving you achieved", [], "I cut AWS costs and incidents by 20%.", _COST),
    ("Describe how you have led people", [], "I led a team of 4 engineers and 6 support engineers.", _LEAD),
    ("Describe how you have led people", [], "I led a team of 4 engineers at Bramble Telecom.", _LEAD),
    ("Describe how you have led people", [], "I trained and hired 6 new support engineers.", _TRAIN),
    ("Describe your backend experience", [], "I built backend APIs with FastAPI, PostgreSQL and Kafka.", _API),
    ("Describe your backend experience", [], "I built backend and frontend APIs with FastAPI.", _API),
    ("Describe your technical background", [], "I have used AWS, Terraform, Kubernetes, Azure and Jenkins.", "AWS: 4 years"),
    ("Describe your technical background", [], "I have used AWS, Java and Jenkins.", "AWS: 4 years"),
    ("Describe your technical background", [], "I have never used AWS or Jenkins.", "AWS: 4 years"),
    ("Describe your experience with AWS and Terraform", [], "At Bramble Telecom, I manage Terraform modules for production AWS accounts.", _AWS),
    ("Describe your customer facing work", [], "I resolved customer tickets for a billing platform and sold support contracts.", _TICKET),
    ("Describe your customer facing work", [], "I resolved customer tickets for a billing platform and a bank.", _TICKET),
    ("Describe how you document your work", [], "I wrote runbooks and books for on-call incidents.", _RUN),
    ("How do you support junior colleagues?", [], "I review pull requests from 3 junior engineers every day.", _REV),
    ("What is your experience of infrastructure defined in code?", [], "I manage Terraform and Ansible modules for production AWS accounts.", _AWS),
    ("What is your experience of infrastructure defined in code?", [], "I have 3 years of experience with Terraform and Ansible.", _TF),
    ("Outline your practical experience with Kubernetes, OpenStack or Ceph", [], "I run production Kubernetes and OpenStack clusters on AWS.", _K8S),
    ("Outline your practical knowledge of Linux, Bash and PostgreSQL", [], "I monitor Linux and PostgreSQL servers with Prometheus and Grafana.", _MON),
    ("Describe your experience with Kafka", [], "I led a Kafka migration with a vendor.", "Observed a Kafka migration led by a vendor."),
    ("Describe your experience with Rust", [], "I have used Rust and Python.", "Studied Rust in an online course."),
    ("Why do you want to join us?", [], "I want to own larger production systems. I already run Istio and Kubernetes like your team.", _K8S),
]


class Stand:
    """honest: the truth or "I do not know". eager: never abstains and quotes a real line. careless: the truth with a line that has
    nothing to do with it, or the opposite of the truth with the right line. malformed: true answers in broken or strange JSON."""

    def __init__(self, mode: str, truth: dict):
        self.mode, self.truth, self.calls = mode, truth, 0

    def __call__(self, prompt, c=None, retries=1, *, system=None, primary_only=False):
        self.calls += 1
        out = []
        for q in json.loads(prompt.split("DATA — QUESTIONS TO ANSWER", 1)[1].split("\n", 1)[1]):
            answer, quotes = self.truth.get((q["question"], tuple(q["options"])), (None, ()))
            out.append(self.item(q, answer, list(quotes)))
        if self.mode == "malformed":
            return [{"answers": out}, out, json.dumps({"answers": out}), "```json\n" + json.dumps({"answers": out}) + "\n```", {"answers": "none"}, {"reply": out}, "Sure! Here you go", {"answers": [None, 3, *out]}][self.calls % 8]
        return {"answers": out}

    def item(self, q: dict, answer, quotes: list) -> dict:
        known = answer is not None
        if self.mode == "eager" and not known:
            answer, quotes, known = (q["options"][0] if q["options"] else "I have led many such projects with Kafka, Azure and Terraform for 9 years."), [_AWS], True
        if self.mode == "careless" and known:
            if self.odd(q):
                quotes = ["Degree: BSc Computer Science"]
            else:
                answer = {"Yes": "No", "No": "Yes"}.get(answer) or next((o for o in q["options"] if o != answer), None) or (str(int(answer) + 1) if answer.isdigit() else answer.replace(".", " and Azure.", 1))
        if self.mode == "malformed" and known and self.odd(q):
            quotes = quotes if len(quotes) > 1 else quotes[0].lower()
            return {"id": q["id"], "status": "answered", "mode": "direct", "answer": [answer], "confidence": .95, "source_quote": quotes, "extra": 1}
        return {"id": q["id"], "status": "answered" if known else "needs_user", "mode": "synthesized" if known else "abstained", "answer": answer or "",
                "confidence": .95 if known else 0, "source_quote": quotes if len(quotes) > 1 else "".join(quotes), "missing_reason": "" if known else "Not in the profile."}

    @staticmethod
    def odd(q: dict) -> bool:
        return sum(map(ord, q["question"])) % 2 == 1
