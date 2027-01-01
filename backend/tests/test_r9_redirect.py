"""Round 9 redirect and duplicate submit-control regressions (WR-C-redirect).

All pages are served locally via ctx.route (nothing leaves the machine). Synthetic profile only.
"""
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
import core
import notify
from conftest import launch_chromium

PROFILE = {
    "applicant": {
        "name": "Asha Rao",
        "email": "asha@example.invalid",
        "phone": "+919876543210",
        "experience_years": "2",
        "work_authorization": "Yes",
        "requires_sponsorship": "No",
        "at_least_18": True,
        "willing_to_relocate": "Yes",
        "headline": "DevOps Engineer",
        "linkedin": "https://linkedin.com/in/asha-rao",
        "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
        "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": "2024"},
    },
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 600000, "current_ctc_inr": 0, "notice_period_days": 30},
    "search": {"skills": ["Kubernetes", "AWS"]},
}

FORM_HTML = """<!doctype html><html><head><title>{page_title}</title></head><body>
<h1>{heading}</h1><p>{company}</p>
{outside_header}
<form id="app-form" onsubmit="event.preventDefault();{on_submit}">
  <label for="fn">First name *</label><input id="fn" name="first_name" required>
  <label for="ln">Last name *</label><input id="ln" name="last_name" required>
  <label for="em">Email *</label><input id="em" type="email" name="email" required>
  <label for="ph">Phone *</label><input id="ph" type="tel" name="phone" required>
  <label for="cv">Resume/CV *</label><input id="cv" type="file" name="resume" required>
  {extra_buttons}
  <button type="submit" onclick="fetch('/__event/form_submit')">Submit application</button>
</form>
</body></html>"""

THANKS_JS = "fetch('/__event/submitted', {method:'POST'}); document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>';"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 600)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%synthetic\n")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Worked at Beta Corp on Kubernetes")


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def _redirect_html(target):
    import json
    return f"<!doctype html><html><head><script>window.location.replace({json.dumps(target)});</script></head><body>Redirecting...</body></html>"


def _run(browser, F, tmp_path, start_url, routes, *, dry=False, job=None):
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)

    def handle(route):
        u = route.request.url
        if "/__event/" in u:
            events.append(u.rsplit("/__event/", 1)[1])
            return route.fulfill(status=204, body="")
        spec = routes.get(u) or routes.get(u.split("?")[0].split("#")[0])
        if spec is None:
            return route.abort()
        return route.fulfill(status=200, content_type="text/html", body=spec)

    ctx.route("**/*", handle)
    try:
        res = ca.apply_one(
            ctx,
            {"id": 392, "url": start_url, "title": "DevOps Engineer", "company": "Acme Corp", **(job or {})},
            F,
            dry,
            shot_dir=tmp_path / "shots",
            step_pause_ms=20,
        )
    finally:
        ctx.close()
    return res, events


def _form(**over):
    defaults = dict(
        page_title="DevOps Engineer - Acme Corp",
        heading="DevOps Engineer",
        company="Acme Corp",
        outside_header="",
        extra_buttons="",
        on_submit=THANKS_JS,
    )
    defaults.update(over)
    return FORM_HTML.format(**defaults)


# ---------------------------------------------------------------- Problem A: verified ATS redirects

@pytest.mark.parametrize("dry", [True, False])
def test_redirect_to_matching_ats_continues(browser, F, tmp_path, dry):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: _form(),
        },
        dry=dry,
    )
    assert res["status"] == ("dry_filled" if dry else "applied"), res
    if dry:
        assert events == []
        assert res["submission_attempted"] is False
    else:
        assert events == ["form_submit", "submitted"]
        assert res["submission_confirmed"] is True


def test_redirect_to_unrelated_host_aborts(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://unrelated-board.example/jobs/123"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: _form(),
        },
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_redirect_to_supported_ats_company_mismatch_aborts(browser, F, tmp_path):
    start = "https://click.appcast.io/track/123"
    target = "https://job-boards.greenhouse.io/otherco/jobs/999"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: _form(company="OtherCo"),
        },
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_redirect_to_supported_ats_title_mismatch_aborts(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/456"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: _form(page_title="Marketing Manager - Acme", heading="Marketing Manager"),
        },
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_redirect_after_submit_attempt_aborts(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _form(on_submit=f"window.location.href = '{target}';"),
            target: _form(),
        },
        dry=False,
    )
    assert res["status"] == "unconfirmed" and res["reason_code"] == "unverified_redirect", res
    assert res["submission_attempted"] is True and res["submission_confirmed"] is False
    assert events == ["form_submit"]


def test_redirect_to_login_wall_aborts(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123/login"
    login_html = """<!doctype html><html><head><title>DevOps Engineer - Acme</title></head><body>
    <h1>DevOps Engineer</h1><p>Sign in to apply</p>
    <form><label>Password <input type="password"></label><button type="submit">Sign in</button></form>
    </body></html>"""
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: login_html,
        },
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_redirect_to_captcha_wall_aborts(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    captcha_html = _form(extra_buttons="<div class='g-recaptcha' style='width:300px;height:80px'>captcha</div>")
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: captcha_html,
        },
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


# ---------------------------------------------------------------- Problem B: duplicate submit controls

@pytest.mark.parametrize("dry", [True, False])
def test_duplicate_header_apply_outside_form_prefers_inner_submit(browser, F, tmp_path, dry):
    url = "https://apply.workable.com/acme/j/123/apply/"
    header = '<div class="sticky-header"><button type="button" onclick="fetch(\'/__event/header_apply\')">Apply</button></div>'
    res, events = _run(
        browser, F, tmp_path, url,
        {url: _form(outside_header=header)},
        dry=dry,
    )
    assert res["status"] == ("dry_filled" if dry else "applied"), res
    if dry:
        assert events == []
        assert res["submission_attempted"] is False
    else:
        assert events == ["form_submit", "submitted"]
        assert res["submission_confirmed"] is True


def test_two_submit_controls_inside_form_still_stops(browser, F, tmp_path):
    url = "https://apply.workable.com/acme/j/123/apply/"
    extra = '<button type="submit" onclick="fetch(\'/__event/second_submit\')">Apply now</button>'
    res, events = _run(
        browser, F, tmp_path, url,
        {url: _form(extra_buttons=extra)},
        dry=False,
    )
    assert res["status"] == "unresolved", res
    assert "Multiple active navigation controls" in res["reason"]
    assert res["submission_attempted"] is False
    assert events == []


def test_two_submit_controls_none_inside_form_still_stops(browser, F, tmp_path):
    url = "https://careers.acme.example/jobs/devops"
    html = """<!doctype html><html><head><title>DevOps Engineer</title></head><body>
    <h1>DevOps Engineer</h1>
    <div role="dialog" aria-label="Job application">
      <label for="em">Email *</label><input id="em" type="email" required>
      <button type="button" onclick="fetch('/__event/sub1')">Apply</button>
      <button type="button" onclick="fetch('/__event/sub2')">Submit application</button>
    </div></body></html>"""
    res, events = _run(browser, F, tmp_path, url, {url: html}, dry=False)
    assert res["status"] == "unresolved", res
    assert "Multiple active navigation controls" in res["reason"]
    assert res["submission_attempted"] is False
    assert events == []
