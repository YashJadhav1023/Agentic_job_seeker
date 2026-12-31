"""Items 1 and 21, acceptance: what the owner is told after Submit. The site's own refusal is reported in the site's own words, a short
thank-you page is believed only as far as it goes, and whatever the employer may have received is never sent again.
Invented employer, local server; the server counts, never the page."""
import pytest

from accept_forms_world import JOB, SITE, THANKS, Owner, _site, apply_button, browser, form, html, is_not_sure, posting, profile, row, was_not_sent, was_sent, world  # noqa: F401

PANEL = '<aside id=panel role=dialog aria-label="Quick apply"><h2>Quick apply</h2>%s</aside>'


def panel(before, **kw):
    """The form stands in a panel that is open before Submit; before: what the page does instead of sending."""
    return posting(PANEL % form(before=before + "; return;", **kw))


# ---------------------------------------------------------------- the site refuses in the form itself, before anything was sent
REFUSALS = {
    "closed": "Your application could not be sent. This vacancy may have closed a moment ago.",
    "closed_plain": "Sorry, this vacancy is closed.",
    "limit": "You have reached the maximum number of applications for this month.",
    "not_possible": "We were unable to submit your application.",
    "de": "Ihre Bewerbung konnte nicht gesendet werden.",
    "es": "No se pudo enviar tu solicitud.",
    "fr": "Votre candidature n'a pas pu être envoyée.",
}


@pytest.mark.parametrize("name", REFUSALS)
@pytest.mark.parametrize("wait", [0, 1500], ids=["at_once", "after_a_moment"])
def test_the_sites_refusal_in_the_open_panel_is_told_in_its_own_words(world, name, wait):  # noqa: F811
    says = REFUSALS[name]
    world.page(JOB, panel(f'b.disabled = true; setTimeout(() => {{ b.disabled = false; say("{says}"); }}, {wait})')).takes()
    o = was_not_sent(world.go())
    assert says.rstrip(".").split(". ")[0].casefold() in o.reason.casefold(), f"the owner is not told what the site said\n{o}"
    assert o.code != "second_confirmation" and "the site asked" not in o.reason, f"a refusal is called a question\n{o}"
    assert o.typed.get("name") and o.typed.get("email"), o


def test_the_sites_refusal_on_a_plain_page_is_told_in_its_own_words(world):  # noqa: F811
    world.page(JOB, posting(form(before=f'say("{REFUSALS["closed"]}"); return;'))).takes()
    o = was_not_sent(world.go())
    assert "could not be sent" in o.reason, o


def test_the_server_says_the_job_is_closed_before_the_form_is_sent(world):  # noqa: F811
    """The page asks its server whether the job is still open, and only then would send. A request left after Submit, so "not sure"
    is allowed; what the site said has to be told."""
    ask = f"fetch('{SITE}/api/jobs/4711/open').then(r => r.json()).then(j => {{ if (!j.open) say('This vacancy closed while you were applying.'); }}); return;"
    world.page(JOB, posting(PANEL % form(before=ask))).takes().page(f"{SITE}/api/jobs/4711/open", '{"open": false}', delay=1)
    o = world.go()
    assert o.state in ("not sent", "not sure") and o.received == [], o
    assert "closed while you were applying" in o.reason, o


@pytest.mark.parametrize("status", [409, 500, 503], ids=str)
def test_a_refusal_after_the_form_left_is_never_called_sent_and_never_pressed_again(world, status):  # noqa: F811
    world.page(JOB, posting(PANEL % form(then="say('Your application could not be sent.')"))).takes(status=status, reply='{"error": "no"}')
    o = world.go()
    assert o.state in ("not sure", "not sent") and len(o.received) == 1, o
    assert "could not be sent" in o.reason and o.code != "second_confirmation", f"the owner is not told what the site said\n{o}"


def test_a_real_question_after_submit_stays_a_question_and_is_not_answered_for_him(world):  # noqa: F811
    ask = ("const d=document.createElement('div');d.setAttribute('role','dialog');d.innerHTML='<p>Are you sure you want to submit your application?</p><button type=button id=yes>Yes, submit</button>';"
           "document.body.append(d);document.getElementById('yes').onclick=()=>fetch('/apply/4711/send',{method:'POST',body:new FormData(f)}); return;")
    world.page(JOB, posting(form(before=ask))).takes()
    o = was_not_sent(world.go())
    assert "Are you sure" in o.reason, o


def test_submit_that_does_nothing_is_never_called_sent(world):  # noqa: F811
    world.page(JOB, posting(form(before="return;"))).takes()
    o = world.go()
    assert o.state in ("not sent", "not sure") and not o.received, o


def test_a_refused_field_is_asked_and_the_application_arrives_once(world):  # noqa: F811
    """The page refuses one answer of the owner; nothing left the browser. His new answer is used in the same form."""
    check = "if (!/^[A-Z]{2}\\d{4}$/.test(f.elements.badge.value)) { say('Referral code: please enter two letters and four digits.'); f.elements.badge.setAttribute('aria-invalid', 'true'); return; }"
    world.page(JOB, posting(form(extra=row("Referral code", "badge"), before=check))).takes()
    answers = iter(["QM12", "QM1234"])
    o = world.go(owner=Owner(("Referral code", lambda options: next(answers, None))))
    assert o.state == "not sent" and "Referral code" in o.reason or was_sent(o, badge="QM1234"), o


# ---------------------------------------------------------------- the page after Submit
@pytest.mark.parametrize("says", ["Application received", "Thanks for applying!", "Thank you for your application.", "Your application has been received. Reference QM-88.",
                                  "Vielen Dank für Ihre Bewerbung!", "Merci pour votre candidature.", "¡Gracias por postularte!", "Obrigado pela sua candidatura!", "Grazie per la tua candidatura!"])
def test_a_short_clear_thank_you_counts_as_sent(world, says):  # noqa: F811
    world.page(JOB, posting(form(native=True))).takes(reply=html(f"<h2>{says}</h2>", title="Quillmoor"))
    was_sent(world.go())


@pytest.mark.parametrize("says", ["Thank you!", "Done.", "OK", "Danke!", "We will be in touch."])
def test_a_thank_you_page_that_says_too_little_is_never_not_sent(world, says):  # noqa: F811
    """The employer has it. Told as sent or as not sure, but never as not sent, or it would go out twice."""
    world.page(JOB, posting(form(native=True))).takes(reply=html(f"<p>{says}</p>", title="Quillmoor"))
    o = world.go()
    assert o.state in ("sent", "not sure") and len(o.received) == 1 and not o.can_retry, o


def test_an_empty_page_after_submit_is_not_sure(world):  # noqa: F811
    world.page(JOB, posting(form(native=True))).takes(reply=html("", title="Quillmoor"))
    is_not_sure(world.go())


def test_thanks_inside_the_open_panel_count_as_sent(world):  # noqa: F811
    world.page(JOB, posting(PANEL % form(then=f"document.getElementById('panel').innerHTML = '<h2>{THANKS}</h2>'"))).takes()
    was_sent(world.go())


def test_thanks_on_the_page_without_anything_sent_are_not_believed(world):  # noqa: F811
    world.page(JOB, posting(form(before=f"say('{THANKS}'); return;"))).takes()
    o = world.go()
    assert o.state != "sent" and not o.received, o


# ---------------------------------------------------------------- slow and failing servers, late errors
def test_a_server_that_needs_six_seconds_is_waited_for(world):  # noqa: F811
    world.page(JOB, posting(form(before="b.disabled = true; b.textContent = 'Sending...';"))).takes(delay=6)
    was_sent(world.go())


def test_a_server_that_does_not_answer_is_not_sure_and_not_pressed_again(world):  # noqa: F811
    world.page(JOB, posting(form(before="b.disabled = true; b.textContent = 'Sending...';"))).takes(delay=40)
    is_not_sure(world.go())


def test_a_line_that_is_cut_after_the_form_arrived_is_not_sure(world):  # noqa: F811
    world.page(JOB, posting(form(err="say('Network problem.')"))).takes(cut=True)
    is_not_sure(world.go())


def test_thanks_that_come_before_the_servers_error_are_not_believed(world):  # noqa: F811
    early = f"say('{THANKS}');"
    world.page(JOB, posting(form(before=early, then="if (!r.ok) say('Something went wrong. Please try again.')"))).takes(status=500, reply="{}", delay=1.5)
    o = world.go()
    assert o.state != "sent" and len(o.received) == 1, o


def test_thanks_that_turn_into_an_error_are_not_believed(world):  # noqa: F811
    then = f"say('{THANKS}'); setTimeout(() => say('Something went wrong. Please try again.'), 300);"
    world.page(JOB, posting(form(then=then))).takes(status=500, reply="{}")
    o = world.go()
    assert o.state != "sent" and len(o.received) == 1, o


def test_too_many_requests_is_not_answered_with_another_press(world):  # noqa: F811
    world.page(JOB, posting(form(then="say('Too many requests. Please wait.')"))).takes(status=429, reply="{}")
    o = world.go()
    assert o.state in ("not sure", "not sent") and len(o.received) == 1, o


@pytest.mark.parametrize("status", [500, 503], ids=str)
def test_a_job_page_that_is_down_stays_open_for_another_try(world, status):  # noqa: F811
    world.page(JOB, "<h1>Service unavailable</h1>", status=status)
    was_not_sent(world.go(), typed={})


def test_a_job_page_that_was_down_is_applied_to_later(world):  # noqa: F811
    world.page(JOB, "<h1>Service unavailable</h1>", status=503)
    first = was_not_sent(world.go(), typed={})
    world.page(JOB, posting(form())).takes()
    was_sent(world.go(again=first))


def test_an_uncertain_application_is_not_started_again(world):  # noqa: F811
    import selected_apply
    world.page(JOB, posting(form())).takes(cut=True)
    first = is_not_sure(world.go())
    again = selected_apply.enqueue(world.profile, [first.job_id], False)
    assert not again.get("jobs") and again["skipped"][0]["reason"], again
    assert len(world.received) == 1
