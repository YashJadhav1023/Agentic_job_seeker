"""Accounts the app makes by itself, on local copies of the page shapes of the common account systems. Every company, address
and wording here is invented; all network stays intercepted."""
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import launch_chromium

import account_step
import career_apply as ca
import career_apply_browser as cb
import site_accounts
from test_career_apply import F, isolated_form_environment  # noqa: F401 - shared fixtures

OUT = '<header><button type=button>Sign Out</button></header>'
HOME = OUT + "<h1>My applications</h1>"
WHO = {"email": "asha@example.com", "first": "Asha", "last": "Rao", "name": "Asha Rao", "phone": "9876543210", "country": "India"}


@pytest.fixture(scope="module")
def chromium():
    yield from launch_chromium()


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    import core
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda url: "")
    monkeypatch.setattr(cb, "_stop_requested", lambda: False)


class Site:
    """A small employer site: real accounts, a count of every sign-up that arrived, and pages by path."""

    def __init__(self, tab, host, signup, login="", rule=None, mail="", home=HOME, exists="An account with this email address already exists."):
        self.host, self.signup, self.login, self.rule, self.mail, self.home, self.exists = host, signup, login, rule, mail, home, exists
        self.accounts, self.unverified, self.sign_ups, self.sign_ins, self.inbox, self.pages = {}, set(), [], [], [], {}
        tab.context.route("**/*", self.answer)

    def url(self, path="/careers/login"):
        return f"https://{self.host}{path}"

    def answer(self, route):
        req = route.request
        u = urlsplit(req.url)
        data = {k: v[0] for k, v in parse_qs(req.post_data or "").items()}
        body = self.page(u, req.method, data) if u.hostname == self.host else self.pages.get(req.url.split("?")[0], "")
        route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html><title>Careers</title>" + body)

    def page(self, u, method, data):
        if u.path == "/careers/register" and method == "POST":
            self.sign_ups.append(data)
            email, pw = data.get("email", ""), data.get("pw", "")
            if email in self.accounts:
                return self.signup + f"<p role=alert>{self.exists}</p>"
            wrong = self.rule and self.rule(pw)
            if wrong:
                return self.signup + f"<p role=alert>{wrong}</p>"
            self.accounts[email] = pw
            if not self.mail:
                return self.home
            self.unverified.add(email)
            if self.mail == "link":
                self.inbox.append({"code": None, "link": self.url("/careers/verify?t=1")})
                return "<h1>Almost there</h1><p>We have sent a link. Please check your inbox.</p>"
            self.inbox.append({"code": "482913", "link": None})
            return ("<h1>Verify your email</h1><p>Enter the code we sent you by e-mail.</p><form method=post action=/careers/verify>"
                    "<label>Verification code<input name=code autocomplete=one-time-code></label><button>Verify</button></form>")
        if u.path == "/careers/verify":
            if self.mail == "code" and data.get("code") != "482913":
                return "<h1>Wrong code</h1>"
            self.unverified.clear()
            return "<h1>Thank you</h1><p>Your address is confirmed.</p><a href=/careers/login>Sign in</a>" if self.mail == "link" else self.home
        if u.path == "/careers/signin" and method == "POST":
            self.sign_ins.append(data)
            good = self.accounts.get(data.get("email")) == data.get("pw") and data.get("email") not in self.unverified
            return self.home if good else self.login + "<p role=alert>Invalid username or password.</p>"
        if u.path in ("/careers/register",):
            return self.signup
        return self.pages.get(u.path) or self.login or self.signup


@pytest.fixture
def tab(chromium):
    ctx = chromium.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(6000)
    page = ctx.new_page()
    yield page
    ctx.close()


def run(tab, site, **kw):
    inbox = lambda host, since: site.inbox.pop(0) if site.inbox else {}
    return account_step.run(tab, dict(WHO), site.host, False, wait_mail=kw.pop("wait_mail", inbox), **kw)


LOGIN = """<h1>Sign in</h1><form method=post action=/careers/signin><label>Email<input name=email type=email></label>
<label>Password<input name=pw type=password></label><button>Sign In</button></form>
<p>New here? <a href=/careers/register>Create an account</a></p>"""
POST_JS = """<form id=f method=post action=/careers/register hidden><input name=email><input name=pw></form><script>
function send(e, p) { f.email.value = e.value; f.pw.value = p.value; f.submit(); }</script>"""
# Workday: no form tag, the real button hidden from readers under an overlay, switched off until every box was visited.
WORKDAY = POST_JS + """<main><h2>Create Account</h2><p>Already have an account? <button type=button>Sign In</button></p>
<p>Password Requirements: An uppercase character. A special character. A minimum of 8 characters.</p>
<div><label for=e>Email Address*</label><input id=e data-automation-id=email autocomplete=email></div>
<div><label for=p>Password*</label><input id=p type=password autocomplete=new-password></div>
<div><label for=v>Verify New Password*</label><input id=v type=password autocomplete=new-password></div>
<div><div><input type=checkbox id=c></div><div>Yes, I have read and consent to the terms and conditions</div></div>
<div style="position:relative;width:200px;height:40px"><button id=b type=submit aria-hidden=true tabindex=-2 disabled style="width:200px;height:40px">Create Account</button>
<div role=button tabindex=0 aria-label="Create Account" aria-disabled=true id=o data-automation-id=click_filter style="position:absolute;inset:0"></div></div></main>
<script>const seen = new Set(); for (const x of [e, p, v]) x.addEventListener('blur', () => { seen.add(x.id); look(); });
c.addEventListener('change', look);
function look() { const ok = seen.size === 3 && c.checked && p.value && p.value === v.value; b.disabled = !ok; o.setAttribute('aria-disabled', String(!ok)); }
o.onclick = () => { if (!b.disabled) send(e, p); };</script>"""
# iCIMS: one new password box and a button without an action word.
ICIMS = """<h1>Welcome</h1><p>Tell us who you are.</p><form method=post action=/careers/register>
<label>Email<input name=email type=email></label><label>Create a password<input name=pw type=password autocomplete=new-password></label>
<div><input type=checkbox required name=gdpr><span>I accept the privacy policy</span></div><input type=submit value=Submit></form>"""
# SuccessFactors: a link-like control outside of any button tag, a country list, terms.
SUCCESS = POST_JS + """<h1>Create an Account</h1><div role=form><label>Email Address:<input id=e type=email></label>
<label>Retype Email Address:<input id=e2 type=email></label><label>Choose Password:<input id=p type=password></label>
<label>Retype Password:<input id=p2 type=password></label><label>First Name:<input id=fn></label><label>Last Name:<input id=ln></label>
<label>Country/Region of Residence:<select id=co><option value="">No Selection</option><option value=IN>India</option></select></label>
<label><input type=checkbox id=news>Send me job alerts</label><label><input type=checkbox id=t>I agree to the data privacy statement</label>
<span><a href="javascript:go()">Create Account</a></span></div>
<script>function go() { if (e.value && e.value === e2.value && fn.value && ln.value && co.value === 'IN' && t.checked && !news.checked && p.value === p2.value) send(e, p); }</script>"""
# Taleo: old markup, a strict password rule that is told only afterwards.
TALEO = """<h1>New User Registration</h1><form method=post action=/careers/register><table>
<tr><td><label for=u>User Name</label><td><input id=u name=user><tr><td><label for=p>Password</label><td><input id=p type=password name=pw>
<tr><td><label for=q>Re-enter Password</label><td><input id=q type=password name=pw2><tr><td><label for=m>Email Address</label><td><input id=m name=email>
</table><input type=submit value=Register></form>"""
# A German custom site.
GERMAN = """<h1>Bewerberkonto</h1><form method=post action=/careers/register><label>E-Mail<input name=email type=email></label>
<label>Passwort<input name=pw type=password></label><label>Passwort wiederholen<input name=pw2 type=password></label>
<button>Konto erstellen</button></form>"""
SYSTEMS = {
    "workday": ("nordwind.wd5.myworkdayjobs.com", WORKDAY, {}),
    "icims": ("careers-nordwind.icims.com", ICIMS, {}),
    "successfactors": ("career5.successfactors.eu", SUCCESS, {}),
    "taleo": ("nordwind.taleo.net", TALEO, {}),
    "custom_de": ("jobs.nordwind.example", GERMAN, {}),
}


@pytest.mark.parametrize("name", SYSTEMS)
@pytest.mark.parametrize("mail", ["", "code", "link"])
def test_signs_up_on_every_system(tab, name, mail, request):
    import posting_page  # a shared portal whose address names no employer: the chosen job says whose account it is
    token = posting_page.job_of_run.set({"company": "Nordwind"})
    request.addfinalizer(lambda: posting_page.job_of_run.reset(token))
    host, form, more = SYSTEMS[name]
    site = Site(tab, host, form, LOGIN, mail=mail, **more)
    tab.goto(site.url())
    assert run(tab, site) == "ok"
    assert len(site.sign_ups) == 1 and not site.unverified
    acct = site_accounts.get(site_accounts.account_key(site.url(), host))
    assert acct and site.accounts == {WHO["email"]: acct["password"]}
    if mail != "link":  # the site showed a signed-in page: that, and only that, proves the account
        assert "password_unproven" not in acct


def test_no_mail_leaves_a_login_that_is_tested_next_time(tab):
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN, mail="link")
    tab.goto(site.url())
    assert run(tab, site, wait_mail=lambda *a: {}) == "failed"
    assert site_accounts.get(site.host)["password_unproven"]
    site.unverified.clear()  # the owner pressed the link in his mail himself
    tab.goto(site.url())
    assert run(tab, site) == "ok"
    assert len(site.sign_ups) == 1 and len(site.sign_ins) == 1
    assert "password_unproven" not in site_accounts.get(site.host)


@pytest.mark.parametrize("words,bad", [
    ("Password must not contain special characters.", lambda pw: not pw.isalnum()),
    ("Password must be between 8 and 12 characters.", lambda pw: not 8 <= len(pw) <= 12),
    ("Das Passwort entspricht nicht den Vorgaben.", lambda pw: not pw.isalnum()),
])
def test_a_password_rule_told_afterwards_is_followed_once(tab, words, bad):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN, rule=lambda pw: words if bad(pw) else "")
    tab.goto(site.url())
    assert run(tab, site) == "ok"
    assert len(site.sign_ups) == 2 and len(site.accounts) == 1
    assert site_accounts.get(site.host)["password"] == site.accounts[WHO["email"]]


def test_a_rule_that_stands_on_the_page_is_followed_at_once(tab):
    form = TALEO.replace("<table>", "<p>Your password must be 8-12 characters and may only contain letters and numbers.</p><table>")
    site = Site(tab, "nordwind.taleo.net", form, LOGIN, rule=lambda pw: "" if pw.isalnum() and 8 <= len(pw) <= 12 else "Password must be shorter.")
    tab.goto(site.url())
    assert run(tab, site) == "ok" and len(site.sign_ups) == 1


@pytest.mark.parametrize("words", ["An account with this email address already exists.", "Diese E-Mail ist bereits registriert.", "Cette adresse existe déjà."])
def test_existing_account_asks_the_owner_and_is_never_signed_up_again(tab, words):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN, exists=words)
    site.accounts[WHO["email"]] = "the-owners-own"
    said = []
    for _ in range(3):
        tab.goto(site.url())
        assert run(tab, site, log=said.append) == "failed"
    assert len(site.sign_ups) == 1 and not site.sign_ins and not site_accounts.get(site.host)
    assert all("(account_exists)" in line for line in said if "(" in line and "stopped" in line or "needed" in line)
    assert not any(s["pw"] in line for s in site.sign_ups for line in said)  # no password in any log


def test_the_question_already_have_an_account_is_no_refusal(tab):
    """It stands on every sign-up page. A slow answer of the site must not turn it into "account exists"."""
    form = GERMAN.replace("</form>", "</form><p>Already have an account? <a href=/careers/login>Sign in</a></p>")
    site = Site(tab, "jobs.nordwind.example", form, LOGIN, rule=lambda pw: "Please enter a valid phone number.")
    tab.goto(site.url())
    said = []
    assert run(tab, site, log=said.append) == "failed"
    assert any("still_signup_form" in line for line in said) and not site_accounts.account_exists(site.host)
    assert not site_accounts.owner_managed(site.url())


def test_a_sign_up_cut_off_after_the_press_is_tested_and_not_repeated(tab):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN)
    pw = site_accounts.reserve(site.host, WHO["email"])
    site_accounts.mark_sent(site.host, pw)  # the server stopped here, and the site had made the account
    site.accounts[WHO["email"]] = pw
    tab.goto(site.url("/careers/register"))
    tab.set_content(TALEO + "<a href=/careers/login>Sign in</a>")
    assert run(tab, site) == "ok"
    assert not site.sign_ups and len(site.sign_ins) == 1
    assert site_accounts.get(site.host)["password"] == pw and not site_accounts.pending(site.host)


def test_a_sign_up_that_never_arrived_is_sent_once_more_with_the_same_password(tab):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN)
    pw = site_accounts.reserve(site.host, WHO["email"])
    site_accounts.mark_sent(site.host, pw)
    tab.goto(site.url())
    assert run(tab, site) == "ok"
    assert len(site.sign_ins) == 1 and [s["pw"] for s in site.sign_ups] == [pw]


def test_a_sign_up_that_never_succeeds_ends_with_the_owner(tab):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN)
    site.page = lambda u, m, d, real=site.page: (site.sign_ups.append(d), TALEO)[1] if m == "POST" and "register" in u.path else real(u, m, d)
    said = []
    for _ in range(4):
        tab.goto(site.url())
        assert run(tab, site, log=said.append) == "failed"
    assert len(site.sign_ups) == site_accounts.MAX_SIGN_UPS and "unconfirmed_registration" in said[-1]


def test_a_tap_on_done_from_an_older_version_does_not_block_sign_up(tab):
    site = Site(tab, "nordwind.taleo.net", TALEO, LOGIN)
    key = site_accounts.record_sign_in(site.url())
    path = site_accounts._sessions_path()
    data = json.loads(path.read_text())
    del data["sites"][key]["proven"]
    site_accounts._write_private(path, data)
    tab.goto(site.url())
    assert run(tab, site) == "ok" and len(site.sign_ups) == 1


def test_unknown_required_box_is_asked_and_the_rest_comes_from_the_profile(tab, F):
    form = TALEO.replace("</table>", """<tr><td><label for=c>City *</label><td><input id=c name=city required>
        <tr><td><label for=x>Which of our sites is closest to you? *</label><td><select id=x name=near required><option value="">Choose<option>North<option>South</select></table>""")
    site = Site(tab, "nordwind.taleo.net", form, LOGIN)
    asked = []
    token = account_step.form_help.set({"job": {"company": "Nordwind"}, "ask": None, "budget": {"left": 3},
                                        "ask_user": lambda q, options, *a, **k: asked.append(q) or "South"})
    try:
        tab.goto(site.url())
        assert account_step.run(tab, {**F, **WHO}, site.host, False, wait_mail=lambda *a: {}) == "ok"
    finally:
        account_step.form_help.reset(token)
    assert len(asked) == 1 and "closest" in asked[0]
    assert site.sign_ups[0]["near"] == "South" and site.sign_ups[0]["city"] == "Pune"


# ---------------------------------------------------------------- signing up is step 1 of the application
JOB_HTML = "<h1>Platform Engineer</h1><p>Nordwind builds invented weather maps.</p><a href=/careers/apply/1>Apply now</a>"
STEP1 = """<h1>Platform Engineer</h1><h2>Your information</h2><form method=post action=/careers/apply/2 enctype=application/x-www-form-urlencoded>
<label>First name *<input name=first required></label><label>Last name *<input name=last required></label>
<label>Email *<input name=email type=email required></label><label>Password *<input name=pw type=password required></label>
<label>Confirm password *<input name=pw2 type=password required></label><label>Street address<input name=street></label>
<label>City *<input name=city required></label><label>Resume *<input name=resume type=file required></label>
<button>Continue</button></form>"""
STEP2 = """<h1>Platform Engineer</h1><form method=post action=/careers/apply/3><label>LinkedIn profile *<input name=li required></label>
<label>Phone *<input name=phone type=tel required></label><label>Email *<input name=email2 type=email required></label><button>Submit application</button></form>"""


class ApplySite(Site):
    signed_in = wall = False

    def page(self, u, method, data):
        if u.path == "/careers/job/77":
            return JOB_HTML
        if u.path == "/careers/apply/1":
            if self.wall:
                return OUT + STEP2 if self.signed_in else "<p>Sign in to apply</p>" + LOGIN
            return OUT + STEP2 if self.signed_in else STEP1
        if u.path == "/careers/signin":
            page = super().page(u, method, data)
            self.signed_in = page == self.home
            return page
        if u.path == "/careers/apply/2":
            self.sign_ups.append(data)
            if data.get("email") in self.accounts:
                return STEP1 + "<p role=alert>An account with this email address already exists.</p><a href=/careers/login>Sign in</a>"
            if self.rule and self.rule(data["pw"]):
                return STEP1 + f"<p role=alert>{self.rule(data['pw'])}</p>"
            self.accounts[data["email"]] = data["pw"]
            return OUT + STEP2
        if u.path == "/careers/apply/3":
            self.sent = data
            return OUT + "<h1>Thank you for your application</h1><p>Your application has been submitted.</p>"
        return super().page(u, method, data)


def apply(tab, site, F, tmp_path, dry=False, human=None):
    job = {"id": 77, "url": site.url("/careers/job/77"), "title": "Platform Engineer", "company": "Nordwind"}
    account = cb.make_account({}, F, job)
    ctx = tab.context
    return ca.apply_one(ctx, job, F, dry, None, shot_dir=tmp_path / "s", step_pause_ms=50, human=human, account=None if dry else account), job


def test_first_step_with_a_new_password_is_filled_as_an_application(tab, F, tmp_path):
    site = ApplySite(tab, "jobs.nordwind.example", STEP1, LOGIN)
    res, _ = apply(tab, site, F, tmp_path)
    assert res["status"] == "applied", res
    assert len(site.sign_ups) == 1 and site.sign_ups[0]["pw"] == site.sign_ups[0]["pw2"] and site.sent["phone"]
    acct = site_accounts.get(site.host)
    assert acct["password"] == site.accounts[F["email"]] and "password_unproven" not in acct
    assert acct["password"] not in json.dumps({k: v for k, v in res.items()}, default=str)


def test_first_step_password_rule_is_corrected(tab, F, tmp_path):
    site = ApplySite(tab, "jobs.nordwind.example", STEP1, LOGIN, rule=lambda pw: "" if pw.isalnum() else "Password must not contain special characters.")
    res, _ = apply(tab, site, F, tmp_path)
    assert res["status"] == "applied" and len(site.sign_ups) == 2, res


def test_first_step_with_an_existing_account_asks_for_the_sign_in_and_sends_nothing(tab, F, tmp_path):
    site = ApplySite(tab, "jobs.nordwind.example", STEP1, LOGIN)
    site.accounts[F["email"]] = "the-owners-own"
    asked = []
    res, _ = apply(tab, site, F, tmp_path, human=lambda page, kind, reason: asked.append(kind) or False)
    assert res["status"] == "login" and res["account_issue"] == "account_exists" and asked == ["login"], res
    assert not res["submission_attempted"] and len(site.sign_ups) == 1
    assert res["screenshot"] and (tmp_path / "s").exists()


def test_first_step_after_a_cut_off_run_signs_in_with_the_same_password(tab, F, tmp_path):
    site = ApplySite(tab, "jobs.nordwind.example", STEP1, LOGIN)
    pw = site_accounts.reserve(site.host, F["email"])
    site_accounts.mark_sent(site.host, pw)
    site.accounts[F["email"]] = pw
    res, _ = apply(tab, site, F, tmp_path, human=lambda *a: pytest.fail("the owner is not needed"))
    assert res["status"] == "applied" and len(site.accounts) == 1 and len(site.sign_ins) == 1, res


@pytest.mark.parametrize("mail", ["", "code", "link"])
def test_a_wall_before_the_form_ends_in_the_application(tab, F, tmp_path, monkeypatch, mail):
    """Sign up, confirm by mail, land on the portal's own page, go back to the posting, sign in if asked, apply."""
    import verify_mail
    site = ApplySite(tab, "jobs.nordwind.example", GERMAN, LOGIN, mail=mail)
    site.wall = True
    monkeypatch.setattr(verify_mail, "wait_for", lambda *a, **k: site.inbox.pop(0) if site.inbox else {})
    stages = []
    job = {"id": 77, "url": site.url("/careers/job/77"), "title": "Platform Engineer", "company": "Nordwind", "_emit_stage": stages.append}
    res = ca.apply_one(tab.context, job, F, False, None, shot_dir=tmp_path / "s", step_pause_ms=50, account=cb.make_account({}, F, job),
                       human=lambda *a: pytest.fail("the owner is not needed"))
    assert res["status"] == "applied" and len(site.sign_ups) == 1, res
    assert "sign_in" in stages and "password_unproven" not in site_accounts.get(site.host)


def test_an_unknown_stage_name_does_not_stop_the_sign_in(tab, F, tmp_path):
    def emit(stage):
        if stage == "sign_in":
            raise ValueError("Unknown application stage")
        seen.append(stage)
    seen = []
    site = ApplySite(tab, "jobs.nordwind.example", GERMAN, "<h1>Sign in to apply</h1><form><input type=email><input type=password></form>")
    site.pages["/careers/apply/1"] = site.login
    site.wall = True
    job = {"id": 77, "url": site.url("/careers/job/77"), "title": "Platform Engineer", "company": "Nordwind", "_emit_stage": emit}
    res = ca.apply_one(tab.context, job, F, False, None, shot_dir=tmp_path / "s", step_pause_ms=50, account=lambda page: "failed")
    assert res["status"] == "login" and not res["submission_attempted"] and seen[-1] == "form_scan"
    assert res["screenshot"], "every stop at a sign-in keeps a picture"


def test_code_only_sign_in(tab):
    """Oracle style: an email box, then a code by mail; there is no password at all."""
    host = "nordwind.fa.oraclecloud.com"
    site = Site(tab, host, "", """<h1>Sign in to apply</h1><p>We email you a one-time code.</p>
        <form method=post action=/careers/register><label>Email Address<input name=email type=email></label><button>Next</button></form>""", mail="code")
    tab.goto(site.url())
    assert run(tab, site) == "ok" and len(site.sign_ups) == 1
    assert site_accounts.signed_in(site.url()) and not site_accounts.get(host)


def test_preview_makes_no_account(tab, F, tmp_path):
    site = ApplySite(tab, "jobs.nordwind.example", STEP1, LOGIN)
    res, _ = apply(tab, site, F, tmp_path, dry=True)
    assert res["status"] == "dry_filled" and not site.sign_ups and not site_accounts._load(), res


# ---------------------------------------------------------------- the owner's sign-in request
def owner(monkeypatch, acts):
    """attention.ask_and_wait: act i is what the owner does in request i, -> what the request returns."""
    import attention
    texts = []

    def ask(kind, site, url, reason, cleared, wait_hook=None, sleep=None, **kw):
        texts.append(reason)
        with wait_hook(len(texts)) as tick:
            return acts[len(texts) - 1](cleared, len(texts), tick) if len(texts) <= len(acts) else False
    monkeypatch.setattr(attention, "available", lambda _p=None: True)
    monkeypatch.setattr(attention, "ask_and_wait", ask)
    monkeypatch.setattr(cb, "SIGN_IN_RETURN_S", 1)
    return texts


def test_done_without_a_signed_in_page_records_nothing(tab, monkeypatch):
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site.pages["/careers/info"] = "<h1>Welcome</h1><p>Read about our teams.</p>"
    tab.goto(site.url())
    owner(monkeypatch, [lambda *a: tab.goto(site.url("/careers/info")) and True])
    cb.make_human({}, {"title": "Engineer", "company": "Nordwind"})(tab, "login", "needs an account / login")
    assert not site_accounts.owner_managed(site.url()) and not site_accounts.signed_in(site.url())


def test_done_on_a_signed_in_page_is_recorded(tab, monkeypatch):
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site.pages["/careers/home"] = HOME
    tab.goto(site.url())
    owner(monkeypatch, [lambda *a: tab.goto(site.url("/careers/home")) and True])
    assert cb.make_human({}, {"title": "Engineer", "company": "Nordwind"})(tab, "login", "needs an account / login") is True
    assert site_accounts.owner_managed(site.url()) and site_accounts.signed_in(site.url())


def test_create_one_for_me_signs_up_after_all(tab, F, monkeypatch, tmp_path):
    """The page first offers no sign-up the app can find; the owner says that he has no account."""
    import remote_view
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site_accounts.record_sign_in(site.url())  # an old own account that no longer exists
    tab.goto(site.url())

    def taps(cleared, rid, tick):
        assert remote_view.enqueue_batch(rid, [{"type": "create_account"}])
        tick()
        return cleared()
    texts = owner(monkeypatch, [taps])
    job = {"title": "Engineer", "company": "Nordwind", "url": site.url(), "_sign_in_ask": {"offer": True}}
    assert account_step.run(tab, dict(WHO), site.host, False) == "failed" and not site.sign_ups
    assert cb.make_human({}, job)(tab, "login", "needs an account / login") is True
    assert "create one for me" in texts[0] and "Google sign-in does not work in this window" in texts[0] and len(texts[0]) <= 300
    assert job["_create_account"] and not site_accounts.owner_managed(site.url())
    assert run(tab, site) == "ok" and len(site.sign_ups) == 1


def test_sign_in_through_another_site_waits_for_the_return(tab, monkeypatch):
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site.pages["/careers/home"] = HOME
    site.pages["https://id.wolkenpass.example/start"] = "<h1>Wolkenpass</h1><p>Choose how to go on</p>"
    tab.goto(site.url())
    texts = owner(monkeypatch, [lambda *a: tab.goto("https://id.wolkenpass.example/start") and True,  # Done, too early
                                lambda *a: tab.goto(site.url("/careers/home")) and True])
    job = {"title": "Engineer", "company": "Nordwind", "url": site.url()}
    assert cb.make_human({}, job)(tab, "login", "needs an account / login") is True
    assert len(texts) == 2 and "id.wolkenpass.example is not finished" in texts[1]
    assert site_accounts.signed_in(site.url()) and "_sign_in_elsewhere" not in job


def test_sign_in_that_never_returns_is_said_plainly_and_proves_nothing(tab, monkeypatch):
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site.pages["https://id.wolkenpass.example/start"] = "<h1>Wolkenpass</h1>"
    tab.goto(site.url())
    texts = owner(monkeypatch, [lambda *a: tab.goto("https://id.wolkenpass.example/start") and True, lambda *a: True, lambda *a: True])
    job = {"title": "Engineer", "company": "Nordwind", "url": site.url()}
    assert cb.make_human({}, job)(tab, "login", "needs an account / login") is False
    assert job["_sign_in_elsewhere"] == "id.wolkenpass.example" and len(texts) == 3
    assert not site_accounts.owner_managed(site.url())


def test_window_of_another_site_is_shown_and_returns(tab):
    import remote_view
    site = Site(tab, "jobs.nordwind.example", GERMAN, LOGIN)
    site.pages["https://id.wolkenpass.example/start"] = "<h1>Wolkenpass</h1><input id=who autofocus>"
    tab.goto(site.url())
    with remote_view.session(41, tab) as tick:
        with tab.expect_popup() as opened:
            tab.evaluate("() => { window.open('https://id.wolkenpass.example/start', 'w', 'width=500,height=500'); }")
        popup = opened.value
        popup.wait_for_load_state()
        assert remote_view.open_popup(tab) == popup
        popup.focus("#who")
        remote_view.enqueue_batch(41, [{"type": "text", "text": "asha"}])
        tick()
        assert popup.input_value("#who") == "asha"
        popup.close()
        tick()
        assert remote_view.open_popup(tab) is None


# ---------------------------------------------------------------- resume step before the registration
AV = "https://nordwind.avature.net/en_US/careers/"
METHODS = AV + "ApplicationMethods?jobId=4711"


def resume_page(tab, body, extra=None):
    pages = {METHODS: body, **(extra or {})}
    tab.context.route("**/*", lambda r: r.fulfill(content_type="text/html", body=pages.get(r.request.url, "")))
    tab.goto(METHODS)


CHOOSER = """<h1>Engineer</h1><a id=methodButton--file class=uploadResumeTriggerFile>From device</a>
<form id=manualRegisterMethodsForm><input type=file hidden id=resumeFile onchange="{on}">{more}</form>
<a href="ApplicationManual?jobId=4711">Continue without a resume and upload it later</a>
<a href="ApplicationManual?jobId=4712">Another job: apply manually</a>"""


def resume_step(tab, tmp_path):
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(b"%PDF-1.4")
    res = {"ats": "avature", "status": "no_form", "submission_attempted": False, "dry_run": False}
    done = cb._avature_resume_step(tab, {"url": AV + "JobDetail/Engineer/4711", "title": "Engineer"}, res, {"resume_path": str(path)})
    return done, res


def test_slow_resume_step_is_waited_for(tab, tmp_path):
    resume_page(tab, CHOOSER.format(on="setTimeout(() => location.href='YourInformation?jobId=4711', 12000)", more=""))
    done, res = resume_step(tab, tmp_path)
    assert done and res["resume_action"] == "upload_step_advanced" and tab.url.endswith("YourInformation?jobId=4711")


def test_resume_step_with_its_own_continue_button(tab, tmp_path):
    resume_page(tab, CHOOSER.format(on="", more="<button type=button onclick=\"location.href='YourInformation?jobId=4711'\">Continue</button>"))
    done, _ = resume_step(tab, tmp_path)
    assert done and tab.url.endswith("YourInformation?jobId=4711")


def test_resume_step_that_stays_uses_the_way_without_a_file(tab, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_STEP_WAIT_S", 2)
    resume_page(tab, CHOOSER.format(on="", more=""), {AV + "ApplicationManual?jobId=4711": "<h1>Engineer</h1>"})
    done, res = resume_step(tab, tmp_path)
    assert done and res["resume_action"] == "upload_later" and tab.url == AV + "ApplicationManual?jobId=4711"


def test_resume_step_says_what_the_site_said(tab, tmp_path):
    body = CHOOSER.format(on="document.getElementById('m').innerText='This file type is not supported.'", more="<p id=m></p>")
    resume_page(tab, re.sub(r"<a href=.*", "", body))
    done, res = resume_step(tab, tmp_path)
    assert not done and res["reason_code"] == "resume_upload_required" and "not supported" in res["reason"]


# ---------------------------------------------------------------- pictures
def test_picture_of_a_stop_covers_passwords_and_codes(tab, tmp_path):
    tab.set_content("<input id=a type=password value=secretone><input id=b name=otp value=123456><input id=c name=city value=Pune>"
                    "<input id=d name=shown value=Zx9secrettwo>")
    site_accounts._save({"jobs.nordwind.example": {"email": "a@example.com", "password": "Zx9secrettwo"}})
    seen = {}
    real = cb._picture

    def picture(page, path, F):
        shot = page.screenshot

        class P:
            frames = page.frames

            def screenshot(self, **kw):
                seen.update(page.evaluate("() => Object.fromEntries([...document.querySelectorAll('input')].map(e => [e.id, getComputedStyle(e).webkitTextSecurity]))"))
                return shot(**kw)
        real(P(), path, F)
    cb._picture = picture
    try:
        res = {"status": "login", "screenshot": ""}
        cb._stop_picture(tab, tmp_path / "s", {"id": 5}, res, {})
    finally:
        cb._picture = real
    assert res["screenshot"] and seen["a"] == seen["b"] == seen["d"] == "disc" and seen["c"] == "none"
