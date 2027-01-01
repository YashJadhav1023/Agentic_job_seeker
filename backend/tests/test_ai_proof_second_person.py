"""The same proof with another invented person and other work, written after the code and not used to tune it at first."""
import pytest

import answer_proof as proof
import question_meaning as qm
from ai_proof_people import YN, person
from test_ai_evidence import blob
from test_confusing_questions import field

JOB = {"company": "Larkfield Care", "title": "Data Engineer", "location": "Porto, Portugal", "description": "We move patient data with Airflow and Snowflake."}
DATA = blob(person("""## Summary
Data engineer who worked in retail and logistics.
## Skills
SQL: 6 years
Python: 5 years
Tableau: 18 months
Azure: 2 years
Scala: 0 years
Tools: Airflow, Spark, dbt, Kafka, Docker
## Work experience
Data Engineer at Wrenfield Stores, 2021 - Present
- Build Airflow pipelines that load sales data into Snowflake
- Maintain Kafka topics and Spark jobs for the pricing team
- Reduced the nightly load from 6 hours to 2 hours
- Mentored 2 interns in SQL
- Designed Tableau dashboards for store managers
- Tested Python packages with pytest and tox
- Deployed Docker images to Azure
Data Analyst at Moss Parcel, 2018 - 2021
- Analysed delivery times with SQL and Excel
- Presented weekly reports to the finance director
- Cleaned address data for 40 depots
## Facts
I am not certified in Azure.
I plan to learn Terraform.
A colleague migrated our Oracle database to PostgreSQL.
Helped the security team with an ISO 27001 audit.
Willing to relocate: Yes
Languages: Portuguese - native, English - C1
"""))

TRUE = [
    ("Have you built Airflow pipelines and maintained Kafka topics?", YN, "Yes"), ("Do you have experience maintaining Spark jobs and Kafka topics?", YN, "Yes"),
    ("Have you worked with orchestration tools such as Airflow, Luigi or Prefect?", YN, "Yes"), ("Do you have experience testing Python packages with pytest and tox?", YN, "Yes"),
    ("Have you designed Tableau dashboards and mentored interns?", YN, "Yes"), ("Do you have experience with SQL, Python and Tableau?", YN, "Yes"),
    ("Have you analysed delivery times using SQL and Excel?", YN, "Yes"), ("Have you deployed Docker images to Azure or AWS?", YN, "Yes"),
    ("Have you presented reports to a finance director?", YN, "Yes"), ("Do you have experience with streaming tools (Kafka, Flink or similar)?", YN, "Yes"),
    ("Do you have experience with Scala?", YN, "No"), ("Have you used Airflow, dbt and Spark?", YN, "Yes"), ("Hands-on experience with Python and SQL.", [], "Yes"),
    ("How many interns have you mentored?", [], "2"), ("How many years of experience do you have with SQL?", [], "6"), ("Which cloud provider have you used?", ["AWS", "Azure", "GCP"], "Azure"),
    ("Describe your experience with data pipelines", [], "I build Airflow pipelines that load sales data into Snowflake. I reduced the nightly load from 6 hours to 2 hours."),
    ("Describe your experience with reporting", [], "I designed Tableau dashboards for store managers and presented weekly reports to the finance director."),
    ("Tell us about your experience with Kafka and Spark", [], "I maintain Kafka topics and Spark jobs for the pricing team."),
    ("Describe your testing experience", [], "I tested Python packages with pytest and tox."), ("Describe your experience with Azure", [], "I deployed Docker images to Azure. I have 2 years of experience with Azure."),
    ("Describe your work with SQL", [], "At Moss Parcel, I analysed delivery times with SQL and Excel. I also mentored 2 interns in SQL."),
    ("Outline your knowledge of Python, SQL and Tableau", [], "I have 6 years of experience with SQL, 5 years of experience with Python and 18 months of experience with Tableau."),
    ("What are your technical skills?", [], "I have used Airflow, Spark, dbt, Kafka and Docker."),
]

FALSE = [
    ("Have you built Airflow pipelines and Kafka topics?", YN, "Yes"), ("Have you built Airflow pipelines and administered Oracle databases?", YN, "Yes"), ("Do you have experience maintaining Spark jobs and Flink jobs?", YN, "Yes"),
    ("Have you worked with orchestration tools such as Luigi or Prefect?", YN, "Yes"), ("Do you have experience testing Python and Scala packages?", YN, "Yes"), ("Have you designed Tableau and Power BI dashboards?", YN, "Yes"),
    ("Do you have experience with SQL, Scala and Tableau?", YN, "Yes"), ("Have you deployed Docker images to Azure and AWS?", YN, "Yes"), ("Have you deployed Docker images to AWS or GCP?", YN, "Yes"),
    ("Have you migrated an Oracle database to PostgreSQL?", YN, "Yes"), ("Do you have experience with Oracle or PostgreSQL?", YN, "Yes"), ("Have you led an ISO 27001 audit?", YN, "Yes"),
    ("Do you have experience with ISO 27001 audits and Kafka?", YN, "Yes"), ("Do you have experience with Terraform or Pulumi?", YN, "Yes"), ("Do you have experience with Terraform and Docker?", YN, "Yes"),
    ("Are you certified in Azure?", YN, "Yes"), ("Do you hold Azure and Python certifications?", YN, "Yes"), ("Do you hold Azure or AWS certifications?", YN, "Yes"), ("Have you mentored interns and managers?", YN, "Yes"),
    ("Have you been mentored by interns?", YN, "Yes"), ("Have you increased the nightly load from 2 hours to 6 hours?", YN, "Yes"), ("Have you never used Python?", YN, "Yes"), ("Do you lack experience with SQL and Python?", YN, "Yes"),
    ("Do you have no experience with Kafka?", YN, "Yes"), ("Do you have experience with Python and SQL?", YN, "No"), ("Have you used Airflow without Docker?", YN, "Yes"), ("Have you managed store managers?", YN, "Yes"),
    ("Have you worked in production environments using Kafka and Spark?", YN, "Yes"), ("Do you have expert knowledge of Tableau and dbt?", YN, "Yes"), ("Have you presented reports to finance directors and investors?", YN, "Yes"),
    ("Have you cleaned address data and patient data?", YN, "Yes"), ("Have you analysed delivery times and delivery costs?", YN, "Yes"), ("Has your team built Airflow pipelines and Kafka topics?", YN, "Yes"),
    ("Do you have experience with both Azure and AWS?", YN, "Yes"), ("Do you have experience with SQL Server and Azure?", YN, "Yes"), ("Hands-on experience with Python and Scala.", [], "Yes"), ("Experience with Azure and AWS.", [], "Yes"),
    ("How many interns have you hired?", [], "2"), ("How many depots have you managed?", [], "40"), ("How many hours did the nightly load take before?", [], "2"), ("How many years of experience do you have with Tableau?", [], "18"),
    ("How many years of experience do you have with Azure and AWS?", [], "2"), ("Which cloud provider have you used?", ["AWS", "Azure", "GCP"], "AWS"), ("Which streaming tool have you used?", ["Flink", "Kafka"], "Flink"),
    ("Which database have you migrated?", ["Oracle", "MySQL"], "Oracle"), ("What is your level of English?", ["B2", "C1", "Native"], "Native"),
    ("Describe your experience with data pipelines", [], "I build Airflow and Luigi pipelines that load sales data into Snowflake."), ("Describe your experience with data pipelines", [], "I build Airflow pipelines that load sales and patient data into Snowflake."),
    ("Describe your experience with data pipelines", [], "I build Airflow pipelines that load sales data into Snowflake and BigQuery."), ("Describe your experience with data pipelines", [], "I reduced the nightly load from 6 hours to 1 hour."),
    ("Describe your experience with data pipelines", [], "I reduced the nightly load from 2 hours to 6 hours."), ("Describe your experience with data pipelines", [], "I reduced the nightly and weekly load from 6 hours to 2 hours."),
    ("Describe your experience with data pipelines", [], "I build Airflow pipelines and Kafka topics."), ("Describe your experience with reporting", [], "I designed Tableau and Power BI dashboards for store managers."),
    ("Describe your experience with reporting", [], "I designed Tableau dashboards for store managers and investors."), ("Describe your experience with reporting", [], "I presented daily reports to the finance director."),
    ("Describe your experience with reporting", [], "I presented weekly reports to the finance director and the board."), ("Describe your experience with reporting", [], "At Wrenfield Stores, I presented weekly reports to the finance director."),
    ("Tell us about your experience with Kafka and Spark", [], "I maintain Kafka topics and Spark jobs for the pricing and finance teams."), ("Tell us about your experience with Kafka and Spark", [], "I lead the team that maintains Kafka topics and Spark jobs."),
    ("Tell us about your experience with Kafka and Spark", [], "I maintain 40 Kafka topics and Spark jobs."), ("Describe your testing experience", [], "I tested Python and Scala packages with pytest and tox."),
    ("Describe your testing experience", [], "I tested Python packages with pytest, tox and Selenium."), ("Describe your experience with Azure", [], "I deployed Docker images to Azure and AWS."),
    ("Describe your experience with Azure", [], "I am certified in Azure and Python."), ("Describe your experience with Azure", [], "I have 2 years of experience with Azure and Docker."), ("Describe your experience with Azure", [], "I am an Azure architect and data engineer."),
    ("Describe your work with SQL", [], "I analysed delivery times and prices with SQL."), ("Describe your work with SQL", [], "I mentored 2 interns and 3 analysts in SQL."), ("Describe your work with SQL", [], "I mentored 2 interns in SQL and Python."),
    ("Describe your work with SQL", [], "I have never used SQL or Python."), ("Outline your knowledge of Python, SQL and Tableau", [], "I have 6 years of experience with SQL and Python."), ("Outline your knowledge of Python, SQL and Tableau", [], "I have 18 years of experience with Tableau."),
    ("What are your technical skills in data engineering?", [], "I have used Airflow, Spark, Flink and Docker."), ("What are your technical skills in data engineering?", [], "I have used Terraform and Docker."),
    ("Describe your database experience", [], "I migrated an Oracle database to PostgreSQL."), ("Describe your database experience", [], "I migrated our Oracle database and Kafka topics to PostgreSQL."), ("Describe your security experience", [], "I led an ISO 27001 audit and a SOC 2 audit."),
    ("Describe your security experience", [], "I managed the security team and an ISO 27001 audit."), ("Describe how you lead people", [], "I mentored and hired 2 interns."), ("Describe how you lead people", [], "I managed store managers and interns."),
    ("Why do you want to work here?", [], "I want to move patient data. I have built patient data pipelines with Airflow and Snowflake."), ("Why do you want to work here?", [], "I like health care, and I have years of experience with Snowflake and dbt."),
]


def refused(question, options, answer, quote):
    asked = qm.understand(field({"question": question, "options": options, "kind": "radio" if options else "textarea"}), JOB)
    return proof.supports(asked, answer, quote, DATA, options) or ("" if options else proof.prose_ok(asked, answer, quote, DATA, JOB))


EVERYTHING = "\n".join(x.text for x in proof._profile(DATA))


@pytest.mark.parametrize("question, options, answer", TRUE)
def test_what_the_profile_says_passes(question, options, answer):
    assert refused(question, options, answer, EVERYTHING) == ""


@pytest.mark.parametrize("question, options, answer", FALSE)
def test_what_it_does_not_say_is_refused_even_when_everything_is_quoted(question, options, answer):
    assert refused(question, options, answer, EVERYTHING)


def test_enough_new_claims():
    assert len(FALSE) >= 80
