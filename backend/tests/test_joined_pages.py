"""What the join of the lanes added in the browser: windows and chats beside the form, password boxes that show their text, a
pay box that takes digits only, the page's own Apply above similar jobs. Invented people, companies and pages."""
import pytest

import career_apply_browser as cb
import career_apply_js as js
from reach_world import JOB, F, browser, isolated_form_environment, posting, world  # noqa: F401

FORM = """<form id=f novalidate onsubmit="event.preventDefault();fetch('/send',{method:'POST',body:new URLSearchParams(new FormData(f)).toString()}).then(()=>{document.body.innerHTML='<h2>Your application has been submitted.</h2>'})">
<label for=nm>Full name *</label><input id=nm name=name required><label for=em>Email *</label><input id=em type=email name=email required>%s
<label for=cv>Resume *</label><input id=cv type=file name=resume required><button type=submit>Submit application</button></form>"""


@pytest.fixture
def page(browser):  # noqa: F811
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    yield pg
    pg.close()


def names(page, body):
    page.set_content(f"<!doctype html><title>Engineer</title>{body}")
    return {d["name"] for d in page.evaluate(js.COLLECT_JS)}


CHAT = '<div class="live-chat-window" style="position:fixed;right:0;bottom:0"><p>How can we help?</p><textarea name=say aria-label="Type a message"></textarea><button type=button>Send</button></div>'


def test_a_chat_beside_a_form_is_set_aside_and_a_chat_alone_is_read(page):
    assert names(page, FORM % "" + CHAT) == {"name", "email", "resume"}
    assert "say" in names(page, CHAT)  # an application can be a chat: nothing else is there to fill


def test_a_box_named_chat_that_does_not_float_belongs_to_the_form(page):
    assert "handle" in names(page, FORM % '<div class="chat-box"><label>Chat handle<input name=handle></label></div>')


WINDOW = '<div role=dialog aria-modal=true aria-label="%s" style="position:fixed;inset:0;background:#fff"><h2>%s</h2><form><label>Email<input type=email name=win></label>%s<button>%s</button></form><button type=button aria-label=Close>x</button></div>'


@pytest.mark.parametrize("title,button", [("Newsletter", "Subscribe"), ("Get job alerts", "Sign me up"), ("Unser Newsletter", "Abonnieren")])
def test_a_window_that_wants_an_address_for_mails_is_set_aside(page, title, button):
    assert names(page, FORM % "" + WINDOW % (title, title, "", button)) == {"name", "email", "resume"}


@pytest.mark.parametrize("title,more,button", [("Apply for this job", "", "Continue"), ("Apply and get job alerts", "", "Continue"), ("Your details", "", "Next"),
                                               ("Newsletter team: your application", '<input type=file name=cv>', "Send")])
def test_a_window_of_the_application_stays_the_form(page, title, more, button):
    assert "win" in names(page, FORM % "" + WINDOW % (title, title, more, button))


@pytest.mark.parametrize("label", ["Password", "New password *", "Confirm new password *", "Re-enter password", "Passwort best\u00e4tigen", "Mot de passe", "Contrase\u00f1a (required)"])
def test_a_password_box_that_shows_its_text_is_a_password_box(page, label):
    page.set_content(f"<form><label>{label}<input name=pw></label></form>")
    page.evaluate(js.COLLECT_JS)
    assert page.locator("[name=pw]").get_attribute("type") == "password"


@pytest.mark.parametrize("label", ["Which password manager do you use?", "Have you built a password reset flow?", "Passport number", "Password policy experience in years"])
def test_a_question_about_passwords_stays_a_question(page, label):
    page.set_content(f"<form><label>{label}<input name=q></label></form>")
    page.evaluate(js.COLLECT_JS)
    assert page.locator("[name=q]").get_attribute("type") in (None, "text")


def test_a_pay_box_that_drops_letters_is_asked_once_for_a_number(world, F):  # noqa: F811
    """The profile's amount goes in with its currency. This box keeps the digits only, and a bare number is his to give."""
    box = '<label for=pay>Expected salary *</label><input id=pay name=pay required oninput="this.value=this.value.replace(/[^0-9]/g,\'\')">'
    asked = []

    def owner(question, options=(), image=None):
        asked.append(question)
        return "42000"
    mine = dict(F, expected_ctc=1800000, answer_rules={**(F.get("answer_rules") or {}), "salary_without_currency": True})
    r = world({JOB: posting(FORM % box), "https://careers.acme.com/send": "{}"}, facts=mine, ask_user=owner, job={"location": "Berlin, Germany"})
    assert len(asked) == 1 and "numbers only" in asked[0], (asked, r["reason"])
    assert r["status"] == "applied" and "pay=42000" in r["sends"][0][2] and "1800000" not in r["sends"][0][2], r


CARD = '<li><h3>{title}</h3><span class=job-location>{place}</span><a href="/jobs/{n}/apply">Apply now</a></li>'


def test_two_own_apply_buttons_beside_similar_jobs_are_not_guessed(world, F):  # noqa: F811
    """Two different Apply links outside of every card: nobody can say which one is this job's."""
    cards = CARD.format(title="DevOps Engineer", place="Berlin, Germany", n=9)
    r = world({JOB: posting(f'<a href="/form-a">Apply now</a><a href="/form-b">Apply now</a><ul>{cards}</ul>')}, facts=F)
    assert r["status"] == "no_form" and r["reason_code"] == "ambiguous_posting" and not r["submission_attempted"], r


def test_a_request_that_leaves_after_the_press_was_judged_still_counts_when_the_page_breaks(monkeypatch):
    """The step ends with an error (a time limit) after the press was called clean: what left since then decides."""
    class Traffic:
        def asks_to_apply(self, sockets=True):
            return True

        def silent(self, **k):
            return False
    marks = []

    def broken(ctx, page, job, res, check_title, drawer, mark, press):
        press.update(proof="silent", kind="entry", before="")
        raise TimeoutError("the time of this job is over")
    monkeypatch.setattr(cb, "_open_form", broken)
    monkeypatch.setattr("career_apply_blanks.traffic_of", lambda page: Traffic())
    res = {"submission_attempted": False}
    with pytest.raises(TimeoutError):
        cb._reach_form(None, None, {}, res, on_stage=marks.append)
    assert res["submission_attempted"] is True and marks == ["apply_click"]
