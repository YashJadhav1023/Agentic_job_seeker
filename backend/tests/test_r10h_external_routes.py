from datetime import datetime, timedelta, timezone

import pytest

import ats_preflight
import career_apply as ca
import career_apply_browser as cb
import career_resolve
import core
import notify
import selected_apply
from conftest import launch_chromium
from test_career_resolve import R, board_job
from test_linkedin_external_route import run as li_run, site as li_site  # noqa: F401 - pytest fixture
from test_r7_routes import linkedin_external, run_one
from test_r9_redirect import PROFILE, _form, _redirect_html, _run
from test_selected_apply import add_job, candidate  # noqa: F401 - pytest fixture


COMPANY = "https://careers.acme.com/job/123"
GH = "https://job-boards.greenhouse.io/acme/jobs/123"


@pytest.fixture
def isolated_career(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 600)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(isolated_career, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%synthetic\n")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Worked at Beta Corp on Kubernetes")


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.mark.parametrize("link", [
    "https://careers.acme.com/",
    "https://www.acme.com/careers",
    "https://jobs.acme.com/jobs/",
    "https://www.acme.com/en/careers/search-jobs",
])
def test_company_careers_index_stays_manual(candidate, link):
    jid = add_job(company="Acme", title="DevOps Engineer")
    seen = []

    def execute(job, method, dry):
        seen.append((method, job["url"]))
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert [method for method, _ in seen] == ["linkedin"]
    assert state == "needs_review"
    assert result["reason_code"] == "company_site_manual"
    assert "careers index" in result["fallback_reason"]
    with core.db() as db:
        assert not db.execute("SELECT apply_url FROM jobs WHERE id=?", (jid,)).fetchone()[0]


@pytest.mark.parametrize("link", [
    "https://careers.acme.com/jobs/123",
    "https://career.acme.com/jobdesc?jobReferenceCode=ACME-EXT-1",
    "https://careers.acme.com/job/-/-/22681/99747270032",
])
def test_company_posting_url_still_routed(candidate, link):
    jid = add_job(company="Acme", title="DevOps Engineer")
    seen = []

    def execute(job, method, dry):
        seen.append((method, job["url"]))
        if method == "linkedin":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    run_one(candidate, jid, execute, dry=False)
    assert ("career", link) in seen


def _company_page(body=None, heading="DevOps Engineer"):
    inner = body if body is not None else f'<a href="{GH}">Apply now</a><a href="{GH}#app">Apply</a>'
    return f"<!doctype html><html><body><h1>{heading}</h1><p>Acme Corp</p>{inner}</body></html>"


@pytest.mark.parametrize("dry", [True, False])
def test_company_page_apply_link_to_own_ats_is_followed(browser, F, tmp_path, dry):
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=dry,
    )
    assert res["ats"] == "greenhouse", res
    assert res["verified_url"] == GH, res
    assert res["apply_link_detail"] == "followed", res
    if dry:
        assert res["status"] == "dry_filled", res
        assert events == ["ats_opened"]
        assert res["submission_attempted"] is False
    else:
        assert res["status"] == "applied", res
        assert events == ["ats_opened", "form_submit", "submitted"]


def test_apply_link_drops_trailing_apply_segment(browser, F, tmp_path):
    lever_job = "https://jobs.lever.co/acme/11111111-1111-1111-1111-111111111111"
    lever_apply = f"{lever_job}/apply"
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(f'<a href="{lever_apply}">Apply now</a>'),
            lever_job: f'<h1>DevOps Engineer</h1><p>Acme Corp</p><img src="/__event/ats_opened"><a href="{lever_apply}">Apply for this job</a>',
            lever_apply: _form(),
        },
        dry=True,
    )
    assert res["status"] == "dry_filled", res
    assert res["verified_url"] == lever_job, res
    assert events == ["ats_opened"]


@pytest.mark.parametrize("dry", [True, False])
def test_apply_link_to_another_company_board_is_refused(browser, F, tmp_path, dry):
    other = "https://job-boards.greenhouse.io/othercorp/jobs/123"
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(f'<a href="{other}">Apply now</a>'),
            other: _form(company="Other Corp", outside_header='<img src="/__event/ats_opened">'),
        },
        dry=dry,
    )
    assert res["status"] == "no_form", res
    assert res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert "form_submit" not in events


@pytest.mark.parametrize("html,expected_detail,expected_in_reason", [
    (_company_page(f'<a href="{GH}">Apply now</a><a href="https://jobs.lever.co/acme/11111111-1111-1111-1111-111111111111">Apply</a>'), "ambiguous", ""),
    (_company_page(f'<a role="button" onclick="fetch(\'/__event/clicked\');location.href=\'{GH}\'">Apply</a>'), "undeclared_control", ""),
    (_company_page('<a href="https://acme.icims.com/jobs/1/job">Apply now</a>'), "not_ats", "https://acme.icims.com/jobs/1/job"),
    (_company_page(heading="Marketing Manager"), "", ""),
])
def test_apply_link_not_followed(browser, F, tmp_path, html, expected_detail, expected_in_reason):
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: html,
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=True,
    )
    assert "ats_opened" not in events
    assert "clicked" not in events
    assert not res.get("verified_url"), res
    if expected_detail:
        assert res.get("apply_link_detail") == expected_detail, res
    if expected_in_reason:
        assert expected_in_reason in res.get("reason", ""), res


def test_apply_link_hop_respects_stop(browser, F, tmp_path, monkeypatch):
    orig = cb._apply_link

    def stop_then_link(*a, **kw):
        (tmp_path / "data" / "STOP").write_text("stop", encoding="utf-8")
        return orig(*a, **kw)

    monkeypatch.setattr(cb, "_apply_link", stop_then_link)
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=True,
    )
    assert res["status"] == "stopped", res
    assert "ats_opened" not in events


def test_apply_link_hop_keeps_duplicate_and_active_guards(browser, F, tmp_path):
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('career',?,'applied',?)",
                   (GH, core.now_iso()))
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=False,
    )
    assert res["status"] == "already_applied", res
    assert "form_submit" not in events and "submitted" not in events

    with core.db() as db:
        db.execute("DELETE FROM applications")
        now = core.now_iso()
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at) VALUES('b1',999,'r1','career',?,0,'running','scored',?,?)",
            (GH, now, now),
        )
    res2, events2 = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=False,
    )
    assert res2["status"] == "cancelled" and res2["reason_code"] == "active_task", res2
    assert "form_submit" not in events2 and "submitted" not in events2


@pytest.mark.parametrize("prior", ["closed", "no_form"])
def test_live_move_respects_closed_but_not_missing_form_delay(browser, F, tmp_path, prior):
    until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    core.kv_set(selected_apply._retry_key("career", GH, False), {"status": prior, "until": until})

    res_hop, events_hop = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=False,
    )
    assert res_hop["status"] == ("cancelled" if prior == "closed" else "applied"), res_hop
    assert ("form_submit" in events_hop) is (prior == "no_form")
    assert res_hop["submission_attempted"] is (prior == "no_form")

    res_redir, events_redir = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _redirect_html(GH),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=False,
    )
    assert res_redir["status"] == ("cancelled" if prior == "closed" else "applied"), res_redir
    assert ("form_submit" in events_redir) is (prior == "no_form")
    assert res_redir["submission_attempted"] is (prior == "no_form")

    res_dry, events_dry = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(),
            GH: _form(outside_header='<img src="/__event/ats_opened">'),
        },
        dry=True,
    )
    assert res_dry["status"] == "dry_filled", res_dry
    assert events_dry == ["ats_opened"]


def test_apply_link_hop_leaves_both_ats_clicks(browser, F, tmp_path):
    wd_job = "https://acme.wd5.myworkdayjobs.com/Acme_Careers/job/Pune/DevOps-Engineer_R123"
    wd_apply = f"{wd_job}/apply"
    wd_manual = f"{wd_job}/applyManually"
    res, events = _run(
        browser, F, tmp_path, COMPANY,
        {
            COMPANY: _company_page(f'<a href="{wd_job}">Apply now</a>'),
            wd_job: f'<h1>DevOps Engineer</h1><p>Acme Corp</p><img src="/__event/ats_opened"><a href="{wd_apply}">Apply</a>',
            wd_apply: f'<h1>DevOps Engineer</h1><p>Acme Corp</p><a href="{wd_manual}">Apply Manually</a>',
            wd_manual: _form(),
        },
        dry=True,
    )
    assert res["status"] == "dry_filled", res
    assert events == ["ats_opened"]


@pytest.mark.parametrize("url,job,resp,expected_why,expected_ret", [
    (
        "https://acme.wd5.myworkdayjobs.com/Acme_Careers/job/Pune/DevOps-Engineer_R123",
        board_job(company="Acme", location="Pune"),
        R({}, 429),
        "http_429",
        "",
    ),
    (
        "https://boards.greenhouse.io/acme/jobs/123",
        board_job(company="Acme", location="Pune"),
        R({"id": 123, "title": "Marketing Manager", "location": {"name": "Pune"}}),
        "title_mismatch",
        "",
    ),
    (
        "https://boards.greenhouse.io/acme/jobs/123",
        board_job(company="Acme", location="Pune"),
        R({"id": 123, "title": "DevOps Engineer", "location": {"name": "Austin"}}),
        "location_mismatch",
        "",
    ),
    (
        "https://acme.icims.com/jobs/123/devops-engineer/job",
        board_job(company="Acme", location="Pune"),
        None,
        "no_endpoint",
        "",
    ),
    (
        "https://wk.wd5.myworkdayjobs.com/WK_Careers/job/Pune/DevOps-Engineer_R123",
        board_job(company="Wolters Kluwer", location="Pune"),
        None,
        "tenant_mismatch",
        "",
    ),
    (
        "https://boards.greenhouse.io/acme/jobs/123",
        board_job(company="Acme", location="Pune"),
        R({"id": 123, "title": "DevOps Engineer", "location": {"name": "Pune"}}),
        "ok",
        "https://boards.greenhouse.io/acme/jobs/123",
    ),
])
def test_verify_detail_codes(url, job, resp, expected_why, expected_ret):
    def fake(*a, **kw):
        assert resp is not None, "no HTTP lookup expected"
        return resp

    d = {}
    got = career_resolve.verify_explicit_route(job, url, http=fake, detail=d)
    plain = career_resolve.verify_explicit_route(job, url, http=fake)
    assert got == plain == expected_ret
    assert d["why"] == expected_why


def test_run_records_verify_detail(candidate, monkeypatch):
    wd = "https://acme.wd5.myworkdayjobs.com/Acme_Careers/job/Pune/DevOps-Engineer_R123"
    monkeypatch.setattr(career_resolve.requests, "get", lambda *a, **kw: R({}, 429))
    jid = add_job(company="Acme", title="DevOps Engineer")
    state, result = run_one(candidate, jid, lambda job, method, dry: linkedin_external(wd), dry=False)
    assert state == "needs_review"
    assert result["reason_code"] == "route_unverified"
    assert result["verify_detail"] == "http_429"


@pytest.mark.parametrize("html,key,expected", [
    (
        r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
        <code>{"companyApplyUrl":"https:\/\/careers.acme.com\/jobs\/123"}</code>""",
        "external_source",
        "embedded",
    ),
    (
        """<h1>DevOps Engineer</h1><p>Acme</p>
        <button class=jobs-apply-button onclick="window.open('https://careers.acme.com/jobs/123')">Apply</button>""",
        "external_source",
        "popup",
    ),
    (
        """<h1>DevOps Engineer</h1><p>Acme</p>
        <a class=jobs-apply-button href="https://careers.acme.com/jobs/123">Apply</a>""",
        "external_source",
        "href",
    ),
    (
        r"""<h1>Platform Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
        <code>{"companyApplyUrl":"https:\/\/careers.acme.com\/jobs\/123"}</code>""",
        "external_detail",
        "title_mismatch",
    ),
])
def test_linkedin_route_records_source(browser, li_site, F, tmp_path, html, key, expected):
    pages = {"https://careers.acme.com/": "<h1>DevOps Engineer</h1>"}
    res, _, _ = li_run(browser, F, tmp_path, li_site, html, pages=pages, dry=expected != "popup")
    assert res.get(key) == expected, res


@pytest.mark.parametrize("host", ["boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"])
def test_greenhouse_eu_endpoint(host):
    target = f"https://{host}/acme/jobs/123"
    api = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/123"
    assert ats_preflight.endpoint(target) == api
    job = board_job(company="Acme", location="Pune")

    def get(url, **kwargs):
        assert url == api
        return R({"id": 123, "title": job["title"], "location": {"name": "Pune"}})

    assert career_resolve.verify_explicit_route(job, target, http=get) == target
    assert career_resolve.verify_explicit_route(job, target, http=lambda *a, **k: R({}, 404)) == ""
