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


# ---------------------------------------------------------------- a question for nothing
@pytest.mark.parametrize("question, options, right", [
    ("Do you have a driving licence?", ("Yes, I do", "No, I do not"), "Yes, I do"),
    ("Are you legally authorized to work in India?", ("Yes, I am", "No, I am not"), "Yes, I am"),
    ("Do you require visa sponsorship to work in India?", ("Yes, I do", "No, I do not"), "No, I do not"),
    ("Are you legally authorized to work in India?", ("I am authorized to work in India", "I am not authorized to work in India"), "I am authorized to work in India"),
    ("Do you have a driving licence?", ("Yes, for trucks", "No"), None),  # control: a condition is no plain Yes
])
def test_a_plain_yes_in_other_words_needs_no_question(question, options, right):
    F = {**facts({"applicant": {"name": "Mira Solace", "country": "India", "work_authorization": True, "requires_sponsorship": False,
                                "master_prompt": "Authorized to work in India: Yes\nNeeds visa sponsorship in India: No"},
                  "screening": {"driving_licence": True}}), "qa": {}, "qa_context": {}}
    box = {"kind": "radio", "type": "", "label": question, "required": True, "need": "yes", "options": [{"text": o, "value": o} for o in options]}
    action, value, _ = decide(box, F, INDIA)
    assert (options[value] if action in ("choose", "select") else None) == right


# ---------------------------------------------------------------- found by a second reviewer, each one checked here
YES_NO = ("Yes", "No")


def standing(question, F=None, job=None, **profile):
    person = {"applicant": {"name": "Mira Solace", "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}}, **profile}
    given = {**facts(person), "qa": {}, "qa_context": {}, **(F or {})}
    box = {"kind": "radio", "type": "", "label": question, "required": True, "need": "yes", "options": [{"text": o, "value": o} for o in YES_NO]}
    action, value, _ = decide(box, given, {**INDIA, "company": "Acme", **(job or {})})
    return YES_NO[value] if action in ("choose", "select") else None


@pytest.mark.parametrize("question, right", [
    ("Are you employed by Acme?", (None, "No")), ("Are you working for Acme?", (None, "No")), ("Are you an employee of Acme?", (None, "No")),
    ("Have you ever worked for Acme?", ("Yes",)),  # control
    ("Have you ever worked for Acme as a contractor or consultant?", (None,)), ("Have you ever worked for Acme as an intern or trainee?", (None,)),
])
def test_a_former_employee(question, right):
    assert standing(question, {"company": "NewCorp Example", "past_employers": ["Acme"]}) in right


@pytest.mark.parametrize("question", ["Have you ever worked for Acme or any of its subsidiaries as a contractor?", "Have you ever worked for Acme or any of its subsidiaries?"])
def test_the_subsidiaries_need_his_rule_and_unrelated_employers(question):
    """Changed on purpose: his rule "No when the company is not in my work history" covers the group. Without the rule, or with an
    employer whose name is related, he is still asked; "not at Acme" alone says nothing about its subsidiaries."""
    told = {"company": "OtherCo Example", "past_employers": ["Beta Example"], "employer_answers": {"Acme": {"previously_employed": False}}}
    assert standing(question, told, answer_rules={"worked_at_company_before": False}) == "No"
    assert standing(question, told) is None
    assert standing(question, {**told, "past_employers": ["Acme Foods Example"]}, answer_rules={"worked_at_company_before": False}) is None


@pytest.mark.parametrize("question", ["Did you have any other employment?", "Do you have any other activities?"])
def test_other_paid_work_is_paid_work_now(question):
    assert standing(question, answer_rules={"other_paid_work": False}) is None


def test_a_city_of_the_same_name_in_another_country_is_not_his():
    home = {"applicant": {"name": "Mira Solace", "location": {"city": "London", "country": "United Kingdom"}}}
    assert standing("Are you willing to work 3 days a week in our London office?", None, {"location": "London, Ontario"},
                    answer_rules={"office_days_in_my_cities": True}, **home) is None


@pytest.mark.parametrize("question", ["Are you physically able to work onsite?", "Are you physically able to work 3 days a week in our Pune office?"])
def test_a_question_about_his_body_is_not_answered_from_a_wish(question):
    assert standing(question, answer_rules={"office_days_in_my_cities": True}, screening={"work_mode": "onsite"}) is None


def by_ai(monkeypatch, question, answer, prompt, options=(), calls=None, **profile):
    """The whole way of an AI answer, with a model that says exactly this and quotes the whole text."""
    import llm
    import master_profile_qa as mpq

    def chat(_, c, **k):
        if calls is not None:
            calls.append((c, k))
        return {"answers": [{"id": "q0", "status": "answered", "mode": "synthesized" if question.startswith("Describe") else "direct", "answer": answer, "confidence": 0.97,
                             "source_quote": prompt, "missing_reason": None}]}
    monkeypatch.setattr(llm, "available", lambda *a: (True, ""))
    monkeypatch.setattr(llm, "chat_json", chat)
    q = {"id": "q0", "question": question, "kind": "radio" if options else "textarea" if question.startswith("Describe") else "text", "options": list(options)}
    r, = mpq.answer_questions([q], profile={**profile, "applicant": {"name": "Mira Solace", "master_prompt": prompt, **(profile.get("applicant") or {})}}, job=INDIA, master_prompt=prompt)
    return r["answer"] if r["status"] == "answered" else None


@pytest.mark.parametrize("question, answer, prompt, options, right", [
    ("Have you built pipelines and deployed services using Jenkins?", "Yes", "Built pipelines with GitLab CI.\nDeployed services using Jenkins.", YES_NO, None),
    ("Have you migrated databases and moved services to AWS?", "Yes", "Migrated databases to Azure.\nMoved services to AWS.", YES_NO, None),
    ("Have you built pipelines or deployed services using Jenkins?", "Yes", "Built pipelines with GitLab CI.", YES_NO, None),
    ("How many students did you teach?", "15", "I taught up to 15 students.", (), None),
    ("How many students did you teach?", "15", "I taught 10 to 15 students.", (), None),
    ("How many students did you teach?", "15", "I taught 15 students.", (), "15"),  # control
    ("Are you proficient in Windows or Linux servers?", "Yes", "Windows: 2 years", YES_NO, None),
    ("Describe your AWS experience.", "I built CI/CD pipelines and managed AWS clusters at NewCo.", "Built CI/CD pipelines at OldCo.\nManaged AWS clusters at NewCo.", (), "I managed AWS clusters at NewCo."),  # only the line that is true and about AWS
])
def test_an_ai_answer_that_is_only_half_proven_is_refused(monkeypatch, question, answer, prompt, options, right):
    assert by_ai(monkeypatch, question, answer, prompt, options) == right


@pytest.mark.parametrize("condition", ["night shifts", "in Berlin"])
def test_a_condition_in_brackets_is_part_of_the_question(monkeypatch, condition):
    said = by_ai(monkeypatch, f"Are you open to hybrid work (3 days in office, {condition})?", "Yes", "I like hiking.", YES_NO, screening={"work_mode": "hybrid"},
                 applicant={"willing_to_relocate": False, "location": {"city": "Pune", "country": "India"}})
    assert said is None


def test_a_model_on_his_own_computer_keeps_his_text_there(monkeypatch):
    """He chose a local model and no other provider: his Master Prompt and resume must not go to a cloud when it fails."""
    import llm
    calls = []
    by_ai(monkeypatch, "How many students did you teach?", "15", "I taught 15 students.", calls=calls, llm={"provider": "ollama", "model": "qwen3:8b"})
    assert calls and all(k.get("primary_only") or llm._fallback_cfg(c) is None for c, k in calls)


# ---------------------------------------------------------------- "Undo" for an answer given before taps were recorded
@pytest.mark.parametrize("practice", [False, True], ids=["confirmed_elsewhere", "practice_run_after_it"])
def test_undo_of_an_old_answer_keeps_the_record_of_the_application(practice):
    import json

    import core
    import review_inbox
    from test_undo_owner_answer import uncertain
    jid = uncertain()
    with core.db() as db:
        if practice:
            row = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=?", (jid,)).fetchone())
            row.pop("id")
            row.update(batch_id="practice", dry_run=1, state="requires_input", result=json.dumps({"status": "unresolved", "submission_attempted": False}))
            db.execute(f"INSERT INTO application_tasks({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        else:
            db.execute("UPDATE applications SET status='applied',at='2026-12-30T08:00:00+00:00'")  # the mail had confirmed it before he tapped
        before = [r[0] for r in db.execute("SELECT status FROM applications")]
    assert review_inbox.act("mark_applied", [jid])["done"] == [jid]
    with core.db() as db:
        db.execute("DELETE FROM kv WHERE key LIKE 'owner_tap:%'")  # as the version that is live now left it
    review_inbox.act("undo", [jid])
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT status FROM applications")] == before


def test_the_retry_text_does_not_promise_what_is_blocked():
    """First attempt failed before the form (one hour of rest), the second one ended uncertain: nothing is tried again by itself."""
    import core
    import selected_apply as sa
    from datetime import datetime, timedelta, timezone
    import json
    from test_undo_owner_answer import uncertain
    jid = uncertain()
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
        chosen = sa.route(job)
        until = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        db.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", (sa._retry_key(chosen["application_method"], chosen["target_url"], False), json.dumps({"status": "network_error", "until": until})))
        assert sa.retry_outlook(db, job, profile={"applicant": {"name": "Mira Solace"}})["automatic"] is False


# ---------------------------------------------------------------- pay
@pytest.mark.parametrize("line, label, right", [
    ("Expected salary: EUR 52000 per year", "Expected annual salary in thousands (EUR)", (None, "52")), ("Expected salary: EUR 52000 per year", "Expected annual salary (in k EUR)", (None, "52")),
    ("Expected salary: EUR 52000 per year", "Expected annual salary (EUR)", ("52000",)),  # control
    ("Expected salary: EUR 30000 part time per year", "Expected annual salary (EUR)", (None,)),
    ("Current salary in Germany: EUR 45000 per year\n## Verified profile facts\nExpected salary in Germany: EUR 55000 per year", "Expected annual salary (EUR)", ("55000",)),
    ("Expected salary in Germany: EUR 50000 per year\nExpected salary in Germany: EUR 60000 per year\n## Verified profile facts\nExpected salary in Germany: EUR 50000 per year",
     "Expected annual salary (EUR)", (None,)),
])
def test_the_pay_fits_the_box(line, label, right):
    action, value, _ = decide(number_box(label), {**own(line), "qa": {}, "qa_context": {}}, {**TOKYO, "location": "Berlin, Germany"})
    assert (value if action == "fill" else None) in right


@pytest.mark.parametrize("employer", ["the organization", "the organisation", "the firm", "our company"])
def test_a_reply_about_one_employer_is_not_given_to_the_next(employer):
    question = f"Have you ever been employed as a contractor for {employer}?"
    assert reuse(question, "Yes", question, YES_NO, "radio") is None


# ---------------------------------------------------------------- whose page is it (2), and a found page that is not used
def test_a_page_the_employers_board_proves_is_used(monkeypatch):
    """resolve() proved the exact job on the employer's own board. The application must go there, not back to the job board."""
    import autopilot
    import career_resolve
    import core
    import selected_apply as sa
    board, proven = "https://www.indeed.com/viewjob?jk=1a2b3c", "https://boards.greenhouse.io/tamarindfreight/jobs/4455667"
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score) VALUES('indeed',?,'Payroll Analyst','Tamarind Freight','Pune, India','scored',80)", (board,)).lastrowid
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(career_resolve, "resolve", lambda *a, **k: {"apply_url": proven, "how": "greenhouse board 'tamarindfreight' lists exactly this job", "domain": "", "proven": True})
    assert career_resolve.resolve_phase([jid])["found"] == 1
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    assert job["apply_url"] == proven and sa.route(job)["target_url"] == proven


@pytest.mark.parametrize("company, page", [("Leaders in AI", "https://leaders.com/"), ("Partners in HR", "https://partners.com/")])
def test_two_letters_of_a_trade_are_no_country(company, page):
    import career_resolve
    assert not career_resolve.owned_registrable_domain(page, company)


# ---------------------------------------------------------------- a receipt that belongs to another job
def test_a_receipt_taken_from_one_job_is_offered_for_the_right_one(monkeypatch):
    """The live version put this mail to the older job. The new one takes it back there, so it has to ask for the job it fits."""
    import json

    import apply_confirm
    import core
    import review_inbox
    import verify_mail
    from flow_world import ME, Imap, raw
    from test_flow_evidence import _uncertain
    monkeypatch.setattr(core, "read_secret", lambda n: "app pass word")
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application.")

    def asked(stored):
        older, newer = _uncertain("Data Engineer", ago=5 * 3600), _uncertain("Platform Engineer", ago=2 * 3600)
        if stored:
            key = apply_confirm._mail_key(verify_mail.fetch_since(ME, 0, imap_factory=lambda: Imap([mail]))[0])
            with core.db() as db:
                result = json.loads(db.execute("SELECT result FROM application_tasks WHERE job_id=?", (older,)).fetchone()[0])
                db.execute("UPDATE application_tasks SET result=? WHERE job_id=?",
                           (json.dumps({**result, "maybe_receipt": {"key": key, "subject": "x", "from": "y", "at": "2026-01-01T00:00:00+00:00"}}), older))
        apply_confirm.reconcile(ME, imap_factory=lambda: Imap([mail]))
        found = [i["job_id"] for i in review_inbox.items() if i.get("maybe_receipt")]
        with core.db() as db:
            db.execute("DELETE FROM application_tasks")
            db.execute("DELETE FROM jobs")
            db.execute("DELETE FROM alerts")
        return [("older", "newer")[x == newer] for x in found]
    assert asked(stored=False) == ["newer"]  # control
    assert asked(stored=True) == ["newer"]


# ---------------------------------------------------------------- addresses and pages that only look like his
@pytest.mark.parametrize("fact, entry", [("Oak Street", "10420 Oak St, Pune, Maharashtra, India"), ("Main Road", "123456 Main Rd, Pune, India")])
def test_a_house_number_he_never_gave_is_not_added(fact, entry):
    assert cb._own_entry(fact, [entry], {k: v for k, v in HOME.items() if k != "postal_code"}, True) is None


OTHER_FORM = """<h1>{heading}</h1><form id=f onsubmit="event.preventDefault();fetch('/send',{{method:'POST',body:new URLSearchParams(new FormData(this)).toString()}})
 .then(()=>{{document.body.innerHTML='<h2>Your application has been submitted.</h2>'}})"><label for=nm>Full name *</label><input id=nm name=name required>
 <label for=em>Email *</label><input id=em type=email name=email required><label for=cv>Resume *</label><input id=cv type=file name=resume required>
 <button type=submit>Submit application</button></form>"""


@pytest.mark.parametrize("own, other", [("https://careers.acme.com/jobs/4711", "https://careers.acme.com/jobs/47119/apply"),
                                        ("https://careers.acme.com/org/1042/jobs/55555", "https://careers.acme.com/org/1042/jobs/99999/apply"),
                                        ("https://careers.acme.com/jobs/4711", "https://careers.acme.com/jobs/98765/apply")], ids=["longer_number", "same_department", "control"])
@pytest.mark.parametrize("heading", ["Office Manager", "Apply now"])
def test_the_apply_link_below_another_jobs_name_is_not_used(world, F, own, other, heading):  # noqa: F811
    from reach_world import html
    page = html(f"<h1>DevOps Engineer</h1><p>Acme, Pune, India. You run our build servers.</p><h2>More jobs</h2><p>Office Manager</p><a href='{other}'>Apply now</a>")
    r = world({own: page, other: html(OTHER_FORM.format(heading=heading), title="Acme careers"), "https://careers.acme.com/send": "{}"}, url=own, facts=F)
    assert not r["sends"], (other, r["status"], r["reason"])


@pytest.mark.parametrize("website", ["https://www.acme.com", ["https://www.acme.com"]], ids=["text", "list"])
def test_a_job_site_is_recognised_by_the_employers_website_it_names(website):
    """schema.org allows one address or a list of them. An Apply button of a job site is no application to the employer."""
    import json
    from types import SimpleNamespace
    data = '<script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "title": "DevOps Engineer", "hiringOrganization": {"@type": "Organization", "name": "Acme", "sameAs": website}}) + "</script>"
    page = SimpleNamespace(url="https://www.workbridge-example.com/job/4711", content=lambda: data)
    assert cb._on_job_site(page, {"company": "Acme", "title": "DevOps Engineer"}) is True


# ---------------------------------------------------------------- what proves that he is signed in
def served(browser, pages):
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=pages.get(r.request.url.split("?")[0], "<p>none</p>")))
    return ctx, ctx.new_page()


SIGN_IN = """<h1>Sign in</h1><form action="/after" method="get"><label for=e>Email</label><input id=e type=email name=e>
<label for=p>Password</label><input id=p type=password><button type=submit>Sign in</button></form>"""


@pytest.mark.parametrize("after, proven", [
    ("<h1>Check your email</h1><p>Enter the 6-digit code we sent to your email.</p><label for=c>Code</label><input id=c name=code autocomplete=one-time-code><button>Verify</button>", False),
    ("<h1>Access denied</h1><p>You do not have permission to view this page.</p>", False),
    ("<h1>Something went wrong</h1><p>Please try again later.</p>", False),
    ("<header><button>Sign out</button></header><h1>My applications</h1>", True),  # control
], ids=["code", "denied", "error", "signed_in"])
def test_a_password_is_proven_only_by_a_signed_in_page(browser, monkeypatch, after, proven):
    import uuid

    import account_step
    host = f"careers.acme{uuid.uuid4().hex[:8]}.com"  # each case its own site
    ctx, page = served(browser, {f"https://{host}/login": SIGN_IN, f"https://{host}/after": after})
    pw = site_accounts.create(host, "mira@example.org", pending=True)
    said = []
    monkeypatch.setattr(site_accounts, "prove_password", lambda *a: said.append(a[0]))
    try:
        page.goto(f"https://{host}/login")
        account_step._sign_in(page, {"email": "mira@example.org", "password": pw, "password_unproven": True}, host=host)
        assert bool(said) is proven, page.url
    finally:
        ctx.close()


@pytest.mark.parametrize("body, signed_in", [
    ("<div style='display:none'><a href='/out'>Sign out</a></div><h1>Welcome</h1><label for=e>Email</label><input id=e type=email><button>Continue with email</button>", False),
    ("<button aria-expanded=false>Mira</button><div style='display:none'><a href='/out'>Sign out</a></div><h1>My applications</h1>", True),  # control
], ids=["email_wall", "folded_menu"])
def test_a_hidden_sign_out_on_an_email_page_is_no_sign_in(browser, body, signed_in):
    import account_step
    ctx, page = served(browser, {"https://careers.acme.com/start": body})
    try:
        page.goto("https://careers.acme.com/start")
        assert account_step.signed_in_page(page) is signed_in
    finally:
        ctx.close()


# ---------------------------------------------------------------- "Nothing was sent" is only said when it is known
@pytest.mark.parametrize("next_page", ["<button>Apply now</button>", "<p>Please sign in to go on.</p><button>Sign in</button>"], ids=["apply_again", "sign_in"])
def test_an_accepted_request_to_apply_is_never_called_nothing(world, F, next_page, monkeypatch):  # noqa: F811
    """The site knows the visitor. The press sends POST /api/apply, the site accepts it, and the link opens another page."""
    from reach_world import JOB, html
    monkeypatch.setattr(site_accounts, "signed_in", lambda url: "acme.com" in str(url))  # he signed in there before
    page = posting("<p><a href='https://careers.acme.com/jobs/4711/next' onclick=\"fetch('/api/apply',{method:'POST',body:'job=4711',keepalive:true})\">Apply now</a></p>")
    r = world({JOB: page, "https://careers.acme.com/jobs/4711/next": html(f"<h1>DevOps Engineer</h1>{next_page}"), "https://careers.acme.com/api/apply": "{}"},
              facts=F, job={"_known_sites": {"acme.com"}})
    assert [x for x in r["log"] if x[0] == "POST" and x[1].endswith("/api/apply")], r["log"]
    assert r["submission_attempted"] is not False, (r["status"], r["reason"], r.get("apply_press"))


def test_an_account_the_app_may_have_made_itself_is_tried_before_the_password_is_dropped(browser):
    """The first run pressed Sign up and was cut off. The site now says that the account exists: it can be the app's own."""
    import uuid

    import account_step
    host = f"careers.acme{uuid.uuid4().hex[:8]}.com"
    form_page = """<h1>Create account</h1><form onsubmit="event.preventDefault();document.getElementById('m').textContent='An account with this email already exists.'">
<label for=e>Email</label><input id=e type=email><label for=p>Password</label><input id=p type=password autocomplete=new-password>
<label for=q>Confirm password</label><input id=q type=password autocomplete=new-password><p id=m></p><button type=submit>Create account</button></form>"""
    ctx, page = served(browser, {f"https://{host}/register": form_page})
    pw = site_accounts.reserve(host, "mira@example.org")
    site_accounts.mark_sent(host, pw)
    try:
        page.goto(f"https://{host}/register")
        account_step.run(page, {"email": "mira@example.org", "name": "Mira Solace"}, host, False, log=lambda *a: None)
        assert "already exists" in page.inner_text("body")
        claim = site_accounts.open_claim(host) or site_accounts.get(host) or {}
        assert claim.get("password") == pw and not claim.get("password_rejected"), {k: v for k, v in claim.items() if k != "password"}
    finally:
        ctx.close()


@pytest.mark.parametrize("question, first, second, reply", [("What is your expected salary?", "Annual gross in INR", "Monthly net in EUR", "1800000"), ("Earliest start date", "DD/MM/YYYY", "MM/DD/YYYY", "05/02/2027")])
def test_a_reply_typed_for_one_box_is_not_put_into_a_box_that_asks_for_something_else(question, first, second, reply):
    import career_apply_decide as cad
    boxes = [{"kind": "text", "type": "", "label": question, "required": True, "need": "yes", "options": [], "section": s, "hint": h} for s, h in (("Role details", first), ("Local package", second))]
    F = {**own(""), "qa": {}, "qa_context": {}, "_only_here": {cad._once_key(boxes[0]): reply, cad._anywhere_key(boxes[0]): reply}}  # as _ask_missing keeps it
    assert decide(boxes[0], F, INDIA)[:2] == ("fill", reply)  # control
    assert decide(boxes[1], F, INDIA)[0] != "fill"


@pytest.mark.parametrize("hint", ["In thousands", "Monthly, net"])
def test_the_hint_below_a_pay_box_counts(hint):
    F = {**own("Expected salary: EUR 52000 per year"), "qa": {}, "qa_context": {}}
    assert decide({**number_box("Expected annual salary (EUR)" if "thousand" in hint else "Expected salary (EUR)"), "hint": hint}, F, {**TOKYO, "location": "Berlin, Germany"})[:2] != ("fill", "52000")


def test_an_office_answer_for_one_city_is_not_used_for_another():
    import form_qa
    question = "Are you willing to work from our office 3 days a week?"
    form_qa.remember(question, "Yes", "Acme", "Pune, India")
    F = {**own(""), "qa": form_qa.answers("Acme", location="Bangalore, India"), "qa_context": {}}
    box = {"kind": "radio", "type": "", "label": question, "required": True, "need": "yes", "options": [{"text": o, "value": o} for o in YES_NO]}
    assert decide(box, F, {**INDIA, "company": "Acme", "location": "Bangalore, India"})[0] == "unresolved"


def test_a_used_up_mail_link_is_no_sign_in(browser, monkeypatch):
    import account_step
    host = "careers.acme-link.com"
    wall = """<h1>Sign in with your email</h1><form onsubmit="event.preventDefault();document.body.innerHTML='<h1>Check your email</h1><p>We sent a verification link to your email. Please verify your email address.</p>'">
<label for=e>Email</label><input id=e type=email><button type=submit>Continue</button></form>"""
    ctx, page = served(browser, {f"https://{host}/login": wall, f"https://{host}/used": "<h1>This link was already used</h1><p>Please ask for a new one.</p>"})
    monkeypatch.setattr(account_step, "_verify", lambda p, *a, **k: p.goto(f"https://{host}/used") and "ok")  # the mailed link is opened
    seen = []
    token = account_step._proof.set(seen)
    try:
        page.goto(f"https://{host}/login")
        said = account_step._email_only_step(page, {"email": "mira@example.org"}, host, 0, {"email": "mira@example.org"}, None, None, lambda *a: None)
        assert page.url.endswith("/used"), said
        assert not seen, said
    finally:
        account_step._proof.reset(token)
        ctx.close()
