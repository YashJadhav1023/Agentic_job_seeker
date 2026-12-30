"""The 30 Dec 2026 application replayed from start to stored result: short link, new Greenhouse page, questions on the
phone, one Submit. Then what can go differently around it. A real browser, the real queue and the real question list;
only the employer's server and the owner are played here. Synthetic people and companies."""
import json
import threading
import time
import uuid

import pytest

import attention
import autopilot
import career_apply as ca
import career_apply_browser as cb
import core
import form_qa
import notify
import selected_apply as sa

SHORT = "https://grnh.se/ab12cd34teu"
FORM = "https://job-boards.eu.greenhouse.io/examplesoft/jobs/4600123101"
SEND = "https://job-boards.eu.greenhouse.io/examplesoft/jobs/4600123101/applications"
TITLE, COMPANY = "DevOps Engineer, Ledger", "Examplesoft"
RELATIVES = "Do you have first degree/blood relatives working at Examplesoft?"
OFFERS = "Do you hold any other offers?"
ROTATION = "How long was your last on-call rotation (in weeks)?"
SKILL = "Relevant Skill related to the Job?"
HYBRID = "Are you comfortable working in a hybrid mode?"
ANSWERS = {RELATIVES: "No", OFFERS: "No", ROTATION: "26", SKILL: "Terraform"}


def text(fid, label, required=True, kind="text"):
    star = '<span class="required">*</span>' if required else ""
    return (f'<div class="field-wrapper"><div class="text-input-wrapper"><div class="input-wrapper"><label id="{fid}-label" for="{fid}" class="label">{label}{star}</label>'
            f'<input id="{fid}" class="input" type="{kind}" aria-required="{str(required).lower()}" aria-invalid="false" maxlength="255"></div></div></div>')


def dropdown(fid, label, options=("Yes", "No"), hidden=False):
    return (f'<div class="field-wrapper" id="w-{fid}"{" hidden" if hidden else ""}><div class="select"><div class="select__container"><label id="{fid}-label" for="{fid}" class="label select__label">{label}<span>*</span></label>'
            f'<div class="select-shell" data-options=\'{json.dumps(list(options))}\'><div class="select__control"><div class="select__value-container">'
            f'<div class="select__placeholder">Select...</div><div class="select__input-container"><input id="{fid}" class="select__input" type="text" role="combobox" aria-required="true" '
            f'aria-autocomplete="list" aria-expanded="false" aria-haspopup="true" autocomplete="off" aria-labelledby="{fid}-label"></div></div>'
            f'<div class="select__indicators"><button type="button" class="icon-button" aria-label="Toggle flyout" tabindex="-1">v</button></div></div>'
            f'<input required tabindex="-1" aria-hidden="true" class="requiredInput" style="opacity:0;position:absolute;width:10px" value=""></div></div></div></div>')


SCRIPT = r"""
const REQ = %(required)s, SEND = %(send)s, THANKS = %(thanks)s, LATER = %(later)s, MODE = %(mode)s;
document.querySelectorAll('.select-shell').forEach(shell => {
  const input = shell.querySelector('.select__input'), box = shell.querySelector('.select__value-container');
  const close = () => { shell.querySelector('.select__menu')?.remove(); input.setAttribute('aria-expanded', 'false'); };
  const open = () => {
    close(); input.setAttribute('aria-expanded', 'true'); input.setAttribute('aria-controls', input.id + '-list');
    const menu = document.createElement('div'); menu.className = 'select__menu';
    menu.innerHTML = '<div class="select__menu-list" role="listbox" id="' + input.id + '-list"></div>';
    JSON.parse(shell.dataset.options).filter(o => o.toLowerCase().includes(input.value.toLowerCase())).forEach((o, i) => {
      const n = document.createElement('div'); n.className = 'select__option'; n.setAttribute('role', 'option'); n.id = input.id + '-o' + i; n.textContent = o;
      n.addEventListener('mousedown', e => e.preventDefault());
      n.addEventListener('click', () => { input.value = ''; close(); box.querySelector('.select__placeholder,.select__single-value')?.remove();
        const v = document.createElement('div'); v.className = 'select__single-value'; v.textContent = o; box.prepend(v);
        shell.querySelector('.requiredInput')?.remove(); document.getElementById(input.id + '-error')?.remove(); });
      menu.firstChild.append(n);
    });
    shell.append(menu);
  };
  shell.querySelector('.select__control').addEventListener('mousedown', e => { if (e.target !== input) e.preventDefault(); input.focus();
    if (input.getAttribute('aria-expanded') === 'true') close(); else open(); });
  input.addEventListener('input', open); input.addEventListener('blur', close);
  input.addEventListener('keydown', e => { if (e.key === 'Escape') close(); if (e.key === 'Enter') { e.preventDefault(); shell.querySelector('.select__option')?.click(); } });
});
const form = document.getElementById('application-form');
form.addEventListener('submit', async e => {
  e.preventDefault();
  window.pressed && window.pressed('');
  document.querySelectorAll('.helper-text--error').forEach(n => n.remove());
  if (LATER) document.getElementById('w-' + LATER).hidden = false;
  let bad = 0; const sent = {};
  document.querySelectorAll('.input,.select__input').forEach(i => {
    const wrap = i.closest('.field-wrapper'); if (wrap.hidden) return;
    const v = i.classList.contains('select__input') ? (wrap.querySelector('.select__single-value')?.textContent || '') : i.value.trim();
    sent[i.id] = v;
    if (i.getAttribute('aria-required') === 'true' && !v) { bad++; i.setAttribute('aria-invalid', String(MODE !== 'plain-error'));
      const p = document.createElement('p'); p.id = i.id + '-error'; p.className = 'helper-text helper-text--error'; p.textContent = REQ;
      wrap.firstElementChild.append(p); }
  });
  if (!document.getElementById('resume').files.length) { bad++; const p = document.createElement('p'); p.className = 'helper-text--error'; p.textContent = 'Resume/CV is required.'; document.getElementById('resume').parentElement.append(p); }
  if (bad) return;
  try {
    const r = await fetch(SEND, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(sent)});
    if (!r.ok) { const p = document.createElement('p'); p.textContent = 'There was a problem. All required fields must be complete.'; form.append(p); return; }
    document.getElementById('root').innerHTML = THANKS;
  } catch (err) { const p = document.createElement('p'); p.className = 'helper-text--error'; p.textContent = 'Something went wrong. Please try again. Required connection missing.'; form.append(p); }
});
"""

FIELDS = (text("first_name", "First Name") + text("last_name", "Last Name") + text("email", "Email") + text("phone", "Phone", kind="tel")
          + '<div class="file-upload"><div id="upload-label-resume">Resume/CV<span>*</span></div><label class="visually-hidden" for="resume">Attach</label><input id="resume" type="file" accept=".pdf,.doc,.docx"></div>'
          + dropdown("question_101", RELATIVES) + text("question_102", "Current Employer") + text("question_103", "Current Location")
          + text("question_104", "Current Annual Compensation (INR)") + text("question_105", "Notice Period (in days)") + text("question_106", "Expected Annual Compensation (INR)")
          + dropdown("question_107", OFFERS) + text("question_108", ROTATION) + dropdown("question_109", HYBRID)
          + dropdown("question_110", SKILL, ("Terraform", "Kubernetes", "Jenkins")) + text("question_111", "LinkedIn Profile", required=False))


def page_html(*, fields=FIELDS, required="This field is required.", thanks="<h1>Thank you for applying.</h1><p>Your application has been received.</p>",
              later="", mode=""):
    js = SCRIPT % {k: json.dumps(v) for k, v in {"required": required, "send": SEND, "thanks": thanks, "later": later, "mode": mode}.items()}
    return (f'<!doctype html><html lang="en"><head><title>Job Application for {TITLE} at {COMPANY}</title></head><body><div id="root"><main>'
            f'<div class="job__header"><h1>{TITLE}</h1><div class="job__location">Pune, Maharashtra, India</div></div><p>{COMPANY} is hiring a DevOps engineer.</p>'
            f'<div class="application--container"><h2>Apply for this job</h2><p>* indicates a required field</p><form id="application-form" novalidate>{fields}'
            f'<div class="application--submit"><button type="submit" class="btn btn--pill">Submit application</button></div></form></div></main></div><script>{js}</script></body></html>')


class Employer:
    """The employer's server: serves the form and records every application that reaches it."""

    def __init__(self, browser, html, *, reply=200, on_press=None):
        self.received, self.presses, self.reply = [], 0, reply
        self.ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        self.ctx.set_default_timeout(8000)
        self.on_press = on_press

        def pressed(_):
            self.presses += 1
            if self.on_press:
                self.on_press()
        self.ctx.expose_function("pressed", pressed)

        def route(r):
            url = r.request.url
            if url.startswith(SHORT):
                # Playwright does not route the target of a real redirect, so the short link forwards by script.
                return r.fulfill(status=200, content_type="text/html", body=f"<script>location.replace({json.dumps(FORM + '?gh_src=ab12cd34teu')})</script>")
            if r.request.method == "POST" and url.startswith(SEND):
                self.received.append(json.loads(r.request.post_data or "{}"))
                return r.abort("connectionreset") if self.reply == "reset" else r.fulfill(status=self.reply, content_type="application/json", body="{}")
            if url.startswith(FORM):
                return r.fulfill(status=200, content_type="text/html", body=html)
            return r.abort()
        self.ctx.route("**/*", route)


class Owner(threading.Thread):
    """The owner's phone. script(row, n) -> the answer now, or None to keep looking. n: how often this request was seen."""

    def __init__(self, script):
        super().__init__(daemon=True)
        self.script, self.seen, self.replies, self.done, self.error = script, {}, [], threading.Event(), None

    def run(self):
        try:
            while not self.done.is_set():
                with attention._db() as c:
                    rows = [dict(r) for r in c.execute("SELECT * FROM attention WHERE kind='question' ORDER BY id")]
                for row in rows:
                    entry = self.seen.setdefault(row["id"], {"row": row, "looks": 0, "answered": False})
                    entry["looks"] += 1
                    if entry["answered"]:
                        continue
                    said = self.script(row, entry["looks"])
                    if said is not None:
                        entry["answered"] = True
                        self.replies.append((row["reason"].split(" Options: ")[0], said, attention.answer_or_remember(row["id"], said)))
                self.done.wait(0.1)
        except Exception as e:  # noqa: BLE001
            self.error = e

    def asked(self, question):
        return [e["row"] for e in self.seen.values() if question[:40] in e["row"]["reason"]]


def answer_for(row):
    return next((a for q, a in ANSWERS.items() if row["reason"].startswith(q[:40])), None)


PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "experience_years": "2", "work_authorization": "Yes",
                  "requires_sponsorship": "No", "willing_to_relocate": "Yes", "headline": "DevOps Engineer", "linkedin": "https://linkedin.com/in/asha",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": "2024"},
                  "work_modes": ["hybrid", "onsite", "remote"]},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 900000, "current_ctc_inr": 600000, "notice_period_days": 30},
    "search": {"skills": ["Kubernetes", "AWS"]},
    "human_help": {"enabled": True, "wait_minutes": 15, "question_grace_seconds": 0},
    "autopilot": {"career_apply": True, "career_apply_max_per_run": 10, "career_apply_max_per_day": 50},
    "limits": {"max_applies_per_day_total": 50, "delay_between_jobs_sec": 0},
}


@pytest.fixture
def world(monkeypatch, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    profile = json.loads(json.dumps(PROFILE))
    profile["applicant"]["resume_path"] = str(pdf)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "live_apply_allowed", lambda p: (True, ""))
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "")
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "push", lambda *a, **k: False)
    monkeypatch.setattr(sa, "_OWNER_WAIT_USED", 0.0)
    monkeypatch.setenv("JOBHUB_RUN_ID", "r1")
    monkeypatch.setattr(form_qa, "greenhouse_board_name", lambda *a, **k: "")
    monkeypatch.setattr(attention, "MIN_ANSWER_SEC", 1.0)
    monkeypatch.setattr(cb, "OWNER_FILL_SEC", 1)
    profile["_shots"] = tmp_path / "shots"
    form_qa.remember(HYBRID, "Yes", COMPANY, location="Pune, Maharashtra, India")
    return profile


def add_job(jid=1, url=SHORT, source="career", **over):
    now = core.now_iso()
    row = {"title": TITLE, "company": COMPANY, "location": "Pune, Maharashtra, India", **over}
    with core.db() as db:
        db.execute("INSERT INTO jobs(id,source,ext_id,url,apply_url,title,company,location,score,status,reason,found_at,updated_at) VALUES(?,?,?,?,'',?,?,?,80,'scored','',?,?)",
                   (jid, source, str(jid), url, row["title"], row["company"], row["location"], now, now))
    return jid


def queue(jid=1, url=SHORT, method="career"):
    batch, now = uuid.uuid4().hex, core.now_iso()
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) VALUES(?,?,'r1',?,?,0,'queued','scored',?,?,'{}')",
                   (batch, jid, method, url, now, now))
    return batch


def runner(profile, employer):
    """What BrowserExecutor does for one career job, on the test's browser."""
    def execute(job, method, dry):
        facts = ca.facts(profile, "Worked at Beta Corp on Kubernetes")
        where = {"company": job["company"], "location": job["location"]}
        facts["qa"], facts["qa_context"] = form_qa.answers(**where), form_qa.answer_contexts(**where)
        return ca.apply_one(employer.ctx, job, facts, dry, ca.make_asker(facts, job), shot_dir=profile["_shots"], step_pause_ms=50,
                            ask_user=ca.make_user_asker(profile, job), platform=method)
    return execute


def apply(profile, employer, script, jid=1, url=SHORT):  # noqa: A001
    owner = Owner(script)
    owner.start()
    try:
        out = sa.run(queue(jid, url), profile=profile, execute=runner(profile, employer), emit=lambda *a, **k: None)
    finally:
        owner.done.set()
        owner.join(5)
    assert owner.error is None, owner.error
    with core.db() as db:
        row = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,)).fetchone()
    result = json.loads(row["result"])
    print("RESULT", json.dumps({k: v for k, v in result.items() if k not in ("screenshot", "after_submit_screenshot")}, indent=1)[:3500])
    print("OWNER", owner.replies, "PRESSES", employer.presses, "RECEIVED", employer.received, "SUMMARY", out["applied"], out["needs_review"])
    return result, row["state"], owner


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


# ------------------------------------------------------------------------------------------------ the incident itself
def test_the_incident(browser, world):
    """One question answered late, the others while the form waits: all four reach the form, one Submit, confirmed."""
    world["human_help"]["wait_minutes"] = 0.1  # 6 s stand for the 15 minutes
    employer = Employer(browser, page_html())
    add_job()

    def script(row, n):
        if row["reason"].startswith(OFFERS[:20]):  # tapped 0.4 s after its deadline
            return ANSWERS[OFFERS] if time.time() > row["expires"] + 0.4 else None
        return answer_for(row) if n > 15 else None
    result, state, owner = apply(world, employer, script)
    assert state == "applied" and result["submission_confirmed"] is True
    assert employer.presses == 1 and len(employer.received) == 1
    sent = employer.received[0]
    assert (sent["question_101"], sent["question_107"], sent["question_108"], sent["question_110"]) == ("No", "No", "26", "Terraform")
    assert all(len(owner.asked(q)) == 1 for q in ANSWERS)  # nothing is asked twice


def test_the_incident_without_two_answers(browser, world):
    """The owner answers only two: Submit is not pressed, and the result names the two open questions."""
    world["human_help"]["wait_minutes"] = 0.08
    employer = Employer(browser, page_html())
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: None if row["reason"].startswith((RELATIVES[:20], OFFERS[:20])) else answer_for(row))
    assert employer.presses == 0 and employer.received == [] and result["submission_attempted"] is False
    assert state in ("requires_input", "needs_review") and result["status"] == "unresolved"
    assert {f["label"].strip(" *") for f in result["missing_fields"]} == {RELATIVES, OFFERS} and len(result["field_failures"]) == 2
    assert all(len(owner.asked(q)) == 1 for q in ANSWERS)
    # Both answers arrive now: the job is opened again, and only the form still decides.
    for q in (RELATIVES, OFFERS):
        form_qa.remember(q, "No", COMPANY, location="Pune, Maharashtra, India")
    assert sa.requeue_answered_jobs() == [1]


# ------------------------------------------------------------------------------------------------ when answers arrive
def test_answers_in_the_last_second(browser, world):
    world["human_help"]["wait_minutes"] = 0.1
    employer = Employer(browser, page_html())
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row) if row["expires"] - time.time() < 0.35 else None)
    assert state == "applied" and employer.presses == 1 and employer.received[0]["question_107"] == "No"
    assert all(len(owner.asked(q)) == 1 for q in ANSWERS)
    assert all(r["closed"] or r.get("continues") for _, _, r in owner.replies)


@pytest.mark.parametrize("label,wanted", [
    (RELATIVES, None), ("Any first-degree relative employed here?", None), ("Do any family members work at our university?", None),
    ("To what degree are you comfortable with on-call work?", None), ("Which degree of travel is acceptable?", None),
    ("Degree", "degree"), ("Course name", "degree"), ("Family name", "last"), ("Do you have a degree in computer science?", "degree")])
def test_a_question_about_relatives_is_not_the_candidates_education(label, wanted):
    """"First degree relatives" was read as the education degree, and "B.Tech" was typed into it."""
    from career_apply_fields import intent
    assert intent({"kind": "text", "type": "text", "label": label, "name": "", "id": ""}) == wanted


def test_the_same_form_on_a_site_without_its_own_adapter(browser, world, monkeypatch):
    import ats
    monkeypatch.setattr(ats, "prepare", lambda *a, **k: [])
    employer = Employer(browser, page_html())
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row))
    assert state == "applied" and employer.presses == 1 and employer.received[0]["question_107"] == "No"


@pytest.mark.parametrize("greenhouse", [True, False])
def test_all_answers_just_after_the_deadline(browser, world, greenhouse, monkeypatch):
    """The owner taps while the form is still open but his time is over: the form still takes the answers."""
    if not greenhouse:
        import ats
        monkeypatch.setattr(ats, "prepare", lambda *a, **k: [])
    world["human_help"]["wait_minutes"] = 0.08
    employer = Employer(browser, page_html())
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row) if row["status"] == "expired" or time.time() > row["expires"] else None)
    told = [r for _, _, r in owner.replies]
    if state != "applied":  # too late for this form: then nothing was sent, and the job is opened again
        assert employer.presses == 0 and result["submission_attempted"] is False
        assert sa.requeue_answered_jobs() == [1], result
    else:
        assert employer.presses == 1 and employer.received[0]["question_101"] == "No"
    assert told and all(r["saved_for_next_time"] for r in told)


def test_an_answer_saved_while_the_attempt_ends_still_reopens_the_job(world):
    """It came after the form's last look at the saved answers, so the attempt never used it."""
    add_job()
    job = {"id": 1, "url": FORM, "title": TITLE, "company": COMPANY, "location": "Pune, Maharashtra, India"}
    result = {"status": "unresolved", "reason_code": "input_required", "submission_attempted": False, "answers_read_at": core.now_iso(),
              "missing_fields": [{"label": OFFERS, "kind": "select", "options": ["Yes", "No"]}]}
    form_qa.remember(OFFERS, "No", COMPANY, location=job["location"])
    sa.stamp_answers(job, result, False)
    assert not result.get("answers_sig")
    old = {**result, "answers_read_at": "2099-01-01T00:00:00+00:00"}  # read after the answer was saved: it was used
    sa.stamp_answers(job, old, False)
    assert old["answers_sig"]


def test_an_answer_during_the_press_changes_nothing(browser, world):
    employer = Employer(browser, page_html())
    add_job()
    late = []

    def tap_again():
        with attention._db() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM attention WHERE kind='question'")]
        late.extend(attention.answer_or_remember(i, "Yes") for i in ids)
    employer.on_press = tap_again
    result, state, _ = apply(world, employer, lambda row, n: answer_for(row))
    assert state == "applied" and employer.presses == 1 and employer.received[0]["question_101"] == "No"
    assert late and all(r.get("already_answered") and not r["closed"] for r in late)
    assert form_qa.answers(COMPANY, location="Pune, Maharashtra, India")[form_qa.answer_key(RELATIVES)] == "No"


def test_the_browser_closes_while_the_owner_answers(browser, world, monkeypatch):
    real, first = attention.ask_values, Employer(browser, page_html())

    def closes(*a, **k):
        got = real(*a, **k)
        first.ctx.close()
        return got
    monkeypatch.setattr(attention, "ask_values", closes)
    add_job()
    result, state, _ = apply(world, first, lambda row, n: answer_for(row))
    assert first.presses == 0 and result["submission_attempted"] is False and state == "retryable"
    monkeypatch.setattr(attention, "ask_values", real)
    second = Employer(browser, page_html())
    result, state, owner = apply(world, second, lambda row, n: None)
    assert state == "applied" and second.received[0]["question_107"] == "No" and second.presses == 1


def test_an_answer_that_is_not_an_option(browser, world):
    """It is refused at once and the question stays open for a right answer."""
    world["human_help"]["wait_minutes"] = 0.3
    employer = Employer(browser, page_html())
    add_job()
    owner_says = {}

    def script(row, n):
        if row["reason"].startswith(OFFERS[:20]):
            if not owner_says:
                owner_says.update(attention.answer_or_remember(row["id"], "Perhaps"))
                return None
            return "No" if n > 12 else None
        return answer_for(row)
    result, state, owner = apply(world, employer, script)
    assert owner_says.get("invalid") and not owner_says["closed"]
    assert state == "applied" and employer.received[0]["question_107"] == "No"


# ------------------------------------------------------------------------------------------------ after Submit
VISA = "Which of our products have you used before?"
WITH_LATER = FIELDS + dropdown("question_120", VISA, ("Ledger One", "None of them"), hidden=True)


@pytest.mark.parametrize("message,mode", [
    ("This field is required.", ""), ("This field is required.", "plain-error"), ("Dieses Feld muss ausgefüllt werden.", "plain-error"),
    ("Ce champ est obligatoire.", "plain-error"), ("यह फ़ील्ड आवश्यक है।", "plain-error"), ("Это поле обязательно для заполнения.", "plain-error"),
    ("هذا الحقل مطلوب", ""), ("Campo richiesto", "plain-error")])
def test_a_required_question_that_only_appears_after_submit(browser, world, message, mode):
    """Nothing was sent: the owner is asked, the field is filled and the form is submitted once more."""
    employer = Employer(browser, page_html(fields=WITH_LATER, later="question_120", required=message, mode=mode))
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: "None of them" if row["reason"].startswith(VISA[:20]) else answer_for(row))
    assert state == "applied" and employer.presses == 2 and len(employer.received) == 1
    assert employer.received[0]["question_120"] == "None of them"


def test_that_question_unanswered(browser, world):
    world["human_help"]["wait_minutes"] = 0.08
    employer = Employer(browser, page_html(fields=WITH_LATER, later="question_120"))
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row))
    assert employer.presses == 1 and employer.received == [] and result["submission_attempted"] is False
    assert state == "requires_input" and [f["label"].strip(" *") for f in result["missing_fields"]] == [VISA]


UNMARKED = "Which of our products did you use before?"


@pytest.mark.parametrize("message", ["Dieses Feld muss ausgefüllt werden.", "यह फ़ील्ड आवश्यक है।", "Это поле обязательно для заполнения."])
def test_a_required_question_the_form_does_not_mark(browser, world, message):
    """The site names the field only after Submit, in its own language, on a field without a required mark."""
    plain = text("question_130", UNMARKED, required=False).replace('aria-required="false"', 'data-needed="1"')
    html = page_html(fields=FIELDS + plain, required=message, mode="plain-error").replace("i.getAttribute('aria-required') === 'true'", "(i.dataset.needed || i.getAttribute('aria-required') === 'true')")
    employer = Employer(browser, html)
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: "Ledger One" if row["reason"].startswith(UNMARKED[:20]) else answer_for(row))
    assert state == "applied" and employer.presses == 2 and len(employer.received) == 1
    assert employer.received[0]["question_130"] == "Ledger One"


@pytest.fixture
def socket_server():
    """The smallest WebSocket server: accepts the connection and counts the frames it gets."""
    import base64
    import hashlib
    import re
    import socketserver
    frames = []

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            head = ""
            while "\r\n\r\n" not in head:
                head += self.request.recv(4096).decode()
            key = re.search(r"Sec-WebSocket-Key: (\S+)", head, re.I)[1]
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.request.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
            while data := self.request.recv(4096):
                frames.append(len(data))
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"ws://127.0.0.1:{server.server_address[1]}/live", frames
    server.shutdown()


def test_a_form_that_sends_over_an_open_socket_is_not_pressed_again(browser, world, socket_server):
    """No request is visible, but a socket carried something away at Submit: that may have been the application."""
    url, frames = socket_server
    html = page_html(fields=WITH_LATER, later="question_120").replace("const form =", f"const line = new WebSocket('{url}'); const form =")
    employer = Employer(browser, html.replace("if (bad) return;", "if (bad) { line.send('application'); return; }"))
    employer.ctx.grant_permissions(["local-network-access"])  # the socket server runs on this machine
    add_job()
    result, state, _ = apply(world, employer, lambda row, n: answer_for(row))
    assert frames[0] == 17  # the socket really carried it: "application" in one masked frame
    assert employer.presses == 1 and state == "form_unconfirmed" and result["maybe_sent"] is True and not sa.likely_not_sent(result)


@pytest.mark.parametrize("thanks", [
    "<h1>What happens next</h1><p>We look at every profile. Required documents are collected at the interview.</p>",
    "<h1>All done</h1><p>* Required for tax purposes: please select a time slot by mail.</p><form><label for=n>Anything to add? *</label><input id=n required><button>Send feedback</button></form>",
])
def test_accepted_with_the_word_required_on_the_next_page(browser, world, thanks):
    employer = Employer(browser, page_html(thanks=thanks))
    add_job()
    result, state, _ = apply(world, employer, lambda row, n: answer_for(row))
    assert employer.presses == 1 and len(employer.received) == 1
    assert state == "form_unconfirmed" and result["submission_attempted"] is True
    assert not sa.likely_not_sent(result)  # the owner must not be told that nothing went out


@pytest.mark.parametrize("reply", ["reset", 500, 302, 403])
def test_a_failed_request_stays_unconfirmed(browser, world, reply):
    employer = Employer(browser, page_html(), reply=reply)
    add_job()
    result, state, _ = apply(world, employer, lambda row, n: answer_for(row))
    assert employer.presses == 1 and len(employer.received) == 1
    assert state == "form_unconfirmed" and result["submission_attempted"] is True
    assert not sa.likely_not_sent(result)


def test_stop_after_a_refused_press(browser, world, tmp_path):
    employer = Employer(browser, page_html(fields=WITH_LATER, later="question_120"))
    employer.on_press = lambda: ((tmp_path / "data").mkdir(exist_ok=True), (tmp_path / "data" / "STOP").write_text("x"))
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row))
    assert employer.presses == 1 and employer.received == [] and not owner.asked(VISA)


def test_accepted_with_a_new_required_question_beside_the_form(browser, world):
    """The server took the application; a survey question now stands next to the still filled form. Never a second press."""
    html = page_html(fields=WITH_LATER).replace("document.getElementById('root').innerHTML = THANKS", "document.getElementById('w-question_120').hidden = false")
    employer = Employer(browser, html)
    add_job()
    result, state, owner = apply(world, employer, lambda row, n: answer_for(row))
    assert employer.presses == 1 and len(employer.received) == 1 and state == "form_unconfirmed" and result["maybe_sent"] is True


def test_the_server_refuses_and_the_page_asks_one_more_question(browser, world):
    """HTTP 422 is the server's own "not accepted": the new question is answered and the form goes out once more."""
    html = page_html(fields=WITH_LATER).replace("if (!r.ok) {", "if (!r.ok) { document.getElementById('w-question_120').hidden = false;")
    employer = Employer(browser, html, reply=422)

    def script(row, n):
        if row["reason"].startswith(VISA[:20]):
            employer.reply = 200
            return "Ledger One"
        return answer_for(row)
    add_job()
    result, state, owner = apply(world, employer, script)
    assert state == "applied" and employer.presses == 2 and [r.get("question_120") for r in employer.received] == [None, "Ledger One"]


# ------------------------------------------------------------------------------------------------ two phones, two boards
def test_two_phones_answer_at_the_same_moment(world):
    """One answer wins: the form, the saved answer and what each phone is told all agree."""
    where = {"location": "Pune, Maharashtra, India"}
    for i in range(12):
        question = f"Would you travel to customer site number {i} every week?"
        with attention.question_meta(key=question, choices=["Yes", "No"]):
            rid = attention.request("question", COMPANY, FORM, question + " Options: Yes / No", f"{TITLE} @ {COMPANY}", world, location=where["location"])
        gate, told = threading.Barrier(2), {}

        def tap(value, rid=rid, gate=gate, told=told):
            gate.wait()
            told[value] = attention.answer_or_remember(rid, value)
        phones = [threading.Thread(target=tap, args=(v,)) for v in ("Yes", "No")]
        [t.start() for t in phones]
        [t.join() for t in phones]
        got = attention.wait_value(rid, sleep=lambda s: None)
        saved = form_qa.answers(COMPANY, **where).get(form_qa.answer_key(question))
        assert [v for v, r in told.items() if r["closed"]] == [got] and saved == got, (i, told, got, saved)
        assert [r.get("already_answered") for v, r in told.items() if v != got] == [True]


@pytest.mark.parametrize("round_", range(6))
def test_a_linkedin_posting_that_leads_to_the_form_another_lane_just_opened(world, monkeypatch, round_):
    """LinkedIn only shows where it leads after its page was opened. By then another lane may be on that form."""
    import career_resolve
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, link, detail=None: FORM)
    monkeypatch.setattr(autopilot, "block_platform", lambda *a, **k: None)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda *a, **k: "")
    linkedin = "https://www.linkedin.com/jobs/view/4300000001/"
    add_job(1, linkedin, "linkedin", title="Platform role", location="India")
    add_job(2, SHORT, "indeed", title="DevOps Engineer, Ledger (Pune)", location="Remote")
    batches, gate, sent, out = {1: queue(1, linkedin, "linkedin"), 2: queue(2, SHORT)}, threading.Barrier(2), [], {}

    def execute(job, method, dry):
        if method == "linkedin":
            gate.wait(10)
            return {"status": "no_form", "reason_code": "external_route", "external_url": FORM, "external_evidence": "explicit_apply_link",
                    "reason": "Apply on the company site", "submission_attempted": False, "submission_confirmed": False}
        if job["id"] == 2:
            gate.wait(10)
            time.sleep(0.02 * round_)
        blocked = sa.reserve_redirect(job, FORM, dry=False)
        if blocked:
            return blocked
        time.sleep(0.2)
        sent.append(job["id"])
        return {"status": "applied", "reason": "ok", "submission_attempted": True, "submission_confirmed": True, "filled": 9, "verified_url": FORM}
    lanes = [threading.Thread(target=lambda j=j: out.update({j: sa.run(batches[j], profile=world, execute=execute, emit=lambda *a, **k: None, session_ok=lambda *a: True)}))
             for j in (1, 2)]
    [t.start() for t in lanes]
    [t.join() for t in lanes]
    assert len(sent) == 1 and len(out) == 2, out
    with core.db() as db:
        lost = json.loads(db.execute("SELECT result FROM application_tasks WHERE job_id<>? ORDER BY id DESC", (sent[0],)).fetchone()[0])
    assert lost["submission_attempted"] is False and lost["blocking_job_id"] == sent[0] and lost["state"] == "cancelled"


def test_linkedin_and_indeed_rows_of_one_vacancy_at_the_same_moment(world):
    """Both boards lead to one Greenhouse form, and two lanes start together: one form is opened and sent."""
    add_job(1, "https://www.linkedin.com/jobs/view/4300000001/", "linkedin", title="DevOps Engineer - Ledger", location="Pune Division, Maharashtra, India")
    add_job(2, "https://in.indeed.com/viewjob?jk=0123456789abcdef", "indeed", title="DevOps Engineer, Ledger (Pune)", location="Remote")
    sent, gate, lock = [], threading.Barrier(2), threading.Lock()
    batches = {1: queue(1, SHORT), 2: queue(2, FORM)}
    out = {}

    def execute(job, method, dry):
        gate_wait()
        blocked = sa.reserve_redirect(job, FORM + "?gh_src=x", dry=False)
        if blocked:
            return blocked
        time.sleep(0.3)
        with lock:
            sent.append(job["id"])
        return {"status": "applied", "reason": "ok", "submission_attempted": True, "submission_confirmed": True, "filled": 9, "verified_url": FORM}

    def gate_wait():
        try:
            gate.wait(3)
        except threading.BrokenBarrierError:
            pass

    def lane(jid):
        out[jid] = sa.run(batches[jid], profile=world, execute=execute, emit=lambda *a, **k: None, session_ok=lambda *a: True)
    lanes = [threading.Thread(target=lane, args=(j,)) for j in (1, 2)]
    [t.start() for t in lanes]
    [t.join() for t in lanes]
    assert len(sent) == 1 and len(out) == 2, out
    with core.db() as db:
        rows = [(r["job_id"], r["state"], json.loads(r["result"])) for r in db.execute("SELECT * FROM application_tasks ORDER BY id")]
    states = sorted(s for _, s, _ in rows)
    assert states == ["applied", "cancelled"], rows
    other = next(r for _, s, r in rows if s == "cancelled")
    assert other["submission_attempted"] is False and other["blocking_job_id"] == sent[0]
