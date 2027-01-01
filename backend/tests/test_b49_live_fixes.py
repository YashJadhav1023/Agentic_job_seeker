"""TDD tests for b49-live backend fixes (Build 48 emulator findings)."""
from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import autopilot  # noqa: E402
import career_discovery as cd  # noqa: E402
import career_page_finder as cpf  # noqa: E402
import career_scan  # noqa: E402
import careerops  # noqa: E402
import composer  # noqa: E402
import contacts  # noqa: E402
import core  # noqa: E402
import globalsearch  # noqa: E402
import review_inbox  # noqa: E402
import selected_apply  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(globalsearch, "RESULTS", tmp_path / "data" / "search_results")
    monkeypatch.setattr(cpf, "RESULTS", tmp_path / "data" / "career_page_results")
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "data" / "STOP")
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    with core.db():
        pass
    yield tmp_path


def _stub_public_dns(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port=None, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 443))],
    )


def _profile(tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    return {
        "applicant": {"name": "Candidate", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": None, "notice_period_days": 0},
        "hr_outreach": {
            "gmail_user": "candidate@example.com",
            "min_confidence": "medium",
            "max_emails_per_day": 10,
            "one_email_per_company_days": 60,
            "send_delay_sec": [0, 0],
        },
        "search": {"keywords": ["DevOps Engineer"], "locations": ["Pune", "Remote"], "title_include": "devops", "title_exclude": "intern"},
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
        "autopilot": {"send_window": None, "send_days": None, "min_score": 40},
    }


def _insert_job(source="career-freehire", url="https://job-boards.greenhouse.io/acme/jobs/1", title="DevOps Engineer",
                company="Acme", location="Argentina - Remote", status="scored", reason="", apply_type="external",
                jd_emails="[]"):
    now = core.now_iso()
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,ext_id,url,apply_url,title,company,location,status,reason,apply_type,jd_emails,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (source, url, url, url, title, company, location, status, reason, apply_type, jd_emails, now, now),
        ).lastrowid


# ------------------------------------------------------------------ Item 2: one state per job (Skipped)
def test_item2_cancelled_task_display_is_skipped_not_needs_your_answers():
    """Production change that makes it fail: letting core._display_state fall through from 'cancelled' to result status."""
    stale_result = {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "When can you start?"}
    d = core.application_display("cancelled", stale_result)
    assert (d["state"], d["label"]) == ("skipped", "Skipped")


def test_item2_owner_skipped_job_shows_skipped_in_decorate_and_outcomes():
    """Production change that makes it fail: letting application_tasks.state='cancelled' override jobs.status='skip'."""
    jid = _insert_job(status="scored")
    stale = {"status": "unresolved", "reason_code": "ats_unanswered", "reason": "When are you available?"}
    now = core.now_iso()
    with core.db() as db:
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("b-skip", jid, "run-skip", "career", "https://job-boards.greenhouse.io/acme/jobs/1", 0, "requires_input",
             "scored", now, now, json.dumps(stale)),
        )
    res = review_inbox.act("skip", [jid])
    assert res["done"] == [jid]
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    decorated = selected_apply.decorate([job])[0]
    assert decorated["application_state"] == "skip"
    assert (decorated["display"]["state"], decorated["display"]["label"]) == ("skipped", "Skipped")
    outcome = core.application_outcomes("run-skip")[0]
    assert (outcome["display"]["state"], outcome["display"]["label"]) == ("skipped", "Skipped")


# ------------------------------------------------------------------ Item 4: no HR-email wording on career form jobs
def test_item4_email_phase_does_not_write_no_verified_contact_on_career_form_job(monkeypatch, tmp_path):
    """Production change that makes it fail: overwriting jobs.reason with _plain_contact_reason on career form jobs."""
    prof = _profile(tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", None)
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": "hr@acme.example.com", "confidence": "low", "source": "role_inbox", "verify": "unknown"}
    ])
    jid = _insert_job(source="career-freehire", reason="", jd_emails="[]")
    autopilot.email_phase(prof, autopilot.cfg(prof), True, [jid])
    with core.db() as db:
        reason = db.execute("SELECT reason FROM jobs WHERE id=?", (jid,)).fetchone()["reason"]
    assert "No verified contact yet" not in reason
    assert "mailbox could not be verified" not in reason


# ------------------------------------------------------------------ Item 5: share caps across (role, location) pairs
def test_item5_career_discovery_shares_board_and_query_caps_across_pairs(monkeypatch, tmp_path):
    """Production change that makes it fail: letting the first (role, location) pair consume all 6 boards."""
    _stub_public_dns(monkeypatch)
    prof = _profile(tmp_path)
    fc_queries: list[str] = []
    boards_by_pair: dict[str, list[str]] = {"Pune": [], "Remote": []}
    current_loc = {"val": ""}

    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])

    def fake_post(path, body, timeout=90):
        q = body["query"]
        fc_queries.append(q)
        tag = "pune" if "Pune" in q else "remote"
        return {"data": {"web": [{"url": f"https://job-boards.greenhouse.io/{tag}{i}"} for i in range(8)]}}

    def fake_read_ats(platform, info, max_pages=3, max_jobs=50):
        boards_by_pair[current_loc["val"]].append(info["slug"])
        return [], ""

    monkeypatch.setattr(career_scan, "_post", fake_post)
    monkeypatch.setattr(cpf, "read_ats_board", fake_read_ats)

    state = cd.new_state()
    state["total_pairs"] = 2
    for loc in ("Pune", "Remote"):
        current_loc["val"] = loc
        cd.discover(prof, "DevOps Engineer", loc, state=state, log=lambda *a: None)

    assert len(fc_queries) == cd.MAX_FIRECRAWL_QUERIES_PER_RUN
    assert any("Pune" in q for q in fc_queries)
    assert any("remote" in q.lower() for q in fc_queries)
    assert len(boards_by_pair["Pune"]) == 3
    assert len(boards_by_pair["Remote"]) == 3
    assert len(boards_by_pair["Pune"]) + len(boards_by_pair["Remote"]) == cd.MAX_BOARDS_PER_RUN


def test_item5_globalsearch_passes_total_pairs_to_career_discovery(monkeypatch, tmp_path):
    """Production change that makes it fail: globalsearch calling cd.new_state() without total_pairs."""
    prof = _profile(tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    seen_states: list[dict] = []

    def fake_discover(profile, role, location, career_urls=None, state=None, log=print):
        seen_states.append(dict(state or {}))
        return {
            "jobs": [],
            "provider_outcomes": [{"site": "career", "query": role, "location": location, "count": 0, "status": "no_results", "warnings": []}],
            "unsafe_urls": set(),
        }

    monkeypatch.setattr(cd, "discover", fake_discover)
    globalsearch.collect(prof, {"query": "DevOps Engineer", "locations": ["Pune", "Remote"], "sites": ["career"]}, None, log=lambda *a: None)
    assert len(seen_states) == 2
    assert seen_states[0].get("total_pairs") == 2
    assert seen_states[1].get("total_pairs") == 2


def test_item5_scrape_cap_is_shared_across_pairs(monkeypatch, tmp_path):
    """Production change that makes it fail: letting the first pair exhaust MAX_FIRECRAWL_SCRAPES_PER_RUN."""
    _stub_public_dns(monkeypatch)
    prof = _profile(tmp_path)
    monkeypatch.setattr(composer, "resume_profile", lambda p: {"skills": {"Kubernetes"}})
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: [])
    monkeypatch.setattr(career_scan, "provider_chain", lambda *a, **k: ["firecrawl", "direct"])
    scrapes_by_pair: dict[str, int] = {"Pune": 0, "Remote": 0}
    current_loc = {"val": ""}

    def fake_post(path, body, timeout=90):
        if path == "/scrape":
            scrapes_by_pair[current_loc["val"]] += 1
            return {"data": {"json": {"jobs": []}}}
        tag = "pune" if "Pune" in body["query"] else "remote"
        return {"data": {"web": [{"url": f"https://{tag}{i}.example.com/careers"} for i in range(4)]}}

    monkeypatch.setattr(career_scan, "_post", fake_post)
    monkeypatch.setattr(cpf, "safe_fetch_page", lambda url: (True, url, "<html><body>Careers</body></html>", [], 200, ""))
    monkeypatch.setattr(career_scan, "_fetch_direct", lambda url: ("", []))

    state = cd.new_state()
    state["total_pairs"] = 2
    for loc in ("Pune", "Remote"):
        current_loc["val"] = loc
        cd.discover(prof, "DevOps Engineer", loc, state=state, log=lambda *a: None)

    assert scrapes_by_pair["Pune"] == 2
    assert scrapes_by_pair["Remote"] == 2
    assert scrapes_by_pair["Pune"] + scrapes_by_pair["Remote"] == cd.MAX_FIRECRAWL_SCRAPES_PER_RUN


# ------------------------------------------------------------------ Item 6: plain salary-range decline wording
def test_item6_review_reason_plain_words_for_declined_salary_ranges():
    """Production change that makes it fail: keeping 'saved answer declined this required consent' on salary ranges."""
    raw = {
        "status": "unresolved",
        "reason_code": "ats_unanswered",
        "reason": (
            "required fields not answerable: "
            "$36,000 to $45,000 per year (saved answer declined this required consent); "
            "$46,000 or more per year (saved answer declined this required consent) "
            "(answer in the app under form_questions; employer-specific answers stay with this company)"
        ),
    }
    out = selected_apply.review_reason(raw, "career", "https://job-boards.greenhouse.io/particle41/jobs/542")
    assert "You answered No to every salary range this form offers" in out["reason"]
    assert "declined this required consent" not in out["reason"]


def test_item6_review_reason_leaves_non_salary_consent_alone():
    """A genuine privacy/data-processing consent decline keeps its consent wording."""
    raw = {
        "status": "unresolved",
        "reason_code": "ats_unanswered",
        "reason": "required fields not answerable: I agree to the privacy policy (saved answer declined this required consent)",
    }
    out = selected_apply.review_reason(raw, "career", "https://job-boards.greenhouse.io/acme/jobs/1")
    assert "declined this required consent" in out["reason"]
    assert "salary range" not in out["reason"]
