"""LinkedIn Easy Apply (15 Dec 2026, jobs 122 and 139): resume upload failure, slow and unconfirmed uploads, step
navigation in any language, and a step that does not move.

PAGE2 is LinkedIn's resume step as captured live on job 122 (trimmed: 3 of 100 cards, classes and the signed
document links removed, names replaced). The real DOM marks the selected card only with the native radio's
`checked`; there is no aria-checked/aria-selected. A new upload lands in `#easyApplyUploadedResumeRef`; a refused
upload shows only a toast `[role=alert]` "Failed to upload resume. Please try again." inside the <dialog>.
"""
import hashlib
import time
from pathlib import Path

import pytest

import career_apply_browser as cb
import core
from test_career_apply import F, browser, fixture_url, isolated_form_environment, site  # noqa: F401 - pytest fixtures

PAGE2 = """
<dialog data-testid="dialog" open><button type="button" data-dialog-dismiss="" aria-label="Dismiss"><span></span></button>
<div><header id="dialog-header"><h2>Apply to Example Corp</h2></header>
<div data-testid="dialog-content"><div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">
<div><p componentkey="sduiA11y_screenStart">2/4 pages</p></div>
<div><p>Resume*</p><p>Select or upload a resume in DOC, DOCX, or PDF format that is less than 2MB</p></div>
<fieldset role="radiogroup"><div><div id="easyApplyUploadedResumeRef" componentkey="easyApplyUploadedResumeRef"></div>
<div id="cards">
 <div><div role="button" tabindex="0"><div><p>PDF</p></div><div><p><span>resume.pdf</span></p><p>12/14/2026</p></div></div>
  <a tabindex="0" href="#doc" target="_blank"></a>
  <div><div aria-label="resume.pdf"><input id="_r_1s_" aria-label="resume.pdf" tabindex="0" type="radio" checked name="radio-group-_r_1o_"><label for="_r_1s_"></label></div></div></div>
 <div><div role="button" tabindex="0"><div><p>PDF</p></div><div><p><span>resume.pdf</span></p><p>11/3/2026</p></div></div>
  <a tabindex="0" href="#doc" target="_blank"></a>
  <div><div aria-label="resume.pdf"><input id="_r_20_" aria-label="resume.pdf" tabindex="0" type="radio" name="radio-group-_r_1o_"><label for="_r_20_"></label></div></div></div>
 <div><div role="button" tabindex="0"><div><p>PDF</p></div><div><p><span>Example resume.pdf</span></p><p>6/2/2025</p></div></div>
  <a tabindex="0" href="#doc" target="_blank"></a>
  <div><div aria-label="Example resume.pdf"><input id="_r_e8_" aria-label="Example resume.pdf" tabindex="0" type="radio" name="radio-group-_r_1o_"><label for="_r_e8_"></label></div></div></div>
</div></div></fieldset>
<div><button type="button" id="upload" onclick="chooseResume()"><span><span>Upload resume</span></span></button></div>
</div></div>
<div><hr role="presentation"><footer><button type="button"><span><span>Back</span></span></button><button type="button" id="next"><span><span>Next</span></span></button></footer></div>
</div></dialog>
<script>
let attempts = 0, uploads = 0;
window.mode = 'ok';  // ok | fail (LinkedIn refuses) | slow (card after 4 s) | lost (no card, no toast)
function card(name, documentId) {
  uploads++;
  const r = document.createElement('input');
  r.type = 'radio'; r.name = 'radio-group-_r_1o_'; r.id = 'new' + uploads; r.setAttribute('aria-label', name);
  if (documentId) r.value = documentId;
  const l = document.createElement('label'); l.htmlFor = r.id;
  const w = document.createElement('div'); w.append(r, l);
  document.getElementById('easyApplyUploadedResumeRef').append(w);
  r.checked = true;
  const s = document.createElement('section'); s.id = 'okToast';  // covers the footer until dismissed
  s.innerHTML = '<h2 data-testid="toasts-title">1 notification</h2><div><div role="alert"><p>Resume uploaded successfully</p>'
    + '<button type="button" aria-label="Dismiss" onclick="okToast.remove()"></button></div></div>';
  document.querySelector('dialog').append(s);
}
function upload(file) {
  attempts++;
  if (mode === 'fail') {
    const s = document.createElement('section');
    s.innerHTML = '<h2 data-testid="toasts-title">1 notification</h2><div><div role="alert"><p>Failed to upload resume. Please try again.</p></div></div>';
    document.querySelector('dialog').append(s);
  } else if (mode === 'slow') setTimeout(() => card(file.name), 4000);
  else if (mode === 'toast_first') {  // the success toast shows before the new card is listed
    const s = document.createElement('section');
    s.innerHTML = '<h2 data-testid="toasts-title">1 notification</h2><div><div role="alert"><p>Your resume was uploaded</p></div></div>';
    document.querySelector('dialog').append(s);
    setTimeout(() => card(file.name), 4500);
  }
  else if (mode === 'ok') card(file.name);
}
function chooseResume() {
  const f = document.createElement('input'); f.type = 'file'; f.accept = '.pdf'; f.hidden = true;
  f.onchange = () => upload(f.files[0]); document.body.append(f); f.click();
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
    p.set_content(PAGE2)
    yield p
    p.close()


def sha(resume):
    return hashlib.sha256(Path(resume["resume_path"]).read_bytes()).hexdigest()


def test_live_markup_selection_is_the_native_checked_radio(page, resume):
    from career_apply_js import LINKEDIN_RESUME_JS
    info = page.evaluate(LINKEDIN_RESUME_JS)
    assert [c["selected"] for c in info["cards"]] == [True, False, False]
    assert len(info["uploads"]) == 1 and info["files"] == []


def test_refused_upload_stops_fast_with_linkedins_message(page, resume, monkeypatch):
    page.evaluate("mode = 'fail'")
    started = time.monotonic()
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert time.monotonic() - started < 6
    assert result["reason_code"] == "resume_not_selected"
    assert "Failed to upload resume" in result["reason"]
    assert core.kv_get("linkedin_resume_sha256") is None
    # An account-side refusal must block later uploads until the owner acts.
    page.evaluate("mode = 'ok'")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert result["reason_code"] == "resume_not_selected"
    assert page.evaluate("attempts") == 1 and page.evaluate("uploads") == 0


def test_slow_upload_is_still_verified(page, resume):
    page.evaluate("mode = 'slow'")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "uploaded"
    assert page.locator("#new1").is_checked() and not page.locator("#_r_1s_").is_checked()
    assert core.kv_get("linkedin_resume_sha256") == sha(resume)
    assert page.locator("#okToast").count() == 0  # the success toast would intercept the Next click


def test_success_toast_before_the_card_is_not_a_refusal(page, resume):
    # OpenQodex review note: a toast that says the upload worked must not end the step as a refusal.
    page.evaluate("mode = 'toast_first'")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "uploaded"
    assert page.evaluate("attempts") == 1


def test_unconfirmed_upload_is_never_repeated(page, resume, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 300, raising=False)
    page.evaluate("mode = 'lost'")
    assert cb._linkedin_resume_step(page, resume, False, {}) is False
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False  # still not there: stop, do not upload again
    assert result["reason_code"] == "resume_not_selected"
    assert page.evaluate("attempts") == 1
    page.evaluate("card('Alex_Example_Resume.pdf', 'new-document'); document.getElementById('_r_1s_').checked = true")
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "selected_existing"
    assert page.locator("#new1").is_checked()
    assert page.evaluate("attempts") == 1
    assert core.kv_get("linkedin_resume_sha256") == sha(resume)


def test_pending_upload_skips_preexisting_same_name_card(page, resume, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 300)
    name = f"{resume['first']}_{resume['last']}_Resume.pdf"
    old_card = page.locator("#_r_20_")
    old_card.evaluate("""(radio, name) => {
        radio.setAttribute('aria-label', name);
        radio.value = 'old-document';
    }""", name)
    page.evaluate("mode = 'lost'")
    assert cb._linkedin_resume_step(page, resume, False, {}) is False
    assert page.evaluate("attempts") == 1 and page.evaluate("uploads") == 0

    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert result["status"] == "unresolved"
    assert result["reason_code"] == "resume_not_selected"
    assert not old_card.is_checked()
    assert page.evaluate("attempts") == 1

    page.evaluate("name => { card(name, 'new-document'); document.getElementById('_r_1s_').checked = true; }", name)
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is True
    assert result["resume_action"] == "selected_existing"
    assert page.locator("#new1").is_checked()
    assert page.evaluate("attempts") == 1


def test_pending_upload_rejects_same_name_card_with_regenerated_dom_id(page, resume, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_UPLOAD_WAIT_MS", 300)
    name = f"{resume['first']}_{resume['last']}_Resume.pdf"
    html = PAGE2.replace('id="_r_20_" aria-label="resume.pdf"', f'id="_r_20_" aria-label="{name}"')
    url = "https://example.test/resume"
    page.route(url, lambda route: route.fulfill(content_type="text/html", body=html))
    page.goto(url)
    assert page.locator("#_r_20_").get_attribute("value") is None
    page.evaluate("mode = 'lost'")
    assert cb._linkedin_resume_step(page, resume, False, {}) is False
    assert page.evaluate("attempts") == 1 and page.evaluate("uploads") == 0
    pending = core.kv_get("linkedin_resume_card")
    assert pending["pending"] is True

    html = html.replace("_r_20_", "regenerated-id")
    page.reload()
    old_card = page.locator("#regenerated-id")
    assert old_card.get_attribute("value") is None
    result = {}
    assert cb._linkedin_resume_step(page, resume, False, result) is False
    assert result["status"] == "unresolved"
    assert result["reason_code"] == "resume_not_selected"
    assert "document ID" in result["reason"]
    assert not old_card.is_checked()
    assert page.evaluate("attempts") == 0
    assert core.kv_get("linkedin_resume_card") == pending
    assert core.kv_get("linkedin_resume_sha256") is None


def test_preview_never_uploads(page, resume):
    result = {}
    assert cb._linkedin_resume_step(page, resume, True, result) is True
    assert result["resume_action"] == "would_upload"
    assert page.evaluate("attempts") == 0


# ----------------------------------------------------------------- step navigation

def wizard(next_btn, review_title, submit_btn, extra=""):
    """Two-step Easy Apply: a contact step, then the review step. `next_btn` / `submit_btn` are button HTML."""
    return ('<meta charset="utf-8"><h1>DevOps Engineer</h1><p>Acme</p><button onclick="wizard.hidden=false">Easy Apply</button>'
            '<dialog id="wizard" hidden open><header><h2>Apply to Acme</h2></header>'
            '<div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">'
            '<section id="s1"><h3>Contact info</h3><label for="em">Email address*</label>'
            '<input id="em" type="email" required value="alex@example.com">' + extra + '</section>'
            f'<section id="s2" hidden><h3>{review_title}</h3></section></div>'
            '<footer id="f1">' + next_btn + '</footer><footer id="f2" hidden>' + submit_btn + '</footer></dialog>')


GO = "s1.remove();f1.remove();s2.hidden=false;f2.hidden=false"


@pytest.mark.parametrize("next_btn,title,submit_btn", [
    (f'<button type="button" onclick="{GO}">Suivant</button>', "Vérifiez votre candidature",
     '<button type="button">Envoyer la candidature</button>'),
    (f'<button type="button" onclick="{GO}">Weiter</button>', "Bewerbung prüfen",
     '<button type="button">Bewerbung absenden</button>'),
    (f'<button type="button" onclick="{GO}">Siguiente</button>', "Revisa tu solicitud",
     '<button type="button">Enviar solicitud</button>'),
    (f'<button type="button" onclick="{GO}">Avançar</button>', "Revise sua candidatura",
     '<button type="button">Enviar candidatura</button>'),
    (f'<button type="button" onclick="{GO}">Avanti</button>', "Rivedi la candidatura",
     '<button type="button">Invia candidatura</button>'),
    (f'<button type="button" onclick="{GO}">Volgende</button>', "Sollicitatie controleren",
     '<button type="button">Sollicitatie versturen</button>'),
    (f'<button type="button" onclick="{GO}">आगे</button>', "आवेदन की समीक्षा करें",
     '<button type="button">आवेदन सबमिट करें</button>'),
    # LinkedIn's stable attributes win over any label text
    (f'<button type="button" data-live-test-easy-apply-next-button onclick="{GO}">次へ</button>', "確認",
     '<button type="button" data-live-test-easy-apply-submit-button>応募する</button>'),
])
def test_localized_navigation_reaches_review(browser, site, tmp_path, F, next_btn, title, submit_btn):
    url = fixture_url(tmp_path, site, "nav.html", wizard(next_btn, title, submit_btn))
    ctx = browser.new_context()
    try:
        res = cb.apply_one(ctx, {"id": 93, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, True,
                           platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert res["status"] == "dry_filled", res
    assert "final review" in res["reason"]


def test_step_that_does_not_move_stops_as_step_stuck(browser, site, tmp_path, F, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 400)
    html = wizard('<button type="button" onclick="window.presses=(window.presses||0)+1;err.hidden=false">Suivant</button>',
                  "x", "", extra='<p id="err" role="alert" hidden>Veuillez saisir une réponse valide</p>')
    url = fixture_url(tmp_path, site, "stuck.html", html)
    ctx = browser.new_context()
    page_ref = {}
    orig = ctx.new_page

    def keep():
        page_ref["p"] = orig()
        page_ref["p"].close = lambda: None
        return page_ref["p"]
    ctx.new_page = keep
    started = time.monotonic()
    try:
        res = cb.apply_one(ctx, {"id": 94, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, True,
                           platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        presses = page_ref["p"].evaluate("window.presses")
    finally:
        ctx.close()
    assert time.monotonic() - started < 30
    assert res["status"] == "unresolved" and res.get("reason_code") == "step_stuck", res
    assert "Veuillez saisir une réponse valide" in res["reason"]
    assert presses == 1  # Next is pressed once per step (test_career_apply.test_stalled_next_is_clicked_once)
    assert res["submission_attempted"] is False
