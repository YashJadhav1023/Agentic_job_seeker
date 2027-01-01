"""Questions that one clear rule settles without a model: time zone, number of employers, coding languages, notice, source,
background check, follow-ups of a No, affiliates, a country named only in the text of a remote job. For every rule there are
look-alikes that must stay a question, asked of people of other professions and countries. All people, employers and wordings are invented."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import form_qa
import question_clear

ASK = None
YN = ("Yes", "No")
THIS = date.today()


def month(years_ago: float) -> str:
    n = THIS.year * 12 + THIS.month - 1 - round(years_ago * 12)
    return f"{n // 12}-{n % 12 + 1:02d}"


def person(prompt: str, rules: dict | None = None) -> dict:
    return {"applicant": {"master_prompt": prompt}, "answer_rules": rules or {}}


RULES = {"worked_at_company_before": False, "other_paid_work": False, "office_days_in_my_cities": True, "sponsorship_needed_outside_authorized_countries": True, "relevant_experience_is_total_in_own_role": True}
# Two employers after his degree, one list of jobs that adds up to the total.
ILESH = person(f"""## Identity
Full name: Ilesh Barve
Phone: +91 98000 00017
Current city: Pune
State: Maharashtra
Country: India
## Work
Current role: DevOps Engineer
Current company: Silverfern Payments Example
Total experience: 5 years
Skills: AWS, Kubernetes, Terraform, Python, Bash, Jenkins
Graduation year: {THIS.year - 7}
Notice period: 30 days
Serving notice: No
Preferred locations: Pune, Mumbai
Authorized to work in India: Yes
Languages: Marathi - native, English - fluent
Background check: Yes
Job 1 employer: Silverfern Payments Example
Job 1 title: DevOps Engineer
Job 1 start: {month(3)}
Job 1 end: present
Job 2 employer: Harbourline Logistics Example
Job 2 title: System Engineer
Job 2 start: {month(5)}
Job 2 end: {month(3)}
""", RULES)
ILESH["applicant"]["gender"] = "Male"
# A nurse who serves her notice and has a second paid job. She wants to be asked about background checks.
LENA = person(f"""Full name: Lena Gruber
Phone: +43 660 0000017
Current city: Vienna
Country: Austria
Current role: Nurse
Current company: Donauklinik Example
Total experience: 9 years
Graduation year: {THIS.year - 9}
Notice period: 60 days
Serving notice: Yes
Languages: German - native, English - B2
Background check: ask me
Job 1 employer: Donauklinik Example
Job 1 title: Nurse
Job 1 start: {month(4)}
Job 1 end: present
Job 2 employer: Alpenheim Example
Job 2 title: Nurse
Job 2 start: {month(9)}
Job 2 end: {month(4)}
""", {**RULES, "other_paid_work": True})
LENA["applicant"]["gender"] = "Female"
# An accountant in Colorado with an internship and a gap nobody explained.
OWEN = person(f"""Full name: Owen Tuttle
Phone: +1 303 555 0117
Current city: Denver
State: Colorado
Country: United States
Current role: Accountant
Current company: Larkspur Books Example
Total experience: 8 years
Skills: Excel, QuickBooks
Graduation year: {THIS.year - 9}
Notice period: 14 days
Serving notice: No
Job 1 employer: Larkspur Books Example
Job 1 title: Accountant
Job 1 start: {month(6)}
Job 1 end: present
Job 2 employer: Juniper Tax Example
Job 2 title: Accounting Intern
Job 2 start: {month(8)}
Job 2 end: {month(6)}
""", {})
PUNE = {"title": "DevOps Engineer", "company": "Orchidgate Example", "location": "Pune, India", "url": "https://jobs.example.com/1"}
VIENNA = {"title": "Nurse", "company": "Marienhof Example", "location": "Vienna, Austria", "url": "https://jobs.example.com/2"}
DENVER = {"title": "Accountant", "company": "Cottonwood Example", "location": "Denver, United States", "url": "https://jobs.example.com/3"}
REMOTE = {**PUNE, "location": "Remote"}
HOME = {id(ILESH): PUNE, id(LENA): VIENNA, id(OWEN): DENVER}


def put(who, label, options=(), job=None, F=None, **field):
    """What is put into the empty box, or ASK."""
    facts = {**caf.facts(who), "qa": {}, **(F or {})}
    opts = [{"text": o, "value": o} for o in options]
    d = {"kind": "radio" if opts else "text", "label": label, "options": opts, "required": True, "need": "yes", **field}
    act, value, _ = cad.decide(d, facts, dict(job or HOME[id(who)]))
    return opts[value]["text"] if act in ("choose", "select") else value if act == "fill" else ASK


@pytest.fixture(autouse=True)
def nothing_saved(monkeypatch):
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: None)


def check(rows):
    bad = [(row, got) for row in rows if (got := put(*row[:3], **(row[4] if len(row) > 4 else {}))) != row[3]]
    assert not bad


# ------------------------------------------------------------------------------------------------ time zone
WINDOWS = ("(UTC+05:30) Chennai, Kolkata, Mumbai, New Delhi", "(UTC+05:30) Sri Jayawardenepura", "(UTC+05:45) Kathmandu", "(UTC+01:00) Amsterdam, Berlin, Bern, Rome, Stockholm, Vienna")


def test_time_zone_of_the_city_he_lives_in():
    india = "India Standard Time (IST, UTC+5:30)"
    check([(ILESH, q, (), india) for q in ("What time zone are you in?*", "Time zone", "Which time zone are you based in?", "What is your current time zone?", "Your time zone")]
          + [(LENA, "What time zone are you in?", (), "Central European Time (CET / CEST)"), (OWEN, "What time zone do you live in?", (), "Mountain Time (MT, US)"),
             (ILESH, "What time zone are you in?", ("PST", "EST", "GMT", "IST"), "IST"), (ILESH, "Time zone", ("Asia/Karachi", "Asia/Kolkata", "Europe/Berlin"), "Asia/Kolkata"),
             (ILESH, "Time zone", WINDOWS, WINDOWS[0]), (LENA, "Time zone", WINDOWS, WINDOWS[3]), (ILESH, "Time zone", ("UTC+5", "UTC+5:30", "UTC+6"), "UTC+5:30"),
             (ILESH, "Time zone", ("Pakistan", "India", "Nepal"), "India"), (ILESH, "Time zone", ("Indian Standard Time", "Irish Standard Time"), "Indian Standard Time"), (ILESH, "Time zone", ("GMT +5", "GMT +5.5", "GMT +5.75"), "GMT +5.5"),
             (OWEN, "Time zone", ("United States", "Canada"), ASK), (ILESH, "Time zone", ("India", "India (Andaman)"), ASK), (ILESH, "Time zone", ("India (UTC+6)", "Nepal"), ASK), (ILESH, "Time zone", ("UTC+1 to UTC+3", "UTC+4 to UTC+6"), "UTC+4 to UTC+6"), (ILESH, "Time zone", ("Americas", "EMEA", "APAC"), "APAC"), (LENA, "Time zone", ("Americas", "EMEA", "APAC"), "EMEA"), (LENA, "Time zone", ("UTC+0 to UTC+1", "UTC+2 to UTC+3"), ASK),
             (OWEN, "Time zone", ("Eastern Time", "Central Time", "Mountain Time", "Pacific Time"), "Mountain Time")])


def test_time_zone_look_alikes_are_asked():
    check([(ILESH, q, (), ASK) for q in ("What time zone would you like to work in?", "What time zone is your team in?", "Which time zones have you worked in?", "What time zone does your manager work in?", "Can you work in our time zone?",
                                         "What time zone did you work in at your last job?")]
          + [(ILESH, "What time zone are you in?", ("IST (Ireland)", "GMT", "CET"), ASK), (ILESH, "What time zone are you in?", ("UTC+1 to UTC+3", "UTC+6 to UTC+8"), ASK), (ILESH, "What time zone are you in?", ("Americas", "EMEA"), ASK),
             (ILESH, "What time zone are you in?", ("IST", "IST"), ASK), (LENA, "Time zone", ("UTC+1", "UTC+2"), ASK)])  # summer or winter?
    for city, country in (("", "United States"), ("El Paso", "United States"), ("Springfield", "Australia"), ("Jakarta", "Indonesia"), ("", "")):
        assert put(ILESH, "What time zone are you in?", F={"city": city, "state": "", "country": country}) is ASK


# ------------------------------------------------------------------------------------------------ number of employers
MANY = "how many companies have you worked for"


def test_number_of_employers_from_the_dated_jobs():
    check([(ILESH, f"H{MANY[1:]}?", (), "2"), (ILESH, "How many employers have you had so far?", (), "2"), (ILESH, f"In the past ten years, looking only at the time since you graduated your first undergraduate degree, {MANY}?*", (), "2"),
           (ILESH, f"In the last 2 years, {MANY}?", (), "1"), (ILESH, f"H{MANY[1:]} in the last 2 years?", (), "1"), (ILESH, f"H{MANY[1:]}?", ("1-2", "3-4", "5+"), "1-2"), (LENA, f"H{MANY[1:]} in your career?", (), "2")])


def test_number_of_employers_is_asked_when_the_list_or_a_limit_is_not_clear():
    check([(OWEN, f"H{MANY[1:]}?", (), ASK),  # is an internship a job?
           (ILESH, f"In the last 3 years, {MANY}?", (), ASK),  # he changed in that very month
           (ILESH, f"H{MANY[1:]} abroad?", (), ASK), (ILESH, f"H{MANY[1:]} as a consultant?", (), ASK), (ILESH, "How many companies have you worked with as clients?", (), ASK),
           (ILESH, "How many companies are you applying to?", (), ASK), (ILESH, f"H{MANY[1:]} for more than two years?", (), ASK), (ILESH, "How many companies have you founded?", (), ASK)])
    for facts in ({"years": 7}, {"past_employers": ["Quince Example"]}, {"master_prompt": "Total experience: 5 years\nJob 1 employer: Silverfern Payments Example\nJob 1 start: 2020"}, {"master_prompt": ""}):
        assert put(ILESH, f"H{MANY[1:]}?", F=facts) is ASK, facts


# ------------------------------------------------------------------------------------------------ coding languages
def test_coding_languages_come_from_the_verified_skills():
    check([(ILESH, q, (), "Python, Bash (scripting)") for q in (
        "Which programming languages do you know?", "What coding languages have you worked with?", "Programming languages",
        "We are looking for candidates who has experience in coding as well, if you have experience in coding what languages have you worked on? *")])


def test_coding_language_look_alikes_are_asked():
    check([(ILESH, q, (), ASK) for q in ("Which programming languages would you like to learn?", "Which programming language do you like best?", "Which programming languages does your team use?",
                                         "Which programming languages have you never used?", "We need coding and not scripting. Which programming languages do you know?", "How many programming languages do you know?")]
          + [(OWEN, "Which programming languages do you know?", (), ASK), (LENA, "Which programming languages do you know?", (), ASK), (ILESH, "Which programming languages do you know?", ("Java", "Python"), ASK)])


# ------------------------------------------------------------------------------------------------ resigned, last day
def test_resigned_and_last_day_follow_the_notice_facts():
    check([(ILESH, q, YN, "No") for q in ("Have you resigned from your current employer?*", "Have you already resigned?", "Have you resigned from your current job?", "Have you submitted your resignation?")]
          + [(LENA, "Have you resigned from your current employer?", YN, ASK)])  # she may have been dismissed
    # Who has not resigned has no last working day, and what he wants to write instead is his decision.
    for who, facts in ((ILESH, {}), (LENA, {}), (ILESH, {"last_working_day": "2020-01-31"})):  # the date is left over from an older job
        assert put(who, "What is your last working date?", F=facts) is ASK
    assert put(LENA, "What is your last working day?", F={"last_working_day": "2099-01-31"}) == "2099-01-31"
    assert put(ILESH, "Have you resigned?", YN, F={"currently_employed": False}) is ASK
    check([(ILESH, q, YN, ASK) for q in ("Have you ever resigned without notice?", "Have you resigned from a job in the last year?", "Will you resign if you get our offer?", "Have you been asked to resign?")]
          + [(ILESH, q, (), ASK) for q in ("What was your last working day at Harbourline Logistics Example?", "Why have you resigned?")])
    assert put(ILESH, "Have you resigned from your current employer?", YN, F={"company": ""}) is ASK
    assert put(ILESH, "Have you resigned from your current employer?", YN, F={"serving_notice": None}) is ASK


# ------------------------------------------------------------------------------------------------ background check, title
def test_background_check_is_his_own_line():
    told = ("If extended a job offer, are you willing to submit to a detailed background check?", "Are you willing to undergo a background check?", "Would you be willing to complete a pre-employment background check?", "Are you comfortable with a background verification?")
    check([(ILESH, q, YN, "Yes") for q in told] + [(LENA, q, YN, ASK) for q in told] + [(OWEN, q, YN, ASK) for q in told])
    check([(ILESH, q, YN, ASK) for q in ("Are you willing to undergo a background check and a drug test?", "Are you willing to undergo a credit check?", "Are you willing to pay for a background check?", "Have you ever failed a background check?",
                                         "Are you willing to undergo a background check of your family?", "Have you ever undergone a background check?", "I agree to a background check", "Do you run background checks?", "Would a background check find anything we should know?")])
    assert put(ILESH, "Are you unwilling to undergo a background check?", YN) in (ASK, "No")


def test_the_form_of_address_follows_the_stated_gender():
    check([(ILESH, "Title", ("Mr", "Mrs", "Ms"), "Mr"), (ILESH, "Salutation", ("Mr.", "Ms."), "Mr."), (LENA, "Title", ("Mr", "Mrs", "Ms", "Dr"), "Ms"),
           (LENA, "Title", ("Mr", "Mrs", "Miss"), ASK), (OWEN, "Title", ("Mr", "Mrs", "Ms"), ASK), (ILESH, "Title", (), ASK), (ILESH, "Title", ("Engineer", "Manager"), ASK), (ILESH, "Title of your thesis", ("Mr", "Ms"), ASK),
           (ILESH, "Manager's title", ("Mr", "Ms"), ASK), (ILESH, "Title", ("Mr and Mrs", "Ms"), ASK)])
    assert put(ILESH, "Title", ("Mr", "Ms"), section="Reference 1") is ASK
    assert put(ILESH, "Title", ("Mr", "Ms"), F={"gender": "Prefer not to say"}) is ASK


# ------------------------------------------------------------------------------------------------ source, skills, language, education
def test_the_board_he_came_from_is_found_in_every_list():
    at = lambda source, **kw: {"job": {**PUNE, "source": source}, **kw}
    check([(ILESH, "Which application source under Job Board?", (), "LinkedIn", at("linkedin")), (ILESH, "Which application source under Job Board?", ("Indeed", "LinkedIn", "Monster"), "LinkedIn", at("linkedin")),
           (ILESH, "How did you hear about us?", ("Job Board - Indeed", "Job Board - LinkedIn", "Referral"), "Job Board - LinkedIn", at("linkedin")), (ILESH, "Application source", ("LinkedIn (Job Board)", "Employee referral"), "LinkedIn (Job Board)", at("linkedin")),
           (ILESH, "Which application source under Job Board?", ("Naukri", "LinkedIn"), "Naukri", at("naukri", F={"how_did_you_hear": "LinkedIn"})),
           (ILESH, "Which application source under Job Board?", (), ASK, at("career-site")), (ILESH, "Which application source under Referral?", (), ASK, at("linkedin")),
           (ILESH, "How did you hear about us?", ("Job Board - Indeed", "Referral"), ASK, at("linkedin")), (ILESH, "How did you hear about us?", ("Advert - LinkedIn", "Job Board - LinkedIn", "Recruiter - LinkedIn"), "Job Board - LinkedIn", at("linkedin")),
           (ILESH, "Which job board do you like best?", (), ASK, at("linkedin"))])


def test_relevant_skills_are_his_skills_that_the_job_names():
    job = {**PUNE, "title": "Platform Engineer", "description": "You run Kubernetes on AWS and write Go. Terraform is a plus."}
    for q in ("Relevant Skill related to the Job?*", "Relevant skills for this role", "Skills relevant to this job"):
        assert put(ILESH, q, job=job) == "AWS, Kubernetes, Terraform"
    assert put(ILESH, "Relevant skills", job={**PUNE, "title": "Pastry Chef", "description": "You bake bread."}) is ASK
    assert put(OWEN, "Relevant skills for this role", job=job) is ASK
    for q in ("Relevant skills you lack for this job", "Which relevant skills would you like to learn?", "Most relevant skill and why?"):
        assert put(ILESH, q, job=job) is ASK


def test_language_level_and_end_year():
    check([(ILESH, "What is your highest level of proficiency in English?", (), "fluent"), (ILESH, "Highest level of English", (), "fluent"), (LENA, "What is your highest level of English?", (), "B2"),
           (ILESH, "Highest level of Japanese", (), ASK), (ILESH, "What is the highest level of English taught in your school?", (), ASK)])
    year = str(THIS.year - 7)
    for section in ("Education", "Education 1", "Education history"):
        assert put(ILESH, "End date year*", section=section) == year
        assert put(ILESH, "End year", section=section) == year
    for field in ({}, {"section": "Work experience 1"}, {"section": "Education 2"}, {"section": "Certifications"}, {"section": "Education", "entry": 2}, {"section": "Education of your children"}):
        assert put(ILESH, "End date year", **field) is ASK, field
    assert put(ILESH, "Start date year", section="Education") is ASK


# ------------------------------------------------------------------------------------------------ phone code, country, device
CODE = ("+91 India", "+1 United States", "+44 United Kingdom"), ("India - 91", "United States - 1", "United Kingdom - 44"), ("India (IND)", "United States (USA)"), ("India (\u092d\u093e\u0930\u0924)", "Germany (Deutschland)"), (
    "(+91) India", "(+1) Canada"), ("IN", "US", "GB"), ("India", "United States", "Austria"), ("IND", "USA", "AUT"), ("IN - India", "US - United States"), ("India", "Austria"), ("91", "1", "44"), ("IN (+91)", "US (+1)")


@pytest.mark.parametrize("options", CODE)
def test_country_and_phone_code_in_every_spelling(options):
    assert put(ILESH, "Phone country code*", options) == options[0]
    if options != CODE[10]:
        assert put(ILESH, "Country*", options) == options[0]


def test_country_lists_that_do_not_settle_it():
    check([(ILESH, "Country", ("India - 92", "Pakistan - 92"), ASK), (ILESH, "Phone country code", ("+91 Nepal", "+1 Canada"), ASK), (ILESH, "Country", ("India (North)", "India (South)"), ASK), (ILESH, "Country", ("British Indian Ocean Territory", "Indiana"), ASK),
           (OWEN, "Phone country code", ("United States - 1", "Canada - 1"), "United States - 1"), (OWEN, "Phone country code", ("+1", "+44"), "+1"), (ILESH, "Country of your last employer", ("India", "Nepal"), ASK)])
    assert put(ILESH, "Phone country code", ("India", "Austria"), F={"phone": "+43 660 0000017"}) is ASK  # his number is from elsewhere


def test_a_saved_answer_in_another_spelling_gives_way_to_the_profile_only_when_both_say_the_same():
    qa = lambda label, answer: {"qa": {form_qa.answer_key(label): answer}}
    assert put(ILESH, "Phone country code", ("India", "Austria"), F=qa("Phone country code", "+91")) == "India"
    assert put(ILESH, "Phone country code", ("India", "Austria"), F=qa("Phone country code", "+49")) is ASK
    assert put(ILESH, "Country", ("India - 91", "Austria - 43"), F=qa("Country", "Bharat / India")) is ASK


def test_device_type_only_when_the_number_proves_it():
    both = ("Telephone", "Mobile")
    check([(ILESH, "Device Type*", both, "Mobile"), (ILESH, "Phone Device Type", ("Landline", "Mobile Phone"), "Mobile Phone"), (LENA, "Phone type", ("Home", "Cell"), "Cell"), (ILESH, "Device type", ("Personal Mobile", "Work Mobile"), ASK),
           (ILESH, "Device type", ("Home", "Personal Mobile"), ASK), (ILESH, "Device type", ("Mobile", "Mobile phone"), ASK), (ILESH, "Device type", ("Home", "Work"), ASK), (OWEN, "Device Type", both, ASK)])  # +1 303 may be either
    for number in ("+91 80 4123 4567", "+91 22 2345 6789", "8041234567", "+44 7000 000000", "+49 30 123456", ""):
        assert put(ILESH, "Device type", both, F={"phone": number}) is ASK, number
    assert put(ILESH, "What type of device do you use for work?", both) is ASK


# ------------------------------------------------------------------------------------------------ affiliates, two languages
CO = "Orchidgate Example"


def test_never_worked_there_covers_the_group_when_no_employer_of_his_belongs_to_it():
    asked = (f"Have you ever worked for {CO} or any of its subsidiaries?", f"Are you a current or former employee of a {CO} Affiliated Company?Required", f"Have you ever worked for a {CO} company previously as a full-time employee?*",
             f"Have you previously been employed by {CO} or one of its affiliates?", f"Are you a former employee of any {CO} group company?",
             f"\u3053\u308c\u307e\u3067\u6b63\u793e\u54e1\u3068\u3057\u3066\u5f53\u793e\u3067\u52e4\u52d9\u3057\u305f\u3053\u3068\u306f\u3042\u308a\u307e\u3059\u304b\uff1f Have you ever worked for a {CO} company previously as a full-time employee?*")
    check([(ILESH, q, YN, "No") for q in asked])
    # He did, the names are related, the posting names an employer of his, or he never decided it.
    check([(ILESH, q.replace(CO, "Harbourline Logistics Example"), YN, "Yes", {"job": {**PUNE, "company": "Harbourline Logistics Example"}}) for q in asked[:1]])
    for q in asked:
        assert put(ILESH, q.replace(CO, "Harbourline Freight Example"), YN, job={**PUNE, "company": "Harbourline Freight Example"}) is ASK
        assert put(ILESH, q, YN, job={**PUNE, "description": "Orchidgate Example owns Harbourline Logistics Example and two more brands."}) is ASK
        assert put(ILESH, q, YN, F={"answer_rules": {}}) is ASK
        assert put(ILESH, q, YN, F={"company": "", "past_employers": [], "employers_named": []}) is ASK


def test_the_form_may_write_the_name_in_full():
    larch = {**PUNE, "company": "Larch"}
    asked = "Are you a current or former employee of a Larch Associates Affiliated Company?"
    assert put(ILESH, asked, YN, job=larch) == put(ILESH, asked, YN, job={**PUNE, "company": "Larch Associates, Inc."}) == "No"
    assert put(ILESH, asked, YN, job=larch, F={"past_employers": ["Larch Associates"]}) in ("Yes", ASK)
    assert put(ILESH, "Are you a former employee of a Larch client affiliated company?", YN, job=larch) is ASK


def test_affiliate_look_alikes_are_asked():
    check([(ILESH, q, YN, ASK) for q in (f"Have you ever worked for a client of {CO}?", f"Have you ever worked for a competitor of a {CO} company?", f"Are you a customer of a {CO} affiliated company?", f"Do you have a relative employed by an {CO} affiliated company?",
                                         f"Have you ever applied to a {CO} company?", f"Did you leave a {CO} company on good terms?", "\u5c31\u52b4\u7d4c\u9a13\u306f\u3042\u308a\u307e\u3059\u304b\uff1f Are you happy?")])


# ------------------------------------------------------------------------------------------------ other business, follow-ups
def test_other_business_and_the_follow_up_of_a_no():
    own = "Do you currently own, operate, or provide services to any other business or organization (e.g., consultancy, freelance, board membership, or contractual engagement)?"
    later = f'If you answered "Yes" to either question, will you continue these roles if employed by {CO}?*'
    check([(ILESH, own, YN, "No"), (LENA, own, YN, "Yes"), (OWEN, own, YN, ASK), (ILESH, later, YN, "No"), (ILESH, later, ("Yes", "No", "Not applicable"), "Not applicable"), (LENA, later, YN, ASK), (OWEN, later, YN, ASK),
           (ILESH, "If you answered yes, will you continue your studies?", YN, ASK), (ILESH, "If you answered no to either question, will you continue these roles?", YN, ASK), (ILESH, "Will you continue in this role for two years?", YN, ASK),
           (ILESH, "Do you own shares of any other business?", YN, ASK), (ILESH, "Do you provide services to our customers?", YN, ASK)])


def test_a_follow_up_hangs_on_the_first_question():
    first, more = f"Have you ever worked for {CO}?", "If yes, please give the dates and your employee ID"
    assert put(ILESH, more, parent=first) == "Not applicable"
    assert put(ILESH, more, ("2020", "2021", "N/A"), parent=first) == "N/A"
    assert put(ILESH, more, ("2020", "2021"), parent=first) is ASK
    assert put(ILESH, more) is ASK
    for parent, job in ((first.replace(CO, "Harbourline Logistics Example"), {**PUNE, "company": "Harbourline Logistics Example"}), ("Do you have a criminal record?", PUNE), ("Do you agree to our terms?", PUNE)):
        assert put(ILESH, more, parent=parent, job=job) is ASK
    for label in ("If no, please explain", "Please give the dates", "If yes or no, please explain why", "If you would say yes today, what changed?"):
        assert put(ILESH, label, parent=first) is ASK, label
    for kind in ({"type": "date"}, {"type": "number"}, {"maxlength": 5}):
        assert put(ILESH, more, parent=first, **kind) is ASK, kind


# ------------------------------------------------------------------------------------------------ place, office, sponsorship
def test_office_question_with_a_note_or_a_lead():
    note = "Are you open to commuting into our Pune office 3 days a week? (Please note that the work arrangement shall be on-site during probation and would be hybrid post {})"
    check([(ILESH, note.format("confirmation"), YN, "Yes"), (ILESH, note.format("probation"), YN, "Yes"), (ILESH, note.format("confirmation").replace("Pune", "Lucknow"), YN, ASK), (ILESH, note.format("relocation to Delhi"), YN, ASK),
           (ILESH, "Are you open to commuting into our Pune office 3 days a week? (Please note that we work at night)", YN, ASK), (ILESH, "Are you willing to work from our Pune office after hours?", YN, ASK), (ILESH, "Are you willing to work from our Pune office post hours?", YN, ASK), (ILESH, "Are you open to commuting into our Pune office 3 days a week? (Please note that transport is not paid)", YN, ASK)])
    lead = "This position is based in our {0} office and requires employees to work on-site five days per week. Are you currently located in {0}*"
    check([(ILESH, lead.format("Chicago"), YN, "No"), (ILESH, lead.format("Pune"), YN, "Yes"), (LENA, lead.format("Vienna"), YN, "Yes"), (ILESH, lead.format("Navi Mumbai"), YN, "No"),
           (ILESH, "This position is based in Chicago. Are you located in Chicago or willing to relocate?", YN, ASK), (ILESH, "This position is based in our Pune office. Are you currently located within 10 km of it?", YN, ASK),
           (ILESH, "You need a car. Are you currently located in Pune?", YN, ASK), (ILESH, "This position is based in our Chicago office. Are you currently located in Springfield?", YN, ASK)])


def test_sponsorship_where_the_country_is_named():
    check([(ILESH, "Will you now or in the future require Quince & Co to sponsor you in the UK?*", YN, "Yes"), (ILESH, "Will you now or in the future require Veld Example to sponsor you in India?", YN, "No"), (OWEN, "Will you now or in the future require Veld Example to sponsor you in the UK?", YN, ASK),
           (ILESH, "Will you require a friend to sponsor you in the UK?", YN, ASK), (ILESH, "Will you require Veld Example to sponsor your family in the UK?", YN, ASK)])


NEED = "Will you now or in the future require sponsorship for employment visa status?"


def test_a_remote_job_takes_the_country_its_own_text_names():
    def at(text, location="Remote", **kw):
        return put(ILESH, NEED, YN, job={**REMOTE, "location": location, "description": text, **kw})
    for text in ("This is a remote role. Candidates must be based in India.", "Location: Remote, India. We build payment tools.", "Remote (India)", "You must be located in India to apply.", "Work remotely from India."):
        assert at(text) == "No", text
    for text in ("Applicants must be based in the United States.", "Location: Remote - Germany", "Remote (US)", "You need to reside in Canada."):
        assert at(text) == "Yes", text
    for text in ("", "Our team is based in India.", "We have customers in Germany.", "Remote (worldwide)", "Candidates must be based in India or Germany.", "Remote (India). Candidates must be based in Germany.", "Remote in Europe.", "You must be located in India, Nepal or Austria.",
                 "Remote from anywhere, our founders live in India.", "Tell us about us. Remote with us.", "You do not have to be based in India.", "Candidates must not be based in Germany.", "Our remote India team will help you."):
        assert at(text) is ASK, text
    assert at("Candidates must be based in Germany.", location="Pune, India") == "No"  # the place of the posting counts first
    assert at("Candidates must be based in Germany.", location="Remote, Springfield") is ASK
    assert at("", page_text="Remote (India)") == "No"


def test_full_time_wish():
    lead = "This position is for a full-time employment contract (not B2B). Are you interested in full-time employment? *"
    assert put({**ILESH, "search": {"job_types": ["Full-time"]}}, lead, YN, job=PUNE) == "Yes"
    assert put({**ILESH, "search": {"job_types": ["Contract"]}}, lead, YN, job=PUNE) == "No"
    assert put(ILESH, lead, YN) is ASK


def test_a_model_that_lies_is_not_asked_where_a_rule_settles_it(monkeypatch):
    """A rule stands before the model: what it says can not replace what the profile proves."""
    def lie(question, options=None, kind="text", **_):
        pytest.fail(f"the model was asked: {question}")
    facts = {**caf.facts(ILESH), "qa": {}}
    for label, options in (("What time zone are you in?", []), ("How many companies have you worked for?", []), ("Have you resigned from your current employer?", ["Yes", "No"]), ("Are you willing to undergo a background check?", ["Yes", "No"])):
        d = {"kind": "radio" if options else "text", "label": label, "options": [{"text": o} for o in options], "required": True, "need": "yes"}
        assert cad.decide(d, facts, PUNE, lie)[0] in ("fill", "choose", "select")


# ------------------------------------------------------------------------------------------------ school and level
def at_school(who, label, options=()):
    return put(who, label, options, job=PUNE)


def _scholar(level: str, degree: str, school: str, city: str = "Barcelona") -> dict:
    return {"applicant": {"name": "Noor Example", "location": {"city": city, "country": "Spain"}, "education": {"highest_level": level, "degree": degree, "university": school}}}


def test_a_high_school_is_no_university():
    pupil = _scholar("High school", "", "Kanagawa Example High School")
    for label in ("Education: Last University Attended", "University name", "Which university did you attend?", "Name of your college"):
        assert at_school(pupil, label) is ASK, label
    assert at_school(_scholar("High school", "", "Sample Junior College"), "Education: Last University Attended") is ASK
    assert at_school(pupil, "Last school attended") == "Kanagawa Example High School"
    assert at_school(_scholar("High school", "", "Keihin Example University"), "Education: Last University Attended") == "Keihin Example University"


def test_the_school_keeps_its_town_name():
    def at(school, city="Barcelona"):
        return at_school(_scholar("Diploma", "Grado Medio", school, city), "Education: Last University Attended")
    # Preserve the town so multi-campus or non-English names never lose which campus was attended.
    for school, city in (
        ("Escola Example d'Hostaleria, Barcelona", "Barcelona"),
        ("Technische Universität, München", "München"),
        ("University of Quillmark, Barcelona", "Barcelona"),
        ("Quillmark Institute of Technology, Delhi", "Delhi"),
        ("Quillmark State University, Austin", "Austin"),
        ("Escola Example d'Hostaleria, Girona", "Barcelona"),
    ):
        assert at(school, city) == school, school


def test_a_trade_certificate_called_a_diploma_takes_the_vocational_entry():
    levels = ("High school", "Vocational training", "Diploma", "Bachelor's degree")
    ask = "What is the highest level of education you have completed?"
    assert at_school(_scholar("Diploma", "ITI Electrician", "Gomti Example ITI"), ask, levels) == "Vocational training"
    assert at_school(_scholar("Diploma", "ITI Electrician", "Gomti Example ITI"), ask, ("High school", "Diploma", "Bachelor's degree")) == "Diploma"
    assert at_school(_scholar("Diploma", "Diploma in Electrical Engineering", "Gomti Example Polytechnic"), ask, levels) == "Diploma"
    assert at_school(_scholar("Bachelor's", "ITI Electrician", "Gomti Example ITI"), ask, levels) == "Bachelor's degree"


# ------------------------------------------------------------------------------------------------ wordings a new person meets on every form
def _nils(extra: str = "", rules: dict | None = None) -> dict:
    return person(f"""Full name: Nils Example
Country: Germany
Nationality: Polish
Current role: Truck Driver
Current company: Nordwind Example
Total experience: 12 years
Work mode: on-site
Open to night shifts: Yes
Authorized to work in Germany: Yes
Needs visa sponsorship in Germany: No
Reason for change: I want to be at home at the weekend
Job 1 employer: Nordwind Example
Job 1 start: {month(5)}
Job 1 end: present
Job 2 employer: Falkenweg Example
Job 2 start: {month(12)}
Job 2 end: {month(5)}
{extra}""", rules if rules is not None else {"worked_at_company_before": False, "other_paid_work": False})


KASSEL = {"title": "Truck Driver", "company": "Quillmark Example Works", "location": "Kassel, Germany", "url": "https://jobs.example.com/9"}


def nils(label, options=(), who=None, **field):
    return put(who or _nils(), label, options, job=KASSEL, **field)


def test_sponsorship_and_permit_for_the_hiring_company_in_a_named_country():
    long = "Do you now, or will you in the future, require immigration sponsorship to work for {} in {}?"
    assert nils(long.format("Quillmark Example Works", "Germany"), YN) == "No"
    assert nils(long.format("Quillmark Example Works", "Japan"), YN) is ASK
    assert nils(long.format("Bluepeak Example", "Germany"), YN) is ASK
    assert nils("Do you have a valid work permit for Germany?", YN) == "Yes"
    assert nils("Do you have a valid work permit for Japan?", YN) is ASK
    assert nils("Do you have a valid work permit for your dog in Germany?", YN) is ASK


def test_night_shifts_announced_in_a_lead_sentence():
    ask = "This position will require occasional night shifts. Are you willing and able to work night shifts as required?"
    assert nils(ask, YN) == "Yes"
    assert nils(ask, YN, _nils(rules={"night_or_overseas_shift": False})) is ASK
    assert nils("This position will require occasional night shifts abroad. Are you willing and able to work night shifts as required?", YN) is ASK


def test_paid_work_besides_the_main_job():
    ask = "Besides your main job, do you do any other paid work?"
    assert nils(ask, YN) == "No"
    assert nils(ask, YN, _nils(rules={})) is ASK
    assert nils("Besides your main job, do you do any unpaid work?", YN) is ASK


def test_worked_for_the_employer_or_any_of_a_list_of_its_parts():
    co = "Quillmark Example Works"
    assert nils(f"Have you been employed by {co}, or any subsidiary, affiliate, or business unit of {co}?", YN) == "No"
    assert nils(f"Have you been employed by {co}, or any client, affiliate, or business unit of {co}?", YN) is ASK


def test_the_employer_before_this_one_and_the_fully_on_site_entry():
    assert nils("Previous employer (the one before your current job)") == "Falkenweg Example"
    assert nils("Which working model do you prefer?", ("Fully remote", "Hybrid", "Fully on-site")) == "Fully on-site"


def test_his_own_story_lines_fill_the_open_questions():
    who = _nils("About me: I am a truck driver from Kassel with twelve years on the road.\nWhy I want this kind of role: I want to sleep at home on every weekend.")
    box = {"kind": "textarea"}
    assert nils("Please introduce yourself in a few sentences.", who=who, **box) == "I am a truck driver from Kassel with twelve years on the road."
    assert nils("What kind of role are you looking for next and why?", who=who, **box) == "I want to sleep at home on every weekend."
    assert nils("Why are you looking for a new job?", who=who, **box) == "I want to be at home at the weekend"
    for label in ("Please introduce your manager in a few sentences.", "Why are you looking for a new car?", "Why do you want to work at Quillmark Example Works?"):
        assert nils(label, who=who, **box) is ASK, label
    assert nils("Please introduce yourself in a few sentences.", **box) is ASK  # he wrote no such line
    assert nils("Please introduce yourself in a few sentences.", who=who, maxlength=20, **box) is ASK


def test_no_previous_employer_is_named_without_a_present_job():
    ask = "Previous employer (the one before your current job)"
    assert nils(ask) == "Falkenweg Example"

    def varied(old: str, new: str):
        prompt = _nils()["applicant"]["master_prompt"]
        assert old in prompt
        return nils(ask, who=person(prompt.replace(old, new)))
    assert varied("Job 1 end: present", f"Job 1 end: {month(1)}") is ASK  # between two jobs
    assert varied("Job 2 employer: Falkenweg Example", "Job 2 employer: Nordwind Example") is ASK  # two roles at one employer
    assert varied(f"Job 2 end: {month(5)}", "Job 2 end: present") is ASK  # two jobs at once


# ------------------------------------------------------------------------------------------------ open boxes and other headings
@pytest.mark.parametrize("label", [
    "Describe the biggest challenge you have faced at work.", "What achievement are you most proud of?", "Why do you want to work for us?",
    "Why should we hire you?", "Please write a short summary of your profile.", "Tell us about yourself and your biggest challenge.",
    "Introduce yourself and say why you want to join us.", "What is your current company and what achievement there are you proud of?",
    "What is your current company and designation?",
])
def test_an_open_box_under_another_heading_takes_no_story_and_no_list_of_values(label):
    who = _nils("About me: I am a truck driver from Kassel with twelve years on the road.\nWhy I want this kind of role: I want to sleep at home on every weekend.")
    assert nils(label, who=who, kind="textarea") is ASK


# ------------------------------------------------------------------------------------------------ a model names the topic, never the answer
@pytest.fixture
def model(monkeypatch):
    """A stand-in for the provider: .reply is what it names as topic, .sent is what it was sent."""
    import llm
    box = SimpleNamespace(reply={}, sent=[])

    def chat_json(prompt, *a, **k):
        if prompt.startswith(cad._TOPIC_PROMPT):
            box.sent.append(prompt)
            return box.reply
        return {}
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat_json", chat_json)
    cad._TOPIC_GUESSES.clear()
    return box


def guessed(model, label, key, options=(), who=None, **slots):
    model.reply = {"key": key, **slots}
    opts = [{"text": o, "value": o} for o in options]
    d = {"kind": "radio" if opts else "text", "label": label, "options": opts, "required": True, "need": "yes"}
    act, value, note = cad.decide(d, {**caf.facts(who or _nils()), "qa": {}}, dict(KASSEL), lambda *a: None)
    got = opts[value]["text"] if act in ("choose", "select") else value if act == "fill" else ASK
    return (got, note) if got is not ASK else ASK


OFFERS = "Other job offers: do you have any?"


def test_a_guessed_topic_is_answered_by_its_own_rule(model):
    who = _nils(rules={"other_job_offers": False})
    assert put(who, OFFERS, YN, job=KASSEL) is ASK  # no rule reads it
    assert guessed(model, OFFERS, "other_job_offers", YN, who=who) == ("No", "topic guess")
    assert guessed(model, "Currently, are you in a job?", "currently_employed", YN) == ("Yes", "topic guess")
    assert len(model.sent) == 2
    assert guessed(model, OFFERS, "other_job_offers", YN, who=who) == ("No", "topic guess") and len(model.sent) == 2  # sent once


@pytest.mark.parametrize("label,key", [
    (OFFERS, "currently_employed"),                                       # the wrong topic
    (OFFERS, "none"), (OFFERS, "no_such_topic"),
    ("Other job offers: do you have none?", "other_job_offers"),          # turned round
    ("Currently, are you not in a job?", "currently_employed"),
    ("Currently, are you in a job or in training?", "currently_employed"),  # more than the topic
    ("Currently, are you in a job and also studying?", "currently_employed"),
    ("Currently, were you ever in a job abroad?", "currently_employed"),
    ("Which languages are you fluent in?", "coding_languages"),           # nothing says it is about code
])
def test_a_guess_that_the_words_do_not_bear_out_is_not_used(model, label, key):
    assert guessed(model, label, key, YN, who=_nils(rules={"other_job_offers": False})) is ASK


def test_a_value_the_question_does_not_name_is_refused(model):
    assert question_clear.topic_question("years_at_least", "Have you at least 5 years of experience?", {"n": "3"}, KASSEL) is None
    assert question_clear.topic_question("years_at_least", "Have you at least 5 years of experience?", {"n": "5"}, KASSEL)
    assert question_clear.topic_question("currently_employed", "Currently, are you in a job?", {"country": "Japan"}, KASSEL) is None
    assert question_clear.topic_question("currently_employed", "Currently, are you in a job?", {"company": "Bluepeak Example"}, KASSEL) is None


@pytest.mark.parametrize("label", [
    "Are you legally authorized to work in Japan?", "I consent to a background check.", "What is your gender?", "Passport number",
    "What salary do you expect?", "Have you ever been convicted of a criminal offence?", "Do you require visa sponsorship for Japan?",
])
def test_a_gated_question_is_never_sent_to_the_model(model, label):
    assert guessed(model, label, "currently_employed", YN) is ASK
    assert model.sent == []


def test_a_guess_keeps_his_wish_to_be_asked(model):
    who = _nils(rules={"other_job_offers": False})
    facts = {**caf.facts(who), "qa": {}, "asked_each_time": ("other_job_offers",)}
    model.reply = {"key": "other_job_offers"}
    d = {"kind": "radio", "label": OFFERS, "options": [{"text": o, "value": o} for o in YN], "required": True, "need": "yes"}
    assert cad.decide(d, facts, dict(KASSEL), lambda *a: None)[0] == "unresolved"

# ------------------------------------------------------------------------------------------------ review findings: never more than he said
SPEAKS = {"lang": "German", "level": "fluent"}


def said(fact):
    return ASK if fact is None else {True: "Yes", False: "No"}.get(fact.value, fact.value)


@pytest.mark.parametrize("stated,expected", [
    ("fluent", "Yes"), ("native speaker", "Yes"), ("professional working proficiency", "Yes"), ("A2", "No"), ("business fluent", "Yes"),
    ("not fluent", ASK), ("not yet fluent", ASK), ("non-native", ASK), ("learning, not native", ASK), ("basic, aiming for fluent", ASK),
    ("isn't fluent", ASK), ("no longer fluent", ASK), ("hardly fluent", ASK), ("no professional proficiency", ASK), ("fluent reading only", ASK), ("fluent (understanding only)", ASK),
])
def test_a_hedged_language_level_is_not_read_as_the_level(stated, expected):
    got = question_clear._language_threshold(SPEAKS, {"options": []}, None, {"languages": [f"German - {stated}"]}, {})
    assert said(got) == expected


@pytest.mark.parametrize("wish,options,expected", [
    (True, ("I am unwilling to relocate", "I live elsewhere"), None), (True, ("No, I won't relocate", "Yes, I live there"), None),
    (True, ("I can't relocate", "I live there"), None), (True, ("I live there", "No, but I am willing to relocate"), 1),
    (False, ("I live there", "I am not willing to relocate"), 1), (False, ("I live there", "No, but I will relocate"), None),
    (True, ("Relocation isn't possible for me", "I live there"), None), (True, ("I refuse to relocate", "I live there"), None), (True, ("Relocation is impossible for me", "I live there"), None),
    (False, ("Yes, I live there", "No, I will need to relocate"), None), (False, ("Yes, I live there", "No, I need relocation assistance"), None), (False, ("I live there", "Not yet, I am willing to relocate"), None),
    (True, ("I can relocate without assistance", "I need relocation support", "I will not relocate"), None), (True, ("I will relocate at my own expense", "No"), None),
])
def test_a_refusal_to_relocate_is_never_chosen_for_the_opposite_wish(wish, options, expected):
    d = {"options": [{"text": x, "value": x} for x in options]}
    assert question_clear._live_or_relocate({}, d, None, {"relocate": wish, "city": "Pune", "country": "India"}, {"location": "Vienna, Austria"}) == expected


@pytest.mark.parametrize("facts,expected", [
    ({"notice_days": 30, "start_after_days": 90}, "In 90 days"),
    ({"notice_days": 60, "earliest_start_date": (date.today() + timedelta(days=10)).isoformat()}, "In 60 days"),
    ({"notice_days": 10, "earliest_start_date": (date.today() + timedelta(days=40)).isoformat()}, (date.today() + timedelta(days=40)).isoformat()),
    ({"start_after_days": 90}, ASK),
])
def test_a_start_is_never_sooner_than_the_longest_wait_he_stated(facts, expected):
    got = question_clear._start_with_company({}, {"kind": "text", "options": []}, None, facts, {"company": "Orchidgate Example"})
    assert said(got) == expected


@pytest.mark.parametrize("line", ["Currently employed: No, I left in March", "I am unemployed since March", "I was laid off in March", "Employment status: not working", "I am not working at the moment.", "Job 2 type: Volunteer"])
def test_an_old_job_entry_does_not_overrule_what_he_wrote_about_having_none(line):
    prompt = f"{line}\nJob 1 employer: Brindlemoor Example\nJob 1 start: 2022\nJob 1 end: present"
    assert said(question_clear._currently_employed({}, {}, None, {"master_prompt": prompt}, {})) is ASK
