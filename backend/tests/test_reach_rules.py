"""Items 5 and 9 without a browser: which number, company, place and word prove a job. Invented employers only."""
import pytest

import career_apply_browser as cb
import career_resolve as cr
import posting_identity as pi


class Reply:
    def __init__(self, body=None, status=200, location="", text=""):
        self.body, self.status_code, self.headers, self.text = body, status, {"Location": location} if location else {}, text
        self.url = ""

    def json(self):
        if self.body is None:
            raise ValueError("no json")
        return self.body


JOB = {"title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}
WD = "https://acme.wd3.myworkdayjobs.com/Acme_Careers/job/Pune/DevOps-Engineer"


def workday(url, req, last=None, title="DevOps Engineer", **more):
    info = {"title": title, "jobReqId": req, "location": "Pune, India", "canApply": True, **more}
    if last:
        info["externalUrl"] = WD.rsplit("/", 1)[0] + "/" + last
    detail = {}
    return cr.verify_explicit_route(JOB, url, http=lambda *a, **k: Reply({"jobPostingInfo": info}), detail=detail), detail.get("why")


# ---------------------------------------------------------------- the Workday number
@pytest.mark.parametrize("tail,req", [("_JR_15321", "JR_15321"), ("_164608-1", "164608"), ("_R-24022-2", "R-24022"), ("_R-24022", "R-24022"), ("_JR_15321/apply", "JR_15321"),
                                      ("_R-24022-2", "R-24022-2")])
def test_an_open_workday_job_is_found_by_its_own_number(tail, req):
    url = WD + tail
    assert workday(url, req, "DevOps-Engineer" + tail.replace("/apply", ""))[0] == url


@pytest.mark.parametrize("tail,req,last", [("_JR_15321", "15321", "DevOps-Engineer_JR_99915321"), ("_9915321", "15321", None), ("_R-24022-123", "R-24022", None),
                                           ("_R-24022-2", "R-24022", "DevOps-Engineer_R-24022-3"), ("_JR_15321", "JR_15322", None)])
def test_another_number_is_never_this_job(tail, req, last):
    assert workday(WD + tail, req, last) == ("", "posting_not_found")


def test_a_closed_workday_job_is_not_a_route():
    assert workday(WD + "_JR_15321", "JR_15321", canApply=False)[1] == "cannot_apply"


def test_a_job_and_its_repost_are_one_vacancy():
    one = pi.requisition(WD + "_R-24022")
    assert one and one == pi.requisition(WD + "_R-24022-1") == pi.requisition(WD + "_R-24022-2/apply")
    assert pi.requisition(WD + "_164608-1") == pi.requisition(WD + "_164608")
    assert pi.requisition(WD + "_R-24022") != pi.requisition(WD + "_R-24023")
    assert pi.requisition(WD + "_2026-15") != pi.requisition(WD + "_2026-16"), "a year and a number is no repost"


# ---------------------------------------------------------------- job sites
@pytest.mark.parametrize("url", ["https://jobicy.com/jobs/1-devops", "https://www.simplyhired.com/job/x1", "https://jooble.org/desc/1", "https://cutshort.io/job/x", "https://www.linkedin.com/jobs/view/1"])
def test_known_job_sites(url):
    assert cr.is_job_site(url)


@pytest.mark.parametrize("url", ["https://careers.acme.com/jobs/1", "https://acme.bamboohr.com/careers/28", "https://boards.greenhouse.io/acme/jobs/1", "https://careers.google.com/jobs/1", ""])
def test_employers_and_portals_are_no_job_sites(url):
    assert not cr.is_job_site(url)


def _boards(jobs):
    def get(url, **k):
        if "boards-api.greenhouse.io/v1/boards/acme/jobs?" in url or url.endswith("/boards/acme/jobs"):
            return Reply({"jobs": jobs})
        for j in jobs:
            if url.endswith(f"/boards/acme/jobs/{j['id']}"):
                return Reply(j)
        return Reply(None, 404)
    return get


def _gh(n, title="DevOps Engineer", place="Pune, India", company="Acme"):
    return {"id": n, "title": title, "location": {"name": place}, "company_name": company, "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{n}"}


def test_a_job_site_link_is_replaced_by_the_employers_own_posting():
    job = dict(JOB, apply_url="https://jobicy.com/jobs/1-devops", url="https://jobicy.com/jobs/1-devops")
    r = cr.resolve(job, use_firecrawl=False, http=_boards([_gh(1), _gh(2, "Sales Lead")]), domain_of=lambda c: "", search=lambda q: [])
    assert r.get("apply_url") == "https://boards.greenhouse.io/acme/jobs/1" and r.get("proven") is True, r


@pytest.mark.parametrize("jobs", [[_gh(1, place="Berlin, Germany")], [_gh(1), _gh(2)], [_gh(1, title="Senior DevOps Engineer")], [_gh(1, company="Acme Tools")][:0], []],
                         ids=["other_place", "two_the_same", "other_title", "none", "empty"])
def test_no_single_proven_posting_keeps_the_job_for_the_owner(jobs):
    job = dict(JOB, apply_url="https://jobicy.com/jobs/1-devops", url="https://jobicy.com/jobs/1-devops")
    r = cr.resolve(job, use_firecrawl=False, http=_boards(jobs), domain_of=lambda c: "", search=lambda q: [])
    assert not r.get("proven") and "jobicy" not in str(r.get("apply_url")), r


# ---------------------------------------------------------------- the short link of Greenhouse
def test_a_short_link_through_the_employers_own_page(monkeypatch):
    def get(url, **k):
        if "grnh.se" in url:
            return Reply(None, 302, "https://careers.acme.com/open-roles?gh_jid=4711001&utm_source=x")
        return Reply(_gh(4711001)) if url.endswith("/boards/acme/jobs/4711001") else Reply(None, 404)
    monkeypatch.setattr(cr.requests, "get", get)
    assert cr.verify_explicit_route(JOB, "https://grnh.se/abc123de", http=get) == "https://job-boards.greenhouse.io/acme/jobs/4711001"


@pytest.mark.parametrize("to", ["https://careers.otherfirm.com/roles?gh_jid=4711001", "http://careers.acme.com/roles?gh_jid=4711001", "https://careers.acme.com/roles",
                                "https://careers.acme.com/roles?gh_jid=4711001&gh_jid=4711002", "https://careers.acme.com/roles?gh_jid=x"])
def test_any_other_hop_of_a_short_link_is_refused(monkeypatch, to):
    get = lambda url, **k: Reply(None, 302, to) if "grnh.se" in url else Reply(_gh(4711001))  # noqa: E731
    monkeypatch.setattr(cr.requests, "get", get)
    detail = {}
    assert cr.verify_explicit_route(JOB, "https://grnh.se/abc123de", http=get, detail=detail) == "" and detail["why"] == "short_link_unverified"


# ---------------------------------------------------------------- the company written in another way
@pytest.mark.parametrize("url,company,mine", [
    ("https://careers.acme.com/1", "Acme in India", True), ("https://acme.ai/careers/1", "Acme AI", True), ("https://careers.acme.com/1", "Acme", True),
    ("https://acme.com/1", "Acme AI", False), ("https://acme.ai/1", "Acme Tools", False), ("https://india.com/1", "Acme in India", False), ("https://careers.acmetools.com/1", "Acme in India", False),
    ("https://careers.inin.com/1", "Made in Pune", False)])
def test_whose_domain(url, company, mine):
    assert cr.owned_registrable_domain(url, company) is mine


def page_of(org, site="https://www.acmegroup.example.com", title="DevOps Engineer", org_url="https://www.betterparent.com"):
    return ('<html><script type="application/ld+json">{"@type":"JobPosting","title":"%s","hiringOrganization":{"@type":"Organization","name":"%s","sameAs":"%s"}}</script></html>'
            % (title, org, org_url))


@pytest.mark.parametrize("org,org_url,title,ok", [
    ("Acme", "https://www.betterparent.com", "DevOps Engineer", True), ("Acme Ltd", "https://betterparent.com/", "DevOps Engineer", True),
    ("Better Parent", "https://www.betterparent.com", "DevOps Engineer", False), ("Acme", "https://www.acme.com", "DevOps Engineer", False),
    ("Acme", "", "DevOps Engineer", False), ("Acme", "https://www.betterparent.com", "Sales Lead", False)])
def test_a_page_on_another_domain_must_name_the_company_and_itself(org, org_url, title, ok):
    url = "https://careers.betterparent.com/job/4711"
    detail = {}
    got = cr.verify_explicit_route(JOB, url, http=lambda *a, **k: Reply(None, text=page_of(org, title=title, org_url=org_url)), detail=detail)
    assert bool(got) is ok, detail


def test_a_board_whose_name_differs_from_the_company_but_says_so():
    url = "https://boards.greenhouse.io/acmehq2/jobs/4711001"
    assert cr.verify_explicit_route(JOB, url, http=lambda *a, **k: Reply(_gh(4711001))) == url
    assert cr.verify_explicit_route(JOB, "https://boards.greenhouse.io/zzz/jobs/4711001", http=lambda *a, **k: Reply(_gh(4711001))) != ""
    assert cr.verify_explicit_route(JOB, "https://boards.greenhouse.io/zzz/jobs/4711001", http=lambda *a, **k: Reply(_gh(4711001, company="Zzz"))) == ""


# ---------------------------------------------------------------- places
@pytest.mark.parametrize("a,b,same", [("Bengaluru East, Karnataka, India", "Bengaluru, India", True), ("Pune West, Maharashtra, India", "Pune, India", True),
                                      ("Bengaluru East, India", "Pune, India", False), ("Bengaluru East, India", "Mumbai South, India", False),
                                      ("East London, South Africa", "London, United Kingdom", False)])
def test_a_district_is_its_city(a, b, same):
    assert cr._locations_match(a, b) is same


# ---------------------------------------------------------------- Apply in every supported language
WORDS = """Aplica|¡Aplica!|¡Aplica ahora!|Aplica aquí|Aplicar ahora|Aplique ahora|Postula|Postúlate|¡Postúlate ahora!|Postule aquí|Inscríbete|Inscríbete ahora|Solicita este empleo|Enviar candidatura|
Bewirb dich|Bewirb dich jetzt|Bewirb dich jetzt!|Jetzt bewerben|Bewerben Sie sich jetzt|Hier bewerben|Postulez|Postulez maintenant|Postuler|Postulez ici !|Je postule|Candidatez|Candidatez maintenant|
Candidate-se|Candidate-se agora!|Candidata-te|Candidatar-me|Inscreva-se|Aplique já|Candidati|Candidati ora|Candidati qui|Invia la tua candidatura|Solliciteer|Solliciteer nu|Solliciteer direct!|Reageer op deze vacature|
Ansök|Ansök nu|Sök tjänsten|Ansøg|Ansøg nu|Søg stillingen|Søk nå|Søk på stillingen|Hae paikkaa|Hae nyt|Aplikuj|Aplikuj teraz|Zaaplikuj|Zaaplikuj teraz|Odpovědět|Přihlásit se na pozici|Başvur|Hemen başvur|Jelentkezem|Jelentkezz|
応募する|今すぐ応募|応募はこちら|立即申请|申请职位|지원하기|지금 지원하기|आवेदन करें|अभी आवेदन करें|Apply|Apply now!|→ Apply now|«Apply»|Apply here:""".replace("\n", "").split("|")


@pytest.mark.parametrize("word", WORDS)
def test_apply_is_known_in_the_command_form(word):
    assert cb._apply_match({"text": word, "aria": ""}), word


@pytest.mark.parametrize("word", ["Aplica filtros", "Aplicar filtros", "Applica filtro", "Postulaciones", "Bewerbung zurückziehen", "Bewerbungstipps", "Postuler plus tard", "Candidature spontanée : conseils", "Inscríbete al boletín",
                                  "Inscreva-se na newsletter", "Apply filters", "How to apply", "Applied", "Apply later", "申请退款", "応募履歴", "Aplica con LinkedIn", "Solicita información", "Candidati già registrati", "Candidatos"])
def test_other_words_are_not_apply(word):
    assert not cb._apply_match({"text": word, "aria": ""}), word
