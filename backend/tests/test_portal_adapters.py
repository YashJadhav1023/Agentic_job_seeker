"""Synthetic application pages. Browser requests are intercepted by test_ats_fillers.run."""
from types import SimpleNamespace

import ats
import career_apply_browser as runner
import pytest
from test_ats_fillers import F, browser, isolated, run  # noqa: F401

SMART = "https://jobs.smartrecruiters.com/Acme/7440001111-devops-engineer"


def test_personio_wrapped_german_apply_links_open_only_the_selected_job(browser, F, tmp_path):
    job = "https://sample.jobs.personio.com/job/2954040"
    form = job + "/apply"
    link = '<a href="/job/2954040/apply"><button>Auf diese Stelle bewerben</button></a>'
    pages = {
        job: "<h1>DevOps Engineer</h1>" + link + "<p>Remote</p>" + link,
        form: """<h1>DevOps Engineer</h1><form><label>Full name<input required></label>
                 <label>Email<input type=email required></label><button type=submit>Bewerbung senden</button></form>""",
    }
    result, _ = run(browser, F, tmp_path, job, pages, dry=True)
    assert result["status"] == "dry_filled" and result["filled"] >= 2, result
    assert not result["submission_attempted"]


def test_personio_german_fields_and_confirmation():
    import question_english
    from career_apply_decide import decide_question
    from career_apply_fields import SUCCESS_RX
    start = "Verfügbar ab* (erforderlich) | Verfügbar ab"
    pay = "Gehaltsvorstellung* (erforderlich) | Gehaltsvorstellung"
    facts = {"earliest_start_date": "2027-01-15", "expected_ctc": 600000}
    assert decide_question(start, [], facts) == "2027-01-15"
    assert decide_question(pay, [], facts, {"location": "Germany"}) is None
    assert question_english.english(start) == "Available from (required)"
    assert question_english.english(pay) == "Expected salary (required)"
    assert SUCCESS_RX.search("Wir haben Ihre Bewerbung erhalten.")
    assert not SUCCESS_RX.search("Bewerbung senden")
    assert runner._nav_kind({"tag": "a", "text": "Bewerbung senden"}, kind="personio") is None


@pytest.mark.parametrize("change", [
    {"href": "/job/8888/apply"}, {"href": "https://other.jobs.personio.com/job/42/apply"},
    {"href": "/job/42/apply?redirect=other"}, {"form": True}, {"disabled": True}, {"cookie": True},
    {"data_urls": ["/job/8888/apply"]}, {"text": "Bewerbung absenden"},
])
def test_personio_localized_entry_excludes_unverified_routes_and_submit(change):
    from ats import portals
    url = "https://sample.jobs.personio.de/job/42"
    control = {"tag": "a", "href": "/job/42/apply", "text": "Auf diese Stelle bewerben", **change}
    assert portals.entry_buttons("personio", url, [control], []) == []


KEKA_PHONE = """
<form><div class="form-group">
  <label for="mobilePhone.number">Mobile Phone</label>
  <select name="mobilePhone.countryCode" class="select2-hidden-accessible" tabindex="-1" aria-hidden="true"
          style="display:none" onchange="document.querySelector('.select2-selection__rendered').textContent=this.value">
    <option value=""></option><option value="+91">+91</option><option value="+44">+44</option>
  </select>
  <span class="select2-container"><span class="select2-selection__rendered">Select</span></span>
  <input id="mobilePhone.number" name="mobilePhone.number" maxlength="13" required>
</div></form>"""


def test_keka_phone_pair_reads_back_prefix_and_national_number(browser, F):  # noqa: F811
    page = browser.new_page()
    try:
        for phone, prefix, local in [
            ("+91 9876543210", "+91", "9876543210"),
            ("+44 7700 900123", "+44", "7700900123"),
        ]:
            page.set_content(KEKA_PHONE)
            facts = dict(F, phone=phone, country="India")
            assert ats.prepare("keka", page, facts, {}) == []
            assert page.locator("select").input_value() == prefix
            assert page.locator(".select2-selection__rendered").inner_text() == prefix
            assert page.locator("input").input_value() == local
            assert not any(d["name"] == "mobilePhone.number" for d in runner._collect(page))
    finally:
        page.close()


def test_keka_phone_missing_or_unverified_component_blocks_submission(browser, F):  # noqa: F811
    page = browser.new_page()
    try:
        for html, phone in [
            (KEKA_PHONE, "+49 1234567890"),
            (KEKA_PHONE, "9876543210"),
            (KEKA_PHONE, "919876543210"),
            (KEKA_PHONE, "+44 (0)7700 900123"),
            (KEKA_PHONE, "+91919876543210"),
            (KEKA_PHONE.replace("onchange=", "data-unused="), "+91 9876543210"),
            (KEKA_PHONE.replace("<input ", '<input value="1234567890" '), "+91 9876543210"),
            (KEKA_PHONE.replace("</select>", '<option value="+91">+91</option></select>'), "+91 9876543210"),
        ]:
            page.set_content(html)
            assert ats.prepare("keka", page, dict(F, phone=phone, country="India"), {}) == ["Mobile phone with country code"]
            assert page.locator("input").get_attribute("data-ajs-skip") is None
        page.set_content(KEKA_PHONE)
        assert ats.prepare("jobvite", page, F, {}) == []
        assert not page.locator("select").input_value() and not page.locator("input").input_value()
    finally:
        page.close()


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
<form id="application-form" onsubmit="event.preventDefault();fetch('/__event/submitted', {method:'POST'})">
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


EXTENDED_PORTALS = [
    ("oracle", "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/12345",
     "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/12345/apply/section/1",
     "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2/job/12345"),
    ("taleo", "https://acme.taleo.net/careersection/ex/jobdetail.ftl?lang=en&job=2400123",
     "https://acme.taleo.net/careersection/ex/jobapply.ftl?lang=en&job=2400123",
     "https://acme.taleo.net/careersection/ex/jobdetail.ftl?lang=en&job=2400999"),
    ("jobvite", "https://jobs.jobvite.com/acme/job/oAbCd123",
     "https://jobs.jobvite.com/acme/job/oAbCd123/apply",
     "https://jobs.jobvite.com/other/job/oAbCd123"),
    ("rippling", "https://ats.rippling.com/acme/jobs/123e4567-e89b-12d3-a456-426614174000",
     "https://ats.rippling.com/acme/jobs/123e4567-e89b-12d3-a456-426614174000/apply",
     "https://ats.rippling.com/acme/jobs/999e4567-e89b-12d3-a456-426614174999"),
    ("teamtailor", "https://acme.teamtailor.com/jobs/123456-devops-engineer",
     "https://acme.teamtailor.com/jobs/123456-devops-engineer/applications/new",
     "https://acme.teamtailor.com/jobs/654321-other-role"),
    ("recruitee", "https://acme.recruitee.com/o/devops-engineer",
     "https://acme.recruitee.com/o/devops-engineer/c/new",
     "https://acme.recruitee.com/o/other-role"),
    ("breezy", "https://acme.breezy.hr/p/abc123def456",
     "https://acme.breezy.hr/p/abc123def456/apply",
     "https://acme.breezy.hr/p/zzz999yyy888"),
    ("jazzhr", "https://acme.applytojob.com/apply/AbCd1234/DevOps-Engineer",
     "https://acme.applytojob.com/apply/AbCd1234/DevOps-Engineer?source=Direct",
     "https://acme.applytojob.com/apply/ZzYy9999/Other-Role"),
    ("pinpoint", "https://acme.pinpointhq.com/postings/123e4567-e89b-12d3",
     "https://acme.pinpointhq.com/postings/123e4567-e89b-12d3/applications/new",
     "https://acme.pinpointhq.com/postings/999e4567-e89b-12d3"),
    ("personio", "https://acme.jobs.personio.de/job/987654",
     "https://acme.jobs.personio.de/job/987654/apply",
     "https://acme.jobs.personio.de/job/111222"),
    ("darwinbox", "https://acme.darwinbox.in/ms/candidate/careers/a65f12bc34",
     "https://acme.darwinbox.in/ms/candidate/careers/a65f12bc34/apply",
     "https://acme.darwinbox.in/ms/candidate/careers/b99z88yy77"),
    ("keka", "https://acme.keka.com/careers/jobdetails/54321",
     "https://acme.keka.com/careers/applyjob/54321",
     "https://acme.keka.com/careers/jobdetails/99999"),
    ("freshteam", "https://acme.freshteam.com/jobs/Ab12Cd34Ef",
     "https://acme.freshteam.com/jobs/Ab12Cd34Ef/apply",
     "https://acme.freshteam.com/jobs/Zy98Xw76Vu"),
    ("gem", "https://jobs.gem.com/acme/am9iX2lkXzEyMw",
     "https://jobs.gem.com/acme/am9iX2lkXzEyMw/apply",
     "https://jobs.gem.com/other/am9iX2lkXzEyMw"),
]


@pytest.mark.parametrize("kind,url,same_apply,other_posting", EXTENDED_PORTALS)
def test_extended_registry_detect_identity_and_route_safety(kind, url, same_apply, other_posting):
    from ats import portals
    assert ats.detect(url) == kind
    assert ats.entry_url(kind, url) == url
    assert ats.detect(url.replace("https://", "https://user@")) is None
    assert ats.detect(url.replace(url.split("/")[2], url.split("/")[2] + ".evil.example")) is None
    assert portals.identity(kind, url) is not None
    assert portals.consistent(url, same_apply) is True
    assert portals.consistent(url, other_posting) is False


def test_extended_registry_rejects_marketing_hosts_and_taleo_duplicate_ids():
    from ats import portals
    for bad in [
        "https://www.oraclecloud.com/jobs",
        "https://www.taleo.net/",
        "https://www.teamtailor.com/",
        "https://www.recruitee.com/",
        "https://www.keka.com/",
        "https://api.rippling.com/jobs/123456",
        "https://www.darwinbox.in/careers/home",
    ]:
        assert ats.detect(bad) is None
    taleo = "https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=2400123"
    assert portals.identity("taleo", taleo + "&JOB=2400999") is None
    assert portals.consistent(taleo, taleo + "&JOB=2400999") is False


def test_portals_prepare_handles_input_combobox_and_typeless_button_with_readback(browser, F):  # noqa: F811
    page = browser.new_page()
    page.set_content("""
      <form onsubmit="event.preventDefault()">
        <label for=country>Country of residence *</label>
        <input id=country role=combobox aria-controls=countries value=""
          onclick="document.getElementById('countries').hidden=false">
        <ul role=listbox id=countries hidden>
          <li role=option onclick="document.getElementById('country').value='India';this.parentElement.hidden=true">India</li>
          <li role=option>Australia</li>
        </ul>
        <label for=country2>Work country *</label>
        <button role=combobox id=country2 aria-controls=countries2
          onclick="document.getElementById('countries2').hidden=false">Select</button>
        <ul role=listbox id=countries2 hidden>
          <li role=option onclick="document.getElementById('country2').textContent='India';this.parentElement.hidden=true">India</li>
        </ul>
      </form>""")
    missing = ats.prepare("oracle", page, F, {"title": "DevOps Engineer", "location": "Delhi"})
    assert missing == []
    assert page.locator("#country").input_value() == "India"
    assert page.locator("#country2").inner_text() == "India"
    page.close()


def test_verify_mail_covers_new_extended_ats_senders():
    import verify_mail
    for host, sender in [
        ("acme.pinpointhq.com", "Pinpoint <noreply@pinpointhq.com>"),
        ("acme.jobs.personio.de", "Personio <noreply@personio.com>"),
        ("jobs.gem.com", "Gem <noreply@gem.com>"),
    ]:
        assert verify_mail.extract("Verification code", "Your code is 112233.", host, sender=sender)["code"] == "112233"
