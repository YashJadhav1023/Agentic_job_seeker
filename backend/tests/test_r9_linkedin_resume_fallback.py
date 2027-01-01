"""Tests for LinkedIn Easy Apply resume upload-URL refusal fallback to a unique matching saved card."""
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
import core
import notify
from conftest import launch_chromium

PROFILE = {
    "applicant": {
        "name": "Test Applicant",
        "email": "test.applicant@example.invalid",
        "phone": "+15550101234",
        "experience_years": "4",
        "work_authorization": "Yes",
        "requires_sponsorship": "No",
        "at_least_18": True,
        "willing_to_relocate": "Yes",
        "headline": "Backend Engineer",
        "linkedin": "https://linkedin.com/in/test-applicant",
        "location": {"city": "Austin", "state": "Texas", "country": "United States", "postal_code": "78701"},
        "education": {"highest_level": "Bachelor's", "degree": "B.S.", "university": "UT Austin", "graduation_year": "2022"},
    },
    "experience": {"current_company": "Alpha Inc", "current_title": "Backend Engineer"},
    "compensation": {"expected_ctc_inr": 0, "current_ctc_inr": 0, "notice_period_days": 30},
    "search": {"skills": ["Python", "Playwright", "SQL"]},
}

JOB = {"id": 408, "title": "Backend Engineer", "company": "Acme Corp"}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 5000)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "data" / "Test_Applicant_Resume.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4\n%synthetic\n")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Built Python and SQL services at Alpha Inc.")


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def _ctx(browser, pages):
    """Context serving synthetic LinkedIn URLs via ctx.route; nothing leaves the machine."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})

    def handle(route):
        base = route.request.url.split("?")[0].split("#")[0]
        body = pages.get(route.request.url) or pages.get(base)
        if route.request.method == "POST":
            return route.fulfill(status=200, body="{}")
        route.fulfill(status=200, content_type="text/html", body=body) if body else route.abort()

    ctx.route("**/*", handle)
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    return ctx, kept


def _resume_wizard(cards_spec):
    radios = []
    for idx, (label, doc_id, checked) in enumerate(cards_spec):
        chk = "checked" if checked else ""
        val = f'value="{doc_id}"' if doc_id else ""
        radios.append(
            f'<div><div role="button" tabindex="0"><p>PDF</p><p><span>{label}</span></p></div>'
            f'<div aria-label="{label}">'
            f'<input id="card_{idx}" aria-label="{label}" type="radio" name="resume-group" {val} {chk}>'
            f'<label for="card_{idx}"></label></div></div>'
        )
    return f"""<!doctype html><html><body>
    <h1>Backend Engineer</h1><p>Acme Corp</p>
    <dialog data-testid="dialog" open id="ea-modal">
      <div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">
        <section id="resumeStep">
          <h2>Apply to Acme Corp</h2>
          <p>Resume*</p>
          <fieldset role="radiogroup"><div id="cards">{"".join(radios)}</div></fieldset>
          <button type="button" id="uploadBtn" onclick="chooseResume()">Upload resume</button>
          <footer>
            <button type="button" id="nxt" data-easy-apply-next-button onclick="goNext()">Next</button>
          </footer>
        </section>
        <section id="reviewStep" hidden>
          <h3>Review your application</h3>
          <footer>
            <button type="button" id="sub" data-easy-apply-submit-button onclick="submitApp()">Submit application</button>
          </footer>
        </section>
      </div>
    </dialog>
    <script>
      window.uploadAttempts = 0;
      window.nextPresses = 0;
      window.submitted = 0;
      window.selectedCardName = null;
      window.selectedCardId = null;
      function refuseUpload() {{
        window.uploadAttempts++;
        const s = document.createElement('section');
        s.innerHTML = '<h2 data-testid="toasts-title">1 notification</h2>'
          + '<div><div role="alert"><p>Failed to get upload URL. Please try again.</p>'
          + '<button type="button" aria-label="Dismiss" onclick="this.closest(\\'section\\').remove()"></button></div></div>';
        document.querySelector('dialog').append(s);
      }}
      function chooseResume() {{
        const f = document.createElement('input');
        f.type = 'file'; f.accept = '.pdf'; f.hidden = true;
        f.onchange = () => refuseUpload();
        document.body.append(f);
        f.click();
      }}
      function goNext() {{
        window.nextPresses++;
        const sel = document.querySelector('#cards input[type=radio]:checked');
        window.selectedCardName = sel ? sel.getAttribute('aria-label') : null;
        window.selectedCardId = sel ? sel.id : null;
        document.getElementById('resumeStep').remove();
        document.getElementById('reviewStep').hidden = false;
      }}
      function submitApp() {{
        window.submitted++; fetch('/voyager/applications', {{method: 'POST'}});
        document.getElementById('ea-modal').innerHTML = '<p>Your application has been submitted.</p>';
      }}
    </script></body></html>"""


def _run(browser, F, tmp_path, cards_spec, dry=False, job_id="408001"):
    url = f"https://www.linkedin.com/jobs/view/{job_id}/"
    html = _resume_wizard(cards_spec)
    ctx, kept = _ctx(browser, {url: html})
    try:
        res = cb.apply_one(ctx, {**JOB, "url": url}, F, dry=dry, platform="linkedin",
                           shot_dir=tmp_path / "shots", step_pause_ms=20)
        metrics = {
            "uploadAttempts": kept["p"].evaluate("window.uploadAttempts || 0"),
            "nextPresses": kept["p"].evaluate("window.nextPresses || 0"),
            "submitted": kept["p"].evaluate("window.submitted || 0"),
            "selectedCardName": kept["p"].evaluate("window.selectedCardName"),
            "selectedCardId": kept["p"].evaluate("window.selectedCardId"),
            "checkedFirst": kept["p"].evaluate("Boolean(document.getElementById('card_0')?.checked)"),
        }
    finally:
        ctx.close()
    return res, metrics


def test_refused_upload_picks_unique_matching_saved_card_and_continues(browser, F, tmp_path):
    cards = [
        ("Old_Unrelated_Resume.pdf", "doc-other", True),
        ("Test_Applicant_Resume.pdf", "doc-match", False),
    ]
    res, m = _run(browser, F, tmp_path, cards, dry=False, job_id="408001")
    assert res["status"] == "applied", res
    assert res["resume_action"] == "selected_existing"
    assert m["uploadAttempts"] == 1
    assert m["nextPresses"] == 1
    assert m["submitted"] == 1
    assert m["selectedCardName"] == "Test_Applicant_Resume.pdf"


def test_refused_upload_matches_unique_card_from_data_resumes_history(browser, tmp_path):
    pdf = tmp_path / "data" / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%synthetic\n")
    history = tmp_path / "data" / "resumes"
    history.mkdir(parents=True, exist_ok=True)
    (history / "20261215-103000_Applicant_Custom_CV.pdf").write_bytes(b"%PDF-1.4\n%synthetic\n")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    F_hist = ca.facts(p, "Built Python and SQL services.")

    cards = [
        ("Another_Resume.pdf", "doc-1", True),
        ("Applicant_Custom_CV.pdf", "doc-2", False),
    ]
    res, m = _run(browser, F_hist, tmp_path, cards, dry=False, job_id="413001")
    # Codex P13: an older upload's name says nothing about the current file, so the runner stops instead.
    assert res["status"] == "unresolved", res
    assert res["reason_code"] == "resume_not_selected"
    assert m["nextPresses"] == 0
    assert m["submitted"] == 0


@pytest.mark.parametrize("cards,history_files", [
    (
        [("Test_Applicant_Resume.pdf", "doc-1", True), ("Test_Applicant_Resume.pdf", "doc-2", False)],
        [],
    ),
    (
        [("Test_Applicant_Resume.pdf", "doc-1", True), ("Applicant_History_CV.pdf", "doc-2", False)],
        ["20261215-103000_Applicant_History_CV.pdf"],
    ),
], ids=["two_same_name_cards", "two_history_or_profile_matches"])
def test_refused_upload_with_multiple_possible_cards_stops(browser, F, tmp_path, cards, history_files):
    if history_files:
        history = tmp_path / "data" / "resumes"
        history.mkdir(parents=True, exist_ok=True)
        for name in history_files:
            (history / name).write_bytes(b"%PDF-1.4\n%synthetic\n")
    res, m = _run(browser, F, tmp_path, cards, dry=False, job_id="408002")
    assert res["status"] == "unresolved", res
    assert res["reason_code"] == "resume_not_selected"
    assert m["uploadAttempts"] == 1
    assert m["nextPresses"] == 0
    assert m["submitted"] == 0


def test_refused_upload_with_no_matching_card_stops(browser, F, tmp_path):
    cards = [
        ("Some_Other_File.pdf", "doc-1", True),
        ("Different_CV.pdf", "doc-2", False),
    ]
    res, m = _run(browser, F, tmp_path, cards, dry=False, job_id="408003")
    assert res["status"] == "unresolved", res
    assert res["reason_code"] == "resume_not_selected"
    assert m["uploadAttempts"] == 1
    assert m["nextPresses"] == 0
    assert m["submitted"] == 0


def test_dry_run_never_uploads_or_changes_saved_card(browser, F, tmp_path):
    cards = [
        ("Old_Unrelated_Resume.pdf", "doc-other", True),
        ("Test_Applicant_Resume.pdf", "doc-match", False),
    ]
    res, m = _run(browser, F, tmp_path, cards, dry=True, job_id="408004")
    assert res["status"] == "dry_filled", res
    assert res["resume_action"] == "would_upload"
    assert m["uploadAttempts"] == 0
    assert m["submitted"] == 0
    assert m["selectedCardName"] == "Old_Unrelated_Resume.pdf"
    assert m["selectedCardId"] == "card_0"
