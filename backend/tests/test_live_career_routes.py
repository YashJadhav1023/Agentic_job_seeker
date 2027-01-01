"""Browser regressions for three live employer layouts. All requests intercepted."""
from urllib.parse import quote, urlencode

import pytest

import career_apply_browser as cb
from ats import portals
from test_ats_fillers import F, WD_JOB, browser, isolated, run  # noqa: F401


FORM = """
<form onsubmit="event.preventDefault();fetch('/__event/submitted', {method:'POST'});document.body.innerHTML='Your application has been received.'">
  <label>First Name<input required name=first></label>
  <label>Last Name<input required name=last></label>
  <label>Email<input required type=email name=email></label>
  <label>Resume<input required type=file name=resume></label>
  <button>Submit Application</button>
</form>"""


def test_workday_localized_manual_link_reaches_form_once(browser, F, tmp_path):
    url = WD_JOB.replace("/en-US/", "/")
    pages = {url: f"""<header><button data-automation-id=utilityButtonSignIn>Sign In</button></header>
        <h2>DevOps Engineer</h2><p>Acme - Pune</p>
        <a href="{url}/apply" onclick="event.preventDefault();fetch('/__event/entry');chooser.hidden=false">Apply</a>
        <div id=chooser hidden>
        <a href="{WD_JOB}/apply/autofillWithResume">Autofill with Resume</a>
        <a href="{WD_JOB}/apply/applyManually">Apply Manually</a></div>""",
        WD_JOB + "/apply/applyManually": FORM}
    res, events = run(browser, F, tmp_path, url, pages, dry=False)
    assert res.get("submission_confirmed"), res
    assert events == ["entry", "submitted"]


@pytest.mark.parametrize("target", [
    WD_JOB.replace("R1", "R2"), WD_JOB.replace("acme.", "other."), WD_JOB.replace("https:", "http:"),
    WD_JOB.replace("Pune", "Pune%2FX"), WD_JOB.replace("External", "Internal"),
])
def test_workday_manual_rejects_wrong_posting(target):
    assert not cb._workday_manual_link(WD_JOB, target + "/apply/applyManually")


ZOHO = "https://acme.zohorecruit.com/jobs/Careers/123456789"
ENTRY = """<h1>DevOps Engineer</h1>
<lyte-button id=detail-page-applybtn><button type=button>I'm interested</button></lyte-button>
<div class=cw-footer-action><lyte-button><button type=button class=cw-aply-job-action>I'm interested</button></lyte-button></div>
"""


def test_middle_name_never_falls_back_to_full_name_or_model(F):
    for field in ({"label": "Middle Name"}, {"name": "middleName"}, {"autocomplete": "additional-name"}):
        desc = dict(kind="text", required=False, **field)
        assert cb.decide(desc, F, {}, ask=lambda *_: "invented")[0] == "skip"
        assert cb.decide(dict(desc, required=True), F, {}, ask=lambda *_: "invented")[0] == "unresolved"


def test_nested_ashby_button_and_autofill_are_not_second_actions(browser):
    from career_apply_fields import is_captcha_text
    p = browser.new_page()
    try:
        p.set_content("""
          <a href="/acme/abc/application"><button>Apply for this Job</button></a>
          <div class=ashby-application-form-autofill-input-root>
            <label>Autofill from resume<input type=file></label>
          </div>
          <label>Resume<input required id=_systemfield_resume type=file></label>""")
        assert [b["tag"] for b in cb._apply_candidates(p)] == ["a"]
        assert [(d["kind"], d["required"]) for d in cb._collect(p)] == [("file", True)]
        p.set_content('<a href="/application"><button data-url="/unrelated">Apply</button></a>')
        assert len(cb._apply_candidates(p)) == 2
        assert not is_captcha_text("Do you currently hold active Security Check (SC) clearance?")
        assert is_captcha_text("Security check")
    finally:
        p.close()


def test_visible_verification_frame_stops_instead_of_missing_form(browser):
    p = browser.new_page()
    try:
        p.route("**/*", lambda r: r.fulfill(body=""))
        p.set_content('<iframe src="https://geo.captcha-delivery.com/captcha/"></iframe>')
        res = {}
        assert cb._blocked(p, res) and res["reason_code"] == "human_verification"
        p.set_content('<iframe hidden src="https://geo.captcha-delivery.com/captcha/"></iframe>')
        assert not cb._blocked(p, {})
    finally:
        p.close()


def test_employer_cards_exact_role_and_location_or_stop(browser):
    p = browser.new_page()
    try:
        cards = "".join(f'<article><h3>{role}</h3><div class=job-location>{city}</div>'
                        f'<a href="/jobs/{i}/apply">Apply</a></article>'
                        for i, (role, city) in enumerate([("Cloud Engineer", "Pune"), ("Cloud Engineer", "Delhi"),
                                                         ("Platform Engineer", "Pune")]))
        p.route("**/*", lambda r: r.fulfill(body=cards, content_type="text/html"))
        p.goto("https://www.acme.com/jobs")
        job = {"company": "Acme", "title": "Cloud Engineer", "location": "Pune"}
        buttons = cb._apply_candidates(p)
        assert cb._matching_listing(p, job, buttons) == [buttons[0]]
        assert not cb._matching_listing(p, dict(job, location=""), buttons)
        assert not cb._matching_listing(p, dict(job, company="Wrong"), buttons)
        assert cb._matching_listing(p, dict(job, title="Platform Engineer"), buttons) == [buttons[2]]
        p.goto("https://www.acme.com/jobs/123")
        assert not cb._matching_listing(p, job, cb._apply_candidates(p))
    finally:
        p.close()


def test_zoho_copies_only_on_detail_page(browser):
    p = browser.new_page()
    try:
        p.route("**/*", lambda r: r.fulfill(body=ENTRY, content_type="text/html"))
        p.goto(ZOHO)
        assert [b["zoho_entry"] for b in cb._apply_candidates(p)] == ["header"]
        p.set_content(ENTRY.replace("cw-footer-action", "other"))
        assert len(cb._apply_candidates(p)) == 2
        p.set_content(ENTRY + "<button type=button>Apply</button>")
        assert len(cb._apply_candidates(p)) == 3
        p.goto(ZOHO.rsplit("/", 1)[0])
        assert not cb._apply_candidates(p)
    finally:
        p.close()


def test_zoho_optional_login_labels_and_unique_resume(browser):
    markup = """
    <p class="awli-text xlarge-logged-out-text">Please sign in to apply with Acme</p>
    <form>
    <input type=file name=rec-easyresume_file aria-label="Upload your resume">
    <div class=crc-form-row><label class=crm-from-label>First Name *</label>
      <div><div><div><div><input name=rec-form_1></div></div></div></div></div>
    <div class=crc-form-row><label class=crm-from-label>City *</label>
      <lyte-autocomplete><input></lyte-autocomplete></div>
    <div class=crc-form-row><label class=crm-from-label>Resume *</label><input type=file name=rec-form_cv></div>
    <div class=crc-form-row><label class=crm-from-label>CAPTCHA *</label>
      <rec-captcha-component><input placeholder="Type below image text"></rec-captcha-component></div>
    </form>"""
    p = browser.new_page()
    try:
        p.route("**/*", lambda r: r.fulfill(body=markup, content_type="text/html"))
        p.goto(ZOHO)
        assert not cb._login_required(p, cb._blockers(p))
        assert [(cb.intent(d), d["required"]) for d in cb._find_form(p)[1]] == [
            ("first", True), ("city", True), ("resume", True), ("captcha", True)]
        p.set_content(markup + "<input type=password>")
        assert cb._login_required(p, cb._blockers(p))
        p.set_content(markup.replace("awli-text", "actual-wall"))
        assert cb._login_required(p, cb._blockers(p))
    finally:
        p.close()


def test_zoho_dial_code_and_job_scoped_menu(browser, F):
    import form_qa
    p = browser.new_page()
    try:
        p.set_content("""
          <style>lyte-drop-button,lyte-drop-item,lyte-drop-item span{display:block}</style>
          <form><crux-phone-component>
          <lyte-drop-button id=dial onclick="codes.hidden=false">(+1)</lyte-drop-button>
          <div hidden id=codes><lyte-drop-item onclick="dial.textContent='(+91)'; codes.hidden=true">India<span>+91</span></lyte-drop-item></div>
          <input name=rec-form_3></crux-phone-component>
          <div class=crc-form-row><label class=crm-from-label>Current Job Title *</label>
          <lyte-dropdown class=mandatoryField>
          <lyte-drop-button id=picker onclick="roles.hidden=false">-None-</lyte-drop-button>
          <div hidden id=roles><lyte-drop-item>-None-</lyte-drop-item><lyte-drop-item>Fresher</lyte-drop-item>
          <lyte-drop-item onclick="picker.textContent='None';roles.hidden=true">None</lyte-drop-item></div>
          </lyte-dropdown></div></form>
          <script>document.onkeydown=e=>{if(e.key==='Escape')roles.hidden=true}</script>""")
        label = "Zoho job 3: Current Job Title"
        job = {"id": 3}
        F["qa"] = {form_qa.answer_key("Zoho job 4: Current Job Title"): "None"}
        assert portals.prepare("zohorecruit", p, F, job) == [label]
        assert job["_missing_options"][label] == ["Fresher", "None"]
        assert p.locator("#picker").inner_text() == "-None-"
        F["qa"][form_qa.answer_key(label)] = "None"
        assert not portals.prepare("zohorecruit", p, F, job)
        assert p.locator("#picker").inner_text() == "None"
        assert p.locator("#dial").inner_text() == "(+91)"
        assert p.locator("input").input_value() == "9876543210"
        assert cb._collect(p) == []
    finally:
        p.close()


PARENT = "https://www.acme.com/careers/69.679/devops-engineer/"
DEST = "https://www.comeet.co/jobs/F2.009/69.679/apply"


def embedded(**overrides):
    args = {"company-uid": "F2.009", "position-uid": "69.679", "company-name": "Acme",
            "pageUrl": quote(PARENT, safe=""), "embedded": "true", "token": "private", **overrides}
    return f'<h1>DevOps Engineer</h1><iframe width=900 height=800 src="{DEST}?{urlencode(args)}"></iframe>'


def test_comeet_guarded_submission_and_redaction(browser, F, tmp_path, monkeypatch):
    import selected_apply
    reserved = []
    monkeypatch.setattr(selected_apply, "reserve_redirect", lambda job, dest, dry: reserved.append(dest))
    res, events = run(browser, F, tmp_path, PARENT, {PARENT: embedded(), DEST: FORM}, dry=False)
    assert res.get("submission_confirmed"), res
    assert events == ["submitted"]
    assert len(reserved) == 1 and "?" not in reserved[0] and "private" not in str(res)


def test_comeet_requires_exact_parent_tenant_and_position(browser):
    import form_embeds
    job = {"url": PARENT, "company": "Acme", "title": "DevOps Engineer"}
    p = browser.new_page()
    try:
        p.route("**/*", lambda r: r.fulfill(body=FORM if r.request.url.startswith(DEST) else embedded(), content_type="text/html"))
        p.goto(PARENT)
        assert form_embeds.destination(job, p, p.frames[1]) == (DEST, "")
        assert form_embeds.destination(dict(job, url=PARENT.rstrip("/")), p, p.frames[1]) == (DEST, "")
        assert not form_embeds.destination(dict(job, url=PARENT.replace("69.679", "69.678")), p, p.frames[1])[0]
        job.update(_embedded_form=form_embeds.frame_of(DEST), _verified_scope=DEST)
        for html in [embedded(**{"position-uid": "69.678"}), embedded(**{"company-uid": "A.111"}),
                     embedded(**{"company-name": "Other"}), embedded(pageUrl="https://other.test"),
                     embedded().replace("token=", "embedded=true&token="), embedded() * 2,
                     embedded().replace("DevOps Engineer", "Cloud Engineer")]:
            p.set_content(html)
            res = {"submission_attempted": False}
            assert cb._route_changed(job, res, p, p.frames[1])
            assert res["reason_code"] == "posting_mismatch"
    finally:
        p.close()
