"""R12 Batch B TDD tests: Bug 4 (FCM on needs_review/requires_input), Bug 10 (Greenhouse options + hold release + truncation), Bug 1 (task_id + needs_answer in outcomes)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import ats
import career_apply as ca
import career_apply_browser as cb
import core
import form_qa
import notify
import review_inbox
import selected_apply
from api import create_app
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    with core.db():
        pass
    yield tmp_path


def test_bug1_outcomes_include_task_id_and_needs_answer():
    with core.db() as c:
        c.execute(
            "INSERT INTO runs(id,kind,dry_run,started,log) VALUES(?,?,?,?,?)",
            ("run-1", "apply", 0, "2026-12-21T00:00:00Z", "r.log"),
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,status) VALUES(1,'career','https://ex.com/1','Role 1','Acme','scored')"
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,status) VALUES(2,'career','https://ex.com/2','Role 2','Beta','scored')"
        )
        c.execute(
            "INSERT INTO application_tasks(id,batch_id,run_id,job_id,method,target_url,dry_run,state,previous_status,result,created_at,updated_at) "
            "VALUES(101,'b-1','run-1',1,'career','https://ex.com/1',0,'requires_input','scored',?, 't','t')",
            (json.dumps({"status": "unresolved", "reason_code": "ats_unanswered", "reason": "needs answers"}),),
        )
        c.execute(
            "INSERT INTO application_tasks(id,batch_id,run_id,job_id,method,target_url,dry_run,state,previous_status,result,created_at,updated_at) "
            "VALUES(102,'b-1','run-1',2,'career','https://ex.com/2',0,'error','scored',?, 't','t')",
            (json.dumps({"status": "error", "reason_code": "access_denied", "reason": "403 Forbidden"}),),
        )
    outcomes = core.application_outcomes("run-1")
    by_id = {o["job_id"]: o for o in outcomes}
    assert by_id[1]["task_id"] == 101
    assert by_id[1]["needs_answer"] is True
    assert by_id[2]["task_id"] == 102
    assert by_id[2]["needs_answer"] is False


def test_bug4_live_requires_input_sends_dedup_nonfatal_fcm(monkeypatch, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nok\n")
    with core.db() as c:
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,status,score) VALUES(11,'career','https://job-boards.greenhouse.io/acme/jobs/11','SRE','Acme','scored',90)"
        )
    prof = {
        "applicant": {"name": "Asha Rao", "email": "asha@example.test", "phone": "+919876543210", "resume_path": str(pdf)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"confirmed_by_user": True, "dry_run_default": False},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
        "cooldowns": {"delay_between_actions_sec": 0},
    }
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(core, "spawn", lambda *a, **k: {"run_id": "run-bug4"})
    monkeypatch.setattr(ca, "facts", lambda *a, **k: {"name": "Asha Rao"})
    monkeypatch.setattr(ca, "record", lambda *a, **k: None)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    calls = []

    def fake_fcm(title, text, kind="alert", job_id=""):
        calls.append((title, text, kind, job_id))
        if len(calls) == 1:
            raise RuntimeError("fcm offline")
        return True

    def execute(*_a, **_kw):
        return {"status": "unresolved", "reason_code": "ats_unanswered",
                "reason": "required Greenhouse fields not answerable: Ethnicity", "submission_attempted": False}

    monkeypatch.setattr(notify, "fcm", fake_fcm)
    enq = selected_apply.enqueue(prof, [11], dry=False)
    assert "task_id" in enq, enq
    out = selected_apply.run(enq["task_id"], profile=prof, execute=execute, emit=lambda *a, **kw: None)
    assert out["needs_review"] == 1
    assert len(calls) == 1, json.dumps(out["results"])
    assert calls[0][2] == "question"
    assert str(calls[0][3]) == "11"


def test_bug10_greenhouse_collects_options_and_affirmative_match(monkeypatch):
    # Verify record_unanswered updates previously-empty options cleanly
    form_qa.record_unanswered("Please indicate your race or ethnicity", [], "Canonical")
    pending = form_qa.pending()
    assert pending[0]["options"] == []

    form_qa.record_unanswered(
        "Please indicate your race or ethnicity",
        ["Asian", "White", "Prefer not to say"],
        "Canonical",
    )
    pending2 = form_qa.pending()
    assert pending2[0]["options"] == ["Asian", "White", "Prefer not to say"]

    # Verify long question > 60 chars truncated in reason still matches review_inbox _questions_for
    long_q = "During this application process I agree to use only my own work and not submit plagiarized material"
    form_qa.record_unanswered(long_q, ["Acknowledge/Confirm"], "Canonical")
    all_rows = form_qa.pending()
    matched = review_inbox._questions_for(
        all_rows,
        "Canonical",
        f"required Greenhouse fields not answerable: {long_q[:60]}",
        need="answer",
        all_rows=all_rows,
    )
    assert any(q["question"].startswith("During this application") and q["options"] == ["Acknowledge/Confirm"] for q in matched)

    # Verify affirmative answer "Yes I agree" matches Greenhouse "Acknowledge/Confirm" and skips negated option
    idx = ats._module("greenhouse")._answer_desc(
        {"label": long_q, "required": True},
        [{"text": "I do not agree", "value": "0"}, {"text": "Acknowledge/Confirm", "value": "1"}],
        {"qa": {form_qa.answer_key(long_q): "Yes I agree"}},
        {"company": "Canonical"},
        None,
    )
    assert idx == 1


def test_bug10_answering_question_releases_matching_company_hold(monkeypatch):
    tok = "t" * 32
    monkeypatch.setenv("JOBHUB_API_TOKEN", tok)
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Asha"}})
    form_qa.record_unanswered("Mathematics performance", ["Cannot recall", "Top 10% at school"], "Canonical")
    qid = form_qa.pending()[0]["id"]
    with core.db() as db:
        selected_apply.remember_route(
            "career", "https://boards.greenhouse.io/canonical/jobs/1", False,
            {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "required Greenhouse fields not answerable: Mathematics performance"},
            profile=core.load_profile(), company="Canonical", job_id=492,
        )
        selected_apply.remember_route(
            "career", "https://boards.greenhouse.io/canonical/jobs/999", False,
            {"status": "unresolved", "reason_code": "step_stuck", "reason": "Next/Review did not advance"},
            profile=core.load_profile(), company="Canonical", job_id=499,
        )
        assert selected_apply._active_hold(db, "career", "https://boards.greenhouse.io/canonical/jobs/1", False,
                                           profile=core.load_profile(), job={"company": "Canonical"}) is not None

    client = TestClient(create_app())
    r = client.post(
        "/api/v1/form-questions/answer",
        headers={"Authorization": f"Bearer {tok}"},
        json={"id": qid, "answer": "Top 10% at school"},
    )
    assert r.status_code == 200
    with core.db() as db:
        assert db.execute("SELECT 1 FROM kv WHERE key=?", (selected_apply._hold_key("career", "https://boards.greenhouse.io/canonical/jobs/1", False),)).fetchone() is None
        assert db.execute("SELECT 1 FROM kv WHERE key=?", (selected_apply._hold_key("career", "https://boards.greenhouse.io/canonical/jobs/999", False),)).fetchone() is not None
