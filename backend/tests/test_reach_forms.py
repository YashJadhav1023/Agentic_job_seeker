"""Items 5 and 9: the ways to a form that stopped although the employer and the job can be proven, and the look-alikes that
must still stop. Invented employers only."""
import json

import pytest

import career_resolve
from reach_world import FORM, JOB, F, browser, html, isolated_form_environment, posting, world  # noqa: F401

TRACKER = "https://go.click-tracker.net/r/91"
HOP = "<!doctype html><script>location.replace(%s)</script>"
DATA = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting","title":"%s","hiringOrganization":{"@type":"Organization","name":"%s"}}</script>'


def hop(world, target, page, company="Acme", routes=None, **kw):  # noqa: F811
    return world({TRACKER: HOP % json.dumps(target), target.split("?")[0]: page, target: page, target.split("?")[0].rsplit("/", 1)[0] + "/send": "{}",
                  "https://" + target.split("/")[2] + "/send": "{}", **(routes or {})}, url=TRACKER, job={"company": company}, **kw)


# ---------------------------------------------------------------- a link that leads to a hosted portal
PORTALS = ["https://acme.bamboohr.com/careers/28", "https://careers-acme.icims.com/jobs/4321/devops/job",
           "https://acme.teamtailor.com/jobs/4711-devops-engineer", "https://acme.recruitee.com/o/devops-engineer"]


@pytest.mark.parametrize("url", PORTALS)
def test_the_companys_own_portal_is_reached(world, url):  # noqa: F811
    r = hop(world, url, posting(FORM))
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


@pytest.mark.parametrize("url", ["https://otherfirm.bamboohr.com/careers/28", "https://acme.bamboohr.com/careers", "https://acmetools.teamtailor.com/jobs/4711-devops-engineer",
                                 "https://acme.teamtailor.com/jobs/4711-devops-engineer"], ids=["other_tenant", "no_number", "longer_name", "other_title"])
def test_another_tenant_or_job_is_refused(world, url):  # noqa: F811
    page = posting(FORM, h1="Sales Lead", title="Sales Lead").replace("DevOps", "Sales") if url.startswith("https://acme.team") else posting(FORM)
    r = hop(world, url, page)
    assert r["status"] == "no_form" and r["reason_code"] == "unverified_redirect" and not r["filled"] and not r["sends"], r


ORACLE = "https://abcd.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/2207"


@pytest.mark.parametrize("org,title,ok", [("Acme", "DevOps Engineer", True), ("Acme Ltd", "DevOps Engineer", True), ("Other Firm", "DevOps Engineer", False),
                                          ("Acme Tools", "DevOps Engineer", False), ("", "DevOps Engineer", False), ("Acme", "Sales Lead", False)])
def test_a_tenant_code_needs_the_portals_own_word(world, org, title, ok):  # noqa: F811
    r = hop(world, ORACLE, posting(FORM, head=DATA % (title, org) if org else ""))
    assert (r["status"] == "applied") is ok and (bool(r["filled"]) is ok), r
    assert ok or r["reason_code"] == "unverified_redirect"


# ---------------------------------------------------------------- an Apply button that only opens a menu
def menu(entries, press="", n=2, h1="Job Title: DevOps Engineer"):
    one = """<div><button type=button class=btn data-toggle=dropdown aria-haspopup=true aria-expanded=false onclick="%s;const m=document.getElementById('m');m.hidden=!m.hidden;this.setAttribute('aria-expanded',String(!m.hidden))">Apply now</button></div>""" % press
    return posting(one * n + f"<ul id=m role=menu hidden>{entries}</ul>", h1=h1, head=DATA % ("DevOps Engineer", "Acme"))


GO = '<li><a role=menuitem href="/apply/4711">Apply Now</a></li>'


@pytest.mark.parametrize("n", [1, 2])
def test_the_entry_inside_the_apply_menu_is_followed(world, n):  # noqa: F811
    r = world({JOB: menu(GO + '<li><a role=menuitem href="/li">Start apply with LinkedIn</a></li>', n=n), "https://careers.acme.com/apply/4711": posting(FORM), "https://careers.acme.com/send": "{}"})
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_a_menu_with_two_ways_is_left_alone(world):  # noqa: F811
    r = world({JOB: menu(GO + '<li><a role=menuitem href="/apply/9999">Apply</a></li>')})
    assert r["status"] == "no_form" and not r["submission_attempted"], r


def test_a_menu_button_that_posts_is_no_menu(world, monkeypatch):  # noqa: F811
    import site_accounts
    monkeypatch.setattr(site_accounts, "signed_in", lambda url: True)
    r = world({JOB: menu(GO, press="fetch('/api/apply',{method:'POST'})", n=1), "https://careers.acme.com/apply/4711": posting(FORM), "https://careers.acme.com/api/apply": "{}"})
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not any("/apply/4711" in u for _, u, _ in r["log"]), r


# ---------------------------------------------------------------- several Apply buttons on a portal
def test_copies_of_one_button_on_a_portal(world):  # noqa: F811
    url = "https://acme.bamboohr.com/careers/28"
    b = f'<button type=button onclick="x.innerHTML=document.getElementById(\'t\').innerHTML">Apply for This Job</button>'
    r = world({url: posting(f"{b}<p>text</p>{b}<div id=x></div><template id=t>{FORM}</template>"), "https://acme.bamboohr.com/send": "{}"}, url=url)
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_buttons_of_two_jobs_on_a_portal_stay_a_stop(world, tmp_path):  # noqa: F811
    url = "https://acme.bamboohr.com/careers/28"
    b = "<button type=button>%s</button>"
    r = world({url: posting(b % "Apply for This Job" + "<article><h3>Sales Lead</h3>" + b % "Apply now" + "</article><article><h3>DevOps Engineer</h3>" + b % "Apply" + "</article>")}, url=url)
    assert r["status"] == "no_form" and not r["submission_attempted"] and not r["filled"], r
    assert r["reason_code"] != "ambiguous_posting" or r["entry_buttons"] and r["screenshot"], r


# ---------------------------------------------------------------- command forms of Apply
@pytest.mark.parametrize("label", ["¡Aplica ahora!", "Postúlate aquí", "Bewirb dich jetzt!", "Postulez maintenant", "Candidate-se já!", "Candidati subito!", "Solliciteer direct!"])
def test_apply_in_the_command_form(world, label):  # noqa: F811
    r = world({JOB: posting(f'<a class=btn href="/apply/4711">{label}</a>'), "https://careers.acme.com/apply/4711": posting(FORM), "https://careers.acme.com/send": "{}"})
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


# ---------------------------------------------------------------- closed, home page, late title
@pytest.mark.parametrize("says", ["This position is not available anymore.", "Sorry, you can't view this job because it's not available."])
def test_more_ways_to_say_closed(world, says):  # noqa: F811
    assert world({JOB: posting(f"<p>{says}</p>")})["status"] == "closed"


def test_a_hidden_or_contradicted_closed_line_does_not_count(world):  # noqa: F811
    r = world({JOB: posting('<p hidden>This position is not available anymore.</p><p>This position is not available anymore in Delhi.</p><a href="/apply/4711">Apply now</a>'),
               "https://careers.acme.com/apply/4711": posting(FORM), "https://careers.acme.com/send": "{}"})
    assert r["status"] == "applied", r


def test_a_company_home_page_is_named_as_such(world):  # noqa: F811
    r = world({"https://www.acme.com/": html("<h1>We build things</h1>", title="Acme")}, url="https://www.acme.com/")
    assert r["status"] == "no_form" and "home page" in r["reason"], r


def test_a_title_that_is_drawn_late(world):  # noqa: F811
    r = world({JOB: html(f"<div id=x></div><template id=t><h1>DevOps Engineer</h1>{FORM}</template><script>setTimeout(()=>x.innerHTML=t.innerHTML,7000)</script>", title="Careers"),
               "https://careers.acme.com/send": "{}"})
    assert r["status"] == "applied", r


# ---------------------------------------------------------------- the page declares the address but shows no button
WD = "https://acme.wd3.myworkdayjobs.com/Acme_Careers/job/Pune/DevOps-Engineer_R-24022-1"


def proven(job, value, http=None, detail=None):
    return value if value == WD else ""


@pytest.mark.parametrize("number,ok", [("24022", True), ("99999", False)])
def test_the_declared_apply_address_is_proven_then_followed(world, monkeypatch, number, ok):  # noqa: F811
    monkeypatch.setattr(career_resolve, "verify_explicit_route", proven)
    url = "https://careers.acme.com/global/en/job/R-24022/DevOps-Engineer"
    data = json.dumps({"job": {"reqId": f"R-{number}", "applyUrl": WD + "/apply"}})
    r = world({url: posting("", head=f"<script>var page = {data};</script>"), WD: posting(FORM), "https://acme.wd3.myworkdayjobs.com/send": "{}"}, url=url)
    assert any(u == WD for _, u, _ in r["log"]) is ok and not r["submission_attempted"] or r["status"] == "applied", r


def test_an_open_workday_job_without_a_button_gets_its_own_form_address(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(career_resolve, "workday_open", lambda url, title="": True, raising=False)
    r = world({WD: posting(""), WD + "/apply/applyManually": posting(FORM), "https://acme.wd3.myworkdayjobs.com/send": "{}"}, url=WD)
    assert any(u.endswith("/apply/applyManually") for _, u, _ in r["log"]), r


def test_a_workday_job_that_is_not_proven_open_is_not_opened(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(career_resolve, "workday_open", lambda url, title="": None, raising=False)
    r = world({WD: posting(""), WD + "/apply/applyManually": posting(FORM)}, url=WD)
    assert not any(u.endswith("/applyManually") for _, u, _ in r["log"]) and r["reason_code"] == "workday_apply_missing" and r["screenshot"], r


def test_a_workday_job_that_takes_no_application_is_closed(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(career_resolve, "workday_open", lambda url, title="": False, raising=False)
    r = world({WD: posting(""), WD + "/apply/applyManually": posting(FORM)}, url=WD)
    assert r["status"] == "closed" and not r["filled"], r


# ---------------------------------------------------------------- a job site is not the employer
def test_nothing_is_pressed_on_a_job_site(world):  # noqa: F811
    url = "https://jobs.many-employers.net/view/4711"
    data = '<script type="application/ld+json">{"@type":"JobPosting","title":"DevOps Engineer","hiringOrganization":{"name":"Acme","sameAs":"https://www.acme.com"}}</script>'
    r = world({url: posting('<button type=button onclick="fetch(\'/api/quick\',{method:\'POST\'})">Apply now</button>', head=data)}, url=url)
    assert r["status"] == "no_form" and r["reason_code"] == "job_site" and not r["submission_attempted"], r
    assert not [x for x in r["log"] if x[0] == "POST"], r


def test_a_list_page_titled_like_the_job_is_not_the_job(world):  # noqa: F811
    r = world({JOB: html("<h1>Open roles</h1><p>QA Engineer</p><button>Apply</button><p>DevOps Engineer</p><button>Apply</button>")})
    assert r["status"] == "no_form" and not r["submission_attempted"] and not r["filled"], r
