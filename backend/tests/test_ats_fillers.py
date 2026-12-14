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
    return ca.facts(p, "Worked at Beta Corp on Kubernetes")


def _chrome():
    cands = [os.environ.get("JOBHUB_CHROME", "")]
    cands += [str(p) for p in (ROOT / ".browsers").glob("chromium-*/chrome-linux*/chrome")]
    cands += [str(p) for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright").glob("chromium-*/chrome-win*/chrome.exe")]
    return next((c for c in cands if c and Path(c).exists()), "")


@pytest.fixture
def browser():
    exe = _chrome()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=True, executable_path=exe) if exe else p.chromium.launch(headless=True)
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium available ({type(e).__name__})")
        yield b
        b.close()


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
const hit = p => fetch('/__event/' + p);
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
