"""Synthetic application pages. Browser requests are intercepted by test_ats_fillers.run."""
from types import SimpleNamespace

import ats
import career_apply_browser as runner
import pytest
from test_ats_fillers import F, browser, isolated, run  # noqa: F401

SMART = "https://jobs.smartrecruiters.com/Acme/7440001111-devops-engineer"
PORTALS = [
    ("smartrecruiters", SMART, "I’m interested", "data-test='apply-button'"),
    ("zohorecruit", "https://acme.zohorecruit.in/jobs/Careers/123456/DevOps", "I am interested", "id='jobs_apply'"),
    ("icims", "https://careers-acme.icims.com/jobs/4321/devops/job", "Apply for this job online", "class='iCIMS_Action'"),
    ("successfactors", "https://career5.successfactors.eu/career?company=acme&career_job_req_id=38", "Apply now »", "id='applyOptions'"),
    ("bamboohr", "https://acme.bamboohr.com/careers/28", "Apply for this opening", "data-testid='job-apply'"),
]


@pytest.mark.parametrize("kind,url,label,marker", PORTALS)
def test_detect_portals_without_rewriting_posting(kind, url, label, marker):
    assert ats.detect(url) == kind
    assert ats.entry_url(kind, url) == url
    assert ats.detect(url.replace("https://", "https://other@")) is None
    assert ats.detect(url.replace(url.split("/")[2], url.split("/")[2]+".bad.example")) is None


@pytest.mark.parametrize("url", [
    "https://api.smartrecruiters.com/v1/companies", "https://smartrecruiters.com/",
    "https://www.bamboohr.com/", "https://www.icims.com/",
    "https://acme.zohorecruit.com.bad.test/", "https://jobssmartrecruiters.com/Acme/123",
    "https://jobs.smartrecruiters.com:8081/Acme/123", "https://@jobs.smartrecruiters.com/Acme/123",
])
def test_reject_non_portal_routes(url):
    assert ats.detect(url) is None


@pytest.mark.parametrize("origin,destination", [
    (SMART, SMART.replace("/Acme/", "/Other/")),
    (SMART, SMART.replace("7440001111", "7440009999")),
    (SMART, "https://jobs.smartrecruiters.com/oneclick-ui/company/Other/publication/7440001111"),
    (PORTALS[1][1], PORTALS[1][1].replace("123456", "7654321")),
    (PORTALS[2][1], PORTALS[2][1].replace("/4321/", "/4322/")),
    (PORTALS[3][1], PORTALS[3][1].replace("company=acme", "company=other")),
    (PORTALS[4][1], PORTALS[4][1].replace("/28", "/29")),
])
def test_same_host_redirect_cannot_switch_posting(origin, destination):
    result = {"submission_attempted": False, "application_method": "career"}
    assert runner._route_changed({"url":origin}, result, SimpleNamespace(url=destination))
    assert result["reason_code"] == "posting_mismatch"
    assert result["status"] == "no_form"


def test_case_folded_duplicates_encoded_paths_and_dash_placeholders():
    from ats import portals
    sf = "https://career5.successfactors.eu/career"
    assert portals.identity("successfactors", sf + "?company=other&COMPANY=acme&career_job_req_id=38") is None
    assert portals.consistent(PORTALS[3][1], sf + "?company=other&COMPANY=acme") is False
    assert portals.consistent(PORTALS[3][1], sf + "?jobId=99&JOBID=38") is False
    for bad in ("%252f29", "%5c29", "/%255cjobs%255c29", "%2525252f29", "%" + "25" * 6 + "2f29"):
        assert portals.consistent(PORTALS[4][1], "https://acme.bamboohr.com/careers" + bad) is False
    for val in ("--", "—", "-- Select --", "— Select", "Select", "--None--", "-- None"):
        assert portals.is_placeholder(val), val
    for real in ("India", "None", "None."):
        assert not portals.is_placeholder(real), real


def test_duplicate_ambiguous_ids_and_wrong_board_are_not_followed():
    from ats import portals
    broken = PORTALS[3][1] + "&company=other"
    assert portals.identity("successfactors", broken) is None
    assert portals.identity("smartrecruiters", "https://jobs.smartrecruiters.com/company/../999") is None


FORM = """
<form id="application-form" onsubmit="event.preventDefault();fetch('/__event/submitted')">
  <label>Full name*<input name="name" required></label>
  <label>Email*<input name="email" type="email" required></label>
  <label>Resume*<input type="file" name="resume" required></label>
  <button type="submit">Submit application</button>
</form>
"""


@pytest.mark.parametrize("kind,url,label,marker", PORTALS)
def test_application_preview_stops_before_submission(browser, F, tmp_path, kind, url, label, marker):  # noqa: F811
    html = f"""<meta charset="utf-8"><title>DevOps Engineer | Acme</title><h1>DevOps Engineer</h1>
      <button type=button {marker} onclick="this.remove();document.querySelector('section').hidden=false">{label}</button>
      <section hidden>{FORM}</section>"""
    result, events = run(browser, F, tmp_path, url, {url:html}, dry=True)
    assert result.get("ats") == kind and result["status"] == "dry_filled", result.get("reason")
    assert result["filled"] >= 2 and not result["submission_attempted"] and not events


def test_repeated_smartrecruiters_actions_and_unrelated_targets(browser):  # noqa: F811
    page = browser.new_page()
    page.route("**/*", lambda r:r.fulfill(content_type="text/html", body="""
        <h1>DevOps Engineer</h1>
        <button data-test="apply-button" type=button>I'm interested</button>
        <button data-test="apply-button" type=button>I'm interested</button>
        <button disabled type=button>I'm interested</button>
        <form><button type=submit>I'm interested</button></form>
        <a href="https://jobs.smartrecruiters.com/OtherCorp/123">I'm interested</a>
        <a href="/Acme/555555555">I'm interested</a>
        <a href="/oneclick-ui/company/OtherCorp/publication/998877">I'm interested</a>
    """))
    page.goto(SMART)
    offers = runner._apply_candidates(page)
    assert len(offers) == 1 and offers[0]["tag"] == "button"
    page.set_content("""<a href="/Acme/7440001111/apply">I'm interested</a>
                        <a href="/Acme/7440001111/different">I'm interested</a>""")
    assert runner._unique_apply(runner._apply_candidates(page)) is None
    page.close()


@pytest.mark.parametrize("kind,url,label,marker", PORTALS)
def test_required_combobox_is_scoped_verified_and_not_guessed(browser, F, kind, url, label, marker):  # noqa: F811
    page = browser.new_page()
    page.set_content("""
      <ul role=listbox id=other><li role=option>India</li></ul>
      <form>
        <label for=country>Country of residence *</label>
        <button role=combobox type=button aria-controls=countries id=country
          onclick="document.getElementById('countries').hidden=false">Select</button>
        <ul role=listbox id=countries hidden>
          <li role=option onclick="document.getElementById('country').textContent='India';this.parentElement.hidden=true">India</li>
          <li role=option>Australia</li>
        </ul>
        <label for=q>Are you available for a face to face interview? *</label>
        <button role=combobox type=button id=q aria-controls=answers onclick="document.getElementById('answers').hidden=false">Select</button>
        <ul role=listbox id=answers hidden><li role=option>Yes</li><li role=option>No</li></ul>
      </form>""")
    missing = ats.prepare(kind, page, F, {"title":"DevOps Engineer","location":"Delhi"})
    assert page.locator("#country").inner_text() == "India"
    assert page.locator("#q").inner_text() == "Select"
    assert len(missing) == 1 and "interview" in missing[0]
    page.close()


def test_real_miratech_smartrecruiters_markup_and_publication_uuid(browser):  # noqa: F811
    from ats import portals

    pub_uuid = "1e3f84cc-8715-4c31-ba46-f87bc7f5c6a4"
    url = "https://jobs.smartrecruiters.com/Miratech1/744000166049589-site-reliability-engineer-aws-gcp"
    page = browser.new_page()
    page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=f"""
        <style>.hidden{{display:none}}</style>
        <h1>Site Reliability Engineer (AWS &amp; GCP)</h1>
        <a class="button button--primary js-oneclick job-button" data-sr-track="apply" data-sr-track-position="bottom">I'm interested</a>
        <a class="apply-with-smartr-button js-smartr-oneclick hidden" data-sr-track="applyWithSmartr">I'm interested</a>
        <aside><a class="button button--primary js-oneclick" data-sr-track="apply" data-sr-track-position="aside" id="st-apply">I'm interested</a></aside>
        <aside><a class="button button--primary js-oneclick" data-sr-track="apply" data-sr-track-position="header" tabindex="-1" aria-hidden="true">I'm interested</a></aside>
        <a id="st-refer" href="https://jobs.smartrecruiters.com/external-referrals/company/Miratech1/publication/{pub_uuid}?dcr_ci=Miratech1">Refer a friend</a>
    """))
    page.goto(url)
    offers = runner._apply_candidates(page)
    assert len(offers) == 1 and offers[0]["tag"] == "a"
    captured = portals.capture_publication("smartrecruiters", page)
    assert captured == pub_uuid
    oneclick = f"https://jobs.smartrecruiters.com/oneclick-ui/company/Miratech1/publication/{pub_uuid}?dcr_ci=Miratech1"
    other_pub = "https://jobs.smartrecruiters.com/oneclick-ui/company/Miratech1/publication/99999999-8715-4c31-ba46-f87bc7f5c6a4"
    other_tenant = f"https://jobs.smartrecruiters.com/oneclick-ui/company/OtherCorp/publication/{pub_uuid}"
    assert portals.consistent(url, oneclick, allowed_publication=captured) is True
    assert portals.consistent(url, other_pub, allowed_publication=captured) is False
    assert portals.consistent(url, other_tenant, allowed_publication=captured) is False
    assert portals.consistent(url, oneclick, allowed_publication=None) is False
    # Leading/trailing dots, encoded slashes, case-folded SF query params, Zoho year segments, and #st-apply scope.
    assert portals.detect(runner.urlparse(url.replace("jobs.smartrecruiters.com", "jobs.smartrecruiters.com."))) == "smartrecruiters"
    assert portals.consistent(PORTALS[4][1], PORTALS[4][1].replace("/28", "%2f29")) is False
    assert portals.consistent(PORTALS[3][1], "https://career5.successfactors.eu/career?Company=other&JobId=99") is False
    assert portals.identity("successfactors", PORTALS[3][1] + "&jobId=99") is None
    assert portals.identity("zohorecruit", "https://acme.zohorecruit.in/Jobs/2026/123456/DevOps") == ("acme.zohorecruit.in", "123456")
    page.close()
