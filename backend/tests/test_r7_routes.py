"""Offline exact Workday route and manual-review regressions."""
import pytest

import ats_preflight


RIB = "https://aveva.wd3.myworkdayjobs.com/RIB_Careers/job/RIB-India-Pune/Platform-Engineer_R015814"
QUALYS = "https://qualys.wd5.myworkdayjobs.com/Careers/job/Pune/Site-Reliability-Engineer--Incident-Management_R0005217"

# Synthetic minimal JSON responses matching the public Workday response schema.
POSTINGS = [
    (RIB, "aveva", "RIB_Careers", "RIB Software", "Platform Engineer", "R015814"),
    (QUALYS, "qualys", "Careers", "Qualys", "Site Reliability Engineer - Incident Management", "R0005217"),
]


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


