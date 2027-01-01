"""Round 3, hunter apply-flow: forms of several steps on employer sites. Many steps, review pages, slow saving, conditions, other
languages. Real Chromium, a local server, invented employers."""
import pytest

from accept_forms_world import (CV, FORM_PAGE, JOB, PERSON, SEND, SITE, THANKS, _site, apply_link, browser, html, posting,  # noqa: F401
                                profile, row, was_not_sent, was_sent, world)
from r3_flow_world import (AUTHORIZED, CITY, COMPANY_NOW, EMAIL, LINKEDIN, NAME, PHONE, RELOCATE, SAVE, SPONSOR, THREE, steps, yes_no)


def run(world, page, **kw):  # noqa: F811
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, page).takes(SEND).page(SAVE, "{}")
    return world.go(**kw)


# ---------------------------------------------------------------- how many steps
ONE_EACH = [NAME, EMAIL, PHONE, CITY, COMPANY_NOW, LINKEDIN, AUTHORIZED, SPONSOR, RELOCATE, row("Years of experience", "years"), row("Postal code", "zip"), CV]


@pytest.mark.parametrize("n", [3, 8, 10, 11, 12])
def test_one_question_on_every_step(world, n):  # noqa: F811
    was_sent(run(world, steps(*(ONE_EACH[:n - 1] + [CV] if n < 12 else ONE_EACH))), **({"email": None} if n < 3 else {}))


@pytest.mark.parametrize("heading", ["Step {n} of {all}", "{n} of {all}", "Question {n} of {all}", "Step {n}/{all}", "Step {n}"])
def test_the_progress_above_the_question_is_no_part_of_it(world, heading):  # noqa: F811
    """One question per step under "Step 2 of 4": name, email and phone are still his."""
    was_sent(run(world, steps(NAME, EMAIL, PHONE, CV, heading=heading)))


# ---------------------------------------------------------------- the page before the last one
@pytest.mark.parametrize("label", ["Review", "Review application", "Review and submit", "Review & Submit", "Save and review", "Preview application", "Review my application"])
def test_a_button_that_leads_to_the_review_page(world, label):  # noqa: F811
    """The review page shows the answers and has the real Submit."""
    was_sent(run(world, steps(PERSON + CV, "<h3>Check your answers</h3><p>Nila Verran</p>", go=label)))


def test_control_review_and_submit_that_really_sends(world):  # noqa: F811
    was_sent(run(world, steps(PERSON + CV, send="Review and submit")))


# ---------------------------------------------------------------- what the buttons are called
@pytest.mark.parametrize("go,send,lang", [
    ("Save and Continue to next step", "Submit application", "en"), ("Step 2", "Submit application", "en"), ("Next (2/3)", "Submit application", "en"),
    ("Continue application", "Submit application", "en"), ("Next", "Agree and submit", "en"), ("Next", "Submit & continue", "en"),
    ("Next", "Finalize application", "en"), ("Nächste Seite", "Jetzt Bewerbung absenden", "de"), ("Page suivante", "Déposer ma candidature", "fr"),
    ("Próxima", "Concluir candidatura", "pt"), ("Volgende stap", "Solliciteer nu", "nl"), ("Następny krok", "Wyślij CV", "pl"),
    ("次へ進む", "応募を完了する", "ja"), ("다음 단계", "최종 제출", "ko"), ("下一页", "确认提交", "zh")])
def test_a_button_by_another_name(world, go, send, lang):  # noqa: F811
    """The one enabled main button of the form leads on, whatever it is called."""
    was_sent(run(world, steps(*THREE, go=go, send=send, lang=lang)))


# ---------------------------------------------------------------- saving takes its time
@pytest.mark.parametrize("seconds", [1, 5, 9, 16])
def test_a_step_that_is_saved_slowly(world, seconds):  # noqa: F811
    """The button says "Saving..." and is switched off meanwhile."""
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, steps(*THREE, save=SAVE)).takes(SEND).page(SAVE, "{}", delay=seconds)
    was_sent(world.go())


def test_a_slow_step_without_any_sign(world):  # noqa: F811
    slow = steps(*THREE, save=SAVE).replace("b.disabled = true; const was = b.textContent; b.textContent = 'Saving...';", "const was = b.textContent;")
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, slow).takes(SEND).page(SAVE, "{}", delay=9)
    o = world.go()
    assert o.state != "not sure", f"only a step was saved, nothing was sent, and the job is blocked\n{o}"
    assert o.state == "sent" or o.can_retry, o


# ---------------------------------------------------------------- something lies over the next step
OK_BOX = ("const d = document.createElement('div'); d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); d.style = 'position:fixed;inset:0;background:#fff;padding:60px;z-index:9';"
          "d.innerHTML = '<p>%s</p><button type=button>%s</button>'; d.querySelector('button').onclick = () => d.remove(); document.body.append(d);")


@pytest.mark.parametrize("text,button", [("Your answers were saved.", "OK"), ("Your progress has been saved. You can continue now.", "Continue"), ("You will be signed out in 5 minutes.", "Stay signed in"),
                                         ("Your session is about to expire.", "Keep working")])
def test_a_message_over_the_next_step(world, text, button):  # noqa: F811
    was_sent(run(world, steps(*THREE, save=SAVE, after_save="if (n === 0) {" + OK_BOX % (text, button) + "}")))


# ---------------------------------------------------------------- conditions
def test_an_answer_leaves_a_step_out(world):  # noqa: F811
    visa = row("Visa type", "visa")
    o = was_sent(run(world, steps(PERSON, SPONSOR, visa, CV, follow="n === 1 && kept.sponsor === 'No' ? 3 : n + 1")), sponsor="No")
    assert "visa" not in o.received[0], o


def test_an_answer_adds_a_step(world):  # noqa: F811
    was_sent(run(world, steps(PERSON, RELOCATE, PHONE, CV, follow="n === 1 && kept.relocate !== 'Yes' ? 3 : n + 1")), relocate="Yes")


def test_an_answer_shows_a_required_box(world):  # noqa: F811
    part = RELOCATE + f'<div id=more hidden>{CITY.replace(" required", "")}</div>'
    was_sent(run(world, steps(PERSON, part, CV, ready="const m = f.querySelector('#more'); if (m) f.addEventListener('change', e => { if (e.target.name === 'relocate') { m.hidden = e.target.value !== 'Yes'; m.querySelector('input').required = !m.hidden; } });")),
             relocate="Yes", city="Pune")


def test_an_answer_shows_the_resume_box(world):  # noqa: F811
    how = '<div class=row><label for=how>How do you want to add your resume? *</label> <select id=how name=how required><option value="">Select</option><option>Upload a file</option><option>Build it online</option></select></div>'
    part = how + f'<div id=more hidden>{CV.replace(" required", "")}</div>'
    o = run(world, steps(PERSON, part, ready="const m = f.querySelector('#more'); if (m) f.addEventListener('change', e => { if (e.target.name === 'how') { m.hidden = e.target.value !== 'Upload a file'; m.querySelector('input').required = !m.hidden; } });"))
    assert o.state == "sent" or o.can_retry and not o.received, o


def test_an_answer_empties_an_earlier_one(world):  # noqa: F811
    """Choosing the country empties the phone above it, as many phone boxes do."""
    country = '<div class=row><label for=land>Country *</label> <select id=land name=land required><option value="">Select</option><option>India</option><option>Germany</option></select></div>'
    was_sent(run(world, steps(NAME + EMAIL + PHONE + country, CV, ready="const c = f.querySelector('#land'); if (c) c.addEventListener('change', () => { f.querySelector('[name=phone]').value = ''; });")), land="India")


def test_two_steps_that_look_the_same(world):  # noqa: F811
    """No heading, the same question for two different things: the second is not the first one again."""
    ask = lambda what, name: f"<p>{what}</p>" + yes_no("Do you agree to be contacted by email about this application?", name)  # noqa: E731
    o = run(world, steps(PERSON + CV, ask("Our team", "team"), ask("Our partner office", "office"), "<p>All done.</p>", heading=""))
    assert o.state == "sent" or o.can_retry and not o.received, o


# ---------------------------------------------------------------- every step is a page of the server
@pytest.mark.parametrize("progress", ["Your application", "Step {n} of 5"])
def test_five_pages_of_the_server(world, progress):  # noqa: F811
    parts = [NAME, EMAIL, PHONE, CITY]
    kept = {}
    for n, part in enumerate(parts):
        here = f"{SITE}/apply/4711/step{n + 1}"
        world.page(here, html(f"<h1>Platform Engineer</h1><h2>{progress.replace('{n}', str(n + 1))}</h2><form method=post action='{here}/save'>{part}<button type=submit>Save and continue</button></form>"))

        def save(req, n=n):
            from urllib.parse import parse_qsl
            kept.update(parse_qsl(req.body.decode()))
            return 200, f"<script>location.replace('{SITE}/apply/4711/step{n + 2}')</script>"
        world.page(f"{here}/save", save)
    world.page(f"{SITE}/apply/4711/step5", html(f"<h1>Platform Engineer</h1><h2>{progress.replace('{n}', '5')}</h2><form method=post enctype='multipart/form-data' action='{SEND}'>{CV}<button type=submit>Submit application</button></form>"))
    world.page(JOB, posting(apply_link(f"{SITE}/apply/4711/step1"))).takes(SEND, html(f"<h2>{THANKS}</h2>"))
    was_sent(world.go(), name=None, email=None)
    assert kept["name"] == "Nila Verran" and kept["email"] == "nila.verran@example.com", kept


# ---------------------------------------------------------------- long forms
def test_every_open_question_of_a_long_form_is_told_at_once(world):  # noqa: F811
    """Fifteen required questions nobody can know: he must see all of them, not twelve, and not one per try."""
    odd = [row(f"Codeword number {n} of your invitation letter", f"q{n}") for n in range(1, 16)]
    o = was_not_sent(run(world, steps(PERSON + "".join(odd) + CV)))
    told = [m for m in o.result.get("missing_fields") or [] if "Codeword" in str(m.get("label"))]
    assert len(told) == 15, (len(told), o)


def test_control_a_long_form_with_sixty_optional_boxes(world):  # noqa: F811
    was_sent(run(world, steps(PERSON + "".join(row(f"Remark {n}", f"r{n}", star="").replace(" required", "") for n in range(60)) + CV)))
