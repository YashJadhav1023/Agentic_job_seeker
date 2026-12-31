"""Item 1, acceptance: a press of Apply is judged by what it did. An Apply that only opens or shows something sent nothing, and the
job stays open for another try; an Apply that can have sent something is never called "not sent".
Invented employers, local server. "Signed in" = the employer knows the owner by a cookie, so one press can be an application."""
import pytest

from accept_forms_world import (FORM_PAGE, JOB, PLACE, SITE, THANKS, TITLE, _site, apply_button, apply_link, browser, form, html, is_not_sure, posting,  # noqa: F401
                                profile, was_not_sent, was_sent, world)

ONE_CLICK = f"{SITE}/api/one-click"
KNOWN = "visitor=nila"


# ---------------------------------------------------------------- Apply that sends nothing
@pytest.mark.parametrize("to_page", [True, False], ids=["link", "button"])
def test_an_apply_that_opens_a_page_about_how_to_apply(world, to_page):  # noqa: F811
    to = f"{SITE}/how-we-hire"
    world.page(JOB, posting(apply_link(to) if to_page else apply_button(f"location.href='{to}'"))).page(to, html("<h1>How we hire</h1><p>We read every letter and call you for a first talk.</p>", title="How we hire"))
    was_not_sent(world.go(), typed={})


def test_an_apply_that_does_nothing(world):  # noqa: F811
    world.page(JOB, posting(apply_button("")))
    was_not_sent(world.go(), typed={})


def test_an_apply_that_shows_a_postal_address(world):  # noqa: F811
    world.page(JOB, posting(apply_button("document.getElementById('how').hidden=false") + "<p id=how hidden>Please bring your papers to our office in person.</p>"))
    was_not_sent(world.go(), typed={})


@pytest.mark.parametrize("beacon", ["navigator.sendBeacon('/metrics', 'event=cta_click')", "fetch('/metrics', {method: 'POST', body: JSON.stringify({event: 'cta_click', page: 'job'})})"], ids=["beacon", "fetch"])
def test_an_apply_that_is_only_counted_for_statistics(world, beacon):  # noqa: F811
    world.page(JOB, posting(f"<script>window.count = () => {beacon}</script>" + apply_button("count()"))).page(f"{SITE}/metrics", "{}")
    o = was_not_sent(world.go(), typed={})
    assert world.asked_for("/metrics", "POST"), o


def test_an_apply_that_asks_him_to_sign_in(world):  # noqa: F811
    wall = html("<h1>Sign in to apply</h1><form><label>Email <input type=email name=login_mail></label><label>Password <input type=password name=login_word></label><button>Sign in</button></form>", title="Sign in")
    world.page(JOB, posting(apply_button(f"location.href='{SITE}/signin'"))).page(f"{SITE}/signin", wall)
    o = was_not_sent(world.go(), typed={})
    assert o.task_state in ("login_required", "needs_review"), o


def test_an_apply_that_shows_a_human_check(world):  # noqa: F811
    world.page(JOB, posting(apply_button(f"location.href='{SITE}/check'"))).page(f"{SITE}/check", html("<h1>Please verify you are human</h1><p>Complete the security check to continue.</p>", title="Just a moment"))
    was_not_sent(world.go(), typed={})


def test_an_apply_by_mail_is_told_as_such_and_not_as_maybe_sent(world):  # noqa: F811
    world.page(JOB, posting(apply_link("mailto:jobs@quillmoor.com")))
    was_not_sent(world.go(), typed={})


def test_an_apply_that_leads_to_a_page_that_is_gone(world):  # noqa: F811
    world.page(JOB, posting(apply_button(f"location.href='{SITE}/apply/old'"))).page(f"{SITE}/apply/old", "<h1>Page not found</h1>", status=404)
    was_not_sent(world.go(), typed={})


def test_an_apply_whose_page_is_down(world):  # noqa: F811
    world.page(JOB, posting(apply_button(f"location.href='{FORM_PAGE}'"))).page(FORM_PAGE, "<h1>Service unavailable</h1>", status=503)
    was_not_sent(world.go(), typed={})


def test_a_job_whose_apply_did_nothing_can_be_sent_later(world):  # noqa: F811
    world.page(JOB, posting(apply_button("")))
    first = was_not_sent(world.go(), typed={})
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, posting(form())).takes()
    was_sent(world.go(again=first))


# ---------------------------------------------------------------- Apply that sends at once, for a visitor the employer knows
def one_click(after):
    return posting(apply_button(f"this.disabled=true;fetch('/api/one-click',{{method:'POST',body:JSON.stringify({{job:4711}})}}).then(r=>{{{after}}})"))


def test_an_apply_that_sends_at_once_and_says_so_is_sent(world):  # noqa: F811
    world.signed_in_visitor()
    world.page(JOB, one_click(f"document.getElementById('done').textContent='{THANKS}'").replace("</main>", "<p id=done></p></main>")).takes(ONE_CLICK, cookie=KNOWN)
    o = world.go()
    assert o.state == "sent" and len(o.received) == 1 and o.received[0]["job"] == 4711, o


@pytest.mark.parametrize("after", ["", "document.querySelector('.btn').textContent='Applied'", "document.getElementById('done').textContent='See you soon.'"], ids=["silent", "button_says_applied", "vague"])
def test_an_apply_that_sends_at_once_without_saying_so_is_not_sure(world, after):  # noqa: F811
    world.signed_in_visitor()
    world.page(JOB, one_click(after).replace("</main>", "<p id=done></p></main>")).takes(ONE_CLICK, cookie=KNOWN)
    o = world.go()
    assert o.state in ("not sure", "sent") and len(o.received) == 1 and not o.can_retry, o


@pytest.mark.parametrize("how", [{"status": 500}, {"cut": True}, {"delay": 30}], ids=["error", "cut", "no_answer"])
def test_an_apply_that_sent_at_once_and_failed_is_not_sure(world, how):  # noqa: F811
    world.signed_in_visitor()
    world.page(JOB, one_click("")).takes(ONE_CLICK, cookie=KNOWN, **how)
    is_not_sure(world.go())


# ---------------------------------------------------------------- "Apply on company site" of a job board
BOARD = "https://www.naukri.com/job-listings-platform-engineer-quillmoor-pune-4-to-8-years-311226004711"
OFFSITE = "Apply on company site"


def board(world, script, text=OFFSITE):  # noqa: F811
    world.cookies.append({"name": "nauk_at", "value": "x", "url": "https://www.naukri.com/"})
    world.page(BOARD, posting(apply_button(script, text=text), title=TITLE))
    return world.go(BOARD, source="naukri")


COUNTER = "https://www.google-analytics.com/collect"


def employer_behind_the_board(world):  # noqa: F811
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, posting(form())).takes()


@pytest.mark.parametrize("more", ["", f";fetch('{COUNTER}',{{method:'POST',mode:'no-cors',body:'en=cta_click'}})"], ids=["plain", "with_a_statistics_service"])
def test_a_board_that_opens_the_employers_page_leads_to_one_application_there(world, more):  # noqa: F811
    employer_behind_the_board(world)
    world.page(COUNTER, "{}")
    was_sent(board(world, f"window.open('{JOB}'){more}"))


def test_a_board_that_also_told_itself_something_is_never_called_not_sent(world):  # noqa: F811
    """The board knows him and got a request nobody can explain: one application at the employer, or not sure."""
    employer_behind_the_board(world)
    world.page("https://www.naukri.com/note", "{}")
    o = board(world, f"window.open('{JOB}');fetch('/note',{{method:'POST',body:'event=cta_click'}})")
    assert o.state == "sent" and len(o.received) == 1 or o.state == "not sure" and not o.received and not o.can_retry, o


def test_a_board_whose_button_opens_nothing_sent_nothing(world):  # noqa: F811
    was_not_sent(board(world, ""), typed={})


def test_a_board_that_opens_another_board_sent_nothing(world):  # noqa: F811
    to = "https://www.find-any-role.net/jobs/77"
    world.page(to, posting("<p>Read more</p>"))
    was_not_sent(board(world, f"window.open('{to}')"), typed={})


def test_a_board_that_took_the_application_itself_and_stays_silent_is_not_sure(world):  # noqa: F811
    world.takes("https://www.naukri.com/api/apply", cookie="nauk_at")
    is_not_sure(board(world, "fetch('/api/apply',{method:'POST',body:JSON.stringify({job:4711})})"))


def test_a_boards_own_apply_that_says_applied_is_sent(world):  # noqa: F811
    world.takes("https://www.naukri.com/api/apply", cookie="nauk_at")
    o = board(world, f"fetch('/api/apply',{{method:'POST',body:'{{}}'}}).then(()=>{{document.body.innerHTML='<h2>You have successfully applied to {TITLE}</h2>'}})", text="Apply")
    assert o.state == "sent" and len(o.received) == 1, o
