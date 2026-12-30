"""The owner is asked one thing once: across wordings, employers and parallel jobs. Synthetic people and companies.

Threads stand in for worker processes: all shared state is in SQLite and every call opens its own connection."""
import json
import threading
import time

import pytest

import attention
import career_apply_browser
import career_apply_decide as cad
import core
import form_qa
import naukri_questions
import notify
import phone_alerts
import question_guard as guard
import review_inbox

NOTICE = "Notice period"
REWORDED = "Notice period in your current contract"  # likely the same; only the owner can say so
LIVED = "What is your favourite programming language?"
LIVED_2 = "Please state your favorite programming language"
_threads = []


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "applicant": {}, "human_help": {"enabled": True, "wait_minutes": 1, "question_grace_seconds": 0, "question_queue_seconds": 30}})
    pushed = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, *a, **k: pushed.append((title, text)) or True)
    from profile_promote import promote_to_profile  # noqa: F401 - imported before the patch below
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *a, **k: None)
    monkeypatch.setattr(form_qa, "_demote_answer", lambda *a, **k: None)
    guard._READINGS.clear()
    attention.pending()
    with form_qa._db():
        pass
    yield pushed
    guard.use_matcher()
    for t in _threads:
        t.join(20)
    _threads.clear()


def job(company, n=1, **over):
    return {"id": n, "title": "Engineer", "company": company, "location": "Pune, India", "url": f"https://jobs.example.test/{n}", **over}


def field(label, options=(), kind=None, **over):
    return {"kind": kind or ("select" if options else "text"), "label": label, "name": "", "id": "", "required": True, "value": "",
            "options": [{"text": o, "value": o} for o in options], **over}


def F(**over):
    return {"qa": {}, "skill_years": {}, **over}


def pending(question=None):
    rows = form_qa.pending()
    return rows if question is None else [r for r in rows if r["question"] == question]


def open_questions():
    return [r for r in attention.pending() if r["kind"] == "question"]


def until(check, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(.02)
    raise AssertionError("condition not met in time")


class Lane(threading.Thread):
    """One company lane: the real asking path of the form filler for one job."""

    def __init__(self, j, d, facts=None):
        super().__init__(daemon=True)
        self.job, self.d, self.facts, self.count, self.error = j, d, facts or F(), None, None
        _threads.append(self)
        self.start()

    def run(self):
        def ask_user(question, options):
            return attention.ask_value("question", self.job["company"], self.job["url"],
                                       question + (f" Options: {' / '.join(options)}" if options else ""),
                                       job=f"{self.job['title']} @ {self.job['company']}", sleep=lambda s: time.sleep(.02),
                                       location=self.job["location"])
        try:
            self.count = cad._ask_missing([self.d], self.facts, self.job, ask_user, {"left": 3})
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            self.error = exc

    def decision(self):
        self.join(25)
        assert not self.is_alive() and self.error is None, self.error
        action, value, _ = cad.decide(self.d, self.facts, self.job)
        return self.d["options"][value]["text"] if action in ("select", "choose") else value


def asked_total():
    with attention._db() as c:
        return c.execute("SELECT COUNT(*) FROM attention WHERE kind='question'").fetchone()[0]


# ---------------------------------------------------------------- what may be the same question
@pytest.mark.parametrize("a, b", [
    ("Current notice period", "Expected notice period"),
    ("Notice period in days", "Notice period in months"),
    ("How many people do you manage?", "How many people manage you?"),
    ("Name of your manager", "Name of your emergency contact"),
    ("Describe your experience with Linux", "Describe your experience with Linux and Kubernetes"),
    ("Which tools do you like?", "Which tools do you not like?"),
    ("Do you need visa sponsorship for Germany?", "Do you need visa sponsorship for France?"),
    ("Home address city", "Office address city"),
    ("I agree to the processing of my data", "I agree to the processing of my personal data"),
    ("Phone country code", "Mobile phone with country code"),
    ("Years of experience with Java", "Years of experience with JavaScript"),
    ("Are you at least 18 years old?", "Are you under 18 years old?"),
])
def test_a_different_question_is_never_offered_or_merged(a, b):
    first, second = guard.Question(a, "Acme", "Pune, India"), guard.Question(b, "Beta", "Pune, India")
    assert guard.compare(first, second) == guard.DIFFERENT == guard.compare(second, first)
    form_qa.record_unanswered(a, [], "Acme", location="Pune, India")
    form_qa.record_unanswered(b, [], "Acme", location="Pune, India")
    assert len(pending()) == 2


def test_no_matcher_can_cross_employers_countries_or_consent():
    guard.use_matcher(lambda a, b: guard.SAME)
    for question in ("Why do you want to join our company?", "I agree to the privacy policy", "Do you need visa sponsorship?",
                     "What is your current salary?", "What is your gender?"):
        for other in ("Why did you apply to our company?", "I accept the privacy policy", "Will you need sponsorship?",
                      "What is your current CTC?", "Gender"):
            assert guard.compare(guard.Question(question, "Acme", "Pune, India"), guard.Question(other, "Beta", "Berlin, Germany")) == guard.DIFFERENT


def test_a_broken_matcher_means_asking():
    def broken(a, b):
        raise RuntimeError("no")
    guard.use_matcher(broken)
    form_qa.remember(NOTICE, "15 days", "Acme")
    assert guard.suggest(REWORDED, [], "Beta") is None


def test_an_uncertain_translation_is_confirmed_never_used_alone(monkeypatch):
    monkeypatch.setattr(guard, "read", lambda q, company="", **k: guard.Reading(NOTICE, .8, False) if q == "Kündigungsfrist" else guard.Reading(q, 1.0, False))
    form_qa.remember(NOTICE, "15 days", "Acme")
    assert guard.compare(guard.Question("Kündigungsfrist", "Beta"), guard.Question(NOTICE, "Acme")) == guard.LIKELY
    assert guard.suggest("Kündigungsfrist", [], "Beta")["answer"] == "15 days"


def test_a_certain_translation_is_answered_without_asking_unless_employers_got_different_answers(monkeypatch):
    monkeypatch.setattr(guard, "read", lambda q, company="", **k: guard.Reading(NOTICE if q == "Kündigungsfrist" else q, 1.0, False))
    form_qa.remember(NOTICE, "15 days")
    facts, asker = F(), replies()
    cad._ask_missing([field("Kündigungsfrist")], facts, job("Beta", 2), asker, {"left": 3})
    assert asker.asked == []
    guard.link_answered("Kündigungsfrist", [], "Beta")
    assert cad.decide(field("Kündigungsfrist"), facts, job("Beta", 2))[:2] == ("fill", "15 days")
    with form_qa._db() as c:
        c.execute("DELETE FROM form_qa WHERE question='Kündigungsfrist'")
        c.execute("UPDATE form_qa SET answered_at='2020-01-01T00:00:00+00:00'")
    form_qa.record_unanswered("Kündigungsfrist", [], "Gamma")  # the link exists, yet that form could not use it: ask
    assert len(pending()) == 1
    guard.use_matcher(lambda a, b: guard.SAME)
    form_qa.remember(LIVED, "Python", "Acme")
    form_qa.remember("Your main programming language", "Go", "Beta")
    assert not guard.link_answered("Lieblingssprache beim Programmieren", [], "Gamma")


def test_a_row_that_waited_since_before_the_answer_is_settled_when_it_is_recognised(monkeypatch):
    form_qa.record_unanswered("Kündigungsfrist", [], "Beta")
    form_qa.remember(NOTICE, "15 days")
    with form_qa._db() as c:  # as left behind by an older version
        c.execute("UPDATE form_qa SET answer=NULL WHERE question='Kündigungsfrist'")
        c.execute("DELETE FROM question_alias")
    monkeypatch.setattr(guard, "read", lambda q, company="", **k: guard.Reading(NOTICE if q == "Kündigungsfrist" else q, 1.0, False))
    form_qa.record_unanswered("Kündigungsfrist", [], "Beta")
    assert pending() == [] and form_qa.answers("Beta")[form_qa.answer_key("Kündigungsfrist")] == "15 days"


def test_a_lane_in_another_language_is_released_too(monkeypatch):
    monkeypatch.setattr(guard, "read", lambda q, company="", **k: guard.Reading(LIVED if q.startswith("Lieblings") else q, 1.0, False))
    a = Lane(job("Acme", 1), field(LIVED))
    row = until(open_questions)[0]
    b = Lane(job("Beta", 2), field("Lieblingssprache beim Programmieren"))
    until(lambda: len(tickets()) == 2)
    attention.answer(row["id"], "Python")
    assert a.decision() == b.decision() == "Python" and asked_total() == 1


def test_a_translated_consent_is_never_offered(monkeypatch):
    monkeypatch.setattr(guard, "read", lambda q, company="", **k: guard.Reading("I agree to the privacy policy", 1.0, True))
    form_qa.remember("I agree to the privacy policy", "Accepted as shown", "Acme")
    assert guard.suggest("Ich stimme der Erklärung zu", [], "Acme") is None


# ---------------------------------------------------------------- one pending question
def test_two_jobs_waiting_for_the_same_thing_make_one_question(env):
    form_qa.record_unanswered(LIVED, [], "Acme", location="Pune, India")
    form_qa.record_unanswered(LIVED_2, [], "Beta", location="Berlin, Germany")
    [row] = pending()
    assert row["seen"] == 2 and row["also_for"] == ["beta"] and row["question"] == LIVED
    assert len(env) == 1  # one alert
    assert form_qa.save_answer(row["id"], "Python")
    for company, wording in (("Acme", LIVED), ("Beta", LIVED_2)):
        facts = F(qa=form_qa.answers(company))
        assert cad.decide(field(wording), facts, job(company))[:2] == ("fill", "Python")


def test_one_answer_is_written_in_each_forms_own_options():
    a, b = "Are you currently based in Pune?", "Are you based out of Pune?"
    form_qa.record_unanswered(a, ["Yes", "No"], "Acme")
    form_qa.record_unanswered(b, ["Tak", "Nie"], "Beta")
    [row] = pending()
    form_qa.save_answer(row["id"], "Yes")
    action, value, _ = cad.decide(field(b, ["Tak", "Nie"]), F(qa=form_qa.answers("Beta")), job("Beta"))
    assert (action, value) == ("select", 0)


def test_choices_that_cannot_carry_each_others_answer_stay_two_questions():
    form_qa.record_unanswered(LIVED, ["Python", "Go"], "Acme")
    form_qa.record_unanswered(LIVED_2, ["Rust", "Java"], "Beta")
    assert len(pending()) == 2


def test_the_waiting_job_of_the_other_employer_shows_the_shared_question_and_loses_its_hold():
    form_qa.record_unanswered(LIVED, [], "Acme")
    form_qa.record_unanswered(LIVED_2, [], "Beta")
    [row] = pending()
    assert review_inbox._matched_questions(form_qa.pending(), "Beta", "required fields not answerable")[0]["id"] == row["id"]
    assert not review_inbox._matched_questions(form_qa.pending(), "Gamma", "required fields not answerable")
    core.kv_set("apply_hold:beta", {"company": "Beta", "reason_code": "input_required", "job_id": 2})
    core.kv_set("apply_hold:gamma", {"company": "Gamma", "reason_code": "input_required", "job_id": 3})
    assert guard.release_waiting(row["id"]) == 0  # not answered yet
    form_qa.save_answer(row["id"], "Python")
    assert guard.release_waiting(row["id"]) == 1
    assert core.kv_get("apply_hold:beta") is None and core.kv_get("apply_hold:gamma") is not None


def test_a_question_answered_a_moment_ago_is_not_recorded_again():
    form_qa.remember(LIVED, "Python", "Acme")
    form_qa.record_unanswered(LIVED_2, [], "Beta")
    assert pending() == []
    with form_qa._db() as c:
        c.execute("UPDATE form_qa SET answered_at='2020-01-01T00:00:00+00:00'")
    form_qa.record_unanswered(LIVED_2, [], "Beta")  # the saved answer did not help this form: ask
    assert len(pending()) == 1


def test_duplicates_already_in_the_list_are_settled_by_one_answer():
    now = core.now_iso()
    with form_qa._db() as c:  # rows of an older version: every wording was stored on its own
        for text, company, options in ((LIVED, "Acme", []), (LIVED_2, "Beta", ["Go", "Python"]), (LIVED_2, "Gamma", ["Rust", "Java"]),
                                       ("Why do you want to join our company?", "Beta", [])):
            qkey, scope = form_qa._storage_key(text, company)
            c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                      (qkey, text, json.dumps(options), company, now, scope))
    core.kv_set("apply_hold:beta", {"company": "Beta", "reason_code": "input_required", "job_id": 2})
    row = pending(LIVED)[0]
    form_qa.save_answer(row["id"], "Python")
    assert [(r["company"], r["question"]) for r in pending()] == [("Gamma", LIVED_2), ("Beta", "Why do you want to join our company?")]
    assert form_qa.answers("Beta")[form_qa.answer_key(LIVED_2)] == "Python"
    assert guard.release_waiting(row["id"]) == 1
    form_qa.save_answer(row["id"], "Go")
    assert form_qa.answers("Beta")[form_qa.answer_key(LIVED_2)] == "Go"
    form_qa.save_answer(row["id"], "Haskell")  # Beta's list has no such choice: it is asked again when needed, not left wrong
    assert form_qa.answer_key(LIVED_2) not in form_qa.answers("Beta")


def test_the_same_wording_from_many_employers_follows_one_answer():
    with form_qa._db() as c:
        for company in ("Acme", "Beta", "Gamma"):
            qkey, scope = form_qa._storage_key(LIVED, company)
            c.execute("INSERT INTO form_qa(qkey,question,options,company,scope) VALUES(?,?,'[]',?,?)", (qkey, LIVED, company, scope))
    first = pending()[0]["id"]
    for answer in ("Python", "Go", "Пайтон"):
        form_qa.save_answer(first, answer)
        assert {q["answer"] for q in form_qa.all_questions()} == {answer} and len(form_qa.all_questions()) == 3
    form_qa.delete_question(first)
    assert form_qa.all_questions() == []


def test_deleting_a_confirmed_wording_ends_its_alias_only():
    form_qa.remember(NOTICE, "15 days")
    cad._ask_missing([field(REWORDED)], F(), job("Beta", 2), replies("Yes"), {"left": 3})
    form_qa.delete_question(next(q["id"] for q in form_qa.all_questions() if q["question"] == REWORDED))
    assert guard.aliased(REWORDED, "Gamma") is None and form_qa.answers()["notice period"] == "15 days"


def test_parallel_lanes_record_one_row(env):
    wordings = [LIVED, LIVED_2] * 6
    gate = threading.Barrier(len(wordings))
    errors = []

    def record(n, text):
        try:
            gate.wait(20)
            form_qa.record_unanswered(text, [], f"Company{n}", job_url=f"https://x.test/{n}", job_id=n + 1)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=record, args=item) for item in enumerate(wordings)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors
    [row] = pending()
    assert row["seen"] == len(wordings) and len(row["also_for"]) == len(wordings) - 1 and len(env) == 1


# ---------------------------------------------------------------- "You answered ... Use it here?"
def replies(*values):
    asked, left = [], list(values)

    def ask_user(question, options):
        asked.append((question, list(options)))
        return left.pop(0) if left else None
    ask_user.asked = asked
    return ask_user


def test_yes_uses_the_saved_answer_and_this_wording_is_never_asked_again():
    form_qa.remember(NOTICE, "15 days", "Acme")
    facts, asker = F(), replies("Yes")
    assert cad._ask_missing([field(REWORDED)], facts, job("Beta", 2), asker, {"left": 3}) == 1
    [(text, options)] = asker.asked
    assert text == f'{REWORDED} — You answered "15 days" for "Notice period". Use it here?' and options == ["Yes", "No"]
    assert cad.decide(field(REWORDED), facts, job("Beta", 2))[:2] == ("fill", "15 days")
    # Another employer, the same wording: the alias answers without any prompt.
    assert guard.aliased(REWORDED, "Gamma") == ("15 days", NOTICE)
    assert cad.decide(field(REWORDED), F(qa=form_qa.answers("Gamma")), job("Gamma", 3))[:2] == ("fill", "15 days")


def test_a_new_answer_reaches_every_confirmed_wording_and_deleting_it_removes_them():
    form_qa.remember(NOTICE, "15 days")
    cad._ask_missing([field(REWORDED)], F(), job("Beta", 2), replies("Yes"), {"left": 3})
    original = next(q for q in form_qa.all_questions() if q["question"] == NOTICE)
    form_qa.save_answer(original["id"], "30 days")
    assert {q["question"]: q["answer"] for q in form_qa.all_questions()} == {NOTICE: "30 days", REWORDED: "30 days"}
    assert guard.aliased(REWORDED, "Gamma") == ("30 days", NOTICE)
    form_qa.delete_question(original["id"])
    assert form_qa.all_questions() == [] and guard.aliased(REWORDED, "Gamma") is None


def test_editing_a_confirmed_wording_separates_it():
    form_qa.remember(NOTICE, "15 days")
    cad._ask_missing([field(REWORDED)], F(), job("Beta", 2), replies("Yes"), {"left": 3})
    copy = next(q for q in form_qa.all_questions() if q["question"] == REWORDED)
    form_qa.save_answer(copy["id"], "60 days")
    form_qa.remember(NOTICE, "30 days")
    assert {q["question"]: q["answer"] for q in form_qa.all_questions()} == {NOTICE: "30 days", REWORDED: "60 days"}
    assert guard.aliased(REWORDED, "Gamma") is None


def test_no_is_remembered_and_the_question_is_asked_plainly():
    form_qa.remember(NOTICE, "15 days")
    facts, asker = F(), replies("No", "3 months")
    cad._ask_missing([field(REWORDED)], facts, job("Beta", 2), asker, {"left": 3})
    assert [q for q, _ in asker.asked][1] == REWORDED and facts["qa"][form_qa.answer_key(REWORDED)] == "3 months"
    assert (guard.suggest(REWORDED, [], "Gamma") or {}).get("question") != NOTICE
    assert guard.rejected(REWORDED, NOTICE, "Gamma")


def test_typing_another_answer_instead_of_yes_or_no_is_taken():
    form_qa.remember(NOTICE, "15 days")
    facts, asker = F(), replies("45 days")
    assert cad._ask_missing([field(REWORDED)], facts, job("Beta", 2), asker, {"left": 3}) == 1
    assert len(asker.asked) == 1 and facts["qa"][form_qa.answer_key(REWORDED)] == "45 days" and guard.rejected(REWORDED, NOTICE)


def test_a_question_with_choices_keeps_them_and_names_the_saved_answer():
    form_qa.remember(NOTICE, "15 days")
    options = ["Immediate", "15 days", "30 days"]
    asker = replies("15 days")
    cad._ask_missing([field(REWORDED, options)], F(), job("Beta", 2), asker, {"left": 3})
    [(text, shown)] = asker.asked
    assert shown == options and text.endswith('You answered "15 days" for "Notice period".')
    assert guard.aliased(REWORDED, "Gamma", options)[0] == "15 days" and guard.aliased(REWORDED, "Gamma", ["1 month", "2 months"]) is None


@pytest.mark.parametrize("label, kind, options", [
    ("Do you have a notice period?", "text", ()), (REWORDED, "checkbox", ()), (REWORDED, "radio", ("Yes", "No")),
    (REWORDED, "radio", ("Ja", "Nein")), ("I agree to serve my notice period", "text", ())])
def test_yes_no_questions_and_statements_are_asked_directly(label, kind, options):
    form_qa.remember(NOTICE, "15 days")
    assert guard.suggest(label, options, "Beta", kind=kind) is None


def test_pending_confirmation_works_through_the_existing_api_for_old_apps():
    form_qa.remember(NOTICE, "15 days")
    form_qa.record_unanswered(REWORDED, [], "Beta")
    [stored] = pending()
    [shown] = form_qa.pending_for_display()
    assert stored["question"] == REWORDED and stored["options"] == []  # matching still sees the original
    assert shown["question"].endswith('You answered "15 days" for "Notice period". Use it here?') and shown["options"] == ["Yes", "No"]
    assert shown["original_question"] == REWORDED
    assert form_qa.save_answer(stored["id"], "No")
    [again] = form_qa.pending_for_display()
    assert again["question"] == REWORDED and again["options"] == [] and again["id"] == stored["id"]
    assert form_qa.save_answer(stored["id"], "2 months")
    assert form_qa.answers("Beta")[form_qa.answer_key(REWORDED)] == "2 months"


def test_pending_confirmation_yes_stores_the_answer_not_the_word_yes():
    form_qa.remember(NOTICE, "15 days")
    form_qa.record_unanswered(REWORDED, [], "Beta")
    form_qa.save_answer(pending()[0]["id"], "Yes")
    assert form_qa.answers("Beta")[form_qa.answer_key(REWORDED)] == "15 days" and pending() == []


def test_a_yes_to_an_answer_that_changed_meanwhile_confirms_nothing():
    form_qa.remember(NOTICE, "15 days")
    form_qa.record_unanswered(REWORDED, [], "Beta")
    form_qa.remember(NOTICE, "90 days")
    [shown] = form_qa.pending_for_display()
    assert shown["question"] == REWORDED and "suggestion" not in shown
    form_qa.save_answer(shown["id"], "Yes")
    assert guard.aliased(REWORDED, "Beta") is None and pending()[0]["answer"] is None


# ---------------------------------------------------------------- live prompts of parallel lanes
def test_one_live_answer_releases_every_lane_in_its_own_format():
    a = Lane(job("Acme", 1), field(LIVED))
    row = until(open_questions)[0]
    b = Lane(job("Beta", 2), field(LIVED_2))
    c = Lane(job("Gamma", 3), field(LIVED_2, ["Go", "Python"]))
    until(lambda: len(tickets()) == 3)
    assert attention.answer_or_remember(row["id"], "Python")["closed"]
    assert [lane.decision() for lane in (a, b, c)] == ["Python"] * 3 and asked_total() == 1


def tickets():
    with attention._db() as c:
        return c.execute("SELECT id FROM attention_queue").fetchall()


def test_lanes_starting_together_open_one_prompt():
    lanes = [Lane(job(f"Company{n}", n), field(LIVED if n % 2 else LIVED_2)) for n in range(1, 7)]
    row = until(open_questions)[0]
    until(lambda: len(tickets()) == 6)
    attention.answer(row["id"], "Python")
    assert {lane.decision() for lane in lanes} == {"Python"} and asked_total() == 1


def test_an_answer_in_the_pending_list_closes_the_open_prompt():
    form_qa.record_unanswered(LIVED, [], "Acme")
    lane = Lane(job("Acme", 1), field(LIVED))
    until(open_questions)
    form_qa.save_answer(pending()[0]["id"], "Go")
    assert lane.decision() == "Go" and open_questions() == []


def test_an_unanswered_prompt_is_not_shown_again_for_the_next_job():
    a = Lane(job("Acme", 1), field(LIVED))
    row = until(open_questions)[0]
    b = Lane(job("Beta", 2), field(LIVED_2))
    until(lambda: len(tickets()) == 2)
    attention.resolve(row["id"], "skipped")
    a.join(20), b.join(20)
    assert a.count == b.count == 0 and asked_total() == 1
    where = {"company": "Beta", "url": "https://jobs.example.test/1"}
    assert not guard.asked_unanswered(LIVED, where)  # the owner's retry of the same posting may ask
    assert not guard.asked_unanswered(LIVED, dict(where, url="x"), minutes=0)


def test_a_prompt_withdrawn_at_once_was_never_really_asked():
    rid = Lane(job("Acme", 1), field(LIVED)) and until(open_questions)[0]["id"]
    attention._abandon(rid)
    assert not guard.asked_unanswered(LIVED_2, {"company": "Beta", "url": "x"})


def test_two_lanes_missing_one_skill_share_one_prompt():
    a = Lane(job("Acme", 1), field("Years of experience with Haskell?"))
    row = until(open_questions)[0]
    b = Lane(job("Beta", 2), field("How many years of experience do you have in Haskell?", ["0-1 years", "2-4 years"]))
    until(lambda: len(tickets()) == 2)
    attention.answer(row["id"], "3")
    assert a.decision() == "3" and b.decision() == "2-4 years" and asked_total() == 1


def test_employer_questions_are_never_shared_between_lanes():
    question = "Why do you want to work for our company?"
    a, b = Lane(job("Acme", 1), field(question)), Lane(job("Beta", 2), field(question))
    first = until(open_questions)[0]
    attention.answer(first["id"], "first")
    second = until(lambda: [r for r in open_questions() if r["id"] != first["id"]])[0]
    attention.answer(second["id"], "second")
    assert {a.decision(), b.decision()} == {"first", "second"}


def test_the_answer_is_saved_even_if_the_worker_is_gone():
    with attention.question_meta(key=LIVED, where={}):
        rid = attention.request("question", "Acme", "https://x.test/1", LIVED, "Engineer @ Acme")
    assert attention.answer_or_remember(rid, "Python")["closed"]
    assert form_qa.equivalent_answer(LIVED_2, "Beta") == ("Python", LIVED)


def test_a_live_confirmation_keeps_the_saved_answer_out_of_alerts_and_translation(monkeypatch, env):
    import question_english
    sent = []
    monkeypatch.setattr(question_english, "english", lambda q, **k: sent.append(q) or "")
    form_qa.remember(NOTICE, "15 days")
    lane = Lane(job("Beta", 2), field(REWORDED))
    row = until(open_questions)[0]
    assert "15 days" in row["reason"]
    attention._notify(row["id"], {})
    assert env and not any("15 days" in part for item in env for part in item) and not any("15 days" in q for q in sent)
    page = phone_alerts.answer_form(attention.get(row["id"]), "k")
    assert 'value="Yes"' in page and 'value="No"' in page and "<textarea" in page
    assert attention.answer_or_remember(row["id"], "Yes")["closed"]
    assert lane.decision() == "15 days" and guard.aliased(REWORDED, "Gamma") == ("15 days", NOTICE)
    assert asked_total() == 1


def test_a_late_yes_is_understood_as_a_confirmation():
    form_qa.remember(NOTICE, "15 days")
    hint = guard.suggest(REWORDED, [], "Beta")
    with attention.question_meta(key=REWORDED, choices=["Yes", "No"], suggest=hint):
        rid = attention.request("question", "Beta", "https://x.test/1", guard.prompt(REWORDED, hint), "Engineer @ Beta")
    attention.resolve(rid, "expired")
    assert attention.answer_or_remember(rid, "yes")["saved_for_next_time"]
    assert form_qa.answers("Beta")[form_qa.answer_key(REWORDED)] == "15 days"


def test_a_timed_out_confirmation_records_only_the_question(monkeypatch):
    seen = {}
    monkeypatch.setattr(attention, "ask_value", lambda *a, **k: seen.update(waiting=j["_awaiting_answer"]) or None)
    j = job("Beta", 2)
    form_qa.remember(NOTICE, "15 days")
    cad._ask_missing([field(REWORDED)], F(), j, career_apply_browser.make_user_asker({}, j), {"left": 3})
    assert seen["waiting"] == REWORDED


def test_naukri_chat_waits_for_the_same_answer(monkeypatch):
    released = []

    def ask_user(question, options):
        form_qa.remember(LIVED, "Python", "Acme")  # another lane got the answer while this one was queued
        covered = attention._QUESTION_META.get()["covered"]
        released.append(covered(True))
        return attention.RELEASED
    facts, d = F(), {**field(LIVED_2), "autocomplete": "", "type": "text", "maxlength": 0, "role": ""}
    assert naukri_questions._ask_user(d, facts, job("Beta"), ask_user) and released == [True]
    assert naukri_questions._decide(d, facts, job("Beta"), None)[:2] == ("fill", "Python")


def test_old_database_gets_the_new_column_and_keeps_its_rows():
    with core.db() as c:
        c.execute("DROP TABLE form_qa")
        c.execute(form_qa._TABLE.replace(", suggest TEXT NOT NULL DEFAULT ''", ""))
        c.execute("INSERT INTO form_qa(qkey,question,options,answer) VALUES('notice period','Notice period','[]','15 days')")
    assert form_qa.all_questions()[0]["answer"] == "15 days"
    assert json.dumps(form_qa.all_questions_for_display())
