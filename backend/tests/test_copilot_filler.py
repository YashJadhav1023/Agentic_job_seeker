"""Copilot page scripts on synthetic Greenhouse-, Lever-, Workday-, SmartRecruiters- and Naukri-like forms. No real sites."""
import base64
import json
from pathlib import Path

import pytest
from conftest import launch_chromium
from fastapi.testclient import TestClient

import api
import copilot
import core
import form_qa
import resume
from test_b81_funnel_copilot import _seed_job

PDF = b"%PDF-1.4\n" + b"synthetic resume " * 40 + b"\n%%EOF"
B64 = base64.b64encode(PDF).decode()
NAME = "Taylor_Resume.pdf"
FIELDS = {
    "full_name": "Taylor Q Example", "first_name": "Taylor", "last_name": "Example", "email": "taylor@example.com",
    "phone": "+919999900000", "city": "Pune", "state": "Maharashtra", "country": "India", "linkedin": "https://linkedin.com/in/t",
    "experience_years": "4", "notice_period_days": "30", "expected_ctc_inr": "1800000", "willing_to_relocate": "True",
    "degree": "B.Tech Computer Science", "degree_level": "Bachelor's", "university": "Example College",
    "earliest_start_date": "2031-02-15", "current_company": "Example Ltd", "cover_note": "Hello, I am Taylor.",
}
GH = "https://boards.greenhouse.io/acme/jobs/4001"
GUARD = """<script>window.sent=0; window.pressed=[];
document.addEventListener('submit', e => { window.sent++; e.preventDefault(); }, true);
document.addEventListener('click', e => { const b = e.composedPath()[0].closest?.('button,a,[role=button]');
  if (b) window.pressed.push(b.innerText.trim()); }, true);</script>"""


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    tab = browser.new_page()
    tab.pages = {}
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=tab.pages.get(r.request.url, "<html></html>")))
    yield tab
    tab.close()


def show(page, url, body, title="DevOps Engineer"):
    page.pages[url] = f"<!doctype html><title>{title}</title>{GUARD}<h1>{title}</h1><main>{body}</main>"
    page.goto(url)


def script(posting, fields=FIELDS, saved=(), **kw):
    return copilot._build_autofill_js(fields, list(saved), posting=posting, sites=copilot._site(posting, posting=True), **kw)


def settle(page, key=None):
    for _ in range(150):
        now = json.loads(page.evaluate(copilot.copilot_js.STATUS))
        if not (now[key] if key else now)["pending"]:
            return now
        page.wait_for_timeout(100)
    pytest.fail("the page script did not settle")


def profile_of(fields):
    """The profile whose facts are these plain values."""
    f = fields.get
    return {"applicant": {k: v for k, v in {
                "name": " ".join(filter(None, (f("first_name"), f("last_name")))), "email": f("email"), "phone": f("phone"), "linkedin": f("linkedin"), "cover_note": f("cover_note"),
                "location": {"city": f("city"), "state": f("state"), "country": f("country")}, "experience_years": f("experience_years"),
                "willing_to_relocate": f("willing_to_relocate"),
                "education": {"degree": f("degree"), "highest_level": f("degree_level"), "university": f("university")}}.items() if v},
            "compensation": {"notice_period_days": f("notice_period_days"), "expected_ctc_inr": f("expected_ctc_inr")},
            "experience": {"current_company": f("current_company")}, "screening": {"earliest_start_date": f("earliest_start_date")}}


def fill(page, posting, **kw):
    """Only the page script, as an app without the questions feature runs it."""
    first = json.loads(page.evaluate(script(posting, **kw)))
    return settle(page) if first["state"] == "form" else first


def autofill(page, posting, fields=FIELDS, saved=(), wait=0):
    """One tap on Autofill in the app: the page script, the listed questions to the server, and the script it returns."""
    with core.db() as db:
        known = db.execute("SELECT id FROM jobs WHERE url=?", (posting,)).fetchone()
    job_id = known["id"] if known else _seed_job("DevOps Engineer", "Acme", posting)[0]
    for a in saved:
        form_qa.remember(a["key"], a["answer"], "Acme", location="India", job_url=posting)
    app = App(page, job_id, profile_of(fields))
    status = app.tap(wait)
    return {**status, "filled": app.filled} if status["state"] == "form" else status


class App:
    """The phone app on one page: the page check at load, Autofill, the listed questions to the server, the script it returns,
    then the owner's own answers. The scripts run without a user gesture, as they do in the app's web view."""

    def __init__(self, page, job_id, profile=None, reply=None):
        self.page, self.job_id, self.profile, self.reply = page, job_id, profile, reply
        self.cdp = page.context.new_cdp_session(page)
        self.payload, self.sent, self.answers, self.status, self.filled = copilot.payload(job_id, profile), {}, {}, {}, 0
        self.probe = self.run(self.payload["probe_js"])

    def run(self, js):
        out = self.cdp.send("Runtime.evaluate", {"expression": js, "returnByValue": True, "userGesture": False})
        assert "exceptionDetails" not in out, out["exceptionDetails"]
        return json.loads(out["result"]["value"]) if isinstance(out["result"].get("value"), str) else out["result"].get("value")

    def script(self, js, wait=0):
        self.status = self.run(js)
        if self.status["state"] == "form":
            self.page.wait_for_timeout(wait)
            for _ in range(250):
                self.status = self.run(copilot.copilot_js.STATUS)
                if not self.status.get("pending"):
                    break
                self.page.wait_for_timeout(80)
            self.filled += self.status["filled"]
        return self.status

    def tap(self, wait=0):
        """One tap on Autofill: the script, one request for at most 25 questions not sent before, and the script it returns."""
        self.script(self.payload["js"], wait)
        ask = [{k: v for k, v in q.items() if k != "now"} for q in self.status.get("questions") or [] if q["id"] not in self.sent][:25]
        if ask:
            self.sent.update({q["id"]: q for q in ask})
            out = copilot.draft_answers(self.job_id, ask, self.profile)
            self.answers.update({a["id"]: a for a in out["answers"]})
            if out["js"]:
                self.payload["js"] = out["js"]
                self.script(out["js"], wait)
        return self.status

    def finish(self, wait=0, taps=3):
        """Taps until nothing new is listed, and the owner's reply to each question that is left."""
        given = set()
        for _ in range(taps):
            self.tap(wait)
            if self.status["state"] != "form":
                break
            for q in list(self.status.get("questions") or []):
                if self.reply and q["id"] not in given and (answer := self.reply(q)) is not None:
                    given.add(q["id"])
                    self.script(copilot.owner_answer(self.job_id, {k: v for k, v in q.items() if k != "now"}, answer)["js"])
            if not given and all(q["id"] in self.sent for q in self.status.get("questions") or []):
                break
        return self.status


def attach(page, posting, data=B64):
    js = copilot._build_resume_js(NAME, posting=posting, sites=copilot._site(posting, posting=True))
    first = json.loads(page.evaluate(f'({js})("{data}")'))
    return settle(page, "resume")["resume"] if first["pending"] else first


def untouched(page):
    assert page.evaluate("window.sent") == 0
    assert not [t for t in page.evaluate("window.pressed") if t.lower().startswith(("submit", "apply", "next", "save"))]


# React keeps its own copy of the value and puts it back unless an input event reports a real change.
CONTROLLED = """<script>
function controlled(el) { const P = HTMLInputElement.prototype, d = Object.getOwnPropertyDescriptor(P, 'value');
  let seen = '', state = '';
  Object.defineProperty(el, 'value', {configurable: true, get() { return d.get.call(this); }, set(v) { seen = String(v); d.set.call(this, v); }});
  el.addEventListener('input', () => { const v = d.get.call(el); if (v === seen) { d.set.call(el, state); return; } seen = v; state = v; });
  el.addEventListener('blur', () => { if (d.get.call(el) !== state) d.set.call(el, state); }); el.state = () => state; }
</script>"""

SELECT = """<script>
function reactSelect(id, opts) {
  const input = document.getElementById(id), control = input.closest('.select__control'), menuId = 'react-select-' + id + '-listbox';
  const close = () => { document.getElementById(menuId)?.remove(); input.setAttribute('aria-expanded', 'false'); };
  const open = () => { close(); const m = document.createElement('div'); m.id = menuId; m.setAttribute('role', 'listbox');
    input.setAttribute('aria-controls', menuId); input.setAttribute('aria-expanded', 'true');
    for (const t of opts.filter(o => o.toLowerCase().includes(input.value.toLowerCase()))) { const o = document.createElement('div');
      o.setAttribute('role', 'option'); o.textContent = t;
      o.onclick = () => { input.value = ''; control.querySelector('.select__placeholder,.select__single-value').outerHTML =
        '<div class="select__single-value"></div>'; control.querySelector('.select__single-value').textContent = t; close(); };
      m.append(o); }
    control.after(m); };
  control.addEventListener('mousedown', () => setTimeout(open, 20));
  input.addEventListener('input', () => setTimeout(open, 60));
  input.addEventListener('blur', () => setTimeout(close, 10));
}</script>"""


def combo(ident, label):
    return (f'<div class="field"><label for="{ident}">{label}<span>*</span></label><div><div class="select__control">'
            f'<div class="select__placeholder">Select...</div><input id="{ident}" role="combobox" aria-autocomplete="list" '
            f'aria-expanded="false" aria-required="true"></div></div></div>')


def test_greenhouse_form_fills_react_inputs_comboboxes_and_resume_but_never_submits(page):
    show(page, GH, CONTROLLED + SELECT + f"""<form>
      <label for=first_name>First Name*</label><input id=first_name aria-required=true>
      <label for=last_name>Last Name*</label><input id=last_name aria-required=true>
      <label for=email>Email*</label><input id=email aria-required=true>
      {combo('country', 'Country')}{combo('q1', 'Are you willing to relocate?')}{combo('q2', 'How did you hear about us?')}
      {combo('loc', 'Location (City)')}
      <div role=group aria-labelledby=rl><div id=rl>Resume/CV*</div><label for=resume>Attach</label>
        <input id=resume type=file accept=".pdf,.docx" style="display:none"><p>Accepted file types: pdf, docx</p></div>
      <div role=group aria-labelledby=cl><div id=cl>Cover Letter</div><label for=cover_letter>Attach</label>
        <input id=cover_letter type=file style="display:none"></div>
      <label><input type=checkbox id=agree required> I agree to the privacy policy</label>
      <button>Submit Application</button></form>
      <script>for (const i of ['first_name','last_name','email']) controlled(document.getElementById(i));
      reactSelect('country', ['Indonesia','India','British Indian Ocean Territory']); reactSelect('q1', ['Yes','No']);
      reactSelect('q2', ['LinkedIn','Friend']); reactSelect('loc', ['Pune, Maharashtra, India','Pune, Texas, United States']);</script>""")
    result = autofill(page, GH)
    assert page.evaluate("['first_name','last_name','email'].map(i => document.getElementById(i).state())") == ["Taylor", "Example", "taylor@example.com"]
    assert page.locator(".select__single-value").all_inner_texts() == ["India", "Yes", "Pune, Maharashtra, India"]
    assert result["filled"] == 6 and result["missing"] == 1
    question = next(q for q in result["questions"] if q["label"] == "How did you hear about us?")
    assert question["options"] == ["LinkedIn", "Friend"] and question["required"] and question["kind"] == "select"
    assert [(m["label"], m["reason"]) for m in result["manual"]] == [("I agree to the privacy policy", "consent")]
    assert not page.is_checked("#agree") and result["resume"]["status"] == "needed"

    assert attach(page, GH)["status"] == "attached"
    assert page.evaluate("[...resume.files].map(f => [f.name, f.type, f.size])") == [[NAME, "application/pdf", len(PDF)]]
    assert page.evaluate("cover_letter.files.length") == 0
    assert attach(page, GH)["status"] == "already_attached"

    # The grounded answer comes back by field id and is the only new change.
    again = fill(page, GH, drafts={question["id"]: "LinkedIn"})
    assert again["filled"] == again["drafted"] == 1 and again["missing"] == 0
    assert page.locator(".select__single-value").all_inner_texts()[2] == "LinkedIn"
    untouched(page)


def test_lever_radio_groups_ranges_and_owner_answers(page):
    url = "https://jobs.lever.co/acme/11111111-aaaa-bbbb-cccc-000000000001"

    def card(label, field):
        return (f'<li class="application-question"><div class="application-label">{label}<span class=required>\u2731</span></div>'
                f'<div class="application-field">{field}</div></li>')

    def radios(name, *opts):
        return "<ul>" + "".join(f'<li><label><input type=radio name="cards[{name}]" value="{o}"> {o}</label></li>' for o in opts) + "</ul>"

    show(page, url + "/apply", "<form><ul>"
         + card("Full name", "<input name=name required>") + card("Current company", "<input name=org>")
         + card("Are you willing to relocate?", radios("a", "Yes", "No"))
         + card("Total years of experience", radios("b", "0-2 years", "3-5 years", "6+ years"))
         + card("Notice period", "<select><option value=''>Select...</option><option>15 days or less</option><option>1 Month</option><option>2 Months</option></select>")
         + card("How many years of experience do you have with Kubernetes?", "<input name=k8s required>")
         + card("Do you agree to a background check?", radios("c", "Yes", "No"))
         + "</ul><label><input type=checkbox name=mail> Email me about future roles</label><input type=file name=resume><button>Submit application</button></form>")
    page.evaluate("() => {" + copilot.copilot_js.WATCH + "}")  # the page check of the app at load
    page.locator("[name=org]").press_sequentially("Typed by me")
    result = autofill(page, url)
    assert page.evaluate("[...document.querySelectorAll('input:checked')].map(i => i.value)") == ["Yes", "3-5 years"]
    assert page.input_value("select") == "1 Month" and page.input_value("[name=org]") == "Typed by me"
    assert page.input_value("[name=k8s]") == "", "total experience must not answer a question about one skill"
    assert [q["label"] for q in result["questions"]] == ["How many years of experience do you have with Kubernetes?"]
    assert {m["label"] for m in result["manual"]} == {"Do you agree to a background check?", "Email me about future roles"}
    untouched(page)


def test_workday_listbox_buttons_phone_code_dates_and_drop_zone(page):
    url = "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/DevOps-Engineer_R100"

    def box(ident, label):
        return (f'<div><label for={ident}>{label}*</label><button type=button id={ident} aria-haspopup=listbox '
                'aria-expanded=false>Select One</button></div>')

    show(page, url + "/apply/applyManually", "<form><label>First Name*<input required></label>" + box("country", "Country") + box("degree", "Degree") + box("device", "Phone Device Type") + """
      <button aria-haspopup=listbox id=trap>Select One</button>
      <div><label for=code>Country Phone Code*</label><select id=code><option value="">Select One</option><option>Indonesia (+62)</option><option>India (+91)</option></select></div>
      <div><label for=phone>Phone Number*</label><input id=phone required></div>
      <label for=start>Available start date*</label><input id=start required placeholder="MM/DD/YYYY">
      <label for=iso>Date of joining</label><input id=iso type=date>
      <div data-automation-id=resumeSection><h3>Resume/CV*</h3><div>Drop file here<input type=file style="display:none" data-automation-id=file-upload-input-ref></div><p id=files></p></div>
      <button type=button>Next</button></form><script>
      const LIST = {country: [...Array(60).keys()].map(i => 'Land ' + i).concat('India'), degree: ['High School','Bachelors','Masters'], device: ['Landline','Mobile']};
      for (const [id, all] of Object.entries(LIST)) { const b = document.getElementById(id); b.onclick = () => {
        const old = document.querySelector('ul'); if (old) { old.remove(); b.setAttribute('aria-expanded','false'); return; }
        const ul = document.createElement('ul'); ul.setAttribute('role','listbox'); ul.style = 'height:200px;overflow-y:auto;margin:0;position:relative';
        b.setAttribute('aria-expanded','true');
        const draw = () => { const first = Math.floor(ul.scrollTop / 20); ul.innerHTML = '<div style="height:' + all.length * 20 + 'px"></div>';
          all.slice(first, first + 12).forEach((t, i) => { const li = document.createElement('li'); li.setAttribute('role','option'); li.textContent = t;
            li.style = 'position:absolute;height:20px;top:' + (first + i) * 20 + 'px'; li.onclick = () => { b.textContent = t; ul.remove(); b.setAttribute('aria-expanded','false'); }; ul.append(li); }); };
        ul.onscroll = draw; document.body.append(ul); draw(); }; }
      document.querySelector('[type=file]').onchange = e => { const f = e.target.files[0]; e.target.value = ''; files.textContent = 'Uploading...';
        setTimeout(() => files.textContent = f.name, 700); };</script>""")
    result = autofill(page, url)
    assert page.inner_text("#country") == "India" and page.inner_text("#degree") == "Bachelors"
    assert page.input_value("#code") == "India (+91)" and page.input_value("#phone") == "9999900000"
    assert page.input_value("#start") == "02/15/2031" and page.input_value("#iso") == "2031-02-15"
    # changed on purpose: +91 99999 00000 can only be a mobile number, so the type is known; any other first digit is still asked
    assert page.inner_text("#device") == "Mobile" and "Phone Device Type" not in result["missingLabels"]
    assert page.locator("ul").count() == 0 and page.evaluate("window.sent") == 0
    assert attach(page, url)["status"] == "uploaded", "the drop zone empties its input and shows the file name"
    assert page.inner_text("#files") == NAME
    untouched(page)


def test_upload_error_of_the_page_is_reported(page):
    show(page, GH, """<form><input name=first_name><div class=field><b>Resume</b><input type=file id=r></div><div role=alert id=msg></div></form>
      <script>r.onchange = () => setTimeout(() => msg.textContent = 'The file could not be uploaded. Try again.', 500)</script>""")
    result = attach(page, GH)
    assert result["status"] == "failed" and result["reason"] == "page_error" and "Try again" in result["message"]


@pytest.mark.parametrize("body, status", [
    ("<div><label>Cover letter<input type=file></label></div>", "no_field"),
    ("<div><label>Profile photo<input type=file accept='image/*'></label></div>", "no_field"),
    ("<div><label>Upload file<input type=file></label></div>", "unclear"),
    ("<div><label>Resume 1<input type=file></label></div><div><label>Resume 2<input type=file></label></div>", "unclear"),
    ("<div><label>Resume or cover letter<input type=file></label></div>", "unclear"),
    ("<div><label>Resume<input type=file accept='.docx'></label></div>", "failed"),
    ("<p>Autofill from resume <input type=file></p><div><label>Resume<input type=file id=want></label></div>", "attached"),
    ("<section>Aadhaar card <input type=file></section><section>Attach CV <input type=file id=want></section>", "attached"),
])
def test_resume_goes_only_to_a_clear_resume_field(page, body, status):
    show(page, GH, "<form><label>First name<input></label>" + body + "</form>")
    assert attach(page, GH)["status"] == status
    files = page.evaluate("[...document.querySelectorAll('input[type=file]')].filter(i => i.files.length).map(i => i.id)")
    assert files == (["want"] if status == "attached" else [])


def test_resume_rejects_wrong_job_and_bad_bytes(page):
    form = "<form><label>First name<input></label><label>Resume<input type=file></label></form>"
    show(page, "https://boards.greenhouse.io/other/jobs/4001", form)
    assert attach(page, GH) == {"status": "blocked", "reason": "other_job", "pending": False}
    show(page, GH, form)
    assert attach(page, GH, data=base64.b64encode(b"<html>").decode())["reason"] == "bad_file"
    assert page.evaluate("document.querySelector('[type=file]').files.length") == 0


def test_smartrecruiters_shadow_dom_iframe_and_late_fields(page):
    url = "https://jobs.smartrecruiters.com/acme/744000001-devops-engineer"
    form = "https://jobs.smartrecruiters.com/oneclick-ui/company/acme/publication/6f1c0f7e-aaaa-bbbb-cccc-000000000001"
    page.pages["https://jobs.smartrecruiters.com/frame"] = "<body><label>LinkedIn profile<input id=li></label></body>"
    show(page, form, """<x-field label="First name"></x-field><x-field label="Email"></x-field><x-drop></x-drop>
      <iframe src="/frame" style="height:120px"></iframe><div id=late></div><button>Next</button><script>
      customElements.define('x-field', class extends HTMLElement { connectedCallback() {
        this.attachShadow({mode:'open'}).innerHTML = '<div><input aria-required=true></div>'; }});
      customElements.define('x-drop', class extends HTMLElement { connectedCallback() {
        this.attachShadow({mode:'open'}).innerHTML = '<div><h3>Resume</h3><input type=file hidden></div>'; }});
      window.more = () => { late.innerHTML = '<label>City<input id=city></label><label>Phone<input id=ph></label>'; ph.focus(); };
      </script>""")
    first = json.loads(page.evaluate(script(url)))
    assert first["state"] == "form" and first["upload"] and first["filled"] == 3
    page.evaluate("more()")
    page.keyboard.type("555")
    page.wait_for_function("document.getElementById('city').value === 'Pune'")
    page.wait_for_timeout(500)
    assert page.input_value("#ph") == "555", "a value the owner typed must stay"
    assert page.evaluate("[...document.querySelectorAll('x-field')].map(x => x.shadowRoot.querySelector('input').value)") == ["Taylor", "taylor@example.com"]
    assert page.frames[1].input_value("#li") == FIELDS["linkedin"]
    assert attach(page, url)["status"] == "attached"
    untouched(page)


def test_naukri_question_drawer(page):
    url = "https://www.naukri.com/job-listings-devops-engineer-acme-pune-3-to-5-years-010126000001"

    def drawer(question, field):
        return (f'<button>Apply</button><div class="chatbot_Drawer"><ul><li class=botItem><div class="botMsg">Kindly answer the questions</div></li>'
                f'<li class=botItem><div class=botMsg>{question}</div></li></ul>{field}<div class=sendMsg tabindex=0>Save</div></div>')

    show(page, url, drawer("What is your notice period?", '<div class=textArea contenteditable=true data-placeholder="Type message here..."></div>'))
    assert autofill(page, url)["filled"] == 1 and page.inner_text(".textArea") == "30 days"
    show(page, url, drawer("Are you willing to relocate?", '<div><input type=radio id=Yes name=x value=Yes><label for=Yes>Yes</label>'
                           '<input type=radio id=No name=x value=No><label for=No>No</label></div>'))
    assert autofill(page, url)["filled"] == 1 and page.is_checked("#Yes")
    show(page, url.replace("000001", "000002"), drawer("Notice period?", "<input class=textArea>"))
    assert autofill(page, url)["state"] == "other_job" and page.input_value(".textArea") == ""


@pytest.mark.parametrize("fixture, posting, step, saved, check", [
    ("fx_city_combobox.html", "https://jobs.lever.co/acme/11111111-aaaa-bbbb-cccc-000000000001", "/apply", [],
     "document.getElementById('city').value === 'Pune, Maharashtra, India'"),
    ("fx_workable_iti_phone.html", "https://apply.workable.com/acme/j/AB12CD34", "/apply", [],
     "document.getElementById('input_phone').value === '9999900000'"),
    ("fx_ashby_yesno_css_asterisk.html", "https://jobs.ashbyhq.com/acme/11111111-aaaa-bbbb-cccc-000000000001", "/application",
     [{"key": "are you legally authorized to work full time in the country where this job is based", "answer": "Yes"}],
     "document.querySelector('[aria-pressed=true]').innerText === 'Yes'"),
])
def test_recorded_ats_widgets(page, fixture, posting, step, saved, check):
    page.pages[posting + step] = (Path(__file__).parent / "fixtures" / fixture).read_text(encoding="utf-8-sig")
    page.goto(posting + step)
    result = autofill(page, posting, saved=saved)
    assert result["state"] == "form" and result["filled"] >= 1 and page.evaluate(check)
    if "ashby" in fixture:  # the asterisk exists only in the style sheet
        assert "Why this company" in result["missingLabels"] and "Nickname" not in result["missingLabels"]


def test_app_can_list_show_and_answer_one_open_field(page, monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Taylor Example"}})
    jid, _ = _seed_job("DevOps Engineer", "Acme", GH, score=80)
    show(page, GH, """<form><label>First name<input id=a></label><label>Email<input value="taylor@example.com"></label><label for=s>Shirt size*</label><select id=s required><option value="">Select</option>
      <option>Small</option><option>Large</option></select><label>I agree<input type=checkbox id=t></label></form>""")
    asked = fill(page, GH)["questions"]
    assert [(q["label"], q["options"]) for q in asked] == [("Shirt size", ["Small", "Large"])]
    assert page.evaluate("id => window.__nrCopilot.show(id)", asked[0]["id"]) and not page.evaluate("window.__nrCopilot.show('qnone')")
    assert asked[0]["id"] in page.evaluate("window.__nrCopilot.peek().left")
    with pytest.raises(ValueError):
        copilot.owner_answer(jid, asked[0], "Huge")
    page.evaluate(copilot.owner_answer(jid, asked[0], "Large")["js"])
    assert page.input_value("#s") == "Large"
    consent = {"id": "q12345", "label": "I agree to the terms", "options": []}
    assert copilot.owner_answer(jid, consent, "Yes", save=True)["saved"] is False


def test_field_the_owner_cleared_is_not_filled_again(page):
    show(page, GH, "<form><label>First name<input id=a></label><label>Last name<input id=b></label></form>")
    page.evaluate(script(GH))
    assert page.input_value("#a") == "Taylor"
    page.focus("#a")
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.evaluate("document.querySelector('form').insertAdjacentHTML('beforeend', '<label>Email<input id=c></label>')")
    page.wait_for_function("document.getElementById('c').value")
    assert page.input_value("#a") == ""


def test_private_consent_and_ambiguous_fields_stay_with_the_owner(page):
    show(page, GH, """<form><label>First name<input></label>
      <label>Date of birth*<input id=dob required></label><label>Father's name*<input id=f required></label>
      <label>Manager email<input id=m></label><label>Preferred location<input id=p></label><label>Expected salary (USD)<input id=s></label>
      <label>Expected CTC (in LPA)<input id=l></label><label>Please state your reason for leaving<input id=r name=reason></label>
      <fieldset><legend>Emergency contact</legend><label>Phone<input id=e></label></fieldset>
      <label>Country<select id=c><option>Select</option><option>India</option><option>India</option></select></label>
      <label><input type=checkbox id=t> I certify that this is accurate</label><label><input type=checkbox id=w> I am willing to relocate</label></form>""")
    result = autofill(page, GH)
    for ident in "fmpsre":
        assert page.input_value("#" + ident) == "", ident
    assert page.input_value("#dob") == "" and page.input_value("#l") == "18" and page.input_value("#c") == "Select"
    assert page.is_checked("#w") and not page.is_checked("#t")
    assert {m["reason"] for m in result["manual"]} == {"private", "consent"}
    assert not [q for q in result["questions"] if "birth" in q["label"].lower()]


@pytest.mark.parametrize("answer, options, fact, expected", [
    ("India", ["IN", "Indiana"], "country", "IN"),  # the code of the country is its declared short form
    ("India", ["Bharat", "India (+91)"], "country", "India (+91)"),
    ("United States", ["USA", "UK"], "country", "USA"), ("yes", ["Yes, I am", "No"], "", "Yes, I am"),
    ("Yes", ["Yes, now", "Yes, later", "No"], "", None), ("5", ["3-5 years", "5-7 years"], "experience_years", "3-5 years"),  # both are true, the lower one never overstates
    ("5", ["Less than 5 years", "5+ years"], "experience_years", "5+ years"), ("0", ["Fresher", "1-2 years"], "experience_years", "Fresher"),
    ("30", ["Immediate", "2 weeks", "30 days", "More than 30 days"], "notice_period_days", "30 days"),
    ("B.E.", ["Bachelor's or Master's", "Bachelor's degree"], "degree", "Bachelor's degree"),
    ("Master's", ["Postgraduate", "Undergraduate"], "degree", "Postgraduate"),
])
def test_option_matching(page, answer, options, fact, expected):
    label = {"country": "Country", "experience_years": "Total experience", "notice_period_days": "Notice period", "degree": "Degree", "": "Custom item"}[fact]
    show(page, GH, "<form><label>First name<input></label><label for=s>" + label + "</label><select id=s><option value=''>Select</option>"
         + "".join(f"<option value='v{i}'>{o}</option>" for i, o in enumerate(options)) + "</select></form>")
    fields = {"country": "India", **({fact: answer} if fact else {})}
    autofill(page, GH, fields=fields, saved=[] if fact else [{"key": "custom item", "answer": answer}])
    assert page.evaluate("s.selectedOptions[0].text") == (expected or "Select")


SITES_JOB = {"title": "DevOps Engineer", "company": "Acme", "url": "https://www.linkedin.com/jobs/view/123456789",
             "apply_url": "https://careers.acme.example/jobs/devops?gh_jid=4001"}


@pytest.mark.parametrize("url, title, state", [
    (GH, "x", "form"), (GH.replace("boards.", "job-boards."), "x", "form"),
    ("https://boards.greenhouse.io/embed/job_app?for=acme&token=4001", "x", "form"),
    ("https://boards.greenhouse.io/embed/job_app?for=acme&token=4001&for=evil", "DevOps Engineer", "other_job"),
    (GH.replace("4001", "4002"), "DevOps Engineer", "other_job"), (GH.replace("acme", "evil"), "DevOps Engineer", "other_job"),
    ("https://boards.greenhouse.io.evil.example/acme/jobs/4001", "DevOps Engineer", "foreign"),
    ("https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/X_R1/apply", "DevOps Engineer", "form"),
    ("https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/X_R1/apply", "Sales Lead", "foreign"),
    ("https://evil.wd5.myworkdayjobs.com/Careers/job/Pune/X_R1/apply", "DevOps Engineer", "foreign"),
    ("https://www.linkedin.com/jobs/view/123456789", "DevOps Engineer", "foreign"),
])
def test_only_this_jobs_known_applicant_system_is_accepted(page, monkeypatch, url, title, state):
    import ats_directory
    monkeypatch.setattr(ats_directory, "lookup", lambda c, slugs=None: [
        ("greenhouse", "https://boards.greenhouse.io/acme"), ("workday", "https://acme.wd5.myworkdayjobs.com/Careers"),
        ("phenom", "https://careers.elsewhere.example")])
    posting = SITES_JOB["apply_url"]
    sites = copilot._job_sites(SITES_JOB, posting)
    show(page, url, "<form><label>First name<input id=a></label></form>", title)
    js = copilot._build_autofill_js(FIELDS, [], posting=posting, sites=sites, title=SITES_JOB["title"])
    assert json.loads(page.evaluate(js))["state"] == state
    assert page.input_value("#a") == ("Taylor" if state == "form" else "")


def test_embedded_form_of_the_same_job_gives_its_own_address(page, monkeypatch):
    import ats_directory
    monkeypatch.setattr(ats_directory, "lookup", lambda c, slugs=None: [("greenhouse", "https://boards.greenhouse.io/acme")])
    posting = SITES_JOB["apply_url"]
    probe = "JSON.stringify(" + copilot._surface_js(posting, copilot._job_sites(SITES_JOB, posting), "DevOps Engineer") + ")"
    frame = "https://boards.greenhouse.io/embed/job_app?for=%s&token=4001"
    show(page, posting, f'<a>Apply now</a><iframe style="height:400px" src="{frame % "acme"}"></iframe>')
    assert json.loads(page.evaluate(probe)) == {"state": "embedded", "next": frame % "acme"}
    show(page, posting, f'<iframe style="height:400px" src="{frame % "evil"}"></iframe>')
    assert json.loads(page.evaluate(probe)) == {"state": "embedded"}


def test_payload_resume_and_draft_answers_api(page, tmp_path, monkeypatch):
    token = {"Authorization": "Bearer " + "t" * 40}
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    path = tmp_path / "data" / "resume.pdf"
    prof = {"applicant": {"name": "Taylor Example", "email": "taylor@example.com", "resume_path": str(path), "willing_to_relocate": True,
                          "location": {"city": "Pune", "country": "India"}}, "screening": {"skill_years": {"kubernetes": 3}}}
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    jid, _ = _seed_job("DevOps Engineer", "Acme", GH, score=80)
    client = TestClient(api.create_app())
    assert client.get("/api/v1/resume/file").status_code == 401
    data = client.get("/api/v1/copilot/payload", params={"job_id": jid}, headers=token).json()
    assert data["resume"]["available"] is False and data["resume"]["reason"] and data["resume_js"] == ""
    path.write_bytes(PDF)
    data = client.get("/api/v1/copilot/payload", params={"job_id": jid}, headers=token).json()
    assert data["resume"] == {"available": True, "url": "/api/v1/resume/file", "max_bytes": 5 * 1024 * 1024,
                              "name": resume.attachment_name(prof), "type": "application/pdf", "bytes": len(PDF)}
    assert "resume.pdf" not in json.dumps(data).lower().replace(resume.attachment_name(prof).lower(), "")
    assert "https://boards.greenhouse.io" in data["allowed_origins"]
    file = client.get(data["resume"]["url"], headers=token)
    assert file.content == PDF and file.headers["cache-control"] == "no-store"

    show(page, GH, """<form><label>First name<input id=a></label><label>Email<input></label><label>How many years of experience do you have with Kubernetes?*<input id=k required></label>
      <label>What is your shoe size?*<input id=z required></label></form>""")
    page.evaluate(data["js"])
    asked = settle(page)["questions"]
    assert [q["label"] for q in asked] == ["How many years of experience do you have with Kubernetes?", "What is your shoe size?"]
    reply = client.post("/api/v1/copilot/draft-answers", headers=token, json={"job_id": jid, "questions": asked})
    assert reply.status_code == 200
    assert [a["status"] for a in reply.json()["answers"]] == ["answered", "needs_user"]
    page.evaluate(reply.json()["js"])
    assert settle(page)["drafted"] == 1 and page.input_value("#k").startswith("3") and page.input_value("#z") == ""
    path.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
    assert "5 MB" in copilot._resume_meta(prof)["reason"]
    assert client.post("/api/v1/copilot/draft-answers", headers=token, json={
        "job_id": jid, "questions": [{"id": "x", "label": "Pick", "options": ["a"] * 401}]}).status_code == 422


def test_fact_checkbox_is_a_yes_no_question_and_consent_never_is(monkeypatch):
    import master_profile_qa
    seen = []

    def answers(questions, **kw):
        seen.extend(questions)
        return [{"id": q["id"], "status": "needs_user", "answer": ""} for q in questions]

    monkeypatch.setattr(master_profile_qa, "answer_questions", answers)
    jid, _ = _seed_job("DevOps Engineer", "Acme", GH, score=80)
    out = copilot.draft_answers(jid, [
        {"id": "q11111", "label": "I currently live in Pune", "kind": "checkbox"},
        {"id": "q22222", "label": "I agree to the terms", "kind": "checkbox"},
    ], profile={"applicant": {}})
    assert (seen[0]["kind"], seen[0]["options"]) == ("radio", ["Yes", "No"])
    assert (seen[1]["kind"], seen[1]["options"]) == ("checkbox", [])
    assert out["js"] == ""
