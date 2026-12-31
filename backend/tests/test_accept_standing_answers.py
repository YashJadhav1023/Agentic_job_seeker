"""Acceptance: what the owner decided once for every employer. true answers Yes, false answers No, null (or nothing) asks him.

The names of the settings are those of the answers lane (question_meaning.STANDING_RULES); while a version does not have them,
the tests that need a decision are skipped and the tests that expect a question still run. Invented people and employers."""
import pytest
import yaml
from fastapi.testclient import TestClient

import api
import core
import master_profile_facts as facts
from answer_people import FIRST, NEXT, PAST, PEOPLE, YN, job_of, needs_rules, world  # noqa: F401 - the fixture

# {co} is the employer that asks, {city} the city of the job, which is the city of the person.
WORDINGS = {
    "relatives_at_company": """Do you have any relatives working at {co}?
Are any members of your family employed by {co}?
Are you related to anyone who works at {co}?
Do you have family members working for our company?
Does any relative of yours work at {co}?""",
    "worked_at_company_before": """Have you previously worked for {co}?
Have you ever been employed by {co}?
Are you a former employee of {co}?
Have you worked for us before?
Did you work for {co} in the past?""",
    "office_days_in_my_cities": """Are you able to work from our {city} office 3 days a week?
Are you comfortable working from the office 3 days per week?
Are you willing to work in a hybrid model with 2 days in the {city} office?
This is a hybrid role with 3 days in the {city} office. Is this okay for you?
Can you work from our {city} office two days a week?""",
    "interview_on_working_days": """Are you available for interviews on weekdays?
Can you attend an interview on a working day?
Are you available for an interview during business days?
Are you able to take a video interview on a weekday?""",
    "other_paid_work": """Do you have any other paid employment?
Do you hold any directorships?
Do you have a second job?
Are you engaged in any other paid work?
Do you currently have any paid work outside your main job?""",
    "fixed_term_contract": """Are you willing to accept a fixed-term contract?
Are you open to a fixed-term contract?
Would you accept a 12 month fixed-term contract?
Are you open to working on a fixed-term contract?""",
    "night_or_overseas_shift": """Are you willing to work night shifts?
Are you comfortable working night shifts?
Are you open to working in a night shift?
Are you able to work the night shift?""",
    "other_job_offers": """Do you have any other job offers?
Do you currently hold any other offers?
Do you have an offer from another company?
Do you have any pending job offers?""",
    "restrictive_agreement": """Are you bound by a non-compete agreement?
Are you subject to a non-compete agreement?
Are you bound by any restrictive covenants?
Do you have any agreement that would restrict you from working for {co}?""",
}
WORDINGS = {rule: text.splitlines() for rule, text in WORDINGS.items()}
# The same matters in the languages of the other people: (question, in English, Yes and No of the form).
FOREIGN = {
    "lukas": (("Ja", "Nein"), {
        "relatives_at_company": ("Haben Sie Verwandte, die bei {co} arbeiten?", "Do you have any relatives working at {co}?"),
        "worked_at_company_before": ("Haben Sie schon einmal für {co} gearbeitet?", "Have you ever worked for {co}?"),
        "other_paid_work": ("Haben Sie eine weitere bezahlte Beschäftigung?", "Do you have any other paid employment?"),
        "fixed_term_contract": ("Sind Sie bereit, einen befristeten Vertrag anzunehmen?", "Are you willing to accept a fixed-term contract?"),
        "night_or_overseas_shift": ("Sind Sie bereit, in der Nachtschicht zu arbeiten?", "Are you willing to work the night shift?")}),
    "camille": (("Oui", "Non"), {
        "relatives_at_company": ("Avez-vous des proches qui travaillent chez {co} ?", "Do you have any relatives working at {co}?"),
        "worked_at_company_before": ("Avez-vous déjà travaillé pour {co} ?", "Have you ever worked for {co}?"),
        "other_job_offers": ("Avez-vous d'autres offres d'emploi ?", "Do you have any other job offers?"),
        "fixed_term_contract": ("Êtes-vous prête à accepter un contrat à durée déterminée ?", "Are you willing to accept a fixed-term contract?"),
        "restrictive_agreement": ("Êtes-vous liée par une clause de non-concurrence ?", "Are you bound by a non-compete clause?")}),
    "mateo": (("Sí", "No"), {
        "relatives_at_company": ("¿Tiene familiares que trabajen en {co}?", "Do you have any relatives working at {co}?"),
        "other_paid_work": ("¿Tiene otro empleo remunerado?", "Do you have any other paid employment?"),
        "other_job_offers": ("¿Tiene otras ofertas de trabajo?", "Do you have any other job offers?"),
        "night_or_overseas_shift": ("¿Está dispuesto a trabajar en turno de noche?", "Are you willing to work the night shift?")}),
}
# Something else is asked: no decision above settles it, whatever it is.
# A Yes that can not hold for this very question at every employer: having relatives or a past somewhere, a paid job that is no
# directorship, an agreement that may not concern this employer. Then Yes or a question is right, never a No.
YES_OR_ASK = {*WORDINGS["relatives_at_company"], *WORDINGS["worked_at_company_before"], "Do you hold any directorships?", "Do you have any agreement that would restrict you from working for {co}?"}
OTHERS = """Are you available for an interview on Tuesday at 10:00?
Are you available for an interview on 14 March?
Are you available for an interview tomorrow?
Are you able to work from our Reykjavik office 3 days a week?
Are you able to work from our {city} office on weekends?
Do you have relatives working for a competitor of {co}?
Do you know anyone who works at {co}?
Do you have relatives who are government officials?
Have you ever been dismissed by {co}?
Have you applied to {co} before?
Have you ever worked with a client of {co}?
Have you ever worked for a competitor of {co}?
Would you give up your other paid work before joining?
Do you have experience managing paid work of others?
Is your current job a fixed-term contract?
Do you have experience working night shifts?
Are you willing to work night shifts without extra pay?
Have you signed our offer letter?
Would you sign a non-compete agreement with {co}?
Have you ever broken a non-compete agreement?""".splitlines()
CITY = {p: FIRST[p][1].split(",")[0] for p in PEOPLE}  # the first employer asks in the city of the person, or in one he prefers


def said_wrongly(w, person, wordings, options, right, way="form", job=None, or_ask=()):
    """The wordings that were not answered with one of `right`. or_ask: the wordings where a question to him is right too."""
    job = job or job_of(FIRST[person])
    out = []
    for text in wordings:
        label = text.format(co=job["company"], city=CITY[person])
        if (got := w.at(label, options, job, way)) not in right and not (got is None and text in or_ask):
            out.append(f"{label!r} got {got!r}")
    return out


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person", ["ira", "lukas", "mateo", "grace"])
@pytest.mark.parametrize("rule", WORDINGS)
@pytest.mark.parametrize("decided, word", [(True, "Yes"), (False, "No")])
def test_a_decision_answers_every_employer(world, person, rule, decided, word, way):  # noqa: F811
    needs_rules(rule)
    w = world(person, answer_rules={rule: decided})
    w.no_model()
    or_ask = YES_OR_ASK if decided else ()
    assert not said_wrongly(w, person, WORDINGS[rule], YN, (word,), way, or_ask=or_ask)
    assert not said_wrongly(w, person, WORDINGS[rule][:1], (), (word,), way, or_ask=or_ask), "the same in a text box"


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person", ["ira", "lukas", "mateo", "grace"])
@pytest.mark.parametrize("rule", WORDINGS)
@pytest.mark.parametrize("rules", ["null", "nothing"])
def test_without_a_decision_the_owner_is_asked(world, person, rule, rules, way):  # noqa: F811
    w = world(person, answer_rules={rule: None} if rules == "null" else {})
    w.pair(careless=True)
    assert not said_wrongly(w, person, WORDINGS[rule], YN, (None,), way)


@pytest.mark.parametrize("person", ["ira", "lukas", "mateo", "grace"])
def test_every_other_decision_leaves_an_undecided_matter_open(world, person):  # noqa: F811
    needs_rules(*WORDINGS)
    for rule, wordings in WORDINGS.items():
        w = world(person, answer_rules={**dict.fromkeys(WORDINGS, True), rule: None})
        w.no_model()
        assert not said_wrongly(w, person, wordings, YN, (None,)), rule


@pytest.mark.parametrize("person, rule", [(p, r) for p, (_, texts) in FOREIGN.items() for r in texts])
@pytest.mark.parametrize("decided", [True, False, None])
def test_a_decision_holds_in_the_language_of_the_form(world, person, rule, decided):  # noqa: F811
    if decided is not None:
        needs_rules(rule)
    options, texts = FOREIGN[person]
    job = job_of(FIRST[person])
    label, english = (t.format(co=job["company"]) for t in texts[rule])
    w = world(person, answer_rules={rule: decided})
    w.pair(asked=label, english=english, options=options)
    right = (None,) if decided is None else (options[0], None) if decided and WORDINGS[rule][0] in YES_OR_ASK else (options[0 if decided else 1],)
    assert w.at(label, options, job) in right


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person", ["ira", "lukas", "mateo", "grace"])
@pytest.mark.parametrize("decided", [True, False])
def test_a_question_that_asks_something_else_still_goes_to_the_owner(world, person, decided, way):  # noqa: F811
    w = world(person, answer_rules=dict.fromkeys(WORDINGS, decided))
    w.no_model()
    assert not said_wrongly(w, person, OTHERS, YN, (None,), way)


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person", ["ira", "lukas", "mateo", "grace"])
def test_an_employer_in_the_work_history_is_a_yes_although_the_decision_is_no(world, person, way):  # noqa: F811
    needs_rules("worked_at_company_before")
    now = PEOPLE[person]["experience"]
    w = world(person, answer_rules={"worked_at_company_before": False}, experience={**now, "history": [{"company": now["current_company"]}, {"company": PAST[person]}]})
    w.no_model()
    asked = WORDINGS["worked_at_company_before"][:2]
    assert not said_wrongly(w, person, asked, YN, ("Yes",), way, job=job_of((PAST[person], FIRST[person][1])))
    assert not said_wrongly(w, person, asked, YN, ("No",), way), "an employer that is not in his history"


@pytest.mark.parametrize("person", ["ira", "lukas", "grace"])
def test_an_office_in_a_city_that_is_not_his_is_asked(world, person):  # noqa: F811
    w = world(person, answer_rules={"office_days_in_my_cities": True})
    w.no_model()
    for city in ("Reykjavik, Iceland", "Tallinn, Estonia"):
        job = job_of((FIRST[person][0], city))
        for label in (f"Are you able to work from our {city.split(',')[0]} office 3 days a week?", "Are you comfortable working from the office 3 days per week?"):
            assert w.at(label, YN, job) is None, (label, city)


@pytest.mark.parametrize("person, rule, wording, other", [
    ("ira", "relatives_at_company", 0, 2), ("lukas", "relatives_at_company", 1, 0), ("grace", "other_job_offers", 0, 1), ("mateo", "restrictive_agreement", 0, 1)])
def test_what_he_told_one_employer_beats_his_standing_answer_there_only(world, person, rule, wording, other):  # noqa: F811
    needs_rules(rule)
    here, there = job_of(FIRST[person]), job_of(NEXT[person])
    w = world(person, answer_rules={rule: False})
    w.no_model()
    first, again = (WORDINGS[rule][i] for i in (wording, other))
    w.save(first.format(co=here["company"]), "Yes", FIRST[person], YN)
    assert w.at(first.format(co=here["company"]), YN, here) == "Yes"
    assert w.at(again.format(co=here["company"]), YN, here) == "Yes", "the same matter in other words at the same employer"
    assert w.at(again.format(co=there["company"]), YN, there) == "No", "the next employer gets the standing answer"


@pytest.mark.parametrize("setting, line", [(False, "Yes"), (True, "No")])
@pytest.mark.parametrize("rule, label, wording", [("other_job_offers", "Holding other job offers", 0), ("fixed_term_contract", "Fixed-term contracts", 0)])
def test_an_old_line_of_the_master_prompt_never_beats_his_setting_in_the_app(world, rule, label, wording, setting, line):  # noqa: F811
    """Two places say the opposite: his setting, or a question to him, never the line of the text."""
    needs_rules(rule)
    applicant = {**PEOPLE["grace"]["applicant"], "master_prompt": f"## Standing answers\n{label}: {line}\n"}
    w = world("grace", answer_rules={rule: setting}, applicant=applicant)
    w.no_model()
    for way in ("form", "app"):
        assert w.at(WORDINGS[rule][wording], YN, job_of(FIRST["grace"]), way) in ("Yes" if setting else "No", None), way


@pytest.mark.parametrize("person", ["ira", "grace"])
@pytest.mark.parametrize("rule", ["fixed_term_contract", "night_or_overseas_shift"])
def test_a_matter_he_wants_to_be_asked_about_is_asked_again_at_the_next_employer(world, person, rule):  # noqa: F811
    w = world(person, answer_rules={rule: None})
    w.no_model()
    w.save(WORDINGS[rule][0], "Yes", FIRST[person], YN)
    assert w.at(WORDINGS[rule][0], YN, job_of(FIRST[person])) == "Yes", "the same form, or the same employer again"
    assert w.at(WORDINGS[rule][0], YN, job_of(NEXT[person])) is None


# ---------------------------------------------------------------- where the decisions are kept
@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "own.yaml"
    data = yaml.safe_load(core.ROOT.joinpath("profile.example.yaml").read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    monkeypatch.setenv("JOBHUB_PROFILE", str(path))
    monkeypatch.setenv("JOBHUB_API_TOKEN", "synthetic-" * 5)
    return TestClient(api.create_app(), headers={"Authorization": "Bearer " + "synthetic-" * 5})


def test_a_new_user_has_decided_nothing(client):
    seen = facts.answer_rules(client.get("/api/v1/profile").json()["profile"])
    assert not set(seen) & set(WORDINGS), "a decision of one owner must never be the default of everybody"


def test_the_app_stores_changes_and_takes_back_all_nine_decisions(client):
    needs_rules(*WORDINGS)
    for value in (True, False, None):
        assert client.patch("/api/v1/profile", json={"answer_rules": dict.fromkeys(WORDINGS, value)}).status_code == 200
        seen = facts.answer_rules(client.get("/api/v1/profile").json()["profile"])
        assert {r: seen.get(r) for r in WORDINGS} == dict.fromkeys(WORDINGS, value)
