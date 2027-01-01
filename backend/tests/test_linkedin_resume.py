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


def test_owner_can_reuse_a_manually_saved_resume_before_any_upload(page, resume):
    page.evaluate("""() => {
        const r = document.getElementById('r3');
        r.setAttribute('aria-label','Alex_Example_Resume.pdf');
        r.setAttribute('data-document-id','saved-document');
    }""")
    asks = []
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result, {},
                                    ask_user=lambda q, opts: asks.append(opts) or "1")
    assert asks and "Alex_Example_Resume.pdf" in asks[0][0]
    assert result["resume_action"] == "selected_existing"
    assert page.locator("#r3").is_checked()
    assert page.evaluate("uploads") == 0
    assert core.kv_get("linkedin_resume_card")["value"] == "saved-document"
    page.locator("#r1").check()
    assert cb._linkedin_resume_step(page, resume, False, {}, ask_user=lambda *_: pytest.fail("confirmed already"))
    assert page.locator("#r3").is_checked()
    assert page.evaluate("uploads") == 0


def test_replaced_saved_document_requires_owner_and_reuses_the_new_document(page, resume):
    digest = hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest()
    core.kv_set("linkedin_resume_sha256", digest)
    core.kv_set("linkedin_resume_card", {"sha256": digest, "name": "Example.pdf", "value": "removed-id"})
    page.evaluate("""() => {
        const r = document.getElementById('r3');
        r.setAttribute('data-document-id','replacement-id');
        r.parentElement.append(' 12/23/2026');
    }""")
    def confirm(question, options):
        return next(o for o in options if "Example.pdf (12/23/2026)" in o)

    assert not cb._linkedin_resume_step(page, resume, True, {})
    assert not cb._linkedin_resume_step(page, resume, False, {}, ask_user=lambda *_: None)
    assert cb._linkedin_resume_step(page, resume, False, {}, ask_user=confirm)
    assert page.locator("#r3").is_checked()
    assert core.kv_get("linkedin_resume_card")["value"] == "replacement-id"
    assert page.evaluate("uploads") == 0


def test_pending_upload_never_allows_a_second_upload_while_awaiting_confirmation(page, resume):
    digest = hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest()
    core.kv_set("linkedin_resume_card", {"sha256": digest, "name": "Alex_Example_Resume.pdf",
                                          "pending": True, "before_upload": []})
    def decline(question, options):
        assert "Reply 0" not in question
        return "0"

    assert not cb._linkedin_resume_step(page, resume, False, {}, ask_user=decline)
    assert core.kv_get("linkedin_resume_card")["pending"] is True
    assert page.evaluate("uploads") == 0


def test_saved_document_late_render_and_labelledby_prevent_duplicate_upload(page, resume):
    digest = hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest()
    core.kv_set("linkedin_resume_sha256", digest)
    core.kv_set("linkedin_resume_card", {"sha256": digest, "name": "Saved CV.pdf", "value": "saved-id"})
    page.evaluate("""() => {
        cards.innerHTML = '';
        setTimeout(() => {cards.innerHTML = '<label for="choice" id="fname">Saved CV.pdf</label>' +
            '<input type="radio" id="choice" name="docs" value="saved-id" aria-labelledby="fname">';}, 350);
    }""")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result)
    assert result["resume_action"] == "selected_existing"
    assert page.evaluate("uploads") == 0
    assert page.locator("#choice").is_checked()


def test_upload_backoff_applies_even_without_saved_cards_and_expires_at_30_minutes(page, resume):
    import time
    page.evaluate("cards.innerHTML = ''")
    core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume")
    for minutes, expected in ((29, False), (31, True)):
        core.kv_set("linkedin_resume_upload_blocked_meta", {"card_count": 0, "at": time.time() - minutes * 60})
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result) is expected
        assert page.evaluate("uploads") == int(expected)
        if not expected:
            assert "30 minutes" in result["reason"]


def test_unanswered_saved_resume_choice_is_not_consent_to_upload(page, resume):
    page.evaluate("document.getElementById('r3').setAttribute('aria-label','Alex_Example_Resume.pdf')")
    result = {}
    assert not cb._linkedin_resume_step(page, resume, False, result, ask_user=lambda *_: None)
    assert result["reason_code"] == "resume_not_selected"
    assert page.evaluate("uploads") == 0
    assert not core.kv_get("linkedin_resume_sha256")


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
            '<section id="review" hidden><h3>Review your application</h3><button onclick="fetch(\'/applications\',{method:\'POST\'});wizard.innerHTML=\'Your application has been submitted.\'">Submit application</button></section></div>' +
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
