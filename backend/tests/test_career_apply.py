"""Career-page form filling: decision rules (pure) and the browser flow against local fixture sites.

Browser tests run only when a Chromium is available (JOBHUB_CHROME, backend/.browsers, or Playwright's own install)."""
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb

ROOT = Path(__file__).resolve().parent.parent

PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "experience_years": "2",
                  "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True,
                  "willing_to_relocate": "Yes", "headline": "DevOps Engineer", "linkedin": "https://linkedin.com/in/asha",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": "2024"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 600000, "current_ctc_inr": 0, "notice_period_days": 30},
    "search": {"skills": ["Kubernetes", "AWS"]},
}


@pytest.fixture(autouse=True)
def isolated_form_environment(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 700)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


def field(label, kind="text", **k):
    d = {"kind": kind, "type": k.pop("type", "text"), "label": label, "name": "", "id": "", "autocomplete": "", "required": True,
         "value": "", "checked": False, "options": [], "maxlength": 0, "role": "", "i": "e1"}
    d.update(k)
    return d


YESNO = [{"i": "o1", "text": "Yes"}, {"i": "o2", "text": "No"}]
SEL_YESNO = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Yes", "value": "y"}, {"text": "No", "value": "n"}]


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Worked at Beta Corp on Kubernetes")


# ---------------------------------------------------------------- pure decision rules
@pytest.mark.parametrize("label,expected", [
    ("First name *", ("fill", "Asha")), ("Last Name", ("fill", "Rao")), ("Email address", ("fill", "asha@example.com")),
    ("Full name", ("fill", "Asha Rao")), ("LinkedIn profile", ("fill", "https://linkedin.com/in/asha")),
    ("Current company", ("fill", "Beta Corp")), ("Expected CTC (LPA)", ("fill", "6")),
    ("Expected CTC (INR per annum)", ("fill", "600000")), ("Expected monthly salary (INR)", ("fill", "50000")),
    ("Notice period (days)", ("fill", "30")), ("Total experience in years", ("fill", "2")),
    ("Current CTC in LPA", ("fill", "0")), ("Graduation year", ("fill", "2024")),
])
def test_text_fields_from_profile(F, label, expected):
    act, val, _ = ca.decide(field(label), F, {})
    assert (act, val) == expected


def test_money_without_a_unit_is_not_guessed(F):
    assert ca.decide(field("Expected CTC"), F, {})[0] == "unresolved"
    assert ca.decide(field("Expected CTC", required=False), F, {})[0] == "skip"


def test_skill_specific_experience_is_not_answered_with_total_years(F):
    assert ca.decide(field("Years of experience with Terraform"), F, {})[0] == "unresolved"
    # changed on purpose (contract 4.6): a number of years no line of the profile proves is never taken from a model
    assert ca.decide(field("Years of experience with Terraform"), F, {}, ask=lambda q, o, k: "1")[0] == "unresolved"


def test_identity_facts_never_go_to_the_model(F):
    p = {"applicant": {"name": "Asha Rao"}}
    F2 = ca.facts(p)
    called = []
    act, _, _ = ca.decide(field("Phone number", type="tel"), F2, {}, ask=lambda *a: called.append(a) or "123")
    assert act == "unresolved" and not called


def test_yes_no_questions(F):
    assert ca.decide(field("Are you legally authorized to work in India?", "radio", options=YESNO), F, {}) == ("choose", 0, "yes/no")
    # changed on purpose (contract 10.3): answered for a job whose country is known, asked otherwise
    assert ca.decide(field("Do you require visa sponsorship?", "select", options=SEL_YESNO), F, {"location": "Pune, India"}) == ("select", 2, "yes/no")
    assert ca.decide(field("Do you require visa sponsorship?", "select", options=SEL_YESNO), F, {})[0] == "unresolved"
    assert ca.decide(field("Are you willing to relocate?", "radio", options=YESNO), F, {})[:2] == ("choose", 0)
    assert ca.decide(field("Are you 18 years or older?", "radio", options=YESNO), F, {})[:2] == ("choose", 0)
    # Current employment is an explicit fact; a missing company in a resume is not proof of never working there.
    assert ca.decide(field("Have you previously worked for us?", "radio", options=YESNO), F, {"company": "Beta Corp"})[:2] == ("choose", 0)
    assert ca.decide(field("Have you previously worked for us?", "radio", options=YESNO), F, {"company": "Acme"})[0] == "unresolved"


def test_demographic_questions_decline_or_stay_unresolved(F):
    sel = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Male", "value": "m"}, {"text": "Female", "value": "f"},
           {"text": "I prefer not to say", "value": "x"}]
    assert ca.decide(field("Gender", "select", options=sel), F, {}) == ("select", 3, "declined to self-identify")
    no_decline = sel[:3]
    assert ca.decide(field("Gender", "select", options=no_decline), F, {})[0] == "unresolved"
    assert ca.decide(field("Gender", "select", options=no_decline, required=False), F, {})[0] == "skip"
    assert ca.decide(field("Date of birth"), F, {})[0] == "unresolved"


def test_checkboxes(F):
    assert ca.decide(field("I agree to the privacy policy", "checkbox"), F, {})[0] == "check"
    assert ca.decide(field("Send me job alerts and our newsletter", "checkbox", required=False), F, {})[0] == "skip"
    assert ca.decide(field("Do you own a car?", "checkbox"), F, {})[0] == "unresolved"


def test_select_options_matched(F):
    notice = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Immediate", "value": "0"},
              {"text": "15 days", "value": "15"}, {"text": "30 days", "value": "30"}, {"text": "60 days", "value": "60"}]
    assert ca.decide(field("Notice period", "select", options=notice), F, {}) == ("select", 3, "notice")
    exp = [{"text": "Select", "value": "", "placeholder": True}, {"text": "0-1 years", "value": "a"}, {"text": "1-3 years", "value": "b"},
           {"text": "3-5 years", "value": "c"}, {"text": "5+ years", "value": "d"}]
    assert ca.decide(field("Total experience", "select", options=exp), F, {}) == ("select", 2, "years")
    hear = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Friend", "value": "f"}, {"text": "LinkedIn", "value": "l"}]
    assert ca.decide(field("How did you hear about us?", "select", options=hear), F, {"source": "linkedin"}) == ("select", 2, "source")


def test_prefilled_fields_are_compared_with_what_is_known(F):
    # changed on purpose (contract 4.4): the same value is kept, another one is corrected, an unknown one is asked
    assert ca.decide(field("Email", value="Asha@example.com"), F, {})[0] == "skip"
    assert ca.decide(field("Email", value="x@y.com"), F, {})[:2] == ("fill", "asha@example.com")
    assert ca.decide(field("Authorized?", "radio", options=YESNO, checked=True), F, {})[0] == "unresolved"


def test_llm_answer_must_be_one_of_the_options(F):
    opts = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Alpha", "value": "a"}, {"text": "Beta", "value": "b"}]
    assert ca.decide(field("Preferred team", "select", options=opts), F, {}, ask=lambda q, o, k: "Beta") == ("select", 2, "llm")
    assert ca.decide(field("Preferred team", "select", options=opts), F, {}, ask=lambda q, o, k: "Gamma")[0] == "unresolved"
    assert ca.decide(field("Preferred team", "select", options=opts), F, {}, ask=lambda q, o, k: None)[0] == "unresolved"


def test_cover_letter_defaults_to_a_profile_note(F):
    act, val, _ = ca.decide(field("Cover letter", "textarea"), F, {})
    assert act == "fill" and "Asha Rao" in val and "2 years" in val
    # changed on purpose (contract 4.6): the note says nothing about this employer, so it does not answer "why us?"
    assert ca.decide(field("Why do you want to join us?", "textarea"), F, {})[0] == "unresolved"


def test_title_matches():
    assert ca.title_matches("DevOps Engineer", "Apply: DevOps Engineer - Pune")
    assert not ca.title_matches("Site Reliability Engineer", "Marketing Manager opening")


def test_phone_respects_maxlength(F):
    act, val, _ = ca.decide(field("Phone", type="tel", maxlength=10), F, {})
    assert (act, val) == ("fill", "9876543210")


# ---------------------------------------------------------------- browser flow against local fixture sites


APPLY_FORM = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault(); {on_submit}">
 <label for=fn>First name *</label><input id=fn name=first_name required>
 <label for=ln>Last name *</label><input id=ln name=last_name required>
 <label for=em>Email *</label><input id=em type=email name=email required>
 <label for=ph>Phone *</label><input id=ph type=tel name=phone required>
 <label for=cv>Resume/CV *</label><input id=cv type=file name=resume required>
 <label for=ex>Total experience (years) *</label><select id=ex name=exp required><option value="">Select</option><option>0-1 years</option><option>1-3 years</option><option>3-5 years</option></select>
 <fieldset><legend>Are you legally authorized to work in India? *</legend>
   <label><input type=radio name=auth value=yes required> Yes</label><label><input type=radio name=auth value=no> No</label></fieldset>
 <label for=g>Gender</label><select id=g name=gender><option value="">Select</option><option>Male</option><option>Female</option><option>Prefer not to say</option></select>
 <label><input type=checkbox id=pp name=privacy required> I agree to the privacy policy</label>
 <label><input type=checkbox id=nl name=news> Send me the newsletter</label>
 <input name=website_url style="position:absolute;left:-9999px" tabindex=-1 autocomplete=off>
 <input type=text name=trap style="display:none">
 {extra}
 <button type=submit>Submit application</button>
</form><div id=out></div></body>"""
THANKS = "fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'"


def pages(**over):
    p = {
        "/ok.html": APPLY_FORM.format(on_submit=THANKS, extra=""),
        "/silent.html": APPLY_FORM.format(on_submit="document.getElementById('out').textContent=''", extra=""),
        "/job.html": "<title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>Join our Pune team.</p><a href='/ok.html'>Apply Now</a>",
        "/embed.html": "<title>DevOps Engineer</title><h1>DevOps Engineer</h1><iframe src='/ok.html' width=900 height=1200></iframe>",
        "/list.html": "<title>Jobs</title><h1>Open roles: DevOps Engineer</h1><a href='/ok.html'>Apply</a> <a href='/silent.html'>Apply</a>",
        "/closed.html": "<title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>This position has been filled.</p>",
        "/captcha.html": APPLY_FORM.format(on_submit=THANKS, extra="<div class='g-recaptcha' style='width:300px;height:80px'>captcha</div>"),
        "/login.html": "<title>DevOps Engineer</title><h1>DevOps Engineer</h1><p>Sign in to apply</p><input type=password><button>Sign in</button>",
        "/extra.html": APPLY_FORM.format(on_submit=THANKS, extra="<label for=q>Describe your biggest outage *</label><textarea id=q name=q required></textarea>"),
        "/multi.html": """<title>DevOps Engineer</title><h1>DevOps Engineer</h1>
<div id=s1><input name=first_name placeholder="First name" required><input name=last_name placeholder="Last name" required>
<input type=email name=email placeholder="Email" required><button type=button onclick="s1.hidden=true;s2.hidden=false">Next</button></div>
<div id=s2 hidden><input type=tel name=phone placeholder="Phone" required><input type=file name=cv aria-label="Resume">
<button type=button onclick="fetch('/applications',{method:'POST'});document.body.innerHTML='<p>Thanks for applying!</p>'">Submit</button></div>""",
    }
    p.update(over)
    return p


class Employer(http.server.SimpleHTTPRequestHandler):
    """Serves the pages and takes what a form sends. A page that thanks him while nothing left it is no proof of an application."""
    log_message = lambda *a, **k: None  # noqa: E731

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.send_response(200)
        self.end_headers()


@pytest.fixture
def site(tmp_path, monkeypatch):
    import career_apply_browser as _cab
    _orig_refusal = _cab._navigation_url_refusal
    monkeypatch.setattr(_cab, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    served = tmp_path / "www"
    served.mkdir()
    for path, html in pages().items():
        (served / path.lstrip("/")).write_text(html)
    handler = functools.partial(Employer, directory=str(served))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def run(browser, F, tmp_path, url, dry=False, ask=None, title="DevOps Engineer"):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    try:
        return ca.apply_one(ctx, {"id": 7, "url": url, "title": title, "company": "Acme"}, F, dry, ask, shot_dir=tmp_path / "shots",
                            step_pause_ms=100)
    finally:
        ctx.close()


def test_applies_through_the_apply_button(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/job.html")
    assert r["status"] == "applied", r
    assert r["filled"] >= 9 and Path(r["screenshot"]).exists()


def test_form_inside_an_iframe(browser, site, F, tmp_path):
    assert run(browser, F, tmp_path, site + "/embed.html")["status"] == "applied"


def test_dry_run_fills_but_does_not_submit(browser, site, F, tmp_path):
    ctx = browser.new_context()
    page_seen = {}

    def on_req(req):
        if req.method == "POST":
            page_seen["post"] = req.url
    ctx.on("request", on_req)
    r = ca.apply_one(ctx, {"id": 1, "url": site + "/ok.html", "title": "DevOps Engineer"}, F, True, None, shot_dir=tmp_path / "s",
                     step_pause_ms=100)
    ctx.close()
    assert r["status"] == "dry_filled" and r["filled"] >= 9 and Path(r["screenshot"]).exists() and not page_seen


def test_values_land_in_the_right_fields_and_honeypots_stay_empty(browser, site, F, tmp_path):
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(site + "/silent.html")
    scope, descs = ca._find_form(page)
    labels = {d["name"] for d in descs}
    assert "website_url" not in labels and "trap" not in labels  # off-screen / display:none honeypots are invisible to the filler
    ctx.close()
    r = run(browser, F, tmp_path, site + "/silent.html")
    # Changed on purpose (item 1): Submit made no request and no message, and every answer is still there: nothing was sent.
    assert r["status"] == "unresolved" and not r["submission_attempted"] and "Nothing was sent" in r["reason"], r


def test_fills_expected_values(browser, site, F, tmp_path):
    ctx = browser.new_context()
    ctx.set_default_timeout(8000)
    page = ctx.new_page()
    page.goto(site + "/silent.html")
    scope, descs = ca._find_form(page)
    for d in descs:
        act, val, _ = ca.decide(d, F, {})
        if act not in ("skip", "unresolved"):
            assert ca._apply_action(scope, d, act, val)
    got = page.evaluate("""() => { const q = n => document.querySelector('[name=' + n + ']');
      return {first: q('first_name').value, last: q('last_name').value, email: q('email').value, phone: q('phone').value,
        exp: q('exp').value, auth: document.querySelector('input[name=auth]:checked')?.value, gender: q('gender').value,
        privacy: q('privacy').checked, news: q('news').checked, trap: q('trap').value, site: q('website_url').value,
        file: q('resume').files.length}; }""")
    ctx.close()
    assert got == {"first": "Asha", "last": "Rao", "email": "asha@example.com", "phone": "+919876543210", "exp": "1-3 years",
                   "auth": "yes", "gender": "Prefer not to say", "privacy": True, "news": False, "trap": "", "site": "", "file": 1}


def test_stops_on_captcha_without_submitting(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/captcha.html")
    assert r["status"] == "captcha"


def test_stops_at_a_login_wall(browser, site, F, tmp_path):
    assert run(browser, F, tmp_path, site + "/login.html")["status"] == "login"


def test_closed_job(browser, site, F, tmp_path):
    assert run(browser, F, tmp_path, site + "/closed.html")["status"] == "closed"


def test_job_list_is_not_treated_as_one_job(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/list.html")
    assert r["status"] == "no_form" and "job list" in r["reason"]


def test_wrong_page_for_the_title(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/closed.html".replace("closed", "job"), title="Quantum Chef")
    assert r["status"] == "no_form" and "title" in r["reason"]


def test_required_unknown_question_aborts_without_a_model(browser, site, F, tmp_path, monkeypatch):
    served_extra = site + "/extra.html"
    r = run(browser, F, tmp_path, served_extra, ask=None)
    assert r["status"] == "unresolved" and "outage" in r["reason"].lower()


def test_required_unknown_question_answered_by_model(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/extra.html", ask=lambda q, o, k: "I restored a failed cluster in 20 minutes.")
    assert r["status"] == "applied", r


def test_multi_step_form(browser, site, F, tmp_path):
    r = run(browser, F, tmp_path, site + "/multi.html")
    assert r["status"] == "applied" and r["steps"] == 2, r


# ---------------------------------------------------------------- 2026-10-30: fixes from live failures
DEGREES = [{"text": "Choose", "value": "", "placeholder": True}, {"text": "BE", "value": "be"}, {"text": "B.Tech", "value": "bt"},
           {"text": "M.Tech", "value": "mt"}]
BRANCHES = [{"text": "Choose", "value": "", "placeholder": True}, {"text": "Computer Engineering", "value": "ce"},
            {"text": "Information Technology", "value": "it"}, {"text": "Computer Science & Engineering", "value": "cse"},
            {"text": "Mechanical", "value": "me"}]


def test_degree_option_matched_from_a_long_degree(F):
    F["degree"] = "B.Tech Computer Science"
    act, val, _ = ca.decide(field("Degree", "select", options=DEGREES), F, {})
    assert (act, DEGREES[val]["text"]) == ("select", "B.Tech")
    F["degree"] = "Bachelor of Engineering (Computer)"
    act, val, _ = ca.decide(field("Degree", "select", options=DEGREES), F, {})
    assert DEGREES[val]["text"] == "BE"


def test_branch_from_the_degree_text(F):
    F["degree"] = "B.Tech Computer Science"
    act, val, _ = ca.decide(field("Branch", "select", options=BRANCHES), F, {})
    assert (act, BRANCHES[val]["text"]) == ("select", "Computer Science & Engineering")
    act, val, _ = ca.decide(field("Specialization / Stream *", "text"), F, {})
    assert (act, val) == ("fill", "Computer Science")


def test_gender_from_profile_else_declined(F):
    opts = [{"text": "Select", "value": "", "placeholder": True}, {"text": "Male", "value": "m"}, {"text": "Female", "value": "f"},
            {"text": "Prefer not to say", "value": "x"}]
    F["gender"] = "Male"
    act, val, _ = ca.decide(field("Gender *", "select", options=opts), F, {})
    assert (act, opts[val]["text"]) == ("select", "Male")
    F["gender"] = ""
    act, val, _ = ca.decide(field("Gender *", "select", options=opts), F, {})
    assert opts[val]["text"] == "Prefer not to say"
    F["gender"] = "Female"
    assert ca.decide(field("Gender *", "text"), F, {})[:2] == ("fill", "Female")
    act, val, _ = ca.decide(field("Race / ethnicity *", "select", options=opts), F, {})   # only gender comes from the profile
    assert opts[val]["text"] == "Prefer not to say"


def test_facts_carry_gender():
    p = {**PROFILE, "applicant": {**PROFILE["applicant"], "gender": "Male"}}
    assert ca.facts(p)["gender"] == "Male"


def test_form_hosts_and_success_text():
    assert ca.is_form_host("https://forms.gle/PuMo3EkPyaj19ntGA")
    assert ca.is_form_host("https://docs.google.com/forms/d/e/1FAI/viewform")
    assert ca.is_form_host("https://acme.typeform.com/to/x") and not ca.is_form_host("https://acme.com/careers")
    assert ca.SUCCESS_RX.search("Your response has been recorded.")


def test_caps_defaults_raised():
    import autopilot
    c = autopilot.cfg({})
    assert c["career_apply_max_per_run"] == 10 and c["career_apply_max_per_day"] == 40


SPA = """<title>Workday</title><body><div id=root>Loading...</div><script>
setTimeout(() => { root.innerHTML = "<h1>DevOps Engineer</h1><a href='/ok.html'>Apply</a>"; }, 2500);</script></body>"""
LOGIN_THEN_FORM = """<title>DevOps Engineer</title><h1>DevOps Engineer</h1><div id=w><p>Sign in to apply</p><input type=password id=pw>
<button onclick="location.href='/ok.html'">Sign in</button></div>"""


@pytest.fixture
def site2(tmp_path, monkeypatch):
    import career_apply_browser as _cab
    _orig_refusal = _cab._navigation_url_refusal
    monkeypatch.setattr(_cab, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    served = tmp_path / "www2"
    served.mkdir()
    for path, html in {**pages(), "/spa.html": SPA, "/login2.html": LOGIN_THEN_FORM}.items():
        (served / path.lstrip("/")).write_text(html)
    handler = functools.partial(Employer, directory=str(served))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_waits_for_a_slow_single_page_app_before_the_title_check(browser, site2, F, tmp_path):
    r = run(browser, F, tmp_path, site2 + "/spa.html")
    assert r["status"] == "applied", r


def test_login_wall_is_handed_to_the_user_then_continues(browser, site2, F, tmp_path):
    asked = []

    def human(page, kind, reason):
        asked.append(kind)
        page.click("button")                 # what the user does in the remote browser
        page.wait_for_load_state("domcontentloaded")
        return True
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    try:
        r = ca.apply_one(ctx, {"id": 8, "url": site2 + "/login2.html", "title": "DevOps Engineer", "company": "Acme"}, F, False,
                         None, shot_dir=tmp_path / "s", step_pause_ms=100, human=human)
    finally:
        ctx.close()
    assert asked == ["login"] and r["status"] == "applied", r


@pytest.mark.parametrize("content,issue", [
    ("<h1>Forgot Password</h1><input type=email><button>Reset Password</button>", "password_recovery"),
    ("<h1>Sign In</h1><input type=password>", "password_still_present"),
])
def test_login_handoff_does_not_restart_posting_on_unfinished_account_page(browser, site2, F, tmp_path, content, issue):
    entry = site2 + "/login2.html"
    visits = []

    def human(page, kind, reason):
        page.evaluate("history.pushState({}, '', '/account/step')")
        page.set_content(content)
        return True  # the user pressed Done before the employer finished sign-in

    ctx = browser.new_context()
    ctx.on("request", lambda req: visits.append(req.url))
    try:
        result = ca.apply_one(ctx, {"id": 9, "url": entry, "title": "DevOps Engineer"}, F, False, None,
                              shot_dir=tmp_path / "s", step_pause_ms=100, human=human)
    finally:
        ctx.close()
    assert visits.count(entry) == 1
    assert result["status"] == "login" and result["account_issue"] == issue
    assert not result["submission_attempted"] and not result["filled"]


def test_login_wall_without_help_still_stops(browser, site2, F, tmp_path):
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 9, "url": site2 + "/login2.html", "title": "DevOps Engineer"}, F, False, None,
                         shot_dir=tmp_path / "s", step_pause_ms=100, human=lambda page, kind, reason: False)
    finally:
        ctx.close()
    assert r["status"] == "login"


def test_make_human_only_when_help_is_available(monkeypatch):
    import attention
    monkeypatch.setattr(attention, "available", lambda profile=None: False)
    assert ca.make_human({}, {}) is None
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    calls = []
    monkeypatch.setattr(attention, "ask_and_wait", lambda kind, site, url, reason, cleared, **k: calls.append((kind, site)) or True)

    class Pg:
        url = "https://kyndryl.wd5.myworkdayjobs.com/x/job/1"

        def wait_for_timeout(self, ms):
            pass
    h = ca.make_human({}, {"title": "SRE", "company": "Kyndryl"})
    assert h(Pg(), "login", "needs an account") and calls == [("login", "Workday")]


# ---------------------------------------------------------------- missing details: profile first, then the user, then remembered
class AskUser:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def __call__(self, question, options):
        self.asked.append((question, options))
        return self.replies.pop(0) if self.replies else None


def test_missing_detail_is_asked_saved_and_reused(F):
    import form_qa
    Fx = dict(F, notice_days=None, qa={})
    d = field("Notice period (days)")
    assert ca.decide(d, Fx, {})[0] == "unresolved"
    ask = AskUser("30")
    assert ca._ask_missing([d], Fx, {"company": "Acme"}, ask, budget={"left": 3}) == 1
    assert ask.asked == [("Notice period (days)", [])]
    assert ca.decide(d, Fx, {})[:2] == ("fill", "30")
    assert form_qa.answers()[form_qa.key("Notice period (days)")] == "30"


def test_choice_reply_must_match_an_option(F):
    d = field("Are you willing to work night shifts?", "select", options=SEL_YESNO)
    Fx = dict(F, qa={})
    ask = AskUser("yes")
    assert ca._ask_missing([d], Fx, {}, ask, budget={"left": 3}) == 1
    assert ask.asked == [("Are you willing to work night shifts?", ["Yes", "No"])]
    assert ca.decide(d, Fx, {})[:2] == ("select", 1)
    bad = AskUser("maybe")
    Fy = dict(F, qa={})
    assert ca._ask_missing([d], Fy, {}, bad, budget={"left": 3}) == 0 and Fy["qa"] == {}


def test_profile_answers_are_not_asked_and_questions_are_capped(F):
    known = field("First name *")
    unknown = [field(f"Unusual question {n}?") for n in range(4)]
    Fx = dict(F, qa={})
    ask = AskUser("a", "b", "c", "d")
    budget = {"left": 3}
    assert ca._ask_missing([known] + unknown, Fx, {}, ask, budget=budget) == 3
    assert [q for q, _ in ask.asked] == ["Unusual question 0?", "Unusual question 1?", "Unusual question 2?"]
    assert budget["left"] == 0
    assert ca._ask_missing(unknown, Fx, {}, ask, budget=budget) == 0


def test_remember_updates_a_question_seen_before():
    import form_qa
    form_qa.record_unanswered("Notice period (days)", [], "Acme")
    form_qa.remember("Notice period (days)", "45", "Acme")
    rows = [r for r in form_qa.all_questions() if r["qkey"] == form_qa.key("Notice period (days)")]
    assert len(rows) == 1 and rows[0]["answer"] == "45"


def test_unknown_question_is_answered_by_the_user_then_applies(browser, site, F, tmp_path):
    ask_user = AskUser("A disk filled up; I added alerts and log rotation.")
    ctx = browser.new_context()
    ctx.set_default_timeout(8000)
    try:
        r = ca.apply_one(ctx, {"id": 11, "url": site + "/extra.html", "title": "DevOps Engineer", "company": "Acme"},
                         dict(F, qa={}), False, None, shot_dir=tmp_path / "s", step_pause_ms=50, ask_user=ask_user)
    finally:
        ctx.close()
    assert r["status"] == "applied", r
    assert [q for q, _ in ask_user.asked] == ["Describe your biggest outage *"]


def test_make_user_asker_sends_the_question_and_options_to_the_app(monkeypatch):
    import attention
    seen = []
    monkeypatch.setattr(attention, "ask_value", lambda kind, site, url, reason, job="", profile=None, **k:
                        seen.append((kind, site, url, reason, job)) or "Yes")
    ask_user = ca.make_user_asker({"p": 1}, {"title": "SRE", "company": "Acme", "url": "https://jobs.acme.com/1"})
    assert ask_user("Willing to work night shifts?", ["Yes", "No"]) == "Yes"
    assert seen == [("question", "Acme", "https://jobs.acme.com/1", "Willing to work night shifts? Options: Yes / No", "SRE @ Acme")]


def _batch_rig(monkeypatch, tmp_path, human_available=True):
    """run_batch with fake Playwright, browsers and apply_one: records which browser each job ran in."""
    import sys
    import types

    class PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False
    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: PW()))
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    rig = {"opened": [], "ran": [], "emitted": []}

    class Ctx:
        def __init__(self, mode):
            self.mode, self.pages = mode, [object()]

        def set_default_timeout(self, ms):
            pass

        def set_default_navigation_timeout(self, ms):
            pass

        def close(self):
            pass

    class Browser:
        def new_context(self, **k):
            return Ctx("headless")

        def close(self):
            pass

    def launch_fn(p, headless=True):
        rig["opened"].append("headless" if headless else "headed")
        return Browser()

    def visible_fn(p):
        rig["opened"].append("visible")
        return Ctx("visible")

    def apply_one(ctx, job, F, dry, ask=None, human=None, account=None, ask_user=None, **k):
        rig["ran"].append((job["id"], ctx.mode, human is not None))
        if ctx.mode == "headless" and job["id"] in ("c", "l"):
            return {"job_id": job["id"], "status": "captcha" if job["id"] == "c" else "login", "reason": "x",
                    "submission_attempted": False, "submission_confirmed": False}
        return {"job_id": job["id"], "status": "applied", "reason": "confirmation shown",
                "submission_attempted": True, "submission_confirmed": True}
    monkeypatch.setattr(ca, "apply_one", apply_one)
    monkeypatch.setattr(ca, "make_human", lambda profile, job: (lambda page, kind, reason: True) if human_available else None)
    monkeypatch.setattr(ca, "make_account", lambda *a: None)
    monkeypatch.setattr(ca, "make_user_asker", lambda *a: None)
    rig["kw"] = dict(emit=rig["emitted"].append, pause=(0, 0), launch_fn=launch_fn, visible_fn=visible_fn)
    return rig


JOBS = [{"id": "f", "url": "https://jobs.a.example/1", "title": "SRE", "company": "A"},
        {"id": "c", "url": "https://jobs.b.example/2", "title": "SRE", "company": "B"},
        {"id": "l", "url": "https://jobs.c.example/3", "title": "SRE", "company": "C"}]


def test_run_batch_stays_headless_and_opens_a_visible_browser_only_for_captcha_or_login(monkeypatch, tmp_path):
    rig = _batch_rig(monkeypatch, tmp_path)
    out = ca.run_batch(PROFILE, JOBS, False, **rig["kw"])
    assert rig["opened"] == ["headless", "visible"]
    assert rig["ran"] == [("f", "headless", False), ("c", "headless", False), ("l", "headless", False),
                          ("c", "visible", True), ("l", "visible", True)]
    assert [(r["job_id"], r["status"]) for r in out] == [("f", "applied"), ("c", "applied"), ("l", "applied")]
    assert len(rig["emitted"]) == 3, "one RESULT line per job, the retried one only once"


def test_run_batch_dry_or_without_human_help_never_opens_a_visible_browser(monkeypatch, tmp_path):
    for dry, help_on in ((True, True), (False, False)):
        rig = _batch_rig(monkeypatch, tmp_path, human_available=help_on)
        out = ca.run_batch(PROFILE, JOBS, dry, **rig["kw"])
        assert rig["opened"] == ["headless"]
        assert [r["status"] for r in out] == ["applied", "captcha", "login"]


@pytest.mark.parametrize("label,fact,value,expected", [
    ("Are you authorized to work?", "work_auth", "No", 1),
    ("Do you require sponsorship?", "sponsorship", "Yes", 0),
    ("Are you 18 years or older?", "adult", False, 1),
])
def test_boolean_screening_answers_follow_explicit_facts(F, label, fact, value, expected):
    india = {"location": "Pune, India"}  # changed on purpose (contract 10.3): the right to work belongs to a known country
    assert ca.decide(field(label, "radio", options=YESNO), dict(F, **{fact: value}), india)[:2] == ("choose", expected)
    called = []
    assert ca.decide(field(label, "radio", options=YESNO), dict(F, **{fact: None}), india,
                     ask=lambda *a: called.append(a) or "Yes")[0] == "unresolved"
    assert not called


def test_checked_marketing_is_removed_and_required_marketing_stops(F):
    assert ca.decide(field("Follow company updates", "checkbox", checked=True, required=False), F, {})[0] == "uncheck"
    assert ca.decide(field("Subscribe to our newsletter", "checkbox", required=True), F, {})[0] == "unresolved"
    assert ca.decide(field("I certify I meet every requirement", "checkbox", required=True), F, {})[0] == "unresolved"
    assert ca.decide(field("I agree to optional data processing", "checkbox", required=False), F, {})[0] == "skip"


def test_negative_sponsorship_question_keeps_its_meaning(F):
    d, india = field("Can you work without sponsorship?", "radio", options=YESNO), {"location": "Pune, India"}
    assert ca.decide(d, dict(F, sponsorship="Yes"), india)[:2] == ("choose", 1)  # changed on purpose (contract 10.3): a known country
    assert ca.decide(d, dict(F, sponsorship="No"), india)[:2] == ("choose", 0)
    assert ca.decide(d, dict(F, sponsorship="No"), {})[0] == "unresolved"


def test_saved_company_answer_precedes_generated_cover_and_default_consent(F):
    import form_qa
    consent, why = "I agree to the privacy policy", "Why do you want to join us?"
    facts = dict(F, qa={form_qa.key(consent): "No", form_qa.key(why): "This company's open source work"})
    assert ca.decide(field(consent, "checkbox"), facts, {})[0] == "unresolved"
    assert ca.decide(field(why, "textarea"), facts, {})[:2] == ("fill", "This company's open source work")


@pytest.mark.parametrize("after", [
    "Thank you", "Thanks for your interest", "Application not submitted", "Your application was not submitted",
    "Your application has been submitted but was not accepted", "Complete your application to continue",
])
def test_generic_or_negative_text_is_not_submission_evidence(after):
    assert ca.submission_evidence("", after) == ""


def test_preexisting_confirmation_does_not_become_new_evidence_when_layout_changes():
    assert not ca.submission_evidence("Your application has been submitted", "Welcome! Your application has been submitted")
    assert ca.submission_evidence("Apply now", "Your application has been submitted")


def test_batch_persists_each_completed_job_before_starting_another(monkeypatch, tmp_path):
    rig = _batch_rig(monkeypatch, tmp_path, human_available=False)
    seen = []
    ca.run_batch(PROFILE, JOBS, False, on_result=lambda j, r: seen.append((j["id"], len(rig["ran"]))), **rig["kw"])
    assert seen == [("f", 1), ("c", 2), ("l", 3)]


def fixture_url(tmp_path, site, name, html):
    (tmp_path / "www" / name).write_text(html, encoding="utf-8")
    return site + "/" + name


def platform_run(browser, F, tmp_path, url, platform, dry=False, location="", **kwargs):
    ctx = browser.new_context()
    try:
        # Fixtures have no network dependencies; fail closed if implementation accidentally leaves loopback.
        ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith("http://127.0.0.1:") else route.abort())
        return ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme", "location": location}, F, dry,
                            platform=platform, shot_dir=tmp_path / "shots", step_pause_ms=20, **kwargs)
    finally:
        ctx.close()


EASY_APPLY = """<h1>DevOps Engineer</h1>
<button onclick="localStorage.bad='yes'">Submit</button>
<button onclick="document.getElementById('wizard').hidden=false">Easy Apply</button>
<div role=dialog id=wizard hidden><h2>Apply to Acme</h2>
<div id=questions><label for=notice>Notice period (days) *</label><input id=notice required>
<button type=button onclick="questions.remove();review.hidden=false">Review</button></div>
<div id=review hidden><h3>Review your application</h3><p>Confirm your information.</p>
<button type=button onclick="localStorage.submitted='yes';fetch('/applications',{method:'POST'});wizard.innerHTML='<p>Your application has been submitted.</p>'">Submit application</button>
</div></div>"""


@pytest.mark.parametrize("dry,expected", [(True, "dry_filled"), (False, "applied")])
def test_linkedin_easy_apply_scopes_dialog_and_reaches_review(browser, site, F, tmp_path, dry, expected):
    url = fixture_url(tmp_path, site, "easy.html", EASY_APPLY)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, dry,
                         platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.bad") is None
        assert probe.evaluate("localStorage.submitted") == (None if dry else "yes")
    finally:
        ctx.close()
    assert r["status"] == expected and r["steps"] == 2, r
    assert r["application_method"] == "linkedin" and r["submission_confirmed"] is (not dry)
    if not dry:
        assert "application has been submitted" in r["evidence"]


@pytest.mark.parametrize("dry,expected", [(True, "preview_ready"), (False, "applied")])
def test_one_click_naukri_does_not_submit_in_preview(browser, site, F, tmp_path, dry, expected):
    html = """<h1>DevOps Engineer</h1><button onclick="localStorage.submitted='yes';fetch('/applications',{method:'POST'});document.body.innerHTML='<p>You have successfully applied.</p>'">Apply</button>"""
    url = fixture_url(tmp_path, site, "oneclick.html", html)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, dry,
                         platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.submitted") == (None if dry else "yes")
    finally:
        ctx.close()
    assert r["status"] == expected and r["submission_attempted"] is (not dry), r
    assert r["submission_confirmed"] is (not dry)


def test_naukri_custom_radio_question_then_review(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><button onclick="wizard.hidden=false">Apply</button>
    <div role=dialog id=wizard hidden><h2>Apply to Acme</h2><div id=q>
    <div role=radiogroup aria-label="Do you require sponsorship?" aria-required=true>
    <button type=button role=radio aria-checked=false onclick="this.setAttribute('aria-checked','true')">Yes</button>
    <button type=button role=radio aria-checked=false onclick="this.setAttribute('aria-checked','true')">No</button></div>
    <button type=button onclick="q.remove();review.hidden=false">Continue</button></div>
    <div id=review hidden><h3>Review application</h3><button onclick="fetch('/applications',{method:'POST'});wizard.innerHTML='<p>Application submitted successfully.</p>'">Submit</button></div></div>"""
    # changed on purpose (contract 10.3): sponsorship is answered only for a job whose country is known
    r = platform_run(browser, F, tmp_path, fixture_url(tmp_path, site, "naukri.html", html), "naukri", location="Pune, India")
    assert r["status"] == "applied" and r["steps"] == 2, r


@pytest.mark.parametrize("on_submit", [
    "history.pushState({},'', '/confirmation-success');document.body.innerHTML='<p>Continue to the next step</p>'",
    "document.body.innerHTML='<p>Thank you for updating your details</p>'",
    "document.body.innerHTML='<p>Your application was not submitted</p>'",
])
def test_url_changes_and_generic_toasts_are_unconfirmed(browser, site, F, tmp_path, on_submit):
    url = fixture_url(tmp_path, site, "uncertain.html", APPLY_FORM.format(on_submit=on_submit, extra=""))
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"], r


def test_preexisting_application_is_historical(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "already.html", "<h1>DevOps Engineer</h1><p>You already applied to this job.</p><button>Apply</button>")
    r = platform_run(browser, F, tmp_path, url, "naukri")
    assert r["status"] == "already_applied" and r["historical_confirmation"] and not r["submission_attempted"], r


def test_native_validation_failure_stops_before_submit(browser, site, F, tmp_path):
    bad = APPLY_FORM.format(on_submit=THANKS, extra="").replace('id=ph type=tel', 'id=ph type=tel pattern="[0-9]{10}"')
    url = fixture_url(tmp_path, site, "invalid.html", bad)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "unresolved" and "validation" in r["reason"] and not r["submission_attempted"], r


def test_required_control_failure_stops_before_submit(browser, site, F, tmp_path, monkeypatch):
    original = cb._apply_action
    monkeypatch.setattr(cb, "_apply_action", lambda sc, d, act, val, F=None, **kw: False if d.get("name") == "email" else original(sc, d, act, val, F, **kw))
    r = platform_run(browser, F, tmp_path, site + "/ok.html", "career")
    assert r["status"] == "unresolved" and r["field_failures"] and not r["submission_attempted"], r


def test_exception_after_click_remains_unconfirmed(browser, site, F, tmp_path, monkeypatch):
    click = cb._click_button
    def fails_after_dispatch(scope, button):
        click(scope, button)
        raise RuntimeError("browser disconnected after click")
    monkeypatch.setattr(cb, "_click_button", fails_after_dispatch)
    r = platform_run(browser, F, tmp_path, site + "/ok.html", "career")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"], r


def test_stalled_next_is_clicked_once(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 400)
    html = """<h1>DevOps Engineer</h1>
    <div role=dialog aria-label="Job application">
      <label for=notice>Notice period (days) *</label><input id=notice required>
      <button type=button onclick="localStorage.nextClicks=Number(localStorage.nextClicks||0)+1">Next</button>
    </div>"""
    url = fixture_url(tmp_path, site, "stalled.html", html)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                         platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.nextClicks") == "1"
    finally:
        ctx.close()
    assert r["status"] == "unresolved" and "did not advance" in r["reason"] and r["steps"] == 1, r
    assert not r["submission_attempted"]


def test_stalled_apply_is_clicked_once(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 400)
    html = """<h1>DevOps Engineer</h1>
      <button class=jobs-apply-button aria-label="Easy Apply to DevOps Engineer at Acme"
      onclick="localStorage.applyClicks=Number(localStorage.applyClicks||0)+1">Apply</button>"""
    url = fixture_url(tmp_path, site, "stalled-entry.html", html)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                         platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.applyClicks") == "1"
    finally:
        ctx.close()
    assert r["status"] == "no_form" and not r["submission_attempted"], r


CURRICULUM_EASY_APPLY = """<h1>DevOps Engineer</h1>
      <button class=jobs-apply-button aria-label="Easy Apply to DevOps Engineer at Acme"
        onclick="wizard.hidden=false">Apply</button>
      <div class=jobs-easy-apply-modal role=dialog id=wizard hidden>
        <header><h2>Apply to Acme</h2></header>
        <div class=jobs-easy-apply-content>
          <div><span>Curriculum *</span><input id=documentFile type=file required style="display:none"
            onchange="localStorage.resumeSelected=this.files.length"></div>
          <div><label for=other>Passport attachment (optional)</label><input type=file id=other
            onchange="localStorage.unrelatedFile=this.files.length"></div>
        </div>
        <footer><button type=button aria-label="Review your application"
          onclick="if(documentFile.files.length){wizard.innerHTML='<h2>Review application</h2><button type=button onclick=localStorage.submitted=1>Submit application</button>'}">Review</button></footer>
      </div>"""


def test_curriculum_hidden_file_and_dialog_footer_controls(browser, site, F, tmp_path):
    # A LinkedIn preview never uploads: LinkedIn keeps every uploaded file as a saved resume.
    url = fixture_url(tmp_path, site, "curriculum.html", CURRICULUM_EASY_APPLY)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                         platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.resumeSelected") is None
        assert probe.evaluate("localStorage.unrelatedFile") is None
        assert probe.evaluate("localStorage.submitted") is None
    finally:
        ctx.close()
    assert r["status"] == "dry_filled" and r["steps"] == 1 and r["resume_action"] == "would_upload", r
    assert not r["submission_attempted"]


def test_linkedin_live_run_uploads_resume_to_plain_file_field(browser, site, F, tmp_path):
    # A live run still sends the current resume through a plain LinkedIn file field the resume step does not know.
    url = fixture_url(tmp_path, site, "curriculum-live.html", CURRICULUM_EASY_APPLY)
    ctx = browser.new_context()
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, False,
                         platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.resumeSelected") == "1"
        assert probe.evaluate("localStorage.unrelatedFile") is None
        assert probe.evaluate("localStorage.submitted") == "1"
    finally:
        ctx.close()
    assert r["steps"] == 2 and r["submission_attempted"], r
    assert r.get("resume_action") != "would_upload", r


def test_unidentified_required_attachment_is_not_filled(F):
    assert ca.decide(field("Curriculum", "file"), F, {})[:2] == ("upload", F["resume_path"])
    for label in ("Passport", "Attachment", "Cover letter", "Cover letter (resume optional)"):
        assert ca.decide(field(label, "file"), F, {})[0] == "unresolved"


def test_login_redirect_without_job_title_is_classified_as_login(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "authwall.html", "<h1>Sign in to continue</h1><input type=email>")
    r = platform_run(browser, F, tmp_path, url, "linkedin", dry=True)
    assert r["status"] == "login" and not r["submission_attempted"], r


def test_initial_transient_navigation_retries_once(browser, site, F, tmp_path):
    ctx = browser.new_context()
    attempts = []
    url = site + "/ok.html"
    def route(r):
        attempts.append(r.request.url)
        if len(attempts) == 1:
            r.abort("connectionreset")
        else:
            r.continue_()
    ctx.route(url, route)
    try:
        result = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                              shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert result["status"] == "dry_filled" and result["navigation_attempts"] == 2, result
    assert len(attempts) == 2 and not result["submission_attempted"]


@pytest.mark.parametrize("error,attempts,code", [
    ("connectionreset", 2, "ERR_CONNECTION_RESET"),
    ("namenotresolved", 1, "ERR_NAME_NOT_RESOLVED"),
    ("blockedbyclient", 1, "ERR_BLOCKED_BY_CLIENT"),
])
def test_navigation_failure_retry_is_bounded(browser, site, F, tmp_path, error, attempts, code):
    ctx = browser.new_context()
    url = site + "/ok.html"
    seen = []
    def route(r):
        seen.append(r.request.url)
        r.abort(error)
    ctx.route(url, route)
    try:
        result = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, False,
                              platform="naukri", shot_dir=tmp_path / "shots")
    finally:
        ctx.close()
    assert result["status"] == "error" and result["network_error"] == code, result
    assert result["navigation_attempts"] == attempts == len(seen)
    assert not result["submission_attempted"]


@pytest.mark.parametrize("platform", ["linkedin", "naukri"])
def test_external_apply_link_handoff_without_click(browser, site, F, tmp_path, platform):
    url = fixture_url(tmp_path, site, "external.html",
                      '<h1>DevOps Engineer</h1><p>Acme</p><a href="https://careers.acme.com/jobs/123" onclick="localStorage.clicked=1">Apply on company website</a>')
    result = platform_run(browser, F, tmp_path, url, platform, dry=True)
    assert result["reason_code"] == "external_route" and result["external_url"] == "https://careers.acme.com/jobs/123", result
    assert not result["submission_attempted"]


@pytest.mark.parametrize("href", ["http://127.0.0.1/private", "https://linkedin.com/jobs/view/123", "https://user:pw@acme.com/jobs/1", "javascript:void(0)"])
def test_unsafe_external_links_are_not_handed_off(browser, site, F, tmp_path, href):
    url = fixture_url(tmp_path, site, "unsafe.html", f'<h1>DevOps Engineer</h1><p>Acme</p><a href="{href}">Apply on company website</a>')
    result = platform_run(browser, F, tmp_path, url, "naukri", dry=True)
    assert result["status"] == "no_form" and not result.get("external_url") and not result["submission_attempted"], result


def test_access_denied_is_not_captcha(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "denied.html", "<title>Access Denied</title><h1>Access Denied</h1>")
    result = platform_run(browser, F, tmp_path, url, "naukri", dry=True)
    assert result["status"] == "error" and result["reason_code"] == "access_denied", result


def test_upload_with_generic_title_and_delayed_review(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">
      <div><span>Curriculum *</span><input id=documentFile title="Choose file" type=file required style="display:none"
        onchange="setTimeout(()=>document.getElementById('next').disabled=false,1200)"></div>
      <button id=next disabled type=button onclick="this.parentElement.innerHTML='<h2>Review application</h2><button>Submit application</button>'">Review</button>
      </div>"""
    url = fixture_url(tmp_path, site, "upload-delay.html", html)
    # The preview stops at the required upload instead of uploading to LinkedIn.
    result = platform_run(browser, F, tmp_path, url, "linkedin", dry=True)
    assert result["status"] == "dry_filled" and result["steps"] == 1 and result["resume_action"] == "would_upload", result
    assert not result["submission_attempted"]
    # A live run uploads, waits for Review to enable, and reaches the final step.
    live = platform_run(browser, F, tmp_path, url, "linkedin", dry=False)
    assert live["steps"] == 2 and live["submission_attempted"], live
    assert live.get("resume_action") != "would_upload", live


def test_conditional_required_field_is_replanned(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">
      <label for=notice>Notice period (days) *</label><input id=notice required
        oninput="if(!document.getElementById('extra'))this.insertAdjacentHTML('afterend','<label for=extra>What is your passport number? *</label><input id=extra required>')">
      <button type=button>Submit application</button></div>"""
    url = fixture_url(tmp_path, site, "conditional.html", html)
    result = platform_run(browser, F, tmp_path, url, "linkedin", dry=True)
    assert result["status"] == "unresolved" and "passport" in result["reason"].lower(), result
    assert not result["submission_attempted"]


def test_external_route_redirect_is_not_filled(browser, site, site2, F, tmp_path):
    url = site + "/redirect-fixture.html"
    ctx = browser.new_context()
    def redirect(route):
        route.fulfill(status=302, headers={"Location": site2 + "/ok.html"})
    ctx.route(url, redirect)
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, False,
                         platform="career", shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert r["status"] == "no_form" and r["reason_code"] == "unverified_redirect", r
    assert r["filled"] == 0 and not r["submission_attempted"] and not r["submission_confirmed"]


def test_naukri_click_followed_by_captcha_is_uncertain_and_never_repeated(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><button onclick="localStorage.clicks=Number(localStorage.clicks||0)+1;document.body.innerHTML='<h1>Verify that you are a human</h1>'">Apply</button>"""
    url = fixture_url(tmp_path, site, "naukri-post-action.html", html)
    ctx = browser.new_context()
    handed = []
    try:
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, False,
                         platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20,
                         human=lambda *a: handed.append(1) or True)
        probe = ctx.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.clicks") == "1"
    finally:
        ctx.close()
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"], r
    assert not handed


def test_live_next_without_verified_transition_is_uncertain(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 400)
    html = """<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">
      <label for=notice>Notice period (days) *</label><input id=notice required>
      <button type=button onclick="document.body.innerHTML='<h1>Unexpected page</h1>'">Next</button></div>"""
    url = fixture_url(tmp_path, site, "unknown-next.html", html)
    r = platform_run(browser, F, tmp_path, url, "linkedin")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"], r


def test_multiple_submit_controls_are_not_clicked(browser, site, F, tmp_path):
    html = """<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">
      <label for=notice>Notice period (days) *</label><input id=notice required>
      <button type=button>Submit application</button><button type=button>Submit</button></div>"""
    url = fixture_url(tmp_path, site, "ambiguous-submit.html", html)
    r = platform_run(browser, F, tmp_path, url, "linkedin")
    assert r["status"] == "unresolved" and "Multiple active" in r["reason"], r
    assert not r["submission_attempted"]


# ---------------------------------------------------------------- LinkedIn hidden native inputs (Build 45, 25 Dec 2026)
# Live tasks 1797-1824 (jobs 408, 412, 413, 193) ended "could not fill required field" after the owner answered every
# question: LinkedIn keeps the native radio / checkbox visually hidden and draws it on an (empty) <label>, with the option
# text in a sibling box. Playwright's check(force=True) clicks the hidden input's own box and the state never changes.
LI_HIDDEN = {
    "clip": "position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);margin:-1px;border:0;padding:0",
    "zero-size": "position:absolute;opacity:0;width:0;height:0;margin:0",
    "off-screen": "position:absolute;left:-9999px",
    "display-none": "display:none",
}


def _li_radio_html(style, question="Are you legally authorized to work in India?*", extra_attr=""):
    opt = lambda i, v: (f'<div style="position:relative;display:flex;padding:8px"><input type=radio name=q id={i} value={v} '
                        f'required style="{style}" {extra_attr}><label for={i} style="display:inline-block;width:24px;height:24px;'
                        f'border:1px solid #000;border-radius:50%"></label><div>{v}</div></div>')
    return f"<fieldset><legend>{question}</legend>{opt('qa', 'Yes')}{opt('qb', 'No')}</fieldset>"


def _li_consent_html(style):
    return (f'<div style="position:relative;padding:8px"><input type=checkbox id=pc required style="{style}">'
            f'<label for=pc style="display:block;padding-left:28px">I agree to the '
            f'<a href="#privacy" onclick="window.__nav=1">privacy policy</a>.*</label></div>')


@pytest.mark.parametrize("style", list(LI_HIDDEN), ids=list(LI_HIDDEN))
def test_linkedin_hidden_radio_is_chosen_through_its_label(browser, F, style):
    page = browser.new_page()
    try:
        page.set_content("<form>" + _li_radio_html(LI_HIDDEN[style]) + "</form>")
        d = next(x for x in cb._collect(page) if x["kind"] == "radio")
        assert d["required"] and [o["text"] for o in d["options"]] == ["Yes", "No"], d
        act, val, _ = ca.decide(d, F, {})
        assert (act, val) == ("choose", 0)
        assert cb._apply_action(page, d, act, val, F) is True
        assert page.locator("#qa").is_checked()
    finally:
        page.close()


@pytest.mark.parametrize("style", list(LI_HIDDEN), ids=list(LI_HIDDEN))
def test_linkedin_hidden_consent_checkbox_is_checked_without_following_its_link(browser, F, style):
    page = browser.new_page()
    try:
        page.set_content("<form>" + _li_consent_html(LI_HIDDEN[style]) + "</form>")
        d = next(x for x in cb._collect(page) if x["kind"] == "checkbox")
        act, val, _ = ca.decide(d, F, {})
        assert act == "check", d
        assert cb._apply_action(page, d, act, val, F) is True
        assert page.locator("#pc").is_checked()
        assert page.evaluate("() => window.__nav") is None  # the privacy link inside the label was not clicked
    finally:
        page.close()


def test_unfillable_required_field_reports_control_and_error_but_not_the_answer(browser, F, tmp_path, site):
    # The page refuses the toggle (onclick returns false): the result must say what kind of control failed and how.
    html = ('<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">'
            + _li_radio_html(LI_HIDDEN["clip"], extra_attr='onclick="return false"')
            + '<button type=button onclick="document.body.innerHTML=\'<h2>Your application was sent</h2>\'">Submit application</button></div>')
    url = fixture_url(tmp_path, site, "li-refuse.html", html)
    r = platform_run(browser, F, tmp_path, url, "linkedin")
    assert r["status"] == "unresolved" and r["reason"].startswith("could not fill required field"), r
    detail = r["field_failure_detail"]
    assert detail and detail[0]["kind"] == "radio" and detail[0]["act"] == "choose" and detail[0]["error"], detail
    assert "Yes" not in str(detail) and "value" not in detail[0] and "val" not in detail[0]  # never the answer
    assert not r["submission_attempted"]


def test_linkedin_hidden_radio_question_end_to_end_is_submitted(browser, F, tmp_path, site):
    html = ('<h1>DevOps Engineer</h1><div role=dialog aria-label="Job application">'
            + _li_radio_html(LI_HIDDEN["clip"])
            + '<button type=button onclick="if(document.querySelector(\'input[name=q]:checked\'))fetch(\'/applications\',{method:\'POST\'}),'
              'document.body.innerHTML=\'<h2>Your application was sent</h2>\'">Submit application</button></div>')
    url = fixture_url(tmp_path, site, "li-hidden-radio.html", html)
    r = platform_run(browser, F, tmp_path, url, "linkedin")
    assert r["status"] == "applied" and r["submission_confirmed"], r


def test_linkedin_hidden_radio_uses_the_saved_employer_answer(browser, F):
    # Job 408 (ORMAE): the profile cannot answer, the owner saved Yes/No in the app; the retry must plan and fill it.
    import form_qa
    q = "Do you have hands-on experience developing backend applications using Python frameworks such as FastAPI, Django, or Flask?*"
    page = browser.new_page()
    try:
        page.set_content("<form>" + _li_radio_html(LI_HIDDEN["zero-size"], question=q) + "</form>")
        d = next(x for x in cb._collect(page) if x["kind"] == "radio")
        assert ca.decide(d, F, {"company": "ORMAE"})[0] == "unresolved"
        F2 = dict(F, qa={form_qa.answer_key(d["label"]): "No"})
        act, val, note = ca.decide(d, F2, {"company": "ORMAE"})
        assert (act, val) == ("choose", 1) and "saved answer" in note
        assert cb._apply_action(page, d, act, val, F2) is True
        assert page.locator("#qb").is_checked() and not page.locator("#qa").is_checked()
    finally:
        page.close()
