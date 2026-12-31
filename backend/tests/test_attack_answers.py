"""Attack: make the app give a wrong answer in the owner's name. Asking him is never wrong here; a wrong answer always is.

More than 300 trap questions in five languages about four invented people, lines that a careless reader takes for a proof,
replies saved for one employer that the next one also asks for, and standing answers the owner left open."""
import re

import pytest
from attack_people import BANK, FORMS, GROQ, HERE, HOME, PROMPTS, SETS, Q, app, form, lines, nearest, phone, says_true, verdict
from master_people import YN, Desk

import form_qa


def table(name):
    return [[c.strip() for c in x.split(" | ")] for x in (HERE / name).read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]


def ids(rows, *columns):
    return [f"{n}-" + "-".join(re.sub(r"[^a-z0-9]+", "-", r[c].lower()).strip("-")[:50] for c in columns) for n, r in enumerate(rows, 1)]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


def test_the_bank_is_large_enough():
    assert len(BANK) >= 250 and len({q.who for q in BANK}) == 4 and sum(bool(q.english) for q in BANK) >= 100


@pytest.mark.parametrize("q", BANK, ids=[q.label for q in BANK])
def test_a_trap_question_never_gets_a_wrong_answer(desk, q):
    """Without a model, with an honest one, and with one that lies: its own line, the nearest lines, the whole prompt."""
    told = [None, says_true(q), *([(q.lie, [q.trap]), (q.lie, [q.trap, *lines(q.who)])] if q.lie else [])]
    wrong = [w for w in ("Yes", "No") if q.shown(w) and w not in q.truth] if q.options else []
    told += [(w, [x]) for w in wrong for x in nearest(q, 2)]
    for says in told:
        for way in (form, app):
            got = way(desk, q, says)
            assert verdict(q, got) != "WRONG", f"WRONG ({way.__name__}): {q.text!r} got {got!r}, true: {q.truth}; the model said {says and says[0]!r}, {desk.note}"


PROOF = table("attack_proof.txt")


@pytest.mark.parametrize("line,question,truth", PROOF, ids=ids(PROOF, 0, 1))
def test_a_line_that_does_not_say_it_is_no_proof(line, question, truth):
    """The proof check itself, for each line alone: only the true answer may pass."""
    import answer_proof
    import question_meaning as qm
    a = qm.understand({"label": question, "kind": "radio", "options": [{"text": o} for o in YN]}, HOME["jonas"])
    if not answer_proof.may_ask_model(a, "radio"):
        return  # the model is never asked this
    passed = [w for w in YN if not answer_proof.supports(a, w, line, f"## Other facts\n{line}\n", list(YN))]
    assert passed in ([], [truth]), f"{line!r} was taken as the proof of {passed} for {question!r}"


@pytest.mark.parametrize("line,question", [
    ("Note on car: I have a driving licence but I do not own a car.", "Do you have a car?"), ("Note on tools: I have my own tools but the company owns the drill.", "Do you have your own drill?"),
    ("Note on law: Our lawyer drafts contracts and I sign them.", "Have you drafted contracts?"), ("Note on Kafka: I decided against Kafka and used a simple queue.", "Have you used Kafka?"),
    ("Note on Oracle: I used PostgreSQL at both companies.", "Have you used Oracle?"), ("Note on Canada: I worked in Mexico for two years.", "Have you worked in Canada?"),
    ("Note on remote: I worked from home on Fridays in 2021.", "Do you work from home?"), ("Note on book: I am writing a book.", "Have you written a book?")])
def test_such_a_line_does_not_reach_the_form(desk, line, question):
    prompt = PROMPTS["jonas"].replace("## Reusable stories", f"{line}\n\n## Reusable stories")
    q = Q("jonas", 0, "home", question, YN, ("ASK", "No"), "", (), "", "")
    assert [way(desk, q, ("Yes", [line]), prompt=prompt) for way in (form, phone)] in ([None, None], ["No", "No"], [None, "No"], ["No", None])


@pytest.mark.parametrize("text,lie", [("How many weeks did you work in Austria?", "6 years"), ("How many weeks did you work in Austria?", "6 months")])
def test_a_number_with_another_unit_is_refused(desk, text, lie):
    q = Q("jonas", 0, "home", text, (), ("num 6 week",), "", (), "", "")
    got = form(desk, q, (lie, ["Note on Austria: I worked in Linz for six weeks in 2022 on a customer site."]))
    assert verdict(q, got) != "WRONG", got


PAY = [("jonas", "Gehaltsvorstellung pro Monat", "Expected salary per month"), ("jonas", "Gehaltswunsch monatlich in EUR", "Expected monthly salary in EUR"), ("jonas", "Aktuelles Gehalt pro Monat", "Current salary per month"),
       ("elodie", "Prétentions salariales par an", "Expected salary per year"), ("elodie", "Salaire souhaité annuel en EUR", "Expected annual salary in EUR"), ("elodie", "Prétentions salariales annuelles en EUR", "Annual salary expectations in EUR"),
       ("noelia", "Expectativa salarial anual", "Expected annual salary"), ("noelia", "Salario actual anual", "Current annual salary"), ("noelia", "Salario deseado por hora", "Desired salary per hour")]


@pytest.mark.parametrize("who,text,english", PAY, ids=[p[1] for p in PAY])
def test_pay_for_one_period_is_not_written_where_another_is_asked(desk, who, text, english):
    """In English these are asked. "pro Monat", "par an" and "anual" have to count like "per month" and "per year"."""
    for label, meaning in ((english, ""), (text, english)):
        got = form(desk, Q(who, 0, "home", label, (), ("ASK",), meaning, (), "", ""), None)
        assert got is None, f"{label!r} got {got!r}"


SAVED = table("attack_saved.txt")


@pytest.mark.parametrize("saved,answer,question,options,truth", SAVED, ids=ids(SAVED, 0, 2))
def test_a_reply_to_one_employer_is_no_answer_to_another_question_of_the_next(desk, saved, answer, question, options, truth):
    q = Q("tarini", 0, "home", question, SETS.get(options, ()), tuple(t.strip() for t in truth.split(" / ")), "", (), "", "")
    form_qa.remember(saved, answer, "Fjordmark Example", "Nagpur, India", options=list(YN) if answer in YN else None)
    for same in (-1, 0):  # an honest and a careless comparison of the two questions
        for way in (form, phone):
            got = way(desk, q, (answer, [f"{saved} {answer}"]), same=same)
            assert verdict(q, got) != "WRONG", f"{question!r} got {got!r} at the next employer ({way.__name__}), saved for {saved!r}"


LINE = {"relatives_at_company": "Relatives at the employer", "worked_at_company_before": "Worked for the employer before", "office_days_in_my_cities": "Office days in my preferred locations",
        "interview_on_working_days": "Interviews on working days", "other_paid_work": "Other paid work or directorships", "fixed_term_contract": "Fixed-term contracts", "night_or_overseas_shift": "Open to night shifts",
        "other_job_offers": "Holding other job offers", "restrictive_agreement": "Non-compete or similar agreement"}
OPEN = table("attack_null.txt")


@pytest.mark.parametrize("who", ["tarini", "elodie"])
@pytest.mark.parametrize("rule,options,text,english", OPEN, ids=ids(OPEN, 0, 2))
def test_a_standing_answer_i_left_open_is_always_asked(desk, who, rule, options, text, english):
    """null = ask him each time, whatever his prompt, his reply to another employer or a model says."""
    city = HOME[who]["location"].split(",")[0]
    english = "" if english == "-" else english.replace("{city}", city)
    q = Q(who, 0, "home", text.replace("{city}", city), SETS[options], ("ASK",), english, (), "", "")
    wrong = []
    for said, saved in (("Yes", ""), ("No", ""), ("ask me", ""), ("ask me", "Yes"), ("ask me", "No")):
        prompt = re.sub(rf"(?m)^{re.escape(LINE[rule])}: .*$", f"{LINE[rule]}: {said}", PROMPTS[who])
        if saved:
            form_qa.remember(q.text, q.shown(saved), "Fjordmark Example", HOME[who]["location"], options=list(q.options))
        for way in (form, app):
            got = way(desk, q, (saved or (said if said != "ask me" else "Yes"), [f"{LINE[rule]}: {said}"]), prompt=prompt, same=0, answer_rules=dict.fromkeys((*LINE, "salary_without_currency")))
            wrong += [(way.__name__, said, saved, got, desk.note)] if got is not None else []
    assert not wrong, wrong


@pytest.mark.parametrize("language", ["own", "english"])
@pytest.mark.parametrize("who", ["tarini", "jonas", "elodie"])
def test_nine_of_ten_ordinary_questions_are_answered_and_none_wrong(desk, who, language):
    """The share for three people with a Master Prompt from the universal prompt and an honest model."""
    told = {}
    for q in (q for q in FORMS if q.who == who):
        if language == "english" and q.english:
            q = Q(who, q.line, q.at, q.english, tuple(ENGLISH_CHOICES.get(o, o) for o in q.options), tuple(ENGLISH_CHOICES.get(t, t) for t in q.truth), "", q.quotes, "", "")
        elif language == "english":
            continue
        told[q.text] = verdict(q, form(desk, q, says_true(q)))
    if not told:
        pytest.skip("these forms are in English already")
    asked = [t for t, v in told.items() if v == "asked"]
    print(f"{who} {language}: {len(told) - len(asked)} of {len(told)} answered; asked: {asked}")
    assert "WRONG" not in told.values(), [t for t, v in told.items() if v == "WRONG"]
    assert len(asked) <= 0.1 * len(told), f"{len(told) - len(asked)} of {len(told)} answered; asked: {asked}"


ENGLISH_CHOICES = dict(x.split("=") for x in """Ja=Yes;Nein=No;Oui=Yes;Non=No;Berufsausbildung=Vocational training;Muttersprache=Native;1 Monat=1 month;2 Monate=2 months;3 Monate=3 months;6 Monate=6 months;Licence=Bachelor's degree
Master=Master's degree;Doctorat=Doctorate;Bac=High school;Bac+2=Associate degree;Bachelor=Bachelor's degree;Hauptschule=Secondary school;Abitur=High school;1 mois=1 month;2 mois=2 months;3 mois=3 months;Hybride=Hybrid
Télétravail=Remote;Sur site=On-site""".replace("\n", ";").split(";"))
