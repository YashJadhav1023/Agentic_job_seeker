"""Attack on accounts and sign-in in a real browser. All pages, people and employers are invented; no request leaves the test."""
import html
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest

import accept_world
from accept_world import EMAIL, HOST, OWN_PASSWORD, Site, World, assert_applied
from conftest import launch_chromium
from test_accept_accounts_interrupted import _everywhere, _red


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda cls=Site, **options: World(monkeypatch, tmp_path / "app", cls(tmp_path / "site.json", **options))


def pictures(w):
    return [p for p in w.root.rglob("*") if p.suffix in (".png", ".jpg", ".jpeg")]


# ---------------------------------------------------------------- the password must stay in the secret store
class Echo(Site):
    """The site repeats the refused password in its message, in plain letters."""
    words = 'The password "{pw}" is not possible here.'

    def register(self, me, data):
        self.s["sign_ups"].append({**data, "job": me["job"]})
        self.save()
        page = self.sign_up_page(me, self.words.format(pw=f"<b class=pw>{html.escape(data.get('pw', ''))}</b>"))
        return accept_world.PW_STYLE + page


class EchoRule(Echo):
    words = 'Invalid password: "{pw}" is not allowed.'


class EchoFailed(Echo):
    words = 'We could not create your account with the password {pw}.'


@pytest.mark.parametrize("first_step", [False, True], ids=["own_page", "first_step"])
@pytest.mark.parametrize("site", [Echo, EchoRule, EchoFailed], ids=lambda c: c.__name__)
def test_a_site_that_repeats_the_password_does_not_carry_it_out_of_the_store(world, browser, capfd, site, first_step):
    w = world(site, **({"sign_up": "step_one", "wall": "step_one"} if first_step else {}))
    w.apply(browser)
    used = {s["pw"] for s in w.site.sign_ups if s.get("pw")}
    assert used and w.site.applications == []
    out, err = capfd.readouterr()
    assert [where for where, text in _everywhere(w, out + err).items() if any(pw in text for pw in used)] == []
    assert {p.name: _red(p) for p in pictures(w) if _red(p)} == {}


class GetForm(Site):
    """A sign-up form without a method: the browser puts what was typed into the address."""

    def sign_up_page(self, me, error=""):
        return super().sign_up_page(me, error).replace(" method=post action=/account/register", " action=/account/register")

    def answer(self, me, method, u, data):
        if u.path == "/account/register" and "pw=" in u.query:
            data = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
            return self.register(me, data)
        return super().answer(me, method, u, data)


@pytest.mark.parametrize("mail_arrives", [True, False])
def test_a_password_in_the_address_of_a_page_is_not_kept_or_shown(world, browser, capfd, mail_arrives):
    w = world(GetForm, mail_arrives=mail_arrives)
    w.apply(browser)
    used = {s["pw"] for s in w.site.sign_ups if s.get("pw")}
    assert used
    from urllib.parse import quote
    forms = {q for pw in used for q in (pw, quote(pw), quote(pw, safe=""), quote(pw, safe="!*'()"), quote(pw, safe="*-._"))}
    out, err = capfd.readouterr()
    columns = set()
    for file in w.root.rglob("*.db"):
        with sqlite3.connect(file) as db:
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                cur = db.execute(f'SELECT * FROM "{table}"')
                names = [c[0] for c in cur.description]
                columns |= {f"{table}.{n}" for row in cur for n, v in zip(names, row) if any(f in str(v) for f in forms)}
    assert (columns, [where for where, text in _everywhere(w, out + err).items() if any(f in text for f in forms)]) == (set(), [])


# ---------------------------------------------------------------- the mailed code
class WrongFirst(Site):
    """Two code mails lie in the mailbox; the newer one belongs to an earlier try and is no longer right."""

    def mail_to(self, email):
        import flow_world
        page = super().mail_to(email)
        if self["mail_arrives"]:
            self.s["inbox"].append(flow_world.raw("Nordwind Careers <no-reply@nordwind.example>", "Your verification code",
                                                  "Hello,\n\nYour verification code is 111222\n\nNordwind careers").decode())
            self.save()
        return page


def test_a_wrong_mailed_code_does_not_end_the_application_without_a_word(world, browser):
    """The code is refused. The right one is in the mailbox, or he can type it: the app must try one of the two."""
    w = world(WrongFirst)
    w.codes = [lambda: next(n for n in w.site.s["codes"])]
    t = w.apply(browser)
    kinds = [a["kind"] for a in w.asked]
    assert t["state"] == "applied" or "otp" in kinds, (t["state"], t["result"].get("reason"), t["result"].get("account_issue"), kinds, w.site.s["events"][-8:])


def test_a_wrong_code_typed_by_the_owner_is_asked_again_or_told(world, browser):
    w = world(mail_arrives=False)
    w.codes = [lambda: "999999", lambda: next(n for n in w.site.s["codes"])]
    t = w.apply(browser)
    said = str(t["result"].get("reason")).lower()
    assert t["state"] == "applied" or [a["kind"] for a in w.asked].count("otp") == 2 or "code" in said, (t["state"], said, t["result"].get("account_issue"), [a["kind"] for a in w.asked])


# ---------------------------------------------------------------- two accounts for one employer
SECOND = "login.nordwind.example"


class TwoHosts(Site):
    """The same employer: some of its postings lead to a sign-in on another host of its own domain. One account database."""

    def _route(self, me, route):
        u = urlsplit(route.request.url)
        if u.hostname != SECOND:
            return super()._route(me, route)
        data = {k: v[0] for k, v in parse_qs(route.request.post_data or "", keep_blank_values=True).items()}
        with self.lock:
            body = self.answer(me, route.request.method, u, data)
        route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html><title>Nordwind careers</title>" + body)

    def answer(self, me, method, u, data):
        if self.s.get("moved") and u.hostname == HOST and re.fullmatch(r"/apply/\d+", u.path) and not me["user"]:
            me["job"] = int(u.path.rsplit("/", 1)[1])
            return f"<script>location.replace('https://{SECOND}/account/login')</script>"
        page = super().answer(me, method, u, data)
        return page.replace("location.replace('/apply", f"location.replace('https://{HOST}/apply") if u.hostname == SECOND else page


def test_the_employers_second_sign_in_address_uses_the_same_account(world, browser):
    w = world(TwoHosts)
    assert_applied(w, w.apply(browser))
    assert len(w.site.sign_ups) == 1
    w.site.s["moved"] = True
    t = w.apply(browser, 78)
    print("SECOND HOST", t["state"], t["result"].get("reason"), t["result"].get("reason_code"), w.site.s["events"][-8:])
    assert len(w.site.sign_ups) == 1, "a second sign-up was sent to the same employer"
    assert w.windows() == [], w.asked
    assert_applied(w, t, 78)


class TwoPortals(TwoHosts):
    """The employer lists jobs on two hosts of its domain; both use one account database."""

    def answer(self, me, method, u, data):
        page = super().answer(me, method, u, data)
        return page.replace(f"https://{HOST}/apply", f"https://{SECOND}/apply") if u.hostname == SECOND else page


def test_a_posting_on_the_employers_other_host_uses_the_same_account(world, browser):
    w = world(TwoPortals)
    assert_applied(w, w.apply(browser))
    assert len(w.site.sign_ups) == 1
    first = w.job
    w.job = lambda number=77: {**first(number), "url": f"https://{SECOND}/jobs/{number}"}
    t = w.apply(browser, 78)
    print("OTHER HOST", t["state"], t["result"].get("reason"), t["result"].get("account_issue"), w.windows(), w.site.s["events"][-10:])
    assert len(w.site.sign_ups) == 1, "a second sign-up was sent to the same employer"
    assert_applied(w, t, 78)


SHARED = "career5.successfactors.eu"


def test_a_shared_portal_wall_that_names_no_employer_gets_no_password_of_another_employer(world, browser):
    import account_step
    import site_accounts
    world()  # its own secrets folder
    posted = []

    def serve(route):
        if route.request.method == "POST":
            posted.append(route.request.post_data or "")
        route.fulfill(content_type="text/html", body="<h1>Sign in</h1><form method=post action=/career><label>Email<input name=email type=email></label>"
                      "<label>Password<input name=pw type=password></label><button type=submit>Sign In</button></form>"
                      + ("<p>Wrong email or password.</p>" if route.request.method == "POST" else ""))
    # Employer A signed up on such a wall (the portal's address after a form was sent names no company)
    wall = f"https://{SHARED}/career?_s.crb=abc123"
    key = site_accounts.account_key(wall, SHARED)
    pw = site_accounts.reserve(key, EMAIL)
    site_accounts.mark_sent(key, pw)
    site_accounts.confirm(key, proven=True)
    ctx = browser.new_context()
    ctx.route("**/*", serve)
    page = ctx.new_page()
    page.goto(f"https://{SHARED}/career?_s.crb=zzz999")  # employer B
    account_step.run(page, {"email": EMAIL}, SHARED, False, log=lambda *a: None)
    ctx.close()
    from urllib.parse import unquote_plus
    assert not [p for p in posted if pw in unquote_plus(p)], "the password made for employer A was sent to employer B"


# ---------------------------------------------------------------- a page that only looks signed in
SIGNED_OUT = {
    "login_register_link": "<header><a href=/login>Login / Register</a><ul hidden><li><a href=/out>Log out</a></li></ul></header><h1>Jobs</h1>",
    "sign_in_or_join": "<header><a href=/login>Sign in or create account</a><div style='display:none'><a href=/out>Sign out</a></div></header><h1>Jobs</h1>",
    "sign_in_to_apply": "<header><nav><a style='display:none' href=/out>Logout</a></nav></header><h1>Engineer</h1><button>Sign in to apply</button>",
    "my_account_login": "<header><a href=/login>My account login</a><template></template><ul style='display:none'><li><button>Sign out</button></li></ul></header><h1>Jobs</h1>",
    "candidate_login": "<header><button>Candidate Login</button><div hidden><button>Log out</button></div></header><h1>Jobs</h1>",
    "returning": "<header><div hidden><a href=/out>Sign out</a></div></header><h1>Jobs</h1><p>Returning candidate? <a href=/login>Log in here</a></p>",
    "german": "<header><a href=/login>Anmelden / Registrieren</a><div hidden><a href=/out>Abmelden</a></div></header><h1>Stellen</h1>",
    "plain_sign_in": "<header><a href=/login>Sign in</a><div hidden><a href=/out>Sign out</a></div></header><h1>Jobs</h1>",
}


@pytest.mark.parametrize("name", SIGNED_OUT)
def test_a_signed_out_page_is_no_proof_of_an_account(world, browser, name):
    """He tapped Done without signing in. If this counts as proof, the app never signs up there again and calls him each time."""
    import account_step
    import site_accounts
    w = world()
    ctx = browser.new_context()
    ctx.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<!doctype html><title>Careers</title>" + SIGNED_OUT[name]))
    page = ctx.new_page()
    wall = f"https://{HOST}/login"
    page.goto(f"https://{HOST}/jobs")
    signed_in = account_step.signed_in_page(page)
    account_step.note_hand_sign_in(page, wall, lambda: True, wait_s=1)
    ctx.close()
    assert (signed_in, site_accounts.owner_managed(wall)) == (False, False), w.site_row()


# ---------------------------------------------------------------- STOP and expiry around the owner's own sign-in
def test_stop_while_he_signs_in_sends_nothing_and_the_next_run_goes_on(world, browser):
    w = world()
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD

    def signs_in_then_stop(page):
        w.site.owner_signs_in(page)
        w.stop_file.write_text("1")
    w.acts = [signs_in_then_stop, lambda page: w.site.owner_signs_in(page)]
    before = len(w.site.applications)
    t = w.apply(browser)
    assert len(w.site.applications) == before == 0
    assert t["state"] not in ("applied", "form_unconfirmed", "running") and t["result"].get("submission_attempted") is not True, t["result"]
    w.stop_file.unlink()
    assert_applied(w, w.apply(browser))
    assert list(w.site.s["accounts"].values()) == [OWN_PASSWORD]


def test_his_own_password_changed_after_the_app_made_the_account_asks_him_once(world, browser):
    """He reset the password of the account the app made. One refused try, then his window; never a second account, never a loop."""
    w = world()
    assert_applied(w, w.apply(browser))
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD
    w.site.s["sign_ins"].clear()
    w.acts = [lambda page: w.site.owner_signs_in(page)]
    t = w.apply(browser, 78)
    assert len([s for s in w.site.s["sign_ins"] if not s["good"]]) <= 1 and len(w.site.sign_ups) == 1
    assert w.windows() == ["login"]
    assert_applied(w, t, 78)


def test_a_new_try_minutes_after_a_crash_goes_on_with_its_own_sign_up(tmp_path, monkeypatch, browser):
    """The worker died after the account was made; the next run starts 5 minutes later, not hours later."""
    import os
    import subprocess
    import sys
    store, root = tmp_path / "site.json", tmp_path / "app"
    Site(store)
    dead = subprocess.run([sys.executable, accept_world.__file__, str(root), str(store), "registered"], capture_output=True, text=True, timeout=150,
                          env={**os.environ, "JOBHUB_SCHEDULER": "0", "JOBHUB_CAREEROPS": "0"})
    assert dead.returncode == 77, dead.stderr[-800:]
    w = World(monkeypatch, root, Site(store))
    w.hours_later(5 / 60)
    t = w.apply(browser)
    assert "another application" not in str(t["result"].get("reason")).lower(), t["result"].get("reason")
    assert_applied(w, t)
