"""Wordings that were asked again at every new employer although the profile, a standing answer or an earlier reply settles them,
and look-alikes that must stay a question. Invented people, employers and wordings only.

Every row is one field of one form: (label, options, expected). expected ASK: only the owner can answer it."""
from __future__ import annotations

import collections
import copy

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import form_qa

ASK = None
YN = ("Yes", "No")
ASHA = {
    "applicant": {"name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha.rao@example.com", "phone": "+919876543210", "experience_years": 4.4,
                  "linkedin": "https://linkedin.example/asha", "github": "https://github.example/asha",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411014"},
                  "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True, "willing_to_relocate": "Yes",
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech Computer Science", "university": "Example Institute of Technology", "graduation_year": "2021"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer", "history": [{"company": "Beta Corp"}, {"company": "Gamma Works"}]},
    "compensation": {"expected_ctc_inr": 1800000, "current_ctc_inr": 1200000, "notice_period_days": 30},
    "screening": {"work_mode": "hybrid", "languages": ["English - Fluent", "Hindi - Native"]}, "search": {"job_types": ["Full-time"], "skills": ["AWS"], "locations": ["Pune", "Mumbai", "Hyderabad"]},
    "answer_rules": {"relevant_experience_is_total_in_own_role": True, "relocate_when_costs_are_not_paid": True, "sponsorship_needed_outside_authorized_countries": True, "notice_takes_next_longer_option": True,
                     "relatives_at_company": False, "worked_at_company_before": False, "office_days_in_my_cities": True, "interview_on_working_days": True, "other_paid_work": False, "other_job_offers": True,
                     "fixed_term_contract": None, "night_or_overseas_shift": None, "restrictive_agreement": None, "salary_without_currency": True},
}
JONAS = {
    "applicant": {"name": "Jonas Keller", "first_name": "Jonas", "last_name": "Keller", "email": "jonas.keller@example.org", "phone": "+4915112345678", "experience_years": 6,
                  "location": {"city": "Hamburg", "state": "Hamburg", "country": "Germany", "postal_code": "20095"}, "work_authorization": "Yes", "requires_sponsorship": "No"},
    "experience": {"current_company": "Harbour Clinic", "current_title": "Nurse", "history": [{"company": "Harbour Clinic"}, {"company": "Linden Care Group"}]},
    "screening": {"work_mode": "onsite"}, "search": {"skills": ["Triage"], "locations": ["Hamburg"]},
    "answer_rules": {"other_paid_work": True, "other_job_offers": False, "fixed_term_contract": True, "night_or_overseas_shift": False, "restrictive_agreement": False, "office_days_in_my_cities": True},
}
PUNE = {"title": "DevOps Engineer", "company": "Bluepeak Systems", "location": "Pune, India", "url": "https://jobs.example.com/1"}
REMOTE = {"title": "Cloud Engineer", "company": "Tidewater Labs", "location": "Remote", "url": "https://jobs.example.com/2"}
LONDON = {"title": "Cloud Engineer", "company": "Fernhill Group", "location": "London, United Kingdom", "url": "https://jobs.example.com/3"}
FORMER = {"title": "Cloud Engineer", "company": "Quarry Data (formerly Slate Storage)", "location": "Pune, India", "url": "https://jobs.example.com/4"}
GAMMA = {"title": "Cloud Engineer", "company": "Gamma Works India Pvt Ltd", "location": "Pune, India", "url": "https://jobs.example.com/5"}
HAMBURG = {"title": "Nurse", "company": "Elbe Hospital", "location": "Hamburg, Germany", "url": "https://jobs.example.com/6"}


def rows(person, job, options, expected, text):
    return [(person, job, line.strip(), options, expected) for line in text.strip().splitlines()]


RELATIVES = (
    rows(ASHA, PUNE, YN, "No", """Do you have any relatives working at Bluepeak Systems?
Do you have any first degree or blood relatives working at Bluepeak?*
Are any of your relatives currently employed by Bluepeak Systems?
Do any members of your family work for our company?
Are you related to anyone who works at Bluepeak Systems?
Is any family member of yours employed with us?
Does a relative of yours work here?
Do you have family members or close relatives employed at this organization?
Are you related to any current employee of the company?
Any relatives working with Bluepeak Systems?
Do you have a spouse, parent, sibling or child who works for Bluepeak Systems?
Do you have relatives employed by Bluepeak Systems or its subsidiaries?
Do you have any relatives working at Bluepeak Systems? If yes, please provide their name and relationship""")
    + rows(ASHA, PUNE, (), "No", "Do you have any relatives working in our company? If yes, please share details")
    + rows(ASHA, PUNE, ("No, I do not have relatives here", "Yes, I have a relative here"), ASK, "Do you have relatives here and in the government?")
    + rows(ASHA, PUNE, YN, ASK, """Do you know anyone who works at Bluepeak Systems?
Were you referred by a relative working at Bluepeak Systems?
Do you have any relatives who are government officials?
Do you have relatives working for a competitor of Bluepeak Systems?
Do you have relatives in Canada?""")
    + rows(JONAS, HAMBURG, YN, ASK, "Do you have any relatives working at Elbe Hospital?"))

WORKED = (
    rows(ASHA, PUNE, YN, "No", """Have you previously worked for Bluepeak Systems (including as a contractor or intern)?
Have you worked at Bluepeak before, either as an employee or as a contractor?
Are you a former employee of Bluepeak Systems?
Are you a current or former employee of Bluepeak Systems?
Were you ever employed at Bluepeak Systems?
Have you been previously employed with us?
Did you work for Bluepeak Systems in the past?
Have you ever worked with our organization before?
Do you have previous work experience at Bluepeak Systems?
Have you previously been employed by Bluepeak Systems as a full-time employee?
Have you ever interned or worked at Bluepeak Systems?
Have you previously worked for Bluepeak Systems? Current Bluepeak employees should apply through the internal portal.""")
    + rows(ASHA, FORMER, YN, "No", """Have you previously worked for Quarry Data (formerly Slate Storage)?
Have you ever worked for Quarry Data or Slate Storage?""")
    + rows(ASHA, {**FORMER, "company": "Quarry Data"}, YN, "Yes", "Have you previously worked for Quarry Data (formerly Gamma Works)?")
    # changed on purpose: his rule says No for every employer outside his work history, and no employer in it is related to this one by name
    + rows(ASHA, PUNE, YN, "No", """Have you ever been employed by Bluepeak Systems or any of its subsidiaries?
Have you ever worked for Bluepeak Systems or one of its affiliates in any capacity?""")
    + rows(ASHA, GAMMA, YN, "Yes", """Have you previously worked for Gamma Works (including as a contractor or intern)?
Have you ever worked for Gamma Works or any of its subsidiaries?""")
    + rows(ASHA, PUNE, (), "NA", "Are you an ex-Bluepeak employee? If Yes: Please provide your Bluepeak Employee ID, If No: Mention NA")
    + rows(ASHA, PUNE, YN, ASK, """Have you ever worked for a competitor of Bluepeak Systems?
Have you ever worked with a client of Bluepeak Systems?
Have you previously applied to Bluepeak Systems?
Have you previously interviewed with Bluepeak Systems?
Have you ever worked for a government agency?
Have you ever worked for one of the Big Four?""")
    + rows(JONAS, {**HAMBURG, "company": "Linden Care"}, YN, "Yes", "Have you ever worked for Linden Care Group?"))

OFFICE = (
    rows(ASHA, PUNE, YN, "Yes", """Would you be happy to commute to our Pune office three days a week?
The team is in the office three days a week. Are you willing to work from the office on a hybrid basis?
Are you able to work from our Pune office at least three days a week?
Are you comfortable working from the office 3 days per week?
Can you work from our Pune office at least two days a week?
Are you comfortable with a hybrid work mode? (3 days office, 2 days home)
Are you willing to work in a hybrid model with 3 days from office?
Would you be able to come to the Pune office twice a week?
Are you okay with working from office 5 days a week in Pune?
Are you comfortable with a hybrid work schedule (3 days in office)?
This is a hybrid role with 3 days in the Pune office. Is this okay for you?
Will you be able to attend the office 4 days a week?
Are you able to commute to our Pune location?
Are you comfortable commuting to this job's location?
Are you willing to work onsite in Pune 5 days a week?""")
    + rows(ASHA, {**PUNE, "location": "Hyderabad, India"}, YN, "Yes", """Are you able to work from our Hyderabad office at least three days a week?
Are you comfortable working 3 days a week from our Hyderabad office?""")
    + rows(ASHA, REMOTE, YN, ASK, """Are you comfortable working from the office 3 days per week?
Can you commute to our office in Austin, Texas?
Are you able to work from our Chennai office three days a week?""")
    + rows(ASHA, LONDON, YN, ASK, """The job is based in the office. Can you work from our office in London, UK?
Are you able to work from our London office 3 days a week?
Are you willing to work in the office 3 days a week?""")
    + rows(ASHA, PUNE, YN, ASK, """Are you able to work from our Pune office on Sundays?
Are you able to work from our Nagpur office 3 days a week?
Are you able to work from our Pune office without a desk 3 days a week?
Do you live within 10 km of our Pune office?""")
    + rows(JONAS, HAMBURG, YN, "Yes", "Can you work from our Hamburg office three days per week?"))

INTERVIEW = (
    rows(ASHA, PUNE, YN, "Yes", """Can you attend a virtual interview on business days?
Are you available for interviews on weekdays?
Would you be available for a video interview on working days?
Can you attend an online interview on a weekday?
Will you be available for interviews from Monday to Friday?""")
    + rows(ASHA, PUNE, YN, ASK, """Are you available for an interview on 19 January?
Are you available to interview during business hours?
Are you available for a virtual interview on Monday at 3 PM?
Are you available for an interview tomorrow?
Are you available for an interview on Saturday?
Are you available for a virtual interview on weekdays between 10 AM and 12 PM?
Are you available for a face to face interview on weekdays in Nagpur?
Can you join a video interview on weekdays, preferably in the evening?""")
    + rows(JONAS, HAMBURG, YN, ASK, "Are you available for interviews on weekdays?"))

OTHER_WORK = (
    rows(ASHA, PUNE, YN, "No", """Are you a board member or director of another company?
Are you employed anywhere besides your main job?
Do you have any other paid work?
Do you have any outside employment or business interests?
Do you hold any directorships in other companies?
Are you engaged in any other business or employment besides your current job?
Do you do any freelance work alongside your main job?
Do you have a second job?
Are you currently involved in any paid activity outside your main employment?
Do you currently hold any external board positions?
Do you have any secondary employment?""")
    + rows(ASHA, PUNE, YN, ASK, """Do you have any other experience?
Would you give up your other paid work if hired?
Do you have experience as a board member?
Do you own shares in a competitor?
Have you ever done freelance work?""")
    + rows(JONAS, HAMBURG, YN, "Yes", """Do you have any other paid work?
Do you have a second job?""")
    + rows(JONAS, HAMBURG, (), ASK, "Do you have any other paid work? If yes, please give details"))

OFFERS = (
    rows(ASHA, PUNE, YN, "Yes", """Do you have any other job offers?
Are you currently holding any other offers?
Do you have any offers in hand?
Do you currently hold an offer from another company?
Are you holding any other job offer at the moment?
Do you have any pending job offers?""")
    + rows(ASHA, PUNE, (), ASK, """Do you have any offers in hand? If yes, please mention the CTC
How many offers do you have in hand?""")
    + rows(ASHA, PUNE, YN, ASK, """Have you ever declined an offer from Bluepeak Systems?
Have you accepted any other offer?
Are you interviewing with other companies?
Do you have an offer from Orchid Retail?""")
    + rows(JONAS, HAMBURG, YN, "No", """Do you have any other job offers?
Do you have any offers in hand?"""))

CONTRACT = (
    rows(JONAS, HAMBURG, YN, "Yes", """Are you open to a fixed-term contract?
Would you accept a fixed term contract of 12 months?
This is a 6-month contract position. Are you interested?
Are you willing to work on a temporary contract?
Are you comfortable with a 12 month fixed-term contract?
This is a full-time contract for 9 months in Hamburg. Would you be open to this opportunity?""")
    + rows(ASHA, PUNE, YN, ASK, """Are you open to a fixed-term contract?
This is a full-time contract for 9 months in Mumbai. Would you be open to this opportunity?""")
    + rows(JONAS, HAMBURG, YN, ASK, """Are you open to a fixed-term contract without pay?
Are you currently on a fixed-term contract?
This is a full-time contract for 9 months in Munich. Would you be open to this opportunity?"""))

NIGHT = (
    rows(JONAS, HAMBURG, YN, "No", """Are you willing to work night shifts?
Are you comfortable working in night shift?
Are you open to working in US EST hours?
Are you willing to work US hours?
Can you work the night shift?""")
    + rows(ASHA, PUNE, YN, ASK, """Are you open to working US Eastern hours (7:00 PM - 4:00 AM IST)?
Are you willing to work night shifts?
Are you comfortable with overlapping with the US time zone?""")
    + rows(JONAS, HAMBURG, YN, ASK, """Have you ever worked night shifts?
Do you currently work night shifts?"""))

RESTRICT = (
    rows(JONAS, HAMBURG, YN, "No", """Are you bound by any non-compete agreement?
Are you subject to a non-compete or non-solicitation agreement with your current employer?
Do you have a non-compete clause in your current contract?
Are you currently subject to any restrictive covenants?
Are you a party to any agreement that would restrict your ability to work for Elbe Hospital?""")
    + rows(ASHA, PUNE, YN, ASK, """Are you bound by any non-compete agreement?
Are you subject to any restrictive covenants?""")
    + rows(JONAS, HAMBURG, YN, ASK, """Are you willing to sign a non-compete agreement?
Are you subject to a non-compete, confidentiality or similar agreement with a previous employer?
Do you agree to the non-compete agreement of Elbe Hospital?
Have you read the non-compete policy?"""))

LEGAL = (
    rows(ASHA, PUNE, YN, "Yes", """Are you eligible to work in the country of this vacancy?
Are you legally authorised to work in the country this job is advertised in?
Do you have the right to work in the country where the role is located?
Do you have current India work authorization?""")
    + rows(ASHA, PUNE, YN, "No", """Do you need sponsorship from the company to get a work permit for the country where this job is advertised?
If we hire you, will you need visa sponsorship to continue working?
Will you ever require company sponsorship to keep or extend your work authorization?
Will you now or in the future require Bluepeak to sponsor you in India?""")
    + rows(ASHA, LONDON, YN, "Yes", """Do you need sponsorship from the company to get a work permit for the country where this job is advertised?
Will you now or in the future require Fernhill to sponsor you in the UK?
If we hire you, will you need visa sponsorship to continue working?""")
    + rows(ASHA, LONDON, YN, "No", """Do you have a current UK work permit?
Are you eligible to work in the country of this vacancy?
UK Work Authorization""")
    + rows(ASHA, REMOTE, YN, ASK, """Are you eligible to work in the country of this vacancy?
Will you ever require company sponsorship to keep or extend your work authorization?
Do you meet the location and work authorization requirements of this role?""")
    + rows(ASHA, PUNE, YN, "Yes", "Do you meet the location and work authorization requirements of this role?")
    + rows(ASHA, LONDON, YN, "No", "Do you meet the work authorization requirements for this role?")
    + rows(ASHA, PUNE, YN, ASK, """Has your work permit ever been revoked?
Are you authorized to work in India on a permanent basis?
Have you ever required sponsorship for a visa?"""))

SALARY = (
    rows(ASHA, REMOTE, (), "1800000 INR per year", """Desired Salary:
Salary expectations
What are your salary expectations?
Expected salary
What is your desired annual salary?
Desired salary Required""")
    + rows(ASHA, LONDON, (), "1800000 INR per year", "What are your salary expectations?")
    + rows(ASHA, PUNE, (), "1800000", """Desired Salary:
What are your salary expectations?""")
    + rows(ASHA, REMOTE, (), ASK, """Desired salary (USD)
Expected salary in EUR
What is your desired hourly rate?
Expected monthly salary
Current salary
Desired bonus""")
    + rows(ASHA, REMOTE, ("Under 50,000", "50,000 - 100,000", "Over 100,000"), ASK, "Desired Salary")
    + rows(JONAS, REMOTE, (), ASK, "Desired Salary:"))

MARKS = (
    rows(ASHA, PUNE, (), "asha.rao@example.com", """EmailRequired
Email Required
Email AddressRequired
Email* Required
Email: Required""")
    + rows(ASHA, PUNE, (), "+919876543210", """Phone Required
PhoneRequired
Mobile Number Required""")
    + rows(ASHA, PUNE, (), "Asha", """Legal First NameRequired
First Name Required""")
    + rows(ASHA, PUNE, (), "Rao", "Last NameRequired") + rows(ASHA, PUNE, (), "411014", """ZIP Code Required
Postal CodeRequired""")
    + rows(ASHA, PUNE, (), "Pune", """CityRequired
CityBegin typing to search
City Start typing your city
City Required""")
    + rows(ASHA, PUNE, (), "https://linkedin.example/asha", "LinkedIn URLRequired")
    + rows(ASHA, PUNE, (), "Beta Corp", "Current Company Required")
    + rows(ASHA, PUNE, YN, "Yes", "Are you at least 18 years old? Required")
    + rows(ASHA, PUNE, (), ASK, """Visa Required
Accommodation required
Training Required
Skills required
Equipment Required""")
    + rows(ASHA, PUNE, YN, ASK, """Relocation Required
Is sponsorship required?
Accommodation required"""))

FACTS = (
    rows(ASHA, PUNE, YN, "Yes", """We offer a full-time employment contract only. Are you interested in a full-time job?
This role is a full-time permanent position. Are you interested in full-time employment?""")
    + rows(ASHA, PUNE, ("Basic", "Intermediate", "Fluent", "Native"), "Fluent", """English is needed every day in this position. Please rate your English proficiency:
Good English is required for this role. How would you rate your English proficiency?""")
    + rows(ASHA, PUNE, ("Basic", "Intermediate", "Fluent", "Native"), ASK, "German is needed every day in this position. Please rate your German proficiency:")
    + rows(ASHA, PUNE, (), "4.4", """Total experience (in years)
How many years of experience do you have?""")
    + rows(ASHA, PUNE, (), ASK, "Total experience in weeks"))

GROUPS = {"relatives": RELATIVES, "worked": WORKED, "office": OFFICE, "interview": INTERVIEW, "other work": OTHER_WORK, "offers": OFFERS, "contract": CONTRACT, "night": NIGHT, "restrict": RESTRICT,
          "legal": LEGAL, "salary": SALARY, "marks": MARKS, "facts": FACTS}


def answered(person, job, label, options):
    """What is put into the empty box, or ASK."""
    F = {**caf.facts(copy.deepcopy(person)), "qa": {}}
    opts = [{"text": o, "value": o} for o in options]
    act, value, _ = cad.decide({"kind": "radio" if opts else "text", "label": label, "options": opts, "required": True, "need": "yes"}, F, dict(job))
    return opts[value]["text"] if act in ("choose", "select") else value if act == "fill" else ASK


def verdict(row):
    person, job, label, options, expected = row
    got = answered(person, job, label, options)
    return "right" if got == expected else "asked" if got is ASK else "wrong", got


@pytest.fixture(autouse=True)
def nothing_saved(monkeypatch):
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: None)


@pytest.mark.parametrize("group", GROUPS)
def test_each_group_is_answered_or_asked_as_expected(group):
    bad = [(row[2], row[1]["location"], row[4], got) for row in GROUPS[group] if (got := verdict(row)[1]) != row[4]]
    assert not bad


def test_the_list_is_long_and_never_wrong():
    every = [row for group in GROUPS.values() for row in group]
    counts = collections.Counter(verdict(row)[0] for row in every)
    assert len(every) >= 200 and not counts["wrong"], counts
