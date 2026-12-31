"""Attacks on the browser flow: make it send twice, send an incomplete form, call something sent that was not, press the
wrong button, or take the wrong file. Every page is local and every person invented; what the loopback server received is
compared with what the bot says."""
import pytest

import career_apply_browser as cb
import career_apply_upload as up
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_flow_old_resume import REMOVE, YES, body, slot
from test_flow_sent_or_not import SEND, browser, page, site  # noqa: F401
from test_flow_steps import steps

STRONG = "Thank you! Your application has been submitted."
DONE = f"{SEND}.then(() => ok('{STRONG}'));"
BADGE = '<label for=bn>Badge number</label><input id=bn name=badge>'
BADGE_REPLY = {"ask_user": lambda *a, **k: "B-77"}


def once(r):
    """The application left the browser at most once."""
    assert len(r["sends"]) <= 1, r["seen"]
    return r


def unsure(r):
    assert once(r)["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"] and r["reason"], r


def unsent(r, status=None):
    assert r["sends"] == [] and not r["submission_attempted"] and not r["submission_confirmed"] and r["reason"], r
    assert r["status"] == status if status else r["status"] not in ("applied", "unconfirmed"), r


def applied(r):
    assert r["status"] == "applied" and r["submission_confirmed"] and len(r["sends"]) == 1, r


def drafts(r):
    return [s for s in r["seen"] if s[1] == "/draft"]


# ---------------------------------------------------------------- "applied" without proof
@pytest.mark.parametrize("text", [
    "Make sure your application is complete.",
    "Please check that your application is complete.",
    "We can only read it when your application is complete.",
    "Your application is complete at 60%",
    "Application completed: 2 of 5 sections",
    "Application submitted: No",
    "Hi! You will see Application submitted in your profile. Can I help you?",
    "Have you successfully applied before?",
    "To be considered, your application is received by post only.",
    "Thank you for your application! Unfortunately an error occurred, please try again.",
    "Thank you for applying! Please correct the marked fields.",
    "Your application was submitted with errors and could not be processed.",
])
@pytest.mark.parametrize("sent", [False, True], ids=["no_request", "request"])
def test_words_beside_the_open_form_are_no_confirmation(site, text, sent):  # noqa: F811
    r = site(page((SEND + ";" if sent else "") + f"setTimeout(() => {{ $('err').textContent = '{text}'; }}, 200);"))
    assert once(r)["status"] != "applied" and not r["submission_confirmed"], r
    assert r["reason"], r


@pytest.mark.parametrize("text", [STRONG, "You have successfully applied.", "Application submitted"])
def test_a_confirmation_that_nothing_backs_is_not_applied(site, text):  # noqa: F811
    # The form still stands there, complete, and no request left the browser: a chat window or a demo wrote this.
    unsure(site(page(f"$('err').textContent = '{text}';")))


@pytest.mark.parametrize("status", [400, 403, 422, 500, 503])
def test_a_confirmation_drawn_although_the_server_refused_is_not_applied(site, status):  # noqa: F811
    unsure(site(page(DONE), {"/send": (status, "no", 0)}))


def test_a_confirmation_beside_the_form_after_a_taken_request_is_applied(site):  # noqa: F811
    applied(site(page(f"{SEND}.then(() => {{ $('err').textContent = '{STRONG}'; }});")))


def test_an_error_page_after_the_press_is_not_applied(site):  # noqa: F811
    unsure(site(page("f.action = '/send'; f.method = 'post'; f.submit();"), {"/send": (500, "<h1>Internal server error</h1>", 0)}))


def test_only_a_thank_you_is_not_applied(site):  # noqa: F811
    unsure(site(page(f"{SEND}.then(() => ok('Thank you!'));")))


def test_a_confirmation_for_another_job_that_was_there_before_is_not_applied(site):  # noqa: F811
    r = site(page(SEND + ";").replace("<form id=f", f"<p>Data Analyst: {STRONG}</p><form id=f"))
    assert r["status"] != "applied" and len(r["sends"]) <= 1, r


# ---------------------------------------------------------------- the confirmation in other places
def test_the_confirmation_in_an_alert_box_counts(site):  # noqa: F811
    applied(site(page(f"{SEND}.then(() => alert('{STRONG}'));")))


def test_an_error_in_an_alert_box_is_the_reason(site):  # noqa: F811
    r = site(page("alert('Please attach your portfolio before you apply.');"))
    assert r["status"] != "applied" and r["sends"] == [] and "portfolio" in r["reason"], r


def test_the_confirmation_in_a_new_tab_counts(site):  # noqa: F811
    applied(site(page("f.action = '/send'; f.method = 'post'; f.target = '_blank'; f.submit();"), {"/send": (200, f"<h1>{STRONG}</h1>", 0)}))


def test_a_new_tab_without_a_confirmation_is_unknown(site):  # noqa: F811
    unsure(site(page(f"{SEND}; window.open('/news.html');"), {"/news.html": (200, "<h1>Follow our news</h1>", 0)}))


@pytest.mark.parametrize("code", [302, 303, 307])
def test_a_redirect_to_the_thank_you_page_counts(site, code):  # noqa: F811
    r = site(page("f.action = '/send'; f.method = 'post'; f.submit();"),
             {"/send": (code, "", 0, {"Location": "/done.html"}), "/done.html": (200, f"<h1>{STRONG}</h1>", 0)})
    assert r["status"] == "applied" and sum(s[1] == "/send" for s in r["seen"]) == 1, r


def test_a_redirect_to_another_site_is_unknown(site):  # noqa: F811
    r = site(page(f"{SEND}.then(() => {{ location.href = 'http://localhost:' + location.port + '/done.html'; }});"), {"/done.html": (200, f"<h1>{STRONG}</h1>", 0)})
    assert once(r)["status"] in ("unconfirmed", "applied") and r["submission_attempted"], r


def test_a_redirect_to_a_sign_in_page_is_unknown(site):  # noqa: F811
    unsure(site(page(f"{SEND}.then(() => {{ location.href = '/login'; }});"), {"/login": (200, "<h1>Sign in</h1><form><input type=password><button>Sign in</button></form>", 0)}))


def test_a_single_page_app_that_changes_its_route(site):  # noqa: F811
    applied(site(page(f"{SEND}.then(() => {{ history.pushState({{}}, '', '/thanks'); ok('{STRONG}'); }});")))


def test_a_short_message_is_seen(site):  # noqa: F811
    applied(site(page(f"{SEND}.then(() => {{ $('err').textContent = '{STRONG}'; setTimeout(() => {{ $('err').textContent = ''; }}, 1200); }});")))


# ---------------------------------------------------------------- slow, failed and repeated requests
def test_a_busy_submit_is_waited_for(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    applied(site(page(f"const b = f.querySelector('button'); b.disabled = true; b.textContent = 'Submitting...'; {DONE}"), {"/send": (200, "{}", 5)}))


def test_a_request_nobody_answers_is_unknown(site):  # noqa: F811
    unsure(site(page(DONE), {"/send": (200, "{}", 12)}))


def test_a_cut_line_is_unknown(site):  # noqa: F811
    r = site(page(f"{SEND}.catch(() => {{ $('err').textContent = 'Network error. Please try again.'; }});"), {"/send": (0, "", 0)})
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r


def test_a_site_that_repeats_its_own_request(site):  # noqa: F811
    calls = []

    def answer(_):
        calls.append(1)
        return (503, "busy", 0) if len(calls) == 1 else (200, "{}", 0)
    r = site(page(f"const go = () => {SEND}.then(a => a.ok ? ok('{STRONG}') : setTimeout(go, 300)); go();"), {"/send": answer})
    assert r["status"] == "applied" and len(calls) == 2, r


def test_a_rate_limit_is_not_pressed_again(site):  # noqa: F811
    unsure(site(page(f"{SEND}.then(() => {{ $('err').textContent = 'Too many requests, please wait.'; }});"), {"/send": (429, "", 0)}))


def test_a_form_that_the_server_draws_again_with_errors_is_unknown(site):  # noqa: F811
    send = "f.action = '/send'; f.method = 'post'; f.submit();"
    again = page(send, BADGE + "<p class=error>Badge number is required</p>")
    unsure(site(page(send, BADGE), {"/send": (200, again, 0)}, **BADGE_REPLY))


def test_already_applied_after_the_press_is_said_so(site):  # noqa: F811
    r = site(page(f"{SEND}.then(() => {{ $('err').textContent = 'You have already applied for this job.'; }});"), {"/send": (409, "", 0)})
    unsure(r)
    assert "already applied" in r["reason"].lower(), r


# ---------------------------------------------------------------- a second Submit after a refusal
LATE_BODY = {
    "readable": "window.last",
    "coded": "btoa(window.last)",
    "file": "(() => { const d = new FormData(f); d.append('cv', new Blob([new Uint8Array([0, 159, 255, 254])]), 'x.bin'); return d; })()",
    "binary": "new Blob([new Uint8Array([0, 159, 255, 254, 1, 2])])",
    "number_only": "JSON.stringify({application: 77, action: 'submit'})",
}


@pytest.mark.parametrize("kind", list(LATE_BODY))
def test_a_form_that_leaves_while_it_is_corrected_is_not_sent_again(site, kind):  # noqa: F811
    # The page refuses and nothing has left yet. While the field is corrected, the site sends what it holds.
    script = "window.last = ''; window.late = () => fetch('/late', {method: 'POST', body: %s});" % LATE_BODY[kind]
    submit = f"window.last = data; if (!$('bn').value) {{ $('err').textContent = 'Badge number is required'; $('bn').addEventListener('focus', () => late(), {{once: true}}); return; }} {DONE}"
    r = site(page(submit, BADGE, script), **BADGE_REPLY)
    assert len([s for s in r["seen"] if s[1] == "/late"]) == 1 and not [s for s in r["seen"] if s[1] == "/send"], r
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r


def test_a_corrected_form_is_sent_once(site):  # noqa: F811
    r = site(page(f"if (!$('bn').value) {{ $('err').textContent = 'Badge number is required'; return; }} {DONE}", BADGE), **BADGE_REPLY)
    applied(r)
    assert "badge=B-77" in r["sends"][0][2], r


@pytest.mark.parametrize("words", [
    "Dieses Feld muss ausgefüllt werden", "Ce champ doit être rempli", "Este campo no puede estar vacío", "Dit veld is verplicht",
    "यह फ़ील्ड भरना ज़रूरी है", "この項目を入力してください", "هذا الحقل مطلوب", "To pole jest wymagane",
])
def test_a_refusal_in_another_language_names_the_field(site, words):  # noqa: F811
    r = site(page("$('bn').insertAdjacentHTML('afterend', '<small>%s</small>'); $('bn').setAttribute('aria-invalid', 'true');" % words, f"<div>{BADGE}</div>"))
    unsent(r, "unresolved")
    assert "Badge number" in r["reason"], r


@pytest.mark.parametrize("words", ["Dieses Feld muss ausgefüllt werden", "यह फ़ील्ड भरना ज़रूरी है", "この項目を入力してください"])
def test_the_same_without_any_mark_is_never_applied(site, words):  # noqa: F811
    r = site(page("$('bn').insertAdjacentHTML('afterend', '<small>%s</small>');" % words, f"<div>{BADGE}</div>"))
    assert r["status"] in ("unresolved", "unconfirmed") and r["sends"] == [] and r["reason"], r


# ---------------------------------------------------------------- Next that is really a Submit, and other jobs' forms
OTHER_JOB = (f"<h2>{STRONG}</h2><h3>You may also like: Data Analyst</h3><form onsubmit=\"event.preventDefault();fetch('/other',{{method:'POST',body:new URLSearchParams(new FormData(this))}})\">"
             "<label for=n2>Name *</label><input id=n2 name=name required><label for=c2>City *</label><input id=c2 name=city required><label for=e2>Email *</label>"
             "<input id=e2 type=email name=email required><button type=submit>Submit application</button></form>")


def next_sends(html):
    import json
    return steps("x").replace("const go = () => { keep(); f.outerHTML = '<main id=f>' + later[at++] + '</main>'; };",
                              "const go = () => { keep(); fetch('/send', {method:'POST', body:new URLSearchParams(kept)}).then(() => { document.body.innerHTML = %s; }); };" % json.dumps(html))


def test_a_next_that_sends_is_applied_and_the_other_job_is_left_alone(site):  # noqa: F811
    r = site(next_sends(OTHER_JOB))
    assert not [s for s in r["seen"] if s[1] == "/other"], r
    assert r["status"] in ("applied", "unconfirmed") and r["submission_attempted"] and len(r["sends"]) == 1, r


def test_a_submit_that_brings_up_another_jobs_form(site):  # noqa: F811
    import json
    r = site(page(f"{SEND}.then(() => {{ document.body.innerHTML = {json.dumps(OTHER_JOB)}; }});"))
    applied(r)
    assert not [s for s in r["seen"] if s[1] == "/other"], r


@pytest.mark.parametrize("text", ["Thanks, Asha! Your application continues with a short video interview.", "Thank you. Two more parts of the application follow."])
def test_a_polite_step_is_no_confirmation(site, text):  # noqa: F811
    r = site(next_sends(f"<h2>{text}</h2><a href='/x'>Open the interview</a>"))
    assert r["status"] != "applied" and len(r["sends"]) == 1, r


# ---------------------------------------------------------------- the wrong button
DRAFT = "onclick=\"fetch('/draft',{method:'POST'})\""


@pytest.mark.parametrize("words", ["Withdraw application", "Submit another application", "Submit feedback", "Send to a friend", "Delete application", "Preview application",
                                   "Apply for another job", "Send message", "Submit referral", "Send me a copy", "Apply coupon", "Submit later", "Print application", "Reset form"])
def test_a_button_with_other_words_is_never_pressed(site, words):  # noqa: F811
    r = site(page(DONE).replace("</form>", f"<button type={'reset' if words == 'Reset form' else 'button'} {DRAFT}>{words}</button></form>"))
    assert not drafts(r), r
    applied(r)


@pytest.mark.parametrize("inside", [True, False], ids=["inside", "beside"])
def test_the_next_of_a_picture_slider_is_no_step(site, inside):  # noqa: F811
    slider = f"<div class=carousel aria-roledescription=carousel><p>Our team</p><button type=button aria-label='Previous slide' {DRAFT}>&lsaquo;</button><button type=button aria-label='Next slide' {DRAFT}>&rsaquo;</button></div>"
    html = page(DONE)
    r = site(html.replace("<div id=err", slider + "<div id=err") if inside else html.replace("<form id=f", slider + "<form id=f"))
    assert not drafts(r), r
    applied(r)


def test_two_forms_that_both_look_like_the_application_stop(site):  # noqa: F811
    talent = ("<form id=g onsubmit=\"event.preventDefault();fetch('/draft',{method:'POST'})\"><h2>Open application</h2><label for=n2>Name *</label><input id=n2 name=name required>"
              "<label for=c2>City *</label><input id=c2 name=city required><label for=e2>Email *</label><input id=e2 type=email name=email required><button>Submit application</button></form>")
    r = site(page(DONE).replace("<script>", talent + "<script>"))
    unsent(r)
    assert not drafts(r), r


def test_a_refer_a_friend_form_beside_the_application(site):  # noqa: F811
    friend = ("<form id=g onsubmit=\"event.preventDefault();fetch('/draft',{method:'POST'})\"><h2>Refer a friend</h2><label for=n2>Friend's name *</label><input id=n2 name=fname required>"
              "<label for=e2>Friend's email *</label><input id=e2 type=email name=femail required><button>Send referral</button></form>")
    r = site(page(DONE).replace("<script>", friend + "<script>").replace("const data = ", "const data = 'friend=' + $('n2').value + $('e2').value + '&' + "))
    assert not drafts(r) and not [s for s in r["sends"] if not s[2].startswith("friend=&")], r
    applied(r)


# ---------------------------------------------------------------- frames
FRAME = "<!doctype html><title>DevOps Engineer - Acme</title><h1>DevOps Engineer</h1><iframe id=fr src=/inner.html width=900 height=700></iframe>"


@pytest.mark.parametrize("after", [f"ok('{STRONG}')", f"parent.document.body.innerHTML = '<h1>{STRONG}</h1>'"], ids=["in_the_frame", "in_the_page"])
def test_a_form_in_a_frame(site, after):  # noqa: F811
    applied(site(FRAME, {"/inner.html": (200, page(f"{SEND}.then(() => {{ {after}; }});"), 0)}))


def test_a_frame_that_vanishes_is_unknown(site):  # noqa: F811
    unsure(site(FRAME, {"/inner.html": (200, page(f"{SEND}.then(() => parent.document.getElementById('fr').remove());"), 0)}))


def test_a_refusal_inside_a_frame_names_the_field(site):  # noqa: F811
    r = site(FRAME, {"/inner.html": (200, page("$('err').textContent = 'Badge number is required';", BADGE), 0)})
    unsent(r, "unresolved")
    assert "Badge number" in r["reason"], r


# ---------------------------------------------------------------- the stop switch at each moment
@pytest.fixture
def stop(tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)

    def on(*_):
        (tmp_path / "data" / "STOP").write_text("x")
        return 200, "{}", 0
    return on


def then_stop(monkeypatch, module, name, stop):
    """The switch goes on right after this function has returned."""
    real = getattr(module, name)

    def both(*a, **k):
        out = real(*a, **k)
        stop()
        return out
    monkeypatch.setattr(module, name, both)


@pytest.mark.parametrize("field", ["nm", "ct", "em"])
def test_stop_while_the_form_is_filled(site, stop, field):  # noqa: F811
    r = site(page(DONE, script=f"$('{field}').addEventListener('input', () => fetch('/stop'), {{once: true}});"), {"/stop": stop})
    unsent(r, "stopped")


@pytest.mark.parametrize("name", ["_ready_to_click", "_wait_resume_settle", "_blank_fields", "_find_again"])
def test_stop_in_the_last_look_before_the_press(site, stop, monkeypatch, name):  # noqa: F811
    then_stop(monkeypatch, cb, name, stop)
    unsent(site(page(DONE)), "stopped")


def test_stop_before_next(site, stop, monkeypatch):  # noqa: F811
    then_stop(monkeypatch, cb, "_step_signature", stop)
    unsent(site(next_sends("<p>x</p>")), "stopped")


def test_stop_after_the_press_keeps_the_result(site, stop, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 3000)
    applied(site(page(f"fetch('/stop').then(() => {SEND}).then(() => ok('{STRONG}'));"), {"/stop": stop}))


def test_stop_after_the_press_without_a_result_is_unknown(site, stop):  # noqa: F811
    unsure(site(page(f"fetch('/stop').then(() => {SEND});"), {"/stop": stop}))


def test_stop_after_a_refusal_presses_nothing_again(site, stop):  # noqa: F811
    r = site(page(f"if (!$('bn').value) {{ fetch('/stop'); $('err').textContent = 'Badge number is required'; return; }} {DONE}", BADGE), {"/stop": stop}, **BADGE_REPLY)
    unsent(r)


GONE = "window.onGone = () => fetch('/gone', {method: 'POST'});"


def gone(r):
    return [s for s in r["seen"] if s[1] == "/gone"]


def test_stop_before_the_old_resume_is_taken_out(site, F, stop, monkeypatch):  # noqa: F811
    then_stop(monkeypatch, up, "file_problem", stop)
    r = site(slot(REMOVE, "asha_2019.pdf", script=GONE), facts=dict(F, **YES))
    unsent(r, "stopped")
    assert not gone(r), r


# ---------------------------------------------------------------- files
@pytest.mark.parametrize("heading", ["Begleitschreiben", "Additional documents", "Work samples", "Diploma", "Carta de presentación", "Supporting files", "Aadhaar", "Recommendation"])
@pytest.mark.parametrize("name", ["asha_other.pdf", "resume_of_awards.pdf"])
def test_a_file_under_another_heading_is_never_touched(browser, F, heading, name):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content(f"""<form><h3>Resume *</h3><input type=file id=rs><div><h3>{heading}</h3><ul><li><span>{name}</span>
          <button type=button onclick="window.gone=1;this.parentElement.remove()">Remove</button></li></ul></div></form>""")
        assert up.old_resume(p, F["resume_path"]) is None
        p.set_content(f"""<form><section><h3>Resume *</h3><span>asha_2019.pdf</span><button type=button onclick="window.gone=1">Remove</button></section>
          <section><h3>{heading}</h3><span>{name}</span><button type=button onclick="window.gone=2">Remove</button></section></form>""")
        found = up.old_resume(p, F["resume_path"])
        assert found and found["old"] == ["asha_2019.pdf"] and [r["name"] for r in found["removes"]] == ["asha_2019.pdf"], found
    finally:
        p.close()


@pytest.mark.parametrize("heading", ["Resumes in other applications", "Resume (previous application)", "My saved resumes"])
def test_files_of_other_applications_are_never_deleted(site, F, heading):  # noqa: F811
    r = site(slot(REMOVE, "asha_2019.pdf", "asha_2021.pdf", script=GONE).replace("<h3>Resume *</h3>", f"<h3>{heading}</h3>"), facts=dict(F, **YES))
    assert not gone(r), r
    assert r["status"] in ("applied", "unresolved") and (r["sends"] == [] or "asha_2019.pdf" in body(r)["resumes"]), r


def test_two_old_files_in_the_slot_are_not_all_deleted(site, F):  # noqa: F811
    r = site(slot(REMOVE, "asha_2019.pdf", "asha_awards.pdf", script=GONE), facts=dict(F, **YES))
    unsent(r)
    assert not gone(r), r


def test_a_removal_that_reaches_other_applications_is_not_confirmed(site, F):  # noqa: F811
    ask = ("window.ask = () => { document.body.insertAdjacentHTML('beforeend', '<div role=dialog aria-modal=true><p>Delete this resume? It will be removed from all your applications.</p>"
           "<button type=button id=sure>Delete</button><button type=button>Cancel</button></div>'); $('sure').onclick = () => fetch('/gone', {method: 'POST'}); };")
    r = site(slot(REMOVE.replace("gone(${i})", "ask()"), "asha_2019.pdf", script=ask), facts=dict(F, **YES))
    unsent(r)
    assert not gone(r), r


def test_the_resume_never_goes_into_the_cover_letter_box(site):  # noqa: F811
    boxes = "<label for=cl>Cover letter</label><input type=file id=cl name=cl><label for=ce>Certificate</label><input type=file id=ce name=ce><label for=rs>Resume *</label><input type=file id=rs name=rs required>"
    r = site(page(DONE.replace("body: data", "body: data + '&files=' + ['cl','ce','rs'].map(i => i + ':' + ($(i).files[0]?.name || '')).join(',')"), boxes))
    applied(r)
    assert "cl:,ce:,rs:resume.pdf" in r["sends"][0][2], r


def upload(answer):
    """The page sends the file by itself and shows what its server said. held = what the application would carry."""
    box = "<div id=box><label for=rs>Resume *</label><input type=file id=rs><span id=st></span></div>"
    js = """window.held = ''; $('rs').onchange = () => { const d = new FormData(); d.append('file', $('rs').files[0]); const n = $('rs').files[0].name; $('rs').value = '';
      fetch('/upload', {method: 'POST', body: d}).then(async a => { const j = await a.json(); %s }); };""" % answer
    return page(DONE.replace("body: data", "body: data + '&cv=' + window.held"), box, js)


SHOWN = "held = n; $('st').textContent = n;"


@pytest.mark.parametrize("status,reply", [(500, '{"ok": false}'), (200, '{"ok": false, "error": "scan failed"}')], ids=["server_error", "error_in_the_answer"])
def test_an_upload_that_fails_silently_is_never_sent(site, status, reply):  # noqa: F811
    unsent(site(upload("if (j.ok) { %s }" % SHOWN), {"/upload": (status, reply, 0)}), "unresolved")


def test_a_slow_upload_is_waited_for(site):  # noqa: F811
    r = site(upload(SHOWN), {"/upload": (200, '{"ok": true}', 7)})
    applied(r)
    assert "cv=resume.pdf" in r["sends"][0][2], r


def test_an_upload_that_never_ends_is_never_sent(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(up, "UPLOAD_LIMIT_MS", 3000)
    unsent(site(upload(SHOWN), {"/upload": (200, '{"ok": true}', 25)}), "unresolved")


def test_a_file_that_is_dropped_later_is_never_sent_without(site):  # noqa: F811
    r = site(upload(SHOWN + " setTimeout(() => { held = ''; $('st').textContent = ''; }, 2500);"), {"/upload": (200, '{"ok": true}', 0)})
    assert [s for s in r["sends"] if "cv=resume.pdf" not in s[2]] == [] and r["status"] in ("unresolved", "applied"), r


# ---------------------------------------------------------------- incomplete forms
def test_a_choice_that_only_the_press_brings_up(site):  # noqa: F811
    group = "<fieldset id=g><legend>Do you own a bicycle for the campus? *</legend><label><input type=radio name=b value=y required> Yes</label><label><input type=radio name=b value=n> No</label></fieldset>"
    r = site(page(f"if (!$('g')) {{ $('err').insertAdjacentHTML('beforebegin', `{group}`); return; }} {DONE}"))
    unsent(r, "unresolved")
    assert "bicycle" in str(r["missing_fields"]) + r["reason"], r


def test_a_box_that_wakes_up_late_is_not_sent_empty(site):  # noqa: F811
    r = site(page(DONE, "<label for=bn>Badge number *</label><input id=bn name=badge disabled required>", "setTimeout(() => { $('bn').disabled = false; }, 1500);"))
    unsent(r, "unresolved")
    assert "Badge" in r["reason"], r


# ---------------------------------------------------------------- second round: components, dialogs, changing buttons
def test_the_confirmation_inside_a_web_component_counts(site):  # noqa: F811
    draw = f"const x = document.createElement('div'); document.body.replaceChildren(x); x.attachShadow({{mode: 'open'}}).innerHTML = '<style>p{{color:red}}</style><p>{STRONG}</p>';"
    applied(site(page(f"{SEND}.then(() => {{ {draw} }});")))


@pytest.mark.parametrize("text,buttons", [("One last look before it goes out.", "<button type=button id=y>Send now</button><button type=button>Back</button>"),
                                          ("Ready?", "<button type=button id=y>Submit application</button>"),
                                          ("You are about to submit your application.", "<button type=button id=y>OK</button>")])
def test_any_dialog_that_sends_is_reported_not_pressed(site, text, buttons):  # noqa: F811
    r = site(page(f"document.body.insertAdjacentHTML('beforeend', '<div role=dialog aria-modal=true><p>{text}</p>{buttons}</div>'); $('y').onclick = () => {SEND};"))
    unsent(r, "unresolved")
    assert r["reason_code"] == "second_confirmation" and text[:12] in r["reason"], r


def test_a_human_check_after_the_press_is_the_reason(site):  # noqa: F811
    r = site(page("document.body.insertAdjacentHTML('beforeend', '<div class=h-captcha style=\"width:300px;height:80px\">Select all buses</div>');"))
    unsent(r, "captcha")
    r = site(page(SEND + "; document.body.insertAdjacentHTML('beforeend', '<div class=h-captcha style=\"width:300px;height:80px\">Select all buses</div>');"))
    unsure(r)
    assert "human check" in r["reason"], r


def test_a_next_that_turns_into_submit_is_not_pressed_as_next(site, monkeypatch):  # noqa: F811
    # The same button element gets the other label just before it is pressed.
    html = next_sends("<h2>Hello</h2>").replace("<button type=button onclick=go()>Next</button>", "<button type=button id=go onclick='window.asNext = 1; go()'>Next</button>")
    real, seen = cb._step_signature, []

    def relabel(scope, *a, **k):
        out = real(scope, *a, **k)
        if not seen:
            seen.append(scope.evaluate("() => { const b = document.getElementById('go'); if (b) b.textContent = 'Submit application'; }"))
        return out
    monkeypatch.setattr(cb, "_step_signature", relabel)
    monkeypatch.setattr(cb, "_ready_to_click", lambda *a, **k: None)  # shows that the checks before a Submit were reached
    r = site(html)
    unsent(r)
    assert "covers the Submit button" in r["reason"], r


def test_a_plain_next_that_sends_is_applied(site):  # noqa: F811
    applied(site(next_sends(f"<h1>{STRONG}</h1>")))


def test_a_received_note_above_the_next_questions_is_no_end(site):  # noqa: F811
    more = "<h2>We have received your application. To complete it, please answer one more question.</h2><label for=cc>Current company *</label><input id=cc name=org required><button type=button onclick=send()>Submit application</button>"
    r = site(next_sends(more))
    assert r["status"] in ("applied", "unconfirmed") and (r["status"] != "applied" or "org=Beta" in r["sends"][-1][2]), r


def test_a_slow_next_is_not_pressed_twice(site):  # noqa: F811
    r = site(next_sends(f"<h1>{STRONG}</h1>"), {"/send": (200, "{}", 9)})
    assert len(r["sends"]) == 1 and r["status"] == "unconfirmed" and r["submission_attempted"], r


def test_a_page_that_closes_itself_is_unknown(site):  # noqa: F811
    unsure(site(page(f"{SEND}.then(() => {{ window.close(); location.href = 'about:blank'; }});")))


def test_a_plain_get_form_counts(site):  # noqa: F811
    applied(site(page("f.action = '/send'; f.method = 'get'; f.submit();"), {"/send": (200, f"<h1>{STRONG}</h1>", 0)}))


def test_a_form_in_a_frame_of_another_site_is_not_filled(site):  # noqa: F811
    foreign = FRAME.replace("src=/inner.html", "id=x") + "<script>document.getElementById('fr').src = 'http://localhost:' + location.port + '/inner.html';</script>"
    r = site(foreign, {"/inner.html": (200, page(DONE), 0)})
    unsent(r)


def test_a_submit_that_comes_back_to_life_is_not_pressed_again(site):  # noqa: F811
    r = site(page(f"const b = f.querySelector('button'); b.disabled = true; {SEND}.then(() => {{ b.disabled = false; f.reset(); }});"))
    unsure(r)


def test_an_autosave_right_after_the_press_is_not_the_application(site):  # noqa: F811
    # The page saves a draft and says it is submitted, but its own Submit request fails.
    unsure(site(page(f"fetch('/save', {{method: 'POST', body: JSON.stringify({{draft: 1}})}}); {DONE}"), {"/send": (500, "no", 0)}))


@pytest.mark.parametrize("late,doubt", [("fetch('/ping', {method: 'POST', body: '{\"alive\": 1}'})", False), ("fetch('/draft-field', {method: 'POST', body: JSON.stringify({city: $('ct').value})})", False),
                                        ("fetch('/application/submit', {method: 'POST', body: '{}'})", True)], ids=["sign_of_life", "one_field_saved", "submit_without_values"])
def test_what_leaves_during_the_correction(site, late, doubt):  # noqa: F811
    submit = f"if (!$('bn').value) {{ $('err').textContent = 'Badge number is required'; $('bn').addEventListener('focus', () => {late}, {{once: true}}); return; }} {DONE}"
    r = site(page(submit, BADGE), **BADGE_REPLY)
    assert r["status"] == ("unconfirmed" if doubt else "applied") and len(r["sends"]) == (0 if doubt else 1), r


@pytest.mark.parametrize("lines", ["<h2>Resume</h2><p>PDF only, max 2 MB</p>", "<div>Resume</div>", "<label>CV</label><div>Uploaded file</div>", "<h2>Application documents</h2><p>Resume</p>"])
def test_the_old_resume_is_found_under_its_heading(browser, F, lines):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content(f"<form><label>Name <input></label><section>{lines}<div><span>asha_2019.pdf</span> <button type=button>Remove</button></div></section><div>Begleitschreiben<div><span>brief.pdf</span><button type=button>Remove</button></div></div></form>")
        found = up.old_resume(p, F["resume_path"])
        assert found and found["old"] == ["asha_2019.pdf"] and len(found["removes"]) == 1, found
    finally:
        p.close()


def test_a_plain_line_as_heading_of_another_document(browser, F):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content("<form><div>Resume</div><input type=file><div>Motivation text</div><div><span>brief.pdf</span><button type=button>Remove</button></div></form>")
        assert up.old_resume(p, F["resume_path"]) is None
    finally:
        p.close()


def test_a_success_dialog_over_the_open_form_without_a_request(site):  # noqa: F811
    unsure(site(page(f"document.body.insertAdjacentHTML('beforeend', '<div role=dialog aria-modal=true><p>{STRONG}</p><button type=button>OK</button></div>');")))


def test_a_success_dialog_over_the_form_after_a_taken_request(site):  # noqa: F811
    applied(site(page(f"{SEND}.then(() => document.body.insertAdjacentHTML('beforeend', '<div role=dialog aria-modal=true><p>{STRONG}</p><button type=button>OK</button></div>'));")))


@pytest.mark.parametrize("form,status", [("<label>Resume <input type=file id=rs required></label>", "applied")])
def test_a_resume_the_site_asks_for_only_after_the_press(site, form, status):  # noqa: F811
    # The box comes up with the refusal and sends the file by itself: that upload is ours and no hidden Submit.
    up_ = "$('err').insertAdjacentHTML('beforebegin', '%s'); $('rs').onchange = () => { const d = new FormData(); d.append('file', $('rs').files[0]); fetch('/upload', {method: 'POST', body: d}); };" % form
    r = site(page(f"if (!$('rs')) {{ {up_} $('err').textContent = 'Resume is required'; return; }} {DONE}"))
    assert r["status"] == status and len(r["sends"]) == 1 and any(s[1] == "/upload" for s in r["seen"]), r


def test_a_coded_request_with_an_error_status_is_seen_as_the_application(site):  # noqa: F811
    unsure(site(page(f"fetch('/send', {{method: 'POST', body: JSON.stringify({{p: btoa(data)}})}}).then(() => ok('{STRONG}'));"), {"/send": (500, "no", 0)}))


def test_the_upload_refusal_is_told_in_the_sites_words(site):  # noqa: F811
    r = site(upload("if (j.ok) { %s }" % SHOWN), {"/upload": (200, '{"success": false, "message": "Virus scan failed"}', 0)})
    unsent(r, "unresolved")
    assert "Virus scan failed" in r["reason"], r


def test_a_parser_error_after_a_good_upload_is_no_refusal(site):  # noqa: F811
    js = """window.held = ''; $('rs').onchange = async () => { const d = new FormData(); d.append('file', $('rs').files[0]); const n = $('rs').files[0].name; $('rs').value = '';
      await fetch('/upload', {method: 'POST', body: d}); held = n; $('st').textContent = n; fetch('/parse', {method: 'POST', body: d}); };"""
    html = page(DONE.replace("body: data", "body: data + '&cv=' + window.held"), "<div id=box><label for=rs>Resume *</label><input type=file id=rs><span id=st></span></div>", js)
    r = site(html, {"/upload": (200, '{"ok": true}', 0), "/parse": (200, '{"error": "nothing found"}', 0)})
    applied(r)
    assert "cv=resume.pdf" in r["sends"][0][2], r


def test_a_short_message_before_a_late_refusal_is_not_applied(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 5000)
    unsure(site(page(f"$('err').textContent = '{STRONG}'; setTimeout(() => {{ $('err').textContent = ''; }}, 1200); {SEND};"), {"/send": (500, "no", 3)}))


def test_a_message_that_turns_into_an_error_is_not_applied(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 5000)
    unsure(site(page(f"$('err').textContent = '{STRONG}'; {SEND}.then(() => {{ $('err').textContent = 'An error occurred. Please try again.'; }});"), {"/send": (200, "{}", 2)}))


@pytest.mark.parametrize("text", ["Your application is complete. Please review it and press Submit application.", "Thank you for your application! Check your details below.",
                                  "Almost there: your application is complete."])
def test_a_review_page_with_kind_words_is_still_a_step(site, text):  # noqa: F811
    review = f"<h2>{text}</h2><p>Name: Asha Rao</p><button type=button onclick=send()>Submit application</button>"
    r = site(next_sends(review).replace("fetch('/send', {method:'POST', body:new URLSearchParams(kept)}).then(() => { document.body", "fetch('/step', {method:'POST', body:'{\"step\": 1}'}).then(() => { document.body"))
    applied(r)
    assert any(s[1] == "/step" for s in r["seen"]), r


def test_a_receipt_page_with_a_continue_button_is_the_end(site):  # noqa: F811
    r = site(next_sends(f"<h2>Thank you for your application!</h2><button type=button {DRAFT}>Continue</button>"))
    assert r["status"] in ("applied", "unconfirmed") and r["submission_attempted"] and not drafts(r) and len(r["sends"]) == 1, r


@pytest.mark.parametrize("sends", [True, False])
def test_a_review_page_without_fields_that_keeps_its_button(site, sends):  # noqa: F811
    # The words stand beside the review page and its Submit button: only a taken request makes them true.
    review = f"<h2>Review</h2><p>Name: Asha Rao</p><p id=m></p><button type=button id=go2>Submit application</button>"
    r = site(next_sends(review).replace("fetch('/send', {method:'POST', body:new URLSearchParams(kept)}).then(() => { document.body",
                                        "fetch('/step', {method:'POST', body:'{\"step\": 1}'}).then(() => { document.body")
             + "<script>document.addEventListener('click', e => { if (e.target.id !== 'go2') return; const say = () => { document.getElementById('m').textContent = '%s'; }; %s });</script>"
             % (STRONG, "fetch('/send', {method:'POST', body:new URLSearchParams(kept)}).then(say);" if sends else "say();"))
    applied(r) if sends else unsure(r)


# ---------------------------------------------------------------- third round: the page sends without being asked
SELF = "const d = new URLSearchParams(new FormData(f)).toString(); fetch('%s', {method: 'POST', body: d})"


@pytest.mark.parametrize("then,to", [(f".then(() => ok('{STRONG}'))", "/send"), ("", "/api/submit"), (f".then(() => {{ $('err').textContent = '{STRONG}'; }})", "/send")],
                         ids=["and_says_so", "silently", "beside_the_form"])
def test_a_page_that_sends_when_the_last_field_is_filled(site, then, to):  # noqa: F811
    # Nobody pressed Submit; the application is out all the same.
    r = site(page(DONE, "", f"let gone = 0; f.addEventListener('change', () => {{ if (!gone && $('nm').value && $('ct').value && $('em').value) {{ gone = 1; {SELF % to}{then}; }} }});"))
    assert once(r)["status"] in ("applied", "unconfirmed") and r["submission_attempted"], r


def test_a_page_that_sends_when_the_resume_is_chosen(site):  # noqa: F811
    js = f"$('rs').onchange = () => {{ const d = new FormData(f); d.append('action', 'submit'); fetch('/send', {{method: 'POST', body: d}}).then(() => ok('{STRONG}')); }};"
    r = site(page(DONE, "<label for=rs>Resume *</label><input type=file id=rs name=cv required>", js))
    assert once(r)["status"] in ("applied", "unconfirmed") and r["submission_attempted"], r


def test_enter_in_a_suggestion_field_does_not_send(site):  # noqa: F811
    box = "<label for=lc>Preferred location *</label><input id=lc name=loc role=combobox aria-autocomplete=list aria-expanded=false required>"
    r = site(page(f"window.asked = 1; {DONE}", box), None, ask_user=lambda *a, **k: "Pune")
    assert once(r)["status"] != "applied" or "loc=" in r["sends"][0][2] and "loc=&" not in r["sends"][0][2], r


def test_a_draft_that_is_saved_with_every_answer_does_not_stop_the_application(site):  # noqa: F811
    r = site(page(DONE, "", "f.addEventListener('change', () => fetch('/autosave', {method: 'POST', body: JSON.stringify({name: $('nm').value, city: $('ct').value})}));"))
    applied(r)


@pytest.mark.parametrize("how", ["f.target = '_blank'; f.action = '/send'; f.method = 'post'; f.submit();", "f.action = '/send'; f.method = 'post'; f.submit();"], ids=["new_tab", "same_tab"])
def test_a_plain_form_post(site, how):  # noqa: F811
    applied(site(page(how), {"/send": (200, f"<!doctype html><h1>{STRONG}</h1>", 0)}))


@pytest.mark.parametrize("url,body", [("/autosave", "body"), ("/applications/9", "body"), ("/validate-submit", "body"), ("/api/candidate", "JSON.stringify({...Object.fromEntries(new FormData(f)), submitted: false})")])
def test_a_full_draft_saved_by_the_page_does_not_stop_the_application(site, url, body):  # noqa: F811
    js = f"f.addEventListener('change', () => {{ const body = new URLSearchParams(new FormData(f)).toString(); fetch('{url}', {{method: 'POST', body: {body}}}); }});"
    r = site(page(DONE, "", js))
    assert r["status"] == "applied" and len([s for s in r["seen"] if s[1] == "/send"]) == 1 and len(r["sends"]) >= 2, r


@pytest.mark.parametrize("dry", [True, False])
def test_a_first_step_that_sends_itself_is_not_continued(site, dry):  # noqa: F811
    html = steps("<button type=button onclick=send()>Submit application</button>").replace("const go =", "f.addEventListener('change', () => fetch('/form/submit', {method: 'POST', body: new URLSearchParams(new FormData(f))}), {once: false}); const go =")
    r = site(html, dry=dry)
    assert r["status"] == "unconfirmed" and "by itself" in r["reason"] and not [s for s in r["seen"] if s[1] == "/send"], r


def test_a_forward_by_the_page_itself(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 6000)
    applied(site(page("f.action = '/send'; f.method = 'post'; f.submit();"), {
        "/send": (200, "<!doctype html><meta http-equiv=refresh content='1;url=/thanks'><p>One moment</p>", 0), "/thanks": (200, f"<!doctype html><h1>{STRONG}</h1>", 0)}))


def test_a_survey_after_the_confirmation_is_still_applied(site):  # noqa: F811
    survey = f"<h2>{STRONG}</h2><p>Please complete the following survey.</p><label for=q>How did you hear about us? *</label><input id=q required><button type=button onclick=send2()>Submit</button>"
    r = site(page(f"{SEND}.then(() => {{ document.body.innerHTML = `{survey}`; }});", "", "window.send2 = () => fetch('/survey', {method: 'POST', body: 'x'});"))
    applied(r)
    assert not [s for s in r["seen"] if s[1] == "/survey"], r


def test_a_confirmation_page_with_apply_to_another_job(site):  # noqa: F811
    r = site(page(f"{SEND}.then(() => {{ document.body.innerHTML = '<h2>{STRONG}</h2><button onclick=\"fetch(`/again`, {{method: `POST`}})\">Submit another application</button>'; }});"))
    applied(r)
    assert not [s for s in r["seen"] if s[1] == "/again"], r


def test_an_answer_that_never_comes_beside_the_open_form(site):  # noqa: F811
    r = site(page(f"$('err').textContent = '{STRONG}'; {SEND};"), {"/send": (200, "{}", 25)})
    unsure(r)
    assert "has not answered" in r["reason"], r


@pytest.mark.parametrize("label", ["Photo *", "Certificate *", "Cover letter *", "Work permit *", "Salary slip *", "Zeugnisse *", "References *"])
def test_the_resume_goes_into_no_other_required_box(site, label):  # noqa: F811
    fields = f"<label for=rs>Resume *</label><input type=file id=rs name=cv required><label for=ot>{label}</label><input type=file id=ot name=other required>"
    r = site(page("const d = new FormData(f); fetch('/send', {method: 'POST', body: data + '&cvname=' + $('rs').files[0]?.name + '&othername=' + $('ot').files[0]?.name}).then(() => ok('%s'));" % STRONG, fields))
    assert not any("othername=resume" in s[2] for s in r["seen"]), r
    if r["status"] != "applied":
        unsent(r)
        assert label.split(" *")[0].split()[0].lower() in r["reason"].lower(), r


def test_a_second_visit_that_says_already_applied(site):  # noqa: F811
    r = site("<!doctype html><title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>You have already applied to this job.</p>" + page(DONE).split("</h1>", 1)[1])
    assert r["sends"] == [] and not r["submission_confirmed"] and "already" in (r["reason"] + r["status"]).lower(), r


def test_a_form_that_empties_itself_before_the_press(site):  # noqa: F811
    # A framework draws the form again, empty, once everything was filled.
    js = "let n = 0; f.addEventListener('change', () => { if ($('em').value && !n++) setTimeout(() => { for (const i of ['nm', 'ct', 'em']) $(i).value = ''; }, 900); });"
    r = site(page(DONE, "", js))
    once(r)
    assert not r["sends"] or all(x in r["sends"][0][2] for x in ("name=Asha", "city=", "email=asha")) and "city=&" not in r["sends"][0][2], r


def test_a_submit_that_is_replaced_by_withdraw(site):  # noqa: F811
    r = site(page(f"{SEND}.then(() => {{ f.querySelector('button').textContent = 'Withdraw application'; f.onsubmit = e => {{ e.preventDefault(); fetch('/withdraw', {{method: 'POST'}}); }}; }});"))
    unsure(r)
    assert not [s for s in r["seen"] if s[1] == "/withdraw"], r


# ---------------------------------------------------------------- fourth round: the way to the form, and libraries in other languages
@pytest.mark.parametrize("head", ["Lebenslauf aus früheren Bewerbungen", "Gespeicherte Dateien: Lebenslauf", "CV de vos autres candidatures", "CV de candidaturas anteriores", "CV uit eerdere sollicitaties", "CV enregistrés"])
def test_files_of_other_applications_in_other_languages_stay(browser, F, head):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content(f"<meta charset=utf-8><form><h3>Lebenslauf / CV</h3><input type=file><section><h3>{head}</h3><div><span>asha_2019.pdf</span><button type=button>Löschen</button><button type=button>Remove</button></div></section></form>")
        found = up.old_resume(p, F["resume_path"])
        assert not found or not found["removes"], found
    finally:
        p.close()


def test_an_apply_button_that_sends_at_once(site):  # noqa: F811
    r = site(f"<!doctype html><title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>Acme, Pune. We look for an engineer.</p><button onclick=\"fetch('/send', {{method: 'POST', body: 'email=asha@example.com'}}).then(() => {{ document.body.innerHTML = '<h1>{STRONG}</h1>'; }})\">Apply now</button>")
    assert len(r["sends"]) == 1 and r["status"] in ("applied", "unconfirmed") and r["submission_attempted"], r


def test_an_apply_link_that_opens_the_form_in_a_new_tab(site):  # noqa: F811
    r = site("<!doctype html><title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>Acme, Pune.</p><a href=/inner.html target=_blank>Apply now</a>", {"/inner.html": (200, page(DONE), 0)})
    applied(r)


def test_a_form_two_frames_deep(site):  # noqa: F811
    applied(site(FRAME, {"/inner.html": (200, "<!doctype html><iframe src=/deep.html width=850 height=600></iframe>", 0), "/deep.html": (200, page(DONE), 0)}))


@pytest.mark.parametrize("status,text", [(404, "Page not found"), (500, "Internal server error"), (200, "Your session has expired. Please sign in."), (200, ""), (200, "<title>Jobs</title><h1>Open positions</h1>")])
def test_a_strange_page_after_the_press(site, status, text):  # noqa: F811
    unsure(site(page("f.action = '/send'; f.method = 'post'; f.submit();"), {"/send": (status, f"<!doctype html><p>{text}</p>", 0)}))


# ---------------------------------------------------------------- the sentences by themselves
@pytest.mark.parametrize("text", [
    "Your application is not complete.", "Application incomplete", "Is your application complete?", "Complete your application", "Application received? Not yet.",
    "Applications submitted after Friday are not read.", "0 applications submitted", "Your application will be submitted.", "Your application is being submitted",
    "Submit your application so that it is received by Friday.", "Application saved as draft", "Your last application was submitted in 2024. Start a new one.",
    "Check whether your application is complete.", "Ensure that your application is complete.", "Your application is complete at 80%.", "Application completed: 3 of 5",
    "Application sent: 0", "Your application is received only after you verify your email.", "Before we say your application is received, sign the form.",
])
def test_sentences_that_confirm_nothing(text):
    assert not cb.submission_evidence("Name Email", text, form_gone=True, sent=True), text


@pytest.mark.parametrize("text", [
    "Thank you for applying!", "Thank you for your application.", "Your application has been submitted.", "Your application was successfully submitted!", "Application submitted",
    "We have received your application.", "Your application is complete.", "You have successfully applied.", "You've applied", "Application received - reference 80-441",
    "Application submitted successfully. We will contact you if your profile matches.", "Success! Your application is complete. If you have questions, write to us.",
    "Thank you for applying. Please check your inbox for a copy.", "Vielen Dank für Ihre Bewerbung", "Merci pour votre candidature", "Your response has been recorded.",
])
def test_sentences_that_confirm(text):
    assert cb.submission_evidence("Name Email", text), text
