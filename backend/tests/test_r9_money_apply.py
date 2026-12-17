"""A salary question with no unit is answered from the profile only when the posting is in India.

decide() receives the job (location, country) and apply_one() adds the page text, so an India posting or a rupee sign on the
page makes the plain-rupee answer safe. Anything foreign or unknown stays unresolved and is asked in the app.
"""
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_decide as cad
import career_apply_fields as caf
import core
import notify
from conftest import launch_chromium

PROFILE = {
    "applicant": {
        "name": "Test Candidate", "email": "candidate@example.invalid", "phone": "+919876543210", "experience_years": "2",
        "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True, "willing_to_relocate": "Yes",
        "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
        "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": "2024"},
    },
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"current_ctc_inr": 450000, "expected_ctc_inr": 800000, "min_ctc_inr": 650000, "notice_period_days": 30},
    "search": {"skills": ["Kubernetes", "AWS"]},
}


def field(label, **k):
    d = {"kind": "text", "type": "text", "label": label, "name": "", "id": "", "autocomplete": "", "required": True,
         "value": "", "checked": False, "options": [], "maxlength": 0, "role": "", "i": "e1"}
    d.update(k)
    return d


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 700)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F():
    return caf.facts(PROFILE, "Worked at Beta Corp on Kubernetes")


@pytest.mark.parametrize("label,expected", [
    ("What is your expected CTC?", "800000"),
    ("What is your current CTC?", "450000"),
    ("What is your minimum CTC?", "650000"),
])
def test_decide_fills_a_unitless_ctc_question_for_an_india_posting(F, label, expected):
    act, val, _ = cad.decide(field(label), F, {"location": "Bengaluru, Karnataka, India"})
    assert (act, val) == ("fill", expected)


@pytest.mark.parametrize("label", ["What is your expected CTC?", "What is your current CTC?", "What is your minimum CTC?"])
@pytest.mark.parametrize("job", [{}, {"location": "Austin, TX, United States"}, {"location": "Remote", "country": "Canada"}])
def test_decide_leaves_a_unitless_ctc_question_unresolved_without_an_india_signal(F, label, job):
    assert cad.decide(field(label), F, job)[0] == "unresolved"


def test_decide_keeps_the_explicit_unit_answers(F):
    assert cad.decide(field("Expected CTC (LPA)"), F, {})[:2] == ("fill", "8")
    assert cad.decide(field("Minimum CTC (INR per annum)"), F, {})[:2] == ("fill", "650000")


def test_decide_reads_the_page_text_from_the_job(F):
    assert cad.decide(field("What is your expected CTC?"), F, {"page_text": "Salary band: ₹ 8,00,000 per annum"})[:2] == ("fill", "800000")
    assert cad.decide(field("What is your expected CTC?"), F, {"page_text": "Salary band: $90,000 USD"})[0] == "unresolved"


SALARY_FORM = """<!doctype html><title>Apply - Backend Engineer</title><body><h1>Backend Engineer</h1>
{posting}
<form id=f onsubmit="event.preventDefault()">
 <label for=fn>First name *</label><input id=fn name=first_name required>
 <label for=ln>Last name *</label><input id=ln name=last_name required>
 <label for=em>Email *</label><input id=em type=email name=email required>
 <label for=ctc>What is your expected CTC? *</label><input id=ctc name=ctc required>
 <button type=submit>Submit application</button>
</form></body>"""
URL = "https://careers.example.test/apply/backend-engineer"
JOB = {"id": 77, "url": URL, "title": "Backend Engineer", "company": "Acme"}


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def _preview(browser, F, tmp_path, posting):
    """Dry run on a synthetic company form; returns the apply_one result and the value left in the salary box."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    body = SALARY_FORM.format(posting=posting)
    ctx.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
              if route.request.url.split("?")[0] == URL else route.abort())
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    try:
        res = cb.apply_one(ctx, dict(JOB), F, True, shot_dir=tmp_path / "shots", step_pause_ms=20)
        page = kept.get("p")
        return res, (page.input_value("#ctc") if page else None)
    finally:
        ctx.close()


def test_apply_one_reads_the_rupee_sign_on_the_page(browser, F, tmp_path):
    res, ctc = _preview(browser, F, tmp_path, "<p>Salary band: ₹ 8,00,000 - 12,00,000 per annum.</p>")
    assert res["status"] == "dry_filled", res
    assert ctc == "800000"


def test_apply_one_does_not_guess_when_the_page_shows_dollars(browser, F, tmp_path):
    res, ctc = _preview(browser, F, tmp_path, "<p>Salary band: $90,000 - $120,000 USD per year.</p>")
    assert res["status"] == "unresolved", res
    assert "expected CTC" in res["reason"]
    assert ctc in ("", None)
