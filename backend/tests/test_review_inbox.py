"""Tests for the needs-review inbox (backend/hub/review_inbox.py and /api/v1/review routes)."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ.setdefault("JOBHUB_API_TOKEN", TOKEN)

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import review_inbox  # noqa: E402
import selected_apply  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", TOKEN)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    return TestClient(api.create_app())


@pytest.fixture
def tmp_profile(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text()
    resume_file = tmp_path / "resume.pdf"
    resume_file.write_bytes(b"%PDF-1.4\n%test\n")
    src = src.replace("/app/data/resume.pdf", str(resume_file))
    p = tmp_path / "profile.yaml"
    p.write_text(src)
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    return p


def _add_job(idx: int, *, company: str = "Acme Corp", title: str = "Backend Engineer",
             url: str | None = None, apply_url: str | None = None, status: str = "scored") -> int:
    job_url = url or f"https://www.linkedin.com/jobs/view/{1000 + idx}/"
    now = f"2026-12-16T10:{idx:02d}:00+05:30"
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO jobs(source, ext_id, url, apply_url, title, company, location, status, found_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("linkedin", str(1000 + idx), job_url, apply_url, title, company, "Bengaluru", status, now, now),
        )
        return cur.lastrowid


def _add_task(job_id: int, *, state: str, result: dict, method: str = "career",
              target_url: str | None = None, dry_run: int = 0, updated_at: str = "2026-12-16T10:00:00+05:30",
              previous_status: str = "scored", batch_id: str | None = None) -> int:
    bid = batch_id or f"batch-{job_id}-{state}-{updated_at}"
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO application_tasks(batch_id, job_id, run_id, method, target_url, dry_run, state, "
            "previous_status, created_at, updated_at, result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (bid, job_id, "run-1", method, target_url or f"https://example.com/apply/{job_id}",
             dry_run, state, previous_status, updated_at, updated_at, json.dumps(result)),
        )
        return cur.lastrowid


def test_reopen_only_for_a_missing_timeout_question_with_proof_of_no_submission():
    for i, attempted in enumerate((False, True, None)):
        job = _add_job(i, company=f"Employer{i}")
        _add_task(job, state="requires_input", method="linkedin",
                  result={"status": "unresolved", "reason_code": "answer_pending",
                          "submission_attempted": attempted, "submission_confirmed": False,
                          "reason": 'The form waited for your answer to "SaaS experience?" past the job limit.'})
    items = review_inbox.items()
    assert len(items) == 3
    assert [item["company"] for item in items if item.get("can_reopen_form")] == ["Employer0"]


def test_need_categories_priority_sorting_and_latest_task_only():
    # Job 1: earlier task was failed, latest task is applied -> excluded from inbox
    j1 = _add_job(1, title="Another role")  # the same role applied to elsewhere would be reported on every card
    _add_task(j1, state="failed", result={"status": "error", "reason": "boom"}, updated_at="2026-12-16T08:00:00+05:30", batch_id="b1a")
    _add_task(j1, state="applied", result={"status": "applied"}, updated_at="2026-12-16T09:00:00+05:30", batch_id="b1b")

    # Job 2: sign_in (login_required)
    j2 = _add_job(2)
    _add_task(j2, state="login_required", result={"status": "login", "reason_code": "login_expired", "reason": "Sign-in expired"},
              method="linkedin", updated_at="2026-12-16T09:05:00+05:30")

    # Job 3: human_check (result status captcha even if task state is requires_input)
    j3 = _add_job(3)
    _add_task(j3, state="requires_input", result={"status": "captcha", "reason_code": "human_verification", "reason": "CAPTCHA"},
              updated_at="2026-12-16T09:10:00+05:30")

    # Job 4: answer (ats_unanswered)
    j4 = _add_job(4)
    _add_task(j4, state="requires_input",
              result={"status": "unresolved", "reason_code": "ats_unanswered", "reason": "required Greenhouse fields not answerable: School*"},
              updated_at="2026-12-16T09:15:00+05:30")

    # Job 5: check_sent (form_unconfirmed)
    j5 = _add_job(5, title="Third role")
    _add_task(j5, state="form_unconfirmed",
              result={"status": "unconfirmed", "submission_attempted": True, "reason": "No confirmation shown"},
              updated_at="2026-12-16T09:20:00+05:30")

    # Job 6: company_site (no_form)
    j6 = _add_job(6, title="Site role")
    _add_task(j6, state="needs_review",
              result={"status": "no_form", "reason_code": "company_site_manual", "reason": "Apply on company site"},
              updated_at="2026-12-16T09:25:00+05:30")

    # Job 7: error (failed)
    j7 = _add_job(7)
    _add_task(j7, state="failed", result={"status": "error", "reason_code": "navigation_failed", "reason": "Timeout"},
              updated_at="2026-12-16T09:30:00+05:30")

    # Job 8: resume_not_selected is an error (R-24), newer than job 7: newest-first within the same need
    j8 = _add_job(8, title="Fourth role")
    _add_task(j8, state="needs_review",
              result={"status": "error", "reason_code": "resume_not_selected", "reason": "Resume not selected"},
              updated_at="2026-12-16T09:45:00+05:30")

    items = review_inbox.items()
    counts = review_inbox.counts()

    assert [i["job_id"] for i in items] == [j4, j5, j6, j3, j2, j8, j7]
    assert [i["need"] for i in items] == ["answer", "check_sent", "company_site", "human_check", "sign_in", "error", "error"]
    assert counts == {"answer": 1, "check_sent": 1, "company_site": 1, "human_check": 1, "sign_in": 1, "error": 2}

    by_job = {i["job_id"]: i for i in items}
    assert by_job[j4]["detail"] == "required Greenhouse fields not answerable: School*"
    assert "ats_unanswered" not in by_job[j4]["reason"]
    assert by_job[j6]["reason"] == "This company's site needs you to apply yourself."
    assert by_job[j3]["reason"] == "Human check: apply by hand"
    assert by_job[j5]["reason"] == "The bot pressed Submit but saw no confirmation."


def test_questions_from_unanswered_form_qa_for_company_and_named_globals():
    # Company-scoped unanswered question for Acme Corp
    form_qa.record_unanswered("Why do you want to work at Acme?", ["Growth", "Tech"], company="Acme Corp")
    # Global unanswered question named in reason text
    form_qa.record_unanswered("Notice period (days)", [], company="Acme Corp")
    # Global unanswered question NOT named in reason text
    form_qa.record_unanswered("Total experience (years)", [], company="Acme Corp")
    # A salary question belongs to its employer (Codex P7), so it is Acme's own question, never a global fact
    form_qa.record_unanswered("Current CTC (INR)", [], company="Acme Corp")
    # Company-scoped unanswered question for a different company
    form_qa.record_unanswered("Why do you want to work at Beta?", [], company="Beta Inc")
    # Answered question for Acme Corp (should not appear)
    form_qa.remember("Are you authorized to work for Acme?", "Yes", company="Acme Corp")

    j = _add_job(10, company="Acme Corp")
    _add_task(j, state="requires_input",
              result={"status": "unresolved", "reason_code": "ats_unanswered",
                      "reason": "required Greenhouse fields not answerable: Notice period (days)"})

    items = review_inbox.items()
    assert len(items) == 1
    qs = items[0]["questions"]
    q_texts = {q["question"] for q in qs}
    assert "Why do you want to work at Acme?" in q_texts
    assert "Notice period (days)" in q_texts
    assert "Total experience (years)" not in q_texts
    assert "Current CTC (INR)" in q_texts
    assert "Why do you want to work at Beta?" not in q_texts
    assert "Are you authorized to work for Acme?" not in q_texts
    for q in qs:
        assert isinstance(q["id"], int) and q["id"] > 0
        assert isinstance(q["options"], list)
        assert q["answer"] in (None, "")
    assert "3 answers" in items[0]["reason"]  # Acme's two questions and the notice period named in the reason


def test_plain_reasons_cover_known_codes():
    codes = [
        ("external_route_unresolved", "needs_review", "no_form"),
        ("company_site_manual", "needs_review", "no_form"),
        ("route_unverified", "needs_review", "no_form"),
        ("unverified_redirect", "needs_review", "no_form"),
        ("unsupported_control", "needs_review", "no_form"),
        ("human_verification", "requires_input", "captcha"),
        ("submission_unconfirmed", "form_unconfirmed", "unconfirmed"),
        ("ats_unanswered", "requires_input", "unresolved"),
        ("input_required", "requires_input", "unresolved"),
        ("resume_not_selected", "requires_input", "unresolved"),
        ("account_required", "needs_review", "no_form"),
        ("login_expired", "login_required", "login"),
        ("posting_unavailable", "needs_review", "no_form"),
        ("access_denied", "failed", "error"),
        ("rate_limited", "failed", "error"),
        ("navigation_failed", "failed", "error"),
        ("unstable_form", "requires_input", "unresolved"),
        ("step_stuck", "requires_input", "unresolved"),
        ("job_timeout", "form_unconfirmed", "unconfirmed"),
        ("browser_action_error", "failed", "error"),
    ]
    for idx, (code, state, status) in enumerate(codes, start=20):
        jid = _add_job(idx)
        _add_task(jid, state=state, result={"status": status, "reason_code": code, "reason": f"detail {code}"})

    items = review_inbox.items()
    assert len(items) == len(codes)
    for item in items:
        assert item["reason"]
        assert "_" not in item["reason"]  # plain language, no snake_case codes


def test_answered_matching_form_qa_shown_when_pending_empty_and_truncated():
    # Saved answer that did not satisfy a dropdown (Particle41 pattern)
    form_qa.remember("When are you available to start working on a full-time basis?*", "15 days notice period", company="Particle41")
    # Saved answer whose label is truncated in the task reason (Ivanti pattern)
    form_qa.remember('If you answered "Yes" to either question above, please explain.', "No", company="Ivanti")
    # Unrelated saved answer for Particle41 (must NOT be pulled in)
    form_qa.remember("Are you willing to relocate?", "Yes", company="Particle41")
    # Saved answer for another company with identical question text (must NOT leak)
    form_qa.remember("When are you available to start working on a full-time basis?*", "Immediately", company="Other Co")

    j_p = _add_job(80, company="Particle41")
    _add_task(
        j_p,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason_code": "ats_unanswered",
            "reason": "required Greenhouse fields not answerable: When are you available to start working on a full-time basis",
        },
    )
    j_i = _add_job(81, company="Ivanti")
    _add_task(
        j_i,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason_code": "ats_unanswered",
            "reason": 'required Greenhouse fields not answerable: If you answered "Yes" to either que',
        },
    )

    by_job = {i["job_id"]: i for i in review_inbox.items()}

    p_qs = by_job[j_p]["questions"]
    assert len(p_qs) == 1
    assert p_qs[0]["question"] == "When are you available to start working on a full-time basis?*"
    assert p_qs[0]["answer"] == "15 days notice period"
    assert "saved answer" in by_job[j_p]["reason"].lower()

    i_qs = by_job[j_i]["questions"]
    assert len(i_qs) == 1
    assert i_qs[0]["question"] == 'If you answered "Yes" to either question above, please explain.'
    assert i_qs[0]["answer"] == "No"


def test_skip_action_updates_job_and_closes_review_tasks():
    j1 = _add_job(30)
    _add_task(j1, state="needs_review", result={"status": "no_form", "reason_code": "company_site_manual"})

    res = review_inbox.act("skip", [j1])
    assert res == {"done": [j1], "skipped": [], "run_id": None}
    assert review_inbox.items() == []
    with core.db() as db:
        job = db.execute("SELECT status FROM jobs WHERE id=?", (j1,)).fetchone()
        task = db.execute("SELECT state FROM application_tasks WHERE job_id=?", (j1,)).fetchone()
    assert job["status"] == "skip"
    assert task["state"] not in selected_apply.REVIEW_STATES


def test_mark_applied_records_application_and_closes_tasks():
    j1 = _add_job(40, url="https://www.linkedin.com/jobs/view/4040/")
    _add_task(j1, state="needs_review", result={"status": "no_form", "reason_code": "company_site_manual"}, method="career")
    j2 = _add_job(41, url="https://www.linkedin.com/jobs/view/4041/", status="applied")

    res = review_inbox.act("mark_applied", [j1, j2])
    assert res["done"] == [j1]
    assert res["skipped"] == [{"job_id": j2, "reason": "already applied"}]
    assert res["run_id"] is None
    assert review_inbox.items() == []
    with core.db() as db:
        job = db.execute("SELECT status FROM jobs WHERE id=?", (j1,)).fetchone()
        app_row = db.execute("SELECT status FROM applications WHERE url=?", ("https://www.linkedin.com/jobs/view/4040/",)).fetchone()
        task = db.execute("SELECT state FROM application_tasks WHERE job_id=?", (j1,)).fetchone()
    assert job["status"] == "applied"
    assert app_row is not None and app_row["status"] == "applied"
    assert task["state"] not in selected_apply.REVIEW_STATES


def test_not_applied_only_for_check_sent_and_allows_retry(monkeypatch, tmp_profile):
    j_unconfirmed = _add_job(50, status="form_unconfirmed")
    inspected = _add_task(j_unconfirmed, state="form_unconfirmed",
              result={"status": "unconfirmed", "submission_attempted": True, "reason": "Uncertain"})
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                   ("career", "Eng", "Acme", "BLR", "https://www.linkedin.com/jobs/view/1050/", "unconfirmed", core.now_iso()))

    j_other = _add_job(51)
    _add_task(j_other, state="requires_input", result={"status": "unresolved", "reason_code": "ats_unanswered"})

    # Retry before not_applied refuses check_sent job
    called = []
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry, fresh_preview=False, owner_retry=False: called.append((ids, dry, owner_retry)) or {"run_id": "applications-selected-1", "routes": [{"job_id": i} for i in ids], "skipped": []})
    r1 = review_inbox.act("retry", [j_unconfirmed])
    assert r1["done"] == [] and len(r1["skipped"]) == 1 and r1["skipped"][0]["job_id"] == j_unconfirmed
    assert called == []

    # not_applied refuses non-check_sent and clears check_sent
    for stale in (None, {}, {str(j_unconfirmed): inspected + 1}, {str(j_unconfirmed): True}):
        refused = review_inbox.act("not_applied", [j_unconfirmed], task_ids=stale)
        assert not refused["done"] and "Refresh" in refused["skipped"][0]["reason"]
        assert not review_inbox.act("retry", [j_unconfirmed])["done"]
    r2 = review_inbox.act("not_applied", [j_unconfirmed, j_other], task_ids={str(j_unconfirmed): inspected})
    assert r2["done"] == [j_unconfirmed]
    assert len(r2["skipped"]) == 1 and r2["skipped"][0]["job_id"] == j_other

    # Retry now succeeds
    r3 = review_inbox.act("retry", [j_unconfirmed], dry_run=True)
    assert r3 == {"done": [j_unconfirmed], "skipped": [], "run_id": "applications-selected-1"}
    assert called == [([j_unconfirmed], True, True)]


def test_retry_calls_enqueue_respects_dry_run_default_and_caps(monkeypatch, tmp_profile):
    j1 = _add_job(60)
    _add_task(j1, state="failed", result={"status": "error", "reason_code": "navigation_failed"})
    j2 = _add_job(61)
    _add_task(j2, state="failed", result={"status": "error", "reason_code": "navigation_failed"})

    seen = {}

    def fake_enqueue(profile, ids, dry, fresh_preview=False, owner_retry=False):
        seen["ids"] = ids
        seen["dry"] = dry
        seen["owner_retry"] = owner_retry
        return {
            "run_id": "applications-selected-abc",
            "routes": [{"job_id": j1}],
            "skipped": [{"job_id": j2, "reason": "The daily application limit has been reached."}],
        }

    monkeypatch.setattr(selected_apply, "enqueue", fake_enqueue)
    res = review_inbox.act("retry", [j1, j2])
    assert seen["ids"] == [j1, j2]
    assert seen["dry"] is True  # profile.example.yaml dry_run_default is true
    assert res == {
        "done": [j1],
        "skipped": [{"job_id": j2, "reason": "The daily application limit has been reached."}],
        "run_id": "applications-selected-abc",
    }


def test_unknown_ids_skipped_and_over_100_ids_refused():
    j1 = _add_job(70)
    res = review_inbox.act("skip", [j1, 999999])
    assert res == {"done": [j1], "skipped": [{"job_id": 999999, "reason": "unknown job"}], "run_id": None}

    with pytest.raises(ValueError):
        review_inbox.act("skip", list(range(1, 102)))


def test_review_routes_require_bearer_auth_and_work(client, tmp_profile):
    assert client.get("/api/v1/review").status_code == 401
    assert client.post("/api/v1/review/actions", json={"action": "skip", "job_ids": [1]}).status_code == 401

    j1 = _add_job(80)
    _add_task(j1, state="needs_review", result={"status": "no_form", "reason_code": "company_site_manual"})

    r = client.get("/api/v1/review", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["counts"]["company_site"] == 1
    assert len(body["items"]) == 1 and body["items"][0]["job_id"] == j1

    r2 = client.post("/api/v1/review/actions", headers=H, json={"action": "skip", "job_ids": [j1]})
    assert r2.status_code == 200
    assert r2.json() == {"done": [j1], "skipped": [], "run_id": None}

    r3 = client.post("/api/v1/review/actions", headers=H, json={"action": "skip", "job_ids": list(range(1, 102))})
    assert r3.status_code == 422


def test_not_sent_api_cannot_retarget_an_attempt_added_after_inspection(client, tmp_profile):
    jid = _add_job(91, status="form_unconfirmed")
    data = {"status": "unconfirmed", "submission_attempted": True, "reason": "Uncertain"}
    first = _add_task(jid, state="form_unconfirmed", result=data, batch_id="old-attempt")
    inspected = client.get("/api/v1/review", headers=H).json()["items"][0]
    assert inspected["task_id"] == first
    latest = _add_task(jid, state="form_unconfirmed", result=data, batch_id="new-attempt")
    payload = {"action": "not_applied", "job_ids": [jid]}
    for extra in ({}, {"task_ids": {str(jid): first}}):
        reply = client.post("/api/v1/review/actions", headers=H, json={**payload, **extra})
        assert reply.status_code == 200
        assert reply.json()["done"] == []
        assert "Refresh" in reply.json()["skipped"][0]["reason"]
        with core.db() as db:
            assert db.execute("SELECT state FROM application_tasks WHERE id=?", (latest,)).fetchone()[0] == "form_unconfirmed"
    reply = client.post("/api/v1/review/actions", headers=H, json={**payload, "task_ids": {str(jid): latest}})
    assert reply.json()["done"] == [jid]


def test_country_required_for_legacy_question_via_api(client, tmp_profile):
    question = "Do you require visa sponsorship for this role?"
    with form_qa._db() as db:
        db.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                   ("legacy", question, "[]", "Example Co", core.now_iso(), "example co"))
    item = client.get("/api/v1/form-questions", headers=H).json()["questions"][0]
    assert item["requires_country"]
    payload = {"id": item["id"], "answer": "Yes"}
    url = "/api/v1/form-questions/answer"
    assert client.post(url, headers=H, json=payload).status_code == 422
    assert client.post(url, headers=H, json={**payload, "country": "India"}).json()["saved"]
    assert form_qa.answers("Example Co", location="Pune, India")[form_qa.answer_key(question)] == "Yes"
    assert form_qa.answer_key(question) not in form_qa.answers("Example Co", location="London, UK")


def test_unknown_question_count_is_not_stated_as_one():
    import review_inbox
    reason = review_inbox._plain_reason("requires_input", {"status": "unresolved"}, [], "Could not answer the form")
    assert reason == "The bot needs your answers to finish this form."
    listed = review_inbox._plain_reason("requires_input", {"status": "unresolved", "reason_code": "ats_unanswered"}, [],
                                        "required Greenhouse fields not answerable: School*; Country*")
    assert listed == "The bot needs 2 answers to finish this form."


def test_truncated_checkbox_group_validation_matches_exact_currency_context():
    inr_ctx = "Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation range? *"
    usd_ctx = "Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation range? (US Dollars) *"
    form_qa.remember("4,00,000 to 6,00,000 per year", "Yes", company="Particle41", group=inr_ctx)
    form_qa.remember("$5,000 to $15,000 per year", "Yes", company="Particle41", group=usd_ctx)
    form_qa.remember("$16,000 to $25,000 per year", "No", company="Particle41", group=usd_ctx)

    jid = _add_job(85, company="Particle41")
    _add_task(
        jid,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason": "field validation failed: select at least one option for Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation range? (US D",
        },
    )
    by_job = {i["job_id"]: i for i in review_inbox.items()}
    qs = [q["question"] for q in by_job[jid]["questions"]]
    assert qs == ["$5,000 to $15,000 per year", "$16,000 to $25,000 per year"]
    assert by_job[jid]["display"]["state"] == "requires_input"

    # Truncation before "range?" matches both INR and USD contexts by prefix -> refuse ambiguous match.
    j_amb = _add_job(87, company="Particle41")
    _add_task(
        j_amb,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason": "field validation failed: select at least one option for Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation",
        },
    )
    # Exact match on the INR prompt returns only the INR option, never USD.
    j_inr = _add_job(90, company="Particle41")
    _add_task(
        j_inr,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason": "field validation failed: select at least one option for Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation range?",
        },
    )
    # Prompt shorter than 40 chars or from another company must not match.
    j_short = _add_job(88, company="Particle41")
    _add_task(j_short, state="requires_input", result={"status": "unresolved", "reason": "field validation failed: select at least one option for Compensation?"})
    j_other = _add_job(89, company="Other Co")
    _add_task(
        j_other,
        state="requires_input",
        result={
            "status": "unresolved",
            "reason": "field validation failed: select at least one option for Our compensation is based on experience, expertise, and skills. To offer a competitive package, what is your desired annual compensation range? (US D",
        },
    )
    by_job = {i["job_id"]: i for i in review_inbox.items()}
    assert by_job[j_amb]["questions"] == []
    assert [q["question"] for q in by_job[j_inr]["questions"]] == ["4,00,000 to 6,00,000 per year"]
    assert by_job[j_short]["questions"] == []
    assert by_job[j_other]["questions"] == []


def test_timeout_answer_pending_saves_question_and_links_in_review_inbox():
    job = {
        "id": 1070,
        "title": "DevOps Engineer",
        "company": "Arcana",
        "location": "Bengaluru, Karnataka, India",
        "url": "https://www.linkedin.com/jobs/view/1070/",
        "_awaiting_answer": "How many years of work experience do you have with Software as a Service (SaaS)?",
        "_apply_progress": {},
        "_last_stage": "form_scan",
    }
    outcome = selected_apply.timeout_outcome(job, 360, dry=False, method="linkedin")
    assert outcome["reason_code"] == "answer_pending"

    jid = _add_job(86, company="Arcana")
    _add_task(jid, state="requires_input", result=outcome)

    by_job = {i["job_id"]: i for i in review_inbox.items()}
    qs = by_job[jid]["questions"]
    assert len(qs) == 1
    assert qs[0]["question"] == "Skill experience years: saas"  # one shared row for every SaaS wording
    assert by_job[jid]["display"]["state"] == "requires_input"


def test_timeout_answer_pending_guards_and_error_handling(monkeypatch):
    def _base(**overrides):
        return {
            "id": 999,
            "title": "DevOps Engineer",
            "company": "Acme",
            "location": "Pune, India",
            "url": "https://www.linkedin.com/jobs/view/999/",
            "_awaiting_answer": "Are you comfortable working shifts?",
            "_apply_progress": {},
            "_last_stage": "form_scan",
            **overrides,
        }

    # dry=True, submission_attempted=True, captcha, and empty waiting must not create pending rows.
    selected_apply.timeout_outcome(_base(), 360, dry=True, method="linkedin")
    selected_apply.timeout_outcome(_base(_apply_progress={"submission_attempted": True}), 360, dry=False, method="linkedin")
    selected_apply.timeout_outcome(_base(_awaiting_answer="Type the characters shown in the captcha image"), 360, dry=False, method="linkedin")
    selected_apply.timeout_outcome(_base(_awaiting_answer=""), 360, dry=False, method="linkedin")
    assert form_qa.pending() == []

    # record_unanswered failure (including JobTimedOut) must still return answer_pending.
    def _boom(*a, **kw):
        raise selected_apply.JobTimedOut()
    monkeypatch.setattr(form_qa, "record_unanswered", _boom)
    out = selected_apply.timeout_outcome(_base(), 360, dry=False, method="linkedin")
    assert out["reason_code"] == "answer_pending"
