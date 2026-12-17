"""Offline exact Workday route and manual-review regressions."""
import json

import pytest

import ats_preflight
import career_resolve
import selected_apply
from test_selected_apply import add_job, candidate, tasks  # noqa: F401 - pytest fixture and helpers


RIB = "https://aveva.wd3.myworkdayjobs.com/RIB_Careers/job/RIB-India-Pune/Platform-Engineer_R015814"
QUALYS = "https://qualys.wd5.myworkdayjobs.com/Careers/job/Pune/Site-Reliability-Engineer--Incident-Management_R0005217"

# Synthetic minimal JSON responses matching the public Workday response schema.
POSTINGS = [
    (RIB, "aveva", "RIB_Careers", "RIB Software", "Platform Engineer", "R015814"),
    (QUALYS, "qualys", "Careers", "Qualys", "Site Reliability Engineer, Incident Management", "R0005217"),
]


def workday_info(url, site, title, req_id, **extra):
    """jobPostingInfo with the field names of the public detail GET (synthetic ids, no description)."""
    return {"id": "0000000000000000000000000000000a", "title": title, "location": "Pune", "postedOn": "Posted 22 Days Ago",
            "jobReqId": req_id, "jobPostingId": url.rsplit("/", 1)[-1], "jobPostingSiteId": site,
            "country": {"descriptor": "India", "id": "00000000000000000000000000000001"}, "canApply": True,
            "externalUrl": url, **extra}


class Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self.body = body

    def json(self):
        return self.body


@pytest.mark.parametrize("url,tenant,site,company,title,req_id", POSTINGS)
@pytest.mark.parametrize("locale", ["", "/en-US"])
def test_workday_endpoint(url, tenant, site, company, title, req_id, locale):
    host, path = url.split("/" + site + "/", 1)
    assert ats_preflight.endpoint(host + locale + "/" + site + "/" + path + "?source=LinkedIn") == (
        host + "/wday/cxs/" + tenant + "/" + site + "/" + path)


@pytest.mark.parametrize("url", [
    "https://acme.wd5.myworkdayjobs.com.evil.example/Careers/job/Pune/Engineer_R1",
    "https://acme.wd5.myworkdayjobs.com:444/Careers/job/Pune/Engineer_R1",
    "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/../Engineer_R1",
    "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune%2fOther/Engineer_R1",
    "https://acme.wd5.myworkdayjobs.com/Careers",
])
def test_workday_rejects_invalid_endpoint(url):
    assert ats_preflight.endpoint(url) is None


@pytest.mark.parametrize("url,tenant,site,company,title,req_id", POSTINGS)
@pytest.mark.parametrize("identity", ["jobReqId", "externalPath"])
def test_workday_preflight_exact_posting(url, tenant, site, company, title, req_id, identity):
    info = {"title": title, identity: req_id if identity == "jobReqId" else "/job/" + url.split("/job/", 1)[1]}
    def get(target, **kwargs):
        assert target == ats_preflight.endpoint(url)
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == (2, 3)
        return Response({"jobPostingInfo": info})
    assert ats_preflight.check(url, get)["state"] == "published"


@pytest.mark.parametrize("info", [
    {"title": "Platform Engineer", "jobReqId": "R999"},
    {"title": "Platform Engineer"},
    {"title": "", "jobReqId": "R015814"},
    {"title": "Platform Engineer", "jobReqId": "R999", "externalPath": "/job/Platform-Engineer_R015814"},
    {"title": "Platform Engineer", "externalPath": "/job/Platform-Engineer_R999"},
])
def test_workday_preflight_refuses_unproven_identity(info):
    assert ats_preflight.check(RIB, lambda *a, **kw: Response({"jobPostingInfo": info}))["state"] == "unknown"


@pytest.mark.parametrize("url,tenant,site,company,title,req_id", [
    *POSTINGS,
    ("https://ribsoftware.wd3.myworkdayjobs.com/Careers/job/Pune/Platform-Engineer_R1",
     "ribsoftware", "Careers", "RIB Software Pvt. Ltd.", "Platform Engineer", "R1"),
    ("https://jobs-northstar2.wd5.myworkdayjobs.com/Careers/job/Pune/Platform-Engineer_R1",
     "jobs-northstar2", "Careers", "Northstar Corp", "Platform Engineer", "R1"),
    ("https://aveva.wd3.myworkdayjobs.com/rib-us/job/Pune/Platform-Engineer_R1",
     "aveva", "rib-us", "RIB Software", "Platform Engineer", "R1"),
])
def test_workday_verified_explicit_route(url, tenant, site, company, title, req_id):
    def get(target, **kwargs):
        assert target == ats_preflight.endpoint(url)
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"]["Accept"] == "application/json"
        return Response({"jobPostingInfo": workday_info(url, site, title, req_id)})
    assert career_resolve.verify_explicit_route({"company": company, "title": title, "location": "Pune, Maharashtra, India"},
                                                url, http=get) == url


@pytest.mark.parametrize("company,tenant,site", [
    pytest.param("Northstar Software", "other", "Software_Careers", id="generic-site-token"),
    pytest.param("Data Corp", "jobs-data2", "Careers", id="generic-tenant-token"),
])
def test_workday_rejects_generic_company_words(company, tenant, site):
    url = f"https://{tenant}.wd5.myworkdayjobs.com/{site}/job/Pune/Platform-Engineer_R1"
    job = {"company": company, "title": "Platform Engineer"}
    info = workday_info(url, site, job["title"], "R1")

    assert career_resolve.verify_explicit_route(
        job, url, http=lambda *args, **kwargs: Response({"jobPostingInfo": info})
    ) == ""


@pytest.mark.parametrize("tenant,site", [("bignorthstarhub", "Careers"), ("other", "BigNorthstarHub_Careers")])
def test_workday_rejects_company_word_fragments(tenant, site):
    url = f"https://{tenant}.wd5.myworkdayjobs.com/{site}/job/Pune/Platform-Engineer_R1"
    job = {"company": "Northstar Corp", "title": "Platform Engineer"}
    info = workday_info(url, site, job["title"], "R1")

    assert career_resolve.verify_explicit_route(
        job, url, http=lambda *args, **kwargs: Response({"jobPostingInfo": info})
    ) == ""


@pytest.mark.parametrize("tenant,site,owned", [
    pytest.param("other", "Northstar_Careers", False, id="partial-site"),
    pytest.param("northstarhealth", "External", True, id="joined-tenant"),
    pytest.param("other", "Northstar_Health_Careers", True, id="full-site"),
])
def test_workday_requires_full_company_identity(tenant, site, owned):
    url = f"https://{tenant}.wd5.myworkdayjobs.com/{site}/job/Pune/Platform-Engineer_R1"
    job = {"company": "Northstar Health", "title": "Platform Engineer"}
    info = workday_info(url, site, job["title"], "R1")

    assert career_resolve.verify_explicit_route(
        job, url, http=lambda *args, **kwargs: Response({"jobPostingInfo": info})
    ) == (url if owned else "")


@pytest.mark.parametrize("company,tenant,site,owned", [
    # A tenant named after the whole company still counts when part of the name is a generic word.
    pytest.param("Tech Mahindra", "techmahindra", "External", True, id="full-name-tenant"),
    pytest.param("Global Logic", "other", "GlobalLogic_Careers", True, id="full-name-site"),
    pytest.param("Tech Mahindra", "other", "Tech_Careers", False, id="generic-word-only"),
])
def test_workday_accepts_the_full_company_name(company, tenant, site, owned):
    url = f"https://{tenant}.wd5.myworkdayjobs.com/{site}/job/Pune/Platform-Engineer_R1"
    job = {"company": company, "title": "Platform Engineer"}
    info = workday_info(url, site, job["title"], "R1")

    assert career_resolve.verify_explicit_route(
        job, url, http=lambda *args, **kwargs: Response({"jobPostingInfo": info})
    ) == (url if owned else "")


def test_workday_closed_posting_is_not_a_route():
    info = workday_info(QUALYS, "Careers", "Site Reliability Engineer, Incident Management", "R0005217", canApply=False)
    assert career_resolve.verify_explicit_route({"company": "Qualys", "title": info["title"]}, QUALYS,
                                                http=lambda *a, **kw: Response({"jobPostingInfo": info})) == ""


@pytest.mark.parametrize("change", [
    {"title": "Senior Platform Engineer"}, {"jobReqId": "R999"}, {"location": "Austin"},
])
def test_workday_rejects_mismatched_posting(change):
    info = {"title": "Platform Engineer", "jobReqId": "R015814", "location": "Pune", **change}
    assert career_resolve.verify_explicit_route({"company": "RIB Software", "title": "Platform Engineer", "location": "Pune"}, RIB,
                                                http=lambda *a, **kw: Response({"jobPostingInfo": info})) == ""


@pytest.mark.parametrize("url", [RIB, "https://other.wd5.myworkdayjobs.com/Careers/job/Pune/Example-Engineer_R1"])
def test_workday_rejects_unowned_tenant(url):
    def unexpected(*args, **kwargs):
        pytest.fail("Unowned tenant must not be requested")
    assert career_resolve.verify_explicit_route({"company": "Example Corp", "title": "Platform Engineer"}, url, http=unexpected) == ""



# ---------------------------------------------------------------- every review outcome says why (reason + reason_code)
def linkedin_external(url):
    return {"status": "no_form", "reason_code": "external_route", "external_evidence": "explicit_apply_link",
            "external_url": url, "reason": "Posting advertises a separate employer application link",
            "submission_attempted": False, "submission_confirmed": False}


def run_one(profile, jid, execute, dry=False):
    queued = selected_apply.enqueue(profile, [jid], dry)
    selected_apply.run(queued["task_id"], profile=profile, execute=execute, emit=lambda *a, **k: None)
    task = tasks()[0]
    return task["state"], json.loads(task["result"])


@pytest.mark.parametrize("company,link", [
    ("Veeam Software", "https://careers.veeam.com/vacancies/engineering/1234/site-reliability-engineer"),
    ("Vodafone", "https://jobs.vodafone.com/careers/job/563018690000001"),
    ("Infosys", "https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-EXTERNAL-000001"),
])
def test_company_site_goes_to_the_career_lane(candidate, monkeypatch, company, link):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for a company site"))
    seen = []
    def execute(job, method, dry):
        seen.append((method, job["url"]))
        if method == "linkedin":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}
    state, result = run_one(candidate, add_job(company=company), execute)
    assert seen == [("linkedin", "https://www.linkedin.com/jobs/view/123456789"), ("career", link)]
    assert state == "applied" and result["fallback_from"] == "linkedin"


@pytest.mark.parametrize("verify", [lambda job, url: "", lambda job, url: (_ for _ in ()).throw(RuntimeError("lookup"))])
def test_unverified_ats_route_says_why(candidate, monkeypatch, verify):
    monkeypatch.setattr(career_resolve, "verify_explicit_route", verify)
    state, result = run_one(candidate, add_job(company="RIB Software"), lambda job, method, dry: linkedin_external(RIB))
    assert state == "needs_review"
    assert result["reason_code"] == "route_unverified" and RIB in result["reason"]


def test_workday_account_wall_is_manual(candidate):
    jid = add_job(QUALYS, source="career", company="Qualys")
    state, result = run_one(candidate, jid, lambda job, method, dry: {
        "status": "login", "reason": "needs an account / login", "ats": "workday",
        "submission_attempted": False, "submission_confirmed": False, "filled": 0, "steps": 0})
    assert state == "needs_review" and result["reason_code"] == "account_required" and result["reason"]


@pytest.mark.parametrize("reason", ["no application form found", ""])
def test_career_no_form_always_has_reason_and_code(candidate, reason):
    # Job 263 (Workday, 15 Dec): needs_review with no reason_code.
    jid = add_job(QUALYS, source="career", company="Qualys")
    state, result = run_one(candidate, jid, lambda job, method, dry: {
        "status": "no_form", "reason": reason, "ats": "workday",
        "submission_attempted": False, "submission_confirmed": False, "filled": 0, "steps": 0})
    assert state == "needs_review" and result["reason"] and result["reason_code"]


def test_unresolved_outcome_has_reason_code(candidate):
    jid = add_job("https://careers.example.com/jobs/88", source="career")
    state, result = run_one(candidate, jid, lambda job, method, dry: {
        "status": "unresolved", "reason": "a required question has no answer",
        "submission_attempted": False, "submission_confirmed": False})
    assert state == "requires_input" and result["reason_code"]
