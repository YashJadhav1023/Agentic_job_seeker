"""Acceptance: accounts at employers, from the owner's side. He starts an application; the app makes the account by itself,
keeps the login, and needs him only for a human check, a code it cannot read, or an account he already has.
The employer, its pages and all wordings are invented (accept_world.py)."""
import re

import pytest

from accept_world import EMAIL, HOST, OWN_PASSWORD, Site, World, assert_applied, assert_one_account
from conftest import launch_chromium


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda **options: World(monkeypatch, tmp_path / "app", Site(tmp_path / "site.json", **options))


# ---------------------------------------------------------------- the first application at an employer
@pytest.mark.parametrize("options", [
    {"sign_up": "form"}, {"sign_up": "covered_button"}, {"sign_up": "late_button"}, {"sign_up": "link_button"},
    {"wall": "chooser"}, {"wall": "email_first"}, {"after": "home"},
], ids=lambda o: "_".join(o.values()))
def test_first_application_makes_the_account_reads_the_mailed_code_and_is_sent_without_me(world, browser, options):
    w = world(**options)
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1
    form = w.site.sign_ups[0]
    assert form["terms"] == "on" and form.get("news", "") == "" and len(form["pw"]) >= 12


@pytest.mark.parametrize("signs_in", [True, False], ids=["link_signs_me_in", "sign_in_needed_after_the_link"])
def test_first_application_follows_the_mailed_link_and_is_sent_without_me(world, browser, signs_in):
    w = world(mail="link", link_signs_in=signs_in)
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1


def test_first_application_works_where_no_mail_is_sent_at_all(world, browser):
    w = world(mail="")
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == []


@pytest.mark.parametrize("wall", ["login", "chooser", "email_first"])
def test_my_next_application_there_uses_the_saved_login_and_makes_no_second_account(world, browser, wall):
    w = world(wall=wall)
    assert_applied(w, w.apply(browser, 77))
    assert_applied(w, w.apply(browser, 78), 78)
    assert_one_account(w)
    assert len(w.site.sign_ups) == 1 and w.site.s["sign_ins"] == [{"email": EMAIL, "good": True}] and w.asked == []


@pytest.mark.parametrize("shown", [False, True], ids=["told_after_the_first_try", "written_on_the_page"])
@pytest.mark.parametrize("rule", ["no_symbols", "eight_to_twelve"])
def test_the_employers_password_rule_is_met_without_me(world, browser, rule, shown):
    w = world(rule=rule, rule_shown=shown)
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) <= 2


# ---------------------------------------------------------------- what only the owner can do
def test_if_my_email_already_has_an_account_i_am_asked_to_sign_in_and_the_application_goes_on(world, browser):
    w = world()
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD
    w.acts = [lambda page: w.site.owner_signs_in(page)]
    assert_applied(w, w.apply(browser))
    assert w.windows() == ["login"] and len(w.site.sign_ups) == 1
    assert w.site.s["accounts"] == {EMAIL: OWN_PASSWORD}


def test_if_i_do_not_come_nothing_is_sent_and_no_second_sign_up_is_tried_next_time(world, browser):
    w = world()
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD
    for number in (77, 78):
        t = w.apply(browser, number)
        assert t["state"] not in ("applied", "form_unconfirmed", "running") and t["result"]["submission_attempted"] is False
    assert len(w.site.sign_ups) == 1 and w.site.applications == [] and w.windows() == ["login", "login"]
    assert not [s for s in w.site.s["sign_ins"] if not s["good"]]  # my account is never locked by guesses


def test_a_code_that_never_arrives_by_mail_is_asked_once_and_the_application_goes_on(world, browser):
    w = world(mail_arrives=False)
    w.codes = [lambda: list(w.site.s["codes"])[-1]]
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert [a["kind"] for a in w.asked] == ["otp"]


def test_if_i_miss_the_code_the_next_run_uses_the_same_account(world, browser):
    w = world(mail_arrives=False)
    t = w.apply(browser)
    assert t["state"] != "applied" and t["result"]["submission_attempted"] is False and w.site.applications == []
    w.site.s["options"]["mail_arrives"] = True
    w.asked.clear()
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1


def test_a_human_check_is_mine_and_nothing_is_signed_up_before_i_did_it(world, browser):
    w = world(captcha=True)
    before = []

    def solve(page):
        before.append(len(w.site.sign_ups))
        next(iter(w.site.sessions.values()))["human"] = True
        page.evaluate("document.getElementById('human').remove()")
    w.acts = [solve]
    assert_applied(w, w.apply(browser))
    assert before == [0] and w.windows() == ["human_check"]
    assert_one_account(w)


# ---------------------------------------------------------------- the sign-up is step 1 of the form
@pytest.mark.parametrize("wall", ["step_one", "login"], ids=["behind_apply", "behind_create_an_account"])
def test_a_first_step_with_a_new_password_is_filled_like_any_form(world, browser, wall):
    w = world(sign_up="step_one", wall=wall)
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    first = w.site.sign_ups[0]
    assert w.asked == [] and len(w.site.sign_ups) == 1 and (first["first"], first["last"]) == ("Asha", "Rao") and first["phone"]


def test_after_such_a_first_step_my_next_application_there_signs_in(world, browser):
    w = world(sign_up="step_one", wall="step_one")
    assert_applied(w, w.apply(browser, 77))
    assert_applied(w, w.apply(browser, 78), 78)
    assert_one_account(w)
    assert w.asked == [] and len([s for s in w.site.sign_ups if s["email"] == EMAIL]) == 1


# ---------------------------------------------------------------- the window handed to the owner
def test_done_on_a_page_that_is_not_signed_in_is_not_shown_as_signed_in(world, browser):
    """He opened the first-time form in the window and tapped Done: that is no sign-in."""
    w = world(sign_up="step_one")
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD
    w.acts = [lambda page: page.goto(f"https://{HOST}/account/register") and None] * 4
    t = w.apply(browser)
    assert t["state"] != "applied" and t["result"]["submission_attempted"] is False and w.site.applications == []
    row = w.site_row()
    assert row is None or row["state"] != "signed_in" and not row["last_signed_in"], row


def test_an_old_wrong_record_that_i_signed_in_there_does_not_stop_the_sign_up(world, browser):
    import json
    import os

    import core
    w = world()
    f = core.SECRETS / "site_sessions.json"  # as the live version wrote it after a tap on Done
    now = core.now_iso()
    f.write_text(json.dumps({"sites": {HOST: {"state": "needs_sign_in", "last_signed_in": now, "last_checked": now, "source": "signed_in_by_you",
                                              "created": now, "company": "Nordwind"}}, "backfilled": now}))
    os.chmod(f, 0o600)
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1


def test_i_can_say_that_i_have_no_account_here_and_the_app_makes_one(world, browser):
    """The sign-up failed for a reason of the site, so he is asked to sign in; he never had an account there."""
    import remote_view
    if "create_account" not in getattr(remote_view, "FEATURES", ()):
        pytest.skip('not built yet: the sign-in window has no "create one for me" (remote_view command create_account)')
    w = world(down=True)

    def tap(page, rid, tick):
        w.site.s["options"]["down"] = False
        said.append(w.api().post(f"/api/v1/attention/{rid}/view/input", json={"type": "create_account"}))
        tick()
    said = []
    w.acts = [tap]
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert said[0].status_code == 200 and w.windows() == ["login"] and "no account" in w.asked[0]["reason"].lower()


# ---------------------------------------------------------------- sign-in through another site
def _elsewhere(w, page_html):
    from accept_world import ELSEWHERE
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD
    w.site.pages[ELSEWHERE] = lambda me, u: page_html
    return lambda page: page.goto(f"https://{ELSEWHERE}/start") and None


def test_sign_in_through_another_site_is_waited_for_and_the_application_goes_on(world, browser):
    w = world(sign_in_elsewhere=True)
    act = _elsewhere(w, f"<h1>Wolkenpass</h1><p>One moment</p><script>setTimeout(() => location.replace('https://{HOST}/account/elsewhere-done'), 2500)</script>")
    w.acts = [act]  # Done while the other site is still working
    assert_applied(w, w.apply(browser))
    assert len(w.site.sign_ups) <= 1


def test_done_too_early_at_another_site_leaves_me_the_window_to_finish(world, browser):
    w = world(sign_in_elsewhere=True)
    act = _elsewhere(w, "<h1>Wolkenpass</h1><p>Choose how to go on</p>")
    w.acts = [act, lambda page: page.goto(f"https://{HOST}/account/elsewhere-done") and page.wait_for_url("**/apply/*")]
    assert_applied(w, w.apply(browser))
    assert w.windows() == ["login", "login"]


def test_a_sign_in_that_never_comes_back_is_said_plainly_and_nothing_is_sent(world, browser):
    w = world(sign_in_elsewhere=True)
    act = _elsewhere(w, "<h1>Wolkenpass</h1><p>Choose how to go on</p>")
    w.acts = [act] * 6
    t = w.apply(browser)
    said = t["result"]["reason"].lower()
    assert t["state"] not in ("applied", "form_unconfirmed") and t["result"]["submission_attempted"] is False and w.site.applications == []
    assert "unverified" not in said, said
    assert "wolkenpass" in said or re.search(r"(?:not|never) (?:yet )?(?:finished|returned|come back|came back|return)", said), said
    row = w.site_row()
    assert row is None or row["state"] != "signed_in", row


# ---------------------------------------------------------------- the resume comes before the sign-up
AV = "https://nordwind.avature.net/en_US/careers/"
AV_JOB = AV + "JobDetail/Platform-Engineer/4711"


def _resume_first(w, on_file, more=""):
    """Posting -> sign-in page -> resume chooser -> first step with a new password -> application form."""
    seen = {"steps": [], "sent": []}
    head = "<h1>Platform Engineer</h1><p>Nordwind, Pune, India</p>"
    chooser = head + f"""<p>First time here?</p><a class=uploadResumeTriggerFile id=methodButton--file href="javascript:void 0">From device</a>
<form id=manualRegisterMethodsForm><input id=resumeFile type=file hidden onchange="{on_file}"></form><p id=say role=alert></p>{more}
<form id=submitForm onsubmit="return false"><input name=username><input type=password><button>Log in</button></form>"""
    first = head + """<h2>Your information</h2><form method=post action="ApplicationForm?jobId=4711"><label>New password *<input name=pw type=password required></label>
<label>Confirm new password *<input name=pw2 type=password required></label><label>First name *<input name=first required></label>
<label>Last name *<input name=last required></label><label>Email *<input name=email type=email required></label>
<label>Phone *<input name=phone type=tel required></label><label>Resume<input name=resume type=file></label><button>Continue</button></form>"""
    last = "<header><button type=button>Sign out</button></header>" + head + """<form method=post action="Done?jobId=4711">
<label>Current company *<input name=company required></label><label>Email *<input name=email type=email required></label><label>Phone *<input name=phone type=tel required></label>
<button>Submit application</button></form>"""

    def answer(route):
        from urllib.parse import parse_qs, urlsplit
        u, data = urlsplit(route.request.url), {k: v[0] for k, v in parse_qs(route.request.post_data or "").items()}
        step = u.path.rpartition("/")[2] if "JobDetail" not in u.path else "JobDetail"
        body = {"JobDetail": head + f"<a href='{AV}Login?jobId=4711'>Apply now</a>", "ApplicationMethods": chooser, "YourInformation": first,
                "Login": head + f"<form onsubmit='return false'><label>Email<input name=username></label><label>Password<input type=password></label><button>Log in</button></form><a href='{AV}ApplicationMethods?jobId=4711'>Create an account</a>",
                "ApplicationForm": last, "Done": "<h1>Thank you for applying</h1><p>Your application has been submitted.</p>"}.get(step, "")
        if u.hostname != "nordwind.avature.net" or parse_qs(u.query).get("jobId") not in (["4711"], None):
            body = ""
        if body:
            seen["steps"].append(step)
        if data:
            seen["sent"].append((step, data))
        route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html><title>Nordwind</title>" + body)
    return seen, answer


def _apply_resume_first(w, browser, answer):
    with browser.new_context() as ctx:
        ctx.set_default_timeout(8000)
        ctx.route("**/*", answer)
        return w.apply_one(ctx, {"id": 4711, "url": AV_JOB, "title": "Platform Engineer", "company": "Nordwind", "location": "Pune, India"})


def test_a_slow_resume_step_is_waited_for_and_the_application_is_sent(world, browser):
    w = world()
    seen, answer = _resume_first(w, "setTimeout(() => location.href='YourInformation?jobId=4711', 13000)")
    res = _apply_resume_first(w, browser, answer)
    assert res["status"] == "applied", (res["status"], res["reason"], seen["steps"])
    assert [s for s, _ in seen["sent"]] == ["ApplicationForm", "Done"] and w.asked == []


def test_a_resume_step_that_does_not_move_uses_upload_later_and_attaches_my_resume_there(world, browser):
    w = world()
    seen, answer = _resume_first(w, "", more="<p>No file at hand?</p><a href='YourInformation?jobId=4711'>Go on without a resume and add it later</a>")
    res = _apply_resume_first(w, browser, answer)
    assert res["status"] == "applied", (res["status"], res["reason"], seen["steps"])
    assert seen["sent"][0][1].get("resume") == "resume.pdf" and seen["sent"][0][1]["pw"] == seen["sent"][0][1]["pw2"]


def test_a_resume_step_that_ends_the_run_leaves_a_picture_and_says_nothing_was_sent(world, browser):
    from pathlib import Path
    w = world()
    seen, answer = _resume_first(w, "document.getElementById('say').textContent='This file could not be read.'")
    res = _apply_resume_first(w, browser, answer)
    assert res["status"] not in ("applied", "unconfirmed") and res["submission_attempted"] is False and seen["sent"] == []
    assert res["screenshot"] and any(p.name == Path(res["screenshot"]).name for p in (w.root / "shots").rglob("*")), res["screenshot"]
