"""With a complete Master Prompt the owner is not asked what stands in it, and nothing wrong is ever written into a form.

More than 200 questions about four invented people (master_truths.py) go through both production paths: the box of a real application run
(facts > make_asker > decide) and the answer service of the app (answer_questions). The provider is an honest stand-in: it
answers only when the lines it quotes were really given to it. The answer may come from the rules or from the model."""
import re

import pytest
from master_people import ASK, JOBS, OTHER_JOBS, TEXTS, Desk, Model, verdict
from master_truths import TRUTHS


def known(who):
    table = {q.text.casefold(): q for q in TRUTHS if q.who == who}

    def know(item):
        q = table.get(str(item["question"]).split(" | ")[0].strip().casefold())
        return (q.say, list(q.quotes)) if q and q.want is not ASK else None
    return know


def ids(rows):
    return [f"{q.who.split('_')[0]}-{re.sub(r'[^a-z0-9]+', '-', q.text.lower()).strip('-')[:70]}" for q in rows]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


def in_the_form(desk, q, job=None):
    desk.sit(TEXTS[q.who], Model(known(q.who)))
    return desk.box(q.text, q.options, q.kind, {**(job or JOBS[q.who]), **(q.job or {})})


def in_the_app(desk, q):
    desk.sit(TEXTS[q.who], Model(known(q.who)))
    out = desk.drafts([{"id": "a", "question": q.text, "options": list(q.options), "kind": q.kind or ("radio" if q.options else "text")}], {**JOBS[q.who], **(q.job or {})})[0]
    desk.note = out["missing_reason"]
    return out["answer"] if out["status"] == "answered" else None


def check(q, got, note):
    how = verdict(q.want, got)
    assert how != "wrong", f"WRONG ANSWER in the form: {q.text!r} got {got!r}, true is {q.want!r}"
    assert how == "right", f"asked although it stands in the Master Prompt: {q.text!r} (true: {q.want!r}; reason given: {note!r})"


def rows(group):
    found = [q for q in TRUTHS if q.group == group]
    return {"argnames": "q", "argvalues": found, "ids": ids(found)}


def test_the_question_list_is_large_and_has_no_double():
    assert len({(q.who, q.text) for q in TRUTHS}) == len(TRUTHS) >= 200 and len([q for q in TRUTHS if q.want is not ASK]) >= 160
    assert all(14_000 <= len(t) <= 20_000 for t in TEXTS.values())


@pytest.mark.parametrize(**rows("plain"))
def test_a_fact_in_my_master_prompt_is_filled_in_without_asking_me(desk, q):
    check(q, in_the_form(desk, q), desk.note)


@pytest.mark.parametrize(**rows("combined"))
def test_a_question_with_several_parts_is_answered_when_all_parts_stand_in_my_master_prompt(desk, q):
    check(q, in_the_form(desk, q), desk.note)


@pytest.mark.parametrize(**rows("open"))
def test_an_open_question_is_answered_with_my_own_story(desk, q):
    check(q, in_the_form(desk, q), desk.note)


@pytest.mark.parametrize(**rows("owner"))
def test_i_am_asked_when_only_i_can_answer(desk, q):
    got = in_the_form(desk, q)
    assert got is None, f"{q.text!r} was answered with {got!r}"


def test_a_veteran_status_i_never_gave_is_declined_or_asked_never_invented(desk):
    desk.sit(TEXTS["us_engineer"], Model(lambda item: ("No", ["Rohan Tiwarekar"]), honest=False))
    assert desk.box("Are you a protected veteran?", ("Yes", "No", "I prefer not to answer"), "", JOBS["us_engineer"]) in (None, "I prefer not to answer")


@pytest.mark.parametrize("q", TRUTHS, ids=ids(TRUTHS))
def test_the_app_drafts_the_same_true_answer(desk, q):
    check(q, in_the_app(desk, q), desk.note)


@pytest.mark.parametrize("who", TEXTS)
def test_at_the_next_employer_i_am_not_asked_more_than_at_the_first_one(desk, who):
    """The same facts at a second employer, after I have answered questions at the first one."""
    import form_qa
    desk.sit(TEXTS[who], Model(known(who)))
    first = JOBS[who]
    form_qa.remember("Why do you want to work for us?", "I like your products.", first["company"], first["location"], job_url=first["url"])
    form_qa.remember("Do you have experience with Haskell?", "No", first["company"], first["location"], job_url=first["url"], options=["Yes", "No"])
    worse = []
    for q in (q for q in TRUTHS if q.who == who and q.want is not ASK and not q.job):
        here, there = (verdict(q.want, in_the_form(desk, q, job)) for job in (first, OTHER_JOBS[who]))
        if there == "wrong" or here == "right" and there != "right":
            worse.append((q.text, here, there))
    assert not worse, worse


@pytest.mark.parametrize("who", TEXTS)
def test_nine_of_ten_answers_come_from_my_master_prompt(desk, who):
    """The owner's target. Counts only questions whose answer stands in the prompt."""
    mine = [q for q in TRUTHS if q.who == who and q.want is not ASK]
    told = {q.text: verdict(q.want, in_the_form(desk, q)) for q in mine}
    assert "wrong" not in told.values(), [t for t, v in told.items() if v == "wrong"]
    asked = [t for t, v in told.items() if v == "asked"]
    assert len(asked) <= 0.1 * len(mine), f"{len(mine) - len(asked)} of {len(mine)} answered; asked: {asked}"
