"""Item 22, acceptance: the mark "Required" (or a typing hint) that a page glues to its label does not hide what the owner's profile
knows, and it never changes the meaning of a real question. Invented person and employer."""
import pytest

import career_apply as ca
import master_profile_qa
from accept_forms_world import (CV, JOB, Owner, _site, browser, form, owner_profile, posting, profile, was_not_sent, was_sent, world)  # noqa: F401
from test_career_apply import field

WHERE = {"title": "Platform Engineer", "company": "Quillmoor", "location": "Pune, India"}
KNOWN = {"Email": "nila.verran@example.com", "Phone": "+919812345670", "Legal First Name": "Nila", "Legal Last Name": "Verran", "First Name": "Nila", "Last Name": "Verran",
         "Full Name": "Nila Verran", "ZIP Code": "411001", "City": "Pune", "State": "Maharashtra", "Country": "India", "LinkedIn Profile": "https://www.linkedin.com/in/nila-verran"}
MARKS = {"glued": "{}Required", "word": "{} Required", "brackets": "{} (Required)", "star": "{}*Required", "small": "{}required", "line": "{}\nRequired", "field": "{} Required field",
         "before": "Required {}"}
HINTS = {"typing": "{} Required Begin typing to see suggestions", "enter": "{}Required Please enter your answer"}


@pytest.fixture
def facts(profile):  # noqa: F811
    return ca.facts(profile, "")


def digits(text):
    return "".join(c for c in str(text) if c.isdigit())


def same(label, got, want):
    return digits(got)[-10:] == digits(want)[-10:] if label == "Phone" else str(got) == want


@pytest.mark.parametrize("label", KNOWN)
def test_the_plain_label_is_answered_from_his_profile(facts, label):
    act, value, _ = ca.decide(field(label), facts, WHERE)
    assert act == "fill" and same(label, value, KNOWN[label]), (act, value)


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("label", KNOWN)
def test_the_mark_required_does_not_hide_what_his_profile_knows(facts, label, mark):
    act, value, why = ca.decide(field(MARKS[mark].format(label)), facts, WHERE)
    assert act == "fill" and same(label, value, KNOWN[label]), (MARKS[mark].format(label), act, value, why)


@pytest.mark.parametrize("hint", HINTS)
@pytest.mark.parametrize("label", ["Email", "City", "ZIP Code", "Legal First Name"])
def test_a_typing_hint_behind_the_label_does_not_hide_what_his_profile_knows(facts, label, hint):
    act, value, why = ca.decide(field(HINTS[hint].format(label)), facts, WHERE)
    assert act == "fill" and same(label, value, KNOWN[label]), (HINTS[hint].format(label), act, value, why)


@pytest.mark.parametrize("label", ["EmailRequired", "Phone Required", "Legal First NameRequired", "ZIP Code Required"])
def test_the_phone_answers_the_marked_label_too(profile, label):  # noqa: F811
    """The app on his phone asks the server through answer_questions()."""
    got = master_profile_qa.answer_questions([{"id": "q", "question": label, "kind": "text"}], profile=profile, job=WHERE, cfg={"provider": "none"})[0]
    want = next(v for k, v in KNOWN.items() if label.startswith(k))
    assert got["status"] == "answered" and same("Phone" if "Phone" in label else label, got["answer"], want), got


# ---------------------------------------------------------------- "required" as a real word of the question
YES_NO = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Yes", "value": "y"}, {"text": "No", "value": "n"}]


@pytest.mark.parametrize("label", ["Are you able to work the hours required?", "Is a parking space required?", "Do you have the certificate required for this role?", "Which equipment is required for you?",
                                   "Required reading completed?", "Email required for your references", "Phone number of your manager Required"])
def test_a_question_that_really_asks_about_something_required_is_not_answered_with_a_fact(facts, label):
    assert ca.decide(field(label), facts, WHERE)[0] == "unresolved", ca.decide(field(label), facts, WHERE)


@pytest.mark.parametrize("label", ["Visa sponsorship required", "Is visa sponsorship required?", "Sponsorship Required?"])
def test_sponsorship_required_is_never_turned_into_yes(facts, label):
    """He needs none in India: No, or a question to him."""
    act, value, why = ca.decide(field(label, "select", options=YES_NO), facts, WHERE)
    assert act == "unresolved" or (act, value) == ("select", 2), (act, value, why)


# ---------------------------------------------------------------- a whole form with such labels
def marked(label, name, more=""):
    return f'<div class=row><label for=f_{name}>{label}<span class=mark>Required</span></label> <input id=f_{name} name={name} {more} aria-required=true></div>'


def test_a_form_with_the_mark_in_every_label_is_sent_without_asking_him(world):  # noqa: F811
    person = marked("Legal First Name", "first") + marked("Legal Last Name", "last") + marked("Email", "email", "type=email") + marked("Phone", "phone", "type=tel") + marked("ZIP Code", "zip") + marked("City", "city")
    world.page(JOB, posting(form(person=person))).takes()
    o = was_sent(world.go(), name=None, first="Nila", last="Verran", zip="411001", city="Pune")
    assert digits(o.received[0]["phone"])[-10:] == "9812345670" and not o.owner.asked, o


def test_a_marked_question_he_must_answer_is_shown_to_him_without_losing_its_sense(world):  # noqa: F811
    world.page(JOB, posting(form(extra=marked("Which on-call tool do you like most?", "tool")))).takes()
    o = was_sent(world.go(owner=Owner(("on-call tool", "Pagerbell"))), tool="Pagerbell")
    assert len(o.owner.asked) == 1, o
