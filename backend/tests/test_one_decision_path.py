"""One decision path for career forms, ATS adapters, Naukri's drawer and the bots: the owner's exact saved answer, a fact of
the profile, an answer a line of the profile proves, else one question to the owner. What a form already shows is checked."""
import io
import re
import sys
import tokenize
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import form_qa
import naukri_questions as nq

ROOT = Path(__file__).resolve().parents[1]
BOTS = ROOT / "tools" / "multi-platform-job-apply-bot"
YN = ("Yes", "No")
ME = {"name": "Asha Rao", "first": "Asha", "last": "Rao", "city": "Pune", "state": "Maharashtra", "country": "India", "nationality": "Indian",
      "postal_code": "411001", "phone": "+919800000000", "company": "Sample Systems", "past_employers": ["Example Labs"], "title": "DevOps Engineer",
      "notice_days": 30, "years": 5, "current_ctc": 1200000, "expected_ctc": 1800000, "min_ctc": 650000, "work_auth": "Yes",
      "sponsorship": "No", "relocate": "Yes", "shift_ok": True, "willing_to_travel_percent": 25, "skill_years": {"docker": 3}, "skills": "Docker, Python"}
PUNE = {"company": "Acme", "location": "Pune, India", "url": "https://example.test/jobs/1"}


def field(label, options=(), kind="", **more):
    return {"label": label, "kind": kind or ("select" if options else "text"), "required": True, "options": [{"text": o, "value": o} for o in options], **more}


def answered(label, options=(), facts=None, job=None, ask=None, **more):
    d = field(label, options, **more)
    act, value, _ = cad.decide(d, dict(ME if facts is None else facts), PUNE if job is None else job, ask)
    return d["options"][value]["text"] if act in ("select", "choose") else value if act == "fill" else None


# ---------------------------------------------------------------- the order
def test_the_owners_exact_answer_comes_before_a_fact_and_a_fact_before_any_model():
    never = lambda *a: pytest.fail("a known answer must not reach a model")  # noqa: E731
    saved = dict(ME, qa={form_qa.answer_key("What is your notice period?"): "45 days"})
    assert answered("What is your notice period?", facts=saved, ask=never) == "45 days"
    assert answered("What is your notice period?", ask=never) == "30 days"
    assert answered("What is your biggest strength at work?", ask=lambda *a: "Calm releases.") == "Calm releases."
    assert answered("What is your biggest strength at work?", ask=lambda *a: None) is None


def test_what_the_profile_keeps_up_to_date_is_not_replaced_by_an_old_copy():
    old = dict(ME, qa={form_qa.answer_key("Postal code"): "999999", form_qa.answer_key("Years of experience with Docker"): "1"})
    assert answered("Postal code", facts=old) == "411001" and answered("Eircode", facts=old) == "411001"
    assert answered("Years of experience with Docker", facts=old) == "3"


# ---------------------------------------------------------------- a value that is already there
@pytest.mark.parametrize("d, action, value", [
    (field("Current city", value="Pune"), "skip", None),
    (field("Current city", value="Mumbai"), "fill", "Pune"),
    (field("Phone number", value="+91 98000 00000"), "skip", None),
    (field("What is your notice period?", ("15 days", "30 days", "60 days"), value="60 days"), "select", 1),
    (field("Are you willing to relocate?", YN, kind="radio", value="No"), "choose", 0),
    (field("Employee badge colour", value="Blue"), "unresolved", None),
    (field("Employee badge colour", value="Blue", required=False), "fill", ""),
    (field("Employee badge colour", value="Blue", origin="owner"), "skip", None),
    (field("I would like a parking space", kind="checkbox", checked=True, required=False), "uncheck", None),
])
def test_a_prefilled_value_is_compared_never_trusted(d, action, value):
    assert cad.decide(d, dict(ME), PUNE)[:2] == (action, value)


def test_an_unknown_value_is_asked_once_and_shown_to_the_owner():
    asked = []
    d, F = field("Employee badge colour", value="Blue"), dict(ME, qa={})
    assert cad._ask_missing([d], F, PUNE, lambda q, o: asked.append(q) or "Green", {"left": 3}) == 1
    assert len(asked) == 1 and asked[0].startswith("Employee badge colour") and "Blue" in asked[0]
    assert cad.decide(d, F, PUNE)[:2] == ("fill", "Green")


# ---------------------------------------------------------------- places
@pytest.mark.parametrize("location, permission", [
    ("Pune, India", "Yes"), ("Pune, IN", "Yes"), ("Bangalore", "Yes"), ("Gary, IN", None), ("Dublin, CA", None), ("Remote", None), ("", None),
    ("London", "No"), ("Albuquerque, New Mexico", "No"), ("Austin, TX, United States", "No"),
])
def test_the_right_to_work_needs_a_certain_country(location, permission):
    rules = dict(ME, answer_rules={"sponsorship_needed_outside_authorized_countries": True})
    job = dict(PUNE, location=location)
    assert answered("Are you legally authorized to work in the country where this job is located?", YN, rules, job) == permission
    assert answered("Will you require sponsorship?", YN, rules, job) == {"Yes": "No", "No": "Yes", None: None}[permission]
    if permission == "No":  # without the owner's rule nobody says No for him
        assert answered("Will you require sponsorship?", YN, None, job) is None


def test_pay_needs_a_known_country_and_is_never_rounded_up():
    assert answered("Current CTC") == "1200000" and answered("Current CTC in lakhs") == "12"
    for job in ({}, {"location": "Gary, IN"}, {"location": "Austin, TX, United States"}):
        assert answered("Current CTC", job=dict(job, company="Acme")) is None
    assert answered("Lowest monthly pay") == "54166"


# ---------------------------------------------------------------- the same question in other words
@pytest.mark.parametrize("label, options, expected", [
    ("What percentage are you willing to travel?", (), "25"),
    ("Are you comfortable to shift your base to Bengaluru?", YN, "Yes"),
    ("Are you willing to relocate or shift to Nagpur?", YN, "Yes"),
    ("Can you work in UK shift timings?", YN, "Yes"),
    ("Can you work in US shift timings?", YN, None),  # that is a night shift in India, which the profile does not name
    ("Based out of Bangalore", (), "No"),
    ("City City", (), "Pune"),  # the copy for screen readers is no second question
    ("Have you worked for Gamma Corp in the past?", YN, "No"),
    ("Have you worked for the Big Four?", YN, None),
    ("Have you worked at Acme in the past in a Full-time, Part-time, contractor or Intern capacity?", YN, "No"),
    ("Have you worked at Acme in the past as an intern?", YN, None),
    ("Notice period in your current contract", (), "30 days"),
    ("Start date", (), None),
    ("How did you hear about us?", ("Corporate Website", "Employee Referral", "Job Board"), None),
])
def test_other_wordings_of_known_facts(label, options, expected):
    assert answered(label, options) == expected


def test_a_job_board_is_the_job_board_choice_unless_a_social_network_is_offered_too():
    F = dict(ME, how_did_you_hear="LinkedIn")
    assert answered("How did you hear about us?", ("Corporate Website", "Employee Referral", "Job Board"), F) == "Job Board"
    assert answered("How did you hear about us?", ("Social Media", "Job Board"), F) is None
    assert answered("How did you hear about us?", ("LinkedIn", "Job Board"), F) == "LinkedIn"


def test_a_choice_needs_exactly_one_option_that_says_it():
    options = [{"text": "Bachelor's degree in Arts"}, {"text": "Bachelor's degree in Science"}]
    assert cad.match_option(options, "Bachelor's degree") is None
    assert cad.match_option([{"text": "Yes, I do"}, {"text": "No, I do not"}], "Yes") == 0
    assert cad.match_option([{"text": "Tak / Yes"}, {"text": "Nie / No"}], "No") == 1  # a form in two languages
    assert cad.match_option([{"text": "Nie / No"}, {"text": "No / Nein"}], "No") is None


# ---------------------------------------------------------------- facts() carries the owner's decisions
def test_facts_carry_the_owners_rules_and_wishes():
    F = caf.facts({"applicant": {"name": "Asha Rao"}, "answer_rules": {"notice_takes_next_longer_option": True}, "screening": {"follow_company": "no", "driving_licence": "Yes"}})
    assert F["answer_rules"]["notice_takes_next_longer_option"] is True and F["follow_company"] is False and F["driving_licence"] == "Yes"
    assert caf.facts({})["replace_old_resume"] is None
    assert F["cover_note"].startswith("Hello, I am Asha Rao")


# ---------------------------------------------------------------- the same decision at every entry point
@pytest.fixture
def bots(monkeypatch):
    monkeypatch.syspath_prepend(str(BOTS))
    import hub_answers
    hub_answers._FORMS.clear()
    monkeypatch.setattr(hub_answers, "_form", lambda company, location, title: (dict(ME), {"company": company, "location": location, "title": title}, None))
    yield hub_answers
    hub_answers._FORMS.clear()


@pytest.mark.parametrize("label, options", [
    ("What is your notice period?", ()), ("Current CTC in lakhs", ()), ("Are you willing to relocate?", YN), ("Do you have 5+ years of COBOL?", YN),
    ("What does your current company do?", ()), ("Father's name", ()), ("Are you legally authorized to work in India?", YN), ("Years of experience with Docker", ()),
    ("Do you have any relatives at Acme?", YN), ("When did your notice period start?", ()),
])
def test_forms_drawer_and_bots_give_the_same_answer(bots, label, options):
    form = answered(label, options)
    got = nq._decide(nq._descriptor({"kind": "radio" if options else "text", "question": label, "options": list(options)}), dict(ME), PUNE, None)
    drawer = None if got is None else options[got[1]] if got[0] == "choose" else got[1]
    bot = bots.answer({"label": label, "kind": "radio" if options else "text", "options": list(options)}, "Acme", "Pune, India", "Engineer")
    assert (form or "") == (drawer or "") == bot


def test_the_bots_compare_what_the_form_shows(bots):
    ask = {"label": "Are you willing to relocate?", "kind": "radio", "options": list(YN)}
    assert bots.answer(dict(ask, value="Yes"), "Acme", "Pune, India") == "Yes"
    assert bots.answer(dict(ask, value="No"), "Acme", "Pune, India") == "Yes"
    assert bots.answer({"label": "Employee badge colour", "kind": "text", "value": "Blue"}, "Acme", "Pune, India") == ""
    assert bots.question({"label": "Are you willing to relocate? Are you willing to relocate?"}) == "Are you willing to relocate?"


def test_the_bots_own_config_goes_through_the_same_rules(bots):
    config = SimpleNamespace(PERSONAL={"country": "India", "city": "Pune"}, WORK_AUTH={"authorized_to_work": "Yes", "notice_period": "45"}, EDUCATION={},
                             EXPERIENCE={"total_years": "3", "expected_salary": "900000"}, SAVED_ANSWERS={"Preferred shift": "Night"}, SEARCH={"location": "India"})
    say = lambda label: bots.from_config(config, {"label": label, "kind": "text"})  # noqa: E731
    assert say("Expected salary") == "900000" and say("Preferred shift") == "Night"
    assert say("How many years of experience do you have with COBOL?") == "" and say("Is the preferred shift negotiable for you?") == ""
    assert say("Expected salary (USD)") == ""


@pytest.mark.parametrize("peers,filled", [(["Work city *"], True), (["Preferred work shift"], True), (["Dosage", "Work city"], False),
                                           (["Relationship", "Work city"], False), (["Favourite colour"], False)])
def test_a_box_beside_a_question_only_an_applicant_is_asked_is_his(peers, filled):
    out = cad.decide({"label": "Email *", "kind": "text", "required": True, "peers": peers}, dict(ME, email="asha@example.com"), {"company": "Acme"})
    assert out[:2] == (("fill", "asha@example.com") if filled else ("unresolved", None))


def test_his_full_name_in_a_name_box_is_kept_when_a_first_name_box_appears_beside_it():
    box = {"label": "Name *", "kind": "text", "required": True, "value": "Asha Rao", "peers": ["Email", "First name"]}
    who = dict(ME, name="Asha Rao", first="Asha", last="Rao")
    assert cad.decide(box, who, {})[0] == "skip"
    assert cad.decide(dict(box, value="Ravi Kumar"), who, {})[0] == "unresolved" and cad.decide(dict(box, section="Reference 1"), who, {})[0] == "unresolved"


@pytest.mark.parametrize("saved,answer,asked,reused", [
    ("Why are you leaving your current job?", "I want to work on larger systems", "What is your reason for leaving your current job?", True),
    ("Have you ever led a team?", "Yes", "Do you have experience leading a team?", True),
    ("What is your date of birth?", "1 May 1996", "When were you born?", True),
    ("What is the size of your current team?", "8", "How big is your current team?", True),
    ("What is the size of your current team?", "8", "What is the size of your previous team?", False),
    ("Have you ever worked with GraphQL?", "Yes", "Do you have GraphQL experience?", True),
    ("Have you ever worked with GraphQL?", "Yes", "Do you have relevant experience?", False),
    ("Do you have experience with C?", "Yes", "Do you have experience with C #?", False),
    ("Do you have experience working in a bank?", "Yes", "Do you have experience working with a bank?", False),
    ("Do you have experience working in a bank?", "Yes", "Do you have any experience working in a bank?", True),
    ("Which shift do you prefer?", "Morning", "What is your preferred shift?", True),
    ("Which shift do you prefer?", "Morning", "Which shift do you work now?", False),
    ("Are you currently employed?", "Yes", "Do you currently have a job?", True),
    ("Are you currently employed?", "Yes", "Are you currently employed by us?", False),
    ("Do you hold a valid passport?", "Yes", "Is your passport valid?", True),
    ("Do you hold a valid passport?", "Yes", "Do you hold a valid visa?", False),
    ("Why are you leaving your current job?", "Beta offers more", "What is your reason for leaving your current job?", False),  # it names that employer
    ("Have you applied to us before?", "No", "Have you previously applied to us?", False),
    ("Who referred you for this job?", "Ravi", "Who recommended you for this job?", False),
    ("Why do you want to join this team?", "Your cloud work", "Why do you want to be part of this team?", False)])
def test_what_he_told_one_employer_about_himself_answers_the_next(saved, answer, asked, reused):
    form_qa.remember(saved, answer, "Beta", "Pune, India")
    out = cad.decide(field(asked), {"country": "India", "qa": form_qa.answers(company="Acme", location="Pune, India")}, PUNE)
    assert out[:2] == (("fill", answer) if reused else ("unresolved", None)), out


def test_two_employers_were_told_different_things_so_he_is_asked():
    form_qa.remember("Have you ever led a team?", "Yes", "Beta", "Pune, India")
    form_qa.remember("Have you ever led a team?", "No", "Gamma", "Pune, India")
    assert cad.decide(field("Do you have experience leading a team?"), {"country": "India", "qa": form_qa.answers(company="Acme", location="Pune, India")}, PUNE)[0] == "unresolved"


def _parts(*boxes, **common):
    parts = [{"role": r, "i": f"e{n}"} for n, (r, _) in enumerate(boxes)]
    return [{"kind": "text", "required": True, "value": "", "i": f"e{n}", "parts": parts, **common, **box} for n, (_, box) in enumerate(boxes)]


def test_one_date_in_three_boxes_is_one_question_with_one_answer():
    start = {"question": "Earliest start date *", "section": "Earliest start date", "peers": ["Earliest start date"]}
    boxes = _parts(("day", {"label": "DD"}), ("month", {"label": "MM"}), ("year", {"label": "YYYY"}), **start)
    when = date.today() + timedelta(days=30)
    assert [cad.decide(b, ME, PUNE)[:2] for b in boxes] == [("fill", f"{when.day:02d}"), ("fill", f"{when.month:02d}"), ("fill", str(when.year))]
    own = date.today() + timedelta(days=100)
    his = dict(ME, qa={form_qa.answer_key("Earliest start date *"): own.isoformat()})
    assert [cad.decide(b, his, PUNE)[1] for b in boxes] == [f"{own.day:02d}", f"{own.month:02d}", str(own.year)]
    unknown = {k: v for k, v in ME.items() if k != "notice_days"}
    asked = []
    cad._ask_missing(boxes, unknown, PUNE, lambda q, o: asked.append(q), {"left": 5})
    assert len(asked) == 1 and "Earliest start date" in asked[0]


def test_the_boxes_of_a_phone_number_and_of_an_amount():
    code, number = _parts(("code", {"label": "Code | +__", "question": "Code", "peers": ["Number"]}), ("number", {"label": "Number", "peers": ["Code"]}), section="Mobile number")
    assert [cad.decide(b, ME, PUNE)[:2] for b in (code, number)] == [("fill", "+91"), ("fill", "9800000000")]
    code, number = (dict(b, section="Emergency contact / Mobile number") for b in (code, number))
    assert [cad.decide(b, ME, PUNE)[0] for b in (code, number)] == ["unresolved", "unresolved"]
    opts = lambda *t: [{"text": x, "value": x} for x in t]  # noqa: E731
    amount, currency, period = _parts(("amount", {"label": "Expected annual salary *", "peers": ["Currency", "Period"]}),
                                      ("currency", {"label": "Currency", "kind": "select", "options": opts("USD", "INR"), "value": "USD", "peers": ["Expected annual salary", "Period"]}),
                                      ("period", {"label": "Period", "kind": "select", "options": opts("per month", "per year"), "value": "per month", "peers": ["Expected annual salary", "Currency"]}))
    assert [cad.decide(b, ME, PUNE)[:2] for b in (amount, currency, period)] == [("fill", "1800000"), ("select", 1), ("select", 1)]


@pytest.mark.parametrize("years,boxes", [(2.5, ("2", "6")), (2, ("2", "0")), (11 / 12, ("0", "11")), (None, (None, None))])
def test_full_years_and_the_months_left_over(years, boxes):
    y, m = "Total experience (years)", "Total experience (months beyond the full years)"
    ask = lambda label, peer, **k: cad.decide(field(label, peers=[peer], section="Total experience", **k), dict(ME, years=years), PUNE)[1]  # noqa: E731
    assert (ask(y + " | Years", m), ask(m + " | Months", y)) == boxes
    lists = ["Months", *map(str, range(12))]
    got = ask(m, y, kind="select", options=lists)
    assert got == (None if years is None else 1 + int(boxes[1]))
    assert cad.decide(field(m, peers=[y]), dict(ME, years=2.5, qa={form_qa.answer_key(y): "3"}), PUNE)[0] == "unresolved"  # his "3" leaves the months open


@pytest.mark.parametrize("label", ["PAN number", "PAN card number *", "Aadhaar no", "Passport number", "Do you have a PAN card?"])
def test_a_government_id_is_never_taken_from_an_older_form(label):
    form_qa.remember(label, "ABCDE1234F", "Acme", "Pune, India")
    F = dict(ME, qa={form_qa.answer_key(label): "ABCDE1234F", **form_qa.answers(company="Acme", location="Pune, India")})
    assert cad.decide(field(label), F, PUNE)[0] == "unresolved"
    rows = len(form_qa.all_questions())
    typed = cad._ask_missing([field(label, i="e1")], F, PUNE, lambda q, o: "XYZAB9876K", {"left": 3})
    assert typed and cad.decide(field(label, i="e1"), F, PUNE)[:2] == ("fill", "XYZAB9876K")
    assert len(form_qa.all_questions()) == rows and "XYZAB9876K" not in str(form_qa.all_questions())


def test_a_saved_notice_between_two_choices_follows_his_rule():
    choices = ("30 days", "60 days", "90 days")
    F = {k: v for k, v in ME.items() if k != "notice_days"} | {"qa": {form_qa.answer_key("Notice period"): "45 days"}}
    box = field("Notice period", kind="select", options=choices)
    assert cad.decide(box, dict(F, answer_rules={"notice_takes_next_longer_option": True}), PUNE)[:2] == ("select", 1)
    assert cad.decide(box, F, PUNE)[0] == "unresolved"


@pytest.mark.parametrize("unit,phone,filled", [("+91", "+919800000000", "9800000000"), ("(+91)", "+919800000000", "9800000000"), ("+1", "+919800000000", None), ("+91", "9800000000", None)])
def test_a_dial_code_printed_before_the_box_is_not_typed_again(unit, phone, filled):
    out = cad.decide({"label": "Mobile number *", "kind": "text", "required": True, "unit": unit, "peers": ["Full name", "Email"]}, dict(ME, phone=phone), PUNE)
    assert out[:2] == (("fill", filled) if filled else ("unresolved", None))


@pytest.mark.parametrize("said,refused", [("Please enter a valid answer", True), ("Invalid input", True), ("Please enter a valid notice period", True), ("That is not a valid number", True),
                                          ("Please enter a valid PAN", False), ("Do you have a valid passport?", False), ("Please enter your current CTC", False)])
def test_a_refusal_in_the_chat_belongs_to_the_question_before_it(said, refused):
    assert nq._refusal({"bubbles": [said]}, "What is your notice period (in days)?") is refused


@pytest.mark.parametrize("shown,expected", [("", ("select", 1)), ("+91", ("skip", None)), ("+1", ("select", 1))])
def test_a_named_dial_code_list_beside_its_number_box(shown, expected):
    parts = [{"role": "code", "i": "e1"}, {"role": "number", "i": "e2"}]
    box = {"label": "Country code", "kind": "select", "required": True, "i": "e1", "parts": parts, "peers": ["Mobile number"], "value": shown,
           "options": [{"text": "United States (+1)", "value": "+1"}, {"text": "India (+91)", "value": "+91"}]}
    assert cad.decide(box, ME, PUNE)[:2] == expected
    number = {"label": "Mobile number *", "kind": "text", "required": True, "i": "e2", "parts": parts, "peers": ["Country code"], "value": ""}
    assert cad.decide(number, ME, PUNE)[:2] == ("fill", "9800000000")


def test_a_question_the_bot_could_not_settle_waits_in_the_app_with_the_shown_value_and_its_answer_is_found_again(bots):
    ask = {"label": "Employee badge colour", "kind": "text", "value": "Blue"}
    bots.ask_owner([ask], "Acme", "Pune, India", "Engineer")
    [row] = form_qa.pending()
    assert row["question"].startswith("Employee badge colour") and "Blue" in row["question"]
    form_qa.save_answer(row["id"], "Green")
    assert form_qa.saved({"qa": form_qa.answers(company="Acme", location="Pune, India")}, ask, {"company": "Acme"}) == "Green"


# ---------------------------------------------------------------- the source keeps to one path
def _code(path):
    """The file without comments and strings, so a sentence about the old way is no finding."""
    kept = []
    for t in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
        kept.append('""' if t.type == tokenize.STRING and not re.fullmatch(r"""[rbu]*["'](?:qa|maxlength)["']""", t.string) else "" if t.type == tokenize.COMMENT else t.string)
    return " ".join(kept)


CALLERS = [ROOT / "hub" / n for n in ("career_apply_decide.py", "career_apply_fields.py", "career_apply.py", "naukri_questions.py", "selected_apply.py")]
CALLERS += [*(ROOT / "hub" / "ats").glob("*.py"), *(BOTS / n for n in ("hub_answers.py", "linkedin_bot.py", "naukri_bot.py"))]


_RAW_READ = re.compile(r"""\bqa \. get \(|["']qa["'] \] \[|["']qa["'] \) or \{ \} \) (?:\. get|\[)""")
_CUT = re.compile(r"\[ : \w*(?:max_?length|limit)\w* \]", re.I)


def test_the_source_check_sees_what_it_looks_for(tmp_path):
    for n, line in enumerate(('x = (F.get("qa") or {}).get(k)', 'x = F["qa"][k]', "x = qa.get(k)", "x = text[:maxlength]")):
        (tmp_path / f"{n}.py").write_text(line + "\n", encoding="utf-8")
        code = _code(tmp_path / f"{n}.py")
        assert _RAW_READ.search(code) or _CUT.search(code), line


@pytest.mark.parametrize("path", CALLERS, ids=lambda p: p.name)
def test_nobody_reads_a_saved_answer_past_form_qa_or_cuts_an_answer(path):
    code = _code(path)
    assert not _RAW_READ.search(code) and not _CUT.search(code)
    for gone in ("nearest_numeric", "best_overlap", "containing_range"):
        assert not re.search(rf"\b{gone}\b", code)
