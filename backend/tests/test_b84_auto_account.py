"""Account-only navigation on intercepted, synthetic employer pages."""
import pytest
from conftest import launch_chromium

import account_step as accounts
import career_apply_browser as cb
import site_accounts
from ats import portals

HOST = "acme.avature.net"
BASE = "https://" + HOST + "/en_US/careers/"
POST = BASE + "JobDetail/Engineer/2345"
LOGIN = BASE + "Login?jobId=2345"
METHODS = BASE + "ApplicationMethods?jobId=2345"
INFO = BASE + "YourInformation?jobId=2345"
F = {"email": "synthetic@example.invalid", "first": "Test"}
LOGIN_FORM = """<h1>Sign in</h1>
<form onsubmit="event.preventDefault();document.body.innerHTML='<h1>My application</h1>'">
<input type=email id=email><input type=password id=pw><button type=submit>Sign In</button></form>"""
REGISTER = """<h1>Create candidate profile</h1>
<form onsubmit="event.preventDefault();document.body.innerHTML='<h1>My application</h1>'">
<input type=email id=email><input type=password id=pw><input type=password id=pw2>
<button type=submit>Create candidate profile</button></form>"""
CHOICE = '<a href="Login?jobId=2345">Sign in</a><a href="Register?jobId=2345">Create a candidate profile</a>'


@pytest.fixture(scope="module")
def chromium():
    yield from launch_chromium()


@pytest.fixture
def page(chromium, monkeypatch, tmp_path):
    import core
    monkeypatch.setattr(core, "SECRETS", tmp_path)
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda url: "")
    monkeypatch.setattr(cb, "_stop_requested", lambda: False)
    tab = chromium.new_page()
    pages = {
        LOGIN: LOGIN_FORM + '<a href="ApplicationMethods?jobId=2345">Create an account</a>',
        BASE + "Register?jobId=2345": REGISTER,
        INFO: REGISTER,
        METHODS: """<a id=methodButton--file class=uploadResumeTriggerFile>From Device</a>
            <form id=manualRegisterMethodsForm>
            <input hidden type=file id=resumeFile onchange="location.href='YourInformation?jobId=2345'"></form>""",
    }
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body=pages.get(r.request.url, "")))
    tab.set_default_timeout(3500)
    yield tab
    tab.close()


def test_first_time_login_resume_then_registration(page, tmp_path):
    page.goto(LOGIN)
    job = {"url": POST, "title": "Engineer"}
    res = {"ats": "avature", "status": "login", "submission_attempted": False, "dry_run": False}
    cb._avature_first_time(page, job, res)
    assert page.url == METHODS and portals.consistent(POST, page.url)
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(b"%PDF-1.4\n%%EOF")
    assert cb._avature_resume_step(page, job, res, {"resume_path": str(path)})
    assert page.url == INFO and portals.consistent(POST, page.url)
    assert accounts.run(page, F, HOST, False) == "ok"
    assert site_accounts.get(HOST) and page.locator("h1").inner_text() == "My application"
    assert not res["submission_attempted"]


@pytest.mark.parametrize("saved", [True, False])
def test_chooser_routes_to_existing_login_or_registration(page, saved, monkeypatch):
    page.goto(BASE + "Choose")
    page.set_content(CHOICE)
    if saved:
        site_accounts.create(HOST, F["email"])
        monkeypatch.setattr(site_accounts, "create", lambda *a, **kw: pytest.fail("duplicate signup"))
    assert accounts.run(page, F, HOST, False) == "ok"
    assert page.url == (LOGIN if saved else BASE + "Register?jobId=2345")
    assert page.locator("h1").inner_text() == "My application"


def test_only_sign_in_form_is_filled(page):
    page.goto(LOGIN)
    page.set_content("""<form><input type=email id=alerts><button>Continue</button></form>""" +
                     LOGIN_FORM.replace("document.body.innerHTML", "this.innerHTML"))
    site_accounts.create(HOST, F["email"])
    assert accounts.run(page, F, HOST, False) == "ok"
    assert page.input_value("#alerts") == ""


@pytest.mark.parametrize("extra", ["employee", "other_site", "no_account_button", "another_form"])
def test_never_submit_unrelated_action_or_create_unverified_account(page, extra):
    page.goto(LOGIN)
    if extra == "employee":
        page.set_content(LOGIN_FORM + '<a href="Register?jobId=2345">Employee register</a>')
    if extra == "other_site":
        page.set_content(LOGIN_FORM + '<a href="https://other.avature.net/signup">Create account</a>')
    if extra == "another_form":
        page.set_content(REGISTER.replace("<form ", '<form action="https://other.avature.net/" '))
    if extra == "no_account_button":
        page.set_content(REGISTER.replace("Create candidate profile", "Submit application"))
    assert accounts.run(page, F, HOST, False) != "ok"
    assert not site_accounts.get(HOST)
    assert page.url == LOGIN and page.locator("#pw").count() == 1


def test_never_follow_mismatched_first_time_route(page):
    page.goto(LOGIN)
    page.set_content(LOGIN_FORM + '<a href="ApplicationMethods?jobId=2346">Create an account</a>')
    res = {"ats": "avature", "status": "login", "submission_attempted": False}
    cb._avature_first_time(page, {"url": POST}, res)
    assert page.url == LOGIN


def test_email_first_selects_only_the_account_form(page):
    page.goto(LOGIN)
    page.set_content('''<h1>Sign in to apply</h1>
        <form onsubmit="event.preventDefault();window.unrelated=true"><button>Continue</button></form>
        <form onsubmit="event.preventDefault();this.innerHTML='Sent';window.account=true">
        <input type=email><button>Continue</button></form>''')
    assert accounts.run(page, F, HOST, False) == "ok"
    assert page.evaluate("!!window.account && !window.unrelated")


def test_wrong_job_signup_is_ignored_even_when_host_matches(page):
    page.goto(LOGIN)
    page.set_content(LOGIN_FORM + '<a href="Register?jobId=333">Register</a>')
    assert accounts.run(page, F, HOST, False) == "failed"
    assert page.url == LOGIN


def test_otp_is_not_entered_on_another_employer_page(page):
    page.goto("https://other.avature.net/verify")
    page.set_content('<p>Enter the code sent via SMS</p><input autocomplete="one-time-code" id="otp">'
                     '<button onclick="window.sent=true">Verify</button>')
    result = accounts._verify(page, HOST, 0, lambda *a: "synthetic", lambda *a: {})
    assert result == "failed"
    assert page.input_value("#otp") == "" and not page.evaluate("!!window.sent")
