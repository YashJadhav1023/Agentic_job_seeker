"""A required field must never be submitted blank (live incident, 30 Dec 2026, a new-style Greenhouse form).

The owner answered two Yes/No dropdowns on the phone while the form was open; both were still "Select..." when Submit
was pressed, the page answered "This field is required." and the job ended as "submitted, no confirmation".
Synthetic pages only: the markup follows the new Greenhouse job board (react-select dropdowns, red messages after Submit).
"""
from __future__ import annotations

import functools
import json
import threading
import time

import pytest

import attention
import career_apply as ca
import career_apply_browser as cb
import core
import form_qa
import notify
import selected_apply
from conftest import launch_chromium

GH_URL = "https://job-boards.eu.greenhouse.io/acme/jobs/9001"
JOB = {"id": 41, "url": GH_URL, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}
RELATIVES = "Do you have any first degree/blood relatives working at Acme?"
OFFERS = "Do you hold any other offers?"
HYBRID = "Are you comfortable working in a hybrid mode?"
MONTHS = "Total relevant experience (in Months)"
SKILL = "Relevant Skill related to the Job?"
OWNER = {RELATIVES: "No", OFFERS: "No", MONTHS: "40", SKILL: "Kubernetes"}
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.invalid", "phone": "+919876543210",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}},
    "human_help": {"enabled": True, "wait_minutes": 1, "question_grace_seconds": 0, "question_queue_seconds": 5},
}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for mod in (ca, cb):
        monkeypatch.setattr(mod, "ROOT", tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1500)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)
    monkeypatch.setattr(form_qa, "greenhouse_board_name", lambda *a, **k: "")
    monkeypatch.setattr(attention, "QUEUE_POLL_SEC", 0.05)
    monkeypatch.setattr(attention, "wait_value", functools.partial(attention.wait_value, poll=0.1))


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


# ------------------------------------------------------------------ the page
def select(fid, label, options=("Yes", "No"), required=True):
    return {"id": fid, "label": label, "options": list(options), "required": required, "type": "select"}


def text(fid, label, required=True):
    return {"id": fid, "label": label, "required": required, "type": "text"}


FIELDS = [text("first_name", "First Name"), text("last_name", "Last Name"), text("email", "Email"),
          select("question_1", RELATIVES), text("question_2", "Current Employer"), select("question_3", OFFERS),
          text("question_4", MONTHS), select("question_5", HYBRID), text("question_6", SKILL),
          text("question_7", "LinkedIn Profile", required=False)]

PAGE = """<!doctype html><html><head><title>DevOps Engineer at Acme</title><style>
.select__menu{border:1px solid #999} .select__option{padding:4px} .req{opacity:0;pointer-events:none;position:absolute;bottom:0;width:100%}
.select-shell{position:relative} input{min-width:80px}</style></head><body>
<h1>DevOps Engineer</h1><p>Acme, Pune, India</p>
<div id="app"><form id="application-form" class="application--form" novalidate>
<div id="fields"></div>
<div role="group" aria-labelledby="upload-label-resume" aria-required="true"><div id="upload-label-resume">Resume/CV*</div>
 <label for="resume">Attach</label><input id="resume" type="file"></div>
<button type="submit" class="btn">Submit application</button></form></div>
<script>
const FIELDS = __FIELDS__, OPT = __OPT__;
const state = Object.fromEntries(FIELDS.map(f => [f.id, {value: '', error: '', open: false}]));
window.__state = state; window.__submits = 0;
const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
// Like React: the field's own nodes stay, only what changed inside them is replaced.
function render(f) {
  const s = state[f.id], box = document.getElementById('box-' + f.id);
  box.querySelector('.helper-text').textContent = s.error;
  const inp = document.getElementById(f.id);
  inp.setAttribute('aria-invalid', s.error ? 'true' : 'false');
  if (f.type !== 'select') return;
  inp.setAttribute('aria-expanded', String(s.open));
  box.querySelector('.slot').innerHTML = s.value ? '<div class="select__single-value">' + esc(s.value) + '</div>'
    : '<div class="select__placeholder">Select...</div>';
  box.querySelector('.menu-slot').innerHTML = !s.open ? '' : '<div class="select__menu"><div class="select__menu-list" role="listbox" id="react-select-'
    + f.id + '-listbox">' + f.options.map((o, i) => '<div class="select__option" role="option" id="' + f.id + '-o' + i + '">' + esc(o) + '</div>').join('') + '</div></div>';
  box.querySelector('.req-slot').innerHTML = f.required && !s.value ? '<input class="req" required tabindex="-1" aria-hidden="true">' : '';
  f.options.forEach((o, i) => { const n = document.getElementById(f.id + '-o' + i); if (n) n.onclick = () => {
    if (OPT.lose === f.id && !window.__lost) { window.__lost = true; s.open = false; render(f); return; }
    s.value = o; s.open = false; s.error = ''; render(f); }; });
}
function mount(f) {
  const div = document.createElement('div'); div.id = 'box-' + f.id; div.className = 'field-wrapper';
  const star = f.required ? '<span aria-hidden="true">*</span>' : '', req = OPT.unmarked === f.id ? '' : ' aria-required="' + f.required + '"';
  div.innerHTML = f.type === 'select'
    ? '<div class="select"><div class="select__container"><label id="' + f.id + '-label" for="' + f.id + '" class="label select__label">' + esc(f.label)
      + (OPT.unmarked === f.id ? '' : star) + '</label><div class="select-shell"><div class="select__control"><div class="select__value-container"><div class="slot"></div>'
      + '<div class="select__input-container"><input class="select__input" id="' + f.id + '" type="text" role="combobox" aria-autocomplete="list" aria-haspopup="true"'
      + ' aria-labelledby="' + f.id + '-label" aria-errormessage="' + f.id + '-error"' + req + '></div></div></div><div class="menu-slot"></div><div class="req-slot"></div></div>'
      + '<p class="helper-text helper-text--error" id="' + f.id + '-error"></p></div></div>'
    : '<div class="text-input-wrapper"><div class="input-wrapper"><label id="' + f.id + '-label" for="' + f.id + '" class="label">' + esc(f.label)
      + (OPT.unmarked === f.id ? '' : star) + '</label><input class="input" id="' + f.id + '" type="text" aria-label="' + esc(f.label) + '"' + req + '></div><p class="helper-text helper-text--error" id="'
      + f.id + '-error"></p></div>';
  document.getElementById('fields').appendChild(div);
  const inp = document.getElementById(f.id), s = state[f.id];
  if (f.type === 'select') {
    const open = v => { if (s.open !== v) { s.open = v; render(f); } };
    div.querySelector('.select__control').onmousedown = () => open(true);
    inp.addEventListener('keydown', e => { if (e.key === 'ArrowDown') open(true); if (e.key === 'Escape') open(false); });
    inp.addEventListener('blur', () => setTimeout(() => open(false), 150));
  } else inp.addEventListener('input', () => { s.value = inp.value; s.error = ''; render(f); });
  render(f);
}
FIELDS.forEach(mount);
document.getElementById('application-form').addEventListener('submit', async e => {
  e.preventDefault(); window.__submits++;
  let bad = false;
  for (const f of FIELDS) { const s = state[f.id];
    s.error = f.required && !s.value ? 'This field is required.' : OPT.refuse && OPT.refuse[f.id] && s.value !== OPT.refuse[f.id] ? 'This value is invalid.' : '';
    bad = bad || !!s.error; render(f); }
  if (bad && !OPT.sendAnyway) return;
  const r = await fetch('/__event/submit', {method: 'POST', body: JSON.stringify(Object.fromEntries(FIELDS.map(f => [f.id, state[f.id].value])))});
  if (r.status >= 400) { const f = FIELDS.find(f => f.id === OPT.serverField); state[f.id].error = 'This field is required.'; render(f); return; }
  if (OPT.wipe) FIELDS.forEach(f => { state[f.id].value = ''; state[f.id].error = f.required ? 'This field is required.' : ''; if (f.type !== 'select') document.getElementById(f.id).value = ''; render(f); });
  if (OPT.silent || OPT.wipe || bad) return;
  document.getElementById('app').innerHTML = '<h2>Thank you for applying.</h2><p>Your application has been received.</p>';
});
</script></body></html>"""


def page_html(fields=FIELDS, **opt):
    return PAGE.replace("__FIELDS__", json.dumps(fields)).replace("__OPT__", json.dumps(opt))


def facts(tmp_path, **qa):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic")
    profile = {**PROFILE, "applicant": {**PROFILE["applicant"], "resume_path": str(pdf)}}
    F = ca.facts(profile, "")
    F["qa"] = {form_qa.answer_key(k): v for k, v in {HYBRID: "Yes", "Current Employer": "Northwind", **qa}.items()}
    return F


class Owner(threading.Thread):
    """The owner's phone: sees open questions and answers them. replies: question -> answer; None = no reply."""

    def __init__(self, replies, delay=0.0, act=None):
        super().__init__(daemon=True)
        self.replies, self.delay, self.act = replies, delay, act
        self.asked, self.most_open, self.done = [], 0, threading.Event()

    def run(self):
        seen = set()
        while not self.done.wait(0.05):
            rows = [r for r in attention.pending() if r["kind"] == "question"]
            self.most_open = max(self.most_open, len(rows))
            for r in reversed(rows):
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                self.asked.append(r["qkey"].rstrip("*"))
                if self.act:
                    self.act(r)
                    continue
                reply = self.replies.get(r["qkey"].rstrip("*"))
                if reply is not None:
                    self.done.wait(self.delay)
                    self.most_open = max(self.most_open, len(attention.pending()))
                    attention.answer_or_remember(r["id"], reply)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.join(5)


def apply(browser, tmp_path, html, F=None, ask=True, job=None, url=GH_URL, status=200, dry=False, **kw):
    """-> result, posted bodies, the page's own state at the end, number of Submit presses the page saw."""
    posted, job = [], dict(job or JOB, url=url)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)

    def route(r):
        if r.request.url.endswith("/__event/submit"):
            posted.append(json.loads(r.request.post_data or "{}"))
            return r.fulfill(status=status, body="{}")
        if r.request.url.split("?")[0] == url:
            return r.fulfill(status=200, content_type="text/html", body=html)
        return r.abort()
    ctx.route("**/*", route)
    kept, new_page = {}, ctx.new_page

    def keep():
        kept["p"] = new_page()
        kept["close"], kept["p"].close = kept["p"].close, lambda *a, **k: None
        return kept["p"]
    ctx.new_page = keep
    try:
        res = ca.apply_one(ctx, job, F or facts(tmp_path), dry, shot_dir=tmp_path / "shots", step_pause_ms=50,
                           ask_user=cb.make_user_asker(PROFILE, job) if ask else None, **kw)
        state = kept["p"].evaluate("() => Object.fromEntries(Object.entries(window.__state || {}).map(([k, v]) => [k, v.value]))")
        presses = kept["p"].evaluate("() => window.__submits || 0")
        print("RESULT", json.dumps(res, default=str), json.dumps(state), presses)
    finally:
        ctx.close()
    return res, posted, state, presses


# ------------------------------------------------------------------ the incident
def test_answers_given_on_the_phone_reach_the_dropdowns(browser, tmp_path):
    with Owner(OWNER, delay=1.5) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html())
    assert state["question_1"] == "No" and state["question_3"] == "No", (res, state)
    assert res["status"] == "applied" and len(posted) == 1 and presses == 1, (res, posted)
    assert posted[0]["question_4"] == "40" and posted[0]["question_5"] == "Yes", posted
    assert sorted(owner.asked) == sorted(OWNER), owner.asked
    assert owner.most_open == 4, "the questions of one page are asked together"


def test_two_dropdowns_and_a_text_answered_on_the_phone(browser, tmp_path):
    """The incident itself: at most three questions, so the older version asks them all too."""
    with Owner(OWNER) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html(), facts(tmp_path, **{SKILL: "Kubernetes"}))
    assert (state["question_1"], state["question_3"], state["question_5"]) == ("No", "No", "Yes"), (res, state)
    assert res["status"] == "applied" and len(posted) == 1 and presses == 1, (res, posted)
    assert sorted(owner.asked) == sorted([RELATIVES, OFFERS, MONTHS]), owner.asked


ALL = {RELATIVES: "No", OFFERS: "No", MONTHS: "40", SKILL: "Kubernetes"}


def _not_sent(res, posted, *labels):
    assert res["status"] == "unresolved" and res["submission_attempted"] is False and not posted, (res, posted)
    assert sorted(f["label"].split(" | ")[0].rstrip("*") for f in res["missing_fields"]) == sorted(labels), res
    assert len(res["field_failures"]) == len(labels), res


def test_nobody_answers_nothing_is_sent_and_every_question_is_named(browser, tmp_path):
    with Owner({}, act=lambda r: attention.resolve(r["id"], "skipped")) as owner:
        res, posted, _, presses = apply(browser, tmp_path, page_html())
    _not_sent(res, posted, *ALL)
    assert presses == 0 and sorted(owner.asked) == sorted(ALL)


def test_an_answer_given_after_its_request_expired_still_reaches_the_open_form(browser, tmp_path):
    def act(r):
        if r["qkey"].rstrip("*") == OFFERS:
            attention.resolve(r["id"], "expired")
            time.sleep(0.4)
            assert attention.answer_or_remember(r["id"], "No")["saved_for_next_time"]
        else:
            time.sleep(1.2)
            attention.answer_or_remember(r["id"], ALL[r["qkey"].rstrip("*")])
    with Owner({}, act=act) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html())
    assert res["status"] == "applied" and len(posted) == presses == 1 and state["question_3"] == "No", (res, state)
    assert sorted(owner.asked) == sorted(ALL), owner.asked


def test_a_choice_the_page_dropped_is_chosen_again(browser, tmp_path):
    res, posted, state, presses = apply(browser, tmp_path, page_html(lose="question_3"), facts(tmp_path, **ALL), ask=False)
    assert res["status"] == "applied" and state["question_3"] == "No" and len(posted) == presses == 1, (res, state)


def test_a_dropdown_that_never_keeps_the_choice_is_not_submitted_blank(browser, tmp_path):
    html = page_html(lose="question_3").replace("!window.__lost", "true")
    with Owner(ALL):
        res, posted, state, presses = apply(browser, tmp_path, html)
    _not_sent(res, posted, OFFERS)
    assert state["question_3"] == "" and presses == 0 and "did not take your answer" in res["reason"], res


# ------------------------------------------------------------------ after Submit
def test_a_field_the_site_only_calls_required_after_submit_is_asked_and_sent_once(browser, tmp_path):
    with Owner(ALL) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html(unmarked="question_3"), facts(tmp_path, **{
            k: v for k, v in ALL.items() if k != OFFERS}))
    assert owner.asked == [OFFERS] and res["status"] == "applied" and res["refused_submits"] == 1, (res, owner.asked)
    assert presses == 2 and len(posted) == 1 and posted[0]["question_3"] == "No", posted


@pytest.mark.parametrize("url", [GH_URL, "https://careers.example.invalid/jobs/9001"])
def test_a_refused_form_nobody_can_correct_is_not_sent_and_names_the_field(browser, tmp_path, url):
    res, posted, _, presses = apply(browser, tmp_path, page_html(unmarked="question_3"), facts(tmp_path, **{
        k: v for k, v in ALL.items() if k != OFFERS}), ask=False, url=url)
    _not_sent(res, posted, OFFERS)
    assert presses == 1 and selected_apply.result_state(res) == "requires_input", res


def test_a_refused_value_is_not_pressed_again_unchanged(browser, tmp_path):
    res, posted, _, presses = apply(browser, tmp_path, page_html(refuse={"question_4": "12"}), facts(tmp_path, **ALL), ask=False)
    _not_sent(res, posted, MONTHS)
    assert presses == 1 and res["reason_code"] == "input_required", res


def test_the_server_refusing_the_form_is_a_refusal_too(browser, tmp_path):
    res, posted, _, presses = apply(browser, tmp_path, page_html(serverField="question_6"), facts(tmp_path, **ALL), ask=False, status=422)
    assert len(posted) == presses == 1
    _not_sent(res, [], SKILL)


@pytest.mark.parametrize("opt, status", [({"unmarked": "question_3", "sendAnyway": True}, 200), ({"silent": True}, 200), ({"wipe": True}, 200),
                                         ({"serverField": "question_6"}, 500)])
def test_anything_that_may_have_been_sent_stays_unconfirmed_and_is_never_pressed_again(browser, tmp_path, opt, status):
    F = facts(tmp_path, **{k: v for k, v in ALL.items() if k != OFFERS or "unmarked" not in opt})
    res, posted, _, presses = apply(browser, tmp_path, page_html(**opt), F, ask=False, status=status)
    assert res["status"] == "unconfirmed" and res["submission_attempted"] is True and len(posted) == presses == 1, (res, posted)


def test_stop_after_a_refused_submit_presses_nothing_again(browser, tmp_path):
    def act(r):
        (tmp_path / "data" / "STOP").write_text("x")
    with Owner({}, act=act):
        res, posted, _, presses = apply(browser, tmp_path, page_html(unmarked="question_3"), facts(tmp_path, **{
            k: v for k, v in ALL.items() if k != OFFERS}))
    assert presses == 1 and not posted and res["submission_attempted"] is False and res["status"] in ("stopped", "unresolved"), res


# ------------------------------------------------------------------ the live-page check itself
CONTROLS = """<form>
<label for=a>Text *</label><input id=a>
<label for=b>Long text *</label><textarea id=b></textarea>
<label for=c>Native list *</label><select id=c><option value="">Select...</option><option>One</option></select>
<fieldset><legend>Radio *</legend><label><input type=radio name=d value=1>Yes</label><label><input type=radio name=d value=2>No</label></fieldset>
<label><input type=checkbox id=e required> I agree *</label>
<div><label for=f>Resume *</label><input type=file id=f></div>
<div><label for=g>React list *</label><div class="select__control"><div class="select__value-container"><div class="select__placeholder">Select...</div>
 <input id=g role=combobox class="select__input"></div></div><input required aria-hidden=true tabindex=-1 style="opacity:0;position:absolute"></div>
<section><div><span id=hl>Button list *</span><button type=button id=h aria-haspopup=listbox aria-labelledby=hl>Select one</button></div></section>
<label for=o>Optional</label><input id=o><button>Submit application</button></form>"""
FILLED = """() => { a.value = 'x'; b.value = 'x'; c.value = 'One'; document.querySelector('[name=d]').checked = true; e.checked = true;
  const t = new DataTransfer(); t.items.add(new File(['x'], 'cv.pdf')); f.files = t.files;
  document.querySelector('.select__placeholder').outerHTML = '<div class="select__single-value">Yes</div>'; document.querySelector('input[aria-hidden]').remove();
  h.textContent = 'Yes'; }"""


def test_every_kind_of_required_control_is_checked_even_when_an_adapter_marked_it(browser):
    import career_apply_blanks as blanks
    page = browser.new_page()
    try:
        page.set_content(CONTROLS)
        page.evaluate("() => document.querySelectorAll('input,select,textarea,button[id]').forEach(e => e.setAttribute('data-ajs-skip', '1'))")
        names = " ".join(blanks.name(d) for d in blanks.gaps(page))
        for wanted in ("Text", "Long text", "Native list", "Radio", "I agree", "Resume", "React list", "Button list"):
            assert wanted in names, (wanted, names)
        assert "Optional" not in names and len(blanks.gaps(page)) == 8, names
        assert page.locator("[data-ajs-skip]").count() == page.locator("input,select,textarea,button[id]").count()
        page.evaluate(FILLED)
        assert blanks.gaps(page) == []
    finally:
        page.close()


def test_a_wizard_step_that_refuses_next_is_corrected_not_called_sent(browser, tmp_path):
    html = """<!doctype html><title>DevOps Engineer</title><h1>DevOps Engineer</h1><form id=f novalidate onsubmit="return false"><div id=s1>
      <label for=first_name>First Name*</label><input id=first_name required><label for=last_name>Last Name*</label><input id=last_name required>
      <label for=email>Email*</label><input id=email required><label for=cv>Resume*</label><input type=file id=cv required>
      <div class=field-wrapper><label for=b>%s</label><input id=b><p id=be></p></div>
      <button type=button onclick="window.__submits=(window.__submits||0)+1; if(!b.value){be.textContent='This field is required.';b.setAttribute('aria-invalid','true');return}
        s1.remove(); s2.hidden=false">Next</button></div>
      <div id=s2 hidden><label for=q2>LinkedIn Profile</label><input id=q2><button type=button onclick="fetch('/__event/submit',{method:'POST',body:'{}'}).then(()=>document.body.innerHTML='<h2>Thank you for applying.</h2>')">Submit application</button></div></form>""" % SKILL
    with Owner(ALL) as owner:
        res, posted, _, presses = apply(browser, tmp_path, html, url="https://careers.example.invalid/jobs/9001")
    assert owner.asked == [SKILL] and res["status"] == "applied" and len(posted) == 1, (res, owner.asked)


# ------------------------------------------------------------------ asking
def test_a_second_pass_of_the_same_run_does_not_ask_again(browser, tmp_path):
    job = dict(JOB)
    with Owner({}, act=lambda r: attention.resolve(r["id"], "skipped")) as owner:
        for _ in range(2):
            res, posted, _, presses = _pass(browser, tmp_path, job)
    _not_sent(res, posted, *ALL)
    assert sorted(owner.asked) == sorted(ALL), owner.asked


def _pass(browser, tmp_path, job):
    posted = []
    ctx = browser.new_context()
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=page_html()) if r.request.url == GH_URL else r.abort())
    try:
        return ca.apply_one(ctx, job, facts(tmp_path), False, shot_dir=tmp_path, step_pause_ms=50, ask_user=cb.make_user_asker(PROFILE, job)), posted, None, 0
    finally:
        ctx.close()


def test_a_question_never_promises_more_time_than_the_form_has(monkeypatch):
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 100)
    monkeypatch.setattr(selected_apply, "_OWNER_WAIT_USED", 0.0)
    profile = {"human_help": {**PROFILE["human_help"], "wait_minutes": 15}}
    seen = []
    with Owner({}, act=lambda r: (seen.append(r["expires"] - r["created"]), attention.resolve(r["id"], "skipped"))):
        with selected_apply.job_deadline(60):
            ask = cb.make_user_asker(profile, dict(JOB))
            assert ask("Do you hold any other offers?", ["Yes", "No"]) is None
        with selected_apply.job_deadline(30):
            monkeypatch.setattr(selected_apply, "_OWNER_WAIT_USED", 100.0)
            assert cb.make_user_asker(profile, dict(JOB))("Another question?", []) is None
    assert len(seen) == 1 and 100 < seen[0] <= 140, seen


def test_a_job_interrupted_while_it_waits_names_every_open_question(monkeypatch):
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 0)
    monkeypatch.setattr(attention, "MIN_ANSWER_SEC", -1000)
    monkeypatch.setattr(cb, "OWNER_FILL_SEC", -100)
    job = dict(JOB, _apply_progress={"submission_attempted": False})
    asks = [{"shown": q, "options": ["Yes", "No"], "meta": {"key": q, "choices": ["Yes", "No"]}} for q in (RELATIVES, OFFERS)]
    with pytest.raises(selected_apply.JobTimedOut), selected_apply.job_deadline(1.5):
        cb.make_user_asker(PROFILE, job).many(asks)
    out = selected_apply.timeout_outcome(job, 1.5, False)
    assert [f["label"] for f in out["missing_fields"]] == [RELATIVES, OFFERS] and out["submission_attempted"] is False
    assert not [r for r in attention.pending()], "a question nobody waits for is closed"


# ------------------------------------------------------------------ results stored before this was recognised
@pytest.mark.parametrize("change, hint", [
    ({}, True), ({"reason_code": "submission_unconfirmed"}, True), ({"reason": "no confirmation after Submit: Please select an option"}, True),
    ({"reason": "no confirmation after Submit"}, False), ({"reason": "no confirmation after Submit: error 500"}, False),
    ({"security_code": "entered"}, False), ({"submission_confirmed": True}, False), ({"reason_code": "job_timeout"}, False)])
def test_an_earlier_refused_attempt_is_offered_to_the_owner_never_retried(change, hint):
    import review_inbox
    old = {"status": "unconfirmed", "reason": "no confirmation after Submit: required.", "submission_attempted": True,
           "submission_confirmed": False, **change}
    assert selected_apply.likely_not_sent(old) is hint
    assert review_inbox._need_for("form_unconfirmed", old) == "check_sent", "only the owner says that it was not sent"
    assert ("Not sent" in review_inbox._plain_reason("form_unconfirmed", old, [], "")) is hint


def test_the_owner_answer_to_an_ashby_date_question_is_used(browser):
    from ats import onepage
    page = browser.new_page()
    try:
        page.set_content("<label for=d>When does your visa expire? *</label><input id=d placeholder='Pick date...'>")
        assert onepage._ashby_dates({}, page) == ["When does your visa expire? *"]
        from ats import kit
        assert kit.release(page) == 1
        assert onepage._ashby_dates({"qa": {form_qa.answer_key("When does your visa expire? *"): "2028-03-01"}}, page) == []
        assert page.locator("#d").input_value() == "2028-03-01" and kit.release(page) == 0
    finally:
        page.close()


def test_a_control_that_shows_another_choice_than_the_answer_stays_open(browser):
    """The adapter reported it: the next pass must compare it again, not take the page's own value for an answer."""
    from ats import kit
    page = browser.new_page()
    try:
        page.set_content("<label for=c>Country*</label><select id=c required data-ajs-skip=1><option value=ca>Canada</option></select>"
                         "<label for=d>City*</label><input id=d required value=Pune data-ajs-skip=1>")
        assert kit.release(page) == 0, "both hold a value"
        kit.reopen(page, ["Country*"])
        assert [w["label"] for w in kit.widgets(page, "select,input")] == ["Country*"]
    finally:
        page.close()
