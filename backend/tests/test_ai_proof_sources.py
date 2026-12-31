"""Where every answer came from is kept without the answer, and its shares can be read by the app. Invented people only."""
import json
import re

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

import answer_sources
import core
import form_qa
import llm
import master_profile_qa as mpq
from ai_proof_people import YN, person
from career_apply_decide import _once_key, decide
from career_apply_fields import facts
from test_confusing_questions import field

JOB = {"id": 7, "company": "Fernmoor Labs", "title": "Nurse", "location": "Leipzig, Germany"}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "sources.db")
    monkeypatch.setattr(mpq, "_read_resume_safe", lambda *_: "")


def box(question, options=()):
    return field({"question": question, "options": list(options), "kind": "radio" if options else "text"})


PROFILE = {"applicant": {"name": "Lena Vogt", "email": "lena@example.org", "location": {"city": "Leipzig", "country": "Germany"}, "requires_sponsorship": False,
                         "work_authorization": True, "master_prompt": "Notice period: 2 months\nAWS: 3 years\nCurrent job title: Nurse"},
           "answer_rules": {"notice_takes_next_longer_option": True}, "compensation": {}}


def source_of(question, options=(), F=None, note=None, ask=None):
    F, d = F or facts(PROFILE), box(question, options)
    act, _, said = decide(d, F, JOB, ask)
    assert act != "unresolved", (question, said)
    return answer_sources.classify(d, F, JOB, note or said, ask)


def test_each_store_is_told_apart():
    assert source_of("City") == "profile"
    assert source_of("Notice period in days") == "master_prompt" and source_of("Years of experience with AWS") == "master_prompt" and source_of("Current job title") == "master_prompt"
    assert source_of("What is your notice period?", ["30 days", "90 days"]) == "rule"
    assert source_of("City", note="saved answer") == "saved_answer" and source_of("City", note="llm") == "ai"


def test_what_he_typed_for_this_form_is_his():
    F, d = facts(PROFILE), box("City")
    F["_only_here"] = {_once_key(d): "Dresden"}
    assert answer_sources.classify(d, F, JOB, "saved answer") == "owner"


def test_the_shares_add_up_and_hold_no_question_and_no_answer():
    for question, source in (("City", "profile"), ("Notice period", "master_prompt"), ("Why do you want this job?", "ai"), ("Shoe size of the candidate", "owner"), ("City", "saved_answer")):
        answer_sources.record(box(question), "fill", source, JOB)
    answer_sources.record(box("Not filled"), "skip", "ai", JOB)
    answer_sources.record(box("City"), "fill", "profile", {**JOB, "id": 8})
    got = answer_sources.shares()
    assert (got["total"], got["jobs"]) == (5, 2)
    assert {s["source"]: s["count"] for s in got["sources"]} == {"profile": 1, "saved_answer": 1, "rule": 0, "master_prompt": 1, "ai": 1, "owner": 1}
    assert sum(s["percent"] for s in got["sources"]) == pytest.approx(100) and got["asked_most"][0]["count"] == 1
    with core.db() as c:
        kept = json.dumps([tuple(r) for r in c.execute("SELECT * FROM answer_source")])
    assert not re.search(r"shoe|leipzig|fernmoor|why do you", kept, re.I)


def test_a_filled_box_is_recorded_with_its_note():
    F = facts(PROFILE)
    for question, said_by in (("City", ("city", "")), ("Notice period in days", ("notice period", "")), ("Why do you want this job?", ("llm", "ai")), ("Do you use AWS?", ("llm", "master_prompt")), ("Left alone", None)):
        d = {**box(question), **({"said_by": said_by} if said_by else {})}
        answer_sources.filled(d, "fill", F, JOB)
    answer_sources.filled(box("A file"), "upload", F, JOB)
    assert {s["source"]: s["count"] for s in answer_sources.shares()["sources"]} == {"profile": 2, "saved_answer": 0, "rule": 0, "master_prompt": 2, "ai": 1, "owner": 0}


def test_his_saved_answer_that_does_not_fit_is_not_replaced_by_a_model(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *_: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: pytest.fail("his own answer comes first"))
    form_qa.remember("Do you have experience with web frameworks such as FastAPI or Django?", "Only in private projects", "Fernmoor Labs")
    got, = mpq.answer_questions([{"question": "Do you have experience with web frameworks such as FastAPI or Django?", "options": YN}], profile=person(), job=JOB, cfg={})
    assert got["status"] == "needs_user"


def test_rows_older_than_thirty_days_are_deleted():
    answer_sources.record(box("City"), "fill", "profile", JOB)
    with core.db() as c:
        c.execute("UPDATE answer_source SET at='2020-01-01T00:00:00'")
    answer_sources.record(box("State"), "fill", "profile", JOB)
    assert answer_sources.shares()["total"] == 1


def test_a_broken_store_never_stops_an_application(monkeypatch):
    monkeypatch.setattr(core, "db", lambda: (_ for _ in ()).throw(OSError("disk")))
    answer_sources.record(box("City"), "fill", "profile", JOB)


def test_every_reply_of_the_ai_path_names_its_source(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *_: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"answers": [{"id": "ai", "status": "answered", "mode": "direct", "answer": "Yes", "confidence": .95, "source_quote": "Wrote runbooks for on-call incidents"}]})
    form_qa.remember("Years of experience with SQL", "2", "Fernmoor Labs")
    got = mpq.answer_questions([{"id": "ai", "question": "Have you written runbooks?", "options": YN}, {"id": "mp", "question": "Years of experience with Terraform"},
                                {"id": "own", "question": "Years of experience with SQL"}, {"id": "no", "question": "What is your passport number?"}], profile=person(), job=JOB, cfg={})
    assert {r["id"]: r["source"] for r in got} == {"ai": "ai", "mp": "master_prompt", "own": "saved_answer", "no": ""}


def test_the_app_reads_the_shares_only_when_signed_in():
    app = FastAPI()

    def signed_in(key: str = ""):
        if key != "test":
            raise HTTPException(401)
    answer_sources.routes(app, [Depends(signed_in)])
    client = TestClient(app)
    assert client.get("/api/v1/answer-sources").status_code == 401
    assert client.get("/api/v1/answer-sources?key=test&days=7").json()["days"] == 7
    assert client.get("/api/v1/answer-sources?key=test&days=31").status_code == 422
