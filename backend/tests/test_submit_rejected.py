"""B45: what the bot reports after it presses Submit and sees no confirmation.

Live jobs 729 (Greenhouse) and 649 (Ashby) ended 'unconfirmed' although the employer's form stayed on screen with
"... is required" errors: the form refused Submit, so nothing was sent. These synthetic pages mirror that shape
(no personal data, loopback only)."""
from pathlib import Path

import career_apply_browser as cb
from test_career_apply import (APPLY_FORM, F, browser, fixture_url, isolated_form_environment,  # noqa: F401
                               platform_run, site)

# Greenhouse shape: an "Attach" button group the bot cannot fill, and an error line under it after Submit.
ATTACH = ('<div><p>Portfolio *</p><button type=button>Attach</button><button type=button>Dropbox</button>'
          '<div id=err class="helper-text error"></div></div>')
GH_REQUIRED = "document.getElementById('err').textContent='Portfolio is required.'"
# Ashby shape: a summary above the form naming the missing question.
ASHBY_SUMMARY = ("document.getElementById('out').innerHTML='<div role=alert><p>Your form needs corrections</p>"
                 "<p>Missing entry for required field: Are you able to work from our office?</p></div>'")
# Field shape: the site marks one filled field invalid.
FIELD_INVALID = ("document.getElementById('ln').setAttribute('aria-invalid','true');"
                 "document.getElementById('out').textContent='Last name is invalid.'")


def _run(browser, F, tmp_path, site, name, on_submit, extra=""):
    url = fixture_url(tmp_path, site, name, APPLY_FORM.format(on_submit=on_submit, extra=extra))
    return platform_run(browser, F, tmp_path, url, "career")


def test_greenhouse_required_error_after_submit_is_reported_as_not_sent(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "gh-required.html", GH_REQUIRED, ATTACH)
    assert r["status"] == "unresolved" and r["reason_code"] == "submit_rejected", r
    assert r["submission_attempted"] is False and r["submission_confirmed"] is False, r
    assert "Portfolio is required" in r["reason"] and "nothing was sent" in r["reason"], r


def test_ashby_missing_entry_summary_after_submit_is_reported_as_not_sent(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "ashby-required.html", ASHBY_SUMMARY)
    assert r["status"] == "unresolved" and r["reason_code"] == "submit_rejected", r
    assert r["submission_attempted"] is False, r
    assert "Missing entry for required field: Are you able to work from our office?" in r["reason"], r


def test_field_marked_invalid_after_submit_is_reported_as_not_sent(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "field-invalid.html", FIELD_INVALID)
    assert r["status"] == "unresolved" and r["reason_code"] == "submit_rejected", r
    assert r["submission_attempted"] is False and "Last name" in r["reason"], r


def test_form_gone_with_error_stays_unconfirmed(browser, site, F, tmp_path):
    # The form left the page: the request may have reached the employer, so this stays uncertain (no retry).
    gone = "document.body.innerHTML='<p>Something went wrong. Please enter the page again later. Field is required.</p>'"
    r = _run(browser, F, tmp_path, site, "gone.html", gone)
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r


def test_new_code_field_after_submit_stays_unconfirmed(browser, site, F, tmp_path):
    # A verification-code step adds a field: the employer may already hold the application.
    code = ("document.getElementById('out').innerHTML='<p>Please enter the security code we emailed you.</p>"
            "<label for=sc>Security code *</label><input id=sc name=security_code required>'")
    r = _run(browser, F, tmp_path, site, "code.html", code)
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r


def test_silent_submit_stays_unconfirmed_and_keeps_an_after_submit_screenshot(browser, site, F, tmp_path):
    r = platform_run(browser, F, tmp_path, site + "/silent.html", "career")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r
    assert r.get("after_submit_screenshot") and Path(r["after_submit_screenshot"]).exists(), r
    assert r["after_submit_screenshot"] != r["screenshot"], r


def test_reason_text_never_contains_typed_values(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "field-invalid-2.html", FIELD_INVALID)
    assert "Asha" not in r["reason"] and "asha@example.com" not in r["reason"], r
    assert cb.CONFIRMATION_WAIT_MS == 700  # the isolated environment shortens the wait
