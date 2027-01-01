"""ATS apply coverage, batch 3: SmartRecruiters js-oneclick, Google Forms, Workable entry, preflight, Zoho, 404, iframe.

Local fixture pages and route-fulfilled pages only (no network). Browser tests need a Chromium."""
import functools
import http.server
import threading
from pathlib import Path

import pytest

import career_apply_browser as cb
import career_apply_fields as caf
from ats import portals, workable
from test_career_apply import F, browser, isolated_form_environment  # noqa: F401  (fixtures reused)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
UUID = "3f2b1c9e-8a7d-4e6f-9b5a-1c2d3e4f5a6b"
SR_POSTING = "https://jobs.smartrecruiters.com/Miratech1/744000000000799-devops-engineer"
SR_ONECLICK = f"/oneclick-ui/company/Miratech1/publication/{UUID}?dcr_ci=Miratech1"
SR_HTML = (f'<html><body><h1>DevOps Engineer</h1><a class="js-oneclick" data-sr-track="apply" href="{SR_ONECLICK}">'
           "Apply now</a></body></html>")


@pytest.fixture
def fx_site(monkeypatch):
    _orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def routed(browser):
    """routed({url: html}, start_url) -> (ctx, page). Every other request is aborted: no network."""
    ctxs = []

    def make(pages, start):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.set_default_timeout(8000)
        ctxs.append(ctx)

        def handle(route):
            target = pages.get(route.request.url)
            if target is None:
                return route.abort()
            return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=target)
        ctx.route("**/*", handle)
        page = ctx.new_page()
        page.goto(start)
        return ctx, page

    yield make
    for c in ctxs:
        c.close()


def new_res(**extra):
    res = {"submission_attempted": False, "application_method": "career", "dry_run": True}
    res.update(extra)
    return res


@pytest.fixture(autouse=True)
def no_reservation_db(monkeypatch):
    import selected_apply
    monkeypatch.setattr(selected_apply, "reserve_redirect", lambda job, dest, dry=True: None)


# ---------------------------------------------------------------- SmartRecruiters js-oneclick
def test_smartrecruiters_js_oneclick_publication_allowed(routed):
    _ctx, page = routed({SR_POSTING: SR_HTML}, SR_POSTING)
    # The apply control is an a.js-oneclick without the referral/apply data attributes the old selector needed.
    page.evaluate("document.querySelector('a.js-oneclick').removeAttribute('data-sr-track')")
    assert portals.capture_publication("smartrecruiters", page) == UUID
    page.evaluate("document.querySelector('a.js-oneclick').setAttribute('data-sr-track','apply')")
    cands = cb._apply_candidates(page)
    assert [b["href"] for b in cands] == [SR_ONECLICK], cands
    # The runner passes the captured UUID when it already holds one.
    assert cb._apply_candidates(page, "career", allowed_publication=UUID.upper()) == cands
    assert cb._apply_candidates(page, "career", allowed_publication="00000000-0000-4000-8000-000000000000") == []


def _btn(href):
    return {"text": "Apply now", "aria": "", "href": href, "data_urls": [], "tag": "a", "type": "", "disabled": False,
            "form": False, "cookie": False}


def test_smartrecruiters_smartr_me_and_wrong_tenant_rejected():
    host = "https://jobs.smartrecruiters.com"
    good = _btn(f"{host}{SR_ONECLICK}")
    assert portals.entry_buttons("smartrecruiters", SR_POSTING, [good], [good], allowed_publication=UUID) == [good]
    assert portals.entry_buttons("smartrecruiters", SR_POSTING, [good], [good]) == []  # UUID not verified from the page
    for href in (
        f"https://smartr.me/oneclick-ui/company/Miratech1/publication/{UUID}",
        f"{host}/oneclick-ui/company/OtherCorp/publication/{UUID}",
        f"{host}/oneclick-ui/company/Miratech1/publication/00000000-0000-4000-8000-000000000000",
        f"{host}/Miratech1/744000000000800-devops-engineer",
        f"{host}/OtherCorp/744000000000799-devops-engineer",
    ):
        bad = _btn(href)
        assert portals.entry_buttons("smartrecruiters", SR_POSTING, [bad], [bad], allowed_publication=UUID) == [], href
    # A non-numeric posting never opts into the publication exception.
    slug_posting = "https://jobs.smartrecruiters.com/Miratech1/devops"
    assert portals.entry_buttons("smartrecruiters", slug_posting, [good], [good], allowed_publication=UUID) == []
    # Duplicate smart_entry anchors pointing to the exact same publication href collapse cleanly; distinct hrefs stay ambiguous.
    top = dict(_btn(f"{host}{SR_ONECLICK}"), smart_entry=True)
    bot = dict(_btn(f"{host}{SR_ONECLICK}"), smart_entry=True)
    assert portals.entry_buttons("smartrecruiters", SR_POSTING, [top, bot], [top, bot], allowed_publication=UUID) == [top]
    other_href = dict(_btn(f"{host}/Miratech1/744000000000799-devops-engineer/apply"), smart_entry=True)
    assert len(portals.entry_buttons("smartrecruiters", SR_POSTING, [top, other_href], [top, other_href], allowed_publication=UUID)) == 2


# ---------------------------------------------------------------- Google Forms routes
GF_SHORT_ID = "AbC123_xyz-9"
GF_FORM_ID = "1FAIpQLSeneRam7hElDg6opIyEu2bfc1W6LNngGcbbI1Zb8tc-pgBJCg"
GF_SHORT = f"https://forms.gle/{GF_SHORT_ID}"
GF_VIEW = f"https://docs.google.com/forms/d/e/{GF_FORM_ID}/viewform"
GF_CLOSED = f"https://docs.google.com/forms/d/e/{GF_FORM_ID}/closedform"
GF_JOB = {"id": 289, "url": GF_SHORT, "title": "DevOps Engineer", "company": "Acme"}


def test_forms_gle_redirect_is_verified_route(routed):
    job = dict(GF_JOB)
    _ctx, page = routed({GF_VIEW: "<html><body><h1>Application</h1></body></html>"}, GF_VIEW)
    assert page.url == GF_VIEW
    res = new_res()
    assert cb._route_changed(job, res, page) is False, res
    assert job["_verified_origin"] == GF_VIEW and res["verified_url"] == GF_VIEW
    # A click-time move is never accepted this way.
    job2, res2 = dict(GF_JOB), new_res()
    assert cb._route_changed(job2, res2, page, after_click=True) is True
    assert res2["reason_code"] == "unverified_redirect"


def test_forms_gle_closedform_reports_closed(routed):
    job = dict(GF_JOB)
    _ctx, page = routed({GF_CLOSED: "<html><body>Application</body></html>"}, GF_CLOSED)
    res = new_res()
    assert cb._route_changed(job, res, page) is True
    assert res["status"] == "closed" and "no longer accepting" in res["reason"]


@pytest.mark.parametrize("dest", [
    f"https://evil.test/forms/d/e/{GF_FORM_ID}/viewform",
    "https://docs.google.com/forms/d/e/short/viewform",
    f"https://docs.google.com/forms/d/e/{GF_FORM_ID}/edit",
    f"https://docs.google.com.evil.test/forms/d/e/{GF_FORM_ID}/viewform",
])
def test_forms_gle_non_google_redirect_still_rejected(routed, dest):
    job = dict(GF_JOB)
    _ctx, page = routed({dest: "<html><body><h1>Application</h1></body></html>"}, dest)
    res = new_res()
    assert cb._route_changed(job, res, page) is True
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect"
    assert "_verified_origin" not in job


@pytest.mark.parametrize("dest", [
    "https://user@docs.google.com/forms/d/e/AbC123_xyz-9/viewform",
    "https://docs.google.com:8443/forms/d/e/AbC123_xyz-9/viewform",
    "http://docs.google.com/forms/d/e/AbC123_xyz-9/viewform",
])
def test_forms_gle_userinfo_port_and_http_rejected(monkeypatch, dest):
    from types import SimpleNamespace
    monkeypatch.setattr(cb, "_blockers", lambda page: {"challenge": False, "denied": False, "password": False, "body": ""})
    monkeypatch.setattr(cb, "_login_required", lambda page, blockers: False)
    job, res = dict(GF_JOB), new_res()
    assert cb._route_changed(job, res, SimpleNamespace(url=dest)) is True
    assert res["reason_code"] == "unverified_redirect" and "_verified_origin" not in job


# ---------------------------------------------------------------- Google Forms listbox + multi-section
def test_gforms_dropdown_and_next_section_dry_run(browser, fx_site, F, tmp_path):  # noqa: F811
    ctx = browser.new_context()
    posts = []
    ctx.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
    url = fx_site + "/fx_gforms_multisection.html"
    try:
        probe = ctx.new_page()
        probe.goto(url)
        descs = cb._collect(probe)
        lbs = [d for d in descs if d.get("role") == "listbox"]
        assert len(lbs) == 1, descs
        assert (lbs[0]["kind"], lbs[0]["tag"], lbs[0]["required"]) == ("select", "div", True)
        assert [o["text"] for o in lbs[0]["options"]] == ["Choose", "Immediate", "15 days", "30 days", "60 days"]
        assert cb._apply_action(probe, lbs[0], "select", 3) is True
        assert probe.evaluate("localStorage.lb") == "30 days"
        probe.close()
        r = cb.apply_one(ctx, {"id": 5, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, True, None,
                         shot_dir=tmp_path / "shots", step_pause_ms=20)
        check = ctx.new_page()
        check.goto(url)
        submitted = check.evaluate("localStorage.submitted")
    finally:
        ctx.close()
    assert r["status"] in ("dry_filled", "preview_ready"), (r["status"], r.get("reason"), r.get("unresolved"), r.get("missing"))
    assert r["steps"] >= 2 and r["filled"] >= 2, r
    assert submitted is None and not posts


def test_listbox_ignores_aria_controlled_comboboxes_and_ambiguous_options(browser):
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.set_content(
            '<h1>Job</h1>'
            '<label for=c>Country *</label><input id=c role=combobox aria-controls=menu aria-expanded=true>'
            '<ul id=menu role=listbox><li role=option>India</li></ul>'
            '<div role=listbox id=two aria-label="Pick *"><div role=option>Same</div><div role=option>Same</div></div>')
        descs = cb._collect(page)
        lbs = [d for d in descs if d.get("role") == "listbox"]
        assert [d["label"] for d in lbs] == ["Pick *"], descs
        assert cb._apply_action(page, lbs[0], "select", 0) is False  # ambiguous: never guessed
        # aria-owns menus and native <select role=listbox> must not be collected as duplicate div listboxes.
        page.set_content(
            '<h1>Job</h1>'
            '<label for=c2>Country *</label><input id=c2 role=combobox aria-owns=menu2 aria-expanded=true>'
            '<ul id=menu2 role=listbox><li role=option>India</li></ul>'
            '<label for=sel>Role</label><select id=sel role=listbox><option>DevOps</option></select>')
        descs2 = cb._collect(page)
        assert [d for d in descs2 if d.get("tag") == "div" and d.get("role") == "listbox"] == [], descs2
    finally:
        ctx.close()


def test_openqodex_regressions(browser):
    from ats import workday
    # Workday historical experience/education start dates must not take earliest_start_date.
    F_date = {"earliest_start_date": "2027-02-01"}
    for wid, wlabel in [
        ("workExperience-1--startDate-dateSectionYear-input", "Start Date"),
        ("education-1--startDate-dateSectionYear-input", "Start Date"),
        ("previousEmployment-0--startDate-dateSectionMonth-input", "Start Date"),
    ]:
        assert workday._date_value({"id": wid, "label": wlabel}, F_date) == "", wid
    assert workday._date_value({"id": "availableStartDate-dateSectionYear-input", "label": "Earliest start date"}, F_date) == "2027"
    # Multi-line body containing a standalone 404 line (e.g. table cell) must not be treated as closed.
    assert not caf.CLOSED_RX.search("DevOps Engineer\nOffice\n404\nPune, India")
    assert caf.CLOSED_RX.search("  404  ")
    # _iti_phone_ok must fail closed when dial code is missing/unreadable; optional field inside required container stays optional.
    ctx = browser.new_context()
    try:
        pg = ctx.new_page()
        pg.set_content('<div class="iti"><input type="tel" name="phone" class="iti__tel-input"></div>')
        assert cb._iti_phone_ok(pg.locator("input"), "9876543210", "+919876543210") is False
        pg.set_content(
            '<fieldset><legend class="required">Section</legend>'
            '<label for=opt>LinkedIn (Optional)</label><input id=opt type="text">'
            '</fieldset>')
        descs = cb._collect(pg)
        assert len(descs) == 1 and descs[0]["required"] is False, descs
    finally:
        ctx.close()


# ---------------------------------------------------------------- Workable entry
def test_workable_entry_url_from_redirected_posting_only():
    base = "https://apply.workable.com/acme/j/ABC123DEF4"
    for src in (base, base + "/", base + "?utm=x#top", base + "/?utm=x"):
        assert workable.entry_url("workable", src) == base + "/apply/", src
    assert workable.entry_url("workable", base + "/apply/") == base + "/apply/"
    for src in ("https://apply.workable.com/j/ABC123DEF4", "https://apply.workable.com/j/ABC123DEF4/",
                "https://apply.workable.com/acme/", "https://acme.workable.com/j/ABC123DEF4",
                "https://apply.workable.com.evil.test/acme/j/ABC123DEF4"):
        assert workable.entry_url("workable", src) == src, src
    import ats
    assert ats.entry_url("workable", base) == base + "/apply/"


# ---------------------------------------------------------------- Preflight
ASHBY_URL = "https://jobs.ashbyhq.com/acme/6f1b2c3d-1111-4222-8333-444455556666"
ASHBY_PAGE = ("<html><body><h1>Application Form</h1><form><label for=fn>First name *</label><input id=fn required>"
              "<label for=ln>Last name *</label><input id=ln required><label for=em>Email *</label>"
              "<input id=em type=email required></form></body></html>")


class _Resp:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def test_ashby_board_without_job_is_unavailable():
    import ats_preflight as pf
    other = {"jobs": [{"id": "11111111-1111-4111-8111-111111111111", "jobUrl": "https://jobs.ashbyhq.com/acme/1"}]}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp(other)) == {"state": "unavailable"}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp({"jobs": []})) == {"state": "unavailable"}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp(ValueError("bad json"))) == {"state": "unknown"}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp({"apiVersion": "1"})) == {"state": "unknown"}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp({"jobs": "x"})) == {"state": "unknown"}
    assert pf.check(ASHBY_URL, get=lambda *a, **k: _Resp([])) == {"state": "unknown"}


@pytest.mark.parametrize("ats_name", ["ashby", "workday"])
def test_preflight_published_skips_title_heuristic(routed, monkeypatch, ats_name):
    import ats_preflight as pf
    calls = []
    monkeypatch.setattr(pf, "check", lambda url, get=None: calls.append(url) or {"state": "published"})
    _ctx, page = routed({ASHBY_URL: ASHBY_PAGE}, ASHBY_URL)
    job = {"id": 1, "url": ASHBY_URL, "title": "Staff Platform Engineer", "company": "Acme"}
    res = new_res(ats=ats_name)
    _page, scope, descs = cb._reach_form(page.context, page, job, res)
    assert scope is not None and descs and calls == [ASHBY_URL], (res, calls)

    # Not proven published: the title heuristic still stops the run.
    calls.clear()
    monkeypatch.setattr(pf, "check", lambda url, get=None: calls.append(url) or {"state": "unknown"})
    res = new_res(ats=ats_name)
    _page, scope, _descs = cb._reach_form(page.context, page, dict(job), res)
    assert scope is None and res["status"] == "no_form" and calls == [ASHBY_URL]

    # A matching title never costs a preflight request.
    calls.clear()
    res = new_res(ats=ats_name)
    ok_job = dict(job, title="Application Form")
    _page, scope, _descs = cb._reach_form(page.context, page, ok_job, res)
    assert scope is not None and calls == []

    # Other ATS kinds never consult preflight for the title check.
    res = new_res(ats="greenhouse")
    _page, scope, _descs = cb._reach_form(page.context, page, dict(job), res)
    assert scope is None and calls == []


# ---------------------------------------------------------------- Zoho Recruit tenant
ZOHO = "https://acme.zohorecruit.in/jobs/Careers/123456/DevOps"
ZOHO_PAGE = "<html><body><h1>DevOps Engineer</h1><p>Apply</p></body></html>"


def _zoho_route(routed, url, company):
    job = {"id": 2, "url": "https://careers.acme.com/jobs/devops", "title": "DevOps Engineer", "company": company}
    _ctx, page = routed({url: ZOHO_PAGE}, url)
    res = new_res()
    return job, res, cb._route_changed(job, res, page)


def test_zoho_tenant_matching_company_is_allowed(routed):
    job, res, stopped = _zoho_route(routed, ZOHO, "Acme Pvt Ltd")
    assert stopped is False, res
    assert res["ats"] == "zohorecruit" and job["_verified_origin"] == ZOHO
    # Changed on purpose (item 1): the other hosted portals are accepted by the same proof, tenant + one job number + title.
    for url in ("https://careers-acme.icims.com/jobs/4321/devops/job", "https://acme.bamboohr.com/careers/28",
                "https://career5.successfactors.eu/career?company=acme&career_job_req_id=38"):
        _job, res, stopped = _zoho_route(routed, url, "Acme")
        assert stopped is False, (url, res)
    # Another company's tenant, or an address without a job number, stays rejected on every one of them.
    for url, company in [(ZOHO.replace("acme.", "other."), "Acme"),
                         ("https://acme.zohorecruit.in/jobs/Careers/DevOps", "Acme"),
                         ("https://careers-acme.icims.com/jobs/4321/devops/job", "Beta"),
                         ("https://acme.bamboohr.com/careers", "Acme"),
                         ("https://acmeworks.bamboohr.com/careers/28", "Acme"),
                         ("https://career5.successfactors.eu/career?company=other&career_job_req_id=38", "Acme")]:
        _job, res, stopped = _zoho_route(routed, url, company)
        assert stopped is True and res["reason_code"] == "unverified_redirect", url


# ---------------------------------------------------------------- CLOSED_RX
@pytest.mark.parametrize("text", [
    "Job ID 4046721 - DevOps Engineer", "Requisition R-404-2026", "Call +91 98404 55555", "Salary 404000 INR",
    "REF-2404", "Posted 2026-04-04",
])
def test_closed_rx_ignores_bare_404_in_ids(text):
    assert not caf.CLOSED_RX.search(text), text


@pytest.mark.parametrize("text", [
    "404", "  404  ", "Error 404", "HTTP 404", "status 404", "404 Not Found", "404 error", "404 page not found",
    "Page not found", "This job has been removed", "no longer accepting applications",
])
def test_closed_rx_still_matches_real_not_found(text):
    assert caf.CLOSED_RX.search(text), text


# ---------------------------------------------------------------- Embedded iframe form
def test_embedded_iframe_form_preview_stops_before_submit(browser, fx_site, F, tmp_path):  # noqa: F811
    ctx = browser.new_context()
    posts = []
    ctx.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
    url = fx_site + "/fx_embedded_iframe_host.html"
    try:
        page = ctx.new_page()
        page.goto(url)
        scope, descs = cb._find_form(page)
        assert scope is not None and scope is not page and scope.url.endswith("/fx_embedded_iframe_form.html")
        assert {"first_name", "last_name", "email"} <= {d["name"] for d in descs}
        page.close()
        r = cb.apply_one(ctx, {"id": 6, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, True, None,
                         shot_dir=tmp_path / "shots", step_pause_ms=20)
        check = ctx.new_page()
        check.goto(fx_site + "/fx_embedded_iframe_form.html")
        submitted = check.evaluate("localStorage.submitted")
    finally:
        ctx.close()
    assert r["status"] in ("dry_filled", "preview_ready"), r
    assert r["filled"] >= 3 and not r["submission_attempted"], r
    assert submitted is None and not posts


# ---------------------------------------------------------------- B49: tracker / ATS hop to the employer's own site
# Live 26 Dec (jobs 955, 958, 925, 930): Indeed's apply link (appcast, recruitics, SuccessFactors, grnh.se) moved to the
# employer's own careers domain showing the exact role, and the run stopped as "unverified destination".
B49_JOB = {"id": 955, "url": "https://click.appcast.io/t/abc", "title": "Data Platform Engineer", "company": "Johnson Controls"}
B49_PAGE = "<html><head><title>Data Platform Engineer</title></head><body><h1>Data Platform Engineer</h1><p>Apply</p></body></html>"


@pytest.mark.parametrize("dest,company", [
    ("https://jobs.johnsoncontrols.com/job/WD30288863", "Johnson Controls"),
    ("https://careers.hcltech.com/job/Platform-Engineer-III/209415-en_US", "HCLTech"),
    ("https://jobs.apple.com/en-us/details/200701539-0321", "Apple"),
    ("https://www.mongodb.com/careers/jobs/8511249", "MongoDB"),
])
def test_b49_hop_to_employer_own_domain_with_exact_role_is_verified(routed, dest, company):
    job = dict(B49_JOB, company=company)
    _ctx, page = routed({dest: B49_PAGE}, dest)
    res = new_res()
    assert cb._route_changed(job, res, page) is False, res
    assert job["_verified_origin"] == dest


@pytest.mark.parametrize("dest,html", [
    ("https://jobs.johnsoncontrolsjobs.com/job/WD30288863", B49_PAGE),       # look-alike domain
    ("https://johnsoncontrols.example-host.com/job/WD30288863", B49_PAGE),   # employer name only as a subdomain
    ("https://in.indeed.com/viewjob?jk=397264d3f4b86794", B49_PAGE),         # aggregator
    ("https://jobs.johnsoncontrols.com/job/WD30288863", B49_PAGE.replace("Data Platform Engineer", "Data Analyst")),
])
def test_b49_lookalike_aggregator_or_other_role_stays_refused(routed, dest, html):
    job = dict(B49_JOB)
    _ctx, page = routed({dest: html}, dest)
    res = new_res()
    assert cb._route_changed(job, res, page) is True
    assert res["reason_code"] == "unverified_redirect" and "_verified_origin" not in job


def test_b49_employer_hop_after_a_click_stays_refused(routed):
    dest = "https://jobs.johnsoncontrols.com/job/WD30288863"
    job = dict(B49_JOB)
    _ctx, page = routed({dest: B49_PAGE}, dest)
    res = new_res()
    assert cb._route_changed(job, res, page, after_click=True) is True
    assert res["reason_code"] == "unverified_redirect"
