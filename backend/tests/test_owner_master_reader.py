"""Every kind of line of the universal Master Prompt is understood by the rules alone, without any AI.

Each case is a small profile text, a question as a form asks it, and what may stand in the box. The provider is switched off:
what a rule can read must not depend on it. All people, employers and amounts are invented."""
import re

import llm
import pytest
from master_people import (
    ASK,
    JOBS,
    PROMPTS,
    START,
    YN,
    Day,
    Desk,
    Holds,
    Model,
    N,
    Pay,
    _flat,
    sections,
    verdict,
)

INDIA, GERMANY, US, NIGERIA = (JOBS[k] for k in ("india_fresher", "germany_nurse", "us_engineer", "nigeria_accountant"))
LEVELS = ("High School", "Diploma", "Bachelor's Degree", "Master's Degree")


class Off(Model):
    def answer(self, url, user, system):
        raise llm.LLMError("TimeoutError: timed out", transient=True)


class Rubbish(Model):
    def answer(self, url, user, system):
        return self.wrap("I can not help with that.")


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


def ask(desk, text, question, options=(), job=INDIA):
    return desk.sit(text, Off(lambda item: None)).box(question, options, "", job)


# (lines of the profile, question, what may stand in the box, choices, job)
IDENTITY = [
    ("Full name: Mira Solberg", "Full name", "Mira Solberg", (), INDIA),
    ("Full name: Mira Solberg", "First name", "Mira", (), INDIA),
    ("Full name: Mira Solberg", "Last name", "Solberg", (), INDIA),
    ("Full name: Mira Solberg\nMiddle name: Anneke", "Middle name", "Anneke", (), INDIA),
    ("Full name: Mira Solberg\nMiddle name: Anneke", "Last name", "Solberg", (), INDIA),
    ("Full name: Mira Anneke Solberg\nMiddle name: Anneke", "Last name", "Solberg", (), INDIA),
    ("Email: mira@example.org", "Email address", "mira@example.org", (), INDIA),
    ("Phone: +49 151 0000000", "Phone number", Holds("151"), (), GERMANY),
    ("Current city: Tromso", "Which city do you live in?", "Tromso", (), INDIA),
    ("State: Bavaria", "State", "Bavaria", (), GERMANY),
    ("Country: Germany", "Country of residence", "Germany", (), GERMANY),
    ("Postal code: 04109", "Postal code", "04109", (), GERMANY),
    ("Nationality: Indian", "Nationality", "Indian", (), GERMANY),
    ("LinkedIn: https://www.linkedin.com/in/mira-example", "LinkedIn URL", "https://www.linkedin.com/in/mira-example", (), INDIA),
    ("GitHub: https://github.com/mira-example", "GitHub URL", "https://github.com/mira-example", (), INDIA),
    ("Portfolio: https://mira.example.org", "Portfolio URL", "https://mira.example.org", (), INDIA),
    ("Current role: Test Engineer", "Current job title", "Test Engineer", (), INDIA),
    ("Current company: Fjordlys Example", "Current company", "Fjordlys Example", (), INDIA),
]
TIMES = [
    ("Total experience: 4 years", "Total work experience in years", N(4, unit="year"), (), INDIA),
    ("Total experience: 4.4 years", "Total work experience in years", N(4.4, unit="year"), (), INDIA),
    ("Total experience: 4.5 years", "Total work experience in years", N(4.5, unit="year"), (), INDIA),
    ("Total experience: 10.5 years", "Total work experience in years", N(10.5, unit="year"), (), INDIA),
    ("Total experience: 53 months", "Total work experience in months", N(53, unit="month"), (), INDIA),
    ("Total experience: 53 months", "Total work experience in years", N(4.4, 4.42, unit="year"), (), INDIA),
    ("Total experience: 53 months", "How many years of work experience do you have?", "3-5 years", ("0-1 years", "1-3 years", "3-5 years", "5+ years"), INDIA),
    ("Total experience: 53 months", "Do you have at least 5 years of work experience?", "No", YN, INDIA),
    ("Total experience: 53 months", "Do you have at least 4 years of work experience?", "Yes", YN, INDIA),
    ("Total experience: 4 years 5 months", "Total work experience in months", N(53, unit="month"), (), INDIA),
    ("Total experience: 4 years 5 months", "Total work experience in years", N(4.4, 4.42, unit="year"), (), INDIA),
    ("Total experience: 8 months", "Total work experience in months", N(8, unit="month"), (), INDIA),
    ("Total experience: 8 months", "Total work experience in years", N(0.7, 0.67, unit="year"), (), INDIA),
    ("Total experience: 120 months", "Total work experience in years", N(10, unit="year"), (), INDIA),
    ("Total experience: 0 years", "Total work experience in years", N(0, unit="year"), (), INDIA),
    ("## Skill years\nPython: 2 years", "How many years of experience do you have with Python?", N(2, unit="year"), (), INDIA),
    ("## Skill years\nPython: 8 months", "How many months of experience do you have with Python?", N(8, unit="month"), (), INDIA),
    ("## Skill years\nPython: 53 months", "How many years of experience do you have with Python?", N(4.4, 4.42, unit="year"), (), INDIA),
    ("## Skill years\nPython: 1.5 years", "How many months of experience do you have with Python?", N(18, unit="month"), (), INDIA),
    ("## Skill years\nPatient care: 8 months", "How many months of experience do you have in patient care?", N(8, unit="month"), (), GERMANY),
    ("Total experience: 9 years\n## Skill years\nPython: 2 years", "How many years of experience do you have with Java?", ASK, (), INDIA),
    ("Total experience: 9 years", "How many years of experience do you have with Python?", ASK, (), INDIA),
]
SKILLS = [
    ("## Skill years\nSkills: Docker, Bash", "Do you have experience with Docker?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: Docker, Bash", "How many years of experience do you have with Docker?", ASK, (), INDIA),
    ("## Skill years\nSkills: Docker (daily use), Bash", "Do you have experience with Bash?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: Docker (daily use), Bash", "Do you have experience with Docker?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: Docker, Rust (learning)", "Do you have professional experience with Rust?", ASK, YN, INDIA),
    ("## Skill years\nSkills: Docker, Bash\nTools: Jenkins, Git", "Do you have experience with Docker?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: Docker, Bash\nTools: Jenkins, Git", "Do you have experience with Jenkins?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: C++, C#, Node.js, CI/CD", "Do you have experience with C++?", "Yes", YN, INDIA),
    ("## Skill years\nSkills: Java", "Do you have experience with JavaScript?", ASK, YN, INDIA),
]
EDUCATION = [
    ("Highest qualification: Bachelor's degree", "Highest level of education", "Bachelor's Degree", LEVELS, INDIA),
    ("Highest qualification: Master's degree", "What is your highest qualification?", "Master's Degree", LEVELS, INDIA),
    ("Degree: BSc Botany", "Degree", "BSc Botany", (), INDIA),
    ("Branch: Botany", "Field of study", "Botany", (), INDIA),
    ("University: Lyngen Example University", "University", "Lyngen Example University", (), INDIA),
    ("Graduation year: 2021", "Year of graduation", "2021", (), INDIA),
    ("CGPA: 8.4", "CGPA", "8.4", (), INDIA),
]
NOTICE = [
    ("Notice period: 30 days", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("Notice period: 1 month", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("Notice period: 2 months", "What is your notice period?", "60 days", ("30 days", "60 days", "90 days"), INDIA),
    ("Notice period: 4 weeks", "Notice period in days", N(28, unit="day"), (), INDIA),
    ("Notice period: 0 days", "Notice period in days", N(0, unit="day"), (), INDIA),
    ("Notice negotiable: No", "Is your notice period negotiable?", "No", YN, INDIA),
    ("Serving notice: Yes", "Are you currently serving your notice period?", "Yes", YN, INDIA),
    ("Can join immediately: No", "Can you join immediately?", "No", YN, INDIA),
    ("Can join immediately: Yes", "Can you join immediately?", "Yes", YN, INDIA),
    (f"Earliest start date: {START}", "Earliest start date", Day(START), (), INDIA),
    (f"Serving notice: Yes\nLast working day: {START}", "What is your last working day?", Day(START), (), INDIA),
]
PLACE = [
    ("Preferred locations: Pune, Hyderabad", "Preferred work locations", Holds("Pune", "Hyderabad"), (), INDIA),
    ("Work mode: any", "Are you comfortable working remotely?", "Yes", YN, INDIA),
    ("Work mode: remote", "Preferred work arrangement", "Remote", ("Remote", "Hybrid", "On-site"), INDIA),
    ("Work mode: on-site", "Preferred work arrangement", "On-site", ("Remote", "Hybrid", "On-site"), INDIA),
    ("Willing to relocate: Yes", "Are you willing to relocate?", "Yes", YN, INDIA),
    ("Willing to relocate: No", "Are you willing to relocate?", "No", YN, INDIA),
    ("Willing to travel: 25%", "How much are you willing to travel (%)?", N(25, unit="percent"), (), INDIA),
    ("Willing to travel: 25%", "Are you willing to travel up to 50% of the time?", "No", YN, INDIA),
    ("Willing to travel: 25%", "Are you willing to travel up to 10% of the time?", "Yes", YN, INDIA),
    ("Open to shifts: Yes", "Are you open to working in shifts?", "Yes", YN, INDIA),
    ("Open to night shifts: No", "Are you willing to work night shifts?", "No", YN, INDIA),
]
_PERMIT = "Authorized to work in Germany: Yes\nAuthorized to work in India: Yes\nAuthorized to work in Switzerland: No\nNeeds visa sponsorship in Germany: Yes\nNeeds visa sponsorship in India: No\nNeeds visa sponsorship in Switzerland: Yes"
PERMISSION = [
    ("Country: India\nAuthorized to work in India: Yes", "Are you authorized to work in India?", "Yes", YN, INDIA),
    ("Authorized to work in Germany: Yes", "Are you authorized to work in Germany?", "Yes", YN, GERMANY),
    ("Country: India\nAuthorized to work in India: Yes", "Are you authorized to work in Germany?", ASK, YN, GERMANY),
    (_PERMIT, "Will you require visa sponsorship to work in Germany?", "Yes", YN, GERMANY),
    (_PERMIT, "Will you require visa sponsorship to work in India?", "No", YN, INDIA),
    (_PERMIT, "Will you require visa sponsorship to work in Switzerland?", "Yes", YN, GERMANY),
    (_PERMIT, "Will you require visa sponsorship to work in Canada?", ASK, YN, GERMANY),
    (_PERMIT, "Will you now or in the future require visa sponsorship?", "Yes", YN, GERMANY),
    (_PERMIT, "Will you now or in the future require visa sponsorship?", "No", YN, INDIA),
    (_PERMIT, "Are you authorized to work in Switzerland?", "No", YN, GERMANY),
    (_PERMIT, "Can you work in Germany without visa sponsorship?", "No", YN, GERMANY),
    (_PERMIT, "Can you work in India without visa sponsorship?", "Yes", YN, INDIA),
    ("Needs visa sponsorship in the Netherlands: No", "Do you need visa sponsorship to work in the Netherlands?", "No", YN, {**GERMANY, "location": "Utrecht, Netherlands", "description": "The office is in Utrecht, Netherlands."}),
    ("Needs visa sponsorship in Germany: Yes\nNeeds visa sponsorship in Germany: No", "Do you need visa sponsorship to work in Germany?", ASK, YN, GERMANY),
]
MONEY = [
    ("Expected CTC: 8 LPA", "Expected CTC (in LPA)", N(8), (), INDIA),
    ("Expected CTC: 8 LPA", "Expected annual salary in INR", Pay(800000, "INR"), (), INDIA),
    ("Current CTC: 6 LPA", "Current CTC (in LPA)", N(6), (), INDIA),
    ("Current CTC: 0 LPA", "Current CTC (in LPA)", N(0), (), INDIA),
    ("Minimum CTC: 7 LPA", "Minimum acceptable CTC (in LPA)", N(7), (), INDIA),
    ("Current salary: EUR 52000 gross per year", "Current gross annual salary (EUR)", Pay(52000, "EUR"), (), GERMANY),
    ("Expected salary: EUR 60000 gross per year", "Expected gross annual salary (EUR)", Pay(60000, "EUR"), (), GERMANY),
    ("Expected salary: EUR 60,000 gross per year", "Expected gross annual salary (EUR)", Pay(60000, "EUR"), (), GERMANY),
    ("Expected salary: 60000 EUR gross per year", "Expected gross annual salary (EUR)", Pay(60000, "EUR"), (), GERMANY),
    ("Minimum salary: EUR 56000 gross per year", "Minimum gross annual salary you would accept (EUR)", Pay(56000, "EUR"), (), GERMANY),
    ("Expected salary: USD 185000 base per year", "Expected annual base salary (USD)", Pay(185000, "USD"), (), US),
    ("Expected salary: NGN 900000 gross per month", "Expected gross monthly salary (NGN)", Pay(900000, "NGN", "month"), (), NIGERIA),
    ("Expected salary: GBP 41000 gross per year", "Expected gross annual salary (GBP)", Pay(41000, "GBP"), (), {**GERMANY, "location": "Leeds, United Kingdom", "description": "The office is in Leeds, United Kingdom."}),
    ("Expected salary: EUR 60000 gross per year\nExpected salary in Switzerland: CHF 98000 gross per year", "Expected gross annual salary (CHF)", Pay(98000, "CHF"), (), {**GERMANY, "location": "Basel, Switzerland", "description": "The office is in Basel, Switzerland."}),
    ("Expected salary: EUR 60000 gross per year\nExpected salary when a form names no currency: EUR 60000 gross per year", "Expected salary", Pay(60000, "EUR", shown=True), (), GERMANY),
    # never a wrong currency, period or kind of pay
    ("Expected salary: EUR 60000 gross per year", "Expected annual salary (USD)", ASK, (), US),
    ("Expected salary: EUR 60000 gross per year", "Expected hourly rate (EUR)", ASK, (), GERMANY),
    ("Expected salary: EUR 60000 gross per year", "Expected net annual salary (EUR)", ASK, (), GERMANY),
    ("Current salary: EUR 52000 gross per year", "Expected gross annual salary (EUR)", ASK, (), GERMANY),
    ("Expected salary in Switzerland: CHF 98000 gross per year", "Expected gross annual salary (EUR)", ASK, (), GERMANY),
    ("Expected CTC: 8 LPA", "Expected annual salary (USD)", ASK, (), US),
    ("Reason for change: My project ends in May", "Reason for change", "My project ends in May", (), INDIA),
]
PERSONAL = [
    ("At least 18 years old: Yes", "Are you at least 18 years old?", "Yes", YN, INDIA),
    ("Valid passport: No", "Do you have a valid passport?", "No", YN, INDIA),
    ("Driving licence: Yes", "Do you have a driving licence?", "Yes", YN, INDIA),
    ("Driving licence: Yes", "Driving licence number", ASK, (), INDIA),
    ("Languages: German - B2, English - fluent", "Which languages do you speak?", Holds("German", "English"), (), GERMANY),
    ("Languages: German - B2, English - fluent", "What is your level of German?", "B2", ("A1", "A2", "B1", "B2", "C1", "C2"), GERMANY),
    ("Languages: German - B2, English - fluent", "Do you speak French?", ASK, YN, GERMANY),
]
_STAND = {
    "Relatives at the employer": "Do you have any relatives working at our company?", "Worked for the employer before": "Have you previously worked for our company?",
    "Holding other job offers": "Do you currently hold any other job offers?", "Other paid work or directorships": "Do you have any other paid work or directorships?",
    "Non-compete or similar agreement": "Are you bound by a non-compete agreement?", "Interviews on working days": "Are you available for an interview on working days?",
    "Office days in my preferred locations": "Are you able to work from our Pune office?", "Fixed-term contracts": "Would you accept a fixed-term contract?",
}
STANDING = [(f"Preferred locations: Pune\nCurrent city: Pune\n## Standing answers\n{label}: {said}", question, ASK if said == "ask me" else said, YN, INDIA)
            for label, question in _STAND.items() for said in ("Yes", "No", "ask me")
            if (label, said) not in (("Relatives at the employer", "Yes"), ("Worked for the employer before", "Yes"))]  # never true for every employer
STYLE = [  # the same line as a chat program likes to write it
    ("- Notice period: 30 days", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("* **Notice period:** 30 days", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("**Notice period**: 30 days", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("NOTICE PERIOD: 30 days.", "Notice period in days", N(30, unit="day"), (), INDIA),
    ("Notice period: 30 days\nNotice period: 60 days", "Notice period in days", ASK, (), INDIA),
    ("Notice period: N/A", "Notice period in days", ASK, (), INDIA),
    ("Willing to relocate: Yes\nWilling to relocate: No", "Are you willing to relocate?", ASK, YN, INDIA),
    ("Job 1 employer: Fjordlys Example\nJob 1 end: 2024-05", "Current company", ASK, (), INDIA),
    ("Job 1 title: Test Engineer\nJob 1 end: 2024-05", "Current job title", ASK, (), INDIA),
    ("Education 2 degree: BSc Botany\nEducation 2 year: 2015", "Year of graduation", ASK, (), INDIA),
    ("Note on my brother: he is a Test Engineer in Oslo", "Current job title", ASK, (), INDIA),
]


def cases(*tables):
    rows = [r for t in tables for r in t]
    names = [f"{re.sub(r'[^A-Za-z0-9%.]+', '-', r[0].split('## ')[-1])[:55].strip('-')}-{re.sub(r'[^A-Za-z0-9%.]+', '-', r[1])[:45].strip('-')}" for r in rows]
    return {"argnames": "text, question, want, options, job", "argvalues": rows, "ids": names}


def judge(desk, text, question, want, options, job):
    got = ask(desk, text, question, options, job)
    how = verdict(want, got)
    assert how != "wrong", f"WRONG: {text!r} made {got!r} out of {question!r}; true is {want!r}"
    assert how == "right", f"not read: {text!r} answers {question!r} with {want!r} ({desk.note!r})"


@pytest.mark.parametrize(**cases(IDENTITY, EDUCATION, PERSONAL))
def test_my_personal_lines_fill_the_form_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(TIMES, SKILLS))
def test_my_years_and_skills_fill_the_form_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(NOTICE, PLACE))
def test_my_availability_and_work_mode_fill_the_form_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(PERMISSION))
def test_my_work_permission_is_read_country_by_country_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(MONEY))
def test_my_pay_is_read_in_its_own_currency_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(STANDING))
def test_my_standing_answers_are_given_at_every_employer_without_ai(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


@pytest.mark.parametrize(**cases(STYLE))
def test_the_way_a_line_is_written_does_not_change_the_fact(desk, text, question, want, options, job):
    judge(desk, text, question, want, options, job)


def test_a_length_of_time_that_is_no_skill_does_not_become_one(desk):
    from career_apply_fields import facts
    from master_people import profile_of
    F = facts(profile_of("## Skill years\nPython: 2 years\n## Other facts\nProbation period: 6 months\nCareer break: 8 months\nJob 1 length: 3 years\nValidity of my permit: 2 years\n"))
    known = " ".join([*F["skill_years"], str(F["skills"])]).lower()
    assert "python" in known and not [w for w in ("probation", "break", "job 1", "permit", "validity") if w in known], known


def test_a_start_that_depends_on_a_visa_is_not_replaced_by_today_plus_my_notice(desk):
    from datetime import date, timedelta
    text = "Notice period: 14 days\nEarliest start date: 3 months after an offer\nNote on work permission: A new employer must transfer my visa first.\n"
    got = ask(desk, text, "What is your earliest start date?", (), US)
    soon = [(date.today() + timedelta(days=n)).isoformat() for n in range(80)]
    assert got is None or not any(d in got for d in soon) and "14" not in got, got


def test_no_job_now_is_not_answered_with_an_old_employer(desk):
    text = "No job now\nServing notice: No\nNotice period: 0 days\nJob 1 employer: Fjordlys Example\nJob 1 title: Test Engineer\nJob 1 end: 2025-03\n"
    assert ask(desk, text, "Are you currently employed?", YN) in ("No", None)
    assert ask(desk, text, "Who is your current employer?") != "Fjordlys Example"
    assert verdict(N(0, unit="day"), ask(desk, text, "Notice period in days")) == "right"


def test_my_own_permit_lines_survive_a_rewrite_under_the_heading_the_app_uses_itself(desk):
    import master_profile_qa as mpq
    mine = ["Authorized to work in Germany: Yes", "Needs visa sponsorship in Germany: Yes", "Note on my permit: it names one employer and it ends in 2029"]
    desk.sit("## About me\nI repair wind turbines in the north of Germany.\n## Work authorization by country\n" + "\n".join(mine), Rubbish(lambda item: None))
    new = _flat(mpq.generate_master_prompt(desk.profile, brief="I also like sailing.", resume_text="")["master_prompt"])
    assert not [x for x in mine if _flat(x) not in new], new


@pytest.mark.parametrize("who", PROMPTS)
def test_rewriting_my_master_prompt_never_loses_a_line_of_mine(desk, who):
    """The AI helps to rewrite the text and answers with rubbish: my own notes, permits, pay and stories are still there."""
    import master_profile_qa as mpq
    desk.sit(PROMPTS[who], Rubbish(lambda item: None))
    new = _flat(mpq.generate_master_prompt(desk.profile, resume_text="")["master_prompt"])
    kept = [line for name, body in sections(PROMPTS[who]) if name in ("Work permission", "Standing answers", "Compensation", "Work experience", "Projects", "Other facts", "Reusable stories")
            for line in body.splitlines() if line.strip() and "CTC" not in line]
    lost = [line for line in kept if _flat(line).rstrip(".") not in new]
    assert not lost, f"{len(lost)} of {len(kept)} lines lost, for example {lost[:5]}"
