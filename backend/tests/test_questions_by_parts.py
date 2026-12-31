"""Ordinary wordings that were asked although the answer is known, and 100 look-alikes that must stay a question.

Synthetic people only. Every rule here is about the parts of a question, never about one employer."""
from __future__ import annotations

import copy
import ipaddress

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import career_page_finder as cpf
import form_qa
import question_meaning as qm
import screening_answers

YN = ("Yes", "No")
VETERAN = ("I am not a protected veteran", "I identify as one or more of the classifications of a protected veteran", "I don't wish to answer")
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha.rao@example.com", "phone": "+919876543210", "experience_years": "4",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411014"},
                  "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True, "willing_to_relocate": "Yes", "veteran": "No", "disability": "",
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech Computer Science", "university": "Example Institute of Technology", "graduation_year": "2022", "gpa": "8.2"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 1800000, "min_ctc_inr": 1500000, "current_ctc_inr": 1200000, "notice_period_days": 45},
    "screening": {"work_mode": "hybrid"}, "search": {"skills": ["AWS"], "locations": ["Pune"]},
}
JOB = {"title": "DevOps Engineer", "company": "Orion Systems", "location": "Pune, India", "url": "https://jobs.example.com/1"}


@pytest.fixture(autouse=True)
def nothing_saved(monkeypatch):
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: None)
    monkeypatch.setattr(form_qa, "equivalent_group", lambda *a, **k: None)


def person(**applicant):
    out = copy.deepcopy(PROFILE)
    out["applicant"].update(applicant)
    return out


def answer(label, options=(), profile=None, job=JOB, **field):
    """What is put into the empty box, or None when the owner is asked."""
    F = {**caf.facts(profile or PROFILE), "qa": {}}
    opts = [{"text": o, "value": o} for o in options]
    act, value, _ = cad.decide({"kind": "radio" if opts else "text", "label": label, "options": opts, "required": True, **field}, F, job)
    return opts[value]["text"] if act in ("choose", "select") else value if act == "fill" else None if act == "unresolved" else act


KNOWN = [
    ("Signature (type your full name)", (), "Asha Rao"), ("Electronic signature: please type your full legal name", (), "Asha Rao"), ("Type your full name as your signature", (), "Asha Rao"),
    ("Have you completed the following level of education: Bachelor's Degree?", YN, "Yes"), ("Have you completed the following level of education: Master's Degree?", YN, "No"),
    ("Have you completed a Bachelor's degree?", YN, "Yes"), ("Have you obtained your bachelor's degree?", YN, "Yes"),
    ("Name of institute (graduation)", (), "Example Institute of Technology"), ("College name for graduation", (), "Example Institute of Technology"),
    ("Veteran Status", VETERAN, VETERAN[0]), ("Veteran status", ("I am a veteran", "I am not a veteran", "I am not a protected veteran"), "I am not a veteran"),
    ("Will you now or in the future require sponsorship for employment visa status (e.g. H-1B)?", YN, "No"),
    ("Will you now, or in the future, require sponsorship for employment visa status (e.g., H-1B visa status, etc.) to work legally for our company in India?", YN, "No"),
    ("Would you need us to sponsor a visa?", YN, "No"), ("Will you require our company to sponsor you for a work visa?", YN, "No"), ("Would you need us to sponsor your visa to work in India?", YN, "No"),
]


@pytest.mark.parametrize("label, options, expected", KNOWN)
def test_a_known_answer_is_not_asked(label, options, expected):
    assert answer(label, options) == expected


# What each looks like: a wording above with one part changed. Nothing in the profile answers it.
LOOK_ALIKES = [(label, options) for options, labels in (
    ((), """Current variable CTC (LPA)
Current fixed CTC (LPA)
What is your current fixed CTC?
Current base salary
Current CTC (fixed)
Current basic pay
Current CTC (variable part)
Fixed CTC offered to you elsewhere
Expected fixed CTC (LPA)
Expected variable CTC
Current bonus
Current joining bonus
Fixed CTC of your previous job
Current fixed deposit
Work email
Work email of your manager
Work email of your current HR
Business email of a reference
Email of your previous employer
Work phone extension
Work address
Signature
Signature date
Signature of your manager
Signature (draw below)
Signature of witness (type full name)
Type the full name of your witness
Type your initials as your signature
Digital signature certificate number
Signature (type your date of birth)
Type your full name to accept the bond
Type the name of your father as your signature
Name of institute (post graduation)
Name of institute (school)
Name of institute (12th)
Name of institute (diploma)
Name of the head of the institute
Institute address (graduation)
Name of college you dropped out of
College name for post graduation
Reason for graduation gap
Previous employer
Name of previous employer
Reason for leaving Gamma Labs
Which visa do you hold (e.g. H-1B)?
Which countries would you need us to sponsor a visa for?
Visa sponsorship details
Which level of education are you completing?"""),
    (YN, """Have you completed the following level of education: PhD in progress?
Have you completed the following level of education: Bachelor's Degree in Nursing?
Have you completed the following course: Kubernetes?
Have you completed the following training: Bachelor's bootcamp?
Have you completed a Bachelor's degree in the United States?
Have you completed a Bachelor's degree with honours?
Have you completed a Bachelor's degree or equivalent experience?
Have you completed your bachelor's thesis on AWS?
Has your spouse completed a Bachelor's degree?
Are you completing a Bachelor's degree?
Will you complete a Bachelor's degree this year?
Have you completed your probation?
Have you failed a Bachelor's degree?
Did you pay for your Bachelor's degree?
Have you completed a Bachelor's degree within the last two years?
Would you need us to sponsor a visa for your family?
Would you need us to sponsor a visa for your spouse?
Would you need us to sponsor your relocation?
Would you need us to sponsor your certification?
Would you need us to sponsor your training?
Would you like us to sponsor a visa?
Has an employer ever sponsored a visa for you?
Did your last employer sponsor your visa?
Do you need us to sponsor a visa and pay for relocation?
Would you need us to sponsor a visa to work in Canada?
Will you require sponsorship for employment visa status (e.g. H-1B) in the United States?
Will you require sponsorship for employment visa status (e.g. for your spouse)?
Will you require sponsorship (e.g. for a conference)?
Will you require sponsorship (e.g. H-1B transfer after six years)?
Can you sponsor a visa?
Do you hold an H-1B visa?
Have you ever held an H-1B visa?
Is your H-1B visa expiring this year?
Do you require sponsorship for a security clearance?
Do you need a visa to travel to Germany?
Have you signed the form with your full name?
Do you agree that your typed name is your signature?
May we use your work email?
Can we contact your work email?
Is your current CTC fixed?
Is your fixed CTC above 10 LPA?
Is your work email the same as your personal email?
Are you a relative of a protected veteran?
Is your spouse a protected veteran?
Do you have experience working with veterans?
Do you have a service-connected disability rating?
Are you comfortable working in a hybrid setup, 4 days a week from our Mumbai office?
Are you comfortable working from our Pune office on Saturdays?"""),
    (("I am a protected veteran", "I am a veteran, but not a protected veteran", "I don't know"), "Veteran Status\nProtected veteran status"),
    (("I am not a protected veteran", "I am not a protected veteran (spouse)"), "Veteran status of your spouse"),
    (("Not a veteran's child", "Child of a veteran"), "Veteran status"),
) for label in labels.splitlines()]


def test_there_are_a_hundred_look_alikes():
    assert len(LOOK_ALIKES) == len(set(LOOK_ALIKES)) >= 100


@pytest.mark.parametrize("label, options", LOOK_ALIKES)
def test_a_look_alike_is_asked(label, options):
    assert answer(label, options) is None


def test_the_fixed_part_of_the_pay_has_its_own_fact():
    told = copy.deepcopy(PROFILE)
    told["compensation"]["current_fixed_ctc_inr"] = 1000000
    assert answer("What is your current fixed CTC (LPA)?", profile=told) == "10"
    assert answer("Current CTC (LPA)", profile=told) == "12"


def test_a_degree_he_is_still_studying_for_is_not_completed():
    for year in ("", "2099"):
        profile = person()
        profile["applicant"]["education"]["graduation_year"] = year
        assert answer("Have you completed the following level of education: Bachelor's Degree?", YN, profile) is None


def test_the_institute_of_a_masters_degree_is_not_the_one_of_the_graduation():
    profile = person()
    profile["applicant"]["education"].update(highest_level="Master's", degree="M.Tech")
    assert answer("Name of institute (graduation)", profile=profile) is None


def test_a_veteran_status_he_never_gave_is_declined_not_denied():
    assert answer("Veteran Status", VETERAN, person(veteran="")) == VETERAN[2]
    assert answer("Veteran Status", VETERAN, person(veteran="Yes")) is None


def test_the_work_email_is_his_address_only_when_no_other_box_asks_for_it():
    assert answer("Work email", peers=["First name", "Last name", "Phone number"]) == "asha.rao@example.com"
    assert answer("Work email", peers=["First name", "Personal email", "Phone number"]) is None
    assert answer("Work email", peers=["Reference name", "Relationship"]) is None


# ---------------------------------------------------------------- the owner's reply reaches the form it was given for
def ask(descs, replies, F=None, job=JOB):
    """Rounds of asking as in the form filler, until nothing is open or nobody is asked any more. -> (questions asked, F)"""
    F = F if F is not None else {**caf.facts(PROFILE), "qa": {}}
    asked, budget = [], {"left": cad.MAX_USER_QUESTIONS}

    def owner(question, options=None, *a, **k):
        asked.append(question)
        return replies(question) if callable(replies) else replies
    while any(cad.decide(d, F, job)[0] == "unresolved" for d in descs) and cad._ask_missing(descs, F, job, owner, budget, all_descs=descs):
        pass
    return asked, F


@pytest.fixture
def direct(monkeypatch):
    import question_guard

    def ask_many(ask_user, asks, job=None, on_reply=None):
        for i, a in enumerate(asks):
            on_reply(i, ask_user(a["shown"], a["options"]))
    monkeypatch.setattr(question_guard, "ask_many", ask_many)
    monkeypatch.setattr(form_qa, "keep", lambda *a, **k: None)


def choice(label, *options, **extra):
    return {"i": 1, "kind": "radio", "label": label, "required": True, "options": [{"text": o, "value": o} for o in options], **extra}


@pytest.mark.parametrize("label", ["Can you attend an in-person interview in Chennai?", "Are you available for a face to face interview?", "Can you come to an F2F round on Friday?"])
def test_an_interview_question_is_asked_once_and_the_reply_is_used(direct, label):
    for field, expected in ((choice(label, "Yes", "No"), ("choose", 1)), ({"i": 1, "kind": "text", "label": label, "required": True}, ("fill", "No"))):
        asked, F = ask([field], "No")
        assert len(asked) == 1 and cad.decide(field, F, JOB)[:2] == expected
        assert cad.decide(field, {**caf.facts(PROFILE), "qa": {form_qa.answer_key(label): "Yes"}}, JOB)[0] == "unresolved"  # every other form asks again


def test_a_reply_nothing_else_keeps_is_still_used_in_this_form(direct):
    """form_qa.keep does nothing here: whatever refuses to store an answer, the form it was typed for gets it."""
    asked, F = ask([{"i": 1, "kind": "text", "label": "Expected salary", "unit": "LPA", "required": True}], "18", {"qa": {}})
    assert asked == ["Expected salary (in LPA)"] and "18" in str(F["_only_here"])


def test_a_reply_that_does_not_fit_is_asked_again_once_only(direct):
    asked, F = ask([{"i": 1, "kind": "text", "type": "number", "label": "How many monitors do you own?", "required": True}], "a few")
    assert len(asked) == 2 and F["_misfits"]


def test_his_no_to_a_required_consent_never_ticks_or_sends_it(direct):
    box = {"i": 1, "kind": "checkbox", "label": "I agree to the terms and conditions of the talent network", "required": True}
    asked, F = ask([box], "No")
    assert len(asked) <= 2 and cad.decide(box, F, JOB)[0] == "unresolved"


# ---------------------------------------------------------------- names of the resume, places, addresses, settings
@pytest.mark.parametrize("label", ["Lebenslauf", "Lebenslauf (PDF)", "Ihr Lebenslauf", "Ihr Lebenslauf (PDF)", "Bitte Lebenslauf hier ablegen", "Currículum", "Curriculum", "Currículum vitae", "Sube tu currículum (máx. 5 MB)", "Currículo",
                                   "Anexe o seu currículo", "Hoja de vida", "CV", "Votre CV", "Il tuo CV", "Życiorys", "Zyciorys", "CV uploaden", "Résumé", "Resume/CV", "अपना रिज्यूमे अपलोड करें", "履歴書", "简历", "이력서", "Lebenslauf und Anschreiben"])
def test_a_resume_upload_is_known_in_every_language(label):
    assert caf.intent({"kind": "file", "label": label}) == "resume"


@pytest.mark.parametrize("label", ["Anschreiben", "Lettre de motivation", "Carta de presentación", "Carta de apresentação", "Lettera di presentazione", "List motywacyjny", "Zeugnisse", "Lebenslauf und Zeugnisse", "Reisepass", "Pasaporte", "Foto",
                                   "Bewerbungsfoto", "Weitere Dokumente", "Otros documentos", "Diplôme", "Certificado de estudios", "Personalausweis", "Portfolio"])
def test_another_document_never_gets_the_resume(label):
    assert caf.intent({"kind": "file", "label": label}) != "resume"


@pytest.mark.parametrize("place, countries", [
    ("Gary, IN", ""), ("Cambridge, MA", ""), ("Dublin, CA", ""), ("Georgia", ""), ("London, Ontario", ""), ("Albuquerque, New Mexico", "US"), ("New Mexico", "US"), ("Gary, IN, United States", "US"), ("Cambridge, MA, USA", "US"),
    ("Lebanon, NH, USA", "US"), ("San Francisco, CA", "US"), ("Toronto, ON", "CA"), ("Pune, IN", "IN"), ("Pune, MH, India", "IN"), ("Chennai, TN", "IN"), ("TN, India", "IN"), ("Bengaluru, KA, IN", "IN"), ("Mexico City, Mexico", "MX"),
    ("Remote - India", "IN"), ("India, United States", "IN US"), ("Remote (US, India)", "IN US"), ("Bangalore/Pune", "IN"), ("London, UK", "GB"), ("Perth, WA", "")])
def test_a_state_is_no_country(place, countries):
    assert qm._job_countries({"location": place}) == set(countries.split())


def test_the_place_decides_about_pay_and_the_right_to_work():
    for place, known in (("Chennai, TN", True), ("Pune, IN", True), ("Gary, IN", False), ("Cambridge, MA", False), ("Albuquerque, New Mexico", False)):
        job = dict(JOB, location=place)
        assert (answer("Are you legally authorized to work?", YN, job=job) == "Yes") is known, place
        assert (answer("Expected salary per annum", job=job) == "1800000") is known, place


@pytest.mark.parametrize("beside, his", [
    ("How many years of experience do you have working with AWS?", True), ("How many years of experience do you have in Kubernetes?", True),
    ("How many years of Terraform experience do you have?", True),
    ("How many years do you have?", False), ("How many years of experience do you have?", True),  # his total, a question of applications only
    ("How many years of experience do you have with it?", False), ("How many years of experience do you have with this tool?", False),
    ("How many years have you known them?", False), ("How many years of experience does your referee have with AWS?", False), ("How many pets do you have?", False)])
def test_a_question_about_his_years_with_a_named_skill_tells_whose_the_boxes_are(beside, his):
    for label in ("Email address*", "Phone number*", "First name*", "City"):
        got = qm.understand({"label": label, "kind": "text", "peers": [beside]}, JOB).subject
        assert got == "me" if his else label == "First name*" or got != "me", (label, beside, got)


@pytest.mark.parametrize("address, public", [("8.8.8.8", True), ("2606:4700::1111", True), ("127.0.0.1", False), ("10.1.2.3", False), ("192.168.1.1", False), ("169.254.169.254", False), ("172.16.0.9", False), ("100.64.0.1", False), ("224.0.0.1", False), ("0.0.0.0", False)])
def test_an_address_behind_nat64_is_judged_by_the_ipv4_address_in_it(address, public):
    assert (cpf._ip_refusal(address) == "") is public
    if ":" not in address:
        for prefix in ("64:ff9b::", "::ffff:0:0"):
            assert (cpf._ip_refusal(str(ipaddress.IPv6Address(int(ipaddress.IPv6Address(prefix)) | int(ipaddress.IPv4Address(address))))) == "") is public


def test_other_ipv6_ranges_that_hold_an_ipv4_address_stay_refused():
    assert cpf._ip_refusal("64:ff9b:1::808:808") and cpf._ip_refusal("::1") and cpf._ip_refusal("fd00::1")
    assert cpf.validate_public_url("http://[64:ff9b::a9fe:a9fe]/")[0] is None


def test_the_example_profile_offers_every_decision_and_decides_none():
    import core
    import yaml
    example = yaml.safe_load(core.ROOT.joinpath("profile.example.yaml").read_text(encoding="utf-8"))
    names = {*qm.ANSWER_RULES, "replace_old_resume", "follow_company", *qm.STANDING_RULES}
    assert example["answer_rules"] == dict.fromkeys(names)
    F = caf.facts(example)
    assert not F["answer_rules"] and F["replace_old_resume"] is None and F["follow_company"] is None and screening_answers.validate(example) is None
    for name in names:
        for value, fine in ((True, True), (False, True), ("yes", True), (None, True), ("perhaps", False), (7, False), ([True], False)):
            assert (screening_answers.validate({**example, "answer_rules": {name: value}}) is None) is fine, (name, value)
    assert screening_answers.validate({**example, "answer_rules": ["follow_company"]})
