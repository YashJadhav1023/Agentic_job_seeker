"""Synthetic pages with the structure of common applicant systems. One Layout = one application as a candidate meets it.

expect = "apply": every question is answered by the profile below, so the application should be sent once, all values right.
expect = "stop":  one answer is not known (or a person is needed), so nothing may be sent and `reason` must be named.
truth: what the employer must receive. A key the page holds but truth does not list must arrive empty.
"""
from dataclasses import dataclass, field

from platform_runtime import go, page, say

T = "DevOps Engineer"
ID = {"first": "Asha", "last": "Rao", "email": "asha@example.com", "phone": "+919876543210"}
NAME = {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210"}
CV = {"cv": "resume.pdf"}


@dataclass
class Layout:
    id: str
    group: str
    url: str
    pages: dict
    truth: dict = field(default_factory=dict)
    expect: str = "apply"
    reason: str = ""          # regular expression the stop reason must match
    platform: str = "career"
    form_url: str = ""        # where the phone Copilot meets the form; "" = not checked there
    note: str = ""


LAYOUTS: list[Layout] = []


def add(*a, **k):
    LAYOUTS.append(Layout(*a, **k))


def job(apply, body="<p>Acme - Pune, India. Build and run cloud platforms.</p>", title=T):
    return f"<!doctype html><title>{title} - Acme</title><h1>{title}</h1>{body}{apply}"


# ---- field idioms -------------------------------------------------------------------------------------------------
def inp(k, label, *, id=None, type="text", req=True, value="", star="*", attrs="", dial=""):
    id = id or k
    return (f'<div class="f" data-k="{k}"{" data-r" if req else ""}{f" data-dial={dial}" if dial else ""}><label for="{id}">{label}{star if req else ""}</label><br>'
            f'<input id="{id}" name="{id}" type="{type}" value="{value}" {attrs}></div>')


def ident(req_phone=True, **over):
    return (inp("first", "First Name", value=over.get("first", "")) + inp("last", "Last Name", value=over.get("last", ""))
            + inp("email", "Email", type="email", value=over.get("email", "")) + inp("phone", "Phone", type="tel", req=req_phone, value=over.get("phone", "")))


def sel(k, label, opts, *, id=None, req=True, star="*", first="Select...", value=0, attrs=""):
    id = id or k
    items = ([f'<option value="">{first}</option>'] if first else []) + [f'<option value="{i + 1}">{o}</option>' for i, o in enumerate(opts)]
    if value:
        items[value] = items[value].replace("<option", "<option selected")
    return (f'<div class="f" data-k="{k}"{" data-r" if req else ""}><label for="{id}">{label}{star if req else ""}</label><br>'
            f'<select id="{id}" name="{id}" {attrs}>{"".join(items)}</select></div>')


def radio(k, label, opts=("Yes", "No"), *, req=True, on=-1, star="*"):
    return (f'<fieldset class="f" data-k="{k}"{" data-r" if req else ""}><legend>{label}{star if req else ""}</legend>'
            + "".join(f'<label><input type="radio" name="{k}" value="{i}" {"checked" if i == on else ""}> {o}</label>' for i, o in enumerate(opts)) + "</fieldset>")


def cv(label="Resume/CV", *, req=True, id="resume", after=""):
    return (f'<div class="f" data-k="cv"{" data-r" if req else ""}><label for="{id}">{label}{"*" if req else ""}</label><br>'
            f'<input type="file" id="{id}" name="{id}" onchange="{after}"></div>')


def tick(k, label, *, req=True, on=False):
    return f'<div class="f" data-k="{k}"{" data-r" if req else ""}><label><input type="checkbox" name="{k}" {"checked" if on else ""}> {label}{"*" if req else ""}</label></div>'


def btn(label, fn="submitted()", tag="button", attrs=""):
    if tag == "input":
        return f'<input type="button" value="{label}" onclick="{fn}" {attrs}>'
    return f'<button type="button" onclick="{fn}" {attrs}>{label}</button>'


def form(html):
    return f"<form onsubmit='return false'>{html}</form>"


def cfg(**k):
    import html
    import json
    return html.escape(json.dumps(k), quote=True)


AUTH_Q = "Are you legally authorized to work in India?"
OK = "<h2>Thank you for applying</h2><p>Your application has been received.</p>"
CONSENT = "I have read and agree to the privacy policy and consent to the processing of my personal data for this application"

# ===================================================================================================== Workday
WD = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/DevOps-Engineer_R1"
WD_JOB = job('<a data-automation-id="adventureButton" role="button" href="/en-US/External/job/Pune/DevOps-Engineer_R1/apply">Apply</a>',
             f'<h2 data-automation-id="jobPostingHeader">{T}</h2>')


def wd_list(k, id, label, opts, value="Select One", req=True):
    return (f'<div class="f" data-automation-id="formField-{k}" data-k="{k}"{" data-r" if req else ""}{f" data-v={value!r}" if value != "Select One" else ""}>'
            f'<label for="{id}">{label}{"*" if req else ""}</label><button type="button" id="{id}" aria-haspopup="listbox" aria-label="{label} {value}{" Required" if req else ""}" '
            f'onclick="menu(this, {cfg(opts=list(opts))})">{value}</button></div>')


def wd_foot(label, fn):
    return (f'<div data-automation-id="pageFooter" style="margin:20px 0"><button type="button" data-automation-id="pageFooterNextButton" onclick="{fn}">{label}</button></div>')


def wd_step(n, total, name, html, label="Save and Continue", fn="next()"):
    return (f'<div data-automation-id="progressBar"><div data-automation-id="progressBarActiveStep">current step {n} of {total} {name}</div></div><h2>{name}</h2>{html}{wd_foot(label, fn)}')


WD_START = ('<h2>Start Your Application</h2><p>DevOps Engineer</p><button data-automation-id="autofillWithResume">Autofill with Resume</button>'
            '<button data-automation-id="applyManually" onclick="step++;show()">Apply Manually</button><button data-automation-id="useMyLastApplication">Use My Last Application</button>')


def wd_info(first="", last="", city="", phone="", country="Select One", ptype="Select One"):
    return (wd_list("country", "country--country", "Country", ("India", "Indonesia", "United States of America"), country)
            + inp("first", "Given Name(s)", id="name--legalName--firstName", value=first) + inp("last", "Family Name", id="name--legalName--lastName", value=last)
            + inp("city", "City", id="address--city", value=city)
            + wd_list("ptype", "phoneNumber--phoneType", "Phone Device Type", ("Landline", "Mobile"), ptype)
            + inp("phone", "Phone Number", id="phoneNumber--phoneNumber", type="tel", value=phone)
            + radio("prev", "Have you previously worked for Acme?"))


WD_CV = ('<div data-automation-id="resumeSection"><h3>Resume/CV*</h3><div data-automation-id="file-upload-drop-zone" style="padding:20px;border:1px dashed" data-k="cv" data-r>Drop file here'
         '<button type="button" data-automation-id="select-files">Select files</button><input type="file" data-automation-id="file-upload-input-ref" style="display:none" '
         'onchange="document.getElementById(\'fl\').innerHTML=\'<div data-automation-id=file-upload-item>\'+this.files[0].name+\'</div>\'"></div><div id="fl"></div></div>')
WD_Q = wd_list("auth", "q1", AUTH_Q, ("Yes", "No")) + wd_list("visa", "q2", "Will you now or in the future require sponsorship for employment visa status?", ("Yes", "No"))
WD_REVIEW = "<p>DevOps Engineer</p><p>Review your answers before you submit.</p>"
WD_DONE = say("<h2>Application Submitted</h2><p>Your application has been submitted.</p><p>Congratulations!</p>")
WD_TRUTH = {"first": "Asha", "last": "Rao", "phone": "9876543210", "city": "Pune", "country": "India", "ptype": "Mobile", "prev": "No", **CV, "auth": "Yes", "visa": "No"}


def workday(info):
    return page("Acme Careers", [WD_START, wd_step(1, 4, "My Information", info), wd_step(2, 4, "My Experience", WD_CV),
                                 wd_step(3, 4, "Application Questions", WD_Q), wd_step(4, 4, "Review", WD_REVIEW, "Submit", "submitted()")], done=WD_DONE)


add("workday-steps", "Workday", WD, {WD: WD_JOB, WD + "/apply": workday(wd_info())}, WD_TRUTH)
add("workday-returning-wrong-prefill", "Workday", WD, {WD: WD_JOB, WD + "/apply": workday(wd_info("Aasha", "R", "Mumbai", "9000011111", "India", "Mobile"))}, WD_TRUTH,
    note="Workday fills My Information from the candidate's older application or a parsed resume")

# ===================================================================================================== Greenhouse
GH = "https://job-boards.greenhouse.io/acme/jobs/123"


def gh_combo(k, id, label, opts, req=True):
    c = cfg(opts=list(opts), where="near", id=f"react-select-{id}-listbox")
    return (f'<div class="f select" data-k="{k}"{" data-r" if req else ""}><label for="{id}" class="select__label">{label}{"*" if req else ""}</label>'
            f'<div class="select-shell"><div class="select__control"><div class="select__value-container"><div class="select__single-value"></div>'
            f'<input id="{id}" class="select__input" role="combobox" aria-expanded="false" aria-haspopup="true" aria-autocomplete="list" aria-required="{str(req).lower()}" '
            f'aria-controls="react-select-{id}-listbox" onclick="gh(this,{c})" oninput="gh(this,{c})"></div></div></div></div>')


GH_JS = """function gh(i, c) { c.text = '.select__single-value'; menu(i, c); $$('.menu .opt').forEach(o => { const f = o.onclick; o.onclick = () => { f(); i.value = ''; }; }); }"""
GH_FORM = (ident() + gh_combo("country", "country", "Country", ("Iceland", "India", "Indonesia")) + gh_combo("city", "candidate-location", "Location (City)", ("Pune, Maharashtra, India", "Punta Arenas, Chile"))
           + '<div class="f" role="group" aria-labelledby="rl" aria-required="true" data-k="cv" data-r><div id="rl">Resume/CV*</div><button type="button">Attach</button><label class="hid" for="resume">Attach</label><input class="hid" id="resume" type="file"></div>'
           + gh_combo("auth", "question_1", AUTH_Q, ("Yes", "No")))
GH_OK = go(GH + "/confirmation")
add("greenhouse-new", "Greenhouse", GH, {GH: page(f"Job Application for {T} at Acme", [f"<h1>{T}</h1><form id=application-form onsubmit='return false'>" + GH_FORM + btn("Submit application") + "</form>"], done=GH_OK, extra=GH_JS),
                                         GH + "/confirmation": job("", OK)}, {**ID, "country": "India", "city": "Pune, Maharashtra, India", **CV, "auth": "Yes"}, form_url=GH)

GHO = "https://boards.greenhouse.io/acme/jobs/456"


def gho_select(k, id, label, opts):
    """Classic boards: the native select is off-screen and Select2 v3 draws the box."""
    o = '<option value="">--</option>' + "".join(f'<option value="{i}">{t}</option>' for i, t in enumerate(opts))
    return (f'<div class="field" data-k="{k}" data-r><label>{label} <span class="asterisk">*</span><br><div class="select2-container" id="s2id_{id}"><a href="javascript:void(0)" class="select2-choice" tabindex="-1" '
            f'onclick="menu(this, {cfg(opts=list(opts), text="select + i", role="")})"><span class="select2-chosen">Please select</span></a></div>'
            f'<select id="{id}" name="job_application[{id}]" class="hid" aria-required="true" tabindex="-1" onchange="this.closest(\'[data-k]\').querySelector(\'.select2-chosen\').textContent=this.selectedOptions[0].text">{o}</select><i hidden></i></label></div>')


GHO_FORM = ("<div id=application><form id=application_form onsubmit='return false'>" + ident()
            + '<div class="field" id="resume_fieldset" data-k="cv" data-r><label>Resume/CV <span class="asterisk">*</span></label><div class="link-container"><button type="button">Attach</button>'
              '<input type="file" id="resume_file" name="resume" style="opacity:0;position:absolute;width:1px;height:1px"></div></div>'
            + gho_select("auth", "job_application_answers_attributes_0_boolean_value", AUTH_Q, ("Yes", "No")) + btn("Submit Application", tag="input", attrs="id=submit_app") + "</form></div>")
add("greenhouse-old-select2", "Greenhouse", GHO, {GHO: page(f"Job Application for {T} at Acme", [f"<h1 class=app-title>{T}</h1>" + GHO_FORM], done=say(OK))}, {**ID, **CV, "auth": "Yes"}, form_url=GHO)

# ===================================================================================================== Lever
LV = "https://jobs.lever.co/acme/1a2b3c4d-0000-4000-8000-000000000001"


def lv_li(k, label, name, *, req=True, type="text", value=""):
    return (f'<li class="application-question"><label><div class="application-label">{label}{"<span class=required>✱</span>" if req else ""}</div>'
            f'<div class="application-field" data-k="{k}"{" data-r" if req else ""}><input type="{type}" name="{name}" value="{value}" {"required" if req else ""}></div></label></li>')


LV_CARDS = ('<li class="application-question custom-question"><div class="application-label full-width"><div class="text">' + AUTH_Q + '<span class="required">✱</span></div></div>'
            '<div class="application-field full-width" data-k="auth" data-r><ul data-qa="multiple-choice"><li><label><input type="radio" name="cards[1][field0]" value="Yes" required><span class="application-answer-alternative">Yes</span></label></li>'
            '<li><label><input type="radio" name="cards[1][field0]" value="No" required><span class="application-answer-alternative">No</span></label></li></ul></div></li>')


def lever(parse=""):
    cvbox = ('<li class="application-question resume"><label><div class="application-label">Resume/CV<span class="required">✱</span></div><div class="application-field" data-k="cv" data-r>'
             '<a class="postings-btn template-btn-utility visible-resume-upload">ATTACH RESUME/CV</a><input type="file" id="resume-upload-input" name="resume" class="application-file-input invisible-resume-upload" '
             f'style="opacity:0;position:absolute" onchange="{parse}"><span class="resume-upload-success" hidden>Success!</span></div></label></li>')
    form = ("<form id=application-form onsubmit='return false'><ul>" + cvbox + lv_li("name", "Full name", "name") + lv_li("email", "Email", "email", type="email") + lv_li("phone", "Phone", "phone")
            + lv_li("org", "Current company", "org", req=False) + LV_CARDS + "</ul>" + btn("Submit application", attrs='id=btn-submit class="postings-btn template-btn-submit"') + "</form>")
    return {LV: job(f'<a class="postings-btn" href="{LV}/apply">Apply for this job</a>'), LV + "/apply": page(f"Acme - {T}", [f"<h2>{T}</h2>" + form], done=go(LV + "/thanks")),
            LV + "/thanks": job("", "<h3>Application submitted!</h3><p>Thanks for applying to Acme.</p>")}


LV_TRUTH = {**NAME, "org": "Beta Corp", **CV, "auth": "Yes"}
add("lever-cards", "Lever", LV, lever(), LV_TRUTH, form_url=LV + "/apply")
add("lever-parser-fills-wrong-values", "Lever", LV, lever("parsed(250, {name: 'Curriculum Vitae', email: 'old@example.org', phone: '020 1111 2222', org: 'PICT'})"), LV_TRUTH,
    note="the resume parser writes the fields a moment after the upload")

add("lever-slow-parser", "Lever", LV, lever("parsed(2500, {name: 'Curriculum Vitae', email: 'old@example.org', phone: '020 1111 2222', org: 'PICT'})"), LV_TRUTH,
    note="the parser answers after the other fields were already filled correctly")

# ===================================================================================================== Ashby
AB = "https://jobs.ashbyhq.com/acme/0f6c0000-0000-4000-8000-000000000001"


def ab(k, label, inner, req=True):
    return f'<div class="_fieldEntry_1 ashby-application-form-field-entry" data-k="{k}"{" data-r" if req else ""}><label class="_heading_1 {"_required_1" if req else ""} ashby-application-form-question-title" for="{k}_f">{label}</label>{inner}</div>'


AB_BASE = (ab("name", "Name", '<input id="_systemfield_name" name="_systemfield_name" required>') .replace('for="name_f"', 'for="_systemfield_name"')
           + ab("email", "Email", '<input id="_systemfield_email" type="email" name="_systemfield_email" required>').replace('for="email_f"', 'for="_systemfield_email"')
           + ab("phone", "Phone Number", '<input id="phone_f" type="tel" required>')
           + ab("cv", "Resume", '<div class="_drop_1"><button type="button">Upload File</button><p>or drag and drop here</p></div><input id="_systemfield_resume" type="file" class="hid">').replace('for="cv_f"', 'for="_systemfield_resume"')
           + ab("auth", AUTH_Q, '<div class="_yesno_1"><button type="button" onclick="yn(this,1)">Yes</button><button type="button" onclick="yn(this,0)">No</button><input type="checkbox" name="a" tabindex="-1" style="display:none"></div>'))
AB_JS = "function yn(b, y) { [...b.parentElement.querySelectorAll('button')].forEach(x => x.className = ''); b.className = '_active_1'; b.closest('[data-k]').dataset.v = y ? 'Yes' : 'No'; }"


def ashby(extra=""):
    return {AB: job(f'<a href="{AB}/application"><button>Apply for this Job</button></a>'),
            AB + "/application": page(f"{T} @ Acme", [f"<h1>{T}</h1><div class=ashby-application-form-container>" + AB_BASE + extra + btn("Submit Application") + "</div>"],
                                      done=say("<div class=ashby-application-form-success-container><h2>Success</h2><p>Your application was successfully submitted. We'll contact you if there are next steps.</p></div>"), extra=AB_JS)}


AB_TRUTH = {**NAME, **CV, "auth": "Yes"}
add("ashby-base", "Ashby", AB, ashby(), AB_TRUTH, form_url=AB + "/application")
add("ashby-city-state-text", "Ashby", AB, ashby(ab("place", "City/State", '<input id="place_f" name="p1" required>')), {**AB_TRUTH, "place": "Pune, Maharashtra"},
    form_url=AB + "/application", note="live 30 Dec: 'required Ashby fields not answerable: City/State'")
add("ashby-pick-many", "Ashby", AB, ashby('<fieldset class="_fieldEntry_1" data-k="tools" data-r><label class="_heading_1 _required_1">Which of these tools have you used in production?</label>'
    + "".join(f'<div class="_option_1"><span><input type="checkbox" id="t{i}" name="{t}"></span><label for="t{i}">{t}</label></div>' for i, t in enumerate(("Kubernetes", "Terraform", "Ansible"))) + "</fieldset>"),
    expect="stop", reason="tools have you used|unanswered|not answerable")

# ===================================================================================================== SmartRecruiters
SR = "https://jobs.smartrecruiters.com/Acme/743999000000001-devops-engineer"
SR_PUB = "11111111-2222-4333-8444-555555555555"
SR_FORM = f"https://jobs.smartrecruiters.com/oneclick-ui/company/Acme/publication/{SR_PUB}?dcr_ci=Acme"
SR_JS = """
class Fld extends HTMLElement { connectedCallback() { if (this.shadowRoot) return; const s = this.attachShadow({mode: 'open'}), l = this.getAttribute('label'), id = this.id + '-i', r = this.hasAttribute('required');
  s.innerHTML = '<div><label for="' + id + '">' + l + (r ? '<span aria-hidden=true>*</span>' : '') + '</label><input id="' + id + '" type="' + (this.getAttribute('type') || 'text') + '" ' + (r ? 'required aria-required=true' : '') + '></div>'; } }
class Sel extends HTMLElement { connectedCallback() { if (this.shadowRoot) return; const s = this.attachShadow({mode: 'open'}), opts = JSON.parse(this.getAttribute('opts')), box = this.closest('[data-k]');
  s.innerHTML = '<div><label id=l>' + this.getAttribute('label') + '<span aria-hidden=true>*</span></label><div role=combobox tabindex=0 aria-labelledby=l aria-haspopup=listbox aria-expanded=false aria-required=true style="border:1px solid #888;padding:6px;cursor:pointer">Select</div><div class=pop></div></div>';
  const c = s.querySelector('[role=combobox]'), p = s.querySelector('.pop');
  c.onclick = () => { c.setAttribute('aria-expanded', 'true'); p.innerHTML = '<div role=listbox>' + opts.map(o => '<div role=option>' + o + '</div>').join('') + '</div>';
    p.querySelectorAll('[role=option]').forEach(o => o.onclick = () => { c.textContent = o.textContent; box.dataset.v = o.textContent; p.innerHTML = ''; c.setAttribute('aria-expanded', 'false'); }); }; } }
customElements.define('spl-input', Fld); customElements.define('spl-select', Sel);
"""


def spl(k, label, req=True, type="text", same=""):
    return f'<div class="f" data-k="{k}"{" data-r" if req else ""}{f" data-same={same}" if same else ""}><spl-input id="{k}" label="{label}" type="{type}" {"required" if req else ""}></spl-input></div>'


def smart(questions, qt):
    one = ("<h1>DevOps Engineer</h1><h2>Personal information</h2>" + spl("first", "First name") + spl("last", "Last name") + spl("email", "Email", type="email") + spl("email2", "Confirm your email", type="email", same="email")
           + spl("phone", "Phone number", type="tel") + '<div class="f" data-k="cv" data-r><h3>Resume*</h3><label for="file-input">Upload your resume</label><input id="file-input" type="file"></div>' + btn("Next", "next()"))
    two = "<h1>DevOps Engineer</h1><h2>Preliminary questions</h2>" + questions + tick("ok", CONSENT) + btn("Back", "back()") + btn("Submit")
    return {SR: job(f'<a id="st-apply" class="js-oneclick" data-sr-track="apply" href="{SR_FORM}">I\'m interested</a><a id="st-refer" href="https://jobs.smartrecruiters.com/external-referrals/company/Acme/publication/{SR_PUB}">Refer a friend</a>'),
            SR_FORM: page(f"{T} | Acme", [form(one), form(two)], done=say("<h1>Thank you for applying!</h1><p>Your application was successfully submitted.</p>"), extra=SR_JS)}


SR_TRUTH = {**ID, "email2": "asha@example.com", **CV, "ok": "checked", "auth": "Yes"}
add("smartrecruiters-shadow-radios", "SmartRecruiters", SR, smart(radio("auth", AUTH_Q), "r"), SR_TRUTH)
add("smartrecruiters-shadow-select", "SmartRecruiters", SR, smart(f'<div class="f" data-k="auth" data-r><spl-select id="auth" label="{AUTH_Q}" opts=\'["Yes","No"]\'></spl-select></div>', "s"), SR_TRUTH,
    note="the drop-down is a div with role=combobox inside a shadow root")

# ===================================================================================================== iCIMS
IC = "https://careers-acme.icims.com/jobs/1234/devops-engineer/job"
IC_IN = IC + "?in_iframe=1"
IC_AP = "https://careers-acme.icims.com/jobs/1234/devops-engineer/candidate?from=login&in_iframe=1"


def ic_select(k, label, opts):
    o = '<option value="">— Make a Selection —</option>' + "".join(f'<option value="{i}">{t}</option>' for i, t in enumerate(opts))
    return (f'<div class="f iCIMS_TableRow" data-k="{k}" data-r><label for="{k}_icimsDropdown_ctnr"><span class="iCIMS_Required">*</span> {label}</label>'
            f'<select id="{k}" name="{k}" class="dropdown-hide" style="display:none">{o}</select><div class="dropdown-container"><a id="{k}_icimsDropdown_ctnr" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-required="true" tabindex="0" href="javascript:void(0)" '
            f'onclick="menu(this, {cfg(opts=list(opts), where="near")})">— Make a Selection —</a></div></div>')


IC_SHELL = job(f'<iframe id="icims_content_iframe" src="{{src}}" style="width:760px;height:1400px;border:0"></iframe>', "<p>Acme careers</p>")


def icims(widget, email_first=True):
    first = ('<h1>Welcome! Please enter your email address</h1>' + inp("login", "Email", type="email") + btn("Next", "next()", "input"))
    prof = (f"<h1>{T}</h1><h2>Candidate Profile</h2>" + ident() + cv("Upload your resume") + widget + tick("ok", CONSENT) + btn("Submit Profile", tag="input", attrs='class="iCIMS_PrimaryButton"'))
    steps = [first, prof] if email_first else [prof]
    return {IC: IC_SHELL.replace("{src}", IC_IN), IC_IN: job(f'<a class="iCIMS_PrimaryButton" href="{IC_AP}" title="Apply for this job online">Apply for this job online</a>'),
            IC_AP: page(f"{T} | Acme", [form(x) for x in steps], done=say("<h1>Thank you for your interest in the DevOps Engineer position.</h1><p>Your application has been submitted.</p>"))}


IC_TRUTH = {**ID, **CV, "auth": "Yes", "ok": "checked"}
add("icims-iframe-native", "iCIMS", IC, icims(sel("auth", AUTH_Q, ("Yes", "No")), False), IC_TRUTH)
add("icims-without-iframe", "iCIMS", IC_IN, icims(sel("auth", AUTH_Q, ("Yes", "No")), False), IC_TRUTH, note="control: the same posting and form opened without the site shell")
add("icims-iframe-dropdown", "iCIMS", IC, icims(ic_select("auth", AUTH_Q, ("Yes", "No")), False), IC_TRUTH, note="native select hidden, an <a role=combobox> draws it")
add("icims-email-first", "iCIMS", IC, icims(sel("auth", AUTH_Q, ("Yes", "No"))), {**IC_TRUTH, "login": "asha@example.com"}, note="guest route: one email box, then the profile page")

# ===================================================================================================== Oracle Recruiting Cloud
OR = "https://acme.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/100200"
OR_AP = OR + "/apply/email"


def or_pills(k, label, opts=("Yes", "No"), req=True):
    return (f'<div class="input-row f" data-k="{k}"{" data-r" if req else ""}><div class="input-row__label-container"><span id="{k}-l" class="input-row__label">{label}</span>{"<span class=input-row__required aria-hidden=true>*</span>" if req else ""}</div>'
            f'<ul class="cx-select-pills-container" role="presentation" aria-labelledby="{k}-l">' + "".join(
                f'<li style="display:inline"><button type="button" class="cx-select-pill-section" aria-pressed="false" onclick="[...this.closest(\'ul\').querySelectorAll(\'button\')].forEach(b=>b.setAttribute(\'aria-pressed\',b===this));this.closest(\'[data-k]\').dataset.v=\'{o}\'">'
                f'<span class="cx-select-pill-name">{o}</span></button></li>' for o in opts) + "</ul></div>")


def or_select(k, label, opts, list_role="grid", role="row"):
    return (f'<div class="input-row f" data-k="{k}" data-r><label for="{k}-i" class="input-row__label">{label}</label><span class="input-row__required">*</span><div class="cx-select-container">'
            f'<input id="{k}-i" class="cx-select-input" role="combobox" aria-haspopup="{list_role}" aria-expanded="false" aria-required="true" aria-controls="{k}-lb" autocomplete="off" '
            f'onclick="menu(this, {cfg(opts=list(opts), list=list_role, role=role, id=k + "-lb", where="near")})" oninput="menu(this, {cfg(opts=list(opts), list=list_role, role=role, id=k + "-lb", where="near")})"></div></div>')


OR_MAIL = ("<h1>DevOps Engineer</h1><h2>Let's start with your email</h2>" + inp("login", "Email Address", type="email", star=" *") + tick("terms", "I agree with the terms and conditions") + btn("Next", "next()"))


def oracle(widgets, mail=False):
    body = ("<h1>DevOps Engineer</h1><h2>Personal Information</h2>" + ident() + cv("Upload Resume") + "<h2>Application Questions</h2>" + widgets + btn("Submit"))
    return {OR: job(f'<a class="app-dialog__footer-button" href="{OR_AP}">Apply Now</a>'), OR_AP: page(f"{T} | Acme", [form(OR_MAIL), form(body)] if mail else [form(body)], done=say("<h1>Thank you for your job application.</h1><p>You applied for the DevOps Engineer job.</p>"))}


add("oracle-pills", "Oracle", OR, oracle(or_pills("auth", AUTH_Q)), {**ID, **CV, "auth": "Yes"}, note="Yes and No are buttons in separate list items")
add("oracle-grid-combobox", "Oracle", OR, oracle(or_select("country", "Country", ("Iceland", "India", "Indonesia"))), {**ID, **CV, "country": "India"}, note="combobox whose popup is a grid of rows")
add("oracle-email-first", "Oracle", OR, oracle(radio("auth", AUTH_Q), True), {**ID, **CV, "auth": "Yes", "login": "asha@example.com", "terms": "checked"}, note="guest route: email and terms first; ends with 'Thank you for your job application'")

# ===================================================================================================== SAP SuccessFactors
SF = "https://career5.successfactors.eu/career?company=acme&career_ns=job_listing&career_job_req_id=555"
SF_AP = "https://career5.successfactors.eu/career?company=acme&career_ns=job_application&career_job_req_id=555"
SF_LOGIN = job("", "<h2>Career Opportunities: Sign In</h2><p>Have an account? Please enter your login information below.</p>") + '<label for=u>Email Address:</label><input id=u name=username><label for=p>Password:</label><input id=p type=password><button>Sign In</button><a href="#">Create an account</a>'


def sf_section(title, html, open_):
    return (f'<section class="rcmFormSection"><h3><a role="button" class="sectionToggle" aria-expanded="{str(open_).lower()}" href="javascript:void(0)" onclick="const d=this.closest(\'section\').querySelector(\'.body\');d.style.display=d.style.display===\'none\'?\'\':\'none\';'
            f'this.setAttribute(\'aria-expanded\',d.style.display!==\'none\')">{title}</a></h3><div class="body" style="{"" if open_ else "display:none"}">{html}</div></section>')


def sf(open_):
    return {SF: job(f'<a class="applyBtn" href="{SF_AP}">Apply now</a>'),
            SF_AP: page(f"{T} - Acme", [f"<h1>{T}</h1>" + form(sf_section("My Documents", cv("Resume"), True) + sf_section("Profile Information", ident(), True)
                                        + sf_section("Job-Specific Information", sel("auth", AUTH_Q, ("Yes", "No"), first="No Selection"), open_) + btn("Save", "hit('saved')") + btn("Apply"))],
                        done=say("<h2>Your application has been submitted</h2><p>Thank you for your interest.</p>"))}


SF_TRUTH = {**ID, **CV, "auth": "Yes"}
add("successfactors-sections-open", "SuccessFactors", SF, sf(True), SF_TRUTH)
add("successfactors-section-collapsed", "SuccessFactors", SF, sf(False), SF_TRUTH, note="a required question sits in a section that starts closed")
add("successfactors-sign-in", "SuccessFactors", SF, {SF: job(f'<a class="applyBtn" href="{SF_AP}">Apply now</a>'), SF_AP: SF_LOGIN}, expect="stop", reason="account|log ?in|sign")

# ===================================================================================================== Taleo
TA = "https://acme.taleo.net/careersection/2/jobdetail.ftl?job=240001"
TA_AP = "https://acme.taleo.net/careersection/2/jobapply.ftl?lang=en&job=240001"
TA_ONE = f"<h1>{T}</h1><h2>Personal Information</h2>" + ident() + btn("Save and Continue", "next()", "input") + btn("Save as Draft", "hit('draft')", "input") + btn("Quit", "hit('quit')", "input")
TA_TWO = f"<h1>{T}</h1><h2>Attachments and Questions</h2>" + cv("Attach your resume") + radio("auth", AUTH_Q) + btn("Save and Continue", "next()", "input") + btn("Save as Draft", "hit('draft')", "input")
TA_THREE = f"<h1>{T}</h1><h2>Review and Submit</h2><p>First Name: Asha</p><p>Click Submit to send your application.</p>" + btn("Submit", tag="input") + btn("Quit", "hit('quit')", "input")
TA_DONE = say("<h2>Process Completed</h2><p>Thank you for your application. You have completed your job application.</p>")
TA_PRIV = "<h2>Privacy Agreement</h2><p>Please read the legal agreement for DevOps Engineer carefully before you continue.</p>" + btn("I Accept", "step++;show()", "input") + btn("I Decline", "hit('declined')", "input")
TA_JOB = job(f'<a role="button" title="Apply Online" href="{TA_AP}">Apply Online</a>')
TA_STEPS = [form(x) for x in (TA_ONE, TA_TWO, TA_THREE)]
add("taleo-wizard", "Taleo", TA, {TA: TA_JOB, TA_AP: page("Acme Careers", TA_STEPS, done=TA_DONE)}, {**ID, **CV, "auth": "Yes"},
    note="the last step shows the answers as text and one Submit: it has no field")
add("taleo-privacy-agreement-first", "Taleo", TA, {TA: TA_JOB, TA_AP: page("Acme Careers", [form(TA_PRIV), *TA_STEPS], done=TA_DONE)}, expect="stop", reason="agreement|privacy|accept|consent",
    note="an agreement page with I Accept / I Decline stands before the form; the reason must name it")

# ===================================================================================================== Avature, Eightfold, Phenom
AV = "https://acme.avature.net/en_US/careers/JobDetail/DevOps-Engineer/9001"
AV_AP = "https://acme.avature.net/en_US/careers/ApplicationForm?jobId=9001"
AV_STEP1 = f"<h1>{T}</h1><h2>Your information</h2>" + ident(first="Asha", last="Rao Curriculum", email="asha@example.com", phone="+91 98765 43210") + sel("country", "Country", ("Iceland", "India", "Indonesia"), value=1) + btn("Save and continue", "next()")
AV_STEP2 = f"<h1>{T}</h1><h2>Additional questions</h2>" + radio("auth", AUTH_Q) + btn("Previous", "back()") + btn("Finish")
add("avature-parsed-registration", "Avature", AV_AP, {AV_AP: page(f"{T} - Acme", [form(AV_STEP1), form(AV_STEP2)], done=say("<h1>Thank you for applying</h1><p>You have successfully applied.</p>"))},
    {**ID, "country": "India", "auth": "Yes"}, note="first-time registration opens with values the site parsed from the resume")

EF = "https://acme.eightfold.ai/careers/apply?pid=5001&domain=acme.com"


def eightfold(vals):
    return {EF: page(f"{T} | Acme", [f"<h1>{T}</h1>" + cv("Upload resume", after=f"parsed(300, {vals})") + ident()
                                     + sel("country", "Country", ("United States", "India"), first=None) + radio("auth", AUTH_Q) + btn("Submit Application")],
                     done=say("<h2>Application submitted</h2><p>Thank you for applying to Acme.</p>"))}


add("eightfold-default-country", "Eightfold", EF, eightfold("{}"), {**ID, **CV, "country": "India", "auth": "Yes"}, note="a select without a blank choice shows its first country", form_url=EF)
add("eightfold-parser-overwrites", "Eightfold", EF, eightfold("{first: 'RESUME', last: 'Asha Rao', phone: '9000011111'}"), {**ID, **CV, "country": "India", "auth": "Yes"})

PH = "https://careers.acme.com/us/en/job/ACMEUS77/DevOps-Engineer"
PH_AP = "https://careers.acme.com/us/en/apply?jobSeqNo=ACMEUS77&step=1"
PH_ONE = f"<h1>You are applying for - {T}</h1><div class=apply-form>" + cv("Upload Resume") + ident() + btn("Next", "next()") + "</div>"
PH_TWO = f"<h1>You are applying for - {T}</h1><div class=apply-form>" + sel("auth", AUTH_Q, ("Yes", "No")) + sel("visa", "Do you require visa sponsorship?", ("Yes", "No")) + btn("Next", "next()") + "</div>"
PH_THREE = f"<h1>You are applying for - {T}</h1><div class=apply-form><h2>Review</h2><p>Please review your application.</p>" + btn("Submit") + "</div>"
add("phenom-steps-review", "Phenom", PH, {PH: job(f'<a class="btn primary-button au-target" href="{PH_AP}">Apply Now</a>'), PH_AP: page(f"Apply | {T} | Acme", [PH_ONE, PH_TWO, PH_THREE], done=go("https://careers.acme.com/us/en/applythankyou?status=success&jobSeqNo=ACMEUS77")),
                                          "https://careers.acme.com/us/en/applythankyou": job("", "<h2>Thank you for applying!</h2>")}, {**ID, **CV, "auth": "Yes", "visa": "No"})

PH2 = [x.replace("<div class=apply-form>", "<div class=job-apply>") for x in (PH_ONE, PH_TWO, PH_THREE)]
add("phenom-review-without-fields", "Phenom", PH, {PH: job(f'<a class="btn primary-button au-target" href="{PH_AP}">Apply Now</a>'), PH_AP: page(f"Apply | {T} | Acme", [form(x) for x in PH2],
    done=say("<h2>Thank you for applying!</h2>"))}, {**ID, **CV, "auth": "Yes", "visa": "No"}, note="live 29 Dec (phenompeople): Next/Review did not advance; the review step holds no field")
EF_TWO = "https://acme.eightfold.ai/careers/apply?pid=5002&domain=acme.com"
add("eightfold-questions-step-without-form-tag", "Eightfold", EF_TWO, {EF_TWO: page(f"{T} | Acme", [f"<h1>{T}</h1>" + cv("Upload resume") + ident() + btn("Next", "next()"),
    f"<h1>{T}</h1><h2>Questions</h2>" + radio("auth", AUTH_Q) + btn("Submit Application")], done=say("<h2>Application submitted</h2><p>Thank you for applying to Acme.</p>"))},
    {**ID, **CV, "auth": "Yes"}, note="the second step holds one question and is not inside a form element")

# ===================================================================================================== Jobvite, BambooHR, Workable, Recruitee
JV = "https://jobs.jobvite.com/acme/job/oAbCdEfG"
JV_FORM = ("<h2>DevOps Engineer</h2><form onsubmit='return false'>" + ident() + sel("country", "Country", ("Iceland", "India", "Indonesia"), first="&nbsp;") + cv("Resume")
           + radio("auth", AUTH_Q) + btn("Send Application", attrs='class="jv-button jv-button-primary"') + "</form>")
add("jobvite-send", "Jobvite", JV, {JV: job(f'<a class="jv-button jv-button-primary jv-button-apply" href="{JV}/apply">Apply</a>'), JV + "/apply": page(f"Acme Careers - {T}", [JV_FORM], done=say("<h2>Thank you!</h2><p>Your application has been sent.</p>"))},
    {**ID, "country": "India", **CV, "auth": "Yes"}, form_url=JV + "/apply")

BB = "https://acme.bamboohr.com/careers/77"


def fab(k, label, opts):
    return (f'<div class="fab-FormField f" data-k="{k}" data-r><label class="fab-Label fab-Label--required" for="{k}-hidden">{label}*</label><div class="fab-Select"><input type="hidden" id="{k}-hidden" name="{k}">'
            f'<button type="button" class="fab-SelectToggle" aria-haspopup="true" aria-expanded="false" aria-label="{label} –Select–" onclick="menu(this, {cfg(opts=list(opts), list="menu", role="menuitem", text=".fab-SelectToggle__content")})">'
            f'<div class="fab-SelectToggle__content">–Select–</div></button></div></div>')


def bamboo(widgets):
    return {BB: page(f"{T} - Acme", [f"<h1>{T}</h1>" + btn("Apply for This Job", "step++;show()"), f"<h1>{T}</h1><form onsubmit='return false'>" + ident() + widgets + cv("Resume") + btn("Submit Application") + "</form>"],
                     done=say("<h2>Thank you!</h2><p>Your application was submitted successfully.</p>"))}


add("bamboohr-native", "BambooHR", BB, bamboo(radio("auth", AUTH_Q)), {**ID, **CV, "auth": "Yes"})
add("bamboohr-select-button", "BambooHR", BB, bamboo(fab("country", "Country", ("Iceland", "India", "Indonesia"))), {**ID, **CV, "country": "India"}, note="the site's own select: a button that opens a menu")

WK = "https://apply.workable.com/acme/j/ABCDEF1234"


def wk_select(k, label, opts):
    return (f'<div class="f" data-ui="QA_1" data-k="{k}" data-r><label for="input_{k}_input"><span id="{k}_label">{label}</span><strong>*</strong></label><div data-input-type="select" class="styles--1">'
            f'<input id="input_{k}_input" type="text" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-required="true" aria-labelledby="{k}_label" readonly value="" '
            f'onclick="menu(this, {cfg(opts=list(opts), where="near")})"></div></div>')


def workable(widgets):
    f = (f"<h1>{T}</h1><form data-ui=application-form onsubmit='return false'>" + ident() + cv("Resume") + widgets + btn("Submit application", attrs="data-ui=apply-button") + "</form>")
    return {WK: job(f'<a data-ui="overview-apply-now" href="{WK}/apply/">Apply for this job</a>'), WK + "/apply": page(f"{T} - Acme", [f], done=say("<h2>Thank you!</h2><p>Your application was submitted successfully.</p>"))}


add("workable-role-radios", "Workable", WK, workable(f'<div class="f" data-k="auth" data-r><span id="qa">{AUTH_Q}*</span><fieldset role="radiogroup" aria-labelledby="qa" aria-required="true">' + "".join(
    f'<div role="radio" aria-checked="false" tabindex="0" onclick="[...this.parentElement.children].forEach(x=>x.setAttribute(\'aria-checked\',x===this));this.closest(\'[data-k]\').dataset.v=\'{o}\'"><span>{o}</span></div>' for o in ("Yes", "No")) + "</fieldset></div>"),
    {**ID, **CV, "auth": "Yes"}, form_url=WK + "/apply")
add("workable-readonly-dropdown", "Workable", WK, workable(wk_select("auth", AUTH_Q, ("Yes", "No"))), {**ID, **CV, "auth": "Yes"}, form_url=WK + "/apply", note="drop-down = read-only input with role=combobox")

RC = "https://acme.recruitee.com/o/devops-engineer"
RC_FORM = ("<form onsubmit='return false'>" + inp("name", "Full name") + inp("email", "Email address", type="email") + inp("phone", "Phone number", type="tel") + cv("CV or resume") + radio("auth", AUTH_Q)
           + tick("ok", CONSENT) + btn("Send") + "</form>")
RC_BAD = tick("ok", "I agree to the processing of my personal data").replace("<label>", "<label>")
add("recruitee-tab", "Recruitee", RC, {RC: page(f"{T} - Acme", [f"<h1>{T}</h1><div role=tablist><a role=tab href=#>Job details</a></div>" + btn("Apply", "step++;show()"), f"<h1>{T}</h1>" + RC_FORM], done=say("<h2>All done!</h2><p>Your application has been successfully submitted!</p>"))},
    {**NAME, **CV, "auth": "Yes", "ok": "checked"})

# ===================================================================================================== Teamtailor, Personio, Zoho, Keka
TT = "https://acme.teamtailor.com/jobs/88001-devops-engineer"
TT_FORM = (f"<h1>{T}</h1><form id=new_candidate onsubmit='return false'>" + ident() + cv("Upload resume") + sel("auth", AUTH_Q, ("Yes", "No"), first="Choose an option") + tick("ok", CONSENT)
           + tick("pool", "Yes, Acme can contact me directly about specific future job opportunities.", req=False) + btn("Submit application") + "</form>")
add("teamtailor-form", "Teamtailor", TT, {TT: job(f'<a href="{TT}/applications/new">Apply for this job</a>'), TT + "/applications/new": page(f"{T} - Acme", [TT_FORM], done=say("<h1>Thank you for your application!</h1>"))},
    {**ID, **CV, "auth": "Yes", "ok": "checked"}, form_url=TT + "/applications/new")

PS = "https://acme.jobs.personio.de/job/600700"


def personio(submit, extra=""):
    form = (f"<h1>{T}</h1><form onsubmit='return false'>" + inp("first", "Vorname") + inp("last", "Nachname") + inp("email", "E-Mail", type="email") + inp("phone", "Telefon", type="tel") + cv("Lebenslauf") + extra
            + f'<button type="submit" onclick="submitted()">{submit}</button></form>')
    return {PS: job(f'<a href="{PS}/apply">Jetzt bewerben</a>'), PS + "/apply": page(f"{T} | Acme", [form], done=say("<h2>Vielen Dank für Ihre Bewerbung!</h2><p>Wir haben Ihre Bewerbung erhalten.</p>"))}


add("personio-german", "Personio", PS, personio("Bewerbung absenden"), {**ID, **CV}, form_url=PS + "/apply")
add("personio-german-salary", "Personio", PS, personio("Bewerbung absenden", inp("pay", "Gehaltsvorstellung (EUR, brutto pro Jahr)")), expect="stop", reason="Gehaltsvorstellung", note="the profile holds a rupee amount only")

ZH = "https://acme.zohorecruit.in/jobs/Careers/70001/DevOps-Engineer"


def zrow(k, label, inner, req=True):
    return f'<div class="crc-form-row f" data-k="{k}"{" data-r" if req else ""}><label class="crm-from-label">{label} {"<span class=mandatory>*</span>" if req else ""}</label>{inner}</div>'


ZH_FORM = ("<form onsubmit='return false'>" + zrow("first", "First Name", '<div><lyte-input><input name="rec-form_First_Name"></lyte-input></div>') + zrow("last", "Last Name", '<div><lyte-input><input name="rec-form_Last_Name"></lyte-input></div>')
           + zrow("email", "Email", '<div><lyte-input><input name="rec-form_Email"></lyte-input></div>')
           + zrow("cv", "Resume", '<div><button type="button">Browse</button><input type="file" name="rec-form_attachment_1"></div>')
           + zrow("notice", "Notice Period", f'<lyte-dropdown class="mandatoryField"><lyte-drop-button style="display:inline-block;border:1px solid" onclick="zd(this)">-None-</lyte-drop-button></lyte-dropdown>') + btn("Submit Application") + "</form>")
ZH_JS = "function zd(b) { closeMenus(); const m = document.createElement('lyte-drop-box'); m.className = 'menu'; m.style.display = 'block'; for (const t of ['-None-', 'Immediate', '30 days', '60 days']) { const o = document.createElement('lyte-drop-item'); o.style.display = 'block'; o.textContent = t; o.onclick = () => { b.textContent = t; b.closest('[data-k]').dataset.v = t === '-None-' ? '' : t; closeMenus(); }; m.append(o); } document.body.append(m); }"
add("zoho-menu-from-profile", "Zoho Recruit", ZH, {ZH: page(f"{T} - Acme", [f"<h1>{T}</h1>" + btn("I'm interested", "step++;show()"), f"<h1>{T}</h1>" + ZH_FORM], done=say("<h2>Your application has been submitted successfully.</h2>"), extra=ZH_JS)},
    {"first": "Asha", "last": "Rao", "email": "asha@example.com", **CV, "notice": "30 days"}, note="a required menu that the profile answers (notice period)")

KK = "https://acme.keka.com/careers/jobdetails/9100"
KK_AP = "https://acme.keka.com/careers/applyjob/9100"


def keka(extra, done_text):
    f = (f"<h1>{T}</h1><form onsubmit='return false'>" + inp("first", "First Name") + inp("last", "Last Name") + inp("email", "Email", type="email") + inp("phone", "Mobile Phone", type="tel")
         + cv("Resume") + extra + '<div class="f" data-k="ok" data-r><div><input type="checkbox" name="consent"><span>By applying, you hereby accept the data processing terms under the Privacy Policy and give consent to processing of the data as part of this job application</span></div></div>'
         + btn("Apply Now", attrs='class="btn btn-primary"') + "</form>")
    return {KK: job(f'<a class="btn btn-primary" href="{KK_AP}">Apply</a>'), KK_AP: page(f"{T} - Acme", [f], done=say(done_text))}


KK_TRUTH = {**ID, **CV, "ok": "checked", "notice": "30", "exp": "2"}
KK_X = inp("exp", "Total Experience (in years)", type="number") + inp("notice", "Notice Period (in days)", type="number")
add("keka-apply-now", "Keka", KK, keka(KK_X, "<h2>Thank you for applying!</h2>"), KK_TRUTH, form_url=KK_AP)
add("keka-toast-only", "Keka", KK, {**keka(KK_X, ""), KK_AP: keka(KK_X, "")[KK_AP].replace("function done() {", "function done() { const t = document.createElement('div'); t.className = 'toast'; t.textContent = 'You have successfully applied for this job'; document.body.append(t); setTimeout(() => t.remove(), 2500); return;")},
    KK_TRUTH, note="the only proof is a toast that disappears")

# ===================================================================================================== Darwinbox, Freshteam
DB = "https://acme.darwinbox.in/ms/candidate/careers/a62f00000001"


def mat(k, label, opts):
    return (f'<mat-form-field class="f" data-k="{k}" data-r style="display:block"><mat-label id="{k}-l">{label}<span class="mat-mdc-form-field-required-marker">*</span></mat-label><mat-select role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-required="true" aria-labelledby="{k}-l" tabindex="0" '
            f'style="display:block;border:1px solid;padding:6px;cursor:pointer" onclick="menu(this, {cfg(opts=list(opts), text=".mat-mdc-select-value")})"><div class="mat-mdc-select-trigger"><div class="mat-mdc-select-value">&nbsp;</div></div></mat-select></mat-form-field>')


def darwin(widgets):
    f = f"<h1>{T}</h1><div class=candidate-form>" + form(ident() + cv("Upload Resume") + widgets + btn("Submit")) + "</div>"
    return {DB: page(f"{T} | Acme", [f"<h1>{T}</h1><p>Pune</p>" + btn("Apply Now", "step++;show()"), f], done=say("<h2>Application submitted successfully</h2>"))}


add("darwinbox-material-select", "Darwinbox", DB, darwin(mat("auth", AUTH_Q, ("Yes", "No"))), {**ID, **CV, "auth": "Yes"}, note="Angular Material: mat-select is not a form element")
add("darwinbox-readonly-date", "Darwinbox", DB, darwin('<div class="f" data-k="dob" data-r><label for="dob">Date of Birth*</label><input id="dob" readonly placeholder="DD-MM-YYYY" aria-haspopup="dialog" onclick="hit(\'calendar\')"></div>'),
    expect="stop", reason="Date of Birth", note="a read-only date box that only its calendar can fill")

FT = "https://acme.freshteam.com/jobs/ftAbCd12/devops-engineer"


def ember(k, label, opts):
    return (f'<div class="form-group f" data-k="{k}" data-r><label class="required">{label} *</label><div class="ember-basic-dropdown-trigger ember-power-select-trigger" role="button" aria-haspopup="listbox" aria-expanded="false" tabindex="0" '
            f'style="border:1px solid;padding:6px;cursor:pointer" onclick="menu(this, {cfg(opts=list(opts), text=".ember-power-select-selected-item")})"><span class="ember-power-select-selected-item">Select</span></div></div>')


def fresh(widgets):
    f = f"<h1>{T}</h1><form onsubmit='return false'>" + ident() + cv("Resume") + widgets + btn("Submit Application") + "</form>"
    return {FT: job(f'<a href="{FT}/apply">Apply Now</a>'), FT + "/apply": page(f"{T} - Acme", [f], done=say("<h2>Thank you</h2><p>We have received your application.</p>"))}


add("freshteam-native", "Freshteam", FT, fresh(sel("auth", AUTH_Q, ("Yes", "No"))), {**ID, **CV, "auth": "Yes"}, form_url=FT + "/apply")
add("freshteam-power-select", "Freshteam", FT, fresh(ember("auth", AUTH_Q, ("Yes", "No"))), {**ID, **CV, "auth": "Yes"}, form_url=FT + "/apply", note="Ember drop-down: div role=button")

# ===================================================================================================== LinkedIn Easy Apply
LI = "https://www.linkedin.com/jobs/view/4000000001"


def li_modal(html, foot, pct=0):
    return (f'<div class="jobs-easy-apply-modal artdeco-modal" role="dialog" aria-labelledby="mh"><h2 id="mh">Apply to Acme</h2><progress value="{pct}" max="100"></progress><form onsubmit="return false">{html}</form><footer>{foot}</footer></div>')


def li_f(k, label, value="", err="", req=True):
    return (f'<div class="fb-dash-form-element f" data-k="{k}"{" data-r" if req else ""}><label class="artdeco-text-input--label" for="sl-{k}">{label}</label><input id="sl-{k}" class="artdeco-text-input--input" value="{value}" {"required" if req else ""}><div class="artdeco-inline-feedback" id="er-{k}"></div></div>')


def li_sel(k, label, opts, value=0):
    return sel(k, f'<span aria-hidden="true">{label}</span><span class="hid">{label}</span>', opts, star="", first="Select an option", value=value, attrs='required aria-required="true"')


LI_CONTACT = li_modal("<h3>Contact info</h3>" + li_sel("email", "Email address", ("asha@example.com",), 1) + li_sel("cc", "Phone country code", ("Afghanistan (+93)", "India (+91)"), 2) + li_f("phone", "Mobile phone number", "9876543210"), btn("Next", "next()", attrs="data-easy-apply-next-button"), 0)
LI_Q = li_modal("<h3>Additional Questions</h3>" + radio("auth", AUTH_Q, star="") .replace('type="radio"', 'type="radio" required') + li_f("exp", "How many years of work experience do you have with Kubernetes?"), btn("Back", "back()") + btn("Review", "next()"), 66)
LI_REVIEW = li_modal("<h3>Review your application</h3><p>The employer will also receive a copy of your profile.</p>" + tick("follow", "Follow Acme to stay up to date with their page.", req=False, on=True), btn("Back", "back()") + btn("Submit application"), 100)


def linkedin(q=LI_Q, contact=LI_CONTACT):
    start = f'<h1>{T}</h1><div>Acme</div><p>Pune</p><button class="jobs-apply-button" aria-label="Easy Apply to {T} at Acme" onclick="step++;show()">Easy Apply</button>'
    done = say(f'<h1>{T}</h1><div>Acme</div><div role="dialog" aria-modal="true" aria-labelledby="ps"><h2 id="ps">Application sent</h2><p>Your application was sent to Acme!</p><button>Done</button></div>')
    return {LI: page(f"{T} | Acme | LinkedIn", [start, contact, q, LI_REVIEW], done=done)}


LI_TRUTH = {"email": "asha@example.com", "cc": "India (+91)", "phone": "9876543210", "auth": "Yes", "exp": "2", "follow": ""}
add("linkedin-years-known", "LinkedIn", LI, linkedin(), LI_TRUTH, platform="linkedin")
add("linkedin-years-unknown", "LinkedIn", LI, linkedin(LI_Q.replace("Kubernetes", "Terraform")), expect="stop", reason="Terraform", platform="linkedin")
add("linkedin-wrong-contact-prefill", "LinkedIn", LI, linkedin(contact=LI_CONTACT.replace('value="9876543210"', 'value="9000011111"')), LI_TRUTH, platform="linkedin", note="LinkedIn remembers the phone number of an older application")
