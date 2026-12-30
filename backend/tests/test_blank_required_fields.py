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
  if (OPT.silent || bad) return;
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
    with Owner(OWNER) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html())
    assert state["question_1"] == "No" and state["question_3"] == "No", (res, state)
    assert res["status"] == "applied" and len(posted) == 1 and presses == 1, (res, posted)
    assert posted[0]["question_4"] == "40" and posted[0]["question_5"] == "Yes", posted
    assert sorted(owner.asked) == sorted(OWNER), owner.asked


def test_two_dropdowns_and_a_text_answered_on_the_phone(browser, tmp_path):
    """The incident itself: at most three questions, so the older version asks them all too."""
    with Owner(OWNER) as owner:
        res, posted, state, presses = apply(browser, tmp_path, page_html(), facts(tmp_path, **{SKILL: "Kubernetes"}))
    assert (state["question_1"], state["question_3"], state["question_5"]) == ("No", "No", "Yes"), (res, state)
    assert res["status"] == "applied" and len(posted) == 1 and presses == 1, (res, posted)
    assert sorted(owner.asked) == sorted([RELATIVES, OFFERS, MONTHS]), owner.asked
