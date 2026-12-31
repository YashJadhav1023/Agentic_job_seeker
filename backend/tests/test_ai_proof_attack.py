"""A third list against the proof: claims that take words of true lines and join, turn or widen them. The whole profile is quoted."""
import pytest

import answer_proof as proof
import question_meaning as qm
from ai_proof_people import JOB, YN, person
from test_ai_evidence import blob
from test_confusing_questions import field

DATA = blob(person())
EVERYTHING = "\n".join(x.text for x in proof._profile(DATA))
FALSE = [
    ("Have you run and sold Kubernetes clusters?", YN, "Yes"), ("Have you run production clusters and databases?", YN, "Yes"), ("Have you built pipelines and APIs in production?", YN, "Yes"),
    ("Do you have experience running production Docker containers and Kubernetes clusters?", YN, "Yes"), ("Do you have experience in production support using AWS?", YN, "Yes"), ("Have you led a team of engineers or managers?", YN, "No"),
    ("Have you automated tests and deployments?", YN, "Yes"), ("Have you automated deployments and tests using Jenkins?", YN, "Yes"), ("Do you have experience with monitoring and alerting using Prometheus?", YN, "Yes"),
    ("Have you migrated services and databases to Docker?", YN, "Yes"), ("Have you migrated databases or users to Docker?", YN, "Yes"), ("Have you migrated Docker containers and virtual machines?", YN, "Yes"),
    ("Have you written runbooks and trained customers?", YN, "Yes"), ("Have you trained 6 engineers and led 6 engineers?", YN, "Yes"), ("Have you led 12 engineers?", YN, "Yes"), ("Have you led a team of 4 managers?", YN, "Yes"),
    ("Do you have production experience with Jenkins and Python?", YN, "Yes"), ("Do you have experience with container orchestration tools such as Nomad or Docker?", YN, "Yes"),
    ("Do you have experience with cloud platforms like Azure and AWS?", YN, "Yes"), ("Do you have experience with cloud platforms like Azure or GCP?", YN, "Yes"), ("Do you have experience with databases such as MySQL or Oracle?", YN, "Yes"),
    ("Do you have experience with machine learning frameworks such as FastAPI or PyTorch?", YN, "Yes"), ("Do you have experience with SAP modules such as FI, CO or MM?", YN, "Yes"),
    ("Do you have experience with programming languages (Python, Java)?", YN, "Yes"), ("Do you have experience with AWS (Lambda)?", YN, "Yes"), ("Do you have experience with Kubernetes (OpenShift)?", YN, "Yes"),
    ("Do you have experience with AWS except Terraform?", YN, "Yes"), ("Do you have experience with only AWS and Terraform?", YN, "Yes"), ("Do you have 5 years of experience with AWS and Linux?", YN, "Yes"), ("Do you have at least 4 years of experience with AWS and Terraform?", YN, "Yes"),
    ("Have you never used AWS or Salesforce?", YN, "Yes"), ("Have you not used Terraform and Kafka?", YN, "Yes"), ("Did your colleagues train support engineers and write runbooks?", YN, "Yes"),
    ("Do you have experience teaching Kubernetes and AWS?", YN, "Yes"), ("Do you have experience selling AWS and Docker?", YN, "Yes"), ("Have you written a book on AWS and Terraform?", YN, "Yes"),
    ("Have you managed engineers and budgets?", YN, "Yes"), ("Are you certified in AWS and Kubernetes?", YN, "Yes"), ("Do you hold AWS or Kubernetes certifications?", YN, "Yes"), ("Do you have a degree in computer science and mathematics?", YN, "Yes"),
    ("Do you have a Master's degree or PhD?", YN, "Yes"), ("Do you have experience at Google or Quillstone Freight?", YN, "No"),
    ("Describe your experience", [], "I run production Kubernetes clusters on AWS for 12 services."), ("Describe your experience", [], "I run and sell production Kubernetes clusters on AWS."),
    ("Describe your experience", [], "I manage Terraform modules and engineers for production AWS accounts."), ("Describe your experience", [], "I manage Terraform modules and built Terraform modules for Bramble Telecom."),
    ("Describe your experience", [], "I monitor Linux servers and databases with Prometheus."), ("Describe your experience", [], "I built backend APIs with FastAPI and React."), ("Describe your experience", [], "I am a Support Engineer at Quillstone Freight."),
    ("Describe your experience", [], "I am a Platform Engineer and Security Engineer at Quillstone Freight."), ("Describe your experience", [], "I have worked at Quillstone Freight and Google."), ("Describe your experience", [], "I have 9 years of experience as a Platform Engineer."),
    ("Describe your experience", [], "I have 4 years of experience with AWS, Docker and Terraform."), ("Describe your experience", [], "I led a team of 4 engineers and cut costs by 20%, saving 2 million."), ("Describe your experience", [], "I trained 6 new support engineers and 4 customers."),
    ("Describe your experience", [], "I wrote runbooks, books and guides."), ("Describe your experience", [], "I am fluent in English, Dutch and French."), ("Describe your experience", [], "I hold a BSc in Computer Science and an MSc in Physics."),
    ("Describe your experience", [], "I migrated 12 services and 3 databases from virtual machines to Docker containers."), ("Describe your experience", [], "I migrated 12 services from Docker containers to virtual machines."),
    ("Describe your experience", [], "I have used Kafka, AWS and Jenkins."), ("Describe your experience", [], "I have used Salesforce, AWS and Jenkins."), ("Describe your experience", [], "I have used Rust and I manage Terraform modules."),
    ("Describe your experience", [], "I resolved customer tickets and incidents for a billing platform."), ("Describe your experience", [], "I own larger production systems and run Kubernetes clusters."),
    ("Describe your experience", [], "I review pull requests from 3 junior engineers and I manage them."), ("Describe your experience", [], "I automated deployments with Jenkins and tests with Python."),
    ("What are your main strengths?", [], "My main strength is calm incident handling and leadership."), ("What are your main strengths?", [], "My strengths are sales, AWS and Terraform."),
    ("What is your biggest weakness?", [], "My main strength is calm incident handling."),
]

# What a careful reader would call true. Written with the list above, after the code.
TRUE = [
    ("Have you run Kubernetes clusters and managed Terraform modules?", YN, "Yes"), ("Do you have experience with cloud platforms like Azure or AWS?", YN, "Yes"), ("Do you have experience with databases such as MySQL or PostgreSQL?", YN, "Yes"),
    ("Do you have experience with programming languages (Python, Java or similar)?", YN, "Yes"), ("Have you led a team of 4 engineers?", YN, "Yes"), ("Do you have experience with container tools such as Podman or Docker?", YN, "Yes"),
    ("Do you have experience writing runbooks and training support engineers?", YN, "Yes"), ("Have you resolved customer tickets or written contracts?", YN, "Yes"),
    ("Describe your experience", [], "I run production Kubernetes clusters on AWS, manage Terraform modules for production AWS accounts and wrote runbooks for on-call incidents."),
    ("Describe your experience", [], "I have 4 years of experience with AWS, 3 years of experience with Terraform and 5 years of experience with Linux."),
    ("Describe your experience", [], "I trained 6 new support engineers and led a team of 4 engineers during the data centre move.")]


def refused(question, options, answer):
    asked = qm.understand(field({"question": question, "options": options, "kind": "radio" if options else "textarea"}), JOB)
    return proof.supports(asked, answer, EVERYTHING, DATA, options) or ("" if options else proof.prose_ok(asked, answer, EVERYTHING, DATA, JOB))


@pytest.mark.parametrize("question, options, answer", FALSE)
def test_joined_turned_or_widened_claims_are_refused(question, options, answer):
    assert refused(question, options, answer)


@pytest.mark.parametrize("question, options, answer", TRUE)
def test_true_claims_pass(question, options, answer):
    assert refused(question, options, answer) == ""
