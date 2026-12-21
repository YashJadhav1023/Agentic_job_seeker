"""TDD tests for Bugs 2 & 9: LinkedIn saved resume reuse, Infosys redirect diagnostics, and TraceLink HTTP 403 gh_jid fallback."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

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
    <button type="button" onclick="document.getElementById('file').click()">Upload resume</button>
    <input id="file" type="file" accept=".pdf" hidden onchange="refuseUpload()">
    <button type="button">Next</button>
    <script>window.uploadCalls = 0;
    function refuseUpload() {{
        window.uploadCalls++;
        const alert = document.createElement('div');
        alert.setAttribute('role', 'alert');
        alert.textContent = 'Failed to upload resume. Please try again.';
        document.getElementById('ea-modal').append(alert);
    }}
    </script></div></body></html>"""


@pytest.mark.parametrize("card_name, expected", [("Resume_Yash (2).pdf", False), ("Resume_Yash_2.pdf", True)])
def test_bug2_linkedin_refusal_requires_exact_normalized_name(browser, tmp_path, monkeypatch, card_name, expected):
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 5000)
    pdf = tmp_path / "data" / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nyash resume\n")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    # A literal _2 is part of the owner's filename, not a duplicate marker.
    core.kv_set("resume:meta", {"original_filename": "Resume_Yash_2.pdf", "sha256": digest})
    old_digest = "a" * 64
    old_card = {"sha256": old_digest, "name": "Other_Old_CV.pdf", "value": "doc-old"}
    core.kv_set("linkedin_resume_sha256", old_digest)
    core.kv_set("linkedin_resume_card", old_card)
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes AWS")

    page = browser.new_page()
    try:
        page.set_content(_linkedin_resume_html([
            ("Other_Old_CV.pdf", "doc-old", True),
            (card_name, "doc-yash-2", False),
        ]))
        preview = {}
        assert cb._linkedin_resume_step(page, F, dry=True, res=preview)
        assert preview["resume_action"] == "would_upload"
        assert page.evaluate("window.uploadCalls") == 0
        assert page.locator("#card_0").is_checked()

        res = {}
        state = {}
        ok = cb._linkedin_resume_step(page, F, dry=False, res=res, state=state)
        assert ok is expected, res
        if expected:
            assert res["resume_action"] == "selected_existing"
            assert page.locator("#card_1").is_checked()
        else:
            assert res["reason_code"] == "resume_not_selected"
            assert not state
            assert page.locator("#card_0").is_checked()
        assert page.evaluate("window.uploadCalls") == 1
        assert core.kv_get("linkedin_resume_sha256") == old_digest
        assert core.kv_get("linkedin_resume_card") == old_card
        assert bool(core.kv_get("linkedin_resume_upload_blocked")) is not expected
    finally:
        page.close()


@pytest.mark.parametrize("known_older", ["history", "document_id"])
def test_bug2_linkedin_copy_suffix_does_not_match_older_resume(browser, tmp_path, monkeypatch, known_older):
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 5000)
    pdf = tmp_path / "data" / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\nnew version\n")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    core.kv_set("resume:meta", {"original_filename": "Resume_Yash (2).pdf", "sha256": digest})
    old_digest = hashlib.sha256(b"%PDF-1.4\nolder version\n").hexdigest()
    if known_older == "history":
        history = tmp_path / "data" / "resumes"
        history.mkdir()
        (history / "20261219-100000_Resume_Yash (2).pdf").write_bytes(b"%PDF-1.4\nolder version\n")
    else:
        core.kv_set("linkedin_resume_sha256", old_digest)
        core.kv_set("linkedin_resume_card", {"sha256": old_digest, "name": "Resume_Yash (2).pdf", "value": "doc-old"})
    F = ca.facts({**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}, "Kubernetes")

    page = browser.new_page()
    try:
        page.set_content(_linkedin_resume_html([
            ("Other_Old_CV.pdf", "doc-other", True),
            ("Resume_Yash (2).pdf", "doc-old", False),
        ]))
        res = {}
        assert cb._linkedin_resume_step(page, F, dry=False, res=res) is False
        assert res["reason_code"] == "resume_not_selected"
        assert page.evaluate("window.uploadCalls") == 1
        assert page.locator("#card_0").is_checked()
        assert core.kv_get("linkedin_resume_sha256") == (old_digest if known_older == "document_id" else None)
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
                "company_name": "TraceLink Inc.",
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


@pytest.mark.parametrize("suffix", [
    "com.sg", "co.id", "com.mx", "com.cn", "co.kr", "com.tr", "net.au", "org.au",
    "com.tw", "com.hk", "com.my", "co.il", "co.nz", "co.za", "co.uk", "org.uk",
])
def test_same_brand_does_not_confuse_public_suffix_with_company(suffix):
    assert not cb._same_brand_subdomain(f"https://first.{suffix}/jobs/1", f"https://second.{suffix}/jobs/2", "Second")
    assert cb._same_brand_subdomain(f"https://www.first.{suffix}/jobs/1", f"https://careers.first.{suffix}/jobs/1", "First")


@pytest.mark.parametrize("host", [
    "breezy.hr", "recruitee.com", "web.app", "firebaseapp.com", "notion.site",
    "force.com", "site.com", "webflow.io", "workers.dev",
    "duckdns.org", "nip.io", "sslip.io", "xip.io", "fly.dev", "railway.app", "glitch.me",
    "replit.app", "deno.dev", "surge.sh", "appspot.com", "cloudfront.net", "s3.amazonaws.com",
])
def test_same_brand_refuses_shared_hosting_domains(host):
    assert not cb._same_brand_subdomain(f"https://first.{host}/jobs/1", f"https://second.{host}/jobs/2", host.split(".")[0])


def test_same_brand_requires_employer_ownership_for_a_different_host():
    assert not cb._same_brand_subdomain("https://acme.com", "https://careers.acme.com/jobs", "Other")
    assert not cb._same_brand_subdomain("https://acme.com", "https://careers.acme.com/jobs")
    assert cb._same_brand_subdomain("https://acme.com", "https://www.acme.com/jobs")


def test_same_brand_refuses_empty_userinfo():
    assert not cb._same_brand_subdomain("https://www.acme.com/jobs/1", "https://@careers.acme.com/jobs/1", "Acme")
    assert not cb._same_application_origin("https://careers.acme.com/jobs/1", "https://@careers.acme.com/jobs/1")


@pytest.mark.parametrize("dest, expected", [
    ("https://user:password@external.example/apply/1?token=abc", None),
    ("https://@external.example/apply/1", None),
    ("https://external.example/apply/1?token=abc&email=test@example.invalid#code=xyz",
     "https://external.example/apply/1"),
])
def test_unverified_redirect_diagnostic_never_exposes_userinfo_or_query(dest, expected):
    job = {"url": "https://acme.example/jobs/1"}
    res = {"submission_attempted": False}
    assert cb._route_changed(job, res, SimpleNamespace(url=dest), after_click=True)
    assert res.get("redirect_url") == expected
    assert res["reason_code"] == "unverified_redirect"


@pytest.mark.parametrize("title, board_payload, accepted", [
    ("", {"title": "Cloud Engineer II", "company_name": "TraceLink"}, False),
    ("Cloud Engineer II", {"title": "", "company_name": "TraceLink"}, False),
    ("Cloud Engineer II", {"title": "Data Engineer", "company_name": "TraceLink"}, False),
    ("Cloud Engineer II", {"title": "Cloud Engineer II", "company_name": "OtherCorp"}, False),
    ("Cloud Engineer II", {"title": "Cloud Engineer II",
                           "absolute_url": "https://job-boards.greenhouse.io/tracelink/jobs/123"}, False),
    ("Cloud Engineer II", {"title": "Cloud Engineer II", "company_name": "TraceLink Inc."}, True),
    ("Cloud Engineer II", {"title": "Cloud Engineer II",
                           "absolute_url": "https://careers.tracelink.com/posting?id=123"}, True),
])
def test_greenhouse_fallback_requires_title_and_board_ownership(monkeypatch, title, board_payload, accepted):
    import career_resolve
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(status_code=200, json=lambda: board_payload)

    monkeypatch.setattr(career_resolve.requests, "get", get)
    url = "https://www.tracelink.com/careers?gh_jid=123"
    job = {"title": title, "company": "TraceLink"}
    result = cb._fallback_greenhouse_from_403(url, job)
    assert bool(result) is accepted
    assert not any("/www/jobs/" in call for call in calls)
    if not title:
        assert not calls


def test_greenhouse_fallback_does_not_probe_generic_company_or_www(monkeypatch):
    import career_resolve
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("unowned probe"))
    assert not cb._fallback_greenhouse_from_403(
        "https://www.example.com/careers?gh_jid=123", {"title": "Cloud Engineer II", "company": "Tech Corp"})


def test_greenhouse_fallback_stops_before_each_http_probe(monkeypatch, tmp_path):
    import career_resolve
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        (tmp_path / "data" / "STOP").touch()
        return SimpleNamespace(status_code=404)

    monkeypatch.setattr(career_resolve.requests, "get", get)
    job = {"title": "Cloud Engineer II", "company": "TraceLink"}
    assert not cb._fallback_greenhouse_from_403("https://tracelink.com/careers?gh_jid=123", job)
    assert len(calls) == 1


@pytest.mark.parametrize("method, blocked, second_response, expected", [
    ("linkedin", False, 200, False),
    ("career", True, 200, False),
    ("career", False, None, False),
    ("career", False, 403, False),
    ("career", False, 200, True),
])
def test_greenhouse_fallback_reserves_destination_before_navigation(
        monkeypatch, method, blocked, second_response, expected):
    start = "https://tracelink.com/careers?gh_jid=123"
    target = "https://job-boards.greenhouse.io/tracelink/jobs/123"
    job = {"url": start, "title": "Cloud Engineer II", "company": "TraceLink"}
    events = []

    def goto(url, **kwargs):
        events.append(("goto", url))
        if url == start:
            return SimpleNamespace(status=403)
        return None if second_response is None else SimpleNamespace(status=second_response)

    def fallback(url, passed_job):
        events.append(("fallback", url))
        assert passed_job["url"] == start
        return target

    def reserve(passed_job, url, *, dry):
        assert passed_job["url"] == start and dry is True
        events.append(("reserve", url))
        return {"status": "cancelled", "reason_code": "active_task"} if blocked else None

    monkeypatch.setattr(cb, "_fallback_greenhouse_from_403", fallback)
    monkeypatch.setattr(selected_apply, "reserve_redirect", reserve)
    monkeypatch.setattr(cb, "_blocked", lambda *args: False)
    ctx = Mock()
    ctx.new_page.return_value.goto.side_effect = goto
    verified = []
    monkeypatch.setattr(cb, "_route_changed", lambda j, *a, **kw: verified.append(j["_verified_origin"]) or True)
    res = cb.apply_one(ctx, job, {}, dry=True, platform=method)
    expected_events = [("goto", start)]
    if method == "career":
        expected_events += [("fallback", start), ("reserve", target)]
        if not blocked:
            expected_events.append(("goto", target))
    assert events == expected_events
    if blocked:
        assert res["reason_code"] == "active_task"
    assert verified == ([target] if expected else [])
    if expected:
        assert res["verified_url"] == target and res["ats"] == "greenhouse"
        assert not res.get("reason_code") and not res["reason"]
    elif not blocked:
        assert res["reason_code"] == "access_denied"


def test_greenhouse_fallback_stop_after_probe_prevents_reservation_and_navigation(monkeypatch, tmp_path):
    start = "https://tracelink.com/careers?gh_jid=123"
    target = "https://job-boards.greenhouse.io/tracelink/jobs/123"
    calls = []

    def fallback(*args):
        (tmp_path / "data" / "STOP").touch()
        return target

    def goto(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(status=401)

    monkeypatch.setattr(cb, "_fallback_greenhouse_from_403", fallback)
    monkeypatch.setattr(selected_apply, "reserve_redirect", lambda *a, **kw: pytest.fail("STOP was ignored"))
    monkeypatch.setattr(cb, "_blocked", lambda *args: False)
    ctx = Mock()
    ctx.new_page.return_value.goto.side_effect = goto
    res = cb.apply_one(ctx, {"url": start, "title": "Cloud Engineer II"}, {}, dry=True)
    assert res["status"] == "stopped"
    assert "reason_code" not in res
    assert calls == [start]
