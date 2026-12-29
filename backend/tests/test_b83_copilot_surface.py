"""The WebView probes real DOM states offline. No employer requests or application clicks."""
import json

import pytest
from conftest import launch_chromium

import copilot

BASE = "https://acme.avature.net/en_US/careers/"
POSTING = BASE + "JobDetail/DevOps-Engineer/198815"
LOGIN = BASE + "Login?jobId=198815"
FORM = BASE + "ApplicationForm?jobId=198815"
FIELDS = {"first_name": "Taylor", "country": "India"}
FILL = copilot._build_autofill_js(FIELDS, [], posting=POSTING)
PROBE = "JSON.stringify(" + copilot._surface_js(POSTING) + ")"
FIRST = '<label>First Name *<input required id="first"></label>'
LINK = '<a href="Login?jobId=198815">Apply now</a>'


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    tab = browser.new_page()
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<html></html>"))
    yield tab
    tab.close()


def load(page, url, body):
    page.goto(url)
    page.set_content('<base href="' + BASE + '">' + body +
                     "<script>window.clicked=false;document.onclick=()=>window.clicked=true</script>")


def test_duplicate_links_login_then_application(page):
    assert FIELDS["first_name"] not in PROBE
    load(page, POSTING, "<h1>DevOps Engineer</h1>" + LINK * 2 + '<footer><input name="first_name"></footer>')
    assert json.loads(page.evaluate(PROBE)) == {"state": "listing", "next": LOGIN}
    assert json.loads(page.evaluate(FILL))["filled"] == 0
    assert not page.evaluate("window.clicked") and page.url == POSTING
    load(page, LOGIN, '<input type=email>' + FIRST)
    assert json.loads(page.evaluate(FILL))["state"] == "login"
    assert not page.input_value("#first")
    load(page, FORM, "<header>Sign In</header><form>" + FIRST +
         '<input type="file"><button>Submit Application</button></form>')
    assert json.loads(page.evaluate(PROBE)) == {"state": "form", "upload": True}
    result = json.loads(page.evaluate(FILL))
    assert result["filled"] == 1 and result["missing"] == 0 and page.input_value("#first") == "Taylor"
    assert not page.evaluate("window.clicked")
    assert json.loads(page.evaluate(FILL))["filled"] == 0


@pytest.mark.parametrize("url, content, expected", [
    ("https://other.avature.net/Apply", FIRST, "foreign"),
    (FORM.replace("https:", "http:"), FIRST, "foreign"),
    (FORM.replace("198815", "198816"), FIRST, "other_job"),
    (POSTING + "9", FIRST, "other_job"),
    (FORM, FIRST + '<input type=password>', "login"),
    (FORM, FIRST + '<input autocomplete=one-time-code>', "verification"),
    (POSTING, "<h1>Security Check</h1><div>Support ID: example</div>", "verification"),
    (POSTING, "<h1>429 Too Many Requests</h1>", "rate_limited"),
    (POSTING, "<h1>Access Denied</h1>", "denied"),
    (FORM, "<h1>Your application has been submitted</h1>", "receipt"),
    (POSTING, '<input name="email"><button>Subscribe</button>', "empty"),
    (FORM, '<iframe style="height:400px"></iframe>', "embedded"),
    (FORM, '<input type="file">', "upload"),
])
def test_blocked_and_non_form_screens(page, url, content, expected):
    load(page, url, content)
    assert json.loads(page.evaluate(PROBE))["state"] == expected
    result = json.loads(page.evaluate(FILL))
    assert result["filled"] == 0 and result["state"] == expected
    assert not page.evaluate("window.clicked")
    assert not page.evaluate("Array.from(document.querySelectorAll('input')).some(el=>el.value)")


@pytest.mark.parametrize("links", [
    LINK.replace("198815", "198816"),
    LINK + LINK.replace("Login", "ApplicationMethods"),
    LINK.replace("Login", "https://other.avature.net/Login"),
    LINK.replace("Login", "Submit"),
    LINK.replace("198815", "198815&redirect=elsewhere"),
    '<button>Apply now</button>',
])
def test_never_suggest_ambiguous_or_untrusted_link(page, links):
    load(page, POSTING, links)
    assert json.loads(page.evaluate(PROBE)) == {"state": "listing"}
    assert not page.evaluate("window.clicked")


def test_never_fill_changed_screen_or_report_rejected_input(page):
    load(page, FORM, FIRST)
    assert json.loads(page.evaluate(PROBE))["state"] == "form"
    page.evaluate("document.body.appendChild(document.createElement('input')).type='password'")
    assert json.loads(page.evaluate(FILL))["state"] == "login" and not page.input_value("#first")
    load(page, FORM, FIRST + '<script>document.querySelector("#first").onchange = e => e.target.value=""</script>')
    result = json.loads(page.evaluate(FILL))
    assert result["filled"] == 0 and result["missing"] == 1


def test_only_exact_dropdown_and_never_overwrite(page):
    load(page, FORM, FIRST + '<select required name=country><option value=""></option><option>British Indian Ocean Territory</option></select>')
    page.fill("#first", "Saved")
    result = json.loads(page.evaluate(FILL))
    assert page.input_value("#first") == "Saved" and page.input_value("select") == ""
    assert result["filled"] == 0 and result["missing"] == 1


def test_application_with_optional_sign_in_and_scoped_answer(page):
    load(page, FORM, '<p>Sign in to continue with an existing account</p>' + FIRST +
         '<input type="file" name="resume"><label>Notice period<input id="q23"></label>')
    js = copilot._build_autofill_js(FIELDS, [{"key": "notice period", "answer": "Two weeks"}], posting=POSTING)
    assert json.loads(page.evaluate(js))["filled"] == 2
    assert page.input_value("#q23") == "Two weeks"


def test_workday_different_requisition_never_fills(page):
    url = "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/Engineer_R0005076"
    js = copilot._build_autofill_js(FIELDS, [], posting=url)
    load(page, url.replace("5076", "5077") + "/apply/applyManually", FIRST)
    assert json.loads(page.evaluate(js))["state"] == "other_job"
    assert page.input_value("#first") == ""


def test_slow_related_job_cards_do_not_hide_verified_application_link(page):
    apply = LINK.replace("Login", "ApplicationMethods")
    load(page, POSTING, apply)
    before = json.loads(page.evaluate(PROBE))
    assert before == {"state": "listing", "next": BASE + "ApplicationMethods?jobId=198815"}
    page.evaluate("html => document.body.insertAdjacentHTML('beforeend',html)",
                  "".join(apply.replace("198815", str(i)) for i in range(20)))
    assert json.loads(page.evaluate(PROBE)) == before
    assert not page.evaluate("window.clicked")
