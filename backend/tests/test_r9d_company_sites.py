"""Tests for R9d: automatic career-lane apply on owned company sites and Naukri external popup reading.

Synthetic data only; all browser pages are served locally via ctx.route.
"""
import pytest


@pytest.mark.parametrize("company,domain", [("Tech Corp", "tech.com"), ("Digital Ltd", "digital.com")])
def test_generic_legal_stripped_company_not_owned(company, domain):
    assert not career_resolve.owned_registrable_domain("https://" + domain, company)

import autopilot
import career_apply as ca
import career_apply_browser as cb
import career_resolve
import core
import notify
import selected_apply
from conftest import launch_chromium
from test_r7_routes import linkedin_external, run_one
from test_selected_apply import add_job, candidate, tasks  # noqa: F401 - pytest fixture and helpers


NAUKRI_URL = "https://www.naukri.com/job-listings-devops-engineer-acme-123"
EMPLOYER_URL = "https://careers.acme.com/jobs/123"
EMPLOYER_PAGE = (
    "<h1>DevOps Engineer</h1>"
    "<form><input name=email oninput=\"fetch('/touched')\" onclick=\"fetch('/touched')\"></form>"
)
PROFILE = {"applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210"}}


@pytest.fixture
def isolated_browser(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(isolated_browser, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE, applicant=dict(PROFILE["applicant"], resume_path=str(pdf)))
    return ca.facts(p)


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def _naukri_apply(browser, F, tmp_path, html, pages=None, *, job=None, dry=True):
    """Run apply_one on a synthetic Naukri page served via ctx.route -> (result, external_urls, open_pages)."""
    pages = pages or {}
    seen = []
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)

    def route(r):
        url = r.request.url
        if url == NAUKRI_URL:
            return r.fulfill(status=200, content_type="text/html", body=html)
        seen.append(url)
        for prefix, body in pages.items():
            if url.startswith(prefix):
                return r.fulfill(status=200, content_type="text/html", body=body)
        return r.abort()

    ctx.route("**/*", route)
    try:
        res = ca.apply_one(
            ctx,
            {"id": 9001, "url": NAUKRI_URL, "title": "DevOps Engineer", "company": "Acme", **(job or {})},
            F,
            dry,
            platform="naukri",
            shot_dir=tmp_path / "shots",
            step_pause_ms=20,
        )
        left = len(ctx.pages)
    finally:
        ctx.close()
    return res, seen, left


def _naukri_external_route(browser, html, pages=None, *, job=None, dry=True):
    """Run cb._external_route directly on a synthetic Naukri page -> (url, external_urls, open_pages)."""
    pages = pages or {}
    seen = []
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)

    def route(r):
        url = r.request.url
        if url == NAUKRI_URL:
            return r.fulfill(status=200, content_type="text/html", body=html)
        seen.append(url)
        for prefix, body in pages.items():
            if url.startswith(prefix):
                return r.fulfill(status=200, content_type="text/html", body=body)
        return r.abort()

    ctx.route("**/*", route)
    try:
        page = ctx.new_page()
        page.goto(NAUKRI_URL, wait_until="domcontentloaded")
        target = {"id": 9002, "url": NAUKRI_URL, "title": "DevOps Engineer", "company": "Acme", **(job or {})}
        kwargs = {"ctx": ctx, "platform": "naukri"}
        if not dry:
            kwargs["dry"] = False
        out = cb._external_route(page, target, cb._buttons(page), **kwargs)
        page.close()
        left = len(ctx.pages)
    finally:
        ctx.close()
    return out, seen, left


# ---------------------------------------------------------------- Item 1: owned company careers sites -> career lane

def test_naukri_owned_company_site_runs_career_lane(candidate, monkeypatch):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for a company site"))
    link = "https://careers.veeam.com/vacancies/engineering/1234/site-reliability-engineer"
    jid = add_job(
        "https://www.naukri.com/job-listings-sre-veeam-9003",
        source="naukri",
        title="Site Reliability Engineer",
        company="Veeam Software",
    )
    seen = []

    def execute(job, method, dry):
        seen.append((job["url"], method, dry))
        if method == "naukri":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == [("https://www.naukri.com/job-listings-sre-veeam-9003", "naukri", False), (link, "career", False)]
    assert state == "applied"
    assert result["fallback_from"] == "naukri"
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    assert row["apply_url"] == link
    assert row["resolve_note"] == "company careers page advertised by the posting"
    assert selected_apply.route(row) == {"job_id": jid, "application_method": "career", "target_url": link}


@pytest.mark.parametrize("link", [
    "https://careers.othercorp.com/jobs/123",
    "https://in.indeed.com/viewjob?jk=123",
])
def test_unowned_or_board_link_refused_as_route_unverified(candidate, monkeypatch, link):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for unowned/board link"))
    jid = add_job(
        "https://www.naukri.com/job-listings-sre-veeam-9004",
        source="naukri",
        title="Site Reliability Engineer",
        company="Veeam Software",
    )
    seen = []

    def execute(job, method, dry):
        seen.append(method)
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == ["naukri"]
    assert state == "needs_review"
    assert result["reason_code"] == "route_unverified"


def test_stop_keeps_company_site_manual_and_skips_career_lane(candidate, monkeypatch):
    link = "https://careers.veeam.com/vacancies/engineering/1234/site-reliability-engineer"
    jid = add_job(
        "https://www.naukri.com/job-listings-sre-veeam-9005",
        source="naukri",
        title="Site Reliability Engineer",
        company="Veeam Software",
    )
    stopped = False
    monkeypatch.setattr(autopilot, "stopped", lambda: stopped)
    seen = []

    def execute(job, method, dry):
        nonlocal stopped
        seen.append(method)
        stopped = True
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == ["naukri"]
    assert state == "needs_review"
    assert result["reason_code"] == "company_site_manual"


@pytest.mark.parametrize("cap_kind", ["per_run", "per_day", "disabled"])
def test_reached_career_cap_keeps_company_site_manual(candidate, cap_kind):
    link = "https://careers.veeam.com/vacancies/engineering/1234/site-reliability-engineer"
    jid = add_job(
        "https://www.naukri.com/job-listings-sre-veeam-9006",
        source="naukri",
        title="Site Reliability Engineer",
        company="Veeam Software",
    )
    if cap_kind == "per_run":
        candidate["autopilot"]["career_apply_max_per_run"] = 0
    elif cap_kind == "per_day":
        candidate["autopilot"]["career_apply_max_per_day"] = 1
        with core.db() as db:
            db.execute(
                "INSERT INTO applications(platform,url,status,at) VALUES('career',?,'applied',?)",
                ("https://careers.example.com/jobs/previous", core.now_iso()),
            )
    else:
        candidate["autopilot"]["career_apply"] = False
    seen = []

    def execute(job, method, dry):
        seen.append(method)
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == ["naukri"]
    assert state == "needs_review"
    assert result["reason_code"] == "company_site_manual"


def test_naukri_owned_company_site_dry_run_stays_dry_in_career_lane(candidate, monkeypatch):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for a company site"))
    link = "https://career.infosys.com/jobdesc?jobReferenceCode=INFSYS-EXTERNAL-000001"
    jid = add_job(
        "https://www.naukri.com/job-listings-engineer-infosys-9007",
        source="naukri",
        title="Software Engineer",
        company="Infosys",
    )
    seen = []

    def execute(job, method, dry):
        seen.append((job["url"], method, dry))
        if method == "naukri":
            return linkedin_external(link)
        return {"status": "dry_filled", "submission_attempted": False, "submission_confirmed": False}

    state, result = run_one(candidate, jid, execute, dry=True)
    assert seen == [("https://www.naukri.com/job-listings-engineer-infosys-9007", "naukri", True), (link, "career", True)]
    assert state == "previewed"
    assert result["dry_run"] is True
    assert result["fallback_from"] == "naukri"
    with core.db() as db:
        assert db.execute("SELECT count(*) FROM applications").fetchone()[0] == 0


@pytest.mark.parametrize("company,link", [
    ("Acme", "https://acme.othercorp.example/jobs/123"),
    ("Acme", "https://acme.othercorp.com/jobs/123"),
    ("Acme", "https://acme.othercorp.co.in/jobs/123"),
    ("Acme", "https://careers.acme-othercorp.com/jobs/123"),
    ("Acme", "https://othercorp-acme.com/jobs/123"),
    ("Acme", "https://acme.github.io/jobs/123"),
    ("Software Corp", "https://software.com/jobs/123"),
])
def test_subdomain_or_hyphen_part_of_other_domain_is_refused(candidate, monkeypatch, company, link):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for unowned domain"))
    jid = add_job(
        f"https://www.naukri.com/job-listings-sre-{len(link)}-9010",
        source="naukri",
        title="Site Reliability Engineer",
        company=company,
    )
    seen = []

    def execute(job, method, dry):
        seen.append(method)
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == ["naukri"]
    assert state == "needs_review"
    assert result["reason_code"] == "route_unverified"


@pytest.mark.parametrize("company,link", [
    ("Acme", "https://acme.com/jobs/123"),
    ("Acme", "https://careers.acme.co.in/jobs/123"),
    ("Acme", "https://jobs.acme.co.uk/jobs/123"),
    ("Acme", "https://careers.acme.com.au/jobs/123"),
    ("Acme", "https://careers.acmecorp.com/jobs/123"),
])
def test_registrable_company_domain_including_two_part_suffix_accepted(candidate, monkeypatch, company, link):
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: pytest.fail("no lookup for owned company site"))
    jid = add_job(
        f"https://www.naukri.com/job-listings-sre-{link.rsplit('/', 1)[-1]}-{abs(hash(link)) % 10000}",
        source="naukri",
        title="Site Reliability Engineer",
        company=company,
    )
    seen = []

    def execute(job, method, dry):
        seen.append((job["url"], method, dry))
        if method == "naukri":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    state, result = run_one(candidate, jid, execute, dry=False)
    assert seen == [(seen[0][0], "naukri", False), (link, "career", False)]
    assert state == "applied"
    assert result["fallback_from"] == "naukri"


# ---------------------------------------------------------------- Item 2: Naukri "Apply on company site" popup URL

def test_naukri_company_site_button_reads_popup_url_and_closes_tab(browser, F, tmp_path):
    html = (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        f"<button onclick=\"window.open('{EMPLOYER_URL}')\">Apply on company site</button>"
    )
    pages = {"https://careers.acme.com/jobs/": EMPLOYER_PAGE, "https://careers.acme.com/touched": ""}
    res, seen, left = _naukri_apply(browser, F, tmp_path, html, pages=pages, dry=False)
    assert res["status"] == "no_form"
    assert res["reason_code"] == "external_route"
    assert res["external_url"] == EMPLOYER_URL
    assert res["external_evidence"] == "explicit_apply_link"
    assert res["submission_attempted"] is False
    assert res["submission_confirmed"] is False
    assert not [u for u in seen if u.endswith("/touched")]
    assert left == 0


def test_naukri_popup_with_post_does_not_allow_second_application(browser, F, tmp_path):
    html = (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        f"<button onclick=\"fetch('/applied', {{method:'POST'}}); window.open('{EMPLOYER_URL}')\">"
        "Apply on company site</button>"
    )
    res, seen, left = _naukri_apply(browser, F, tmp_path, html, pages={
        EMPLOYER_URL: EMPLOYER_PAGE, "https://www.naukri.com/applied": "ok"}, dry=False)
    assert "https://www.naukri.com/applied" in seen
    assert res["submission_attempted"] is True
    assert not res.get("external_url")
    assert left == 0


def test_naukri_preview_never_clicks_unverified_external_button(browser, F, tmp_path):
    html = (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        f"<button onclick=\"fetch('https://www.naukri.com/naukri-submit'); window.open('{EMPLOYER_URL}')\">"
        "Apply on company site</button>"
    )
    pages = {"https://careers.acme.com/jobs/": EMPLOYER_PAGE, "https://www.naukri.com/naukri-submit": "ok"}
    res, seen, left = _naukri_apply(browser, F, tmp_path, html, pages=pages, dry=True)
    assert res["status"] == "no_form"
    assert not res.get("external_url")
    assert res["submission_attempted"] is False
    assert res["submission_confirmed"] is False
    assert not seen
    assert left == 0


@pytest.mark.parametrize("control", [
    f"<a href='{EMPLOYER_URL}'>Apply on company site</a>",
    f"<button data-apply-url='{EMPLOYER_URL}' onclick=\"fetch('https://www.naukri.com/naukri-submit')\">Apply on company site</button>",
    f"<button data-url='{EMPLOYER_URL}' onclick=\"fetch('https://www.naukri.com/naukri-submit')\">Apply on company site</button>",
])
def test_naukri_preview_reads_passive_href_or_data_attr_without_clicking(browser, F, tmp_path, control):
    html = f"<h1>DevOps Engineer</h1><p>Acme</p>{control}"
    res, seen, left = _naukri_apply(browser, F, tmp_path, html, dry=True)
    assert res["status"] == "no_form"
    assert res["reason_code"] == "external_route"
    assert res["external_url"] == EMPLOYER_URL
    assert res["external_evidence"] == "explicit_apply_link"
    assert res["submission_attempted"] is False
    assert res["submission_confirmed"] is False
    assert not seen
    assert left == 0


@pytest.mark.parametrize("html,pages", [
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button onclick=\"fetch('https://www.naukri.com/applied'); "
        "document.body.insertAdjacentHTML('beforeend', '<p>Successfully applied</p>')\">"
        "Apply on company site</button>",
        {"https://www.naukri.com/applied": "ok"},
    ),
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button onclick=\"fetch('https://www.naukri.com/applied')\">Apply on company site</button>",
        {"https://www.naukri.com/applied": "ok"},
    ),
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button onclick=\"window.open('https://www.naukri.com/applied')\">Apply on company site</button>",
        {"https://www.naukri.com/applied": "<p>You have successfully applied</p>"},
    ),
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        f"<button onclick=\"fetch('https://www.naukri.com/applied'); "
        "document.body.insertAdjacentHTML('beforeend', '<p>Successfully applied</p>'); "
        f"window.open('{EMPLOYER_URL}')\">Apply on company site</button>",
        {"https://www.naukri.com/applied": "ok", "https://careers.acme.com/jobs/": EMPLOYER_PAGE},
    ),
])
def test_naukri_live_external_click_that_could_submit_records_unconfirmed(browser, F, tmp_path, html, pages):
    res, _, left = _naukri_apply(browser, F, tmp_path, html, pages=pages, dry=False)
    assert res["status"] == "unconfirmed"
    assert res["submission_attempted"] is True
    assert res["submission_confirmed"] is False
    assert not res.get("external_url")
    assert left == 0


def test_naukri_external_click_that_opens_another_job_board_sent_nothing(browser, F, tmp_path):
    """Changed on purpose (item 1), it was "unconfirmed": the board only opened a tab, no request of it could carry an application."""
    html = ("<h1>DevOps Engineer</h1><p>Acme</p>"
            "<button onclick=\"window.open('https://in.indeed.com/viewjob?jk=1')\">Apply on company site</button>")
    res, _, left = _naukri_apply(browser, F, tmp_path, html, pages={"https://in.indeed.com/": EMPLOYER_PAGE}, dry=False)
    assert res["status"] == "no_form" and res["submission_attempted"] is False and res["external_detail"] == "destination_refused", res
    assert "Nothing was sent" in res["reason"] and not res.get("external_url") and left == 0


def test_naukri_unsafe_data_url_or_form_submit_external_control_never_clicked(browser, F, tmp_path):
    for html in (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button data-url='https://in.indeed.com/viewjob?jk=1' "
        f"onclick=\"fetch('https://www.naukri.com/naukri-submit'); window.open('{EMPLOYER_URL}')\">"
        "Apply on company site</button>",
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<form action='https://www.naukri.com/naukri-submit' method='post'>"
        "<button type='submit'>Apply on company site</button></form>",
    ):
        res, seen, left = _naukri_apply(
            browser, F, tmp_path, html,
            pages={"https://careers.acme.com/jobs/": EMPLOYER_PAGE, "https://www.naukri.com/naukri-submit": "ok"},
            dry=False,
        )
        assert res["status"] == "no_form"
        assert res["submission_attempted"] is False
        assert not res.get("external_url")
        assert not seen
        assert left == 0


@pytest.mark.parametrize("html,pages", [
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button onclick=\"window.open('https://careers.acme.com/jobs/1')\">Apply on company site</button>"
        "<button onclick=\"window.open('https://careers.acme.com/jobs/2')\">Apply on company site</button>",
        {"https://careers.acme.com/": EMPLOYER_PAGE},
    ),
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<a href=\"https://careers.acme.com/jobs/1\">Apply on company site</a>"
        "<button onclick=\"window.open('https://careers.acme.com/jobs/2')\">Apply on company site</button>",
        {"https://careers.acme.com/": EMPLOYER_PAGE},
    ),
    (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button onclick=\"window.open('https://in.indeed.com/viewjob?jk=1')\">Apply on company site</button>",
        {"https://in.indeed.com/": EMPLOYER_PAGE},
    ),
])
def test_naukri_ambiguous_or_job_board_destination_yields_empty(browser, F, tmp_path, html, pages):
    out, _, left_direct = _naukri_external_route(browser, html, pages=pages)
    assert out == "" and left_direct == 0
    res, _, left_apply = _naukri_apply(browser, F, tmp_path, html, pages=pages)
    assert not res.get("external_url") and res["submission_attempted"] is False and left_apply == 0


def test_naukri_title_mismatch_yields_empty_without_clicking(browser, F, tmp_path):
    html = (
        "<h1>Marketing Manager</h1><p>Acme</p>"
        f"<button onclick=\"window.open('{EMPLOYER_URL}')\">Apply on company site</button>"
    )
    out, seen_direct, left_direct = _naukri_external_route(browser, html, pages={"https://careers.acme.com/": EMPLOYER_PAGE})
    assert out == "" and not seen_direct and left_direct == 0
    res, seen_apply, left_apply = _naukri_apply(browser, F, tmp_path, html, pages={"https://careers.acme.com/": EMPLOYER_PAGE})
    assert not res.get("external_url") and not seen_apply and left_apply == 0


def test_naukri_both_apply_and_company_site_keeps_one_click_apply_path(browser, F, tmp_path):
    html = (
        "<h1>DevOps Engineer</h1><p>Acme</p>"
        "<button id=apply-button class=apply-button>Apply</button>"
        f"<button onclick=\"window.open('{EMPLOYER_URL}')\">Apply on company site</button>"
    )
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=html) if r.request.url == NAUKRI_URL else r.abort())
    try:
        page = ctx.new_page()
        page.goto(NAUKRI_URL, wait_until="domcontentloaded")
        cands = cb._apply_candidates(page, platform="naukri")
        assert [b["text"] for b in cands] == ["Apply"]
    finally:
        ctx.close()

    res, seen, left = _naukri_apply(browser, F, tmp_path, html, pages={"https://careers.acme.com/": EMPLOYER_PAGE}, dry=True)
    assert res["status"] == "preview_ready"
    assert not res.get("external_url")
    assert not seen
    assert left == 0
