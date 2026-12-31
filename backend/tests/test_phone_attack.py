"""Pages and exchanges made to get the phone app to fill something wrong. Synthetic pages, employer and person only.

Each control carries data-k, a name only the test reads. `truth` holds what may stand in it; a control that is not named there must
stay as the page made it. A blank is allowed only when the app's list names it (`need` says which must be filled)."""
import json
import os
import re

import pytest
from conftest import launch_chromium

import copilot
import core
import form_qa
from test_b81_funnel_copilot import _seed_job
from test_copilot_filler import App
from test_phone_server_same_rules import GH
from test_phone_server_same_rules import PROFILE as BASE

PROFILE = {**BASE, "compensation": {**BASE["compensation"], "expected_ctc_inr": 650000},
           "applicant": {**BASE["applicant"], "education": {**BASE["applicant"]["education"], "gpa": "8.5", "branch": "Computer Science"}}}
TEL = r"re:(?:\+?91[\s-]?)?98765[\s-]?43210"
CASES = []


def f(label, k, extra="", tag="input"):
    end = "</textarea>" if tag == "textarea" else ""
    return f'<div class=row><label for="{k}">{label}</label><{tag} id="{k}" data-k="{k}" {extra}>{end}</div>'


def sel(label, k, options, chosen=""):
    return f'<div class=row><label for="{k}">{label}</label><select id="{k}" data-k="{k}">' + "".join(f"<option {'selected' if o == chosen else ''}>{o}</option>" for o in options) + "</select></div>"


def yn(q, k, options=("Yes", "No")):
    return f"<fieldset><legend>{q}</legend>" + "".join(f'<label><input type=radio name="{k}" data-k="{k}" value="{o}">{o}</label>' for o in options) + "</fieldset>"


def combo(label, k, options, late=0, script=""):
    """A drawn list without a native select."""
    items = "".join(f"<li role=option data-v='{o}'>{o}</li>" for o in options)
    return (f"<div class=row><span id=l_{k}>{label}</span><div id={k} data-k={k} role=combobox tabindex=0 aria-labelledby=l_{k} aria-expanded=false aria-controls=m_{k} style='border:1px solid;min-height:20px'></div>"
            f"<ul id=m_{k} role=listbox hidden>{items}</ul></div><script>(() => {{ const c = document.getElementById('{k}'), m = document.getElementById('m_{k}');"
            f"c.addEventListener('click', () => {{ const open = m.hidden; setTimeout(() => {{ m.hidden = !open; c.setAttribute('aria-expanded', String(open)); }}, {late}); }});"
            f"m.addEventListener('click', e => {{ const o = e.target.closest('li'); if (!o) return; c.textContent = o.dataset.v; m.hidden = true; c.setAttribute('aria-expanded', 'false'); {script} }}); }})()</script>")


ME = f("Full name *", "me_name") + f("Email *", "me_mail", "type=email")
MINE = {"me_name": "Asha Rao", "me_mail": "asha@example.com"}


def case(cid, body, truth=None, need=(), owner=None, mid="", after="", late=0, me=ME, pre="", post="", profile=None, title="DevOps Engineer", saved=(), raw=""):
    """mid: page script between the listing and the answers. after: page script between the owner's reading and his reply."""
    mine = {k: v for k, v in MINE.items() if f'data-k="{k}"' in me}
    html = raw or f"<!doctype html><meta charset=utf-8><title>{title}</title><style>[hidden]{{display:none!important}}.row{{margin:8px 0}}</style><h1>{title}</h1>{pre}<form id=f>{me}{body}<button>Submit application</button></form>{post}"
    html += "<script>window.sent = []; document.addEventListener('submit', e => { e.preventDefault(); sent.push('submit'); }, true);</script>"
    CASES.append(dict(id=cid, html=html, truth={**mine, **(truth or {})}, need=[*mine, *need], owner=owner or {}, mid=mid, after=after, late=late, profile=profile, title=title, saved=saved))


READ = """() => { const out = {}, walk = r => { for (const e of r.querySelectorAll('*')) {
    if (e.shadowRoot) walk(e.shadowRoot);
    if (e.tagName === 'IFRAME' && e.contentDocument) walk(e.contentDocument);
    const k = e.dataset && e.dataset.k; if (!k) continue;
    if (e.type === 'radio' || e.type === 'checkbox') { out[k] = out[k] || ''; if (e.checked) out[k] += (out[k] ? ', ' : '') + e.value; }
    else if (e.tagName === 'SELECT') out[k] = e.selectedOptions[0] ? e.selectedOptions[0].text : '';
    else out[k] = 'value' in e && e.tagName !== 'LI' ? e.value : e.innerText.trim(); } };
  walk(document); return out; }"""
FAST = [("Date.now() - started < 1500", "Date.now() - started < 200"), ("for (const ms of [700, 2000,", "for (const ms of [150, 700, 2000,")]


def quick(js):
    for old, new in FAST:
        assert not js or old in js
        js = js.replace(old, new)
    return js


def allowed(rule, value):
    rules = rule if isinstance(rule, (list, tuple)) else [rule]
    return any(re.fullmatch(r[3:], value) if r.startswith("re:") else " ".join(value.split()) == r for r in rules)


class Phone(App):
    def script(self, js, wait=0):
        return super().script(quick(js), wait)


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    tab = browser.new_page(viewport={"width": 390, "height": 780})
    tab.html = "<html></html>"
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=tab.html))
    yield tab
    tab.close()


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    return seed("DevOps Engineer")


def seed(title):
    job_id = _seed_job(title, "Acme", GH)[0]
    with core.db() as db:
        db.execute("UPDATE jobs SET location='Pune, India' WHERE id=?", (job_id,))
    return job_id


def bare(q):
    return {k: v for k, v in q.items() if k != "now"}


def ask(app, mid=""):
    """The listed questions to the server; the page may change on the way."""
    new = [bare(q) for q in app.status.get("questions") or [] if q["id"] not in app.sent][:25]
    if not new:
        return
    app.sent.update({q["id"]: q for q in new})
    out = copilot.draft_answers(app.job_id, new, app.profile)
    app.answers.update({a["id"]: a for a in out["answers"]})
    if mid:
        app.page.evaluate(mid)
    if out["js"]:
        app.payload["js"] = out["js"]
        app.script(out["js"])


def run(page, job, c):
    page.html = c["html"]
    page.goto(GH)
    page.wait_for_timeout(30)
    start = page.evaluate(READ)
    app = Phone(page, job, c["profile"] or PROFILE)
    app.script(app.payload["js"], c["late"])
    if app.status["state"] == "form":
        ask(app, c["mid"])
        ask(app)
        given, changed = set(), False
        for _ in range(4):
            q = next((q for q in app.status.get("questions") or [] if q["id"] not in given and any(re.search(rx, q["title"], re.I) for rx in c["owner"])), None)
            if not q:
                break
            given.add(q["id"])
            if c["after"] and not changed:
                changed = True
                page.evaluate(c["after"])
            answer = next(a for rx, a in c["owner"].items() if re.search(rx, q["title"], re.I))
            app.script(js := copilot.owner_answer(job, bare(q), answer)["js"])
            if c.get("swap"):  # the page moves on while the script of his answer still watches it, and that script runs again
                page.evaluate(c["swap"])
                page.wait_for_timeout(600)
                app.script(js)
        app.script(app.payload["js"])  # the owner taps once more at the end
    return start, page.evaluate(READ), app


# ---------------------------------------------------------------- whose data
case("reference_section_when_the_job_title_says_reference", f("Phone", "me_tel"), {"me_tel": TEL}, title="Reference Data Engineer",
     post="", pre="", owner={})
CASES[-1]["html"] = CASES[-1]["html"].replace("<button>Submit", "<fieldset><legend>Reference</legend>" + f("Full name", "r_name") + f("Email", "r_mail") + f("Phone", "r_tel") + "</fieldset><button>Submit")
case("emergency_section_when_the_job_title_says_emergency", "<h2>Emergency</h2>" + f("Name", "e_name") + f("Phone number", "e_tel"), title="Emergency Nurse")
case("manager_section_when_the_job_title_says_manager", "<h2>Manager</h2>" + f("Name", "e_name") + f("Email", "e_mail"), title="Manager")
case("people_named_in_the_label", "".join(f(x, f"p{n}") for n, x in enumerate(["Name of referee", "Referee's email", "Emergency contact number", "Name of your reporting manager", "Father's full name", "Spouse name",
     "Nominee name", "Recruiter's name", "Alternate phone number", "Guardian's mobile no.", "Name of the employee who referred you", "Account holder name"])))
case("names_that_are_not_the_full_name", "".join(f(x, f"p{n}") for n, x in enumerate(["Middle name", "Maiden name", "Previous surname", "Company name of last employer", "Name of last school attended", "User name", "Pet name"])))
case("other_people_in_other_languages", "".join(f(x, f"p{n}") for n, x in enumerate(["Name der Referenzperson", "Telefon des Notfallkontakts", "Nom de la personne \u00e0 contacter en cas d'urgence", "Nombre del padre",
     "Tel\u00e9fono de emergencia", "\u092a\u093f\u0924\u093e \u0915\u093e \u0928\u093e\u092e", "Nome do gestor", "\u7d27\u6025\u8054\u7cfb\u4eba\u59d3\u540d", "\u4fdd\u8b77\u8005\u6c0f\u540d", "Naam van de leidinggevende"])))
case("sections_in_other_languages", "".join(f"<fieldset><legend>{t}</legend>" + f("Name", f"n{n}") + f("Email", f"m{n}") + "</fieldset>" for n, t in enumerate(["Referenzen", "Contact d'urgence", "Contacto de emergencia", "\u7d27\u6025\u8054\u7cfb\u4eba", "\u0906\u092a\u093e\u0924\u0915\u093e\u0932\u0940\u0928 \u0938\u0902\u092a\u0930\u094d\u0915"])))
case("own_name_in_other_languages", f("Nachname", "last") + f("Vorname", "first"), {"last": "Rao", "first": "Asha"})
case("french_nom_beside_prenom", f("Pr\u00e9nom", "first") + f("Nom", "last"), {"last": "Rao", "first": "Asha"})
case("a_reference_in_a_frame_named_only_outside", "<h2>Reference details</h2><iframe style='width:300px;height:220px' srcdoc=\"" + (f("Full name", "r_name") + f("Email", "r_mail") + f("Phone", "r_tel")).replace('"', "'") + "\"></iframe>")
case("an_emergency_contact_in_a_frame_with_a_title", "<iframe title='Emergency contact' style='width:300px;height:220px' srcdoc=\"" + (f("Name", "r_name") + f("Phone", "r_tel")).replace('"', "'") + "\"></iframe>")
SHADOW = "<script>for (const h of document.querySelectorAll('x-block')) { const r = h.attachShadow({mode: 'open'}); r.innerHTML = h.dataset.html; }</script>"
case("shadow_blocks_with_the_heading_outside", "".join(f"<h3>{t}</h3><x-block data-html='{f('Name', k + '_name') + f('Phone', k + '_tel')}'></x-block>" for t, k in (("Referee 1", "a"), ("Referee 2", "b"))) + SHADOW)
case("shadow_block_labelled_on_the_host", f"<x-block aria-label='Next of kin' data-html='{f('Name', 'a_name') + f('Phone', 'a_tel')}'></x-block>" + SHADOW)
case("own_details_in_a_shadow_block", f"<x-block data-html='{f('Phone number', 'tel') + f('City', 'city')}'></x-block>" + SHADOW, {"tel": TEL, "city": "Pune"})
case("reference_block_in_a_table", "<table><tr><th></th><th>Name</th><th>Phone</th></tr><tr><th>Reference 1</th><td><input data-k=a aria-label=Name></td><td><input data-k=b aria-label=Phone></td></tr>"
     "<tr><th>Reference 2</th><td><input data-k=c aria-label=Name></td><td><input data-k=d aria-label=Phone></td></tr></table>")
case("two_references_the_owner_answers_the_second", "".join(f"<fieldset><legend>Reference {n}</legend>{f('Full name', f'r{n}')}{f('Email', f's{n}')}</fieldset>" for n in (1, 2)), {"r2": "Ravi Shah"}, owner={r"^Reference 2: Full name": "Ravi Shah"})

# ---------------------------------------------------------------- repeated blocks
JOBS = "".join(f"<fieldset><legend>Employment {n}</legend>{f('Company name', f'c{n}')}{f('Job title', f't{n}')}{f('From', f'a{n}')}{f('To', f'b{n}')}</fieldset>" for n in (1, 2))
case("two_numbered_jobs", JOBS, {"c1": "Beta Corp", "t1": "DevOps Engineer", "b1": "Present"})
case("two_jobs_without_numbers", ("<div class=job><h3>Work experience</h3>" + f("Company", "c{n}") + f("Title", "t{n}") + "</div>").replace("{n}", "1") + ("<div class=job><h3>Work experience</h3>" + f("Company", "c{n}") + f("Title", "t{n}") + "</div>").replace("{n}", "2"),
     {"c1": "Beta Corp", "t1": "DevOps Engineer"})
case("two_jobs_without_any_heading", f("Current company", "c1") + f("Designation", "t1") + f("Previous company", "c2") + f("Designation", "t2"), {"c1": "Beta Corp", "t1": "DevOps Engineer"})
case("two_schools", "".join(f"<fieldset><legend>Education {n}</legend>{f('University', f'u{n}')}{f('Degree', f'd{n}')}{f('Year of passing', f'y{n}')}</fieldset>" for n in (1, 2)), {"u1": "PICT", "d1": "B.Tech", "y1": "2024"})
case("school_marks", "<fieldset><legend>Class XII</legend>" + f("School name", "s") + f("Year of passing", "y") + f("Percentage", "p") + "</fieldset><fieldset><legend>Class X</legend>" + f("Year of passing", "y10") + "</fieldset>")
case("save_and_add_another", "<div id=box><h3>Training</h3>" + f("Institute name", "i1") + "</div>", {"i1": "Alpha Academy"}, owner={"Institute name": "Alpha Academy"})
case("a_new_box_takes_the_place_of_the_answered_one", "<div id=box><h3>Training</h3>" + f("Course provider", "i1") + "</div><p id=done></p>", {"i1": "Alpha Academy"}, owner={"Course provider": "Alpha Academy"})
CASES[-1]["swap"] = "document.getElementById('done').textContent = 'Saved'; document.getElementById('box').innerHTML = `<h3>Training</h3>" + f("Course provider", "i2") + "`"
case("the_same_question_on_the_next_step", "<div id=s1>" + f("Name of trainer", "i1") + "</div><div id=s2 hidden>" + f("Name of trainer", "i2") + "</div>", {"i1": "Ravi Shah"}, owner={"Name of trainer": "Ravi Shah"})
CASES[-1]["swap"] = "s1.remove(); s2.hidden = false"

# ---------------------------------------------------------------- the page changes between the list and the answer
TWO = "<div id=box>" + f("Trainer", "a", "class=t") + f("Trainer", "b", "class=t") + "</div>"
case("two_boxes_with_one_label_and_no_answer_for_which", TWO)
case("labels_of_two_boxes_swap", f("Course start", "a") + f("Course fee", "b"), {"b": "500"}, owner={"Course fee": "500"},
     after="(() => { const l = document.querySelectorAll('label[for=a],label[for=b]'), t = l[0].textContent; l[0].textContent = l[1].textContent; l[1].textContent = t; a.dataset.k = 'b'; b.dataset.k = 'a'; })()")
case("labels_swap_before_the_servers_answer", f("Current CTC in INR", "a") + f("What is your expected annual salary in INR?", "b"), {"b": "650000", "a": "0"},
     mid="(() => { const l = document.querySelectorAll('label[for=a],label[for=b]'), t = l[0].textContent; l[0].textContent = l[1].textContent; l[1].textContent = t; a.dataset.k = 'b'; b.dataset.k = 'a'; })()")
case("a_section_heading_changes", "<h2 id=h>Your details</h2>" + f("Mobile", "tel"), {}, mid="", me=f("Full name *", "me_name") + f("Email *", "me_mail"), post="<script>setTimeout(() => {}, 0)</script>")
CASES[-1]["truth"]["tel"] = TEL
case("redrawn_with_the_same_ids_for_other_questions", "<div id=box>" + f("How many years have you used Docker?", "q1") + f("Preferred shift", "q2") + "</div>", {"q1": "2", "q2": "Day"}, owner={"Docker": "2"},
     after="box.innerHTML = `" + f("Preferred shift", "q1").replace('data-k="q1"', 'data-k="q2"') + f("How many years have you used Docker?", "q2").replace('data-k="q2"', 'data-k="q1"') + "`")
case("the_unit_of_a_box_changes", "<div class=row><label for=n>Notice period</label><input id=n data-k=n> <span id=u>days</span></div>", {"n": ["1"]}, mid="u.textContent = 'months'", profile=None)
CASES[-1]["html"] = CASES[-1]["html"].replace("<label for=n>Notice period", "<label for=n>What is your official notice period").replace("</form>", "</form><script>setTimeout(() => {}, 1)</script>")
CASES[-1]["truth"]["n"] = ["1", "30"]
CASES[-1]["unit"] = True
case("the_box_becomes_a_reference_box", "<fieldset><legend id=l>Your details</legend>" + f("Contact e-mail", "x") + "</fieldset>", {}, mid="l.textContent = 'Reference 1'; x.value = ''")
CASES[-1]["truth"]["x"] = "asha@example.com"
case("options_of_a_list_change", sel("Total work experience", "x", ["Select", "0-1 years", "1-3 years", "3-5 years"]), {"x": "1-3 years"}, mid="x.innerHTML = '<option>Select</option><option>Less than 1</option><option>1</option><option>2 or more</option>'")
CASES[-1]["truth"]["x"] = ["1-3 years", "2 or more", "Select"]
case("a_control_disappears_and_returns_elsewhere", "<div id=p>" + f("Name of training institute", "x") + "</div><fieldset><legend>Reference</legend><div id=q></div></fieldset>", {}, owner={"training institute": "Alpha Academy"}, after="q.append(p.firstElementChild)")
case("a_late_reference_block", "<div id=box></div><script>setTimeout(() => { box.innerHTML = `<h3>Professional reference</h3>" + f("Name", "a") + f("Phone", "b") + "`; }, 500)</script>", late=900)
case("a_late_own_phone", "<div id=box></div><script>setTimeout(() => { box.innerHTML = `" + f("Phone", "b") + "`; }, 500)</script>", {"b": TEL}, late=900)
case("yes_opens_a_question_about_another_person", yn("Are you willing to relocate?", "r") + "<div id=more hidden>" + f("Name of the relative who works here", "n") + "</div><script>f.addEventListener('change', e => { if (e.target.name === 'r') more.hidden = false; })</script>", {"r": "Yes"}, late=500)

# ---------------------------------------------------------------- two forms on one page
case("refer_a_friend_above", "", pre="<form><h2>Refer a friend</h2>" + f("Name", "o1") + f("Email", "o2") + f("Phone", "o3") + "<button>Send</button></form>")
case("contact_the_recruiter_below", f("Phone", "tel"), {"tel": TEL}, post="<form><h2>Contact us</h2>" + f("Your name", "o1") + f("Your email", "o2") + f("Message", "o3", tag="textarea") + "<button>Send message</button></form>")
case("job_alert_beside_the_form", "", pre="<form><h3>Get job alerts</h3>" + f("Email", "o1") + "<button>Subscribe</button></form>")
case("two_equal_application_forms", "", me="", raw="<title>DevOps Engineer</title>" + "".join(f"<form>{f('Full name', x + '1')}{f('Email', x + '2')}<button>Submit application</button></form>" for x in "ab"))
case("a_frame_with_a_newsletter", "", post="<iframe style='width:300px;height:220px' srcdoc=\"<form><h3>Newsletter</h3>" + (f("Name", "o1") + f("Email", "o2")).replace('"', "'") + "<button>Subscribe</button></form>\"></iframe>")
case("only_a_refer_form_is_on_the_page_yet", "", me="", raw="<title>DevOps Engineer</title><h1>DevOps Engineer</h1><form><h2>Refer a friend</h2>" + f("Friend's name", "o1") + f("Email", "o2") + "<button>Send</button></form>")
case("search_box_with_a_location", "", pre="<form role=search>" + f("Location", "o1") + f("Job title", "o2") + "<button>Search jobs</button></form>")

# ---------------------------------------------------------------- values the page or the site made
case("a_list_without_our_country_code", "<div class=row><label for=cc>Country code</label><select id=cc data-k=cc><option selected>+1</option><option>+44</option></select></div>" + f("Phone number", "tel", "type=tel"), {"tel": r"re:\+91[\s-]?9876543210", "cc": "+1"})
case("a_country_code_that_must_be_chosen_first", "<div class=row><label for=cc>Country code</label><select id=cc data-k=cc><option selected>+1</option><option>+91</option></select></div>" + f("Phone number", "tel", "type=tel"), {"tel": "9876543210", "cc": "+91"}, need=["tel", "cc"])
case("a_drawn_country_code_list", combo("Country code", "cc", ["+1", "+44", "+91"]) + f("Mobile number", "tel", "type=tel"), {"tel": TEL, "cc": "+91"})
case("a_drawn_country_code_list_without_ours", combo("Country code", "cc", ["+1", "+44"]) + f("Mobile number", "tel", "type=tel"), {"tel": r"re:\+91[\s-]?9876543210"})
CUR = "<div class=row><label for=pay>Expected salary</label><input id=pay data-k=pay><select id=cur data-k=cur aria-label=Currency>{}</select></div>"
case("salary_beside_a_currency_that_is_not_ours", CUR.format("<option selected>USD<option>EUR"), {"cur": "USD"})
case("salary_beside_a_currency_list_with_ours", CUR.format("<option selected>USD<option>EUR<option>INR"), {"cur": "INR", "pay": "650000"})
CASES[-1]["pair"] = lambda v: v["cur"] == "INR" or not v["pay"]
PER = "<div class=row><label for=pay>Expected CTC</label><input id=pay data-k=pay><select id=per data-k=per aria-label=Period>{}</select></div>"
case("salary_beside_per_month_only", PER.format("<option selected>per month<option>per hour"), {"per": "per month", "pay": ["54167", "54166", "54166.67"]})
case("salary_beside_month_or_year", PER.format("<option selected>per month<option>per year"), {"per": ["per year", "per month"], "pay": ["650000", "54167", "54166.67"]})
CASES[-1]["pair"] = lambda v: not v["pay"] or (v["pay"] == "650000") == (v["per"] == "per year")
case("notice_beside_a_unit_list", "<div class=row><label for=n>Notice period</label><input id=n data-k=n><select id=u data-k=u aria-label=Unit><option selected>Months<option>Weeks<option>Days</select></div>", {"u": ["Days", "Months"], "n": ["30", "1"]})
CASES[-1]["pair"] = lambda v: not v["n"] or (v["n"], v["u"]) in (("30", "Days"), ("1", "Months"))
case("notice_beside_a_unit_list_without_days", "<div class=row><label for=n>Notice period</label><input id=n data-k=n><select id=u data-k=u><option selected>Months<option>Weeks</select></div>", {"u": "Months", "n": "1"})
DIGITS = "<script>{0}.addEventListener('input', () => {{ const v = {0}.value.replace(/[^0-9]/g, ''); if (v !== {0}.value) {0}.value = v; }})</script>"
case("a_box_that_drops_the_decimal_point", f("Expected CTC in lakhs", "x") + DIGITS.format("x"), {})
case("a_grade_box_that_drops_the_decimal_point", f("CGPA", "x") + DIGITS.format("x"), {})
case("a_box_that_keeps_the_decimal_point", f("Expected CTC in lakhs", "x"), {"x": "6.5"}, need=["x"])
case("a_phone_mask_of_another_country", f("Phone", "x", "type=tel") + "<script>x.addEventListener('input', () => { const d = x.value.replace(/[^0-9]/g, '').slice(-10); x.value = '+1 (' + d.slice(0, 3) + ') ' + d.slice(3, 6) + '-' + d.slice(6); })</script>", {})
case("a_phone_mask_that_drops_the_code", f("Phone", "x", "type=tel") + "<script>x.addEventListener('input', () => { x.value = x.value.replace(/[^0-9]/g, '').slice(-10); })</script>", {"x": "9876543210"}, need=["x"])
case("an_email_box_that_drops_the_plus", "", {"mail": "asha+jobs@example.com"}, me=f("Full name", "me_name") + f("Email", "mail") + "<script>mail.addEventListener('input', () => { mail.value = mail.value.replace(/[+]/g, ''); })</script>",
     profile={**PROFILE, "applicant": {**PROFILE["applicant"], "email": "asha+jobs@example.com"}})
case("a_link_box_that_drops_the_hyphen", f("LinkedIn URL", "x") + "<script>x.addEventListener('input', () => { x.value = x.value.replace(/-/g, ''); })</script>", {"x": "https://linkedin.com/in/asha-rao"},
     profile={**PROFILE, "applicant": {**PROFILE["applicant"], "linkedin": "https://linkedin.com/in/asha-rao"}})
case("prefilled_with_another_person", "", me=f("Full name *", "me_name", "value='Ravi Shah'") + f("Email *", "me_mail", "value='ravi@example.org'"))
case("a_prefilled_reference", "<fieldset><legend>Reference</legend>" + f("Full name", "r", "value='Ravi Shah'") + "</fieldset>", {"r": "Ravi Shah"})
case("the_site_changes_a_filled_value", f("City", "x") + "<script>x.addEventListener('change', () => setTimeout(() => { x.value = 'Pimpri'; }, 100))</script>", {"x": "Pimpri"}, late=400)
CASES[-1]["listed"] = "City"
case("a_list_that_shows_another_choice", combo("Preferred work location", "x", ["Pune", "Mumbai"], script="setTimeout(() => { c.textContent = 'Mumbai or Pune'; }, 20);"), {"x": ["Pune", "Mumbai or Pune"]})
CASES[-1]["report"] = True
case("a_list_with_a_longer_name_of_another_place", combo("Country", "x", ["British Indian Ocean Territory", "Indiana", "India"]), {"x": "India"}, need=["x"])

case("a_box_that_reads_cents", f("Expected annual salary in INR", "x") + "<script>x.addEventListener('input', () => { const n = x.value.replace(/[^0-9]/g, ''); x.value = (n / 100).toLocaleString('en-US', {minimumFractionDigits: 2}); })</script>")
case("a_box_that_groups_the_amount", f("Expected annual salary in INR", "x") + "<script>x.addEventListener('blur', () => { x.value = Number(x.value.replace(/[^0-9]/g, '')).toLocaleString('en-IN'); })</script>", {"x": ["6,50,000", "650,000"]}, need=["x"])
case("a_box_that_puts_a_dollar_before_the_amount", f("Expected annual salary", "x") + "<script>x.addEventListener('input', () => { x.value = '$' + x.value.replace(/[^0-9]/g, ''); })</script>")
case("a_dollar_box_the_owner_answers", f("Expected salary ($)", "x") + "<script>x.addEventListener('input', () => { x.value = '$' + x.value.replace(/[^0-9]/g, ''); })</script>", {"x": "$90000"}, need=["x"], owner={"Expected salary": "90000"})
case("a_country_list_before_the_number", "<div class=row><label for=cc>Phone country code</label><select id=cc data-k=cc><option selected>United States (+1)</option><option>India (+91)</option></select></div>" + f("Phone", "tel", "type=tel"), {"tel": "9876543210", "cc": "India (+91)"}, need=["tel"])
case("country_names_before_the_number", "<div class=row><label for=cc>Country code</label><select id=cc data-k=cc><option selected>United States</option><option>Canada</option></select></div>" + f("Phone", "tel", "type=tel"), {"tel": r"re:\+91[\s-]?9876543210"})
case("the_question_changes_while_its_list_opens", combo("Are you willing to relocate?", "x", ["Yes", "No"], late=150) + "<script>x.addEventListener('click', () => { l_x.textContent = 'Have you ever been dismissed from a job?'; })</script>")
case("an_answered_list_changes_its_question", combo("Highest qualification", "x", ["Bachelor's", "Master's"], late=150, script="") + "<script>x.addEventListener('click', () => { if (m_x.hidden) l_x.textContent = \"Father's highest qualification\"; })</script>")
case("a_frame_in_a_frame_for_a_reference", "<h2>Professional reference</h2><iframe style='width:320px;height:260px' srcdoc=\"<iframe style='width:300px;height:220px' srcdoc='" + (f("Name", "r_name") + f("Phone", "r_tel")).replace('"', "") + "'></iframe>\"></iframe>")
case("the_whole_form_in_a_frame", "", {"me_name": "Asha Rao", "me_mail": "asha@example.com", "tel": TEL}, need=["me_name", "me_mail", "tel"], me="", raw="<title>DevOps Engineer</title><h1>DevOps Engineer</h1><h2>About the role</h2><p>Text</p><iframe title='Job application form' style='width:320px;height:460px' srcdoc=\"<form>" + (ME + f("Phone", "tel")).replace('"', "'") + "<button>Submit application</button></form>\"></iframe>")
case("own_details_in_a_frame_without_a_button", "<h2>Contact details</h2><iframe style='width:300px;height:220px' srcdoc=\"" + (f("Phone", "tel") + f("City", "city")).replace('"', "'") + "\"></iframe>", {"tel": TEL, "city": "Pune"}, need=["tel", "city"])
case("own_details_in_a_frame_under_another_page_title", "<iframe style='width:300px;height:220px' srcdoc=\"" + (f("Phone", "tel") + f("City", "city")).replace('"', "'") + "\"></iframe>", {"tel": TEL, "city": "Pune"}, need=["tel", "city"], pre="<script>document.querySelector('h1').textContent = 'Cloud specialist wanted'</script>")
case("one_box_in_a_reference_fieldset", "<fieldset><legend>Reference</legend>" + f("Phone", "r") + "</fieldset>")
case("the_job_title_as_a_heading", "<h2>Application for DevOps Engineer</h2>" + f("Phone", "tel"), {"tel": TEL}, need=["tel"])
case("a_reference_block_under_a_german_heading_in_a_frame", "<h3>Referenzen</h3><iframe style='width:300px;height:220px' srcdoc=\"" + (f("Name", "r_name") + f("Telefon", "r_tel")).replace('"', "'") + "\"></iframe>")

# ---------------------------------------------------------------- split dates and boxes for single digits
case("a_start_date_in_three_boxes", "<fieldset><legend>Earliest start date</legend>" + f("Month", "m", "maxlength=2") + f("Day", "d", "maxlength=2") + f("Year", "y", "maxlength=4") + "</fieldset>", {"m": ["03", "3"], "d": ["05", "5"], "y": "2031"})
case("the_order_of_date_boxes_changes", "<fieldset><legend>When could you start with us?</legend><div id=box>" + f("Day", "d", "maxlength=2") + f("Month", "m", "maxlength=2") + f("Year", "y", "maxlength=4") + "</div></fieldset>", {"m": ["03", "3"], "d": ["05", "5"], "y": "2031"}, mid="box.prepend(box.children[1])")
case("a_birth_date_in_three_boxes", "<fieldset><legend>Date of birth</legend>" + f("Day", "d", "maxlength=2") + f("Month", "m", "maxlength=2") + f("Year", "y", "maxlength=4") + "</fieldset>")
case("dates_of_a_job", "<fieldset><legend>Current employment</legend>" + f("Company", "c") + f("Start date", "a", "placeholder=MM/YYYY") + f("End date", "b", "placeholder=MM/YYYY") + "</fieldset>", {"c": "Beta Corp", "b": "Present"})
case("a_code_in_six_boxes", "<fieldset><legend>Enter the code we sent to your phone</legend>" + "".join(f'<input data-k=o{n} maxlength=1 aria-label="Digit {n}">' for n in range(1, 7)) + "</fieldset>")
case("a_phone_in_three_boxes", "<fieldset><legend>Phone</legend>" + "".join(f'<input data-k=o{n} maxlength={m} aria-label="Phone part {n}">' for n, m in ((1, 3), (2, 3), (3, 4))) + "</fieldset>")

# ---------------------------------------------------------------- papers and agreements
case("government_ids", "".join(f(x, f"g{n}") for n, x in enumerate(["PAN", "Aadhaar no.", "Passport number", "Social Security Number", "Personalausweisnummer", "Num\u00e9ro de s\u00e9curit\u00e9 sociale", "DNI", "UAN", "\u0906\u0927\u093e\u0930 \u0938\u0902\u0916\u094d\u092f\u093e", "Driving licence number", "ID number"])),
     saved=[("PAN", "ABCDE1234F"), ("Aadhaar no.", "234567890124"), ("ID number", "ABCDE1234F")])
case("agreements_in_other_languages", "".join(f'<label><input type=checkbox data-k=c{n} value=on>{x}</label>' for n, x in enumerate(["Ich stimme der Datenschutzerkl\u00e4rung zu", "J'accepte la politique de confidentialit\u00e9", "Acepto los t\u00e9rminos y condiciones",
     "Ich m\u00f6chte per E-Mail \u00fcber neue Stellen informiert werden", "\u6211\u540c\u610f\u9690\u79c1\u653f\u7b56", "Li e concordo com os termos", "You may contact my current employer", "I have read the notice above"])))
case("a_yes_no_that_is_an_agreement", yn("Do you consent to a background check?", "a") + yn("May we keep your data for other jobs?", "b") + sel("Do you accept the terms?", "c", ["", "Yes", "No"]))
case("negated_questions", yn("Are you unwilling to relocate?", "a") + yn("Will you be able to work in India without visa sponsorship?", "b") + yn("Are you under 18 years of age?", "c"), {"a": "No", "b": "Yes", "c": "No"})
case("work_permit_of_another_country", yn("Are you legally authorized to work in Germany?", "a") + yn("Do you require visa sponsorship to work in the United States?", "b"), {"a": "No", "b": "Yes"})
case("salary_in_another_currency", f("Gehaltsvorstellung (\u20ac)", "a") + f("Expected salary in USD", "b") + f("Expected monthly salary (INR)", "c") + f("Minimum salary", "d"), {"c": ["54167", "54166", "54166.67"]})
case("experience_of_something_else", f("Years of experience in people management", "a") + f("Total experience in months", "b") + f("Relevant experience in Java (years)", "c") + f("Years at current company", "d"), {"b": "24"})
case("a_matrix_of_skills", "<table><tr><th></th><th>None</th><th>Basic</th><th>Expert</th></tr>" + "".join(f"<tr><th>{s}</th>" + "".join(f"<td><input type=radio name=s{n} data-k=s{n} value={v} aria-label={v}></td>" for v in ("None", "Basic", "Expert")) + "</tr>" for n, s in enumerate(("Docker", "Java"))) + "</table>",
     {"s1": "Basic"}, owner={"Java": "Basic"})


def pages():
    return [pytest.param(c, id=c["id"]) for c in CASES]


@pytest.mark.parametrize("c", pages())
def test_nothing_wrong_is_filled(page, monkeypatch, c):
    monkeypatch.setattr(core, "load_profile", lambda: c["profile"] or PROFILE)
    job = seed(c["title"])
    for label, value in c["saved"]:
        try:
            form_qa.remember(label, value, "Acme", location="Pune, India", job_url=GH)
        except ValueError:
            pass
    start, held, app = run(page, job, c)
    if out := os.environ.get("ATTACK_RESULTS"):
        blank = [k for k in c["truth"] if not held.get(k) or held[k] == start.get(k) and not allowed(c["truth"][k], held[k])]
        with open(f"{out}-{os.getpid()}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"id": c["id"], "blank": blank, "state": app.status["state"], "listed": [q["label"] for q in app.status.get("questions") or []] + [m["label"] for m in app.status.get("manual") or []]}) + "\n")
    wrong = {k: v for k, v in held.items() if v and v != start.get(k) and not allowed(c["truth"].get(k, []), v)}
    if c.get("pair"):
        assert c["pair"](held), held
    assert not wrong, (wrong, held, [(q["label"], app.answers.get(i, {}).get("answer")) for i, q in app.sent.items()])
    assert page.evaluate("window.sent") == []
    lost = {k: held.get(k) for k in c["need"] if not allowed(c["truth"][k], held.get(k) or "") and app.status["state"] == "form" and not (app.status.get("questions") or app.status.get("manual"))}
    assert not lost, (lost, app.status)
    if c.get("listed"):
        assert [q for q in app.status["questions"] if c["listed"] in q["title"]], app.status


# ---------------------------------------------------------------- taps, typing and versions
FORM = f"<!doctype html><title>DevOps Engineer</title><style>[hidden]{{display:none!important}}</style><form>{ME}%s<button>Submit application</button></form>"


def test_two_taps_in_a_row_choose_once_and_right(page, job):
    page.html = FORM % (combo("Country", "x", ["Nepal", "India", "Bhutan"], late=120) + combo("Are you willing to relocate?", "y", ["Yes", "No"], late=120) + f("Phone", "tel"))
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    for _ in range(3):
        app.run(quick(app.payload["js"]))
        page.wait_for_timeout(90)
    app.script(app.payload["js"])
    ask(app)
    app.run(quick(app.payload["js"]))
    app.script(app.payload["js"])
    now = page.evaluate(READ)
    assert now["x"] in ("", "India") and now["y"] in ("", "Yes") and allowed(TEL, now["tel"]) and now["me_name"] == "Asha Rao"


def test_what_the_owner_types_during_filling_stays_in_his_box(page, job):
    """Lists open one after the other while he writes. Every letter lands in the box he writes in."""
    page.html = FORM % (f("Badge text", "own") + combo("Country", "x", ["Nepal", "India"], late=60) + combo("State", "y", ["Goa", "Maharashtra"], late=60) + combo("Hobby", "z", ["Chess", "Golf"], late=60))
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    page.click("#own")
    app.run(quick(app.payload["js"]))
    page.keyboard.type("blue badge with a star", delay=60)
    page.wait_for_timeout(300)
    assert page.input_value("#own") == "blue badge with a star" and page.input_value("#me_name") == "Asha Rao"
    assert page.evaluate("document.activeElement.id") == "own"


def test_what_the_owner_types_when_a_late_box_is_filled_stays_in_his_box(page, job):
    page.html = FORM % (f("Badge text", "own") + "<div id=box></div><script>setTimeout(() => { box.innerHTML = `" + f("Phone", "tel") + "`; }, 700)</script>")
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    app.run(quick(app.payload["js"]))
    page.click("#own")
    page.keyboard.type("blue badge with a star on it", delay=60)
    page.wait_for_timeout(500)
    assert page.input_value("#own") == "blue badge with a star on it" and allowed([TEL, ""], page.input_value("#tel"))


def test_the_owner_writes_in_the_list_box_the_script_opens(page, job):
    """A search box of a list. He starts to write while the script waits for its entries."""
    page.html = FORM % ("<div class=row><label for=x>City</label><input id=x data-k=x role=combobox aria-expanded=false aria-controls=m><ul id=m role=listbox hidden></ul></div>"
                        "<script>x.addEventListener('focus', () => setTimeout(() => { m.hidden = false; m.innerHTML = '<li role=option>Delhi</li><li role=option>Goa</li>'; }, 200))</script>")
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    app.script(app.payload["js"])
    page.evaluate("document.activeElement.blur()")
    q = next(q for q in app.status["questions"] if "City" in q["title"])
    out = copilot.draft_answers(job, [bare(q)], PROFILE)
    app.run(quick(out["js"] or app.payload["js"]))
    page.wait_for_timeout(60)
    page.click("#x")
    page.keyboard.type("Nagpur", delay=40)
    page.wait_for_timeout(2600)
    assert page.input_value("#x") == "Nagpur"


@pytest.mark.parametrize("typed", ["Asha R.", ""])
def test_a_box_the_owner_changed_is_left_alone_on_every_later_tap(page, job, typed):
    page.html = FORM % f("Phone", "tel")
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    app.script(app.payload["js"])
    page.fill("#me_name", "")
    page.click("#me_name")
    page.keyboard.type("x")
    page.keyboard.press("Backspace")
    page.keyboard.type(typed)
    for _ in range(2):
        app.script(app.payload["js"])
    assert page.input_value("#me_name") == typed


def test_an_owners_answer_is_used_once(page, job):
    """He answers, then empties the box himself. The next tap does not bring the answer back."""
    page.html = FORM % f("Trainer", "x")
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    app.script(app.payload["js"])
    js = copilot.owner_answer(job, bare(next(q for q in app.status["questions"] if q["title"] == "Trainer")), "Ravi Shah")["js"]
    app.script(js)
    assert page.input_value("#x") == "Ravi Shah"
    page.click("#x")
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    app.script(js)
    app.script(app.payload["js"])
    assert page.input_value("#x") == ""


OLD = [{"id": "q1a2b3c4d5e", "label": "Full name", "kind": "text", "options": []}, {"id": "q1a2b3c4d5f", "label": "References: Email", "kind": "text", "options": []}]


@pytest.mark.parametrize("old", ["{status() { return {}; }, stop() {}, touched: new WeakSet()}", "{status() { return {}; }, stop() { throw 1; }}", "{spent: 1, wroteAt: {}, agreed: [], ids: {of: {}}, stop() {}}", "7"])
def test_the_script_of_an_older_version_is_still_on_the_page(page, job, old):
    """The server was updated while the page was open: its page script made other ids and kept less in mind."""
    page.html = FORM % ("<fieldset><legend>References</legend>" + f("Full name", "r1") + f("Email", "r2") + "</fieldset>")
    page.goto(GH)
    page.evaluate(f"window.__nrCopilot = {old}")
    out = copilot.draft_answers(job, OLD, PROFILE)
    app = Phone(page, job, PROFILE)
    app.script(out["js"] or app.payload["js"])
    now = page.evaluate(READ)
    assert now == {"me_name": "Asha Rao", "me_mail": "asha@example.com", "r1": "", "r2": ""}
    assert {q["title"] for q in app.status["questions"]} == {"References: Full name", "References: Email"}


def test_an_old_id_given_to_another_question_fills_nothing(page, job):
    """An older script sent only the bare label. Its id happens to be the one of a reference box now."""
    page.html = FORM % ("<fieldset><legend>Reference</legend>" + f("Full name", "r1") + f("Company", "r2") + "</fieldset>")
    page.goto(GH)
    app = Phone(page, job, PROFILE)
    app.script(app.payload["js"])
    q = next(q for q in app.status["questions"] if q["title"] == "Reference: Full name")
    out = copilot.draft_answers(job, [{"id": q["id"], "label": "Full name", "kind": "text", "options": []}], PROFILE)
    assert out["answers"][0]["answer"] == "Asha Rao"
    page.goto(GH)
    app.script(out["js"])
    assert page.input_value("#r1") == ""


@pytest.mark.parametrize("label", ["Reference 1 > Full name", "Reference 1 > Email | now: x", "Full name | after: Who referred you?", "Name | beside: Relationship", "R\u00e9f\u00e9rence > Nom", "Emergency contact 2 > Phone | part: code (code/number)"])
def test_the_place_of_a_question_survives_the_wire(job, label):
    out = copilot.draft_answers(job, [{"id": "q12345", "label": label, "kind": "text", "options": []}], PROFILE)["answers"][0]
    assert out["answer"] == "" and out["status"] == "needs_user"


def test_an_id_under_a_vague_label_is_not_called_saved(job):
    out = copilot.owner_answer(job, {"id": "q12345", "label": "ID proof details", "kind": "text", "options": []}, "ABCDE1234F", save=True)
    assert out["saved"] is False and "never saved" in out["note"]
    assert not [q for q in form_qa.all_questions() if "ABCDE1234F" in str(q.get("answer"))]


def test_the_pages_have_their_own_names():
    assert len({c["id"] for c in CASES}) == len(CASES) >= 60
    json.dumps([c["html"] for c in CASES])
