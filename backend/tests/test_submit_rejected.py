"""B45: what the bot reports after it presses Submit and sees no confirmation.

Review 3 (25 Dec 2026): guessing 'not sent' from errors after Submit failed review three times, and a wrong guess
allows a duplicate application. So any Submit without a confirmation stays 'unconfirmed' (as in Build 44); the owner
checks and taps Not sent. The after-Submit screenshot is kept as evidence. Synthetic pages only (loopback)."""
from pathlib import Path

from test_career_apply import (APPLY_FORM, F, browser, fixture_url, isolated_form_environment,  # noqa: F401
                               platform_run, site)

# A field the bot leaves empty, and the employer's error under it after Submit (Greenhouse shape).
EMPTY_FIELD = '<label for=bn>Badge number</label><input id=bn name=badge_number><div id=err class="helper-text error"></div>'
GH_REQUIRED = "document.getElementById('err').textContent='Badge number is required.'"
# Ashby shape: a summary above the form naming the missing question.
ASHBY_SUMMARY = ("document.getElementById('out').innerHTML='<div role=alert><p>Your form needs corrections</p>"
                 "<p>Missing entry for required field: Badge number</p></div>'")


def _run(browser, F, tmp_path, site, name, on_submit, extra=EMPTY_FIELD):
    url = fixture_url(tmp_path, site, name, APPLY_FORM.format(on_submit=on_submit, extra=extra))
    return platform_run(browser, F, tmp_path, url, "career")


def _unconfirmed(r):
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r
    assert r.get("reason_code") != "submit_rejected" and r["submission_confirmed"] is False, r


def test_required_error_on_an_empty_field_after_submit_stays_unconfirmed(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "gh-required.html", GH_REQUIRED)
    _unconfirmed(r)
    assert r.get("after_submit_screenshot") and Path(r["after_submit_screenshot"]).exists(), r
    assert "Asha" not in r["reason"] and "asha@example.com" not in r["reason"], r


def test_missing_entry_summary_after_submit_stays_unconfirmed(browser, site, F, tmp_path):
    _unconfirmed(_run(browser, F, tmp_path, site, "ashby-required.html", ASHBY_SUMMARY))


def test_form_gone_with_error_stays_unconfirmed(browser, site, F, tmp_path):
    gone = "document.body.innerHTML='<p>Something went wrong. Please enter the page again later. Field is required.</p>'"
    _unconfirmed(_run(browser, F, tmp_path, site, "gone.html", gone))


def test_silent_submit_stays_unconfirmed_and_keeps_an_after_submit_screenshot(browser, site, F, tmp_path):
    r = platform_run(browser, F, tmp_path, site + "/silent.html", "career")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r
    assert r.get("after_submit_screenshot") and Path(r["after_submit_screenshot"]).exists(), r
    assert r["after_submit_screenshot"] != r["screenshot"], r
