"""The one page reader (hub/page_reader_js.py): what every control asks, whether it must be answered, what surrounds it.
Real structures were read on public application pages on 30 Dec 2026 (Greenhouse, Lever, Keka); names and texts are synthetic."""
from __future__ import annotations

import pytest

import career_apply_browser as cb
import career_apply_js as js
import page_reader_js as reader
from conftest import launch_chromium
from unusual_pages import CASES, KITS, SHAPES


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    yield pg
    pg.close()


KEYS = {"question", "need", "need_why", "section", "entry", "parent", "peers", "hint", "unit", "format", "origin", "state", "seen", "trap", "form_id", "chosen", "parts",
        "kind", "type", "i", "label", "name", "required", "value", "options"}


def read(pg, body, css="", title="DevOps Engineer"):
    pg.set_content(f"<!doctype html><title>{title}</title><style>body{{font:15px sans-serif}}{css}</style>{body}")
    return look(pg)


def look(pg):
    out = pg.evaluate(reader.READER_JS)
    for d in out:
        assert not d.get("reader_error"), d
        assert KEYS <= set(d), KEYS - set(d)
        assert d["required"] == (d["need"] == "yes") and d["need"] in ("yes", "no", "unknown")
        assert bool(d["need_why"]) == (d["need"] == "unknown"), d
    return out


def by(fields, question):
    hits = [d for d in fields if d["question"] == question]
    assert len(hits) == 1, (question, [d["question"] for d in fields])
    return hits[0]


# ---------------------------------------------------------------- every unusual page
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_every_control_of_an_unusual_page_is_named_and_no_trap_is_offered(browser, case):
    pg = browser.new_page(viewport={"width": case["viewport"][0], "height": case["viewport"][1]})
    try:
        pg.set_content(case["html"])
        fields = look(pg)
        offered = pg.evaluate(js.COLLECT_JS)
        report = pg.evaluate(reader.INVENTORY_JS)
        assert report["unmatched"] == [] and report["error"] == "", report
        for d in fields:
            if d["seen"] and case["id"] not in ("label_missing_required", "ctl_no_label_but_required_attribute"):
                assert d["question"], d   # nothing a person can read stays without its question
            if not d["question"] and d["seen"]:
                assert d["need"] == "yes" or (d["need"], d["need_why"]) == ("unknown", "unread"), d
        names = {d["name"] for d in offered}
        assert not names & set(case["blank"]), names
        assert all(d["chosen"] is False for d in fields if d["name"] in case["other"]), [(d["name"], d["chosen"]) for d in fields]
        assert all(d["chosen"] for d in fields if d["name"] in ("full_name", "email", "phone") and d["seen"]), fields
        for d in offered:
            assert d["kind"] in ("text", "textarea", "select", "file", "radio", "checkbox") and d["state"] == "ok" and d["seen"] and not d["trap"]
            assert pg.locator(f'[data-ajs="{d["i"]}"]').count() == 1
    finally:
        pg.close()


# (page, question) -> what the descriptor must say
SAYS = {
    ("table_header_row_names_columns", "Years of experience with Terraform"): {"need": "yes", "kind": "text", "section": "Skills"},
    ("table_two_questions_per_row", "Notice period (days) *"): {"need": "yes", "name": "a6"},
    ("label_below_field", "Current job title *"): {"need": "yes", "name": "c2"},
    ("label_after_floating", "Current company *"): {"need": "yes", "id": "c1"},
    ("label_plain_text_then_br", "Notice period (days) *"): {"need": "yes", "name": "u4"},
    ("one_label_two_fields", "First Name *"): {"need": "yes", "name": "n1"},
    ("one_label_two_fields", "Last Name *"): {"need": "yes", "name": "n2"},
    ("one_label_range_two_fields", "From"): {"need": "yes", "section": "Expected salary range in INR per year"},
    ("same_id_twice", "Current job title *"): {"need": "yes"},
    ("star_outside_the_label", "Describe your biggest outage"): {"need": "yes"},
    ("only_optional_is_marked", "Describe your biggest outage"): {"need": "yes"},
    ("only_optional_is_marked", "Anything to add? (optional)"): {"need": "no"},
    ("two_column_grid_divs", "Current company *"): {"need": "yes"},
    ("starred_question_the_site_does_not_check", "Current company *"): {"name": "k1"},
    ("starred_question_the_site_does_not_check", "Notice period (days) *"): {"name": "k2"},
    ("placeholder_is_an_example", "Current company *"): {"need": "yes"},
    ("generic_aria_label", "Current company *"): {"need": "yes"},
    ("dropdown_plain_divs", "Linux level *"): {"kind": "select", "widget": "popup_list", "value": ""},
    ("dropdown_button_haspopup", "Linux level *"): {"kind": "select", "widget": "popup_list"},
    ("dropdown_select2_over_native", "Linux level *"): {"kind": "select", "name": "lv"},
    ("ctl_select2_live", "Linux level *"): {"kind": "select", "name": "lv"},
    ("slider_aria", "Rate your Linux knowledge from 0 to 10 *"): {"kind": "unknown", "widget": "slider", "need": "yes"},
    ("stars_buttons_only", "Rate your Linux knowledge *"): {"kind": "unknown", "need": "yes"},
    ("drag_to_rank", "Rank these by importance to you (drag to reorder) *"): {"kind": "unknown", "widget": "ranking", "need": "yes"},
    ("toggle_switch_button", "Willing to relocate *"): {"kind": "unknown", "widget": "switch", "need": "yes"},
    ("rich_editor_in_iframe", "Why do you want this role? *"): {"kind": "unknown", "widget": "editor_frame", "need": "yes"},
    ("date_calendar_only", "Earliest start date *"): {"state": "readonly", "need": "yes"},
    ("disabled_until_other_filled", "State *"): {"state": "waiting", "need": "yes"},
    ("trap_second_email", "Email *"): None,   # two of them: see below
    ("trap_says_leave_blank", "LinkedIn profile - leave this field blank if you are human"): {"trap": True, "need": "no"},
    ("trap_off_top", "Website"): {"trap": True, "seen": False},
    ("likert_table", "Terraform"): {"kind": "radio", "need": "yes"},
    ("yes_no_buttons_no_first", "Are you willing to relocate? *"): {"kind": "radio", "widget": "yesno_buttons", "need": "yes"},
    ("yes_no_three_buttons", "Are you willing to relocate? *"): {"kind": "radio", "widget": "yesno_buttons", "need": "yes"},
    ("yes_no_cards", "Are you willing to relocate? *"): {"kind": "radio", "widget": "yesno_buttons", "need": "yes"},
    ("typeahead_must_choose_jquery_ui", "City *"): {"kind": "text", "need": "yes"},
    ("salary_unit_after_the_box", "Expected CTC *"): {"unit": "Lakhs per annum"},
    ("phone_prefix_printed_before_box", "Mobile number *"): {"unit": "+91"},
    ("date_masked_us", "Earliest start date *"): {"format": "MM/DD/YYYY"},
    ("date_format_in_hint_below", "Earliest start date *"): {"format": "DD.MM.YYYY"},
    ("minimum_length", "Why do you want this role? *"): {"hint": "At least 400 characters"},
    ("emergency_contact_heading", "Contact name *"): {"section": "Emergency contact", "need": "yes"},
}


@pytest.mark.parametrize("cid,question", [k for k, v in SAYS.items() if v], ids=[f"{a}-{b[:18]}" for (a, b), v in SAYS.items() if v])
def test_descriptor_of_an_unusual_control(page, cid, question):
    page.set_content(next(c["html"] for c in CASES if c["id"] == cid))
    d = by(look(page), question)
    assert {k: d.get(k) for k in SAYS[cid, question]} == SAYS[cid, question]


def test_an_unseen_required_field_is_reported_and_never_offered(page):
    page.set_content(next(c["html"] for c in CASES if c["id"] == "trap_second_email"))
    seen, unseen = sorted((d for d in look(page) if d["question"] == "Email *"), key=lambda d: not d["seen"])
    assert (seen["kind"], unseen["kind"], unseen["seen"], unseen["need"]) == ("text", "unknown", False, "yes")
    assert unseen["name"] not in {d["name"] for d in page.evaluate(js.COLLECT_JS)}


# ---------------------------------------------------------------- what surrounds a question
def test_repeated_blocks_have_a_section_and_an_entry_number(page):
    block = "<h4>Employment {n}</h4><div><label>Company *<input name=c{n}></label></div><div><label>Job title *<input name=t{n}></label></div>"
    twin = "<div class=ref><h4>Reference</h4><label>Name *<input name=r{n}></label><label>Phone *<input name=p{n}></label></div>"
    bare = "<div class=edu><label>School *<input name=s{n}></label><label>Degree *<input name=d{n}></label></div>"
    fields = read(page, "<form><h2>Work history</h2>" + block.format(n=1) + block.format(n=2) + "<h2>People</h2>" + twin.format(n=1) + twin.format(n=2)
                  + "<h2>Education</h2>" + bare.format(n=1) + bare.format(n=2) + "<button>Submit application</button></form>")
    got = {d["name"]: (d["section"], d["entry"]) for d in fields}
    assert got["c1"] == ("Work history / Employment 1", 1) and got["t2"] == ("Work history / Employment 2", 2)
    assert got["r1"] == ("People / Reference", 1) and got["p2"] == ("People / Reference", 2)
    assert got["s1"] == ("Education", 1) and got["d2"] == ("Education", 2)
    assert next(d for d in fields if d["name"] == "p2")["peers"] == ["Name"]


def test_a_step_number_or_a_heading_over_the_whole_form_is_no_section(page):
    fields = read(page, "<form><h1>Apply for DevOps Engineer</h1><h2>Let's start with your address</h2><label>City *<input name=c></label><label>State *<input name=s></label></form>")
    assert [(d["section"], d["entry"]) for d in fields] == [("", 0), ("", 0)]
    fields = read(page, "<form><h2>Step 2</h2><label>City *<input name=c></label><h2>Step 3</h2><label>State *<input name=s></label></form>")
    assert [(d["section"], d["entry"]) for d in fields] == [("Step 2", 0), ("Step 3", 0)]


def test_a_loose_question_names_the_question_it_depends_on(page):
    fields = read(page, """<form><fieldset><legend>Do you need sponsorship? *</legend><label><input type=radio name=a value=1>Yes</label><label><input type=radio name=a value=0>No</label></fieldset>
      <label>If yes, please explain<input name=b></label><label>City *<input name=c></label><label>Please specify<input name=d></label></form>""")
    assert {d["name"]: d["parent"] for d in fields} == {"a": "", "b": "Do you need sponsorship?", "c": "", "d": "City"}


def test_boxes_of_one_answer_know_each_other(page):
    fields = read(page, """<form><fieldset><legend>Date of birth *</legend><input name=d placeholder=DD><input name=m placeholder=MM><input name=y placeholder=YYYY></fieldset>
      <div><label for=n>Mobile *</label><div><select name=code aria-label="Country code"><option>+1</option><option>+91</option></select><input id=n name=num></div></div>
      <div><label for=s>Expected salary *</label><div><select name=cur aria-label=Currency><option>USD</option><option>INR</option></select><input id=s name=amt><select name=per aria-label=Period><option>per month</option><option>per year</option></select></div></div></form>""")
    parts = {d["name"]: d["parts"] for d in fields}
    assert [p["role"] for p in parts["d"]] == ["day", "month", "year"] and parts["d"] == parts["y"]
    assert [p["role"] for p in parts["num"]] == ["code", "number"]
    assert [p["role"] for p in parts["amt"]] == ["currency", "amount", "period"]
    assert [p["i"] for p in parts["num"]] == [d["i"] for d in fields if d["name"] in ("code", "num")]
    assert all(d["question"] == "Date of birth *" and d["need"] == "yes" for d in fields if d["name"] in "dmy")


# ---------------------------------------------------------------- required, optional, unknown
@pytest.mark.parametrize("body,needs", [
    ("<label>City *<input name=a></label><label>State<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<label>City<input name=a></label><label>State<input name=b></label>", {"a": ("unknown", "unmarked"), "b": ("unknown", "unmarked")}),
    ("<label>City<input name=a></label><label>State (optional)<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<p>All questions are mandatory unless marked otherwise.</p><label>City<input name=a></label><label>State<input name=b></label>", {"a": ("yes", ""), "b": ("yes", "")}),
    ("<p>* Required fields</p><label>City<input name=a></label><label>State<input name=b></label>", {"a": ("unknown", "unmarked"), "b": ("unknown", "unmarked")}),
    ("<label>City (required)<input name=a></label><label>Years of required experience<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<div><label class=req>City</label><input name=a></div><div><label>State</label><input name=b></div>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<div><input name=a></div><label>State *<input name=b></label>", {"a": ("unknown", "unread"), "b": ("yes", "")}),
    ("<label>City <span class=badge>Required</span><input name=a></label><label>Visa type, if applicable<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<label>* Country required<input name=a></label><label>State<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<label>Languages, if any *<input name=a></label><label>State<input name=b></label>", {"a": ("yes", ""), "b": ("no", "")}),
    ("<label>City<input name=a aria-required=true></label><label>State<input name=b aria-required=false></label>", {"a": ("yes", ""), "b": ("no", "")}),
], ids=["marks", "nothing", "only optional", "says all", "footnote", "word", "css star", "unread", "badge", "star first", "star and if any", "aria"])
def test_need(page, body, needs):
    fields = read(page, f"<form>{body}</form>", css=".req::after{content:' *'}")
    assert {d["name"]: (d["need"], d["need_why"]) for d in fields} == needs


def test_a_field_the_site_refused_counts_as_required(page):
    read(page, "<form><label>City<input name=a></label></form>")
    page.evaluate("() => document.querySelector('input').setAttribute('data-ajs-required', '1')")
    assert look(page)[0]["need"] == "yes"


def test_a_complaint_of_the_site_is_no_mark(page):
    body = "<form><div><label for=a>City</label><input id=a%s><p>%s</p></div><div><label for=b>Name*</label><input id=b></div></form>"
    assert by(read(page, body % ("", "This field is required.")), "City")["need"] == "yes"
    assert by(read(page, body % (" aria-invalid=true", "This field is required.")), "City")["need"] == "no"


def test_the_starred_label_of_a_widget_that_is_not_listed_marks_no_neighbour(page):
    d = by(read(page, """<form><label>Email *<input name=e></label><section><h2>Education</h2><div><label for=s>School*</label><div id=s></div></div>
      <div><label for=y>Start date year</label><select id=y><option value="">-<option>2021</select></div><div><label for=z>End date year*</label><div id=z></div></div></section></form>"""), "Start date year")
    assert d["need"] == "no"


# ---------------------------------------------------------------- where a value comes from
def test_origin_of_a_value(page):
    read(page, """<form><label>City *<input name=city></label><label>State *<input name=state value=Goa></label><label>Email *<input name=mail></label>
      <label>Phone *<input name=tel></label><label>Resume *<input type=file name=cv></label></form>""")
    origin = lambda: {d["name"]: d["origin"] for d in look(page)}  # noqa: E731
    assert origin() == {"city": "empty", "state": "page", "mail": "empty", "tel": "empty", "cv": "empty"}
    page.fill("[name=city]", "Pune")
    page.evaluate("() => {" + reader.READER + " RD.wrote(document.querySelector('[name=city]'), 'ours'); }")
    page.fill("[name=mail]", "x@example.com")
    assert origin()["city"] == "ours" and origin()["mail"] == "unknown"
    page.set_input_files("[name=cv]", {"name": "cv.pdf", "mimeType": "application/pdf", "buffer": b"%PDF"})
    look(page)
    page.fill("[name=tel]", "1234567")   # the page fills it after the upload
    page.fill("[name=city]", "Mumbai")
    assert origin()["tel"] == "parser" and origin()["city"] == "parser" and origin()["state"] == "page"


# ---------------------------------------------------------------- which form is the application
def test_the_application_form_is_chosen_and_a_tie_is_said(page):
    alert = "<form id=alert><label>Email<input name=x></label><button>Subscribe</button></form>"
    apply = "<form id=app><label>Name *<input name=n></label><label>Email *<input name=e></label><label>CV *<input type=file name=f></label><button>Submit application</button></form>"
    fields = read(page, alert + apply)
    assert {d["name"]: (d["form_id"], d["chosen"]) for d in fields} == {"x": ("alert", False), "n": ("app", True), "e": ("app", True), "f": ("app", True)}
    same = "<form><label>Name *<input name=n></label><label>Email *<input name=e></label><button>Send</button></form>"
    fields = read(page, same + same)
    assert {d["chosen"] for d in fields} == {None} and len({d["form_id"] for d in fields}) == 2


# ---------------------------------------------------------------- real structures
def test_react_select_board(page):
    """Greenhouse job boards: react-select with a required companion input, phone group with a long hidden country list."""
    combo = """<div class=select__container><label id="{i}-label" for="{i}" class="label select__label">{q}<span class=required>*</span></label><div class=select-shell><div class="select__control">
      <div class="select__value-container"><div class="select__placeholder" id="{i}-ph">Select...</div><div class="select__input-container"><input id="{i}" role=combobox aria-expanded=false aria-haspopup=true aria-labelledby="{i}-label" aria-required=true aria-describedby="{i}-ph {i}-error" autocomplete=off></div></div></div>
      <input required tabindex=-1 aria-hidden=true class="requiredInput-css" value=""></div></div><div id="{i}-error" class=helper-text--error></div>"""
    fields = read(page, """<h1>DevOps Engineer</h1><form id=application-form><div class=text-input-wrapper><label id=first_name-label for=first_name class=label>First Name<span class=required>*</span></label>
      <input id=first_name aria-label="First Name" aria-describedby="first_name-description first_name-error" aria-required=true><p id=first_name-description></p></div>
      <fieldset class=phone-input><legend class=vh>Phone</legend>""" + combo.format(i="country", q="Country") + """<div class=text-input-wrapper><label for=phone class=label>Phone<span class=required>*</span></label>
      <div class=iti><div class=iti__country-container><button type=button class=iti__selected-country aria-expanded=false aria-haspopup=dialog></button><div hidden><input type=search placeholder=Search><ul role=listbox><li role=option>India +91</li></ul></div></div>
      <input type=tel id=phone aria-label=Phone aria-required=true></div></div></fieldset>
      <div role=group aria-labelledby=rl aria-required=true class=file-upload><div id=rl class=label>Resume/CV<span class=required>*</span></div><button type=button>Attach</button><label class=vh for=resume>Attach</label><input id=resume type=file class=vh><p>Accepted file types: pdf, doc</p></div>
      """ + combo.format(i="question_1", q="Are you authorized to work in India?") + "<button type=submit>Submit application</button></form>",
                  css=".vh{position:absolute;width:1px;height:1px;clip:rect(0,0,0,0);overflow:hidden}.requiredInput-css{opacity:0;position:absolute;bottom:0;width:100%;pointer-events:none}.select__control{position:relative;border:1px solid;min-height:30px}")
    assert [(d["question"], d["kind"], d["need"]) for d in fields] == [
        ("First Name*", "text", "yes"), ("Country*", "text", "yes"), ("Phone*", "text", "yes"), ("Resume/CV*", "file", "yes"), ("Are you authorized to work in India?*", "text", "yes")]
    assert fields[1]["suggest"]["how"] == "combobox" and page.evaluate(reader.INVENTORY_JS)["unmatched"] == []


def test_lists_of_labelled_questions_board(page):
    """Lever: the label wraps text box and field; a typeahead without any role; question cards with a title above the boxes."""
    row = '<li class=application-question><label><div class=application-label>{q}{s}</div><div class=application-field>{f}</div></label></li>'
    star = '<span class=required>\u2731</span>'
    fields = read(page, "<form id=application-form><div class='section application-form'><h4>Submit your application</h4><ul>"
                  + row.format(q="Full name", s=star, f="<input name=name required>")
                  + row.format(q="Preferred Name | What should we call you?", s="", f="<input name=pref placeholder='Type your response'>")
                  + row.format(q="Current location", s=star, f="<input class=location-input name=location id=location-input required><input type=hidden name=selectedLocation id=selected-location><div class=dropdown-container style='display:none'><div class=dropdown-results></div><div class=dropdown-no-results>No location found</div></div>")
                  + "</ul></div><div class='section application-form'><h4>Links</h4><ul>" + row.format(q="LinkedIn URL", s="", f="<input name=urls[LinkedIn]>") + row.format(q="GitHub URL", s="", f="<input name=urls[GitHub]>")
                  + "</ul></div><div class='section application-form'><h4>Work Authorization</h4><ul><li class='application-question custom-question'><div class='application-label full-width'><div class=text style='display:flex'>Which passports do you hold?" + star + "</div></div>"
                  "<div class=application-field><ul data-qa=checkboxes><li><label><input type=checkbox name=cards[1][0] value=India required><span>India</span></label></li><li><label><input type=checkbox name=cards[1][0] value=France required><span>France</span></label></li></ul></div></li>"
                  "<li class='application-question custom-question'><div class='application-label full-width'><div class=text>Tell us about an outage</div></div><div class=application-field><textarea name=cards[1][1] placeholder='Type your response'></textarea></div></li></ul></div><button>Submit application</button></form>",
                  title="Acme - DevOps Engineer")
    got = {d["name"]: d for d in fields}
    assert got["name"]["question"] == "Full name\u2731" and got["name"]["section"] == ""   # the title of the whole application is no section
    assert got["pref"]["question"] == "Preferred Name | What should we call you?" and got["pref"]["need"] == "no"
    assert got["location"]["suggest"]["how"] == "list" and got["location"]["need"] == "yes"
    assert (got["urls[LinkedIn]"]["section"], got["urls[LinkedIn]"]["need"]) == ("Links", "no")
    assert got["cards[1][0]"]["group"] == "Which passports do you hold?\u2731" and got["cards[1][0]"]["need"] == "yes" and got["cards[1][0]"]["section"] == "Work Authorization"
    assert (got["cards[1][1]"]["question"], got["cards[1][1]"]["need"]) == ("Tell us about an outage", "no")


def test_labels_that_point_nowhere_and_lists_drawn_by_a_plugin(page):
    """Keka: `for` names no element, empty error labels share it, Select2 v4 over the native list, a read-only unit box."""
    s2 = '<select name="{n}" id="{n}" class=select2-hidden-accessible tabindex=-1 aria-hidden=true>{o}</select><span class="select2 select2-container"><span class=selection><span class="select2-selection" role=combobox aria-haspopup=true aria-expanded=false tabindex=0 aria-labelledby="r-{n}"><span class=select2-selection__rendered id="r-{n}" role=textbox aria-readonly=true>{v}</span></span></span></span>'
    g = '<div class="form-group"><div class=validation>{}</div></div>'
    star = '<span class=text-danger>*</span>'
    fields = read(page, "<form id=jobApplicationForm><h1>Apply for this job</h1><div class=row>"
                  + g.format(f"<label for=firstName>First Name{star}</label><input id=firstName name=firstName required>")
                  + g.format(f"<label for=phone>Mobile Phone{star}</label><label for=phone></label><div class=row><div>" + s2.format(n="mobilePhone.countryCode", v="Select", o="<option value=''>Select</option><option value=IN>India (+91)</option><option value=US>United States (+1)</option>")
                             + "</div><div><input name=mobilePhone.number id=mobilePhone.number required placeholder='Mobile Phone'></div></div><label id=ph-error class=error for=phone style='display:none'></label>")
                  + g.format("<label for=workExperience>Experience</label><div class=row><div><input name=workExperience.years id=workExperience><input readonly value=Years></div><div><select name=workExperience.months><option value=''>0</option><option>1</option></select><input readonly value=Months></div></div>")
                  + g.format("<label for=currentSalary>Current Salary</label><div class=row>" + s2.format(n="currentSalary.currency", v="INR", o="<option>INR</option><option>USD</option>") + "<input name=currentSalary.amount id=currentSalary></div>")
                  + g.format(f"<div><label for=field_Identifier>Gender{star}</label><select name=gender id=gender required><option value=''>Select</option><option>Female</option></select></div>")
                  + g.format("<label>Budgeted/Non-Budgeted</label><div><div><label><input type=radio name=bud value=1><span>Budgeted</span></label></div><div><label><input type=radio name=bud value=0><span>Non-Budgeted</span></label></div></div><label class=error for=bud></label>")
                  + "<div><label style='font-weight:bold'>Experience Details</label><div id=experienceDetails></div><a>+ Add Experience Details</a></div></div><div><p style='font-weight:bold'>Additional Information</p></div>"
                  "<div><div><div class=validation><label for=q1>How are you?</label><input id=q1 name=q1></div></div><div><div class=validation><label for=q2>Notice period</label><input id=q2 name=q2></div></div></div>"
                  "<div class=d-flex><input type=checkbox id=candidateConsent name=candidateConsent><span>By applying you accept the data processing terms</span></div><button>Submit</button></form>",
                  css=".select2-hidden-accessible{clip:rect(0 0 0 0);height:1px;width:1px;overflow:hidden;position:absolute;border:0;padding:0;margin:-1px}.select2-selection{display:inline-block;border:1px solid;width:90px;height:20px}")
    got = {d["name"]: d for d in fields}
    assert len(fields) == 13 - 1 and got["gender"]["question"] == "Gender*" and got["gender"]["need"] == "yes"
    assert got["mobilePhone.number"]["question"] == "Mobile Phone*" and [p["role"] for p in got["mobilePhone.number"]["parts"]] == ["code", "number"]
    assert got["mobilePhone.countryCode"]["kind"] == "select" and len(got["mobilePhone.countryCode"]["options"]) == 3
    assert got["workExperience.years"]["unit"] == "Years" and got["workExperience.years"]["question"] == "Experience"
    assert got["currentSalary.amount"]["question"] == "Current Salary" and [p["role"] for p in got["currentSalary.amount"]["parts"]] == ["currency", "amount"]
    assert got["bud"]["question"] == "Budgeted/Non-Budgeted" and [o["text"] for o in got["bud"]["options"]] == ["Budgeted", "Non-Budgeted"]
    assert got["q1"]["section"] == "Additional Information" and got["candidateConsent"]["question"] == "By applying you accept the data processing terms"


SPL = """<script>
const T = (tag, html) => customElements.define(tag, class extends HTMLElement { connectedCallback() { if (this.shadowRoot) return; this.attachShadow({mode: 'open'}).innerHTML = html(this); } });
T('spl-box', e => `<label for=i>${e.getAttribute('label')} *</label><div><input id=i required></div>`);
T('spl-inner', e => `<label id=l>${e.getAttribute('label')} *</label><button type=submit role=combobox aria-haspopup=listbox aria-expanded=false aria-labelledby=l>Select</button><div role=listbox hidden><div role=option>Yes</div></div>`);
T('spl-list', e => `<spl-inner label="${e.getAttribute('label')}"></spl-inner>`);
</script>"""


def test_fields_in_nested_shadow_roots_without_a_form_element(page):
    """SmartRecruiters: no <form>; the list is a submit-typed button one shadow root deeper."""
    fields = read(page, SPL + "<h2>Personal information</h2><spl-box label='First name'></spl-box><spl-box label=Email></spl-box><h2>Preliminary questions</h2><spl-list label='Are you authorized to work in India?'></spl-list><button>Submit</button>")
    assert [(d["question"], d["kind"], d.get("widget"), d["need"], d["section"]) for d in fields] == [
        ("First name *", "text", None, "yes", "Personal information"), ("Email *", "text", None, "yes", "Personal information"),
        ("Are you authorized to work in India? *", "select", "popup_list", "yes", "Preliminary questions")]


def test_transparent_choice_with_a_drawn_label(page):
    """PR 153: the real radio is transparent and its visible label is aria-hidden; a group that is not shown stays out."""
    fields = read(page, """<form><div class=row><label for=ai_grp>AI-Assisted Application Review*</label><div role=radiogroup id=ai_grp aria-required=true>
      <div class=o><input type=radio name=ai id=a1 value=yes required><label for=a1 aria-hidden=true>Yes, use AI</label></div><div class=o><input type=radio name=ai id=a2 value=no required><label for=a2 aria-hidden=true>No, opt out</label></div></div></div>
      <div class=o><input type=checkbox name=ok id=ok required><label for=ok aria-hidden=true>I agree *</label></div>
      <div style="display:none"><div role=radiogroup aria-label="Hidden group"><input type=radio name=h id=h1 required><label for=h1 aria-hidden=true>Yes</label></div></div></form>""",
                  css=".o{position:relative;height:32px}.o input{position:absolute;opacity:0;width:320px;height:32px}")
    offered = page.evaluate(js.COLLECT_JS)
    assert [(d["label"], d["kind"], d["required"]) for d in offered] == [("AI-Assisted Application Review*", "radio", True), ("I agree *", "checkbox", True)]
    assert [o["text"] for o in offered[0]["options"]] == ["Yes, use AI", "No, opt out"]
    assert [d["name"] for d in fields if not d["seen"]] == ["h"]   # required and folded away: said, never offered


def test_a_closed_section_with_required_questions_is_reported(page):
    fields = read(page, """<form><label>City *<input name=c></label><h3><button type=button aria-expanded=false aria-controls=p>Job questions</button></h3>
      <div id=p style="display:none"><label>Are you authorized? *<select name=a required><option value="">Select<option>Yes</select></label></div></form>""")
    d = by(fields, "Job questions")
    assert (d["kind"], d["widget"], d["need"], d["inside"]) == ("unknown", "closed_section", "yes", ["Are you authorized? *"])
    assert [x["name"] for x in page.evaluate(js.COLLECT_JS)] == ["c"]


def test_later_steps_of_a_wizard_are_folded_and_never_offered(page):
    fields = read(page, """<form><div><label>City *<input name=c></label><button type=button>Next</button></div>
      <div style="display:none"><label>State *<input name=s></label><label>Nickname<input name=n></label></div></form>""")
    assert [(d["name"], d["seen"], d.get("folded", False)) for d in fields] == [("c", True, False), ("s", False, True)]


@pytest.mark.parametrize("text,trap", [("Leave this field blank", True), ("Please keep this field empty", True), ("If you are human, do not fill this field", True), ("Bitte dieses Feld frei lassen", True),
                                       ("Leave this field blank if not applicable", False), ("Middle name (leave blank if none)", False), ("Do you want to leave your current job?", False),
                                       ("Do not complete this section if you prefer not to say", False), ("Do not enter anything in this box", True), ("Please don't fill this in", True)])
def test_trap_text(page, text, trap):
    fields = read(page, f"<form><label>City *<input name=a></label><label>{text}<input name=b></label></form>")
    assert next(d for d in fields if d["name"] == "b")["trap"] is trap
    assert ("b" in {d["name"] for d in page.evaluate(js.COLLECT_JS)}) is not trap


def test_an_action_menu_is_no_question(page):
    fields = read(page, """<form><label>City *<input name=a></label><button type=button aria-haspopup=menu>More</button><button type=button aria-haspopup=true>Share this job</button>
      <div style="cursor:pointer">Select all</div><a href="#x">Choose another job</a></form>""")
    assert [d["name"] for d in fields] == ["a"]


def test_a_mark_without_a_control_is_only_counted(page):
    read(page, "<form><label>City *<input name=a></label><div><p>Draw your signature *</p></div></form>")
    report = page.evaluate(reader.INVENTORY_JS)
    assert report["marks"] == 2 and [x["text"] for x in report["unmatched"]] == ["Draw your signature *"]
    tags = "() => [...document.querySelectorAll('[data-ajs]')].map(e => e.dataset.ajs)"
    page.evaluate("() => document.querySelector('input').setAttribute('data-ajs', 'e77')")
    page.evaluate(reader.INVENTORY_JS)
    assert page.evaluate(tags) == ["e77"]   # a measurement never renumbers what the filler is working on


@pytest.mark.parametrize("case", SHAPES, ids=[c["id"] for c in SHAPES])
def test_a_page_shape_is_described_completely(page, case):
    page.set_content(case["html"])
    at = page
    if case.get("frame"):
        page.wait_for_selector(f"iframe[name={case['frame']}]", state="attached")
        at = page.frame(case["frame"])
        at.wait_for_selector("input", state="attached")
    if case.get("late"):
        at.evaluate(reader.READER_JS)
        at.evaluate(case["late"])
    fields, offered, report = look(at), at.evaluate(js.COLLECT_JS), at.evaluate(reader.INVENTORY_JS)
    key = lambda d: d.get("name") or d.get("id")  # noqa: E731
    wanted = {name: (says[0], says[1], says[2] if len(says) > 2 else {}) for name, says in case["says"].items()}
    assert {key(d) for d in offered} == {n for n, (_, _, more) in wanted.items() if n[0] != "?" and more.get("offer", True)}
    for name, (question, need, more) in wanted.items():
        d = next(d for d in fields if (d["question"] == name[1:] if name[0] == "?" else key(d) == name))
        assert question[1:] in d["question"].lower() if question[0] == "~" else d["question"] == question
        assert d["need"] in need.split("|"), (name, d["need"], d["need_why"])
        got = {**d, "roles": [p["role"] for p in d["parts"]]}
        assert {k: got.get(k) for k in more if k != "offer"} == {k: v for k, v in more.items() if k != "offer"}, name
    assert [x["text"] for x in report["unmatched"]] == case["unmatched"] and report["error"] == ""


def test_a_large_form_is_read_quickly(page):
    rows = "".join(f"<div class=r><label for=f{i}>Question number {i} about you? *</label><div><input id=f{i} name=n{i}></div></div>" for i in range(250))
    lists = "".join(f"<div><label>List {i} *<select name=s{i}>{''.join(f'<option>Value {k}</option>' for k in range(250))}</select></label></div>" for i in range(8))
    page.set_content(f"<form>{rows}{lists}</form>")
    ms = page.evaluate("() => { const t = performance.now(); (" + reader.READER_JS + ")(); return performance.now() - t; }")
    assert ms < 9000, ms   # about 0.3 s on a free machine; this only catches a reader that slows down with the square of the form


def test_the_filler_reads_through_the_same_reader(page):
    read(page, "<form><table><tr><td>City *</td><td><input name=a></td></tr></table></form>")
    d, = cb._collect(page)
    assert d["label"] == "City *" and d["required"] is True and d["question"] == "City *"


def test_a_form_that_is_still_fading_in_is_read(page):
    fields = read(page, "<div class=m><form><label>City *<input name=a></label></form></div>", css="@keyframes f{from{opacity:0}to{opacity:1}}.m{animation:f 4s steps(2,jump-none)}")
    assert [d["seen"] for d in fields] == [True]


@pytest.mark.parametrize("body,groups", [
    ("<div><p>Can you travel? *</p><div><input type=radio> Yes</div><div><input type=radio> No</div></div><div><p>Can you drive? *</p><div><input type=radio> Yes</div><div><input type=radio> No</div></div>",
     [("Can you travel? *", ["Yes", "No"]), ("Can you drive? *", ["Yes", "No"])]),
    ("<fieldset><legend>Can you travel? *</legend><label style='display:none'><input type=radio name=t value=''>Unset</label><label><input type=radio name=t value=1>Yes</label><label><input type=radio name=t value=0>No</label></fieldset>",
     [("Can you travel? *", ["Unset", "Yes", "No"])]),
    ("<p>Can you travel? *</p><input type=radio name=t value=1> Yes <input type=radio name=t value=0> No<p>Can you drive? *</p><input type=radio name=d value=1> Yes <input type=radio name=d value=0> No",
     [("Can you travel? *", ["Yes", "No"]), ("Can you drive? *", ["Yes", "No"])]),
], ids=["no name", "a hidden option", "plain text options"])
def test_radio_groups(page, body, groups):
    fields = [d for d in read(page, f"<form>{body}</form>") if d["kind"] == "radio"]
    assert [(d["question"], [o["text"] for o in d["options"]]) for d in fields] == groups


def test_the_same_name_inside_two_components_is_two_questions(page):
    """Both shadow roots call their radio buttons 'choice'; a tick box drawn over an aria-hidden native one is one box."""
    fields = read(page, """<script>customElements.define('q-r', class extends HTMLElement { connectedCallback() { this.attachShadow({mode: 'open'}).innerHTML = '<fieldset><legend>' + this.title + ' *</legend><label><input type=radio name=choice value=1>Yes</label><label><input type=radio name=choice value=0>No</label></fieldset>'; } });</script>
      <form><q-r title="Can you travel?"></q-r><q-r title="Can you drive?"></q-r><div><button type=button role=checkbox aria-checked=false id=cb style="width:20px;height:20px"></button><input type=checkbox aria-hidden=true tabindex=-1 style="position:absolute;opacity:0;pointer-events:none"><label for=cb>I agree *</label></div></form>""")
    assert [(d["kind"], d["question"]) for d in fields] == [("radio", "Can you travel? *"), ("radio", "Can you drive? *"), ("checkbox", "I agree *")]


def test_a_hidden_list_is_not_mistaken_for_its_neighbour(page):
    fields = read(page, """<form><div><label for=a>Country *</label><select id=a name=a class=form-select><option value="">Select<option>India</select></div>
      <div><label for=u>US state</label><select id=u name=u style="display:none"><option>Ohio</select><select name=p class=form-select aria-label="Province"><option value="">Select<option>Goa</select></div></form>""")
    assert [d["name"] for d in fields if d["seen"]] == ["a", "p"]


@pytest.mark.parametrize("option,value,placeholder", [("Select", "", True), ("-- Country --", "0", True), ("Any", "-1", True), ("No", "-1", False), ("Choose not to answer", "x", False), ("None", "none", False), ("Bitte ausw\u00e4hlen", "0", True), ("0", "0", False)])
def test_which_first_option_is_no_answer(page, option, value, placeholder):
    d, = read(page, f'<form><label>Pick *<select name=a><option value="{value}">{option}</option><option value=y>Yes</option></select></label></form>')
    assert d["options"][0]["placeholder"] is placeholder


def test_a_page_about_another_person_keeps_its_section(page):
    fields = read(page, "<form><h1>References</h1><label>Name *<input name=a></label><label>Email *<input name=b></label></form>", title="References - Acme careers")
    assert {d["section"] for d in fields} == {"References"}


# kit -> what is asked, as (question, kind, needed), "+" = the filler may answer it today
KIT_SAYS = {
    "antd": ["+Full name text", "Start date text", "+Level select"],
    "mui": ["+Full name * text", "+I agree * checkbox", "+Level * select"],
    "angular": ["+Full name * text", "+Can you relocate? * radio", "+Level * select", "Notice buyout possible * unknown"],
    "vuetify": ["+Full name * text", "+Level * select"],
    "headless": ["+Skills * text", "+Shift * radio", "+Level * select", "Relocate? * unknown"],
    "chosen": ["+Name * text", "Level * unknown"],
    "intl phone": ["+Phone number * text", "+Name * text"],
    "gform": ["+Full name * text", "+Terraform checkbox", "+Ansible checkbox", "+Level * select"],
    "typeform-ish": ["+What is your notice period?* text"],
    "wizard horizontal": ["+City * text"],
    "two languages": ["+First name / Vorname * text", "+Salary expectation (gross, per year) * text"],
    "nested sections": ["+Company * text", "+From * text", "+Company * text", "+From * text", "+Name * text", "+Phone * text"],
}


@pytest.mark.parametrize("kit", KITS)
def test_component_kits(page, kit):
    body, css = KITS[kit]
    fields = [d for d in read(page, body, css=css) if d["seen"]]
    offered = {(d["question"], d["kind"]) for d in page.evaluate(js.COLLECT_JS)}
    assert [("+" if (d["question"], d["kind"]) in offered else "") + f'{d["question"]} {d["kind"]}' for d in fields] == KIT_SAYS[kit]
    assert all(d["need"] == "yes" for d in fields) and page.evaluate(reader.INVENTORY_JS)["unmatched"] == []

PRESSED = "<div class=q><p id=q1>{q}</p><ul aria-labelledby=q1>{b}</ul></div>"
PILLS = "".join(f"<li><button type=button aria-pressed=false>{x}</button></li>" for x in ("Platform", "Data", "Security"))


@pytest.mark.parametrize("question,kind", [("Which team would you like to join? *", "radio"), ("Which team would you like to join?", None), ("Select all that apply: teams *", "unknown")])
def test_buttons_that_say_whether_they_are_pressed(page, question, kind):
    """With a required mark they are a choice; without one they may be a filter; several answers are no single choice."""
    fields = read(page, "<form><label>City *<input name=c></label>" + PRESSED.format(q=question, b=PILLS) + "<button>Submit application</button></form>")
    hits = [d for d in fields if d["question"] == question]
    assert [d["kind"] for d in hits] == ([kind] if kind else [])
    if kind:
        assert hits[0]["need"] == "yes"
    if kind == "radio":
        assert [o["text"] for o in hits[0]["options"]] == ["Platform", "Data", "Security"]


def test_the_filler_gets_a_switch_as_yes_or_no_and_an_untouched_one_has_no_answer(page):
    read(page, "<form><label>City *<input name=c></label><div><span id=l>Willing to relocate *</span><button type=button role=switch aria-checked=false aria-labelledby=l style='width:40px;height:20px'></button></div></form>")
    def switch():
        return next(d for d in page.evaluate(js.COLLECT_JS) if d.get("widget") == "switch")
    d = switch()
    assert (d["kind"], d["required"], d["checked"], [o["text"] for o in d["options"]]) == ("radio", True, False, ["Yes", "No"])
    assert cb._apply_control(page, d, "choose", 1) and [o["checked"] for o in switch()["options"]] == [False, True]
    assert cb._apply_control(page, switch(), "choose", 0) is False   # this one does not react: never "filled"


def test_what_stands_in_the_way_of_submit(page):
    """A read-only empty box, a hidden list and a closed section with an open question stop the form; answered ones do not."""
    import career_apply_blanks as blanks
    body = """<form><label>City *<input name=c></label><label>Start date *<input name=s readonly {v}></label>
      <h3><button type=button aria-expanded=false aria-controls=b1 onclick="b1.hidden=false;this.setAttribute('aria-expanded',true)">More about you</button></h3><div id=b1 hidden><label>Notice period *<input name=n {v}></label></div><button>Submit application</button></form>"""
    read(page, body.format(v=""))
    assert [d["question"] for d in blanks.standing(page)] == ["Start date *", "More about you"]
    opened = []
    assert blanks.open_section(page, opened) and opened == ["More about you"] and not blanks.open_section(page, opened)
    assert [d["question"] for d in blanks.standing(page)] == ["Start date *"]
    read(page, body.format(v="value=x"))
    assert blanks.standing(page) == []
