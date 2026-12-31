"""Shared world of the test_reach_*, test_maybe_sent_* and test_address_box_* tests: invented employers whose pages are
served inside the browser context. Nothing leaves the machine; every request is written down, so a test compares what the
bot says with what was really sent."""
import pytest

import career_apply as ca
import career_apply_browser as cb
from conftest import launch_chromium
from test_career_apply import F, isolated_form_environment  # noqa: F401 - pytest fixtures

JOB = "https://careers.acme.com/jobs/4711/devops-engineer"
FORM = """<form id=f onsubmit="event.preventDefault();fetch('/send',{method:'POST',body:new URLSearchParams(new FormData(this)).toString()})
 .then(()=>{document.body.innerHTML='<h2>Your application has been submitted.</h2>'})">
 <label for=nm>Full name *</label><input id=nm name=name required>
 <label for=em>Email *</label><input id=em type=email name=email required>
 <label for=cv>Resume *</label><input id=cv type=file name=resume required>
 <button type=submit>Submit application</button></form>"""


def html(body, title="DevOps Engineer - Acme", head=""):
    return f"<!doctype html><html><head><meta charset=utf-8><title>{title}</title>{head}</head><body>{body}</body></html>"


def posting(body, h1="DevOps Engineer", **kw):
    return html(f"<h1>{h1}</h1><p>Acme, Pune, India. You run our build servers.</p>{body}", **kw)


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def world(browser, tmp_path, monkeypatch, F):  # noqa: F811
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "")
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 2500)

    def run(pages, url=JOB, job=None, dry=False, platform="career", facts=None, shots=None, **kw):
        log, stages = [], []
        ctx = browser.new_context()
        ctx.set_default_timeout(6000)

        def serve(route):
            r = route.request
            log.append((r.method, r.url, r.post_data or ""))
            spec = pages.get(r.url) or pages.get(r.url.split("?")[0].split("#")[0])
            if callable(spec):
                spec = spec(r)
            if spec is None:
                return route.fulfill(status=404, content_type="text/plain", body="none")
            status, body = spec if isinstance(spec, tuple) else (200, spec)
            return route.fulfill(status=status, content_type="application/json" if body[:1] in "{[" else "text/html", body=body)

        ctx.route("**/*", serve)
        task = {"id": 71, "url": url, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India", **(job or {})}
        task["_emit_stage"] = stages.append
        try:
            res = ca.apply_one(ctx, task, facts or F, dry, platform=platform, shot_dir=shots or tmp_path / "shots", step_pause_ms=20, **kw)
        finally:
            ctx.close()
        print(f"RESULT {res['status']} {res.get('reason_code')} tried={res['submission_attempted']} {res.get('reason')}")
        res.update(log=log, stages=stages, sends=[x for x in log if x[0] == "POST" and "asha%40example.com" in x[2]])
        return res
    return run
