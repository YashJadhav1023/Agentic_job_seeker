"""Server-side form filling, second part: uploads that looked complete or failed wrongly, and dropdowns that were never seen.

Synthetic loopback pages only. The confirmation line of every page shows what the form held when Submit was pressed."""
import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_popup as popup
import career_apply_upload as up
import form_qa
from test_apply_limits_and_pauses import Form, bot  # noqa: F401
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_form_fill_readback import PLAIN, browser, form, sent_all, serve  # noqa: F401

SLOT = """<section class=up><h3>Resume *</h3><div style="display:none"><input type=file name=file id=rs></div>
 <button type=button onclick="rs.click()">Select File</button><p id=fn></p></section>"""


def taken(script):
    """The widget keeps the file itself and empties its input, as most upload widgets do."""
    return """window.times = 0; $('rs').addEventListener('change', () => { const file = $('rs').files[0], n = file.name; window.times++;
      const keep = () => { window.sent = n + (window.times > 1 ? ' x' + window.times : ''); };
      const body = new FormData(); body.append('f', file); $('rs').value = ''; %s });""" % script


# ---------------------------------------------------------------- uploads that were called failed although they worked
@pytest.mark.parametrize("script", [
    "$('fn').textContent = 'File uploaded successfully'; keep();",
    "$('fn').textContent = '1 file attached'; keep();",
], ids=["success_line", "file_count"])
def test_an_upload_shown_without_the_file_name_is_accepted_once(serve, script):  # noqa: F811
    r = serve(form(SLOT, taken(script)))
    sent_all(r)
    assert " x" not in r["evidence"] and r["field_failures"] == [], r


@pytest.mark.parametrize("shown", ["n.slice(0, 14) + '...' + n.slice(-8)", "n.slice(0, 16) + '\\u2026'"], ids=["middle", "end"])
def test_a_shortened_file_name_is_recognised(serve, F, tmp_path, shown):  # noqa: F811
    cv = tmp_path / "Asha_Rao_Senior_DevOps_Engineer_2026.pdf"
    cv.write_bytes(b"%PDF-1.4 test")
    r = serve(form(SLOT, taken(f"$('fn').textContent = {shown}; keep();")), facts=dict(F, resume_path=str(cv)))
    assert r["status"] == "applied" and r["evidence"].endswith("file=" + cv.name), r


@pytest.mark.parametrize("text", ["Uploading resume...", "Your resume must be uploaded before you continue", "No file selected", "Please select a file"])
def test_status_and_help_lines_are_not_proof_of_an_upload(serve, monkeypatch, text):  # noqa: F811
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1500)
    monkeypatch.setattr(up, "SHOW_MS", 800)
    monkeypatch.setattr(up, "FALLBACK_MS", 500)
    r = serve(form(SLOT, taken(f"$('fn').textContent = '{text}';")))
    assert r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"], r


# ---------------------------------------------------------------- Submit without the resume
def test_a_slow_upload_is_finished_before_submit(serve, monkeypatch):  # noqa: F811
    # The name is shown at once, the server answers later than the wait for status texts lasts.
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1000)
    sent_all(serve(form(SLOT, taken("$('fn').textContent = n; fetch('/upload/200/6000', {method:'POST', body}).then(keep);"))))


@pytest.mark.parametrize("script,words", [
    ("$('fn').textContent = n; fetch('/upload/200/9000', {method:'POST', body}).then(keep);", "did not finish within"),
    ("fetch('http://uploads.test/x', {method:'POST', body}).catch(() => 0);", "cut off"),
    ("$('fn').textContent = n; fetch('/upload/500/50', {method:'POST', headers:{'content-type':'application/offset+octet-stream'}, body:file});", "HTTP 500"),
], ids=["never_finishes", "connection_lost", "chunked_upload_refused"])
def test_an_upload_that_did_not_arrive_stops_with_the_reason(serve, monkeypatch, script, words):  # noqa: F811
    monkeypatch.setattr(up, "UPLOAD_LIMIT_MS", 2500)
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1000)
    r = serve(form(SLOT, taken(script)))
    assert r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"] and words in r["reason"], r


def test_a_resume_box_that_is_enabled_late_is_still_used(serve):  # noqa: F811
    sent_all(serve(form(PLAIN.replace(" required", " disabled"), "setTimeout(() => { $('rs').disabled = false; }, 2500);")))


def test_a_resume_box_that_stays_switched_off_is_not_skipped(serve):  # noqa: F811
    r = serve(form(PLAIN.replace(" required", " disabled")))
    assert r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"] and "switched off" in r["reason"], r


def test_a_switched_off_box_that_holds_a_file_does_not_stop_the_form(serve):  # noqa: F811
    held = '<div><label for=rs>Resume *</label><input id=rs type=file name=resume disabled><span>my_cv.pdf</span></div>'
    r = serve(form(held))
    assert r["status"] == "applied", r


HOW = """<fieldset><legend>How would you like to provide your resume? *</legend><label><input type=radio name=how value=u>Upload a file</label>
 <label><input type=radio name=how value=p>Paste text</label></fieldset><div id=slot></div>"""


def test_the_upload_way_is_chosen_when_the_form_asks_how(serve):  # noqa: F811
    sent_all(serve(form(HOW, "document.querySelector('[value=u]').onchange = () => { $('slot').innerHTML = `" + PLAIN + "`; };")))


@pytest.mark.parametrize("label,options,want", [
    ("How would you like to submit your CV?", ["Upload from my computer", "Upload from Google Drive"], 0),
    ("How would you like to submit your CV?", ["Use my profile", "Paste"], None),
    ("How many people read your resume?", ["Upload", "None"], None),
])
def test_upload_way_rule(F, label, options, want):  # noqa: F811
    d = {"kind": "radio", "label": label, "required": True, "options": [{"text": o, "value": o} for o in options]}
    act, val, _ = ca.decide(d, F, {})
    assert (act, val) == ("choose", want) if want is not None else act != "choose"


# ---------------------------------------------------------------- answers in controls that are no plain inputs
Q = "Preferred work shift"
OPTS = "<li role=option>Day shift</li><li role=option>Night shift</li>"
PICK = "lb.querySelectorAll('li').forEach(l => l.onclick = () => { %s = l.textContent; lb.hidden = true; });"
LISTBOX = (f"""<div><span id=ql>{Q} *</span><div role=listbox id=q aria-labelledby=ql aria-required=true>
 <div role=option data-value="" aria-selected=true>Choose</div><div role=option data-value=d>Day shift</div><div role=option data-value=n>Night shift</div></div></div>""",
           "q.querySelectorAll('[role=option]').forEach(o => o.onclick = () => q.querySelectorAll('[role=option]').forEach(x => x.setAttribute('aria-selected', x === o)));",
           "q.querySelector('[aria-selected=true]').textContent", "q.firstElementChild.click();")
YESNO = ("<div class=fieldEntry><label>Will you work in shifts? *</label><div><button type=button id=y>Yes</button><button type=button id=n>No</button></div></div>",
         "$('y').onclick = () => { $('y').className = 'active'; $('n').className = ''; }; $('n').onclick = () => { $('n').className = 'active'; $('y').className = ''; };",
         "document.querySelector('.active')?.textContent", "$('y').className = '';")
BUTTON = (f"""<div class=field><label id=ql>{Q} *</label><button type=button id=q aria-haspopup=listbox aria-labelledby="ql q" aria-required=true>No selection</button></div>
 <ul id=lb role=listbox hidden>{OPTS}</ul>""", "q.onclick = () => { lb.hidden = !lb.hidden; };" + PICK % "q.textContent", "q.textContent", "q.textContent = 'No selection';")
DIV = (f"""<div class=field><label id=ql>{Q} *</label><div id=q role=combobox tabindex=0 aria-controls=lb aria-labelledby=ql aria-required=true>Select...</div></div>""",
       f"""q.onmousedown = () => {{ const l = document.createElement('ul'); l.id = 'lb'; l.setAttribute('role', 'listbox'); l.innerHTML = '{OPTS}'; document.body.append(l);
         l.querySelectorAll('li').forEach(o => o.onclick = () => {{ q.textContent = o.textContent; l.remove(); }}); }};""", "q.textContent", "q.textContent = 'Select...';")
READONLY = (f"""<div class=field><label for=q>{Q} *</label><input id=q role=combobox readonly aria-haspopup=listbox aria-controls=lb placeholder="No selection" aria-required=true>
 <ul id=lb role=listbox hidden>{OPTS}</ul></div>""", "q.onclick = () => { lb.hidden = !lb.hidden; };" + PICK % "q.value", "q.value", "q.value = '';")
# Vodafone: a typed combobox that shows its choices late and does not keep typed text.
TYPED = (f"""<div class=field><label for=q>{Q} *</label><input id=q role=combobox aria-expanded=false aria-required=true placeholder="No selection" autocomplete=off></div>""",
         f"""q.onfocus = () => setTimeout(() => {{ if ($('lb')) return; const l = document.createElement('ul'); l.id = 'lb'; l.setAttribute('role', 'listbox'); l.innerHTML = '{OPTS}';
           document.body.append(l); q.setAttribute('aria-controls', 'lb'); q.setAttribute('aria-expanded', 'true');
           l.querySelectorAll('li').forEach(o => o.onclick = () => {{ q.value = o.textContent; l.remove(); q.setAttribute('aria-expanded', 'false'); }}); }}, 400);""", "q.value", "q.value = '';")


@pytest.mark.parametrize("cleared", [False, True], ids=["filled", "cleared_after_parsing"])
@pytest.mark.parametrize("control", [LISTBOX, YESNO, BUTTON, DIV, READONLY, TYPED], ids=["listbox", "yes_no", "button", "div", "readonly", "typed"])
def test_a_choice_is_made_and_kept(serve, F, control, cleared):  # noqa: F811
    html, script, held, clear = control
    script += "f.addEventListener('submit', () => { window.sent = $('rs').files[0].name + ' ANSWER=' + (%s); }, true);" % held
    if cleared:
        script += "$('rs').onchange = () => setTimeout(() => { %s }, 2300);" % clear
    facts = dict(F, qa={form_qa.answer_key(Q): "Day shift", form_qa.answer_key("Will you work in shifts?"): "Yes"})
    r = serve(form(PLAIN, script, extra=html), facts=facts)
    sent_all(r)
    assert r["evidence"].endswith("ANSWER=" + ("Yes" if control is YESNO else "Day shift")), r


def test_a_required_dropdown_without_an_answer_stops_and_names_its_choices(serve):  # noqa: F811
    r = serve(form(PLAIN, BUTTON[1], extra=BUTTON[0]))
    assert r["status"] == "unresolved" and not r["submission_attempted"], r
    asked = r["missing_fields"][0]
    assert asked["label"] == Q + " *" and asked["options"] == ["Day shift", "Night shift"], asked


def test_a_dropdown_outside_the_form_is_not_touched(serve):  # noqa: F811
    menu = "document.body.insertAdjacentHTML('afterbegin', '<div><label id=ll>Site language *</label><button id=lang aria-haspopup=listbox aria-labelledby=ll onclick=\"window.sent=1\">Select</button></div>');"
    sent_all(serve(form(PLAIN, menu)))


def test_a_long_scrolling_list_is_not_taken_as_complete(browser):  # noqa: F811
    page = browser.new_page()
    try:
        page.set_content("""<form><label id=l>Country *</label><button type=button aria-haspopup=listbox aria-labelledby=l id=q>Select</button>
          <div role=listbox hidden id=b style="height:60px;overflow:auto"><div style="height:4000px"><div role=option>Albania</div><div role=option>Austria</div></div></div></form>
          <script>q.onclick = () => { b.hidden = !b.hidden; };</script>""")
        descs = cb._collect(page)
        popup.read_options(page, descs)
        assert [(d["label"], d["options"]) for d in descs] == [("Country *", [])] and page.locator("#b").is_hidden()
    finally:
        page.close()


# ---------------------------------------------------------------- LinkedIn
def test_linkedin_bot_stops_when_the_resume_file_is_missing(bot, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setitem(bot.config.PERSONAL, "resume_path", str(tmp_path / "gone.pdf"))
    form_ = Form(bot, [([], "Next"), ([], "Submit")])
    assert bot.handle_easy_apply_modal(form_, "Engineer @ Example") is False
    assert form_.pressed == ["dismiss"] and form_.uploads == 0 and "missing on the server" in str(bot.reviews[0])
