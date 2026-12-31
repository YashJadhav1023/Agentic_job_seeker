"""B45: what the bot reports after it presses Submit and sees no confirmation.

Review 3 (25 Dec 2026): guessing 'not sent' from errors after Submit failed review three times, and a wrong guess
allows a duplicate application. An error text alone therefore still proves nothing. Since 30 Dec 2026 a refusal is
recognised only with proof (career_apply_blanks.Submission): the untouched form, the page's message on a named field,
and no request that can have carried the application. Everything else stays 'unconfirmed'; the owner checks and taps
Not sent. The after-Submit screenshot is kept as evidence. Synthetic pages only (loopback)."""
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


def _refused(r):
    assert r["status"] == "unresolved" and r["submission_attempted"] is False and r["refused_submits"] == 1, r
    assert [f["label"] for f in r["missing_fields"]] == ["Badge number"] == r["field_failures"], r


def test_required_error_on_an_empty_field_with_nothing_sent_names_the_field(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "gh-required.html", GH_REQUIRED)
    _refused(r)
    assert r.get("after_submit_screenshot") and Path(r["after_submit_screenshot"]).exists(), r
    assert "Asha" not in r["reason"] and "asha@example.com" not in r["reason"], r


def test_missing_entry_summary_with_nothing_sent_names_the_field(browser, site, F, tmp_path):
    _refused(_run(browser, F, tmp_path, site, "ashby-required.html", ASHBY_SUMMARY))


def test_the_same_errors_after_a_request_that_may_carry_the_form_stay_unconfirmed(browser, site, F, tmp_path):
    sent = "fetch('/apply', {method: 'POST', body: 'x'}).catch(() => 0); "
    _unconfirmed(_run(browser, F, tmp_path, site, "sent-required.html", sent + GH_REQUIRED))
    _unconfirmed(_run(browser, F, tmp_path, site, "sent-summary.html", sent + ASHBY_SUMMARY))


def test_a_general_error_without_a_field_stays_unconfirmed(browser, site, F, tmp_path):
    vague = "document.getElementById('out').textContent='A required step failed. Please try again.'"
    _unconfirmed(_run(browser, F, tmp_path, site, "vague.html", vague))


def test_form_gone_with_error_stays_unconfirmed(browser, site, F, tmp_path):
    gone = "document.body.innerHTML='<p>Something went wrong. Please enter the page again later. Field is required.</p>'"
    _unconfirmed(_run(browser, F, tmp_path, site, "gone.html", gone))


def test_silent_submit_sent_nothing_and_keeps_an_after_submit_screenshot(browser, site, F, tmp_path):
    """Changed on purpose (item 1): no request, no message, every answer still there and Submit still on: that press sent nothing."""
    r = platform_run(browser, F, tmp_path, site + "/silent.html", "career")
    assert r["status"] == "unresolved" and r["submission_attempted"] is False and "Nothing was sent" in r["reason"], r
    assert r.get("after_submit_screenshot") and Path(r["after_submit_screenshot"]).exists(), r
    assert r["after_submit_screenshot"] != r["screenshot"], r
