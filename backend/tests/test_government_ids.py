"""A PAN, Aadhaar, passport or other government id goes into the one form it was typed for. It is never saved, used again,
shown to a model or repeated in alerts and lists, also not one that an older version stored. All numbers are invented."""
import json
import logging
import threading
import time

import pytest

import attention
import career_apply_decide as decide_mod
import core
import form_qa
import llm
import master_profile_qa as mpq

AADHAAR = "299941057053"  # invented, with a correct check digit
IDS = [("PAN Card Number", "ABCDE1234F"), ("Aadhaar number", AADHAAR), ("Passport number", "Z7654321"), ("Voter ID number", "XYZ7654321"),
       ("Social Security Number", "987-65-4321"), ("UAN number", "100987654321"), ("Applicant details > PAN number", "PQRSX9876K"),
       ("ID proof details", "PAN is ABCDE1234F"), ("Enter PAN as per Income tax records (mandatory)", "ABCDE1234F")]
JOB = {"id": 7, "title": "SRE", "company": "Acme Sample", "location": "Pune, India", "url": "https://jobs.example.com/acme/1"}
PROFILE = {"applicant": {"name": "Asha Sample", "email": "asha@example.com"}, "human_help": {"enabled": True, "question_grace_seconds": 0}}


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    pushed = []
    import notify
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setenv("JOBHUB_PROFILE", str(tmp_path / "profile.yaml"))
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    monkeypatch.setattr(core, "load_profile", lambda *a, **k: json.loads(json.dumps(PROFILE)))
    monkeypatch.setattr(notify, "push", lambda *a, **k: pushed.append((a, {x: y for x, y in k.items() if x != "sent"})) or True)
    return pushed


def on_disk(number: str) -> bool:
    """Does the number stand anywhere in the database: tables, deleted pages, write-ahead log?"""
    with core.db() as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return any(number.encode() in p.read_bytes() for p in core.DB_PATH.parent.glob("hub.db*"))


def ask(question, options=(), job=JOB, **meta):
    with attention.question_meta(key=question, choices=list(options), **meta):
        return attention.ask_value("question", job["company"], job["url"], question, job=f"{job['title']} @ {job['company']}", profile=PROFILE,
                                   location=job["location"], sleep=lambda s: time.sleep(min(s, .05)))


def reply_when_asked(value, found=None):
    """The owner in the app: waits for the live question, answers it."""
    def run():
        for _ in range(200):
            if rows := attention.pending():
                if found is not None:
                    found.append(rows[0])
                attention.answer_or_remember(rows[0]["id"], value)
                return
            time.sleep(.03)
    t = threading.Thread(target=run)
    t.start()
    return t


def expired(question, job=JOB):
    with attention.question_meta(key=question):
        rid = attention.request("question", job["company"], job["url"], question, job=f"{job['title']} @ {job['company']}", profile=PROFILE, location=job["location"])
    attention.resolve(rid, "expired")
    return rid


def store_as_before(question, answer, company="Acme Sample", scope=None):
    """A row as the version without this rule wrote it."""
    k, found = form_qa._storage_key(question, company, "Pune, India")
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,options,answer,company,asked_at,answered_at,scope) VALUES(?,?,?,?,?,?,?,?)",
                  (k if scope is None else form_qa.answer_key(question), question, "[]", answer, company, "2026-12-01T10:00:00+05:30", "2026-12-01T10:05:00+05:30",
                   found if scope is None else scope))


@pytest.mark.parametrize("question,number", IDS)
def test_a_live_answer_reaches_the_form_and_is_saved_nowhere(question, number, caplog):
    form_qa.record_unanswered(question, [], "Acme Sample", location=JOB["location"], job_url=JOB["url"])  # it waited from an earlier run
    with caplog.at_level(logging.DEBUG):
        t = reply_when_asked(number)
        assert ask(question) == number
        t.join()
    assert form_qa.answers("Acme Sample", location="Pune, India") == {} and form_qa.pending() == []
    assert not on_disk(number) and number not in caplog.text
    assert not attention._take_once(question, JOB["company"], "", JOB["location"], JOB["url"])  # and it is not handed out again


@pytest.mark.parametrize("question,number", IDS)
def test_a_late_answer_goes_into_that_form_once(question, number, setup):
    res = attention.answer_or_remember(expired(question), number)
    assert res["saved_for_next_time"] and res["once"] and number not in json.dumps(res)
    assert form_qa.answers("Acme Sample", location="Pune, India") == {}
    other = dict(JOB, company="Beta Sample", url="https://jobs.example.com/beta/9")
    assert form_qa.take_once(question, other["company"], other["location"], other["url"]) is None
    assert form_qa.given_once(question, JOB["company"], JOB["location"], JOB["url"]).startswith("given once")
    shown = len(setup)
    assert ask(question) == number and len(setup) == shown  # the form is opened again: no second question to the owner
    assert not on_disk(number)
    t = reply_when_asked("another reply")
    assert ask(question) == "another reply"  # the next form asks him
    t.join()


@pytest.mark.parametrize("question,number", IDS)
def test_an_answer_from_the_question_list_goes_into_that_form_once(question, number):
    form_qa.record_unanswered(question, [], "Acme Sample", location=JOB["location"], job_url=JOB["url"])
    row = form_qa.pending()[0]
    assert form_qa.save_answer(row["id"], number)
    assert form_qa.pending() == [] and number not in json.dumps([form_qa.all_questions(), form_qa.all_questions_for_display()])
    assert form_qa.all_questions_for_display()[0]["answer"] == form_qa.GIVEN_ONCE
    with pytest.raises(ValueError):
        form_qa.save_answer(row["id"], form_qa.GIVEN_ONCE)
    with form_qa._db() as c:
        assert not c.execute("SELECT 1 FROM form_qa WHERE answer<>''").fetchone()
    assert ask(question) == number
    assert form_qa.take_once(question, "Acme Sample", JOB["location"], JOB["url"]) is None and not on_disk(number)


def test_an_answer_in_the_list_reaches_a_form_that_is_waiting_now():
    form_qa.record_unanswered("PAN Card Number", [], "Acme Sample", location=JOB["location"], job_url=JOB["url"])
    qid = form_qa.pending()[0]["id"]

    def owner():
        while not attention.pending():
            time.sleep(.03)
        form_qa.save_answer(qid, "ABCDE1234F")
    t = threading.Thread(target=owner)
    t.start()
    assert ask("PAN Card Number") == "ABCDE1234F"
    t.join()
    assert attention.pending() == [] and not on_disk("ABCDE1234F")


def test_the_form_filler_gets_the_late_number_and_writes_it_into_its_own_field():
    d = {"i": 0, "kind": "text", "label": "PAN Card Number", "name": "", "required": True, "need": "yes", "options": []}
    attention.answer_or_remember(expired("PAN Card Number"), "ABCDE1234F")

    def ask_user(question, options):
        return attention.ask_value("question", JOB["company"], JOB["url"], question, job="SRE @ Acme Sample", profile=PROFILE, location=JOB["location"])
    F = {"qa": {}, "qa_context": {}}
    assert decide_mod._ask_missing([d], F, JOB, ask_user, {"left": 5}) == 1
    assert decide_mod.decide(d, F, JOB)[:2] == ("fill", "ABCDE1234F")
    assert decide_mod.decide(d, {"qa": {}, "qa_context": {}}, JOB)[0] == "unresolved"
    assert not on_disk("ABCDE1234F")


def test_several_questions_together():
    attention.answer_or_remember(expired("PAN Card Number"), "ABCDE1234F")
    t = reply_when_asked("Blue")
    out = attention.ask_values(JOB["company"], JOB["url"], [{"reason": q, "meta": {"key": q}} for q in ("PAN Card Number", "What is your favourite colour?")],
                               job="SRE @ Acme Sample", profile=PROFILE, location=JOB["location"], sleep=lambda s: time.sleep(min(s, .05)))
    t.join()
    assert out == ["ABCDE1234F", "Blue"]


def test_a_number_nobody_reads_is_removed_and_waits_for_its_form():
    with attention.question_meta(key="Aadhaar number"):
        rid = attention.request("question", JOB["company"], JOB["url"], "Aadhaar number", job="SRE @ Acme Sample", profile=PROFILE, location=JOB["location"], run_id="r1")
    assert attention.answer(rid, AADHAAR)  # the worker stops before it reads the answer
    attention.expire_run_requests("r1")
    assert attention.get(rid)["value"] is None
    assert ask("Aadhaar number") == AADHAAR
    with attention.question_meta(key="Aadhaar number"):
        rid = attention.request("question", JOB["company"], JOB["url"], "Aadhaar number", job="SRE @ Acme Sample", profile=PROFILE, location=JOB["location"])
    attention.answer(rid, AADHAAR)
    with attention._db() as c:
        c.execute("UPDATE attention SET resolved_at='2026-01-01T00:00:00+05:30' WHERE id=?", (rid,))
    attention.notify_pending()  # the server's regular look
    assert attention.get(rid)["value"] is None
    with form_qa._once_db() as c:
        c.execute("UPDATE form_once SET expires=1")
    attention.notify_pending()
    assert not on_disk(AADHAAR)


def test_an_own_answer_without_a_form_is_refused():
    from fastapi.testclient import TestClient
    import api
    client = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})
    for question, number in IDS:
        r = client.post("/api/v1/form-questions/custom", json={"question": question, "answer": number})
        assert r.status_code == 422 and number not in r.text, question
        with pytest.raises(ValueError) as e:
            form_qa.remember(question, number)
        assert number not in str(e.value)
    form_qa.record_unanswered("PAN Card Number", [], "Acme Sample", job_url=JOB["url"])
    r = client.post("/api/v1/form-questions/answer", json={"id": form_qa.pending()[0]["id"], "answer": "ABCDE1234F"})
    assert r.status_code == 200 and r.json()["saved"] is True and "ABCDE1234F" not in r.text + client.get("/api/v1/form-questions?all=true").text
    assert not form_qa.answers("Acme Sample")


@pytest.mark.parametrize("question,number", IDS)
def test_a_number_stored_by_the_old_version_is_ignored_but_kept(question, number, monkeypatch):
    store_as_before(question, number)
    store_as_before(question + " ", number, company="", scope="") if ">" not in question else None
    where = {"company": "Acme Sample", "location": "Pune, India"}
    assert form_qa.answers(**where) == {} and form_qa.verified_additions(**where) == [] and form_qa.verified_additions(global_only=True) == []
    assert form_qa._saved_rows() == [] and form_qa.equivalent_answer(question, "Acme Sample", location="Pune, India") is None
    assert form_qa.semantic_match(question, "Acme Sample", allow_model=True) is None
    from master_profile_draft import reusable_answers
    import question_guard
    assert reusable_answers() == [] and question_guard.suggest(question, [], "Beta Sample") is None
    assert number not in json.dumps([form_qa.all_questions(), form_qa.all_questions_for_display(), form_qa.pending_for_display(), form_qa.stored_ids()])
    assert form_qa.stored_ids() and not form_qa.pending()
    form_qa.record_unanswered(question, [], "Acme Sample", location="Pune, India", job_url=JOB["url"])
    assert [q["answer"] for q in form_qa.pending()] == [None]  # asked again although a row has a value
    with form_qa._db() as c:
        assert c.execute("SELECT COUNT(*) FROM form_qa WHERE answer=?", (number,)).fetchone()[0] == len(form_qa.stored_ids())


def test_no_model_sees_a_number(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda prompt, c=None, **k: sent.append(prompt) or {"answers": []})
    for question, number in IDS:
        store_as_before(question, number)
    master = f"AWS DevOps Engineer. I moved 4 services to EKS.\nPAN: ABCDE1234F\nAadhaar no. {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}\nPassport number: Z7654321\nSSN 987-65-4321\nAWS: 3 years"
    questions = [{"id": str(i), "question": q, "kind": "text"} for i, (q, _) in enumerate(IDS[:7])]
    got = mpq.answer_questions([*questions, {"id": "p", "question": "Describe a project you are proud of", "kind": "textarea"}],
                               profile=dict(PROFILE, llm={}), master_prompt=master, job=JOB, cfg={"model": "x"})
    assert all(a["status"] == "needs_user" and not a["answer"] for a in got[:7]) and sent
    assert "AWS: 3 years" in sent[0] and "4 services to EKS" in sent[0]
    assert "Describe a project" in sent[0] and "PAN Card Number" not in sent[0]
    sent.append(mpq.build_enhance_prompt(profile=PROFILE, brief=master, resume_text=master, additions=[{"question": "PAN", "answer": "ABCDE1234F"}],
                                         saved=[{"question": "Passport number", "answer": "Z7654321"}]))
    numbers = {n for _, n in IDS} | {"Z7654321", f"{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}"}
    assert not [n for n in numbers for text in sent if n in text]
    import answer_proof
    from question_meaning import understand
    assert not [q for q, _ in IDS[:7] if answer_proof.may_ask_model(understand({"label": q, "kind": "text"}), "text")]


def test_alerts_do_not_repeat_the_number_in_the_box(setup):
    with attention.question_meta(key="PAN Card Number | now: ABCDE1234F"):
        rid = attention.request("question", JOB["company"], JOB["url"], "PAN Card Number | now: ABCDE1234F", job="SRE @ Acme Sample", profile=PROFILE)
    form_qa.record_unanswered("PAN Card Number | now: ABCDE1234F", [], "Acme Sample", job_url=JOB["url"])
    assert setup and "ABCDE1234F" not in repr(setup) + json.dumps([attention.get(rid), attention.pending(), form_qa.pending()], default=str)
    attention.answer(rid, "ABCDE1234F")
    assert len(setup) == 2


def test_two_employers_never_share_one_waiting_question():
    for company in ("Acme Sample", "Beta Sample"):
        form_qa.record_unanswered("PAN Card Number", [], company, job_url=f"https://jobs.example.com/{company[:4]}")
    assert sorted(q["company"] for q in form_qa.pending()) == ["Acme Sample", "Beta Sample"]


@pytest.mark.parametrize("question,answer", [("Notice period", "30 days"), ("Mobile number", "+91 98765 43210"), ("Mobile", "919876543210"), ("What is your favourite tool?", "Terraform since 2019"),
                                             ("Do you have a valid passport?", "Yes"), ("Full name (as per Aadhaar)", "Asha Sample"), ("Expected CTC", "1800000"), ("Candidate's email ID", "asha12345@example.com"),
                                             ("How many PAN India rollouts did you lead?", "12")])
def test_ordinary_answers_are_saved_as_before(question, answer):
    form_qa.remember(question, answer, "Acme Sample", location="Pune, India", job_url=JOB["url"])
    assert answer in form_qa.answers("Acme Sample", location="Pune, India").values()
    assert form_qa.without_ids(f"{question}: {answer}") == f"{question}: {answer}"


@pytest.mark.parametrize("label", ["Enter PAN as per Income tax records (mandatory)", "ID number", "Document number", "Document no.", "SIN", "Passport details", "NIE",
                                   "Tax ID", "National ID / Passport No", "PAN card no as per records *"])
def test_a_bare_label_of_a_document_number_is_never_saved_or_reused(label):
    assert form_qa.owner_only(label)
    form_qa.remember(label, "ABCDE1234F", "Acme Sample", "Pune, India")
    assert not on_disk("ABCDE1234F") and form_qa.saved({"qa": {form_qa.answer_key(label): "ABCDE1234F"}}, label) is None


@pytest.mark.parametrize("label", ["Employee ID", "User ID", "Email ID", "Candidate ID", "Company ID number", "Are you open to work pan India?", "Do you have a valid passport?",
                                   "Mobile number linked to Aadhaar", "Notice period (days)", "Nie", "Document type"])
def test_a_label_that_only_looks_like_one_is_still_remembered(label):
    assert not form_qa.owner_only(label)
