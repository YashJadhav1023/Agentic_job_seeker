"""LinkedIn job pages as captured live on 15 Dec 2026 (trimmed): employer route via the safety redirect link and via
LinkedIn's apply data in plain <script> payloads, plus the closed-job text. Same harness as
test_linkedin_external_route (local server, every non-loopback request aborted or fulfilled locally)."""
import pytest

import career_apply_browser as cb
from career_apply_fields import CLOSED_RX
from test_linkedin_external_route import F, browser, handed_off, isolated, run, site  # noqa: F401 - pytest fixtures

WORKDAY = ("https://vanguard.wd5.myworkdayjobs.com/vanguard_external/job/Hyderabad-India/"
           "Cloud-Engineer--Specialist-CDAO-Data-Mgmt---Analytics-Platforms_179100")
WORKDAY_ENC = ("https%3A%2F%2Fvanguard%2Ewd5%2Emyworkdayjobs%2Ecom%2Fvanguard_external%2Fjob%2FHyderabad-India%2F"
               "Cloud-Engineer--Specialist-CDAO-Data-Mgmt---Analytics-Platforms_179100")
HEAD = "<h1>DevOps Engineer</h1><p>Acme</p>"


def apply_link(href):
    return f'<a class="jobs-apply-button" aria-label="Apply on company website" href="{href}">Apply</a>'


def unresolved(res):
    return (res["status"] == "no_form" and res["reason_code"] == "external_route_unresolved"
            and not res.get("external_url") and res["submission_attempted"] is False)


def test_safety_go_href_hands_off_workday(browser, site, F, tmp_path):
    html = HEAD + apply_link("https://www.linkedin.com/safety/go/?url=" + WORKDAY_ENC)
    res, seen, _ = run(browser, F, tmp_path, site, html)
    assert handed_off(res, WORKDAY), res
    assert not seen  # the redirect was unwrapped locally, never requested


def test_safety_go_href_with_urlhash_hands_off_inner_query(browser, site, F, tmp_path):
    html = HEAD + apply_link("https://www.linkedin.com/safety/go/?url=https%3A%2F%2Fcareer%2Einfosys%2Ecom%2Fjobdesc%3F"
                             "jobReferenceCode%3DINFSYS-EXTERNAL-255312%26sourceId%3D4003&amp;urlhash=fEl")
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert handed_off(res, "https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-EXTERNAL-255312&sourceId=4003"), res


@pytest.mark.parametrize("inner", [
    "https%3A%2F%2Fwww%2Elinkedin%2Ecom%2Fjobs%2Fview%2F1",  # back to LinkedIn
    "https%3A%2F%2Fwww%2Enaukri%2Ecom%2Fjob-listings-1",  # a job board
    "https%3A%2F%2F203%2E0%2E113%2E5%2Fjobs%2F1",  # a literal IP
    "https%3A%2F%2F10%2E0%2E0%2E7%2Fjobs%2F1",  # a private IP
    "javascript%3Aalert(1)",  # not http(s)
])
def test_safety_go_href_to_unsafe_inner_is_not_handed_off(browser, site, F, tmp_path, inner):
    res, _, _ = run(browser, F, tmp_path, site, HEAD + apply_link("https://www.linkedin.com/safety/go/?url=" + inner))
    assert unresolved(res), res


def test_offsite_apply_url_in_plain_script_payload_hands_off(browser, site, F, tmp_path):
    html = HEAD + """<button class=jobs-apply-button>Apply</button>
    <script>window.__ssd = {"requestedStateKeys":[],"payload":{"jobId":"4446948069","companyName":"Acme",
      "isOnsiteApply":false,"offsiteApplyUrl":"https:\\u002F\\u002Fvanguard.wd5.myworkdayjobs.com\\u002Fvanguard_external\\u002Fjob\\u002FHyderabad-India\\u002FCloud-Engineer--Specialist-CDAO-Data-Mgmt---Analytics-Platforms_179100?source=LinkedIn",
      "isProfileSharedWithJobPoster":true}};</script>"""
    res, seen, _ = run(browser, F, tmp_path, site, html)
    assert handed_off(res, WORKDAY), res  # handed off without LinkedIn's tracking parameter
    assert not seen


def test_same_url_with_and_without_tracking_is_one_destination(browser, site, F, tmp_path):
    html = HEAD + f"""<button class=jobs-apply-button>Apply</button>
    <script>var a = {{"companyName":"Acme","isOnsiteApply":false,"offsiteApplyUrl":"{WORKDAY}?source=LinkedIn"}};</script>
    <script>var b = {{"payload":{{"jobId":"1","offsiteApplyUrl":"{WORKDAY.replace('/', chr(92) + '/')}"}}}};</script>
    <script type="application/json">{{"offsiteApplyUrl":"{WORKDAY}?source=LinkedIn&trk=abc"}}</script>"""
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert handed_off(res, WORKDAY), res


def test_two_different_employer_urls_in_scripts_are_ambiguous(browser, site, F, tmp_path):
    html = HEAD + f"""<button class=jobs-apply-button>Apply</button>
    <script>var a = {{"offsiteApplyUrl":"{WORKDAY}?source=LinkedIn"}};</script>
    <script>var b = {{"offsiteApplyUrl":"https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-EXTERNAL-255312"}};</script>"""
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert unresolved(res), res


def test_offsite_apply_url_to_board_in_script_is_not_handed_off(browser, site, F, tmp_path):
    html = HEAD + """<button class=jobs-apply-button>Apply</button>
    <script>var a = {"offsiteApplyUrl":"https://www.naukri.com/job-listings-1?source=LinkedIn"};</script>"""
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert unresolved(res), res


@pytest.mark.parametrize("text", ["Not currently accepting applications", "No longer accepting applications"])
def test_closed_linkedin_text_matches(text):
    assert CLOSED_RX.search(text)


def test_not_currently_accepting_job_is_closed(browser, site, F, tmp_path):
    html = HEAD + "<p>Not currently accepting applications</p>"
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert res["status"] == "closed", res


def test_unwrap_never_requests_and_only_unwraps_linkedin():
    assert cb._unwrap_linkedin_redirect("https://www.linkedin.com/safety/go/?url=" + WORKDAY_ENC) == WORKDAY
    assert cb._unwrap_linkedin_redirect("https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fa.example.org%2F1") \
        == "https://a.example.org/1"
    assert cb._unwrap_linkedin_redirect("https://evil.example.com/safety/go/?url=" + WORKDAY_ENC) \
        == "https://evil.example.com/safety/go/?url=" + WORKDAY_ENC
    assert cb._unwrap_linkedin_redirect("https://notlinkedin.com/safety/go/?url=" + WORKDAY_ENC).startswith("https://notlinkedin.com")
