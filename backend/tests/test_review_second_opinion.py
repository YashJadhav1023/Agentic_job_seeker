"""Faults found by the second review of the joined work. Invented people, employers and pages only.
Each test states what should happen; it is red as long as the fault is there."""
import re

import pytest

import career_apply_browser as cb
import site_accounts
from career_apply_decide import decide
from career_apply_fields import facts
from test_address_box_entries import facts as with_saved, form, run
from reach_world import JOB, F, browser, isolated_form_environment, posting, world  # noqa: F401

TOKYO = {"company": "Tamarind Freight Example", "title": "Planner", "location": "Tokyo, Japan", "url": "https://jobs.example.com/tamarind/7"}


def number_box(label):
    return {"kind": "text", "type": "number", "label": label, "required": True, "need": "yes", "options": []}


@pytest.mark.parametrize("line, label, place, amount", [
    ("JPY 8512345 gross per year", "Expected annual salary (JPY)", "Tokyo, Japan", "8512345"),
    ("JPY 8500000 gross per year", "Expected annual salary (JPY)", "Tokyo, Japan", "8500000"),
    ("IDR 25000000 per month", "Expected monthly salary (IDR)", "Jakarta, Indonesia", "25000000"),
    ("KES 240000 gross per month", "Expected gross monthly salary (KES)", "Nairobi, Kenya", "240000"),  # control: right today
])
def test_a_large_amount_is_written_in_full(line, label, place, amount):
    F = {**facts({"applicant": {"name": "Mira Solace", "country": "Kenya", "master_prompt": f"Expected salary: {line}"}}), "qa": {}, "qa_context": {}}
    assert decide(number_box(label), F, {**TOKYO, "location": place})[:2] == ("fill", amount)


HOME = {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411001"}


@pytest.mark.parametrize("fact, entries, place", [
    ("C# Developer", ["C++ Developer", "Java Developer"], False), ("C++ Developer", ["C Developer", "Java Developer"], False),
    ("3.5 years", ["3-5 years", "1-3 years"], False), ("21/4 Fern Road", ["4/21 Fern Road, Pune", "9 Fern Road, Pune"], True),
    ("Flat 3, 14 Fern Road", ["Flat 14, 3 Fern Road, Pune"], True),
])
def test_another_entry_is_not_his_fact(fact, entries, place):
    found = cb._own_entry(fact, entries, HOME, place)
    assert found is None, entries[found]


@pytest.mark.parametrize("text, symbols_wanted", [
    ("Password must be 8-20 characters, no spaces, with at least one special character", True),
    ("Your password must not contain your name and needs one special character", True),
    ("Password: at least one number, one special character. No special characters at the start.", None),  # contradictory: nothing is claimed
    ("Password: no special characters", False),
])
def test_a_password_keeps_its_symbol_when_the_site_wants_one(text, symbols_wanted):
    pw = site_accounts._password(False, site_accounts.password_rules(text))
    if symbols_wanted is not None:
        assert bool(re.search(r"[^A-Za-z0-9]", pw)) is symbols_wanted


@pytest.mark.parametrize("text, forbidden", [("Password: these characters are not allowed: & % #", "&%#"),
                                             ("The password may not include the characters: & # %", "&#%")])
def test_a_password_holds_no_character_that_the_site_forbids(text, forbidden):
    pws = [site_accounts._password(False, site_accounts.password_rules(text)) for _ in range(20)]
    assert not any(c in forbidden for pw in pws for c in pw), pws[0].translate({ord(c): "x" for c in "abcdefghijklmnopqrstuvwxyz"})


# ---------------------------------------------------------------- in the browser
def test_the_other_language_in_the_name_is_not_chosen(world, F):  # noqa: F811
    """The list of the site knows no "C# Developer". Sending "C++ Developer" is a false statement about him."""
    r = run(world, form(["C++ Developer", "Java Developer"], label="Current job title"), with_saved(F, "C# Developer", label="Current job title"))
    assert not any("%2B%2B" in s[2] or "C++" in s[2] for s in r["sends"]), r["sends"]


def test_the_swapped_house_number_is_not_chosen(world, F):  # noqa: F811
    r = run(world, form(["4/21 Rose Ln, Pune, India"]), with_saved(F, "21/4 Rose Lane"))
    assert not r["sends"], r["sends"]


def test_a_number_box_gets_the_whole_amount(world, F):  # noqa: F811
    page = posting("""<form id=f onsubmit="event.preventDefault();fetch('/send',{method:'POST',body:new URLSearchParams(new FormData(f)).toString()}).then(()=>{document.body.innerHTML='<h2>Your application has been submitted.</h2>'})">
<label for=nm>Full name *</label><input id=nm name=name required><label for=em>Email *</label><input id=em type=email name=email required>
<label for=pay>Expected annual salary (JPY) *</label><input id=pay type=number name=pay required>
<label for=cv>Resume *</label><input id=cv type=file name=resume required><button type=submit>Submit application</button></form>""")
    pay = {"amount": 8512345, "currency": "JPY", "period": "year", "basis": "gross", "text": "JPY 8512345 gross per year"}
    r = run(world, page, dict(F, pay={"expected": pay}))
    assert r["sends"] and "pay=8512345" in r["sends"][0][2], (r["status"], r["reason"], r["sends"])


# ---------------------------------------------------------------- saved replies: signs and conditions (both also in the live version)
INDIA = {**TOKYO, "location": "Pune, India"}


def reuse(saved_question, reply, question, options, kind="select"):
    import form_qa
    form_qa.remember(saved_question, reply, "Quarry Data Example", "Pune, India")
    F = {**facts({"applicant": {"name": "Mira Solace", "country": "India", "current_city": "Pune"}}),
         "qa": form_qa.answers(INDIA["company"], location=INDIA["location"]), "qa_context": {}}
    box = {"kind": kind, "type": "", "label": question, "required": True, "need": "yes", "options": [{"text": o, "value": o} for o in options]}
    action, value, _ = decide(box, F, INDIA)
    return options[value] if action in ("choose", "select") else None


LANGUAGE, YEARS, GRADE = "Which programming language do you use most?", "How long have you lived in Pune?", "What was your final school grade?"


@pytest.mark.parametrize("reply, question, options, right", [
    ("C#", LANGUAGE, ("C", "C++", "Java"), None), ("C", LANGUAGE, ("C#", "C++", "Java"), None),
    ("< 5 years", YEARS, ("> 5 years", "I do not live there"), None), ("A-", GRADE, ("A", "B", "C"), None),
    ("C#", LANGUAGE, ("C", "C#", "Java"), "C#"), ("C++", LANGUAGE, ("C", "C++", "Java"), "C++"),  # controls
    ("< 5 years", YEARS, ("< 5 years", "> 5 years"), "< 5 years"),
])
def test_a_sign_is_part_of_the_reply(reply, question, options, right):
    assert reuse(question, reply, question, options) == right


@pytest.mark.parametrize("asked, now", [("Do you program in C#?", "Do you program in C?"), ("Do you program in C?", "Do you program in C#?"),
                                        ("Do you enjoy C# more than Java?", "Do you enjoy C more than Java?")])
def test_a_reply_about_one_language_is_not_used_for_another(asked, now):
    assert reuse(asked, "Yes", now, ("Yes", "No"), "radio") is None


@pytest.mark.parametrize("question, reply, options, right", [
    ("Can you attend the assessment day?", "Yes", ("Yes, but only online", "No"), None),
    ("Did you finish the course?", "No", ("No, I failed the exam", "Yes"), None),
    ("Can you attend the assessment day?", "Yes", ("Yes, I can attend", "No"), "Yes, I can attend"),  # control
])
def test_a_plain_yes_or_no_takes_no_condition_or_reason_with_it(question, reply, options, right):
    assert reuse(question, reply, question, options, "radio") == right


def test_a_list_without_his_language_is_not_answered_in_the_browser(world, F):  # noqa: F811
    page = posting("""<form id=f onsubmit="event.preventDefault();fetch('/send',{method:'POST',body:new URLSearchParams(new FormData(f)).toString()}).then(()=>{document.body.innerHTML='<h2>Your application has been submitted.</h2>'})">
<label for=nm>Full name *</label><input id=nm name=name required><label for=em>Email *</label><input id=em type=email name=email required>
<label for=la>Which programming language do you use most? *</label><select id=la name=language required><option value="">Select</option><option>C</option><option>C++</option><option>Java</option></select>
<label for=cv>Resume *</label><input id=cv type=file name=resume required><button type=submit>Submit application</button></form>""")
    r = run(world, page, with_saved(F, "C#", label=LANGUAGE))
    assert not r["sends"], r["sends"]


# ---------------------------------------------------------------- the Master Prompt: whose fact is it
def own(prompt, **applicant):
    return facts({"applicant": {"name": "Mira Solace", "master_prompt": prompt, **applicant}})


OTHER = "Email: ref1@example.org\nPhone: +91 90000 00001\nCurrent company: Quarry Data Example\nCurrent role: Head of Data\n"


@pytest.mark.parametrize("heading", ["## Reference 1", "## Emergency contact", "## Spouse"])
@pytest.mark.parametrize("label, kind", [("Email", "email"), ("Phone number", "tel"), ("Current company", "text"), ("Current job title", "text")])
def test_the_lines_of_another_person_are_not_his(heading, label, kind):
    F = {**own(f"{heading}\n{OTHER}"), "qa": {}, "qa_context": {}}
    action, value, _ = decide({"kind": "text", "type": kind, "label": label, "required": True, "need": "yes", "options": []}, F, INDIA)
    assert action != "fill", value


def test_a_reference_does_not_make_his_own_facts_unclear():
    F = own(f"## Current work\nCurrent company: Harbour Labs Example\nCurrent role: Planner\n\n## Reference 1\n{OTHER}")
    assert (F["company"], F["title"]) == ("Harbour Labs Example", "Planner")


def test_a_guided_answer_leaves_the_lines_of_other_people_alone():
    import guided_questions
    prompt = "## Reference 1\nEmail: ref1@example.org\n\n## Reference 2\nEmail: ref2@example.org"
    shown = guided_questions.preview({"applicant": {"name": "Mira Solace", "master_prompt": prompt}}, {"email": "mira@example.org"})["master_prompt"]
    assert all(x in shown for x in ("ref1@example.org", "ref2@example.org", "mira@example.org")), shown


# ---------------------------------------------------------------- whose page is it
class Page:
    status_code, headers = 200, {}

    def __init__(self, website):
        import json
        self.text = '<script type="application/ld+json">' + json.dumps({
            "@type": "JobPosting", "title": "Payroll Analyst", "jobLocation": {"address": {"addressLocality": "Pune", "addressCountry": "IN"}},
            "hiringOrganization": {"@type": "Organization", "name": "Tamarind Freight", "sameAs": website}}) + "</script>"


@pytest.mark.parametrize("website", ["https://www.workbridge-example.com/company/tamarind-freight",  # the job site's own page about the company
                                     "https://tamarindfreight-example.com"])  # control: refused today
def test_an_unknown_job_site_is_not_taken_for_the_employer(website):
    import career_resolve
    job = {"company": "Tamarind Freight", "title": "Payroll Analyst", "location": "Pune, India"}
    link = "https://www.workbridge-example.com/job/payroll-analyst-7781"
    assert career_resolve.verify_explicit_route(job, link, http=lambda *a, **k: Page(website)) == ""
