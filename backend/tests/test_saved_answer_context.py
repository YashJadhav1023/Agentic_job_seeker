"""Where a saved answer belongs: section, entry and parent question are part of its key, and older rows find their key.
Synthetic people and employers only."""
import json

import pytest

import core
import form_qa
import profile_promote
import question_guard

JOB = {"url": "https://jobs.acme.example/roles/1", "company": "Acme", "location": "Pune, India"}
OTHER = {**JOB, "url": "https://jobs.acme.example/roles/2"}


@pytest.fixture(autouse=True)
def own_db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(profile_promote, "_owner_profile_path", lambda: None)


def give(d, answer, job=JOB):
    question, context = form_qa.place(d, job)
    form_qa.remember(question, answer, job["company"], location=job["location"], job_url=job["url"], context=context)


def get(d, job=JOB):
    return form_qa.saved({"qa": form_qa.answers(job["company"], location=job["location"])}, d, job)


REFERENCE = {"label": "Name", "section": "Reference 1", "entry": 1}


def test_the_same_label_in_two_sections_keeps_two_answers():
    second = {**REFERENCE, "section": "Reference 2", "entry": 2}
    give(REFERENCE, "Ravi Nair")
    assert get(second) is None and get({"label": "Name"}) is None and get({"label": "Name", "section": "Emergency contact"}) is None
    give(second, "Meera Das")
    assert (get(REFERENCE), get(second)) == ("Ravi Nair", "Meera Das")


def test_a_label_that_stands_alone_is_reused_whatever_heading_it_has():
    give({"label": "What is your notice period?", "section": "Additional questions"}, "30 days")
    assert get({"label": "What is your notice period?"}) == get({"label": "What is your notice period?", "section": "Screening"}) == "30 days"


@pytest.mark.parametrize("label", ["Please specify", "Other", "Comments", "If yes, please give details"])
def test_an_unclear_label_is_used_for_its_own_posting_only(label):
    give({"label": label}, "Kafka")
    assert get({"label": label}) == "Kafka"  # the retry of the same application
    assert get({"label": label}, OTHER) is None
    assert form_qa.saved({"qa": form_qa.answers("Acme", location="Pune, India")}, label) is None


def test_a_label_that_was_cut_is_used_for_its_own_posting_only():
    label = "I confirm that I have read the notice about how my data is used and that " + "every part of it is clear to me and " * 9
    give({"label": label + "I agree to share it"}, "Yes")
    assert get({"label": label + "I agree to share it"}) == "Yes" and get({"label": label + "I refuse to share it"}, OTHER) is None


def test_the_parent_question_belongs_to_a_follow_up():
    visa, health = ({"label": "Please specify", "parent": p} for p in ("Do you need a visa?", "Do you have allergies?"))
    give(visa, "Blue Card")
    assert get(visa) == "Blue Card" and get(health) is None


def test_the_phone_label_and_the_descriptor_are_one_question():
    give(REFERENCE, "Ravi Nair")
    assert get({"label": "Reference 1 > Name"}) == "Ravi Nair"
    assert form_qa.answer_key("Personal details > Email") == form_qa.answer_key("Email")
    assert form_qa.answer_key("Do you have > 5 years with Go?") == "do you have gt 5 years with go"


def test_an_old_row_with_an_unclear_label_stays_but_is_never_filled():
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,answer,company,scope,answered_at,options) VALUES('please specify\x1facme','Please specify','Kafka','Acme','acme','2026-01-01','[]')")
    assert get({"label": "Please specify"}) is None and "please specify" not in form_qa.answers("Acme")
    assert [q["answer"] for q in form_qa.all_questions()] == ["Kafka"]
    assert form_qa.verified_additions("Acme") == [] and form_qa.equivalent_answer("Please specify", "Acme") is None


def test_an_answer_in_a_section_never_becomes_a_fact_or_another_answer(monkeypatch):
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *a: pytest.fail("promoted"))
    monkeypatch.setattr(form_qa, "_index_answer", lambda *a: pytest.fail("indexed"))
    give({"label": "Phone number", "section": "Emergency contact"}, "+91 90000 00001")
    assert form_qa.equivalent_answer("Phone", "Acme") is None and form_qa.verified_additions("Acme") == []


def test_the_owner_answers_a_section_question_in_the_app():
    form_qa.record_unanswered("Reference 1 > Name", [], "Acme", location="Pune", job_url=JOB["url"])
    form_qa.record_unanswered("Reference 2 > Name", [], "Acme", location="Pune", job_url=JOB["url"])
    waiting = {q["question"]: q["id"] for q in form_qa.pending()}
    assert set(waiting) == {"Reference 1 > Name", "Reference 2 > Name"}
    form_qa.save_answer(waiting["Reference 2 > Name"], "Meera Das")
    assert get(REFERENCE) is None and get({**REFERENCE, "section": "Reference 2", "entry": 2}) == "Meera Das"


def test_two_unclear_boxes_are_never_one_question():
    here = {"company": "Acme", "location": "Pune"}
    same = lambda a, b: question_guard.compare(question_guard.Question(a, **here), question_guard.Question(b, **here))
    assert same("Please specify", "Please specify") == question_guard.DIFFERENT
    assert same("Reference 1 > Name", "Reference 2 > Name") == same("Reference 1 > Name", "Name") == question_guard.DIFFERENT
    assert same("Reference 1 > Name", "Reference 1 > Name") == question_guard.SAME


def test_an_option_is_found_under_the_prompt_of_its_group():
    form_qa.remember("Debian", "Yes", "Acme", group="Which systems have you used?")
    F = {"qa": form_qa.answers("Acme"), "qa_context": form_qa.answer_contexts("Acme")}
    assert form_qa.saved(F, {"label": "Debian", "kind": "checkbox", "group": "Which systems have you used?"}, JOB) == "Yes"
    assert form_qa.saved(F, {"label": "Debian", "kind": "checkbox", "group": "Which systems do you want to learn?"}, JOB) is None


def test_keep_is_found_again_in_this_form():
    F = {}
    form_qa.keep(F, REFERENCE, "Ravi Nair", JOB)
    form_qa.keep(F, {"label": "Please specify"}, "Kafka")
    assert form_qa.saved(F, REFERENCE, JOB) == "Ravi Nair" and form_qa.saved(F, {"label": "Please specify"}) == "Kafka"


# ---------------------------------------------------------------- rows of older versions
def old_row(qkey, question, answer, at, scope="acme", seen=1):
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,answer,company,scope,answered_at,options,seen) VALUES(?,?,?,?,?,?,'[]',?)",
                  (qkey, question, answer, "Acme", scope, at, seen))


def tidy():
    form_qa._TIDIED.clear()
    with form_qa._db() as c:
        return c.execute("SELECT * FROM form_qa ORDER BY id").fetchall()


def test_two_rows_of_one_question_become_one_and_the_newest_answer_stays():
    question = "Do you own a laptop that costs more than € 500?"
    old_row("do you own a laptop that costs more than 500\x1facme", question, "No", "2026-03-01", seen=2)
    old_row(form_qa.answer_key(question) + "\x1facme", question, "Yes", "2026-01-01", seen=3)
    with form_qa._db() as c:
        c.execute("INSERT INTO question_waiter(qkey,company) VALUES('do you own a laptop that costs more than 500\x1facme','Beta')")
    row, = tidy()
    assert (row["answer"], row["seen"], row["qkey"]) == ("No", 5, form_qa.answer_key(question) + "\x1facme")
    with form_qa._db() as c:
        assert [w["qkey"] for w in c.execute("SELECT qkey FROM question_waiter")] == [row["qkey"]]
        kept, = c.execute("SELECT row FROM form_qa_merged").fetchall()
    assert json.loads(kept["row"])["answer"] == "Yes"
    form_qa.delete_question(row["id"])
    assert form_qa.answers("Acme") == {}  # the older answer does not come back


def test_an_answered_row_beats_a_waiting_one_and_a_second_start_changes_nothing():
    question = "Is your budget > 5000?"
    old_row("is your budget 5000\x1facme", question, "Yes", "2026-01-01")
    old_row(form_qa.answer_key(question) + "\x1facme", question, None, None)
    first = [tuple(r) for r in tidy()]
    assert len(first) == 1 and form_qa.pending() == [] and [tuple(r) for r in tidy()] == first


def test_the_promoted_profile_value_follows_its_answer():
    question = "Is your budget > 5000?"
    core.kv_set("profile_promotion:x.y", [{"id": "1", "qkey": "is your budget 5000\x1facme", "new": 1}])
    old_row("is your budget 5000\x1facme", question, "Yes", "2026-01-01")
    tidy()
    assert core.kv_get("profile_promotion:x.y")[0]["qkey"] == form_qa.answer_key(question) + "\x1facme"


def test_total_years_saved_as_a_skill_become_total_years():
    old_row("skill experience years:what is your total work", "Skill experience years: what is your total work", "3", "2026-01-01", scope="")
    old_row("skill experience years:docker", "Skill experience years: docker", "2", "2026-01-01", scope="")
    tidy()
    found = form_qa.answers("Beta")
    assert found[form_qa.answer_key("What is your total work experience in years?")] == "3" and found["skill experience years:docker"] == "2"
    assert "skill experience years:what is your total work" not in found
