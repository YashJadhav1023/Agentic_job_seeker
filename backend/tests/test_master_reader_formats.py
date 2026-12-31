"""Every line format of the universal Master Prompt (the text a person gives to any AI chat) becomes a fact the forms can use.
All people, employers and amounts are invented."""
import pytest

import master_profile_facts as mpf
from career_apply_fields import facts
from master_profile_draft import manual_part, reconcile

GERMANY = """## Identity and links
Full name: Lena Vogt
Middle name: K.
Email: lena.vogt@example.org
Phone: +49 151 0000000
Current city: Leipzig
State: Saxony
Country: Germany
Postal code: 04109
Nationality: Indian
LinkedIn: https://www.linkedin.com/in/lena-vogt-example
## Current work
Total experience: 53 months
## Skill years
AWS: 2 years
Patient care: 8 months
Skills: Docker (daily use), Kubernetes, Rust (learning), CI/CD (Jenkins, GitHub Actions), Bash
Tools: Jira, Docker
## Education
Highest qualification: Bachelor's degree
CGPA: 8.4
## Notice and availability
Notice period: 2 months
Notice negotiable: Yes
Serving notice: No
Can join immediately: No
Earliest start date: 3 months after an offer
## Location and work mode
Preferred locations: Leipzig, Dresden
Work mode: on-site
Willing to relocate: No
Willing to travel: up to 25%
Open to night shifts: No
## Work permission
Authorized to work in Germany: Yes
Authorized to work in India: Yes
Needs visa sponsorship in Germany: Yes
Needs visa sponsorship in India: No
Note on permission: my permit names one employer
## Compensation
Current salary: EUR 52000 gross per year
Expected salary: EUR 60,000 gross per year
Minimum salary: 56000 EUR gross per year
Expected salary in Switzerland: CHF 7000 per month
Expected salary when a form names no currency: EUR 60000 gross per year
## Personal facts for forms
At least 18 years old: Yes
Valid passport: Yes
Driving licence: No
Languages: German - B2, English - fluent
## Standing answers
Relatives at the employer: No
Worked for the employer before: No
Holding other job offers: Yes
Other paid work or directorships: No
Non-compete or similar agreement: ask me
Background check: Yes
Interviews on working days: Yes
Office days in my preferred locations: Yes
Fixed-term contracts: No
## Work experience
Job 1 employer: Harbour Example Clinic
Job 1 title: Nurse
Job 1 start: 2021-02
Job 1 end: 2023-05
Job 2 employer: Meadow Example Care
Job 2 duration: 9 months
Probation: 6 months
## More education and certificates
Certificate 1 name: Example Wound Care Certificate
Certificate 1 year: 2022
## Other facts
Note on nights: only in summer
"""


def person(prompt, **profile):
    applicant = {"master_prompt": prompt, **profile.pop("applicant", {})}
    return facts({"applicant": applicant, **profile})


def test_every_line_of_the_universal_prompt_is_read():
    F = person(GERMANY)
    want = {"name": "Lena Vogt", "first": "Lena", "last": "Vogt", "middle": "K", "email": "lena.vogt@example.org", "phone": "+49 151 0000000",
            "city": "Leipzig", "state": "Saxony", "country": "Germany", "postal_code": "04109", "nationality": "Indian", "gpa": "8.4",
            "notice_days": 60, "notice_negotiable": True, "serving_notice": False, "can_join_immediately": False, "work_mode": "on-site", "relocate": False,
            "willing_to_travel_percent": 25, "night_shift_ok": False, "adult": True, "has_valid_passport": True, "driving_licence": False,
            "languages": ["German - B2", "English - fluent"], "preferred_locations": ["Leipzig", "Dresden"], "certifications": ["Example Wound Care Certificate"],
            "start_after_days": 90, "employers_named": ["Harbour Example Clinic", "Meadow Example Care"], "background_check_ok": True}
    assert {k: F.get(k) for k in want} == want
    assert F["years"] == pytest.approx(53 / 12)
    assert F["skill_years"] == {"aws": 2, "patient care": pytest.approx(8 / 12)}
    assert F["master_skills"] == ["Docker", "Kubernetes", "CI/CD", "Jenkins", "GitHub Actions", "Bash", "Jira"]
    assert F["answer_rules"] == {"relatives_at_company": False, "worked_at_company_before": False, "other_job_offers": True, "other_paid_work": False,
                                 "interview_on_working_days": True, "office_days_in_my_cities": True, "fixed_term_contract": False}
    assert F["work_auth"] == {"germany": True, "india": True} and F["sponsorship"] is True and F["sponsorship_in"] == {"DE": True, "IN": False}
    eur = {"amount": 60000, "currency": "EUR", "period": "year", "basis": "gross", "text": "EUR 60,000 gross per year"}
    assert F["pay"]["expected"] == eur and F["pay"]["current"]["amount"] == 52000 and F["pay"]["min"]["amount"] == 56000
    assert F["pay_in"]["CH"]["expected"] == {"amount": 7000, "currency": "CHF", "period": "month", "basis": "", "text": "CHF 7000 per month"}
    assert F["pay_without_currency"]["currency"] == "EUR" and not F["expected_ctc"]


@pytest.mark.parametrize("line", ["Job 2 duration: 9 months", "Probation: 6 months", "Career break: 1 year", "Contract length: 6 months", "Internship: 6 months",
                                  "Notice: 30 days", "Visa validity: 2 years", "Education gap: 1 year"])
def test_a_length_of_time_that_is_no_skill_never_becomes_one(line):
    assert mpf.parse_master_facts(line)[1] == {}
    assert mpf.parse_master_facts("## Skill years\nAWS: 1 year\n## Other facts\n" + line)[1] == {"aws": 1}


def test_an_unknown_label_counts_as_a_skill_only_where_skills_are_listed():
    assert mpf.parse_master_facts("## Skill years\nPatient care: 8 months")[1] == {"patient care": pytest.approx(8 / 12)}
    assert mpf.parse_master_facts("## Hobbies\nPottery: 8 years\nDocker: 1 year")[1] == {"docker": 1}


@pytest.mark.parametrize("lines, field, value", [
    ("Skills: AWS\nTools: Jira", "master_skills", ["AWS", "Jira"]), ("Skills: AWS, Terraform (basic only), Helm", "master_skills", ["AWS", "Helm"]),
    ("Languages: German - B2\nLanguages: English - fluent", "languages", ["German - B2", "English - fluent"]),
    ("Languages: German - B2\nLanguages known: German - C1, Hindi", "languages", ["Hindi"]),
    ("Preferred locations: Pune\nPreferred locations: Pune, Goa", "preferred_locations", ["Pune", "Goa"])])
def test_lists_join_and_do_not_cancel_each_other(lines, field, value):
    assert mpf.parse_master_facts(lines)[0][field] == value


@pytest.mark.parametrize("line, days", [("1 month", 30), ("3 months", 90), ("2 weeks", 14), ("30 days", 30), ("Immediate", 0), ("1.5 months", None), ("about a month", None),
                                        ("3 months to the end of a quarter", None), ("9 months", None)])
def test_notice_in_other_units(line, days):
    assert mpf.parse_master_facts("Notice period: " + line)[0].get("notice_days") == days


@pytest.mark.parametrize("line", ["No job now", "Current job: none", "Currently employed: No", "I have no job now."])
def test_no_job_now(line):
    F = person(line)
    assert F["currently_employed"] is False and not F["company"] and not F["title"]


def test_the_profile_and_newer_settings_win_over_the_master_prompt():
    F = person("Current job title: Baker\nCurrent city: Goa\nWilling to relocate: Yes\nEmail: old@example.org\nAWS: 9 years\nNotice period: 90 days\n"
               "Relatives at the employer: No\nHolding other job offers: Yes\nExpected salary: INR 900000 per year\nMiddle name: Lee",
               applicant={"name": "Sam Lee Moor", "email": "sam@example.org", "willing_to_relocate": False, "location": {"city": "Pune"}},
               experience={"current_title": "Welder"}, compensation={"notice_period_days": 0, "expected_ctc_inr": 800000}, screening={"skill_years": {"AWS": 2}},
               answer_rules={"relatives_at_company": None, "other_job_offers": False})
    assert (F["title"], F["city"], F["relocate"], F["email"], F["skill_years"], F["notice_days"], F["expected_ctc"]) == ("Welder", "Pune", "False", "sam@example.org", {"aws": 2}, 0, 800000)
    assert F["answer_rules"] == {"other_job_offers": False}  # null in his settings: he wants to be asked
    assert (F["first"], F["middle"], F["last"]) == ("Sam", "Lee", "Moor")


def test_two_lines_of_his_own_that_disagree_are_asked_also_when_the_profile_agrees_with_one():
    assert person("Notice period: 30 days\nNotice period: 60 days", compensation={"notice_period_days": 30})["notice_days"] is None


def test_permission_for_the_home_country_alone_is_kept():
    F = person("Country: Germany\nAuthorized to work in Germany: Yes\nNeeds visa sponsorship in Germany: No")
    assert F["work_auth"] == {"germany": True} and F["sponsorship"] is False


@pytest.mark.parametrize("text", ["EUR 60000", "60000 per year", "EUR 60000-70000 per year", "around EUR 60000 per year", "EUR 60000 per year plus bonus", "EUR USD 5 per year", "negotiable", "ask me"])
def test_an_amount_with_a_missing_part_or_a_condition_is_no_fact(text):
    assert "pay" not in mpf.parse_master_facts("Expected salary: " + text)[0]


@pytest.mark.parametrize("text, amount, currency, period", [
    ("USD 90,000.50 base per year", 90000.5, "USD", "year"), ("\u20ac4.500 gross per month", 4500, "EUR", "month"), ("45.50 EUR per hour", 45.5, "EUR", "hour"), ("CHF 7'000 per month", 7000, "CHF", "month"),
    ("GBP 41 000 a year", 41000, "GBP", "year")])
def test_amounts_as_people_write_them(text, amount, currency, period):
    pay = mpf.parse_master_facts("Expected salary: " + text)[0]["pay"]["expected"]
    assert (pay["amount"], pay["currency"], pay["period"]) == (amount, currency, period)


@pytest.mark.parametrize("line", ["Full name: (as in my passport)", "Nationality: (one word)", "Skills: (all tools without a length of time)", "Relatives at the employer: (Yes or No)", "Job 1 employer: (name)"])
def test_a_hint_that_was_never_filled_in_is_no_fact(line):
    assert mpf.parse_master_facts(line) == ({}, {})


def test_rupees_on_a_salary_line_fill_the_yearly_amount():
    assert person("Expected salary: INR 900000 per year")["expected_ctc"] == 900000
    assert not person("Expected salary: INR 75000 per month")["expected_ctc"]


def test_two_lines_that_disagree_give_no_fact():
    F = person("Expected salary: EUR 5000 per month\nExpected salary: EUR 6000 per month\nRelatives at the employer: Yes\nRelatives at the employer: No\nAWS: 1 year\nAWS: 2 years")
    assert not (F.get("pay") or {}).get("expected") and F["answer_rules"] == {} and F["skill_years"] == {"aws": None}


JOB = {"location": "Berlin, Germany"}


@pytest.mark.parametrize("question, job, kind, answer", [
    ("Expected salary", JOB, "text", "EUR 60,000 gross per year"), ("What is your expected annual salary in EUR?", {}, "number", "60000"),
    ("Current salary", JOB, "text", "EUR 52000 gross per year"), ("Expected salary", {"location": "Remote"}, "text", "EUR 60000 gross per year"),
    ("Expected salary", {"location": "Zurich, Switzerland"}, "text", "CHF 7000 per month"), ("Expected monthly salary in CHF", {"location": "Zurich, Switzerland"}, "number", "7000"),
    ("Expected monthly salary in EUR", JOB, "number", None), ("Expected salary in USD", JOB, "text", None), ("Expected salary", {"location": "Remote"}, "number", None),
    ("Expected salary", JOB, "number", None), ("Expected net salary in EUR per year", JOB, "text", None), ("Expected salary", {"location": "Austin, Texas, USA"}, "text", "EUR 60000 gross per year"),  # his own line for forms that name no currency
   
    ("Current salary", {"location": "Remote"}, "text", None), ("Salary of your manager", JOB, "text", None), ("Is an annual salary of EUR 40000 fine?", JOB, "text", None)])
def test_pay_in_any_currency_is_said_with_its_currency_or_asked(question, job, kind, answer):
    assert mpf.pay_answer(question, person(GERMANY), job, kind=kind) == answer


def test_own_sections_and_lines_survive_every_redraft():
    text = GERMANY + ("## Work authorization by country\n- Authorized to work in Germany: Yes\n- My permit ends when I change the clinic\n"
                      "## Verified profile facts\n- Shoe size: 39\n## My garden\nI grow tomatoes on a roof.")
    for model in ("## Summary\nNurse.", ""):
        text = reconcile({"master_prompt": model or manual_part(text), "missing_items": []}, {}, text, "", "", [])["master_prompt"]
        for line in ("My permit ends when I change the clinic", "Shoe size: 39", "## My garden", "I grow tomatoes on a roof.", "Expected salary in Switzerland: CHF 7000 per month",
                     "Relatives at the employer: No", "Needs visa sponsorship in Germany: Yes", "Note on nights: only in summer", "Middle name: K."):
            assert text.count(line) == 1, (line, text)
    again, first = person(text), person(GERMANY)
    for key in ("pay", "pay_in", "answer_rules", "sponsorship_in", "work_auth", "skill_years", "notice_days", "languages", "middle", "employers_named"):
        assert again[key] == first[key], key


def test_the_draft_path_writes_the_pay_of_the_master_prompt(monkeypatch, tmp_path):
    import core
    import llm
    import master_profile_qa as mpq
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "pay.db")
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("a stored amount needs no model"))
    ask = [{"id": "a", "question": "Expected salary"}, {"id": "b", "question": "Expected salary in USD"}, {"id": "c", "question": "Expected salary", "kind": "number"}]
    got = {r["id"]: (r["answer"], r["source"]) for r in mpq.answer_questions(ask, profile={"applicant": {"master_prompt": GERMANY}}, job={"company": "Fernmoor Labs", **JOB})}
    assert got == {"a": ("EUR 60,000 gross per year", "master_prompt"), "b": ("", ""), "c": ("", "")}
