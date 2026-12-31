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
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "accounts.db")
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


def test_remember_login_form_across_jobs_and_forget_failed_action(page):
    import form_layouts
    site_accounts.create(HOST, F["email"])
    page.goto(LOGIN)
    login = LOGIN_FORM.replace("<button type=submit>", "<button id=verified type=submit>")
    page.set_content(login)
    assert accounts.run(page, F, HOST, False) == "ok"
    rows = form_layouts.list_layouts(host=HOST)
    assert len(rows) == 1 and rows[0]["step_kind"] == "login"
    assert set(rows[0]["recipe"]) == {"control"} and len(rows[0]["recipe"]["control"]) == 24
    assert all(value not in str(rows) for value in [F["email"], LOGIN, "jobId", "id=verified"])
    page.goto(LOGIN.replace("2345", "2399"))
    duplicate = login.replace("<button id=verified", "<button type=submit id=other>Sign In</button><button id=verified")
    page.set_content(duplicate)
    assert accounts.kind(page) == "login"
    picked = accounts._account_button(page, accounts.SIGNIN_BTN_RX)
    assert picked["id"] == "verified" and picked["_layout_plan"][-1]
    form_layouts.record_account_action(picked["_layout_plan"], False)
    assert accounts._account_button(page, accounts.SIGNIN_BTN_RX) is None


def test_no_credential_or_layout_reuse_across_tenants_or_changed_fields(page):
    import form_layouts
    buttons = [dict(tag="button", type="submit", form=True, selector_hint="id=signin", same_account_submit=True)]
    first, plan = form_layouts.select_account_control(LOGIN, "login", buttons, ["email", "password"])
    assert first and plan and not plan[-1]
    form_layouts.record_account_action(plan, True)
    extra = [dict(buttons[0], selector_hint="id=other")]
    for url, step, fields in [
        (LOGIN, "signup", ["email", "password"]),
        (LOGIN, "login", ["email", "password", "password"]),
        (LOGIN.replace("acme.", "other."), "login", ["email", "password"]),
        (LOGIN.replace("/careers/", "/employees/"), "login", ["email", "password"]),
    ]:
        assert form_layouts.select_account_control(url, step, buttons + extra, fields) == (None, None)
    assert form_layouts.select_account_control(LOGIN, "login", buttons + extra, ["email", "password"])[0] == first
    extra[0]["same_account_submit"] = False
    assert form_layouts.select_account_control(LOGIN, "login", buttons + extra, ["email", "password"]) == (None, None)


def test_signup_memory_requires_verified_transition_and_never_overrides_different_link(page):
    import form_layouts
    page.goto(BASE + "Choose")
    page.set_content(CHOICE)
    assert accounts.run(page, F, HOST, False) == "ok"
    rows = form_layouts.list_layouts(host=HOST)
    assert {r["step_kind"] for r in rows} == {"signup", "open_signup"}
    assert all(set(r["recipe"]) == {"control"} for r in rows)
    links = [dict(tag="a", href=LOGIN), dict(tag="a", href=METHODS)]
    assert form_layouts.select_account_control(LOGIN, "open_signup", links) == (None, None)


@pytest.mark.parametrize('control', [
    '<div role="button" onclick="document.body.innerHTML=\'Done\'">Create Account</div>',
    '<button type=button disabled id=register onclick="document.body.innerHTML=\'Done\'">Create Account</button>'
    '<script>document.addEventListener("focusout",e=>{if(e.target.type==="password")'
    'setTimeout(()=>document.getElementById("register").disabled=false,100)})</script>',
])
def test_custom_or_delayed_account_action_is_clicked_once(page, control):
    page.goto(LOGIN)
    page.set_content('<h1>Create Account</h1><form><input type=email><input type=password>'
                     '<input type=password>' + control + '</form>')
    assert accounts.run(page, F, HOST, False) == "ok"
    assert page.locator("body").inner_text() == 'Done'
    assert site_accounts.get(HOST) and not site_accounts.pending(HOST)


def test_missing_submit_does_not_leave_phantom_signup_lock(page):
    page.goto(LOGIN)
    page.set_content('<form><input type=email><input type=password><input type=password></form>'
                     '<form><div role=button onclick="window.wrong=true">Create Account</div></form>')
    assert accounts.run(page, F, HOST, False) == "failed"
    assert not site_accounts.pending(HOST) and not site_accounts.get(HOST)
    assert not page.evaluate("window.wrong")


def test_unconfirmed_sign_up_is_tested_once_at_the_sign_in_and_never_repeated(page, monkeypatch):
    """The account may exist with exactly this password, so the login is tested before the owner is asked."""
    page.goto(BASE + "Choose")
    page.set_content(CHOICE)
    pw = site_accounts.create(HOST, F["email"], pending=True)
    monkeypatch.setattr(site_accounts, "create", lambda *a, **kw: pytest.fail("duplicate signup"))
    assert accounts.run(page, F, HOST, False) == "ok"
    assert page.url == LOGIN and page.locator("h1").inner_text() == "My application"
    assert site_accounts.get(HOST)["password"] == pw and not site_accounts.pending(HOST)


def test_registration_failure_reaches_the_application_review():
    import selected_apply
    result = selected_apply.review_reason(
        {"status": "login", "ats": "workday", "account_issue": "unconfirmed_registration",
         "submission_attempted": False}, "career", POST)
    assert result["reason_code"] == "account_required"
    assert "Sign in with your existing account" in result["reason"]


def test_unsent_cleanup_keeps_replaced_or_confirmed_credentials(page):
    old = site_accounts.create(HOST, F["email"], pending=True)
    current = site_accounts.create(HOST, F["email"], pending=True)
    assert not site_accounts.release_unsent(HOST, old)
    assert site_accounts.confirm(HOST)
    assert not site_accounts.release_unsent(HOST, current)
    assert site_accounts.get(HOST)["password"] == current
