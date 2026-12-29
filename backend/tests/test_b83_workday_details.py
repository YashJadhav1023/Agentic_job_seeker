"""Workday's top navigation is independent of its job details request."""
import pytest
from conftest import launch_chromium

import ats_preflight
import career_apply_browser as browser
import review_inbox
import selected_apply

URL = "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/Site-Reliability-Engineer_R0005076"
HEADER = '<header><button data-automation-id="utilityButtonSignIn">Sign In</button></header>'


@pytest.fixture(scope="module")
def chromium():
    yield from launch_chromium()


def test_header_without_apply_is_not_proof_of_login(chromium):
    page = chromium.new_page()
    try:
        page.set_content(HEADER + "<main>Site Reliability Engineer</main>")
        result = {"ats": "workday", "submission_attempted": False}
        assert browser._set_sign_in_only(page, "career", result)
        assert selected_apply.review_reason(result, "career", URL)["reason_code"] == "workday_apply_missing"
        assert "Nothing was submitted" in review_inbox._plain_reason("needs_review", result, [], "")
    finally:
        page.close()


def test_legacy_workday_header_does_not_tell_user_to_register():
    result = {"reason_code": "account_required", "submission_attempted": False,
              "reason": "This Workday portal shows Sign In only with no open Apply button."}
    assert "no usable Apply" in review_inbox._plain_reason("needs_review", result, [], "")


@pytest.mark.parametrize("status,code", [(429, "rate_limited"), (403, "access_denied"),
                                          (404, "posting_unavailable"), (503, "http_error")])
def test_workday_shell_with_detail_http_error(chromium, monkeypatch, status, code):
    monkeypatch.setattr(browser, "_navigation_url_refusal", lambda _: "")
    endpoint = ats_preflight.endpoint(URL)
    page = chromium.new_page()
    result = {"ats": "workday", "submission_attempted": False}
    requests = []

    def serve(route):
        requests.append(route.request.url)
        if route.request.url == URL:
            route.fulfill(content_type="text/html", body=HEADER + "<main>Site Reliability Engineer</main>")
        elif route.request.url.startswith("https://acme.wd5.myworkdayjobs.com/wday/cxs/"):
            route.fulfill(status=status, body="{}")
        else:
            route.abort()

    try:
        page.route("**/*", serve)
        assert browser._navigate_initial(page, URL, result)
        page.evaluate("u => fetch(u).then(r => r.status)", endpoint + "-other")
        assert "workday_detail_http" not in result
        page.evaluate("u => fetch(u).then(r => r.status)", endpoint)
        assert browser._blocked(page, result)
        assert result["reason_code"] == code and result["http_status"] == status
        assert not result["submission_attempted"] and requests.count(endpoint) == 1
    finally:
        page.close()


def test_workday_localized_entry_uses_exact_requisition(chromium):
    page = chromium.new_page()
    try:
        page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=HEADER))
        page.goto(URL)
        wrong = f'<a role="button" data-automation-id="adventureButton" href="{URL}8/apply">Apply</a>'
        correct = f'<a role="button" data-automation-id="adventureButton" href="{URL}/apply">Postuler</a>'
        page.set_content(HEADER + wrong)
        assert not browser._apply_candidates(page)
        page.set_content(HEADER + wrong + correct * 2)
        assert [b["href"] for b in browser._apply_candidates(page)] == [URL + "/apply"]
        page.set_content(HEADER + correct.replace("role=", 'aria-disabled="true" role='))
        assert not browser._apply_candidates(page)
    finally:
        page.close()
