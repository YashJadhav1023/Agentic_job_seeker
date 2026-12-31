"""TDD regression tests for Build 42 QUALITY lane findings."""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

import career_apply_browser as cb
import career_apply_decide as cd
import career_apply_fields as cf
import career_scan
import core
import form_qa
import posting_identity
import review_inbox
import selected_apply
import server_apply


# ---------------------------------------------------------------- 1. LinkedIn pending resume late render
def test_pending_linkedin_resume_waits_for_new_doc_id_rendering(monkeypatch, tmp_path):
    """A pending upload whose new document ID renders slightly after old cards must be confirmed, not dropped."""
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 pending-fixture")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    F = {"first": "Alex", "last": "Example", "resume_path": str(pdf)}
    core.kv_set("linkedin_resume_card", {
        "sha256": digest,
        "name": "Alex_Example_Resume.pdf",
        "value": "",
        "pending": True,
        "before_upload": ["doc-old"],
    })

    old_cards = [{"tag": "r0", "name": "Alex_Example_Resume.pdf", "date": "", "id": "r0",
                  "value": "doc-old", "label": "", "selected": True}]
    new_cards = [
        {"tag": "r0", "name": "Alex_Example_Resume.pdf", "date": "", "id": "r0",
         "value": "doc-old", "label": "", "selected": False},
        {"tag": "r1", "name": "Alex_Example_Resume.pdf", "date": "", "id": "r1",
         "value": "doc-new", "label": "", "selected": True},
    ]
    reads = [
        {"cards": old_cards, "uploads": ["b0"], "files": []},
        {"cards": old_cards, "uploads": ["b0"], "files": []},
        {"cards": new_cards, "uploads": ["b0"], "files": []},
        {"cards": new_cards, "uploads": ["b0"], "files": []},
    ]
    waits = []

    class FakeLocator:
        def click(self, timeout=3000):
            return None

    class FakeScope:
        def evaluate(self, js):
            return reads.pop(0) if len(reads) > 1 else reads[0]

        def wait_for_timeout(self, ms):
            waits.append(ms)

        def locator(self, sel):
            return FakeLocator()

    res = {}
    ok = cb._linkedin_resume_step(FakeScope(), F, dry=False, res=res)
    assert ok is True, res
    assert res["resume_action"] == "selected_existing"
    saved = core.kv_get("linkedin_resume_card")
    assert saved["value"] == "doc-new" and not saved.get("pending")
    assert waits, "expected poll wait for late-rendering new document ID"


# ---------------------------------------------------------------- 2. Hosted no-endpoint ATS route allowlist
def test_route_keeps_verified_hosted_no_endpoint_ats_apply_url():
    """route() must preserve apply_url written for owned hosted ATS postings without a preflight endpoint."""
    keka = "https://coditude.keka.com/careers/jobdetails/172989"
    job = {
        "id": 901,
        "source": "linkedin",
        "url": "https://www.linkedin.com/jobs/view/4400000901",
        "apply_url": keka,
        "resolve_note": "hosted ATS posting advertised by the board (no preflight API)",
        "title": "DevOps Engineer",
        "company": "Coditude",
        "status": "scored",
    }
    chosen = selected_apply.route(job)
    assert chosen["application_method"] == "career"
    assert chosen["target_url"] == keka


# ---------------------------------------------------------------- 3. Retryable results always carry reason_code + reason
def test_retryable_review_reason_assigns_fallback_code_and_message():
    out = selected_apply.review_reason(
        {"status": "error", "submission_attempted": False, "submission_confirmed": False, "reason": ""},
        "naukri",
        "https://www.naukri.com/job-listings-devops-123456",
    )
    assert selected_apply.result_state(out) == "retryable"
    assert out.get("reason_code") == "retryable_error"
    assert out.get("reason")


def test_retryable_review_reason_preserves_existing_code_and_reason():
    out = selected_apply.review_reason(
        {"status": "error", "reason_code": "navigation_failed", "reason": "Timed out", "submission_attempted": False},
        "linkedin",
        "https://www.linkedin.com/jobs/view/4400000123",
    )
    assert out["reason_code"] == "navigation_failed"
    assert out["reason"] == "Timed out"


def test_browser_start_failure_sets_reason_code_and_plain_message(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)

    class BoomPlaywright:
        class chromium:
            @staticmethod
            def launch_persistent_context(*a, **k):
                raise RuntimeError("Target closed")

        def stop(self):
            pass

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: SimpleNamespace(start=lambda: BoomPlaywright()))
    monkeypatch.setattr("browser_runtime.executable", lambda *a: None)
    monkeypatch.setattr("browser_runtime.launch_args", lambda *a, **k: [])

    executor = selected_apply.BrowserExecutor(profile={})
    res = executor({"id": 1, "url": "https://www.linkedin.com/jobs/view/1"}, "linkedin", False)
    assert res["status"] == "error"
    assert res["submission_attempted"] is False
    assert res.get("reason_code") == "browser_start_failed"
    assert "browser" in review_inbox._PLAIN_REASONS.get("browser_start_failed", "").lower()


# ---------------------------------------------------------------- 4. Particle41: availability notice + form_qa provenance
def test_when_are_you_available_to_start_uses_notice_period_15_days():
    """'When are you available to start?' with 15-day notice picks '2 weeks' without touching consent/eligibility."""
    d = {
        "kind": "select",
        "label": "When are you available to start?",
        "required": True,
        "options": [
            {"text": "Select...", "value": "", "placeholder": True},
            {"text": "Immediately", "value": "0"},
            {"text": "Within 1 week", "value": "7"},
            {"text": "Within 2 weeks", "value": "14"},
            {"text": "Within 1 month", "value": "30"},
        ],
    }
    assert cf.intent(d) == "notice"
    act, idx, note = cd.decide(d, {"notice_days": 15}, {"company": "Particle41"})
    assert act == "select" and note == "notice period"
    # "Within 2 weeks" would promise a start one day earlier than the 15-day notice allows.
    assert d["options"][idx]["text"] == "Within 1 month"


@pytest.mark.parametrize("label", [
    "Are you available to start your shift at 2 PM IST?",
    "Are you available to start on 1st January 2027?",
])
def test_yes_no_availability_question_is_not_answered_as_notice_period(label):
    d = {"kind": "radio", "label": label, "required": True,
         "options": [{"text": "Yes", "value": "y"}, {"text": "No", "value": "n"}]}
    assert cf.intent(d) != "notice"


@pytest.mark.parametrize("options,expected", [
    (["Immediately", "Within 15 days", "Within 30 days"], "Within 15 days"),
    # changed on purpose (contract 10.4): two weeks end a day before the notice does, so the next longer option is right
    (["Immediately", "1 week", "2 weeks", "1 month"], "1 month"),
])
def test_notice_options_follow_the_wording_of_the_window(options, expected):
    d = {"kind": "select", "label": "What is your notice period?", "required": True,
         "options": [{"text": o, "value": o} for o in options]}
    rules = {"notice_takes_next_longer_option": True}
    act, idx, note = cd.decide(d, {"notice_days": 15, "answer_rules": rules}, {"company": "Particle41"})
    assert (act, note) == ("select", "notice")
    assert d["options"][idx]["text"] == expected
    if "15 days" not in " ".join(options):  # without his rule no option says 15 days, so he is asked
        assert cd.decide(d, {"notice_days": 15}, {"company": "Particle41"})[0] == "unresolved"


def test_available_to_start_does_not_override_consent_or_eligibility():
    consent = {"kind": "checkbox", "label": "I consent to data processing when available to start", "required": True, "options": []}
    assert cf.intent(consent) == "consent"
    auth = {"kind": "radio", "label": "Are you legally authorized to work in the United States?", "required": True,
            "options": [{"text": "Yes", "value": "yes"}, {"text": "No", "value": "no"}]}
    assert cf.intent(auth) == "work_auth"
    act, _, _ = cd.decide(auth, {"notice_days": 15}, {"company": "Particle41"})
    assert act == "unresolved"


def test_form_qa_remember_keeps_job_provenance():
    """Inline answers saved through form_qa.remember() must retain job_id, job_title and job_url."""
    form_qa.remember(
        "Why do you want to work on this platform team?",
        "Strong Kubernetes experience",
        company="Particle41",
        location="Remote",
        job_url="https://job-boards.greenhouse.io/particle41/jobs/101",
        job_id=101,
        job_title="Senior DevOps Engineer",
    )
    rows = [r for r in form_qa.all_questions() if r["company"] == "Particle41"]
    assert len(rows) == 1
    assert rows[0]["source_job_id"] == 101
    assert rows[0]["source_job_title"] == "Senior DevOps Engineer"
    assert rows[0]["source_job_url"] == "https://job-boards.greenhouse.io/particle41/jobs/101"


# ---------------------------------------------------------------- 5. Ready page + city alias duplicate detection
def test_ready_only_keeps_owned_no_endpoint_ats_when_board_unlinked(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {"autopilot": {"career_apply": True}})
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: False)
    keka = "https://coditude.keka.com/careers/jobdetails/172989"
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source,url,apply_url,resolve_note,title,company,status,score,matched) "
            "VALUES('linkedin',?,?,?,?,?,?,85,'[]')",
            ("https://www.linkedin.com/jobs/view/4400000902", keka,
             "hosted ATS posting advertised by the board (no preflight API)",
             "Platform Engineer", "Coditude", "scored"),
        ).lastrowid
    out = server_apply.list_jobs({"status": "scored", "ready_only": True})
    assert [j["id"] for j in out["jobs"]] == [jid]
    assert out["total"] == out["counts"]["scored"] == 1


@pytest.mark.parametrize("left_loc,right_loc,expected", [
    ("Bengaluru, Karnataka, India", "Bangalore, India", True),
    ("Gurugram, Haryana, India", "Gurgaon, India", True),
    ("Mumbai, Maharashtra, India", "Pune, Maharashtra, India", False),
    ("Bengaluru, India", "Hyderabad, India", False),
])
def test_same_vacancy_matches_indian_city_aliases_without_collapsing_distinct_cities(left_loc, right_loc, expected):
    board = {"company": "Acme Corp", "title": "DevOps Engineer", "location": left_loc, "description": "Board copy A."}
    employer = {"company": "Acme Corp", "title": "DevOps Engineer", "location": right_loc, "description": "Employer copy B."}
    assert posting_identity.same_vacancy(board, employer) is expected


# ---------------------------------------------------------------- 6. Firecrawl provider chain and key isolation
def test_firecrawl_provider_chain_and_no_firecrawl_key_sent_to_jina(monkeypatch):
    import career_scrapy
    import obscura_client

    monkeypatch.setattr(career_scrapy, "is_available", lambda: False)
    monkeypatch.setattr(obscura_client, "is_cli_available", lambda: False)
    monkeypatch.delenv("JOBHUB_JINA_API_KEY", raising=False)
    monkeypatch.delenv("JINA_API_KEY", raising=False)

    # Firecrawl key present, not cooling, no Jina key -> Firecrawl first, api_key() must NOT leak it to Jina.
    monkeypatch.setattr(career_scan.keys, "get", lambda svc: "fc-secret-fixture" if svc == "firecrawl" else "")
    monkeypatch.setattr(career_scan.keys, "failed", lambda svc: "")
    assert career_scan.provider_chain() == ["firecrawl", "direct"]
    assert career_scan.scanner_provider() == "firecrawl"
    assert career_scan.api_key() == ""

    # Firecrawl key cooling -> falls back to direct.
    monkeypatch.setattr(career_scan.keys, "failed", lambda svc: "credits exhausted" if svc == "firecrawl" else "")
    assert career_scan.provider_chain() == ["direct"]
    assert career_scan.scanner_provider() == "direct"

    # Firecrawl key missing -> direct.
    monkeypatch.setattr(career_scan.keys, "get", lambda svc: "")
    monkeypatch.setattr(career_scan.keys, "failed", lambda svc: "")
    assert career_scan.provider_chain() == ["direct"]


def test_replaced_post_never_sends_the_firecrawl_key_to_jina(monkeypatch):
    monkeypatch.setattr(career_scan, "_post", lambda *a, **k: {})
    monkeypatch.setattr(career_scan.keys, "get", lambda svc: "fc-secret-fixture" if svc == "firecrawl" else "")
    assert career_scan.api_key() == ""


def test_less_than_option_is_not_chosen_when_notice_equals_its_limit():
    d = {"kind": "select", "label": "What is your notice period?", "required": True,
         "options": [{"text": "Less than 15 days", "value": "a"}, {"text": "Within 30 days", "value": "b"}]}
    act, idx, note = cd.decide(d, {"notice_days": 15}, {"company": "Acme"})
    assert (act, note) == ("select", "notice")
    assert d["options"][idx]["text"] == "Within 30 days"
