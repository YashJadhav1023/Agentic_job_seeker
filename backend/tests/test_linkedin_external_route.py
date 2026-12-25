"""LinkedIn jobs whose Apply goes to the employer: hand the employer URL to the career runner.

The URL may come from LinkedIn's own apply data embedded in the job page, or from the tab the plain Apply button
opens (read, then closed; nothing is typed or clicked there). LinkedIn redirects, job boards and ambiguous data are
never handed off (Review Focus 1). No network: every non-loopback request is fulfilled locally or aborted."""
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb

ROOT = Path(__file__).resolve().parent.parent

PROFILE = {"applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210"}}
EMPLOYER_PAGE = "<h1>DevOps Engineer</h1><form><input name=email oninput=\"fetch('/touched')\" onclick=\"fetch('/touched')\"></form>"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    _orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))


@pytest.fixture
def F(tmp_path):
    return ca.facts(PROFILE)


@pytest.fixture
def site(tmp_path, monkeypatch):
    _orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    served = tmp_path / "www"
    served.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def run(browser, F, tmp_path, site, html, pages=None, dry=True):
    """-> (result, external requests seen, pages left open). `pages` maps an external URL prefix to the HTML it serves."""
    (tmp_path / "www" / "job.html").write_text(html, encoding="utf-8")
    pages = pages or {}
    seen = []
    ctx = browser.new_context()

    def route(r):
        url = r.request.url
        if url.startswith("http://127.0.0.1:"):
            return r.continue_()
        seen.append(url)
        for prefix, body in pages.items():
            if url.startswith(prefix):
                return r.fulfill(status=200, content_type="text/html", body=body)
        return r.abort()
    ctx.route("**/*", route)
    try:
        res = ca.apply_one(ctx, {"id": 5, "url": site + "/job.html", "title": "DevOps Engineer", "company": "Acme"}, F, dry,
                           platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        left = len(ctx.pages)
    finally:
        ctx.close()
    return res, seen, left


def handed_off(res, url):
    return (res["status"] == "no_form" and res["reason_code"] == "external_route" and res["external_url"] == url
            and res["external_evidence"] == "explicit_apply_link" and res["submission_attempted"] is False
            and res["submission_confirmed"] is False)


def test_linkedin_embedded_apply_url_hands_off(browser, site, F, tmp_path):
    html = r"""<h1>DevOps Engineer</h1><p>Acme</p>
    <button class=jobs-apply-button onclick="localStorage.clicked=1">Apply</button>
    <code style="display:none" id="bpr-guid-1">{"data":{"applyMethod":{"companyApplyUrl":"https:\/\/careers.acme.com\/jobs\/123?src=li",
      "$type":"com.linkedin.voyager.jobs.OffsiteApply"}}}</code>"""
    res, seen, _ = run(browser, F, tmp_path, site, html)
    assert handed_off(res, "https://careers.acme.com/jobs/123?src=li"), res
    assert not seen  # the employer page was not even opened


def test_linkedin_popup_url_hands_off_without_interaction(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><p>Acme</p>
    <button class=jobs-apply-button onclick="window.open('https://careers.acme.com/jobs/123')">Apply</button>"""
    res, seen, left = run(browser, F, tmp_path, site, html, pages={"https://careers.acme.com/jobs/": EMPLOYER_PAGE,
                                                                   "https://careers.acme.com/touched": ""}, dry=False)
    assert handed_off(res, "https://careers.acme.com/jobs/123"), res
    assert not [u for u in seen if u.endswith("/touched")]  # nothing typed or clicked in the employer tab
    assert left == 0  # the employer tab was closed (and apply_one closed its own page)


@pytest.mark.parametrize("html,pages", [
    # LinkedIn's own redirect (embedded and popup) and its short-link host
    (r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/www.linkedin.com\/redir\/redirect?url=https%3A%2F%2Fcareers.acme.com%2Fjobs%2F1"}</code>""", {}),
    (r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/lnkd.in\/abc123"}</code>""", {}),
    ("""<h1>DevOps Engineer</h1><p>Acme</p>
     <button class=jobs-apply-button onclick="window.open('https://www.linkedin.com/redir/redirect?url=x')">Apply</button>""",
     {"https://www.linkedin.com/": "<p>Redirecting</p>"}),
    # a job board
    (r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/in.indeed.com\/viewjob?jk=1"}</code>""", {}),
    ("""<h1>DevOps Engineer</h1><p>Acme</p>
     <button class=jobs-apply-button onclick="window.open('https://www.naukri.com/job-listings-1')">Apply</button>""",
     {"https://www.naukri.com/": EMPLOYER_PAGE}),
    # another company's apply data on the same page (similar jobs): ambiguous, so nothing
    (r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/careers.acme.com\/jobs\/1"}</code>
     <code>{"companyApplyUrl":"https:\/\/jobs.othercorp.com\/9"}</code>""", {}),
    # a literal IP
    (r"""<h1>DevOps Engineer</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/203.0.113.5\/jobs\/1"}</code>""", {}),
])
def test_linkedin_redirect_or_board_url_is_not_handed_off(browser, site, F, tmp_path, html, pages):
    res, _, _ = run(browser, F, tmp_path, site, html, pages=pages, dry=False)
    assert res["status"] == "no_form" and res["reason_code"] == "external_route_unresolved", res
    assert not res.get("external_url") and res["submission_attempted"] is False


def test_linkedin_job_title_mismatch_is_not_handed_off(browser, site, F, tmp_path):
    html = r"""<h1>Marketing Manager</h1><p>Acme</p><button class=jobs-apply-button>Apply</button>
     <code>{"companyApplyUrl":"https:\/\/careers.acme.com\/jobs\/1"}</code>"""
    res, _, _ = run(browser, F, tmp_path, site, html)
    assert not res.get("external_url"), res


def test_linkedin_preview_never_clicks_apply(browser, site, F, tmp_path, monkeypatch):
    calls = []
    original = cb._popup_apply_url
    def observe(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(cb, "_popup_apply_url", observe)
    html = """<h1>DevOps Engineer</h1><p>Acme</p>
    <button class=jobs-apply-button onclick="window.open('https://careers.acme.com/jobs/123')">Apply</button>"""
    res, seen, _ = run(browser, F, tmp_path, site, html, pages={"https://careers.acme.com/": EMPLOYER_PAGE})
    assert not calls and not seen, (calls, seen, res)
    assert res.get("external_detail") == "preview_no_click", res
    assert "live run" in str(res).lower(), res
