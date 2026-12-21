"""TDD tests for Bugs 2 & 9: LinkedIn saved resume reuse, Infosys redirect diagnostics, and TraceLink HTTP 403 gh_jid fallback."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import career_apply as ca
import career_apply_browser as cb
import core
import notify
import selected_apply
from conftest import launch_chromium

PROFILE = {
    "applicant": {
        "name": "Yash Jadhav",
        "email": "yash@example.invalid",
        "phone": "+919876543210",
        "experience_years": "2",
        "work_authorization": "Yes",
        "requires_sponsorship": "No",
        "at_least_18": True,
        "willing_to_relocate": "Yes",
        "headline": "DevOps Engineer",
        "linkedin": "https://linkedin.com/in/yash-jadhav",
        "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
        "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "VVP", "graduation_year": "2025"},
    },
    "experience": {"current_company": "Setoo", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 600000, "current_ctc_inr": 0, "notice_period_days": 15},
    "search": {"skills": ["Kubernetes", "AWS", "Docker"]},
}


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 2000)


def _linkedin_resume_html(cards_spec):
    radios = []
    for idx, (label, doc_id, checked) in enumerate(cards_spec):
        chk = "checked" if checked else ""
        val = f'value="{doc_id}"' if doc_id else ""
        radios.append(
            f'<div aria-label="{label}">'
            f'<input id="card_{idx}" aria-label="{label}" type="radio" name="resume-group" {val} {chk}>'
            f'<label for="card_{idx}"></label><span>{label}</span></div>'
        )
    return f"""<!doctype html><html><body><div role="dialog" id="ea-modal"><h2>Apply to Acme</h2>
    <h3>Resume</h3><div id="cards">{"".join(radios)}</div>
    <button type="button" onclick="window.uploadCalls++">Upload resume</button>
    <input id="file" type="file" accept=".pdf" hidden onchange="window.uploadCalls++">
    <button type="button">Next</button>
    <script>window.uploadCalls = 0;</script></div></body></html>"""


def test_bug2_linkedin_reuses_proven_resume_card_with_copy_suffix_before_uploading(browser, tmp_path):
    pdf = tmp_path / "data" / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nyash resume\n")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    # Owner previously uploaded Resume_Yash_2.pdf (recorded in resume:meta); LinkedIn displays "Resume_Yash (2).pdf".
    core.kv_set("resume:meta", {"original_filename": "Resume_Yash_2.pdf", "sha256": digest})
    core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes AWS")

    page = browser.new_page()
    try:
        page.set_content(_linkedin_resume_html([
            ("Other_Old_CV.pdf", "doc-old", True),
            ("Resume_Yash (2).pdf", "doc-yash-2", False),
        ]))
        res = {}
        ok = cb._linkedin_resume_step(page, F, dry=False, res=res)
        assert ok is True, res
        assert res["resume_action"] == "selected_existing"
        assert page.evaluate("window.uploadCalls") == 0
        assert page.locator("#card_1").is_checked()
        assert core.kv_get("linkedin_resume_sha256") == digest
        assert core.kv_get("linkedin_resume_card")["value"] == "doc-yash-2"
        assert core.kv_get("linkedin_resume_upload_blocked") == ""
    finally:
        page.close()


def test_bug2_linkedin_reuses_when_sha256_matches_and_duplicate_named_cards_exist(browser, tmp_path):
    pdf = tmp_path / "data" / "Yash_Jadhav_Resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nsame\n")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    core.kv_set("linkedin_resume_sha256", digest)
    core.kv_set("linkedin_resume_card", {"sha256": digest, "name": "Yash_Jadhav_Resume.pdf", "value": "doc-b"})
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes")

    page = browser.new_page()
    try:
        page.set_content(_linkedin_resume_html([
            ("Yash_Jadhav_Resume.pdf", "doc-a", True),
            ("Yash_Jadhav_Resume.pdf", "doc-b", False),
        ]))
        res = {}
        ok = cb._linkedin_resume_step(page, F, dry=False, res=res)
        assert ok is True, res
        assert res["resume_action"] == "selected_existing"
        assert page.locator("input[value='doc-b']").is_checked()
        assert page.evaluate("window.uploadCalls") == 0
    finally:
        page.close()


def test_bug9_unverified_redirect_captures_screenshot_and_destination(browser, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nsynthetic\n")
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes")
    start = "https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-1"
    dest = "https://external-portal.example/apply/1"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.route("**/*", lambda route: route.fulfill(
        status=200, content_type="text/html",
        body=(f'<!doctype html><html><script>location.replace({json.dumps(dest)});</script></html>'
              if route.request.url == start else
              '<!doctype html><html><body><h1>Platform Engineer</h1><p>Other</p></body></html>'),
    ))
    try:
        res = ca.apply_one(ctx, {"id": 156, "url": start, "title": "Platform Engineer", "company": "Infosys"},
                           F, dry=False, shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert res["reason_code"] == "unverified_redirect"
    assert res["screenshot"] and Path(res["screenshot"]).is_file()
    assert res.get("redirect_url") == dest


def test_bug9_same_brand_subdomain_redirect_allowed_before_submit(browser, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nsynthetic\n")
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes")
    start = "https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-2"
    dest = "https://careers.infosys.com/apply/123"
    form = ('<!doctype html><html><head><title>Platform Engineer - Infosys</title></head><body>'
            '<h1>Platform Engineer</h1><p>Infosys</p><form>'
            '<label for="fn">First name *</label><input id="fn" name="first_name" required>'
            '<label for="ln">Last name *</label><input id="ln" name="last_name" required>'
            '<label for="em">Email *</label><input id="em" name="email" type="email" required>'
            '<label for="ph">Phone *</label><input id="ph" name="phone" type="tel" required>'
            '<label for="cv">Resume/CV *</label><input id="cv" name="resume" type="file" required>'
            '<button type="submit">Submit application</button></form></body></html>')
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.route("**/*", lambda route: route.fulfill(
        status=200, content_type="text/html",
        body=(f'<!doctype html><html><script>location.replace({json.dumps(dest)});</script></html>'
              if route.request.url == start else form),
    ))
    try:
        res = ca.apply_one(ctx, {"id": 157, "url": start, "title": "Platform Engineer", "company": "Infosys"},
                           F, dry=True, shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert res["status"] == "dry_filled", res


def test_bug9_tracelink_403_with_gh_jid_falls_back_to_greenhouse_and_hard_403_is_not_retryable(browser, tmp_path, monkeypatch):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nsynthetic\n")
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes")

    blocked_url = "https://www.tracelink.com/about/culture-and-careers/jobs?gh_jid=5232181007"
    gh_url = "https://job-boards.greenhouse.io/tracelinkinc/jobs/5232181007"

    def fake_requests_get(url, **kw):
        if "/tracelinkinc/jobs/5232181007" in url:
            return SimpleNamespace(status_code=200, json=lambda: {
                "title": "Cloud Engineer II",
                "absolute_url": gh_url,
            })
        return SimpleNamespace(status_code=404, json=lambda: {})

    import career_resolve
    monkeypatch.setattr(career_resolve.requests, "get", fake_requests_get)

    gh_form = ('<!doctype html><html><head><title>Cloud Engineer II</title></head><body>'
               '<h1>Cloud Engineer II</h1><p>TraceLink</p><form>'
               '<label for="fn">First name *</label><input id="fn" name="first_name" required>'
               '<label for="ln">Last name *</label><input id="ln" name="last_name" required>'
               '<label for="em">Email *</label><input id="em" name="email" type="email" required>'
               '<label for="ph">Phone *</label><input id="ph" name="phone" type="tel" required>'
               '<label for="cv">Resume/CV *</label><input id="cv" name="resume" type="file" required>'
               '<button type="submit">Submit application</button></form></body></html>')

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.route("**/*", lambda route: (
        route.fulfill(status=403, content_type="text/html", body="<h1>403 Forbidden</h1>")
        if route.request.url == blocked_url else
        route.fulfill(status=200, content_type="text/html", body=gh_form)
    ))
    try:
        res = ca.apply_one(ctx, {"id": 24, "url": blocked_url, "title": "Cloud Engineer II", "company": "TraceLink"},
                           F, dry=True, shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert res["status"] == "dry_filled", res
    assert res.get("verified_url") == gh_url

    # Hard 403 on career without fallback must NOT keep returning 'retryable'
    assert selected_apply.result_state({
        "status": "error",
        "reason_code": "access_denied",
        "application_method": "career",
        "submission_attempted": False,
    }) == "failed"
