"""Regression fixture derived from LinkedIn's native radio/empty-label markup."""
import hashlib
from pathlib import Path

import pytest

import core
import career_apply_browser as cb
from test_career_apply import browser, site, fixture_url


# Trimmed, masked reconstruction of job 122 page 2 (15 Dec 2026).
# 100 radios, 78 named resume.pdf, first checked; empty associated labels.
# IDs/classes are generated, and no file input is present before clicking
# the explicit Upload resume button. The third card is a fake named example.
PAGE2_MARKUP = """
  <h3>Resume</h3>
  <div id="cards">
    <div aria-label="resume.pdf"><input id="r1" type="radio" name="docs" aria-label="resume.pdf" checked><label for="r1"></label><span>resume.pdf</span></div>
    <div aria-label="resume.pdf"><input id="r2" type="radio" name="docs" aria-label="resume.pdf"><label for="r2"></label><span>resume.pdf</span></div>
    <div aria-label="Example.pdf"><input id="r3" type="radio" name="docs" aria-label="Example.pdf"><label for="r3"></label><span>Example.pdf</span></div>
  </div>
  <button type="button" onclick="chooseResume()">Upload resume</button>
"""
UPLOAD_SCRIPT = """
<script>
let uploads=0;
function saveResume(file) {
    if (window.dropUpload) return;
    uploads++;
    const r=document.createElement('input');
    r.type='radio'; r.name='docs'; r.id='new'+uploads; r.value='fixture-doc-'+uploads;
    r.setAttribute('aria-label',file.name); cards.append(r); r.checked=true;
    localStorage.setItem('uploaded', file.name);
}
function chooseResume() {
    let f=document.getElementById('file');
    if(!f) {
        f=document.createElement('input'); f.id='file'; f.type='file'; f.accept='.pdf';
        f.hidden=true; f.onchange=()=>saveResume(f.files[0]);
        document.body.append(f);
    }
    f.click();
}
</script>
"""


@pytest.fixture
def resume(tmp_path):
    path = tmp_path / "resume.pdf"
    path.write_bytes(b"%PDF-1.4 fixture")
    return {"first": "Alex", "last": "Example", "resume_path": str(path)}


@pytest.fixture
def page(browser):
    p = browser.new_page()
    p.set_content('<div role="dialog"><h2>Apply to Example</h2>' + PAGE2_MARKUP +
                  '<input id="file" type="file" accept=".pdf" hidden onchange="saveResume(this.files[0])">'
                  '<button>Next</button></div>' + UPLOAD_SCRIPT)
    yield p
    p.close()


def test_preview_does_not_upload(page, resume):
    result = {}
    assert cb._linkedin_resume_step(page, resume, True, result) is True
    assert result["resume_action"] == "would_upload"
    assert page.evaluate("uploads") == 0
    assert page.locator("#r1").is_checked()


def test_live_upload_and_reuse(page, resume):
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "uploaded"
    assert result["resume_filename"] == "Alex_Example_Resume.pdf"
    assert page.locator("#new1").is_checked()
    assert core.kv_get("linkedin_resume_sha256") == hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest()
    page.locator("#r1").check()
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "selected_existing"
    assert page.locator("#new1").is_checked()
    assert page.evaluate("uploads") == 1
    result = {}
    assert cb._linkedin_resume_step(page, resume, True, result) is True
    assert result["resume_action"] == "would_select"
    assert page.evaluate("uploads") == 1


def test_changed_resume_uploads_again(page, resume):
    assert cb._linkedin_resume_step(page, resume, False, {}) is True
    Path(resume["resume_path"]).write_bytes(b"%PDF-1.4 changed")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "uploaded"
    assert page.locator("#new2").is_checked()
    assert page.evaluate("uploads") == 2
    page.locator("#new1").check()
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "selected_existing"
    assert page.locator("#new2").is_checked()
    assert page.evaluate("uploads") == 2


def test_unverified_upload_stops(page, resume, monkeypatch):
    page.locator("#file").evaluate("(e) => e.onchange = null")
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 100)
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert result["reason_code"] == "resume_not_selected"
    assert core.kv_get("linkedin_resume_sha256") is None


def test_dynamic_file_chooser(page, resume):
    page.locator("#file").evaluate("(e) => e.remove()")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "uploaded"
    assert page.locator("#new1").is_checked()


def test_ambiguous_same_name_stops(page, resume):
    page.evaluate("""() => {
        for (const id of ['r1','r2']) document.getElementById(id).setAttribute('aria-label','Alex_Example_Resume.pdf');
    }""")
    core.kv_set("linkedin_resume_sha256", hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest())
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert result["reason_code"] == "resume_not_selected"
    assert page.evaluate("uploads") == 0


@pytest.mark.parametrize("dry,expected", [(True, "dry_filled"), (False, "applied")])
def test_apply_one_resume_step(browser, site, tmp_path, resume, monkeypatch, dry, expected):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 700)
    html = ('<h1>DevOps Engineer</h1><p>Acme</p><button onclick="wizard.hidden=false">Easy Apply</button>'
            '<div role="dialog" id="wizard" hidden><h2>Apply to Acme</h2><section id="resumeStep">' +
            PAGE2_MARKUP +
            '<button type="button" onclick="localStorage.setItem(\'advanced\',cards.querySelector(\':checked\').getAttribute(\'aria-label\'));resumeStep.remove();review.hidden=false">Next</button></section>'
            '<section id="review" hidden><h3>Review your application</h3><button onclick="wizard.innerHTML=\'Your application has been submitted.\'">Submit application</button></section></div>' +
            UPLOAD_SCRIPT)
    url = fixture_url(tmp_path, site, "resume.html", html)
    ctx = browser.new_context()
    try:
        ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith("http://127.0.0.1:") else route.abort())
        result = cb.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme"},
                              resume, dry, platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert result["status"] == expected, result
        assert result["resume_action"] == ("would_upload" if dry else "uploaded")
        assert probe.evaluate("localStorage.getItem('uploaded')") == (None if dry else "Alex_Example_Resume.pdf")
        assert probe.evaluate("localStorage.getItem('advanced')") == ("resume.pdf" if dry else "Alex_Example_Resume.pdf")
    finally:
        ctx.close()


@pytest.mark.parametrize("drop", [False, True])
def test_staged_pdf_survives_upload_polling_then_is_removed(page, resume, monkeypatch, drop):
    """The browser reads the file asynchronously, so it must exist while the upload is polled."""
    import tempfile
    dirs, seen = [], []
    real_dir, real_alerts = tempfile.TemporaryDirectory, cb._linkedin_alerts

    class Spy(real_dir):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            dirs.append(Path(self.name))

    def alerts(scope):
        for d in dirs:
            seen.append([p.read_bytes() for p in d.iterdir()] if d.exists() else "deleted")
        return real_alerts(scope)

    monkeypatch.setattr(tempfile, "TemporaryDirectory", Spy)
    monkeypatch.setattr(cb, "_linkedin_alerts", alerts)
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 2500)
    if drop:
        page.evaluate("() => { window.dropUpload = true; }")
    else:  # LinkedIn saves the card only after the async upload, so the poll loop must run first
        page.evaluate("() => { const s = saveResume; window.saveResume = (f) => setTimeout(() => s(f), 800); }")
    assert cb._linkedin_resume_step(page, resume, False, {}) is (not drop)
    assert dirs and seen, "poll loop never ran with a staged file"
    assert all(s == [b"%PDF-1.4 fixture"] for s in seen)
    assert not dirs[0].exists()
