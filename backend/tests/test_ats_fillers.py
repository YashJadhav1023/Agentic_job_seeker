"""ATS adapters (hub/ats): Workday wizard, Greenhouse security code, Lever / Ashby one-page pickers.

Fake ATS pages mirror the selectors the adapters port from deepmroot/log-apply. They are served with ctx.route at the
real ATS hosts (so ats.detect matches) and nothing reaches the network: unknown URLs are aborted. Page events (a step
accepted, a sign-in, a submit) are recorded as requests to /__event/<name>."""
import os
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
import ats

ROOT = Path(__file__).resolve().parent.parent

PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "experience_years": "2",
                  "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True,
                  "willing_to_relocate": "Yes", "headline": "DevOps Engineer", "linkedin": "https://linkedin.com/in/asha",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": "2024"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 600000, "current_ctc_inr": 0, "notice_period_days": 30},
    "hr_outreach": {"gmail_user": "asha@example.com"},
    "search": {"skills": ["Kubernetes", "AWS"]},
}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    facts = ca.facts(p, "Worked at Beta Corp on Kubernetes")
    facts["how_did_you_hear"] = "Company Website"
    facts["qa"] = {"phone device type": "Mobile"}
    return facts


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def run(browser, F, tmp_path, url, pages, dry, **kw):
    """-> (result, events). pages: {url_prefix: html}; the longest matching prefix wins."""
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)

    def route(r):
        u = r.request.url
        if "/__event/" in u:
            events.append(u.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        hit = max((p for p in pages if u.startswith(p)), key=len, default=None)
        if hit is None:
            return r.abort()
        return r.fulfill(status=200, content_type="text/html", body=pages[hit])
    ctx.route("**/*", route)
    try:
        res = ca.apply_one(ctx, {"id": 3, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, dry,
                           shot_dir=tmp_path / "shots", step_pause_ms=50, **kw)
    finally:
        ctx.close()
    return res, events


# ---------------------------------------------------------------- detect
@pytest.mark.parametrize("url,kind", [
    ("https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/DevOps_R1", "workday"),
    ("https://acme.wd1.myworkdayjobs.com/External/job/X", "workday"),
    ("https://wd3.myworkdaysite.com/recruiting/acme/External/job/X", "workday"),
    ("https://boards.greenhouse.io/acme/jobs/123", "greenhouse"),
    ("https://job-boards.greenhouse.io/acme/jobs/123", "greenhouse"),
    ("https://job-boards.eu.greenhouse.io/acme/jobs/123", "greenhouse"),
    ("https://jobs.lever.co/acme/1a2b", "lever"),
    ("https://jobs.eu.lever.co/acme/1a2b", "lever"),
    ("https://jobs.ashbyhq.com/acme/uuid", "ashby"),
    ("https://careers.acme.com/jobs/1", None),
    ("https://myworkdayjobs.com.evil.example/job", None),
    ("https://evilgreenhouse.io/acme/jobs/1", None),
    ("https://user:pw@jobs.lever.co/acme/1", None),
    ("ftp://jobs.lever.co/acme/1", None),
    ("https://www.linkedin.com/jobs/view/1", None),
    ("", None),
])
def test_detect_ats_hosts(url, kind):
    assert ats.detect(url) == kind


# ---------------------------------------------------------------- Workday
WD = "https://acme.wd5.myworkdayjobs.com"
WD_JOB = WD + "/en-US/External/job/Pune/DevOps-Engineer_R1"
WD_JOB_PAGE = f"""<title>DevOps Engineer</title><h2 data-automation-id=jobPostingHeader>DevOps Engineer</h2><p>Acme - Pune</p>
<a data-automation-id=adventureButton role=button href="/en-US/External/job/Pune/DevOps-Engineer_R1/apply">Apply</a>"""

WD_APP = r"""<title>Acme Careers</title><div id=app></div>
<script>
const WALL = __WALL__, SAVED = "__SAVED__";
let view = 'start', step = 1;
const hit = p => fetch('/__event/' + p, p === 'submitted' ? {method: 'POST'} : {});
const $ = id => document.getElementById(id);
const footer = (label, fn) => `<div data-automation-id=pageFooter style="position:relative;display:inline-block;margin:20px">
  <button data-automation-id=pageFooterNextButton>${label}</button>
  <div data-automation-id=click_filter aria-label="${label}" style="position:absolute;left:0;top:0;right:0;bottom:0" onclick="${fn}"></div></div>`;
const listbox = (id, label, req) => `<div><label for=${id}>${label}${req ? '*' : ''}</label>
  <button type=button id=${id} aria-haspopup=listbox onclick="openList(this)">Select One</button></div>`;
const OPTIONS = {'address--countryRegion': ['India', 'United States of America'], 'phoneNumber--phoneType': ['Landline', 'Mobile'],
  'education-4--degree': ['High School', "Bachelor's Degree", "Master's Degree"], 'q1': ['Yes', 'No'],
  'gender': ['Male', 'Female', 'I do not wish to answer']};
function closeLists() { document.querySelectorAll('.pop').forEach(e => e.remove()); }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeLists(); });
function openList(btn) {
  closeLists();
  const ul = document.createElement('ul'); ul.className = 'pop'; ul.setAttribute('role', 'listbox');
  for (const t of OPTIONS[btn.id]) { const li = document.createElement('li'); li.setAttribute('role', 'option'); li.textContent = t;
    li.onclick = () => { btn.textContent = t; closeLists(); }; ul.appendChild(li); }
  btn.after(ul);
}
const PROMPT = {'': ['Job Board', 'Company Website', 'Referral'], 'Job Board': ['LinkedIn', 'Indeed']};
function openPrompt(level) {
  closeLists();
  const box = document.createElement('div'); box.className = 'pop'; box.setAttribute('data-automation-id', 'activeListContainer');
  for (const t of PROMPT[level || '']) { const o = document.createElement('div'); o.setAttribute('data-automation-id', 'promptOption');
    o.setAttribute('role', 'option'); o.textContent = t;
    o.onclick = () => { if (PROMPT[t]) { openPrompt(t); return; }
      $('src-sel').innerHTML = '<div data-automation-id=selectedItem>' + t + '</div>'; closeLists(); };
    box.appendChild(o); }
  $('src-box').after(box);
}
function uploaded(inp) { $('files').innerHTML = '<div data-automation-id=file-upload-item>' + inp.files[0].name + '</div>'; }
const val = id => ($(id) && ($(id).value !== undefined && $(id).tagName !== 'BUTTON' ? $(id).value : $(id).textContent)) || '';
const PAGES = [null,
  ['My Information', () => `
    <div data-automation-id=formField-source><label for=source--source>How Did You Hear About Us?*</label>
      <div id=src-box data-automation-id=multiselectInputContainer><input id=source--source placeholder=Search onclick="openPrompt()"></div>
      <div id=src-sel></div></div>
    ${listbox('address--countryRegion', 'Country', 1)}
    <div><label for=name--legalName--firstName>Given Name(s)*</label><input id=name--legalName--firstName required></div>
    <div><label for=name--legalName--lastName>Family Name*</label><input id=name--legalName--lastName required></div>
    ${listbox('phoneNumber--phoneType', 'Phone Device Type', 1)}
    <div><label for=phoneNumber--phoneNumber>Phone Number*</label><input id=phoneNumber--phoneNumber type=tel required></div>`,
    () => $('src-sel').innerText.trim() === 'Company Website' && val('address--countryRegion') === 'India'
      && val('name--legalName--firstName') === 'Asha' && val('name--legalName--lastName') === 'Rao'
      && val('phoneNumber--phoneType') === 'Mobile' && val('phoneNumber--phoneNumber').length > 5],
  ['My Experience', () => `
    <div data-automation-id=resumeSection><h3>Resume/CV*</h3>
      <div data-automation-id=file-upload-drop-zone style="padding:20px;border:1px dashed">Drop file here
        <input type=file data-automation-id=file-upload-input-ref style="display:none" onchange="uploaded(this)"></div>
      <div id=files></div></div>
    <div><label for=education-4--school>School or University*</label><input id=education-4--school required></div>
    ${listbox('education-4--degree', 'Degree', 1)}
    <fieldset><legend>To (Actual or Expected)*</legend>
      <input id=education-4--lastYearAttended-dateSectionYear-input data-automation-id=dateSectionYear-input aria-label=Year></fieldset>`,
    () => $('files').innerText.includes('resume.pdf') && val('education-4--school') === 'PICT'
      && val('education-4--degree') === "Bachelor's Degree" && val('education-4--lastYearAttended-dateSectionYear-input') === '2024'],
  ['Application Questions', () => `
    ${listbox('q1', 'Are you legally authorized to work in India?', 1)}
    <div><label for=q2>Notice period (days)*</label><input id=q2 required></div>`,
    () => val('q1') === 'Yes' && val('q2') === '30'],
  ['Voluntary Disclosures', () => `
    ${listbox('gender', 'Gender', 0)}
    <div><label><input type=checkbox id=terms required> I have read and consent to the terms and conditions*</label></div>`,
    () => val('gender') === 'I do not wish to answer' && $('terms').checked],
  ['Self Identify', () => `
    <div><label for=sid-name>Name*</label><input id=sid-name required></div>
    <fieldset><legend>Date*</legend>
      <input id=selfIdentifiedDisabilityData--dateSignedOn-dateSectionMonth-input data-automation-id=dateSectionMonth-input aria-label=Month>
      <input id=selfIdentifiedDisabilityData--dateSignedOn-dateSectionDay-input data-automation-id=dateSectionDay-input aria-label=Day>
      <input id=selfIdentifiedDisabilityData--dateSignedOn-dateSectionYear-input data-automation-id=dateSectionYear-input aria-label=Year></fieldset>
    <fieldset><legend>Please check one of the boxes below:*</legend>
      <label><input type=checkbox id=d1> Yes, I have a disability (or previously had a disability)</label>
      <label><input type=checkbox id=d2> No, I do not have a disability and have not had one in the past</label>
      <label><input type=checkbox id=d3> I do not want to answer</label></fieldset>`,
    () => val('sid-name') === 'Asha Rao' && val('selfIdentifiedDisabilityData--dateSignedOn-dateSectionYear-input').length === 4
      && $('d3').checked && !$('d1').checked && !$('d2').checked],
  ['Review', () => `<p>DevOps Engineer</p><p>Review your answers before you submit.</p>`, () => true],
];
function next() {
  if (!PAGES[step][2]()) { $('err').textContent = 'Errors found on page ' + step; hit('rejected' + step); return; }
  hit('accepted' + step); step++; render();
}
function go(v) { view = v; render(); }
function signIn() { if ($('pw').value === SAVED && $('em').value === 'asha@example.com') { hit('signin'); go('verify'); }
  else $('err').textContent = 'Wrong email address or password'; }
function render() {
  const app = $('app');
  if (view === 'start') app.innerHTML = `<h2>Start Your Application</h2><p>DevOps Engineer</p>
    <button data-automation-id=autofillWithResume>Autofill with Resume</button>
    <button data-automation-id=applyManually onclick="go(WALL ? 'create' : 'wizard')">Apply Manually</button>`;
  else if (view === 'create') app.innerHTML = `<h2>Create Account</h2>
    <label for=em>Email Address*</label><input id=em data-automation-id=email type=email>
    <label for=pw>Password*</label><input id=pw data-automation-id=password type=password>
    <label for=vp>Verify New Password*</label><input id=vp data-automation-id=verifyPassword type=password>
    <label><input type=checkbox data-automation-id=createAccountCheckbox> I agree to the terms</label>
    ${footer('Create Account', "hit('create')")}
    <button type=button data-automation-id=signInLink onclick="go('signin')">Sign In</button>`;
  else if (view === 'signin') app.innerHTML = `<h2>Sign In</h2>
    <label for=em>Email Address*</label><input id=em data-automation-id=email type=email>
    <label for=pw>Password*</label><input id=pw data-automation-id=password type=password>
    ${footer('Sign In', 'signIn()')}<div id=err></div>`;
  else if (view === 'verify') app.innerHTML = `<h2>Verify your email</h2><p>Enter the code we sent to your email.</p>
    <label for=vc>Verification code</label><input id=vc>
    <button type=button onclick="if ($('vc').value === '482913') { hit('verified'); go('wizard'); }">Verify</button>`;
  else if (step < PAGES.length) {
    const [name, html] = PAGES[step];
    app.innerHTML = `<div data-automation-id=progressBar><div data-automation-id=progressBarActiveStep>current step ${step} of 6 ${name}</div></div>
      <h2>${name}</h2>${html()}<div id=err role=alert></div>
      ${step === 6 ? footer('Submit', "hit('submitted');document.getElementById('app').innerHTML='<h2>Application Submitted</h2><p>Your application has been submitted.</p>'") : footer('Save and Continue', 'next()')}`;
  }
}
render();
</script>"""


def workday_pages(wall=False, saved=""):
    return {WD_JOB: WD_JOB_PAGE, WD_JOB + "/apply": WD_APP.replace("__WALL__", "true" if wall else "false").replace("__SAVED__", saved)}


@pytest.mark.parametrize("html", [
    "<h1>Security Check</h1><p>Support ID: example-123 – Client IP: 192.0.2.1</p>",
    "<h1>Security Check</h1><p>Please wait</p><div>Support ID: example</div>",
    "<title> Security Check </title><p>Please wait</p>",
])
def test_workday_security_check_stops_before_title_or_form(browser, F, tmp_path, html):
    import selected_apply

    res, events = run(browser, F, tmp_path, WD_JOB, {WD_JOB: html}, dry=True)
    assert res["status"] == "captcha" and res["reason_code"] == "human_verification", res
    assert res["filled"] == 0 and not res["submission_attempted"] and not events
    reviewed = selected_apply.review_reason(res, "career", WD_JOB)
    assert selected_apply.result_state(reviewed) == "human_check"
    assert reviewed["reason_code"] == "human_verification"


def test_security_check_in_job_copy_is_not_a_challenge(browser):
    page = browser.new_page()
    try:
        for html in (
            "<title>Security Check Engineer</title><p>Must pass a background/security check.</p>",
            "<h1>Security Check</h1><p>Background screening is required.</p>",
            "<h1>DevOps Engineer</h1><p>Security Check</p><p>Support ID: 123</p>",
            "<p>Security Check is required.</p><p>Support ID: 123</p>",
            "<h1>Security Check</h1><p>Support ID required for this role.</p>",
        ):
            page.set_content(html)
            assert not cb._blockers(page)["challenge"], html
    finally:
        page.close()


def test_workday_human_check_does_not_survive_a_successful_handoff(browser, F, tmp_path):
    pages = workday_pages()
    pages[WD_JOB] = "<title>Security Check</title>"

    def human(page, kind, reason):
        if kind != "human_check":
            return False
        page.goto(WD_JOB + "/apply")
        return True

    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=True, human=human)
    assert res["status"] == "dry_filled" and not res.get("reason_code"), res
    assert not res["submission_attempted"] and "submitted" not in events


def test_workday_wizard_fills_pages_and_stops_at_review_in_dry_run(browser, F, tmp_path):
    res, events = run(browser, F, tmp_path, WD_JOB, workday_pages(), dry=True)
    assert res["status"] == "dry_filled" and res["ats"] == "workday", (res, events)
    assert [e for e in events if e.startswith("accepted")] == [f"accepted{i}" for i in range(1, 6)], events
    assert not [e for e in events if e.startswith("rejected")], events
    assert "submitted" not in events and res["submission_attempted"] is False and res["submission_confirmed"] is False
    assert res["steps"] == 6


def test_workday_account_wall_reuses_saved_account(browser, F, tmp_path, monkeypatch):
    import site_accounts
    import verify_mail
    host = "acme.wd5.myworkdayjobs.com"
    saved = site_accounts.create(host, "asha@example.com")
    calls = []
    monkeypatch.setattr(verify_mail, "wait_for", lambda profile, h, since, **k: calls.append(h) or {"code": "482913"})
    created = []
    real_create = site_accounts.create
    monkeypatch.setattr(site_accounts, "create", lambda *a, **k: created.append(a) or real_create(*a, **k))
    account = cb.make_account(PROFILE, F, {"title": "DevOps Engineer", "company": "Acme"})
    res, events = run(browser, F, tmp_path, WD_JOB, workday_pages(wall=True, saved=saved), dry=False, account=account)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, events)
    assert "signin" in events and "verified" in events and "create" not in events, events
    assert events.count("submitted") == 1
    assert not created and site_accounts.hosts() == [host]  # no second account for a host already saved
    assert calls == [host]  # the emailed code came through verify_mail.wait_for


# ---------------------------------------------------------------- Greenhouse
GH_JOB = "https://job-boards.greenhouse.io/acme/jobs/123"
COMBO_JS = r"""
const $ = id => document.getElementById(id);
const hit = p => fetch('/__event/' + p, p === 'submitted' ? {method: 'POST'} : {});
function closeLists() { document.querySelectorAll('.pop').forEach(e => e.remove()); }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeLists(); });
function openCombo(inp, opts, onPick) {
  closeLists();
  const q = (inp.value || '').toLowerCase();
  const box = document.createElement('div'); box.className = 'pop'; box.setAttribute('role', 'listbox');
  for (const t of opts.filter(o => o.toLowerCase().includes(q))) {
    const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = t;
    o.onclick = () => { onPick(inp, t); closeLists(); }; box.appendChild(o); }
  inp.parentElement.appendChild(box);
}
"""
GH_PAGE = r"""<title>Job Application for DevOps Engineer at Acme</title><h1>DevOps Engineer</h1><div id=app>
<form id=application onsubmit="event.preventDefault()">
 <div><label for=first_name>First Name*</label><input id=first_name required></div>
 <div><label for=last_name>Last Name*</label><input id=last_name required></div>
 <div><label for=email>Email*</label><input id=email type=email required></div>
 <div><label for=phone>Phone*</label><input id=phone type=tel required></div>
 <div><label for=country>Country*</label><div class=select__control><div id=country-val></div>
   <input id=country role=combobox aria-required=true onclick="gh(this)" oninput="gh(this)"></div></div>
 <div><label for=candidate-location>Location (City)*</label><div class=select__control><div id=candidate-location-val></div>
   <input id=candidate-location role=combobox aria-required=true onclick="gh(this)" oninput="gh(this)"></div></div>
 <div><label for=resume>Resume/CV*</label><input id=resume type=file required></div>
 <div><label for=question_1>Are you legally authorized to work in India?*</label><div class=select__control><div id=question_1-val></div>
   <input id=question_1 role=combobox aria-required=true onclick="gh(this)" oninput="gh(this)"></div></div>
 <button type=button onclick="submit1()">Submit application</button>
</form></div>
<script>""" + COMBO_JS + r"""
const GH = {'country': ['Iceland', 'India', 'Indonesia'], 'candidate-location': ['Pune, Maharashtra, India', 'Punta Arenas, Chile'],
            'question_1': ['Yes', 'No']};
function gh(inp) { openCombo(inp, GH[inp.id], (i, t) => { $(i.id + '-val').innerHTML = '<div class=select__single-value>' + t + '</div>'; i.value = ''; }); }
const sel = id => ($(id + '-val').innerText || '').trim();
function submit1() {
  if (!($('first_name').value === 'Asha' && $('last_name').value === 'Rao' && $('email').value && $('phone').value
        && $('resume').files.length && sel('country') === 'India' && sel('candidate-location').startsWith('Pune,') && sel('question_1') === 'Yes')) {
    hit('rejected'); return; }
  hit('code-requested');
  $('app').innerHTML = '<h2>Security code</h2><p>We sent a security code to your email. Enter the 8-character code to submit.</p>'
    + [0,1,2,3,4,5,6,7].map(i => `<input id=security-input-${i} maxlength=1 aria-label="Security code character ${i + 1}">`).join('')
    + '<button type=button onclick="submit2()">Submit application</button>';
}
function submit2() {
  const code = [0,1,2,3,4,5,6,7].map(i => $('security-input-' + i).value).join('');
  if (code !== 'AB12CD34') { hit('bad-code'); return; }
  hit('submitted');
  $('app').innerHTML = '<h2>Thank you for applying.</h2><p>Your application has been received.</p>';
}
</script>"""


@pytest.mark.parametrize("dry", [True, False])
def test_greenhouse_security_code_from_mail(browser, F, tmp_path, dry):
    calls = []

    def wait_mail(host, since):
        calls.append(host)
        return {"code": "AB12CD34"}
    res, events = run(browser, F, tmp_path, GH_JOB, {GH_JOB: GH_PAGE}, dry=dry, wait_mail=wait_mail)
    assert res["ats"] == "greenhouse" and "rejected" not in events, (res, events)
    if dry:
        assert res["status"] == "dry_filled" and not events and not calls, (res, events)
        assert res["submission_attempted"] is False
    else:
        assert res["status"] == "applied" and res["submission_confirmed"], (res, events)
        assert events == ["code-requested", "submitted"] and calls == ["job-boards.greenhouse.io"]
        assert res.get("security_code") == "entered" and "AB12CD34" not in repr(res)  # the code itself is never stored


def test_greenhouse_missing_code_stays_unconfirmed(browser, F, tmp_path):
    res, events = run(browser, F, tmp_path, GH_JOB, {GH_JOB: GH_PAGE}, dry=False, wait_mail=lambda host, since: {})
    assert res["status"] == "unconfirmed" and res["submission_attempted"] and not res["submission_confirmed"], (res, events)
    assert "submitted" not in events


# ---------------------------------------------------------------- Lever / Ashby
LV_JOB = "https://jobs.lever.co/acme/1a2b"
LV_PAGE = r"""<title>Acme - DevOps Engineer</title><h2>DevOps Engineer</h2><div id=app>
<form onsubmit="event.preventDefault()"><ul>
 <li class=application-question><label for=resume>Resume/CV ✱</label><input type=file id=resume name=resume required></li>
 <li class=application-question><label for=name>Full name ✱</label><input id=name name=name required></li>
 <li class=application-question><label for=email>Email ✱</label><input id=email name=email type=email required></li>
 <li class=application-question><label for=phone>Phone</label><input id=phone name=phone></li>
 <li class=application-question><label for=org>Current company</label><input id=org name=org></li>
 <li class=application-question><label for=location-input>Current location ✱</label>
   <input id=location-input name=location oninput="lv(this)"><input type=hidden id=selected-location name=selectedLocation>
   <div class=dropdown-results id=dr></div></li>
 <li class=application-question><div class=application-label>Are you willing to relocate? ✱</div>
   <label><input type=radio name="cards[0][field0]" value=Yes required> Yes</label>
   <label><input type=radio name="cards[0][field0]" value=No> No</label></li>
</ul><button type=button id=btn-submit onclick="sub()">Submit application</button></form></div>
<script>
const $ = id => document.getElementById(id);
const hit = p => fetch('/__event/' + p, p === 'submitted' ? {method: 'POST'} : {});
function lv(inp) {
  const q = inp.value.toLowerCase();
  $('dr').innerHTML = ['Pune, Maharashtra, India', 'Punjab, India'].filter(c => q && c.toLowerCase().startsWith(q))
    .map(c => `<div class=dropdown-location onclick="pickLoc(this)">${c}</div>`).join('');
}
function pickLoc(o) { $('selected-location').value = JSON.stringify({name: o.textContent}); $('location-input').value = o.textContent; $('dr').innerHTML = ''; }
function sub() {
  const reloc = document.querySelector('input[name="cards[0][field0]"]:checked');
  if (!($('name').value === 'Asha Rao' && $('email').value && $('resume').files.length && $('org').value === 'Beta Corp'
        && $('selected-location').value.includes('Pune') && reloc && reloc.value === 'Yes')) { hit('rejected'); return; }
  hit('submitted'); $('app').innerHTML = '<h3>Application submitted!</h3><p>Thanks for applying to Acme.</p>';
}
</script>"""

TAKEN = "<script>fetch('/__event/taken', {method: 'POST'})</script>"  # the page that opens sends his stored application
AB_JOB = "https://jobs.ashbyhq.com/acme/0f6c-uuid"
AB_PAGE = r"""<title>DevOps Engineer @ Acme</title><h1>DevOps Engineer</h1><div id=app>
 <div class=_fieldEntry><label for=_systemfield_name>Name*</label><input id=_systemfield_name required></div>
 <div class=_fieldEntry><label for=_systemfield_email>Email*</label><input id=_systemfield_email type=email required></div>
 <div class=_fieldEntry><label for=_systemfield_resume>Resume*</label><input id=_systemfield_resume type=file required></div>
 <div class=_fieldEntry><label for=loc>Location*</label><div><input id=loc role=combobox aria-required=true oninput="ab(this)"></div></div>
 <div class=_fieldEntry><label for=school>School*</label><div><input id=school role=combobox aria-required=true oninput="sc(this)"></div></div>
 <div class=_fieldEntry><label>Are you legally authorized to work in India?*</label>
   <div class=_yesno><input type=checkbox name=auth style="display:none">
   <button type=button onclick="yn(this, true)">Yes</button><button type=button onclick="yn(this, false)">No</button></div></div>
 <div class=_fieldEntry><label for=start>Earliest start date</label><input id=start placeholder="Pick date..."></div>
 <button type=button onclick="sub()">Submit Application</button></div>
<script>""" + COMBO_JS + r"""
function ab(inp) { if (inp.value) openCombo(inp, ['Pune, Maharashtra, India', 'Pune, Ohio, United States'], (i, t) => { i.value = t; i.setAttribute('data-picked', t); }); }
function sc(inp) { if (inp.value) openCombo(inp, ['Harvard University', 'PICT', 'Other'], (i, t) => { i.value = t; i.setAttribute('data-picked', t); }); }
function yn(b, yes) { b.parentElement.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', 'false'));
  b.setAttribute('aria-pressed', 'true'); b.parentElement.querySelector('input').checked = yes; }
function sub() {
  if (!($('_systemfield_name').value === 'Asha Rao' && $('_systemfield_email').value && $('_systemfield_resume').files.length
        && $('loc').getAttribute('data-picked') === 'Pune, Maharashtra, India' && $('school').getAttribute('data-picked') === 'PICT'
        && document.querySelector('input[name=auth]').checked && !$('start').value)) { hit('rejected'); return; }
  hit('submitted'); $('app').innerHTML = '<h2>Thank you for applying!</h2><p>Your application was successfully submitted.</p>';
}
</script>"""


def test_entry_urls():
    assert ats.entry_url("lever", "https://jobs.lever.co/acme/1a2b?lever-source=x") == "https://jobs.lever.co/acme/1a2b/apply"
    assert ats.entry_url("lever", "https://jobs.lever.co/acme/1a2b/apply") == "https://jobs.lever.co/acme/1a2b/apply"
    assert ats.entry_url("ashby", "https://jobs.ashbyhq.com/acme/uuid") == "https://jobs.ashbyhq.com/acme/uuid/application"
    assert ats.entry_url("ashby", "https://jobs.ashbyhq.com/acme/uuid/application") == "https://jobs.ashbyhq.com/acme/uuid/application"
    assert ats.entry_url("workday", "https://acme.wd5.myworkdayjobs.com/x") == "https://acme.wd5.myworkdayjobs.com/x"
    assert ats.entry_url(None, "https://careers.acme.com/j") == "https://careers.acme.com/j"


@pytest.mark.parametrize("kind,job,pages", [
    ("lever", LV_JOB, {LV_JOB + "/apply": LV_PAGE, LV_JOB: "<h2>DevOps Engineer</h2><p>No form on the posting page.</p>"}),
    ("ashby", AB_JOB, {AB_JOB + "/application": AB_PAGE, AB_JOB: "<h1>DevOps Engineer</h1><p>Overview only.</p>"}),
])
@pytest.mark.parametrize("dry", [True, False])
def test_lever_and_ashby_one_page_forms(browser, F, tmp_path, kind, job, pages, dry):
    res, events = run(browser, F, tmp_path, job, pages, dry=dry)
    assert res["ats"] == kind and "rejected" not in events, (res, events)
    if dry:
        assert res["status"] == "dry_filled" and "submitted" not in events and res["submission_attempted"] is False, (res, events)
    else:
        assert res["status"] == "applied" and res["submission_confirmed"] and events == ["submitted"], (res, events)


def test_generic_site_is_unchanged(browser, F, tmp_path):
    """A site without an adapter: no ats key, the generic filler alone (same page markup as an ATS would not matter)."""
    url = "https://careers.acme.com/jobs/1"
    page = LV_PAGE.replace("oninput=\"lv(this)\"", "")
    res, _ = run(browser, F, tmp_path, url, {url: page}, dry=True)
    assert "ats" not in res and res["status"] in ("dry_filled", "unresolved"), res


# ---------------------------------------------------------------- review fixes (OpenQodex 2026-12-14)
GH_POSTAL_PAGE = GH_PAGE.replace("hit('code-requested');", "hit('stays'); return;").replace(
    ' <button type=button onclick="submit1()">',
    ' <div><label for=postal_code>Postal code</label><input id=postal_code></div>\n <button type=button onclick="submit1()">', 1)


def test_greenhouse_postal_code_is_not_a_security_code_step(browser, F, tmp_path):
    calls = []
    res, events = run(browser, F, tmp_path, GH_JOB, {GH_JOB: GH_POSTAL_PAGE}, dry=False,
                      wait_mail=lambda host, since: calls.append(host) or {"code": "AB12CD34"})
    assert calls == [] and events.count("stays") == 1, (res, events)  # no mail wait, no second Submit
    assert res.get("security_code") is None and res["status"] != "applied", (res, events)


def test_short_hiring_posts_do_not_merge_contacts_or_links(browser):
    import post_scanner
    page = browser.new_page()
    try:
        page.set_content("""<section>
          <article><h2>Feed post</h2>Alice: Hiring. Email jobs@alpha.test</article>
          <article><h2>Feed post</h2>Bob: Hiring. <a href="https://beta.test/jobs/1">Apply</a></article>
        </section>""")
        posts = page.evaluate(post_scanner.EXTRACT_JS)
        assert len(posts) == 2 and not posts[0]["links"] and "alpha.test" not in posts[1]["text"]
        assert posts[1]["links"] == ["https://beta.test/jobs/1"]
    finally:
        page.close()


def test_workday_same_page_manual_chooser_advances_without_reclick(browser, F, tmp_path):
    pages = workday_pages()
    # First click opens a chooser without changing the URL. Keep the original
    # Apply visible to catch retrying it rather than selecting Apply Manually.
    pages[WD_JOB] = f"""<h2>DevOps Engineer</h2><p>Acme - Pune</p>
      <button onclick="fetch('/__event/entry');document.getElementById('manual').hidden=false">Apply</button>
      <button id=manual hidden onclick="location.href='{WD_JOB}/apply'">Apply Manually</button>"""
    pages[WD_JOB + "/apply"] = TAKEN + "<h2>Thank you for applying</h2><p>Your application has been received.</p>"
    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert events.count("entry") == 1
    assert res.get("submission_confirmed") is True, res


def test_list_uses_only_the_matching_job_card(browser, F, tmp_path):
    url = "https://careers.acme.test/jobs"
    cards = """<article><h2>Cloud Engineer</h2><span class=company-name>Acme</span>
        <a href="/apply-now/?job_id=1">Apply Now</a></article>
        <article><h2>DevOps Engineer</h2><span class=company-name>Acme</span>
        <a href="/apply-now/?job_id=2">Apply Now</a></article>"""
    pages = {url: cards,
             "https://careers.acme.test/apply-now/?job_id=1": "<p>Wrong job</p>",
             "https://careers.acme.test/apply-now/?job_id=2": """<h1>DevOps Engineer</h1>
             <form><label>First name<input name="firstName" required></label>
             <label>Last name<input name="lastName" required></label>
             <label>Email<input name="email" type="email" required></label>
             <button type=submit>Submit application</button></form>"""}
    result, _ = run(browser, F, tmp_path, url, pages, dry=True)
    assert result["status"] == "dry_filled" and result["filled"] >= 3, result
    pages[url] = cards.replace("Cloud Engineer", "DevOps Engineer")
    result, _ = run(browser, F, tmp_path, url, pages, dry=True)
    assert result.get("reason_code") == "ambiguous_posting" and not result.get("submission_attempted"), result


def test_workday_date_reply_reopens_unanswered_sections_and_fills_tiny_inputs(browser, F):
    from ats import workday
    from datetime import date
    import form_qa
    label = "What is your desired start date?*"
    F["notice_days"] = None  # with a notice period the start date is derived and nobody is asked
    page = browser.new_page()
    try:
        fields = "".join(f'<input role="spinbutton" required data-automation-id="dateSection{part}-input" '
                         f'id="opaque-{part}" style="width:.09px;border:0;padding:0">' for part in ("Month", "Day", "Year"))
        page.set_content(f"<fieldset><legend>{label}</legend>{fields}</fieldset>")
        page.locator("#opaque-Month").fill("2")
        assert workday.prepare("workday", page, F, {}) == [label]
        assert page.locator("input:not([data-ajs-skip])").count() == 3  # the "2" nobody confirmed stays open too (contract 4.4)
        year = date.today().year + 1
        F["qa"][form_qa.answer_key(label)] = f"2/2/{year % 100:02d}"
        assert workday.prepare("workday", page, F, {}) == []
        assert page.locator("input").evaluate_all("xs=>xs.map(x=>x.value)") == ["2", "02", str(year)]
        assert page.locator("input[data-ajs-skip]").count() == 3
        page.set_content(f'<fieldset><legend>{label}</legend>{fields}</fieldset>')
        page.locator("#opaque-Day").evaluate("e=>e.oninput=()=>e.value=''")
        assert workday.prepare("workday", page, F, {}) == [label]
        assert page.locator("#opaque-Day").get_attribute("data-ajs-skip") is None
    finally:
        page.close()


def test_workday_start_date_requires_one_valid_interpretation():
    from ats import workday
    from datetime import date
    year = date.today().year + 1
    for raw in (f"{year}-05-24", f"24/5/{year}", f"05/24/{year}"):
        assert workday._saved_start_date(raw) == (str(year), "05", "24")
    for raw in (f"2/3/{year}", f"31/2/{year}", "2001-02-03", "anytime"):
        assert workday._saved_start_date(raw) is None


def test_workday_question_listboxes_use_real_labels_and_explicit_answers(browser, F):
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content("""
          <div><label for="a">Are you legally permitted to work in the country where this job is located?*</label>
            <button id="a" aria-haspopup="listbox" aria-label=" Select One Required">Select One</button></div>
          <div><label for="s">Will you now or in the future require Sponsorship?*</label>
            <button id="s" aria-haspopup="listbox" aria-label=" Select One Required">Select One</button></div>
          <div role="listbox"></div>
          <script>
            const box = document.querySelector('[role=listbox]');
            for (const b of document.querySelectorAll('button')) b.onclick = () => {
              box.innerHTML = '<div role="option">Yes</div><div role="option">No</div>';
              for(const opt of box.children) opt.onclick=()=>{b.textContent=opt.textContent;box.innerHTML=''};
            };
          </script>""")
        assert workday.prepare("workday", page, F, {"location": "Pune, India"}) == []
        assert page.locator("button").all_inner_texts() == ["Yes", "No"]
    finally:
        page.close()


def test_workday_extension_never_reuses_phone_number(F):
    import form_qa
    from ats import kit
    from career_apply_decide import decide
    field = dict(kit.desc("Extension", [], False, kind="text"), id="phoneNumber--extension", type="tel")
    assert decide(field, F, {}, ask=lambda *a: F["phone"])[0] == "skip"
    field["required"] = True
    assert decide(field, F, {}, ask=lambda *a: F["phone"])[0] == "unresolved"
    form_qa.keep(F, "Phone extension", "0045")  # a bare "Extension" says nothing without its phone: it is kept under its full name
    assert decide(field, F, {})[:2] == ("fill", "0045")
    assert decide(dict(field, value="0045"), F, {})[0] == "skip"
    assert decide(dict(field, value="77"), F, {})[:2] == ("fill", "0045")  # his answer replaces another value (contract 4.4)


def test_workday_rejected_continue_is_not_a_possible_submission(browser, F, tmp_path):
    pages = workday_pages()
    pages[WD_JOB + "/apply"] = pages[WD_JOB + "/apply"].replace(
        "function next() {", """function next() {
        $('err').innerHTML='<h3>Errors Found</h3><div>Error-Please check the required date.</div>';
        hit('validation'); return;""")
    result, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert events == ["validation"], (result, events)
    assert result["status"] == "unresolved" and result["reason_code"] == "input_required", result
    assert result["submission_attempted"] is False


def test_workday_full_journey_reply_validation_and_single_submit(browser, F, tmp_path):
    from datetime import date
    year = date.today().year + 1
    asked = []
    F["notice_days"] = None  # with a notice period the start date is derived and nobody is asked

    def ask_user(question, options):
        asked.append((question, options))
        if "desired start date" in question.lower():
            return f"2/2/{year % 100:02d}"
        return ""

    # Step 1: prefilled Month=2, blank Day/Year, tiny spinbuttons, both real-style listboxes,
    # resume upload persistence on step 2, one simulated validation failure on step 3 before advancing,
    # then a single Submit on step 6.
    app_html = r"""<title>Acme Careers</title><div id=app></div>
<script>
const hit = p => fetch('/__event/' + p, p === 'submitted' ? {method: 'POST'} : {});
const $ = id => document.getElementById(id);
let step = 1, valFailed = false;
const state = {m: '2', d: '', y: '', auth: 'Select One', sponsor: 'Select One', file: ''};
const footer = (label, fn) => `<div data-automation-id=pageFooter><button data-automation-id=pageFooterNextButton onclick="${fn}">${label}</button></div>`;
function openYn(btn, key) {
  const box = $('yn-box');
  box.innerHTML = '<div role=option>Yes</div><div role=option>No</div>';
  for (const o of box.children) o.onclick = () => { state[key] = o.textContent; btn.textContent = o.textContent; box.innerHTML = ''; };
}
function saveInputs() {
  if ($('opaque-Month')) state.m = $('opaque-Month').value;
  if ($('opaque-Day')) state.d = $('opaque-Day').value;
  if ($('opaque-Year')) state.y = $('opaque-Year').value;
}
function next() {
  saveInputs();
  if (step === 1 && !(state.m === '2' && Number(state.d) === 2 && state.y === '__YEAR__' && state.auth === 'Yes' && state.sponsor === 'No')) {
    $('err').innerHTML = '<h3>Errors Found</h3><div>Error-Please complete all required answers.</div>';
    hit('bad1'); return;
  }
  if (step === 2 && !state.file.includes('resume.pdf')) {
    $('err').innerHTML = '<h3>Errors Found</h3><div>Error-Resume missing.</div>';
    hit('bad2'); return;
  }
  if (step === 3 && !valFailed) {
    valFailed = true;
    $('err').innerHTML = '<h3>Errors Found</h3><div>Error-Please confirm the required date.</div>';
    hit('validation'); return;
  }
  hit('accepted' + step); step++; render();
}
function onResume(inp) { state.file = inp.files[0].name; $('files').textContent = state.file; hit('uploaded'); }
function submitFinal() {
  hit('submitted');
  $('app').innerHTML = '<h2>Application Submitted</h2><p>Your application has been submitted.</p>';
}
function render() {
  const app = $('app');
  if (step === 1) {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 1 of 6 My Information</div>
      <h2>My Information</h2>
      <fieldset><legend>What is your desired start date?*</legend>
        <input role=spinbutton required data-automation-id=dateSectionMonth-input id=opaque-Month value="${state.m}" style="width:.09px;border:0;padding:0">
        <input role=spinbutton required data-automation-id=dateSectionDay-input id=opaque-Day value="${state.d}" style="width:.09px;border:0;padding:0">
        <input role=spinbutton required data-automation-id=dateSectionYear-input id=opaque-Year value="${state.y}" style="width:.09px;border:0;padding:0">
      </fieldset>
      <div><label for=a>Are you legally permitted to work in the country where this job is located?*</label>
        <button type=button id=a aria-haspopup=listbox aria-label=" Select One Required" onclick="openYn(this, 'auth')">${state.auth}</button></div>
      <div><label for=s>Will you now or in the future require Sponsorship?*</label>
        <button type=button id=s aria-haspopup=listbox aria-label=" Select One Required" onclick="openYn(this, 'sponsor')">${state.sponsor}</button></div>
      <div id=yn-box role=listbox></div><div id=err role=alert></div>${footer('Save and Continue', 'next()')}`;
  } else if (step === 2) {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 2 of 6 My Experience</div>
      <h2>My Experience</h2>
      <div data-automation-id=resumeSection><h3>Resume/CV*</h3>
        <input type=file data-automation-id=file-upload-input-ref onchange="onResume(this)">
        <div id=files>${state.file}</div></div>
      <div id=err role=alert></div>${footer('Save and Continue', 'next()')}`;
  } else if (step === 3) {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 3 of 6 Application Questions</div>
      <h2>Application Questions</h2><p>Saved resume: ${state.file}</p>
      <div id=err role=alert></div>${footer('Save and Continue', 'next()')}`;
  } else if (step === 4) {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 4 of 6 Voluntary Disclosures</div>
      <h2>Voluntary Disclosures</h2><p>Saved resume: ${state.file}</p>
      <div id=err role=alert></div>${footer('Save and Continue', 'next()')}`;
  } else if (step === 5) {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 5 of 6 Self Identify</div>
      <h2>Self Identify</h2><p>Saved resume: ${state.file}</p>
      <div id=err role=alert></div>${footer('Save and Continue', 'next()')}`;
  } else {
    app.innerHTML = `<div data-automation-id=progressBarActiveStep>current step 6 of 6 Review</div>
      <h2>Review</h2><p>Resume: ${state.file}</p><p>Start date: ${state.m}/${state.d}/${state.y}</p>
      <div id=err role=alert></div>${footer('Submit', 'submitFinal()')}`;
  }
}
render();
</script>""".replace("__YEAR__", str(year))
    pages = {WD_JOB: WD_JOB_PAGE, WD_JOB + "/apply": app_html}
    job = {"id": 99, "url": WD_JOB, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    events = []

    def route(r):
        u = r.request.url
        if "/__event/" in u:
            events.append(u.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        hit = max((p for p in pages if u.startswith(p)), key=len, default=None)
        return r.abort() if hit is None else r.fulfill(status=200, content_type="text/html", body=pages[hit])

    ctx.route("**/*", route)
    try:
        # First pass replies in-app on the same DOM, uploads the resume, then stops on step 3 validation failure.
        res1 = ca.apply_one(ctx, job, F, dry=False, ask_user=ask_user, shot_dir=tmp_path / "shots", step_pause_ms=50)
        assert any("desired start date" in q.lower() for q, _ in asked), asked
        asked_count = len(asked)
        assert res1["status"] == "unresolved" and res1["reason_code"] == "input_required", res1
        assert res1["submission_attempted"] is False and "validation" in events and "submitted" not in events
        assert "bad1" not in events and "bad2" not in events, events
        # Resume on same DOM state using a second context with validation now passing, verifying one Submit.
        pages2 = {WD_JOB: WD_JOB_PAGE, WD_JOB + "/apply": app_html.replace("let step = 1, valFailed = false;", "let step = 1, valFailed = true;")}
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx2.set_default_timeout(8000)
        events2 = []

        def route2(r):
            u = r.request.url
            if "/__event/" in u:
                events2.append(u.rsplit("/__event/", 1)[1])
                return r.fulfill(status=204, body="")
            hit = max((p for p in pages2 if u.startswith(p)), key=len, default=None)
            return r.abort() if hit is None else r.fulfill(status=200, content_type="text/html", body=pages2[hit])

        ctx2.route("**/*", route2)
        try:
            res2 = ca.apply_one(ctx2, job, F, dry=False, ask_user=ask_user, shot_dir=tmp_path / "shots2", step_pause_ms=50)
            assert res2["status"] == "applied" and res2["submission_confirmed"] is True, res2
            assert len(asked) == asked_count, asked
            assert "bad1" not in events2 and "bad2" not in events2, events2
            assert events2.count("uploaded") == 1 and events2.count("submitted") == 1, events2
        finally:
            ctx2.close()
    finally:
        ctx.close()


def test_workday_final_submit_timeout_stays_unconfirmed(browser, F, tmp_path):
    pages = workday_pages()
    pages[WD_JOB + "/apply"] = pages[WD_JOB + "/apply"].replace(
        "hit('submitted');document.getElementById('app').innerHTML='<h2>Application Submitted</h2><p>Your application has been submitted.</p>'",
        "hit('submitted'); /* simulated server timeout: no confirmation rendered */")
    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert events.count("submitted") == 1, events
    assert res["status"] == "unconfirmed" and res["submission_attempted"] is True, res
    assert not res.get("submission_confirmed"), res


def test_workday_validation_guards_final_unnumbered_and_stale_banner(browser, F, tmp_path):
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content('<div data-automation-id=progressBarActiveStep>current step 6 of 6 Review</div>'
                         '<h3>Errors Found</h3><div>Error-Stale</div>')
        assert workday.pending_step(page) == ""
        assert workday.validation_blocked(page, "", "Errors Found\nError-Stale") is False
        page.set_content('<div data-automation-id=progressBarActiveStep>Application Questions</div>'
                         '<h3>Errors Found</h3><div>Error-Stale</div>')
        assert workday.pending_step(page) == ""
        page.set_content('<div data-automation-id=progressBarActiveStep>current step 2 of 6 My Experience</div>')
        step = workday.pending_step(page)
        assert step == "current step 2 of 6 My Experience"
        stale = "Errors Found\nError-Old message."
        assert workday.validation_blocked(page, step, stale, before_body=stale) is False
        assert workday.validation_blocked(page, step, "Errors Found\nError-New message.", before_body=stale) is True
    finally:
        page.close()

    # End-to-end: a stale pre-click Errors Found banner must not abort a Save and Continue that advances after delay.
    pages = workday_pages()
    pages[WD_JOB + "/apply"] = pages[WD_JOB + "/apply"].replace(
        "<div id=err role=alert></div>",
        "<div id=err role=alert><h3>Errors Found</h3><div>Error-Old message.</div></div>").replace(
        "function next() {",
        "function next() { if (step === 1) { hit('delayed'); setTimeout(() => { hit('accepted1'); step++; render(); }, 900); return; }")
    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"] is True and events.count("submitted") == 1, (res, events)


def test_workday_date_edge_cases_rerender_and_signature_timezone(browser, F):
    from ats import workday
    from datetime import date, timedelta
    import form_qa
    # 2-digit year 24/5/30 and edge rejections
    assert workday._saved_start_date("24/5/30") == ("2030", "05", "24")
    assert workday._saved_start_date("2020-01-01") is None
    assert workday._saved_start_date("2030-02-30") is None
    assert workday._saved_start_date("2/3/30") is None

    label = "What is your desired start date?*"
    year = date.today().year + 1
    F["qa"][form_qa.answer_key(label)] = f"2/2/{year % 100:02d}"
    page = browser.new_page()
    try:
        fields = "".join(f'<input role="spinbutton" required data-automation-id="dateSection{part}-input" '
                         f'id="opaque-{part}">' for part in ("Month", "Day", "Year"))
        # The date the owner gave replaces another month on the form and is read back (contract 4.4, section 8).
        page.set_content(f"<fieldset><legend>{label}</legend>{fields}</fieldset>")
        page.locator("#opaque-Month").fill("3")
        assert workday.prepare("workday", page, F, {}) == []
        assert page.locator("input").evaluate_all("xs=>xs.map(x=>x.value)") == ["02", "02", str(year)]
        # A form that keeps its own month is never passed off as answered.
        page.set_content(f"<fieldset><legend>{label}</legend>{fields}</fieldset>")
        page.locator("#opaque-Month").fill("3")
        page.locator("#opaque-Month").evaluate("e => e.oninput = () => { e.value = '3'; }")
        assert workday.prepare("workday", page, F, {}) == [label]
        assert page.locator("#opaque-Month").get_attribute("data-ajs-skip") is None

        # Dynamic rerender clearing input on input event leaves field unmarked so next pass retries it.
        page.set_content(f"<fieldset><legend>{label}</legend>{fields}</fieldset>")
        page.locator("#opaque-Day").evaluate("e => e.oninput = () => { e.value = ''; }")
        assert workday.prepare("workday", page, F, {}) == [label]
        assert page.locator("#opaque-Day").get_attribute("data-ajs-skip") is None

        # Prefilled signature date within +/-1 day (UTC vs local TZ) is accepted; stale date is rejected.
        yesterday = date.today() - timedelta(days=1)
        sig = (f'<fieldset><legend>Date*</legend>'
               f'<input id="dateSignedOn-dateSectionMonth-input" data-automation-id="dateSectionMonth-input" value="{yesterday.month:02d}">'
               f'<input id="dateSignedOn-dateSectionDay-input" data-automation-id="dateSectionDay-input" value="{yesterday.day:02d}">'
               f'<input id="dateSignedOn-dateSectionYear-input" data-automation-id="dateSectionYear-input" value="{yesterday.year}"></fieldset>')
        page.set_content(sig)
        assert workday.prepare("workday", page, F, {}) == []
        stale = date.today() - timedelta(days=10)
        page.set_content(sig.replace(f'value="{yesterday.month:02d}"', f'value="{stale.month:02d}"')
                         .replace(f'value="{yesterday.day:02d}"', f'value="{stale.day:02d}"')
                         .replace(f'value="{yesterday.year}"', f'value="{stale.year}"'))
        assert workday.prepare("workday", page, F, {}) == ["Date*"]
    finally:
        page.close()


def test_workday_extension_edge_cases_and_non_phone_guard(F):
    import form_qa
    from ats import kit
    from career_apply_decide import decide
    # An optional extension holding the full phone number is emptied: nobody confirmed it (contract 4.4), and no number is made up.
    opt_ext = dict(kit.desc("Extension", [], False, kind="text"), id="phoneNumber--extension", type="tel", value=F["phone"])
    assert decide(opt_ext, F, {})[:2] == ("fill", "")
    # tel-kind descriptor and numeric/non-numeric string maxlength must enforce limits or fall back safely.
    tel_ext = dict(kit.desc("Extension", [], True, kind="tel"), id="phoneNumber--extension", type="tel", maxlength="3")
    assert decide(tel_ext, F, {}, ask=lambda *a: F["phone"])[0] == "unresolved"
    form_qa.keep(F, "Phone extension", "1234")
    assert decide(tel_ext, F, {})[0] == "unresolved"
    assert decide(dict(tel_ext, maxlength="4"), F, {})[:2] == ("fill", "1234")
    assert decide(dict(tel_ext, maxlength="abc"), F, {})[:2] == ("fill", "1234")
    assert decide(dict(tel_ext, maxlength=True), F, {})[:2] == ("fill", "1234")
    # Bare "Extension" without phone context is not treated as a phone extension.
    non_phone = dict(kit.desc("Extension", [], True, kind="text"), id="browser_ext", type="text")
    form_qa.keep(F, non_phone, "v2")
    assert decide(non_phone, F, {})[:2] == ("fill", "v2")


def test_workday_apply_that_opens_no_form_is_needs_review_not_unconfirmed(browser, F, tmp_path):
    pages = {WD_JOB: WD_JOB_PAGE, WD_JOB + "/apply": "<title>Acme Careers</title><p>Loading</p>"}
    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert res["submission_attempted"] is False and res["status"] == "no_form", res


def test_workday_apply_that_only_shows_a_confirmation_is_not_sure(browser, F, tmp_path):
    """Reading a page is no application: without a request the site took, its thanks may be about anything."""
    pages = {WD_JOB: WD_JOB_PAGE,
             WD_JOB + "/apply": "<title>Acme Careers</title><h2>Thank you for applying</h2><p>Your application has been received.</p>"}
    res, _ = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert res["status"] == "unconfirmed" and not res["submission_confirmed"], res


def test_workday_apply_that_sends_and_shows_a_confirmation_is_applied(browser, F, tmp_path):
    pages = {WD_JOB: WD_JOB_PAGE,
             WD_JOB + "/apply": TAKEN + "<title>Acme Careers</title><h2>Thank you for applying</h2><p>Your application has been received.</p>"}
    res, events = run(browser, F, tmp_path, WD_JOB, pages, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"] is True and res["submission_attempted"] is True, res


@pytest.mark.parametrize("raw,code,expected", [
    ("+91 98765 43210", "India (+91)", "9876543210"),
    ("+44 7700 900123", "United Kingdom (+44)", "7700900123"),
    ("00919876543210", "India (+91)", "9876543210"),
    ("9876543210", "India (+91)", "9876543210"),
    ("+919876543210", "", "+919876543210"),
    ("+919876543210", "United States (+1)", None),
])
def test_workday_separate_country_phone_code(browser, F, raw, code, expected):
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content(f"""<form>
          <div data-automation-id="formField-countryPhoneCode">
            <div data-automation-id="selectedItem">{code}</div>
            <input id="phoneNumber--countryPhoneCode" placeholder="Search">
            <div role="option">Australia (+61)</div>
          </div>
          <label for="phoneNumber--phoneNumber">Phone Number*</label>
          <input type="tel" id="phoneNumber--phoneNumber" required>
          <input id="phoneNumber--phoneExtension" value="42"></form>""")
        facts = dict(F, phone=raw)
        descs = cb._collect(page)
        ok = workday.national_phone_fields(page, descs, facts)
        assert ok == (expected is not None)
        if ok:
            d = next(d for d in descs if d["id"] == "phoneNumber--phoneNumber")
            action, value, _ = cb.decide(d, facts, {})
            assert (action, value) == ("fill", expected)
            assert cb._apply_action(page, d, action, value, facts)
            assert page.locator("#phoneNumber--phoneNumber").input_value() == expected
        assert facts["phone"] == raw
        assert page.locator("#phoneNumber--phoneExtension").input_value() == "42"
    finally:
        page.close()


@pytest.mark.parametrize("phone,country,existing,aligned", [
    ("+919876543210", "India", "", True),
    ("+919876543210", "India", "123456789", False),
    ("+919876543210", "Australia", "", False),
    ("9876543210", "India", "", False),
])
def test_workday_default_prefix_correction(browser, phone, country, existing, aligned):
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content("""<div data-automation-id="formField-countryPhoneCode">
          <div data-automation-id="multiselectInputContainer">
            <input type=text id="phoneNumber--countryPhoneCode" placeholder="Search">
          </div>
          <ul data-automation-id="selectedItemList"><li id=choice>
            <div data-automation-id="selectedItem">United States of America (+1)
              <div data-automation-id="DELETE_charm" onclick="choice.innerHTML=''">x</div>
            </div></li></ul>
          <div id=items></div></div>
          <input type=tel id="phoneNumber--phoneNumber">
          <script>
          const search=document.getElementById('phoneNumber--countryPhoneCode');
          search.onclick=()=>items.innerHTML='<div role=option>Argentina (+54)</div>';
          search.onkeydown=e=>{
            if (e.key==='Escape')items.innerHTML='';
            if(e.key==='Enter' && search.value==='India'){
              items.innerHTML='<div role=option>India (+91)</div>';
              items.firstChild.onclick=()=>{
                choice.innerHTML='<div data-automation-id="selectedItem">India (+91)</div>';
                items.innerHTML='';
              };
            }
          };
          </script>""")
        page.locator('#phoneNumber--phoneNumber').fill(existing)
        widget = {"id": "phoneNumber--countryPhoneCode"}
        assert workday._align_phone_code(page, widget, {"phone": phone, "country": country}) is aligned
        assert ("+91" if aligned else "+1") in page.locator("#choice").inner_text()
        assert page.locator('#phoneNumber--phoneNumber').input_value() == existing
    finally:
        page.close()


def test_source_category_asks_for_a_child_and_replays_both_levels(browser, F, monkeypatch):
    import form_qa
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content("""<div><label for=source--source>How Did You Hear About Us?*</label>
          <div data-automation-id=multiselectInputContainer><input id=source--source placeholder=Search required
          onclick="show(['Campus Campaign','Corporate Website','Employee Referral','Job Board','Social Referral'])"></div>
          <div id=selection></div><div id=choices></div></div>
          <script>
          window.clicks=[];
          function show(items) {
            choices.innerHTML='';
            for (const t of items) {
              const el=document.createElement('div');el.setAttribute('role','option');el.innerText=t;
              el.onclick=()=>{
                clicks.push(t);
                if(t==='Job Board'){setTimeout(()=>show(['Back','LinkedIn','Indeed','Other']),260);return}
                selection.innerHTML='<div data-automation-id=selectedItem>'+t+'</div>';choices.innerHTML='';
              };
              choices.append(el);
            }
          }
          document.onkeydown=e=>{if(e.key==='Escape')choices.innerHTML='';if(e.key==='Enter')clicks.push('Enter')}
          </script>""")
        root = form_qa.answer_key("How Did You Hear About Us?*")
        facts = {**F, "qa": {root: "Job Board"}}
        job = {"company": "Acme", "source": "career-freehire"}
        question = "Which application source under Job Board?"
        assert workday.prepare("workday", page, facts, job) == [question]
        assert not page.locator("#selection").inner_text()
        opts = job["_missing_options"][question]
        assert opts == ["LinkedIn", "Indeed", "Other"]
        assert form_qa.scope_for(question, "Acme") == "acme"
        monkeypatch.setattr(form_qa, "remember", lambda *args, **kwargs: None)
        field = {"kind": "select", "label": question, "name": question, "required": True,
                 "options": [{"text": opt, "value": opt} for opt in opts]}
        assert cb._ask_missing([field], facts, job, lambda *_: "Other", {"left": 1}) == 1
        assert facts["qa"][root] == "Job Board"
        assert workday.prepare("workday", page, facts, job) == []
        assert page.locator("#selection").inner_text() == "Other"
        assert page.evaluate("clicks") == ["Job Board", "Job Board", "Other"]
    finally:
        page.close()


def test_source_search_reaches_leaf_and_does_not_overwrite_phone_type(browser, F):
    from ats import workday
    page = browser.new_page()
    try:
        page.set_content("""<div><label for=source--source>How Did You Hear About Us?*</label>
          <div data-automation-id=multiselectInputContainer><input id=source--source placeholder=Search required
          onclick="show('Job Boards')" oninput="if(this.value==='LinkedIn')show('LinkedIn')"></div>
          <div id=selection></div><div id=choices></div></div>
          <div><label for=phoneNumber--phoneType>Phone Device Type*</label>
            <button aria-haspopup=listbox aria-required=true id=phoneNumber--phoneType onclick="phoneTypes(this)">Select One</button></div>
          <script>
          function show(t) {
            choices.innerHTML='<div data-automation-id=promptOption>'+t+'</div>';
            choices.firstChild.onclick=()=>{selection.innerHTML='<div data-automation-id=selectedItem>'+t+'</div>';choices.innerHTML=''}
          }
          function phoneTypes(b) {
            choices.innerHTML='<div role=option>Mobile</div><div role=option>Landline</div>';
            for(const opt of choices.children)opt.onclick=()=>{b.innerText=opt.innerText;choices.innerHTML=''}
          }
          document.onkeydown=e=>{if(e.key==='Escape')choices.innerHTML=''}
          </script>""")
        # 80 is Bengaluru as well as a mobile series: this number does not say what kind of phone it is
        facts = {**F, "phone": "+918041234567", "qa": {}, "how_did_you_hear": "LinkedIn"}
        job = {"source": "career-freehire"}
        missing = workday.prepare("workday", page, facts, job)
        assert page.locator("#selection").inner_text() == "LinkedIn"
        assert len(missing) == 1 and "Phone Device Type" in missing[0]
        assert job["_missing_options"][missing[0]] == ["Mobile", "Landline"]
        assert page.locator("button").inner_text() == "Select One"
        facts["qa"]["phone device type"] = "Landline"
        assert workday.prepare("workday", page, facts, job) == []
        assert page.locator("button").inner_text() == "Landline"
    finally:
        page.close()
