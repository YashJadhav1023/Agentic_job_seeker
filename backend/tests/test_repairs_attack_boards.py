"""A board's Apply button that opens no tab: did the press send an application? Only the requests may answer that. Invented pages only."""
import pytest

from test_linkedin_external_route import F, browser, isolated, run, site  # noqa: F401

BUTTON = "<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button onclick=\"%s\">Apply</button><p id=said></p>"
CASES = {
    "asks_for_an_application": ("fetch('/jobs/apply/submit', {method: 'POST', body: JSON.stringify({jobId: 1, resume: 'cv.pdf', email: 'asha@example.com'})})", True),
    "shows_a_receipt": ("said.textContent = 'Your application was submitted.'", True),
    "counts_the_click": ("navigator.sendBeacon('/li/track', JSON.stringify([{event: 'click', at: 12}]))", False),
    "does_nothing": ("", False),
}


@pytest.mark.parametrize("name", CASES)
def test_a_press_that_opens_no_tab_is_judged_by_its_requests(browser, site, F, tmp_path, name):  # noqa: F811
    script, maybe = CASES[name]
    res, _, _ = run(browser, F, tmp_path, site, BUTTON % script, dry=False)
    assert res["submission_attempted"] is maybe and (res["status"] == "unconfirmed") is maybe, res
    assert not res.get("external_url")


def test_a_press_that_opens_the_employer_is_no_application(browser, site, F, tmp_path):  # noqa: F811
    res, _, _ = run(browser, F, tmp_path, site, BUTTON % "window.open('https://careers.acme.com/jobs/123')", pages={"https://careers.acme.com/": "<h1>DevOps Engineer</h1>"}, dry=False)
    assert res["submission_attempted"] is False and res["external_url"].startswith("https://careers.acme.com/jobs/123"), res
