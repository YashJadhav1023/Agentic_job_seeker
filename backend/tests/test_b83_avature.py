"""Avature listing, application-method chooser and login fixtures. Network stays intercepted."""
import json

import pytest
from conftest import launch_chromium

import ats
import career_apply_browser as cb
import copilot
import review_inbox
from ats import portals

ROOT = "https://acme.avature.net"
POST = ROOT + "/jobs/JobDetail/Infrastructure-Specialist/13333"
BASE = ROOT + "/en_US/jobs/"
METHODS = BASE + "ApplicationMethods?jobId=13333"
FORM = BASE + "ApplicationForm?jobId=13333"
LOGIN = BASE + "Login?jobId=13333"
HEADER = "<h1>Infrastructure Specialist</h1>"
CHOOSER = HEADER + """
<p>First time here?</p>
<a class="uploadResumeTriggerFile" id="methodButton--file">With resume</a>
<form id="manualRegisterMethodsForm">
<input id="resumeFile" type="file" hidden onchange="window.fileEvents++;location.href='ApplicationForm?jobId=13333'">
</form>
<form id="submitForm" onsubmit="window.logins++;return false">
<input name="username"><input type="password"><button>Log in</button>
</form>
"""
DETAIL = HEADER + f"""
<a href="{BASE}ApplicationMethods?jobId=999">Apply</a>
<button>Apply</button>
<a href="{METHODS}">Apply</a>
<a href="/en_US/jobs/ApplicationMethods?jobId=13333">Apply now</a>
"""
FIELDS = HEADER + """<form><label>First name<input id="fn"></label>
<label>Last name<input id="ln"></label><label>Email<input type=email></label>
<button>Submit application</button></form>"""


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser, monkeypatch):
    tab = browser.new_page()
    pages = {POST: DETAIL, METHODS: CHOOSER, FORM: FIELDS}
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body=pages.get(r.request.url, "")))
    monkeypatch.setattr(cb, "_stop_requested", lambda: False)
    yield tab
    tab.close()


def state(dry=False):
    return {"ats": "avature", "status": "login", "submission_attempted": False, "dry_run": dry}


def test_match_locale_duplicate_and_reject_competing_job(page):
    page.goto(POST)
    assert ats.detect(POST) == "avature" and portals.consistent(POST, METHODS)
    assert [b["href"] for b in cb._apply_candidates(page)] == [METHODS]
    page.set_content(DETAIL + f'<a href="{LOGIN}">Apply</a>')
    assert cb._unique_apply(cb._apply_candidates(page)) is None
    assert "Several Apply" in review_inbox._plain_reason(
        "needs_review", {"reason_code": "ambiguous_posting", "status": "no_form"}, [], "")


@pytest.mark.parametrize("target", [
    METHODS.replace("13333", "13334"), METHODS + "&JobID=2", METHODS.replace("jobs/", "internal/"),
    METHODS.replace("acme.", "other."), METHODS.replace("https:", "http:"), BASE + "Login",
])
def test_reject_wrong_job_or_employer(target):
    assert not portals.consistent(POST, target)


def test_webview_identifies_first_time_upload_alongside_login(page):
    page.goto(METHODS)
    js = copilot._build_autofill_js({"email": "test@example.invalid"}, [], posting=POST)
    assert json.loads(page.evaluate(js))["state"] == "upload"
    assert page.input_value("input[name=username]") == ""
    page.locator("#manualRegisterMethodsForm").evaluate("e=>e.remove()")
    assert json.loads(page.evaluate(js))["state"] == "login"


def test_preview_never_sets_file_and_live_only_advances_to_form(page, tmp_path):
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(b"%PDF-1.4\n%%EOF")
    facts = {"resume_path": str(path)}
    job = {"url": POST, "title": "Infrastructure Specialist", "company": "Acme"}
    page.goto(METHODS)
    result = state(True)
    assert not cb._avature_resume_step(page, job, result, facts)
    assert result["status"] == "preview_ready"
    assert page.locator("#resumeFile").evaluate("e=>e.files.length") == 0
    result = state()
    assert cb._avature_resume_step(page, job, result, facts)
    assert page.url == FORM and cb._find_form(page)[0] is not None
    assert not result["submission_attempted"]
    assert not cb._avature_resume_step(page, job, result, facts)


@pytest.mark.parametrize("kind", ["stop", "wrong_job", "no_file", "challenge", "other_origin", "duplicate", "other_id"])
def test_resume_step_fails_closed(page, tmp_path, monkeypatch, kind):
    page.goto(METHODS)
    path = tmp_path / "synthetic.pdf"
    if kind != "no_file":
        path.write_bytes(b"%PDF-1.4\n%%EOF")
    job = {"url": POST if kind != "wrong_job" else POST + "1"}
    if kind == "stop":
        monkeypatch.setattr(cb, "_stop_requested", lambda: True)
    if kind == "challenge":
        page.evaluate("document.title='Security Check'")
    if kind == "other_origin":
        page.evaluate("document.forms[0].action='https://other.avature.net/upload'")
    if kind == "other_id":
        page.evaluate("document.forms[0].action='ApplicationMethods?jobId=333'")
    if kind == "duplicate":
        page.evaluate("document.forms[0].appendChild(document.createElement('input')).type='file'")
    result = state()
    assert not cb._avature_resume_step(page, job, result, {"resume_path": str(path)})
    assert not result["submission_attempted"] and page.url == METHODS
    assert page.locator("#resumeFile").evaluate("e=>e.files.length") == 0


def test_end_to_end_preview_chooses_resume_route_not_related_job(browser, monkeypatch, tmp_path):
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda _: "")
    import core
    import form_layouts
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "remember.db")
    seen = []
    with browser.new_context() as ctx:
        def route(r):
            seen.append((r.request.method, r.request.url))
            r.fulfill(content_type="text/html", body={POST: DETAIL, METHODS: CHOOSER}.get(r.request.url, ""))

        ctx.route("**/*", route)
        job = {"id": 1, "company": "Acme", "title": "Infrastructure Specialist", "url": POST}
        result = cb.apply_one(ctx, job, {}, True, shot_dir=tmp_path)
        assert result["status"] == "preview_ready", result
        assert result["resume_action"] == "would_upload"
        assert not result["submission_attempted"]
        assert [u for m, u in seen if "ApplicationMethods" in u] == [METHODS]
        assert all(m == "GET" for m, u in seen)
        rows = form_layouts.list_layouts(host="acme.avature.net")
        assert any(r["step_kind"] == "entry" and r["last_status"] == "account_opened" for r in rows)
        assert "13333" not in str([r["recipe"] for r in rows])


def test_native_apply_remembers_only_the_control_actually_clicked(page, tmp_path, monkeypatch):
    import core
    import form_layouts
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "native.db")
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda _: "")
    url = "https://careers.example.org/jobs/12345"
    page.goto(url)
    page.set_content(HEADER + """
        <button id="other" onclick="window.wrong=true">Apply</button>
        <button id="apply-button" onclick="document.getElementById('fields').hidden=false">Apply</button>
        <div id="fields" hidden>""" + FIELDS + "</div>")
    result = dict(state(True), ats="", status="")
    job = {"url": url, "title": "Infrastructure Specialist"}
    _, scope, _ = cb._reach_form(page.context, page, job, result, on_stage=lambda _: None)
    assert scope and not page.evaluate("!!window.wrong"), result
    rows = form_layouts.list_layouts(host="careers.example.org")
    assert len(rows) == 1 and rows[0]["recipe"]["selector_hint"] == "id=apply-button"


def test_apply_memory_separates_sites_on_same_host_but_recognizes_another_job():
    import form_layouts
    def key(kind, url):
        return form_layouts.entry_fingerprint(kind, form_layouts.normalize_host(url),
                                             [{"tag": "button", "text": "Apply"}], url=url)
    wd = "https://acme.wd1.myworkdayjobs.com/en-US/External/job/Remote/Engineer_R-13333"
    for kind, url, site in [("avature", POST, "/jobs/"), ("workday", wd, "/External/")]:
        assert key(kind, url) == key(kind, url.replace("13333", "45678"))
        assert key(kind, url) != key(kind, url.replace(site, "/Internal/"))


def test_query_posting_and_slug_share_duplicate_guard_but_not_related_roles(page):
    import selected_apply
    query = ROOT + "/jobs/JobDetail?jobId=13333&source=example"
    assert portals.consistent(query, POST)
    assert portals.consistent(query, METHODS)
    assert not portals.consistent(query, METHODS.replace("13333", "20000"))
    page.goto(query)
    page.set_content(DETAIL)
    assert [b["href"] for b in cb._apply_candidates(page)] == [METHODS]
    keys = selected_apply._posting_urls({}, POST)
    assert keys.intersection(selected_apply._posting_urls({}, query))
    assert not keys.intersection(selected_apply._posting_urls({}, query.replace("13333", "20000")))
    assert not keys.intersection(selected_apply._posting_urls({}, query.replace("acme.", "other.")))
