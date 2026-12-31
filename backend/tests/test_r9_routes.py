"""Offline tests for Round 9 employer-route verification (Ashby, myworkdaysite, Greenhouse aliases, location noise).

All HTTP calls are mocked; no network requests are made."""
import pytest
import requests

import ats_preflight
import career_resolve as cr


UUID_1 = "12345678-1234-1234-1234-123456789012"
UUID_2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
ASHBY_URL = f"https://jobs.ashbyhq.com/Skydropx/{UUID_1}"
ASHBY_APP_URL = f"https://jobs.ashbyhq.com/Skydropx/{UUID_1}/application?utm_source=linkedin"
WORKDAY_SITE_URL = "https://wd3.myworkdaysite.com/recruiting/acme/External/job/Pune/Platform-Engineer_R015814"
WORKDAY_SITE_LOCALE_URL = "https://wd1.myworkdaysite.com/en-US/recruiting/acme/External/job/Pune/Platform-Engineer_R015814?source=LinkedIn"
GH_DRW_URL = "https://job-boards.greenhouse.io/drweng/jobs/8106437"


class Response:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def unexpected(*args, **kwargs):
    pytest.fail("Unexpected HTTP call")


# ---------------------------------------------------------------- 1. ats_preflight: Ashby & *.myworkdaysite.com
@pytest.mark.parametrize(("url", "expected"), [
    (ASHBY_URL, "https://api.ashbyhq.com/posting-api/job-board/Skydropx"),
    (ASHBY_APP_URL, "https://api.ashbyhq.com/posting-api/job-board/Skydropx"),
    ("https://jobs.ashbyhq.com/Skydropx", None),
    ("https://jobs.ashbyhq.com/Skydropx/not-a-uuid", None),
    ("https://jobs.ashbyhq.com.evil.example/Skydropx/" + UUID_1, None),
    ("https://jobs.ashbyhq.com:8443/Skydropx/" + UUID_1, None),
    ("http://jobs.ashbyhq.com/Skydropx/" + UUID_1, None),
    (WORKDAY_SITE_URL, "https://wd3.myworkdaysite.com/wday/cxs/acme/External/job/Pune/Platform-Engineer_R015814"),
    (WORKDAY_SITE_LOCALE_URL, "https://wd1.myworkdaysite.com/wday/cxs/acme/External/job/Pune/Platform-Engineer_R015814"),
    ("https://wd3.myworkdaysite.com.evil.example/recruiting/acme/External/job/Pune/Engineer_R1", None),
    ("https://wd3.myworkdaysite.com:444/recruiting/acme/External/job/Pune/Engineer_R1", None),
    ("https://wd3.myworkdaysite.com/recruiting/acme/External/job/Pune/../Engineer_R1", None),
    ("https://wd3.myworkdaysite.com/recruiting/acme/External/job/Pune%2fOther/Engineer_R1", None),
    ("https://wd3.myworkdaysite.com/recruiting/acme/External", None),
    ("https://wd3.myworkdaysite.com/acme/External/job/Pune/Engineer_R1", None),
])
def test_ashby_and_myworkdaysite_endpoints(url, expected):
    assert ats_preflight.endpoint(url) == expected


@pytest.mark.parametrize(("status", "body", "state"), [
    (200, {"apiVersion": "1", "jobs": [{"id": UUID_1, "title": "DevOps Engineer"}]}, "published"),
    (200, {"apiVersion": "1", "jobs": [{"title": "DevOps Engineer", "jobUrl": ASHBY_URL}]}, "published"),
    (200, {"apiVersion": "1", "jobs": [{"id": UUID_2, "title": "DevOps Engineer"}]}, "unavailable"),
    (200, {"apiVersion": "1", "jobs": []}, "unavailable"),
    (200, ValueError("bad json"), "unknown"),
    (404, {}, "unavailable"),
    (410, {}, "unavailable"),
    (429, {}, "unknown"),
    (503, {}, "unknown"),
    (302, {}, "unknown"),
])
def test_ashby_preflight_check_states(status, body, state):
    def get(target, **kwargs):
        assert target == "https://api.ashbyhq.com/posting-api/job-board/Skydropx"
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == (2, 3)
        return Response(status, body)

    assert ats_preflight.check(ASHBY_URL, get)["state"] == state


def test_ashby_preflight_timeout_is_unknown():
    def get(*args, **kwargs):
        raise requests.Timeout()

    assert ats_preflight.check(ASHBY_URL, get)["state"] == "unknown"


@pytest.mark.parametrize(("status", "body", "state"), [
    (200, {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R015814"}}, "published"),
    (200, {"jobPostingInfo": {"title": "Platform Engineer", "externalPath": "/job/Pune/Platform-Engineer_R015814"}}, "published"),
    (200, {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R999"}}, "unknown"),
    (200, {"jobPostingInfo": {"title": "", "jobReqId": "R015814"}}, "unknown"),
    (404, {}, "unavailable"),
    (503, {}, "unknown"),
])
def test_myworkdaysite_preflight_check_states(status, body, state):
    def get(target, **kwargs):
        assert target == "https://wd3.myworkdaysite.com/wday/cxs/acme/External/job/Pune/Platform-Engineer_R015814"
        assert kwargs["allow_redirects"] is False
        return Response(status, body)

    assert ats_preflight.check(WORKDAY_SITE_URL, get)["state"] == state


def test_myworkdaysite_preflight_timeout_is_unknown():
    def get(*args, **kwargs):
        raise requests.Timeout()

    assert ats_preflight.check(WORKDAY_SITE_URL, get)["state"] == "unknown"


# ---------------------------------------------------------------- 2. verify_explicit_route: Ashby
def test_ashby_explicit_route_ok():
    job = {"company": "Skydropx", "title": "Site Reliability Engineer", "location": "Pune Division, Maharashtra, India"}
    payload = {
        "apiVersion": "1",
        "jobs": [
            {"id": UUID_2, "title": "Other Role", "location": "Austin"},
            {"id": UUID_1, "title": "Site Reliability Engineer", "location": "Pune, India", "jobUrl": ASHBY_URL},
        ],
    }

    def get(target, **kwargs):
        assert target == "https://api.ashbyhq.com/posting-api/job-board/Skydropx"
        assert kwargs["allow_redirects"] is False
        return Response(200, payload)

    assert cr.verify_explicit_route(job, ASHBY_URL, http=get) == ASHBY_URL


def test_ashby_title_mismatch_stays_unverified():
    job = {"company": "Skydropx", "title": "Site Reliability Engineer", "location": "Pune, India"}
    payload = {
        "apiVersion": "1",
        "jobs": [{"id": UUID_1, "title": "Database Reliability Engineer", "location": "Pune, India"}],
    }
    assert cr.verify_explicit_route(job, ASHBY_URL, http=lambda *a, **k: Response(200, payload)) == ""


def test_ashby_company_mismatch_stays_unverified():
    job = {"company": "Skydropx", "title": "Site Reliability Engineer", "location": "Pune, India"}
    # Completely different board slug: its public page may be read once, and a page that does not name the company proves nothing.
    assert cr.verify_explicit_route(job, f"https://jobs.ashbyhq.com/othercorp/{UUID_1}", http=lambda *a, **k: Response(200)) == ""
    # Prefix-similar board slug without matching company in JSON must be refused.
    payload = {
        "apiVersion": "1",
        "jobs": [{"id": UUID_1, "title": "Site Reliability Engineer", "location": "Pune, India", "company_name": "Skydropx Other"}],
    }
    assert cr.verify_explicit_route(job, f"https://jobs.ashbyhq.com/skydropx-other/{UUID_1}",
                                    http=lambda *a, **k: Response(200, payload)) == ""


@pytest.mark.parametrize("status,body", [
    (404, {}),
    (500, {}),
    (429, {}),
    (200, ValueError("not json")),
    (200, {"apiVersion": "1", "jobs": []}),
])
def test_ashby_http_error_or_missing_posting_stays_unverified(status, body):
    job = {"company": "Skydropx", "title": "Site Reliability Engineer", "location": "Pune, India"}
    assert cr.verify_explicit_route(job, ASHBY_URL, http=lambda *a, **k: Response(status, body)) == ""


def test_ashby_timeout_stays_unverified():
    job = {"company": "Skydropx", "title": "Site Reliability Engineer", "location": "Pune, India"}

    def timeout_get(*args, **kwargs):
        raise requests.Timeout()

    assert cr.verify_explicit_route(job, ASHBY_URL, http=timeout_get) == ""


# ---------------------------------------------------------------- 3. Greenhouse alias boards (job 454: drweng vs DRW)
def test_greenhouse_alias_board_accepted_only_when_json_names_company():
    job = {"company": "DRW", "title": "Site Reliability Engineer", "location": "Pune, Maharashtra, India"}
    body = {"id": 8106437, "title": "Site Reliability Engineer", "company_name": "DRW", "location": {"name": "Pune, India"}}
    assert cr.owned_by("DRW", "DRW") is True
    assert cr.verify_explicit_route(job, GH_DRW_URL, http=lambda *a, **k: Response(200, body)) == GH_DRW_URL


@pytest.mark.parametrize("extra", [
    {"company_name": "Other Engineering Inc"},
    {"company_name": "DRW Other"},
    {},  # no company/board name in JSON: never accept on slug similarity alone
])
def test_greenhouse_alias_board_refused_when_json_names_other_or_missing(extra):
    job = {"company": "DRW", "title": "Site Reliability Engineer", "location": "Pune, Maharashtra, India"}
    body = {"id": 8106437, "title": "Site Reliability Engineer", "location": {"name": "Pune, India"}, **extra}
    assert cr.verify_explicit_route(job, GH_DRW_URL, http=lambda *a, **k: Response(200, body)) == ""


def test_greenhouse_acme_other_refused_when_json_names_another_company():
    job = {"company": "Acme", "title": "DevOps Engineer", "location": "Pune, India"}
    body = {"id": 2, "title": "DevOps Engineer", "company_name": "Acme Other", "location": {"name": "Pune, India"}}
    assert cr.verify_explicit_route(job, "https://boards.greenhouse.io/acme-other/jobs/2",
                                    http=lambda *a, **k: Response(200, body)) == ""


# ---------------------------------------------------------------- 4. Location normalization (jobs 383, 409, 64)
@pytest.mark.parametrize(("job_loc", "pub_loc", "accepted"), [
    ("Pune Division, Maharashtra, India", "Pune, India", True),
    ("Pune Division, Maharashtra, India", "Hyderabad", False),
    ("Pune, India", "Pune Division, Maharashtra, India", True),
    ("Greater Bengaluru Area, Karnataka, India", "Bengaluru, India", True),
    ("Pune Metropolitan Region, India", "Pune, India", True),
    ("New York, NY, USA", "New Delhi, India", False),
    ("Hyderabad, Telangana, India", "IND-BLR", False),
])
def test_location_normalization_and_city_comparison(job_loc, pub_loc, accepted):
    job = {"company": "Acme", "title": "DevOps Engineer", "location": job_loc}
    url = "https://boards.greenhouse.io/acme/jobs/2"
    body = {"id": 2, "title": "DevOps Engineer", "location": {"name": pub_loc}}
    expected = url if accepted else ""
    assert cr.verify_explicit_route(job, url, http=lambda *a, **k: Response(200, body)) == expected


# ---------------------------------------------------------------- 5. myworkdaysite.com & Workday rejected cases from report
def test_myworkdaysite_route_ok_and_mismatches():
    job = {"company": "Acme", "title": "Platform Engineer", "location": "Pune Division, Maharashtra, India"}
    ok_info = {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R015814", "location": "Pune, India", "canApply": True}}
    assert cr.verify_explicit_route(job, WORKDAY_SITE_URL, http=lambda *a, **k: Response(200, ok_info)) == WORKDAY_SITE_URL

    # Mismatched city
    bad_loc = {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R015814", "location": "Hyderabad", "canApply": True}}
    assert cr.verify_explicit_route(job, WORKDAY_SITE_URL, http=lambda *a, **k: Response(200, bad_loc)) == ""

    # Mismatched title (DBRE vs SRE, job 296 pattern)
    dbre_job = {"company": "Acme", "title": "Site Reliability Engineer", "location": "Pune, India"}
    dbre_info = {"jobPostingInfo": {"title": "Database Reliability Engineer", "jobReqId": "R015814", "location": "Pune, India", "canApply": True}}
    assert cr.verify_explicit_route(dbre_job, WORKDAY_SITE_URL, http=lambda *a, **k: Response(200, dbre_info)) == ""

    # Unowned tenant on myworkdaysite.com must not be requested
    unowned = "https://wd3.myworkdaysite.com/recruiting/other/External/job/Pune/Platform-Engineer_R015814"
    assert cr.verify_explicit_route(job, unowned, http=unexpected) == ""


def test_report_rejected_workday_cases():
    # Job 105: tenant 'wk' vs 'Wolters Kluwer' stays unverified without HTTP
    wk_url = "https://wk.wd3.myworkdayjobs.com/External/job/Pune/Engineer_R105"
    assert cr.verify_explicit_route({"company": "Wolters Kluwer", "title": "Engineer", "location": "Pune"}, wk_url, http=unexpected) == ""

    # Job 64: IND-BLR vs Hyderabad stays unverified
    wd_url = "https://acme.wd1.myworkdayjobs.com/External/job/IND-BLR/Platform-Engineer_R64"
    ind_blr = {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R64", "location": "IND-BLR", "canApply": True}}
    assert cr.verify_explicit_route({"company": "Acme", "title": "Platform Engineer", "location": "Hyderabad, India"},
                                    wd_url, http=lambda *a, **k: Response(200, ind_blr)) == ""

    # Job 347: aveva/RIB_Careers for RIB Software accepted only when title & location match, refused on wrong company
    rib_url = "https://aveva.wd3.myworkdayjobs.com/RIB_Careers/job/RIB-India-Pune/Platform-Engineer_R015814"
    rib_info = {"jobPostingInfo": {"title": "Platform Engineer", "jobReqId": "R015814", "location": "Pune, India", "canApply": True}}
    assert cr.verify_explicit_route({"company": "RIB Software", "title": "Platform Engineer", "location": "Pune Division, Maharashtra, India"},
                                    rib_url, http=lambda *a, **k: Response(200, rib_info)) == rib_url
    assert cr.verify_explicit_route({"company": "Other Software", "title": "Platform Engineer", "location": "Pune, India"},
                                    rib_url, http=unexpected) == ""


# ---------------------------------------------------------------- 6. Unsupported hosts unchanged
@pytest.mark.parametrize("url", [
    f"https://ats.rippling.com/acme/jobs/{UUID_1}",
    "https://careers-acme.icims.com/jobs/1234/engineer/job",
    "https://acme.avature.net/careers/JobDetail/Engineer/1234",
    "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1234",
    "https://careers.acme.com/jobs/1234",
])
def test_unsupported_hosts_remain_unverified(url):
    assert ats_preflight.endpoint(url) is None
    assert ats_preflight.check(url, unexpected) == {"state": "unknown"}
    job = {"company": "Acme", "title": "Engineer", "location": "Pune, India"}
    # A tenant code that is not the company's name may be proven by the page itself; a page that says nothing proves nothing.
    http = (lambda *a, **k: Response(200)) if "oraclecloud" in url else unexpected
    assert cr.verify_explicit_route(job, url, http=http) == ""
