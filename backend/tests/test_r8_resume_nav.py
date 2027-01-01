"""Offline regressions for form-owned navigation and owner-verified resumes."""
from pathlib import Path

import pytest

import career_apply_browser as cb
import core
from test_ats_fillers import F, browser, isolated, run  # noqa: F401
from test_r7_easyapply import PAGE2, sha, resume  # noqa: F401


GH_URL = "https://job-boards.eu.greenhouse.io/example/jobs/1"
GH_HTML = """<h1>DevOps Engineer</h1><p>Acme</p>
<button type="button" onclick="fetch('/__event/header')">Apply</button>
<form id="application" onsubmit="event.preventDefault();fetch('/__event/submit',{{method:'POST'}});
 document.body.innerHTML='Thank you! Your application has been submitted.'">
 <label>First name<input name="first_name" required></label>
 <label>Last name<input name="last_name" required></label>
 <label>Email<input name="email" type="email" required></label>
 <button type="submit">Submit application</button>
 {extra}
</form>"""


@pytest.mark.parametrize("dry", [True, False])
def test_greenhouse_header_apply_and_form_submit(browser, F, tmp_path, dry):
    html = GH_HTML.format(extra="")
    res, events = run(browser, F, tmp_path, GH_URL, {GH_URL: html}, dry)
    assert res["status"] == ("dry_filled" if dry else "applied"), res
    assert events == ([] if dry else ["submit"])
    assert res["submission_attempted"] is not dry


def test_greenhouse_two_real_submits(browser, F, tmp_path):
    html = GH_HTML.format(extra='<button type="submit">Submit application</button>')
    res, events = run(browser, F, tmp_path, GH_URL, {GH_URL: html}, False)
    # Same form, same words, same action: one action drawn twice, so it is pressed once.
    # Buttons that differ in any of these still stop: test_flow_steps.py.
    assert res["status"] == "applied", res
    assert events == ["submit"] and res["submission_attempted"]


def _legacy_page(page, reverse=False):
    page.set_content(PAGE2)
    page.evaluate("""reverse => {
        document.getElementById('_r_1s_').value = 'fixture-doc-a';
        document.getElementById('_r_20_').value = 'fixture-doc-b';
        if (reverse) {
            const second = document.getElementById('_r_20_');
            document.getElementById('cards').prepend(second.closest('#cards > div'));
            second.id = 'regenerated-radio';
        }
    }""", reverse)


def test_verified_legacy_resume_reused(browser, resume):
    # Owner chooses the second of two identically named documents. The order
    # and DOM id change in a new job, but the document id remains unchanged.
    page = browser.new_page()
    try:
        _legacy_page(page)
        asks = []
        state = {}
        result = {}
        def owner(question, options):
            asks.append((question, options))
            return "2"
        # The owner is asked only after LinkedIn refused an upload.
        core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
        assert cb._linkedin_resume_step(page, resume, False, result, state, ask_user=owner)
        assert page.locator("#_r_20_").is_checked()
        assert page.evaluate("attempts") == 0
        assert len(asks) == 1
        assert core.kv_get("linkedin_resume_card")["value"] == "fixture-doc-b"
        assert core.kv_get("linkedin_resume_sha256") == sha(resume)
        assert cb._linkedin_resume_step(page, resume, False, {}, state)
        page.close()
        page = browser.new_page()
        _legacy_page(page, reverse=True)
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result, {}, ask_user=owner)
        assert page.locator("#regenerated-radio").is_checked()
        assert page.evaluate("attempts") == 0 and len(asks) == 1
        assert result["resume_action"] == "selected_existing"
    finally:
        page.close()


def test_upload_refusal_blocks_next_job_upload(browser, resume):
    page = browser.new_page()
    try:
        page.set_content(PAGE2)
        page.evaluate("mode = 'fail'")
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result) is False
        assert "Failed to upload resume" in result["reason"]
        assert page.evaluate("attempts") == 1
        page.close()
        page = browser.new_page()
        page.set_content(PAGE2)
        # Even a changed PDF must not bypass an account-side refusal.
        Path(resume["resume_path"]).write_bytes(b"%PDF-1.4 changed fixture")
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result) is False
        assert result["status"] == "unresolved"
        assert result["reason_code"] == "resume_not_selected"
        assert page.evaluate("attempts") == 0
        # A verified owner choice can resolve the hold without an upload.
        page.evaluate("""() => {
            document.getElementById('_r_1s_').value = 'fixture-doc-a';
            document.getElementById('_r_20_').value = 'fixture-doc-b';
        }""")
        assert cb._linkedin_resume_step(page, resume, False, {}, ask_user=lambda *args: "2")
        assert page.locator("#_r_20_").is_checked()
        assert page.evaluate("attempts") == 0
    finally:
        page.close()


def test_saved_resume_id_must_be_unique_and_match_current_pdf(browser, resume):
    page = browser.new_page()
    try:
        _legacy_page(page)
        core.kv_set("linkedin_resume_sha256", sha(resume))
        core.kv_set("linkedin_resume_card", {"sha256": sha(resume), "name": "resume.pdf",
                                              "value": "fixture-doc-b"})
        page.evaluate("document.getElementById('_r_1s_').value = 'fixture-doc-b'")
        assert cb._linkedin_resume_step(page, resume, False, {}) is False
        assert page.evaluate("attempts") == 0
        page.evaluate("document.getElementById('_r_1s_').value = 'fixture-doc-a'")
        # Preview is read-only even when the right legacy document is unselected.
        assert cb._linkedin_resume_step(page, resume, True, {})
        assert page.locator("#_r_1s_").is_checked()
        # A new resume version is uploaded first; the owner is not asked while uploads work.
        Path(resume["resume_path"]).write_bytes(b"%PDF-1.4 new fixture")
        asked = []
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result, ask_user=lambda *args: asked.append(args))
        assert page.evaluate("attempts") == 1 and not asked
        assert result["resume_action"] == "uploaded"
    finally:
        page.close()


def test_owner_question_lists_at_most_ten_saved_resumes(browser, resume):
    page = browser.new_page()
    try:
        page.set_content(PAGE2)
        page.evaluate("""() => {
            const host = document.getElementById('cards');
            const first = host.querySelector('#cards > div');
            for (let i = 0; i < 12; i++) {
                const copy = first.cloneNode(true);
                const radio = copy.querySelector('input');
                radio.id = 'extra-' + i;
                radio.value = 'fixture-doc-extra-' + i;
                radio.checked = false;
                host.appendChild(copy);
            }
            document.getElementById('_r_1s_').value = 'fixture-doc-a';
            document.getElementById('_r_20_').value = 'fixture-doc-b';
        }""")
        core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
        asks = []
        assert cb._linkedin_resume_step(page, resume, False, {}, ask_user=lambda q, o: asks.append(o)) is False
        assert len(asks) == 1 and len(asks[0]) == 10
        assert page.evaluate("attempts") == 0
    finally:
        page.close()


def test_blocked_upload_retries_once_when_no_saved_resume_exists(browser, resume):
    page = browser.new_page()
    try:
        page.set_content(PAGE2)
        page.evaluate("document.getElementById('cards').innerHTML = ''")
        core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result) is True
        assert result["resume_action"] == "uploaded"
        assert page.evaluate("attempts") == 1
        assert core.kv_get("linkedin_resume_upload_blocked") == ""
    finally:
        page.close()


def test_blocked_upload_with_no_saved_resumes_fails_cleanly_on_second_refusal(browser, resume):
    page = browser.new_page()
    try:
        page.set_content(PAGE2)
        page.evaluate("document.getElementById('cards').innerHTML = ''; mode = 'fail';")
        core.kv_set("linkedin_resume_upload_blocked", "Failed to upload resume. Please try again.")
        result = {}
        assert cb._linkedin_resume_step(page, resume, False, result) is False
        assert page.evaluate("attempts") == 1
        assert result["status"] == "unresolved"
        assert result["reason_code"] == "resume_not_selected"
        assert "LinkedIn did not accept the resume upload" in result["reason"]
        assert core.kv_get("linkedin_resume_upload_blocked") == "Failed to upload resume. Please try again."
    finally:
        page.close()

