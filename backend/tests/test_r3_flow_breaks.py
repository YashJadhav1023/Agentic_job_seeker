"""Round 3, hunter apply-flow: the line is cut, STOP is pressed, a file is refused, a second try meets the draft of the first one, and
one job's page must not harm the next job. Real Chromium, a local server, invented employers."""
import json

import pytest

import career_apply as ca
import core
import selected_apply as sa
from accept_forms_world import (CV, FORM_PAGE, JOB, PERSON, SEND, SITE, THANKS, TITLE, Owner, _Executor, _site, apply_link, browser, form, html,  # noqa: F401
                                is_not_sure, posting, profile, row, was_not_sent, was_sent, world)
from r3_flow_world import PHONE, SAVE, THREE, steps

FAILED = "say('Network error. Your answers could not be saved. Please try again.');"


def stop():
    (core.ROOT / "data" / "STOP").write_text("x")


def go_on():
    (core.ROOT / "data" / "STOP").unlink(missing_ok=True)


def employer(world, page, **save):  # noqa: F811
    return world.page(JOB, posting(apply_link())).page(FORM_PAGE, page).takes(SEND).page(SAVE, "{}", **save)


# ---------------------------------------------------------------- the line is cut, and then he tries again
@pytest.mark.parametrize("where", ["posting", "form", "script", "save", "save 500", "save 401", "upload"])
def test_the_line_is_cut_and_the_next_try_sends(world, where):  # noqa: F811
    upload = f"{SITE}/apply/4711/upload"
    page = steps(*THREE, save=SAVE, on_error=FAILED)
    if where == "upload":
        page = steps(*THREE, ready=f"const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => {{ b.disabled = true; fetch('{upload}', {{method: 'POST', body: 'x'}}).then(() => {{ b.disabled = false; }}).catch(() => {{ u.value = ''; b.disabled = false; say('The upload failed. Please try again.'); }}); }});")
    if where == "script":
        body = page[page.index("<script>") + 8:page.index("</script>")]
        world.page(f"{SITE}/app.js", body, cut=True, headers={"content-type": "text/javascript"})
        page = page.replace(body, "").replace("<script>", f"<script src='{SITE}/app.js'>")
    employer(world, page)
    world.page(upload, "{}")
    target = {"posting": JOB, "form": FORM_PAGE, "script": f"{SITE}/app.js", "upload": upload}.get(where, SAVE)
    route = world.routes[target]
    route.cut, route.status = "00" not in where and "401" not in where, {"save 500": 500, "save 401": 401}.get(where, 200)
    first = was_not_sent(world.go())
    route.cut, route.status = False, 200
    was_sent(world.go(again=first))


def test_the_line_is_cut_while_it_is_sent(world):  # noqa: F811
    employer(world, steps(*THREE)).takes(SEND, cut=True)
    is_not_sure(world.go())


def test_one_short_cut_while_a_step_is_saved(world):  # noqa: F811
    """The line comes back after a second and the site says: try again. One more press of Next saves the step."""
    times = []

    def save(req):
        times.append(1)
        return (500, "{}") if len(times) == 1 else "{}"
    employer(world, steps(*THREE, save=SAVE, on_error=FAILED)).page(SAVE, save)
    was_sent(world.go())


def test_the_session_is_over_at_the_second_step(world):  # noqa: F811
    over = "app.innerHTML = '<h2>Your session has expired</h2><p>Please start again.</p><a href=\"" + FORM_PAGE + "\">Start again</a>';"
    o = was_not_sent(employer(world, steps(*THREE, save=SAVE, on_error=over), status=401).go())
    assert "expired" in o.reason.lower() or "session" in o.reason.lower(), f"he is not told why it stopped\n{o}"


# ---------------------------------------------------------------- STOP
@pytest.mark.parametrize("where", ["posting", "form", "save", "upload", "asked"])
def test_stop_at_this_moment_sends_nothing(world, where):  # noqa: F811
    upload, page = f"{SITE}/apply/4711/upload", steps(*THREE, save=SAVE)

    def then(answer):
        def serve(req):
            stop()
            return answer
        return serve
    if where == "upload":
        page = steps(*THREE, ready=f"const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => fetch('{upload}', {{method: 'POST', body: 'x'}}));")
    if where == "asked":
        page = steps(PERSON + row("Codeword of your invitation letter", "code"), CV)
    employer(world, page)
    world.page(upload, then("{}"))
    if where == "posting":
        world.page(JOB, then(posting(apply_link())))
    if where == "form":
        world.page(FORM_PAGE, then(page))
    if where == "save":
        world.page(SAVE, then("{}"))

    def asked(options):
        stop()
        return "Blue river"
    o = was_not_sent(world.go(owner=Owner(("Codeword", asked))))
    go_on()
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, page).page(SAVE, "{}").page(upload, "{}")
    was_sent(world.go(again=o, owner=Owner(("Codeword", "Blue river"))))


def test_stop_while_the_application_is_on_its_way(world):  # noqa: F811
    """Submit was pressed: the truth is told, sent or not sure, never "not sent"."""
    def take(req):
        stop()
        return "{}"
    employer(world, steps(*THREE)).takes(SEND, take)
    o = world.go()
    go_on()
    assert o.state in ("sent", "not sure") and len(o.received) == 1, o


# ---------------------------------------------------------------- files
def test_a_site_that_takes_only_word_files(world):  # noqa: F811
    """His resume is a PDF: nothing is sent, and he is told that the site wants another kind of file."""
    only = row("Resume", "resume", 'type=file accept=".doc,.docx"')
    check = "const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => { if (!/docx?$/i.test(u.value)) { u.value = ''; say('Only .doc and .docx files are accepted.'); } });"
    o = was_not_sent(employer(world, steps(PERSON + only, ready=check)).go())
    assert ".doc" in o.reason or "word" in o.reason.lower(), f"he is not told what the site wants\n{o}"


def test_a_file_box_with_its_own_upload_button(world):  # noqa: F811
    """Choose the file, then press Upload; only then is the resume attached."""
    box = f'<div class=row id=zone><label for=f_resume>Resume *</label> <input id=f_resume name=resume type=file required> <button type=button id=up>Upload</button><span id=state></span></div>'
    ready = "let up = false; const u = f.querySelector('#up'); if (u) { u.onclick = () => { up = f.querySelector('[type=file]').files.length > 0; f.querySelector('#state').textContent = up ? ' attached' : ''; }; b.addEventListener('click', e => { if (!up) { e.stopImmediatePropagation(); e.preventDefault(); say('Press Upload to attach your resume.'); } }, true); }"
    was_sent(employer(world, steps(PERSON + box, ready=ready)).go())


def test_the_kind_of_document_is_asked_after_the_upload(world):  # noqa: F811
    ready = ("const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => { const d = document.createElement('div'); d.innerHTML = '<label for=kind>Document type *</label> <select id=kind name=kind required><option value=\"\">Select</option><option>Resume / CV</option><option>Cover letter</option><option>Certificate</option></select>'; u.after(d); });")
    was_sent(employer(world, steps(PERSON + CV, ready=ready)).go(), kind="Resume / CV")


def test_a_file_that_is_too_large_for_the_site(world):  # noqa: F811
    upload = f"{SITE}/apply/4711/upload"
    ready = f"const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => fetch('{upload}', {{method: 'POST', body: 'x'}}).then(r => {{ if (r.status === 413) {{ u.value = ''; say('The file is too large. The limit is 100 KB.'); }} }}));"
    employer(world, steps(PERSON + CV, ready=ready)).page(upload, "{}", status=413)
    o = was_not_sent(world.go())
    assert "large" in o.reason.lower() or "100 KB" in o.reason, f"he is not told why\n{o}"


@pytest.mark.parametrize("seconds", [4, 12, 25])
def test_an_upload_that_takes_its_time(world, seconds):  # noqa: F811
    upload = f"{SITE}/apply/4711/upload"
    ready = f"const u = f.querySelector('[type=file]'); if (u) u.addEventListener('change', () => {{ b.disabled = true; say('Uploading...'); fetch('{upload}', {{method: 'POST', body: 'x'}}).then(() => {{ b.disabled = false; say('Uploaded'); }}); }});"
    employer(world, steps(PERSON, CV, PHONE, ready=ready)).page(upload, "{}", delay=seconds)
    was_sent(world.go())


def test_a_cover_letter_file_he_does_not_have(world):  # noqa: F811
    o = was_not_sent(employer(world, steps(PERSON + CV + row("Cover letter", "letter", "type=file"))).go())
    assert "cover letter" in o.reason.lower(), o


# ---------------------------------------------------------------- the second try
@pytest.mark.parametrize("label", ["Continue application", "Resume your application", "Finish your application", "Complete your application", "Continue draft", "Edit application"])
def test_the_posting_offers_to_go_on_with_the_draft(world, label):  # noqa: F811
    """An earlier try was broken off at step 2. The site kept the draft and no longer says "Apply"."""
    world.page(JOB, posting(apply_link(text=label))).page(FORM_PAGE, steps(*THREE)).takes(SEND)
    was_sent(world.go())


def test_the_site_asks_whether_to_go_on_with_the_draft(world):  # noqa: F811
    ask = ("const d = document.createElement('div'); d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); d.style = 'position:fixed;inset:0;background:#fff;padding:60px;z-index:9';"
           "d.innerHTML = '<h3>You have an unfinished application</h3><button type=button>Continue</button> <button type=button>Start over</button>'; d.querySelectorAll('button').forEach(x => { x.onclick = () => d.remove(); }); document.body.append(d);")
    was_sent(employer(world, steps(*THREE, tail="").replace("show(0);\n</script>", "show(0);" + ask + "\n</script>")).go())


def test_the_draft_holds_old_answers(world):  # noqa: F811
    old = PHONE.replace("type=tel", 'type=tel value="+441632960000"')
    o = was_sent(employer(world, steps(PERSON, old, CV)).go())
    assert o.received[0]["phone"].replace(" ", "")[-10:] == "9812345670", o


def test_the_draft_already_holds_the_resume(world):  # noqa: F811
    """No file box any more: the resume of the first try is attached."""
    held = '<div class=row><b>Resume *</b> <span>nila-verran.pdf</span> <button type=button>Remove</button></div>'
    employer(world, steps(PERSON, held))
    o = world.go()
    assert o.state == "sent", o


def test_he_answers_the_open_question_and_tries_again(world):  # noqa: F811
    import form_qa
    employer(world, steps(PERSON, row("Codeword of your invitation letter", "code"), CV))
    first = was_not_sent(world.go())
    asked = [q for q in form_qa.pending() if "Codeword" in q["question"]]
    assert len(asked) == 1 and form_qa.save_answer(asked[0]["id"], "Blue river"), asked
    was_sent(world.go(again=first), code="Blue river")


# ---------------------------------------------------------------- words on an open posting
@pytest.mark.parametrize("text", [
    "If you have already applied, sign in to see your application.", "Have you already applied? Check the status of your application.",
    "Please do not apply again if you have already applied within the last 6 months.", "If you've already applied for another role, we use the same profile.",
    "Already applied to this job? Log in."])
def test_a_sentence_for_other_visitors_is_no_earlier_application(world, text):  # noqa: F811
    world.page(JOB, posting(apply_link() + f"<p>{text}</p>")).page(FORM_PAGE, html(form())).takes(SEND)
    was_sent(world.go())


@pytest.mark.parametrize("text", ["We accept applications until the position is filled.", "This vacancy stays open until the position has been filled.",
                                  "The posting will be removed once the position is filled.", "If this job is closed you can join our talent pool."])
def test_a_sentence_about_later_does_not_close_an_open_job(world, text):  # noqa: F811
    world.page(JOB, posting(apply_link() + f"<p>{text}</p>")).page(FORM_PAGE, html(form())).takes(SEND)
    was_sent(world.go())


@pytest.mark.parametrize("text,state", [("You have already applied for this job.", "already_applied"), ("This position has been filled.", "closed")])
def test_control_the_real_words_still_count(world, text, state):  # noqa: F811
    world.page(JOB, posting(f"<p>{text}</p>"))
    o = world.go()
    assert not o.received and (o.task_state == state or o.result.get("status") == state), o


# ---------------------------------------------------------------- several jobs, one browser
@pytest.mark.parametrize("first", ["beforeunload", "alert", "print", "popup", "endless"])
def test_the_page_of_one_job_does_not_harm_the_next_job(world, first):  # noqa: F811
    bad = {"beforeunload": "window.onbeforeunload = e => { e.preventDefault(); e.returnValue = 'x'; return 'x'; };", "alert": "setInterval(() => alert('Session expired'), 300);",
           "print": "setTimeout(() => window.print(), 200);", "popup": "window.open('/help'); window.open('/chat');", "endless": "setInterval(() => { document.body.append(document.createElement('p')); }, 1);"}[first]
    other = f"{SITE}/jobs/4712/data-engineer"
    world.page(other, posting("<p>Apply by post only.</p>" + f"<script>{bad}</script>", title="Data Engineer"))
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, html(form())).takes(SEND)
    ids = [world.job(other, title="Data Engineer"), world.job(JOB, title=TITLE)]
    world.profile["autopilot"]["career_apply_max_per_run"] = 10
    for jid in ids:
        sa.enqueue(world.profile, [jid], False)
    ctx = world.browser.new_context(ignore_https_errors=True, locale="en-IN")
    ctx.set_default_timeout(15000)
    executor = _Executor(world.profile)
    executor.context = ctx
    ca.make_user_asker = lambda profile, job: Owner()
    try:
        for call in world.spawned:
            sa.run(json.loads(call["argv"][2])["task_id"], profile=world.profile, execute=executor, emit=lambda *a, **k: None)
    finally:
        ctx.close()
    with core.db() as db:
        states = [r[0] for r in db.execute("SELECT state FROM application_tasks ORDER BY id")]
    assert states[1] == "applied" and len(world.received) == 1, (states, world.received)
