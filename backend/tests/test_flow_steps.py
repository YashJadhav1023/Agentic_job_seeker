"""Contract step 5: what a step is, which button ends it, late questions, covered buttons and values a site puts back."""
import pytest

import career_apply_browser as cb
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_flow_sent_or_not import SEND, browser, page, site  # noqa: F401

DONE = f"{SEND}.then(() => ok('Thank you! Your application has been submitted.'));"
LISTEN = "document.addEventListener('click', e => { const b = e.target.closest('button,a,input'); if (b) window.name += '|' + (b.innerText || b.value || b.id); }, true);"


# ---------------------------------------------------------------- the final button
@pytest.mark.parametrize("extra", [
    "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Save draft</button>",
    "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Save and submit later</button>",
    "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Apply with LinkedIn</button>",
    "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Apply with Indeed</button>",
    "<a href='#' role=button onclick=\"fetch('/draft',{method:'POST'})\">Autofill with resume</a>",
    "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Submit a question</button>",
])
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_only_the_real_submit_is_pressed(site, F, extra, before):  # noqa: F811
    html = page(DONE)
    html = html.replace("<label for=nm>", extra + "<label for=nm>") if before else html.replace("</form>", extra + "</form>")
    r = site(html)
    assert r["status"] == "applied" and len(r["sends"]) == 1 and not [s for s in r["seen"] if "/draft" in s[1]], r


SECOND = "<button type=submit>Submit application</button>"


def test_two_identical_submits_of_one_form_are_one_action(site):  # noqa: F811
    r = site(page(DONE).replace("</form>", SECOND + "</form>"))
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


@pytest.mark.parametrize("second", [
    "<button type=submit name=mode value=draft>Submit application</button>",
    "<button type=submit formaction='/other'>Submit application</button>",
    "<button type=submit onclick='window.other=1'>Submit application</button>",
], ids=["other_value", "other_address", "other_handler"])
def test_two_submits_that_differ_in_what_they_do_stop(site, second):  # noqa: F811
    r = site(page(DONE).replace("</form>", second + "</form>"))
    assert r["status"] == "unresolved" and "Multiple active navigation controls" in r["reason"] and r["sends"] == [], r


def test_the_same_words_in_two_forms_are_never_one_action(site):  # noqa: F811
    other = f"<form id=g onsubmit=\"event.preventDefault();fetch('/draft',{{method:'POST'}})\"><label for=q>Referral name</label><input id=q name=q>{SECOND}</form>"
    r = site(page(DONE).replace("<script>", other + "<script>"))
    assert not [s for s in r["seen"] if "/draft" in s[1]] and len(r["sends"]) <= 1, r
    assert r["status"] in ("applied", "unresolved"), r


# ---------------------------------------------------------------- steps
def steps(*later, form_tag=True):
    """The first step asks name and email; each later one is the inner HTML that Next shows. A last step calls send()."""
    import json
    tag = "form" if form_tag else "div"
    return f"""<!doctype html><meta charset=utf-8><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<{tag} id=f><div id=box><label for=nm>Name *</label><input id=nm name=name required><label for=ct>City *</label><input id=ct name=city required><label for=em>Email *</label><input id=em type=email name=email required>
 <button type=button onclick=go()>Next</button></div></{tag}>
<script>
 const later = {json.dumps(list(later))}, kept = {{}}; let at = 0;
 const keep = () => document.querySelectorAll('input,select,textarea').forEach(i => {{ if (i.type !== 'checkbox' && i.type !== 'radio' || i.checked) kept[i.name || i.id] = i.value; }});
 const go = () => {{ keep(); f.outerHTML = '<main id=f>' + later[at++] + '</main>'; }};
 const send = () => {{ keep(); fetch('/send', {{method: 'POST', body: new URLSearchParams(kept)}}).then(() => {{ document.body.innerHTML = '<h2>Thank you! Your application has been submitted.</h2>'; }}); }};
</script></body>"""


REVIEW = "<h2>Review your application</h2><p>Name: Asha Rao</p><p>Email: asha@example.com</p><button type=button onclick=send()>Submit application</button>"
TERMS = ("<h2>Candidate privacy agreement</h2><p>Please read how we use your data before you continue.</p>"
         "<label><input type=checkbox id=ag> I have read the agreement</label><button type=button onclick=send()>I agree</button>")


def test_a_review_page_without_fields_or_form_is_a_step(site):  # noqa: F811
    r = site(steps(REVIEW))
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_questions_without_a_form_tag_are_a_step(site):  # noqa: F811
    r = site(steps("<h2>More about you</h2><label for=cc>Current company *</label><input id=cc name=org required><button type=button onclick=go()>Continue</button>", REVIEW))
    assert r["status"] == "applied" and "org=Beta" in r["sends"][0][2], r


def test_an_agreement_page_is_the_owners_to_accept(site):  # noqa: F811
    r = site(steps(TERMS))
    assert r["status"] == "unresolved" and r["reason_code"] == "consent_required" and not r["submission_attempted"], r
    assert "Candidate privacy agreement" in r["reason"] and r["sends"] == [], r


def test_a_next_that_leads_to_an_unknown_page_was_not_a_submit(site):  # noqa: F811
    r = site(steps("<h2>Our teams</h2><p>Meet the people.</p><a href='/jobs'>Similar jobs</a>"))
    assert r["status"] == "unresolved" and not r["submission_attempted"] and r["sends"] == [], r


@pytest.mark.parametrize("html,kind", [
    ("<form><label for=a>Name</label><input id=a><button>Next</button></form>", "form"),
    ("<div><label for=a>Name</label><input id=a><button type=button>Submit application</button></div>", "form"),
    (REVIEW, "review"), (TERMS, "agreement"),
    ("<h2>Privacy policy</h2><p>Read it.</p><button>Accept all cookies</button>", "unknown"),
    ("<h2>Thank you</h2><p>Your application has been received.</p><a href='/jobs'>Next job</a>", "unknown"),
])
def test_step_kind(browser, html, kind):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content(html)
        descs, buttons = cb._collect(p), cb._buttons(p)
        assert cb.step_kind(p, descs, buttons, None) == kind
        assert cb.step_kind(p, descs, buttons, cb._step_signature(p, descs=descs, buttons=buttons)) == "unknown"
    finally:
        p.close()


# ---------------------------------------------------------------- U8: questions that come up late
def late(ms, label="Current company *", name="org"):
    return f"setTimeout(() => {{ if (!$('{name}')) $('err').insertAdjacentHTML('beforebegin', '<label for={name}>{label}</label><input id={name} name={name}>'); }}, {ms});"


@pytest.mark.parametrize("ms", [300, 900, 1700])
def test_a_question_that_appears_after_the_last_answer_is_answered(site, ms):  # noqa: F811
    r = site(page(DONE, script=f"$('em').addEventListener('change', () => {{ {late(ms)} }});"))
    assert r["status"] == "applied" and "org=Beta" in r["sends"][0][2], r


def test_a_late_question_nobody_can_answer_stops(site):  # noqa: F811
    q = late(900, "What is your badge colour at the Pune office? *", "badge").replace("name=badge>", "name=badge required>")
    r = site(page(DONE, script=f"$('em').addEventListener('change', () => {{ {q} }});"))
    assert r["status"] == "unresolved" and r["sends"] == [] and "badge colour" in str(r["missing_fields"]), r


def test_a_chain_of_new_questions_is_answered_to_the_end(site):  # noqa: F811
    chain = """const more = ['Current company', 'City', 'First name', 'Last name', 'Phone']; let at = 0;
      const add = () => { if (at < more.length) { const n = at++; $('err').insertAdjacentHTML('beforebegin', `<label for=x${n}>${more[n]} *</label><input id=x${n} name=x${n} required>`);
        $('x' + n).addEventListener('change', add, {once: true}); } };
      $('em').addEventListener('change', add, {once: true});"""
    r = site(page(DONE, script=chain))
    assert r["status"] == "applied" and r["sends"][0][2].count("x") >= 5 and "x4=" in r["sends"][0][2], r


def test_a_form_that_never_comes_to_rest_stops(site):  # noqa: F811
    r = site(page(DONE, script="let n = 0; setInterval(() => { const old = document.querySelector('.z'); old && old.remove();"
                               " $('err').insertAdjacentHTML('beforebegin', `<div class=z><label for=z${++n}>Note</label><input id=z${n} name=z${n}></div>`); }, 250);"))
    assert r["status"] in ("unresolved", "applied") and len(r["sends"]) <= 1, r


# ---------------------------------------------------------------- something lies over Submit
COVER = "position:fixed;left:0;right:0;bottom:0;height:100vh;background:#fff;z-index:99"


@pytest.mark.parametrize("html", [
    f"<div id=ck class=cookie-banner style='{COVER}'><p>We use cookies to improve this site.</p><button type=button onclick=\"this.closest('div').remove()\">Reject all</button></div>",
    f"<div role=dialog aria-modal=true aria-label=Newsletter style='{COVER}'><h2>Subscribe to our newsletter</h2><button type=button aria-label=Close onclick=\"this.closest('div').remove()\">x</button></div>",
], ids=["cookies", "newsletter"])
def test_a_layer_that_can_be_closed_is_closed(site, html):  # noqa: F811
    show = f"$('em').addEventListener('change', () => setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{html}`), 300));"
    r = site(page(DONE, script=show))
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_a_layer_that_cannot_be_closed_stops_before_submit(site):  # noqa: F811
    r = site(page(DONE, script=f"$('em').addEventListener('change', () => setTimeout(() => document.body.insertAdjacentHTML('beforeend', `<div style='{COVER}'>Loading</div>`), 300));"))
    assert r["status"] == "no_form" and "covers the Submit button" in r["reason"] and not r["submission_attempted"] and r["sends"] == [], r


def test_a_chat_bubble_beside_submit_changes_nothing(site):  # noqa: F811
    r = site(page(DONE, script="document.body.insertAdjacentHTML('beforeend', '<div style=\"position:fixed;right:8px;bottom:8px;width:60px;height:60px;background:red\"><button type=button onclick=\"fetch(`/draft`,{method:`POST`})\">Chat</button></div>');"))
    assert r["status"] == "applied" and not [s for s in r["seen"] if "/draft" in s[1]], r


# ---------------------------------------------------------------- a value the site keeps putting back
def insist(field, value, on="change"):
    return f"$('{field}').addEventListener('{on}', () => setTimeout(() => {{ $('{field}').value = '{value}'; }}, 50));"


@pytest.mark.parametrize("value", ["Asha", "Asha Rao Kulkarni", "Someone Else"])
def test_a_required_value_the_site_replaces_is_never_sent(site, value):  # noqa: F811
    r = site(page(DONE, script=insist("nm", value)))
    assert r["status"] == "unresolved" and r["sends"] == [] and not r["submission_attempted"], r
    assert "Name" in r["reason"] and ("keeps replacing" in r["reason"] or "another value" in r["reason"]), r["reason"]
    assert value not in r["reason"]


def test_an_optional_value_the_site_replaces_is_never_sent(site):  # noqa: F811
    r = site(page(DONE, "<label for=cc>Current company</label><input id=cc name=org>", insist("cc", "Wrong Ltd")))
    assert r["status"] == "unresolved" and r["sends"] == [] and "Current company" in r["reason"], r


def test_an_optional_value_the_site_only_empties_goes_on(site):  # noqa: F811
    r = site(page(DONE, "<label for=cc>Current company</label><input id=cc name=org>", insist("cc", "")))
    assert r["status"] == "applied" and "org=&" in r["sends"][0][2] + "&", r


def test_a_choice_the_site_puts_back_is_never_sent(site, F):  # noqa: F811
    import form_qa
    q = "Preferred work shift"
    box = f"<label for=sh>{q} *</label><select id=sh name=shift required><option value=''>Choose</option><option>Day shift</option><option>Night shift</option></select>"
    r = site(page(DONE, box, insist("sh", "Night shift")), facts=dict(F, qa={form_qa.answer_key(q): "Day shift"}))
    assert r["status"] == "unresolved" and r["sends"] == [] and q in r["reason"], r


@pytest.mark.parametrize("script", [
    "$('em').addEventListener('change', () => { $('em').value = $('em').value.toUpperCase(); });",
    "$('nm').addEventListener('change', () => { $('nm').value = $('nm').value.replace(' ', '  '); });",
], ids=["email_case", "spaces"])
def test_the_same_value_written_another_way_is_no_loss(site, script):  # noqa: F811
    r = site(page(DONE, script=script))
    assert r["status"] == "applied", r


# ---------------------------------------------------------------- LinkedIn
@pytest.mark.parametrize("facts,checked", [({}, False), ({"follow_company": True}, True), ({"follow_company": False}, False)])
def test_follow_company_is_unticked(browser, facts, checked):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content("""<div role=dialog><input type=checkbox id=follow-company-checkbox checked style="position:absolute;opacity:0">
          <label for=follow-company-checkbox>Follow Acme to stay up to date with their page.</label>
          <label><input type=checkbox id=other checked> I follow the code of conduct</label></div>""")
        assert cb._untick_follow(p, facts) == ""
        assert p.locator("#follow-company-checkbox").is_checked() is checked and p.locator("#other").is_checked()
    finally:
        p.close()


# ---------------------------------------------------------------- U7: a list that comes up while typing
def typeahead(options, attrs="", keep="", ms=300, required="required"):
    """A plain text box; its value counts only when an entry of the list was clicked."""
    import json
    return (f"<div style='position:relative'><label for=co>Current company{' *' if required else ''}</label><input id=co name=org autocomplete=off {attrs} {required}>"
            f"<div id=sg class=suggestions style='position:absolute;left:0;top:100%;background:#fff;z-index:5' hidden></div><input type=hidden name=org_id id=oid></div>",
            f"""const names = {json.dumps(options)}; let timer;
              $('co').addEventListener('input', () => {{ $('oid').value = ''; clearTimeout(timer); if (!$('co').value) {{ $('sg').hidden = true; return; }}
                timer = setTimeout(() => {{ $('sg').innerHTML = names.map(n => `<div class=item style="cursor:pointer">${{n}}</div>`).join(''); $('sg').hidden = !names.length; }}, {ms}); }});
              $('sg').addEventListener('mousedown', e => e.preventDefault());
              $('sg').addEventListener('click', e => {{ if (e.target.className !== 'item') return; $('oid').value = 'id-' + e.target.textContent; {keep or "$('co').value = e.target.textContent;"} $('sg').hidden = true; }});""")


@pytest.mark.parametrize("attrs,ms", [("aria-autocomplete=list", 800), ("", 100)], ids=["announced", "plain"])
def test_an_equal_entry_is_clicked(site, attrs, ms):  # noqa: F811
    html, script = typeahead(["Beta Corporation", "Beta Corp", "Alpha Beta Corp"], attrs, ms=ms)
    r = site(page(DONE, html, script))
    assert r["status"] == "applied" and "org_id=id-Beta+Corp" in r["sends"][0][2] and "Corporation" not in r["sends"][0][2], r


def test_no_equal_entry_empties_the_box_and_asks_with_the_choices(site):  # noqa: F811
    html, script = typeahead(["Beta Corporation", "Beta Labs"], "aria-autocomplete=list")
    r = site(page(DONE, html, script))
    assert r["status"] == "unresolved" and r["sends"] == [] and not r["submission_attempted"], r
    assert r["missing_fields"][0]["options"] == ["Beta Corporation", "Beta Labs"], r["missing_fields"]


def test_an_optional_box_without_an_equal_entry_stays_empty(site):  # noqa: F811
    html, script = typeahead(["Beta Corporation", "Beta Labs"], "aria-autocomplete=list", required="")
    r = site(page(DONE, html, script))
    assert r["status"] == "applied" and "org=&" in r["sends"][0][2], r


def test_a_box_whose_list_stays_empty_keeps_the_typed_answer(site):  # noqa: F811
    html, script = typeahead([], "aria-autocomplete=list")
    r = site(page(DONE, html, script))
    assert r["status"] == "applied" and "org=Beta+Corp" in r["sends"][0][2], r


def test_a_menu_that_was_open_before_is_not_the_boxes_list(site):  # noqa: F811
    menu = "<ul class=dropdown-menu><li>Beta Corp</li><li>Jobs</li></ul>"
    r = site(page(DONE, "<label for=co>Current company *</label><input id=co name=org required>" + menu))
    assert r["status"] == "applied" and "org=Beta+Corp" in r["sends"][0][2], r


# ---------------------------------------------------------------- P3: Apply inside a frame; U13: sign-in beside the form
JOB = "<!doctype html><meta charset=utf-8><title>DevOps Engineer - Acme</title><h1>DevOps Engineer</h1><p>Acme, Pune. Run our platform.</p>"


def test_an_apply_button_inside_a_frame_opens_the_form(site):  # noqa: F811
    routes = {"/job.html": (200, "<h2>DevOps Engineer</h2><button type=button onclick=\"parent.location.href='/apply.html'\">Apply now</button>", 0), "/apply.html": (200, page(DONE), 0)}
    r = site(JOB + "<iframe src=/job.html width=600 height=300></iframe>", routes)
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


@pytest.mark.parametrize("frames", [
    "<iframe src=/ad.html width=300 height=200></iframe><iframe src=/ad.html width=300 height=200></iframe>",
    "<iframe src='http://127.0.0.2:9/x' width=300 height=200></iframe>"], ids=["two_frames", "foreign_frame"])
def test_a_frame_that_is_not_clearly_this_job_is_not_pressed(site, frames):  # noqa: F811
    r = site(JOB + frames, {"/ad.html": (200, "<button type=button onclick=\"fetch('/draft',{method:'POST'})\">Apply now</button>", 0)})
    assert r["status"] == "no_form" and not [s for s in r["seen"] if s[1] == "/draft"] and not r["submission_attempted"], r


def test_a_sign_in_line_beside_the_form_is_no_login_wall(browser):  # noqa: F811
    login = "<form id=lg><input name=user placeholder=User><input type=password name=pw><button>Sign in</button></form>"
    form = "<form><label>Name<input name=n></label><label>Email<input type=email name=e></label><label>City<input name=c></label><button>Submit application</button></form>"
    p = browser.new_page()
    try:
        for html, login_needed in ((login + form, False), (login, True), (form.replace("</form>", "<input type=password name=pw></form>"), True)):
            p.set_content(html)
            assert cb._login_required(p, cb._blockers(p)) is login_needed, html
    finally:
        p.close()


# ---------------------------------------------------------------- U12: other forms on the page
def test_a_search_and_a_newsletter_form_are_left_alone(site):  # noqa: F811
    others = ("<form role=search onsubmit=\"event.preventDefault();fetch('/draft',{method:'POST'})\"><label for=sq>Search jobs *</label><input id=sq name=q required><button>Search</button></form>"
              "<form id=nl class=newsletter onsubmit=\"event.preventDefault();fetch('/draft',{method:'POST'})\"><label for=ne>Email *</label><input id=ne type=email name=e2 required><button>Subscribe</button></form>")
    html = page(DONE + "").replace("$ = id", "$ = id").replace("<script>", others + "<script>")
    html = html.replace("const data = ", "const other = $('ne').value + $('sq').value; const data = 'other=' + other + '&' + ")
    r = site(html)
    assert r["status"] == "applied" and r["sends"][0][2].startswith("other=&"), r
    assert not [s for s in r["seen"] if s[1] == "/draft"]


def test_the_owner_picks_an_entry_when_none_is_equal(site):  # noqa: F811
    html, script = typeahead(["Beta Corporation", "Beta Labs"], "aria-autocomplete=list")
    asked = []

    def ask_user(question, options, **_):
        asked.append((question, options))
        return "Beta Labs"
    r = site(page(DONE, html, script), ask_user=ask_user)
    assert r["status"] == "applied" and "org_id=id-Beta+Labs" in r["sends"][0][2] and asked == [("Current company", ["Beta Corporation", "Beta Labs"])], (r, asked)


def test_a_box_with_a_declared_list_takes_only_its_entries(site):  # noqa: F811
    box = "<label for=co>Current company *</label><input id=co name=org list=dl required><datalist id=dl><option value='BETA CORP'><option value='Other'></datalist>"
    r = site(page(DONE, box))
    assert r["status"] == "applied" and "org=BETA+CORP" in r["sends"][0][2], r


def test_a_newsletter_window_over_the_page_is_closed_before_the_form_is_searched(site):  # noqa: F811
    window_ = f"<div role=dialog aria-modal=true aria-label='Join our newsletter' style='{COVER};top:0'><h2>Join our newsletter</h2><input type=email aria-label=Email><button type=button onclick=\"fetch('/draft',{{method:'POST'}})\">Subscribe</button><button type=button aria-label=Close onclick='this.parentElement.remove()'>x</button></div>"
    r = site(page(DONE) + window_)
    assert r["status"] == "applied" and not [s for s in r["seen"] if s[1] == "/draft"], r


def test_a_form_without_a_button_of_its_own_is_a_part_of_the_application(site):  # noqa: F811
    # The upload or address box is drawn as a form; its answers are sent together with the main one.
    part = "<form id=part onsubmit='return false'><label for=co>Current company *</label><input id=co name=org required></form>"
    html = page(DONE).replace("<form id=f", part + "<form id=f").replace("const data = ", "const data = 'org=' + encodeURIComponent($('co').value) + '&' + ")
    r = site(html)
    assert r["status"] == "applied" and "org=Beta%20Corp" in r["sends"][0][2], r


COMBO = """<label for=cc>Current company *</label><input id=cc name=org role=combobox aria-controls=lb aria-expanded=false required>
 <ul id=lb role=listbox hidden><li role=option>Beta Corp</li><li role=option>Other Ltd</li></ul>"""
COMBO_JS = """const list = open => { $('lb').hidden = !open; $('cc').setAttribute('aria-expanded', open); };
 $('cc').onclick = $('cc').oninput = () => list(true);
 $('lb').onmousedown = e => e.preventDefault();
 $('lb').onclick = e => { $('cc').value = e.target.innerText; list(false); };"""


@pytest.mark.parametrize("field,script", [("<label for=cc>Current company *</label><input id=cc name=org required>", ""), (COMBO, COMBO_JS)], ids=["text", "combobox"])
def test_a_value_the_site_writes_right_after_our_answer_never_passes_as_ours(site, monkeypatch, field, script):  # noqa: F811
    # The resume parser answers in the moment between the check of the field and the note of what it holds.
    import career_apply_browser as cb
    real, wrote = cb._apply_action, []

    def then_the_parser(scope, d, *a, **k):
        done = real(scope, d, *a, **k)
        if done and d.get("name") == "org" and not wrote:
            wrote.append(scope.evaluate("() => { document.getElementById('cc').value = 'Skills'; }"))
        return done
    monkeypatch.setattr(cb, "_apply_action", then_the_parser)
    r = site(page(DONE, field, script))
    assert wrote and r["status"] == "applied" and "org=Beta" in r["sends"][0][2] and "Skills" not in r["sends"][0][2], r
