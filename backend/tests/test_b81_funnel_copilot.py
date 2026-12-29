"""Tests for Build 81 (Funnel Analytics + review fit/copilot flags) and Build 82 (WebView Copilot)."""
from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

import api
import apply_confirm
import copilot
import core
import documents
import form_qa
import funnel
import review_inbox


def _seed_job(title, company, url, *, score=80, state="needs_review", sub_att=False, reason_code="company_site_manual"):
    now = core.now_iso()
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source,url,title,company,location,status,score,matched,apply_url) "
            "VALUES('career',?,?,?,'India',?,?,'[]',?)",
            (url, title, company, state, score, url),
        ).lastrowid
        tid = db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,?,0,?,?,?,?,?)",
            (uuid.uuid4().hex, jid, "career", url, state, "new", now, now,
             json.dumps({"status": state, "submission_attempted": sub_att, "reason_code": reason_code})),
        ).lastrowid
    return jid, tid


def test_funnel_report_counts_stages_portals_and_fit_bands_without_pii():
    _seed_job("Cloud Engineer", "Acme", "https://boards.greenhouse.io/acme/jobs/1",
              score=85, state="applied", sub_att=True, reason_code="")
    _seed_job("SRE", "Beta", "https://jobs.smartrecruiters.com/beta/744000123",
              score=72, state="human_check", sub_att=False, reason_code="human_verification")
    _seed_job("Ops", "Gamma", "https://gamma.wd1.myworkdayjobs.com/ext/job/R1",
              score=40, state="form_unconfirmed", sub_att=True, reason_code="submission_unconfirmed")

    rep = funnel.report()
    by_key = {s["key"]: s["count"] for s in rep["stages"]}
    assert by_key["discovered"] == 3
    assert by_key["high_fit"] == 2
    assert by_key["attempted"] == 3
    assert by_key["submitted"] == 2
    assert by_key["confirmed"] == 1

    portals = {p["portal"]: p for p in rep["by_portal"]}
    assert portals["greenhouse"]["applied"] == 1
    assert portals["smartrecruiters"]["copilot_recommended"] is True
    assert portals["smartrecruiters"]["blocked"] == 1

    bands = {b["band"]: b for b in rep["by_fit"]}
    assert bands["strong"]["jobs"] == 2
    assert bands["low"]["jobs"] == 1

    dumped = json.dumps(rep).lower()
    assert "acme" not in dumped and "greenhouse.io/acme" not in dumped


def test_review_inbox_attaches_score_fit_band_and_copilot_eligible():
    _seed_job("Cloud Eng", "Acme", "https://boards.greenhouse.io/acme/jobs/9",
              score=82, state="needs_review", sub_att=False, reason_code="company_site_manual")
    _seed_job("Support", "Beta", "https://careers.beta.com/jobs/2",
              score=35, state="needs_review", sub_att=False, reason_code="company_site_manual")
    items = {i["company"]: i for i in review_inbox.items()}
    assert items["Acme"]["score"] == 82
    assert items["Acme"]["fit_band"] == "strong"
    assert items["Acme"]["copilot_eligible"] is True
    assert items["Beta"]["fit_band"] == "low"
    assert items["Beta"]["copilot_eligible"] is True


@pytest.mark.parametrize(("raw", "ok"), [
    ("https://jobs.smartrecruiters.com/acme/123", True),
    ("http://careers.example.com/job/1", True),
    ("javascript:alert(1)", False),
    ("file:///etc/passwd", False),
    ("https://127.0.0.1/admin", False),
    ("https://user:pass@example.com/job", False),
    ("https://localhost/job", False),
])
def test_copilot_safe_url(raw, ok):
    assert bool(copilot.safe_url(raw)) is ok


def test_copilot_payload_excludes_ask_and_blocked_docs_and_scopes_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "docs_dir", lambda: tmp_path)
    documents.save_upload("cover_letter", b"%PDF-1.4 cover", "cover.pdf")
    documents.save_upload("payslips", b"%PDF-1.4 slip", "payslip.pdf")
    jid, _ = _seed_job("DevOps", "Acme", "https://jobs.smartrecruiters.com/acme/1", score=80)

    # Company-scoped answer for Beta must NOT leak to Acme; global answer MUST appear.
    with form_qa._db() as db:
        db.execute("INSERT INTO form_qa(qkey,question,answer,company,scope,asked_at,answered_at) VALUES(?,?,?,?,?,?,?)",
                   (form_qa.key("Why Beta"), "Why Beta?", "Beta secret", "Beta", "beta", core.now_iso(), core.now_iso()))
        db.execute("INSERT INTO form_qa(qkey,question,answer,company,scope,asked_at,answered_at) VALUES(?,?,?,?,?,?,?)",
                   (form_qa.key("Notice period"), "Notice period?", "30 days", "", "", core.now_iso(), core.now_iso()))

    prof = {"applicant": {"name": "Jane Doe", "email": "jane@example.com", "phone": "9999900000",
                          "location": {"city": "Pune", "country": "India"}}}
    data = copilot.payload(jid, profile=prof)
    doc_types = {d["doc_type"] for d in data["auto_docs"]}
    assert "cover_letter" in doc_types
    assert "payslips" not in doc_types
    assert "pan" not in doc_types
    answers = [a["answer"] for a in data["saved_answers"]]
    assert "30 days" in answers
    assert "Beta secret" not in answers


def test_copilot_js_fills_shadow_dom_skips_sensitive_fields_and_never_clicks_submit():
    from conftest import launch_chromium

    fields = {"full_name": "Jane Doe", "email": "jane@example.com", "phone": "9999900000", "country": "India"}
    js = copilot._build_autofill_js(fields, [])
    gen = launch_chromium()
    br = next(gen)
    page = br.new_page()
    try:
        page.set_content("""
        <html><body>
          <form onsubmit="window.__submitted=true;return false;">
            <label for="fn">Full Name *</label><input id="fn" type="text" required>
            <label for="em">Email *</label><input id="em" type="email" required>
            <label for="pw">Password *</label><input id="pw" type="password" required>
            <label for="pan">PAN Number *</label><input id="pan" type="text" required>
            <label for="otp">Verification Code *</label><input id="otp" type="text" required>
            <label for="ct">Country</label><select id="ct"><option value="">--</option><option value="in">India</option></select>
            <label for="why">Why us? *</label><textarea id="why" required></textarea>
            <button type="submit" onclick="window.__clicked=true">Submit Application</button>
          </form>
          <div id="sh"></div>
          <script>
            const r = document.getElementById('sh').attachShadow({mode:'open'});
            r.innerHTML = '<label for="ph">Phone</label><input id="ph" type="tel">';
          </script>
        </body></html>
        """)
        summary = json.loads(page.evaluate(js))
        assert summary["filled"] == 4  # full_name, email, country, shadow phone
        assert summary["missing"] == 1  # why textarea
        assert page.eval_on_selector("#fn", "e => e.value") == "Jane Doe"
        assert page.eval_on_selector("#em", "e => e.value") == "jane@example.com"
        assert page.eval_on_selector("#ct", "e => e.value") == "in"
        assert page.evaluate("document.getElementById('sh').shadowRoot.getElementById('ph').value") == "9999900000"
        assert page.eval_on_selector("#pw", "e => e.value") == ""
        assert page.eval_on_selector("#pan", "e => e.value") == ""
        assert page.eval_on_selector("#otp", "e => e.value") == ""
        assert page.evaluate("!window.__submitted && !window.__clicked") is True
        assert "f59e0b" in page.eval_on_selector("#why", "e => e.style.outline") or "245, 158, 11" in page.eval_on_selector("#why", "e => e.style.outline")
    finally:
        page.close()
        next(gen, None)


def test_copilot_mark_submitted_enters_apply_confirm_and_respects_applied(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    jid, tid = _seed_job("SRE", "Acme", "https://jobs.smartrecruiters.com/acme/55", state="human_check", sub_att=False)
    done_jid, _ = _seed_job("DevOps", "Beta", "https://boards.greenhouse.io/beta/1", state="applied", sub_att=True)
    client = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})

    fres = client.get("/api/v1/analytics/funnel")
    assert fres.status_code == 200 and "stages" in fres.json()

    mres = client.post("/api/v1/copilot/mark-submitted", json={"job_id": jid, "task_id": tid})
    assert mres.status_code == 200 and mres.json()["state"] == "form_unconfirmed"
    cands = [c for c in apply_confirm.candidates(14) if c["open"] and c["job_id"] == jid]
    assert len(cands) == 1

    # Already-applied job must never be downgraded back to form_unconfirmed.
    dres = client.post("/api/v1/copilot/mark-submitted", json={"job_id": done_jid})
    assert dres.status_code == 200 and dres.json()["already_applied"] is True
    assert dres.json()["state"] == "applied"
