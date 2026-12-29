"""Regression: an EPAM vacancy that 308s to the job list must stop before any Apply click. Fully offline."""
from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from conftest import launch_chromium

import selected_apply
import review_inbox
import career_apply_browser as cb
import core
import layout_fallback

ORIGIN = "https://careers.epam.com"
JOB_URL = ORIGIN + "/en/vacancy/site-reliability-engineer-abc_en"
LISTING_URL = ORIGIN + "/en/jobs"

LISTING_HTML = """<!doctype html><title>Jobs | EPAM</title><link rel="icon" href="data:,">
<header><a href="/en/sign-in">Sign in</a></header>
<h1>Open positions</h1>
<article><h2><a href="/en/vacancy/other-abc">Site Reliability Engineer</a></h2>
  <a href="/en/vacancy/other-abc">Apply</a></article>
<article><h2><a href="/en/vacancy/other-xyz">Site Reliability Engineer</a></h2></article>"""


@pytest.fixture
def browser():
    yield from launch_chromium()


@pytest.fixture
def epam(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "isolated.db")
    # The fallback finder runs outside the browser's interception, and a redirect must never get that far.
    monkeypatch.setattr(layout_fallback, "propose_apply_control",
                        lambda *_: pytest.fail("searched for a fallback Apply control"))
    requests = []
    page = browser.new_page()
    # CDP Fetch instead of context.route: Playwright routes do not see the request that follows a redirect.
    cdp = page.context.new_cdp_session(page)

    def serve(event):
        request = event["request"]
        if event["resourceType"] == "Document":
            requests.append((request["method"], request["url"]))
        reply = {"requestId": event["requestId"]}
        if request["url"] == JOB_URL:
            reply.update(responseCode=308, responseHeaders=[{"name": "Location", "value": "/en/jobs"}])
        else:
            html = LISTING_HTML if request["url"] == LISTING_URL else "<h1>Unexpected page</h1>"
            reply.update(responseCode=200,
                         responseHeaders=[{"name": "Content-Type", "value": "text/html; charset=utf-8"}],
                         body=base64.b64encode(html.encode()).decode())
        cdp.send("Fetch.fulfillRequest", reply)

    cdp.on("Fetch.requestPaused", serve)
    cdp.send("Fetch.enable")
    yield page, requests
    page.close()


def test_redirect_to_job_list_stops_before_apply(epam):
    page, requests = epam
    page.goto(JOB_URL)
    assert page.url == LISTING_URL
    job = {"id": 1, "url": JOB_URL, "title": "Site Reliability Engineer", "company": "EPAM"}
    result = {"application_method": "career", "ats": "", "status": "", "dry_run": False,
              "submission_attempted": False, "filled": 0}

    _, scope, _ = cb._reach_form(page.context, page, job, result)

    assert requests == [("GET", JOB_URL), ("GET", LISTING_URL)], result  # no Apply or sign-in navigation
    assert len(page.context.pages) == 1
    assert scope is None
    assert (result["status"], result.get("reason_code"), result["submission_attempted"]) == (
        "no_form", "posting_redirected", False), result
    for ats in ("", "workday"):
        reason = selected_apply.review_reason(dict(result, ats=ats), "career", JOB_URL)
        assert reason["reason_code"] == "posting_redirected"
        assert "jobs list" in review_inbox._plain_reason("needs_review", reason, [], "")
        assert core.application_display("needs_review", reason, url=JOB_URL) == {
            "state": "failed", "label": "Job link changed", "action": "view_reason", "url": ""}


@pytest.mark.parametrize("url", [JOB_URL, LISTING_URL + "?jobId=123", LISTING_URL + "/123",
                                  LISTING_URL + "#vacancy", ORIGIN + "/en/application"])
def test_preserve_specific_job_routes(url):
    assert not cb._redirected_to_job_index(JOB_URL, SimpleNamespace(url=url))


DETAIL = "https://careers.example.org/global/en/job/EXTERNAL123/Engineer"
APPLY = "https://careers.example.org/global/en/hvhapply?jobSeqNo=EXTERNAL123"
LINK = {"tag": "a", "phenom_entry": True, "href": APPLY}


def test_phenom_link_is_job_bound_even_after_redirect():
    assert cb._phenom_apply_url(DETAIL, [LINK, LINK]) == APPLY
    assert cb._phenom_form_destination(APPLY, APPLY.replace("hvhapply", "apply"))
    for other in (APPLY.replace("EXTERNAL123", "EXTERNAL456"), APPLY.replace("careers.", "other."),
                  APPLY.replace("https:", "http:"), APPLY.split("?")[0], APPLY + "&jobSeqNo=EXTERNAL456",
                  APPLY.replace("hvhapply", "jointalentcommunity"), DETAIL):
        assert not cb._phenom_apply_url(DETAIL, [dict(LINK, href=other)])
        assert not cb._phenom_form_destination(APPLY, other)


@pytest.mark.parametrize("change", [{"tag": "button"}, {"phenom_entry": False}, {"form": True},
                                     {"cookie": True}, {"disabled": True}, {"data_urls": ["https://other.invalid"]},
                                     {"href": APPLY + "&next=elsewhere"}, {"href": APPLY + "#other"}])
def test_unverified_controls_never_use_direct_form_get(change):
    assert not cb._phenom_apply_url(DETAIL, [LINK, dict(LINK, **change)])
