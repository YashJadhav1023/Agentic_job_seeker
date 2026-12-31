"""Acceptance: one form never asks the owner the same thing twice, and never merges two different things. The real page flow
(apply_one) on local pages; the page shows what every box held when Submit was pressed. Invented people and employers."""
import functools
import http.server
import json
import threading

import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_fields as caf
import core
import notify
from answer_people import needs_rules, world  # noqa: F401 - the fixture
from conftest import launch_chromium


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


PAGE = """<!doctype html><html><head><title>Apply - Planner at Fernhollow</title></head><body><h1>Planner</h1><p>Fernhollow</p>
<form id=f novalidate><div id=steps></div>
<div id=cv><label for=rs>Resume *</label><input id=rs type=file name=resume required></div>
<button type=button id=next hidden>Next</button><button type=submit id=send>Submit application</button></form>
<script>
const STEPS = __STEPS__, KEEP = {};
let at = 0;
const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
function box(q, i) {
  const id = 'q' + at + '_' + i, wrap = el('div', {className: 'row'});
  if (q.section) wrap.append(el('h3', {textContent: q.section}));
  const lab = el('label', {htmlFor: id}, q.label);
  if (q.mark) lab.append(el('span', {textContent: q.mark}));
  let inp;
  if (q.options) { inp = el('select', {id, name: id, required: true}, new Option('Select...', '')); q.options.forEach(o => inp.add(new Option(o, o))); }
  else inp = el('input', {id, name: id, type: q.type || 'text', required: true});
  wrap.append(lab, inp);
  return wrap;
}
function show() {
  steps.replaceChildren(...STEPS[at].map(box));
  const last = at === STEPS.length - 1;
  cv.hidden = at > 0; next.hidden = last; send.hidden = !last;
}
const held = () => { document.querySelectorAll('#steps input, #steps select').forEach(n => { KEEP[n.id] = n.value; }); };
const complete = () => [...document.querySelectorAll('#steps input, #steps select')].every(n => n.value);
document.getElementById('next').onclick = () => { if (complete()) { held(); at++; show(); } };
f.onsubmit = e => { e.preventDefault(); if (!complete()) return; held();
  document.body.innerHTML = '<h2>Thank you! Your application has been submitted.</h2><pre id=held></pre>';
  document.getElementById('held').textContent = 'HELD' + JSON.stringify(KEEP) + 'END'; };
show();
</script></body></html>"""
WHO = [{"label": "Full name", "mark": "Required"}, {"label": "Email", "mark": "Required"}]
LAPTOP, OWN_LAPTOP = "Do you have your own laptop?", "Do you own a laptop?"


@pytest.fixture
def apply(browser, world, tmp_path, monkeypatch):  # noqa: F811
    """apply(person, steps, answers) -> (result, what every box held, the questions the owner saw)."""
    www = tmp_path / "www"
    www.mkdir()
    (tmp_path / "data").mkdir(exist_ok=True)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 synthetic")
    refuse = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else refuse(u))
    for module in (ca, cb):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1500)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(www))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def run(person, steps, answers, *, location="Ottawa, Canada", saved=(), **sections):
        w = world(person, **sections)
        w.no_model()
        for question, answer, place in saved:
            w.save(question, answer, place)
        (www / "form.html").write_text(PAGE.replace("__STEPS__", json.dumps(steps)), encoding="utf-8")
        seen = []

        def owner(question, options):
            seen.append(question)
            return next((reply for part, reply in answers.items() if part.casefold() in question.casefold()), None)
        profile = core.load_profile()
        profile["applicant"]["resume_path"] = str(resume)
        job = {"id": 5, "url": f"http://127.0.0.1:{srv.server_address[1]}/form.html", "title": "Planner", "company": "Fernhollow", "location": location}
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.set_default_timeout(8000)
        held = {}
        try:
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1:") else r.abort())
            pages = []
            ctx.on("page", pages.append)
            result = ca.apply_one(ctx, job, {**caf.facts(profile), "qa": {}}, False, None, shot_dir=tmp_path / "shots", step_pause_ms=50, ask_user=owner)
            for page in pages:
                if not page.is_closed() and page.locator("#held").count():
                    held = json.loads(page.locator("#held").inner_text().removeprefix("HELD").removesuffix("END"))
        finally:
            ctx.close()
        return result, held or _from_evidence(result), seen
    yield run
    srv.shutdown()


def _from_evidence(result) -> dict:
    text = str(result.get("evidence") or "")
    return json.loads(text.split("HELD", 1)[1].split("END", 1)[0]) if "HELD" in text and "END" in text else {}


def sent(result):
    assert result["status"] == "applied", (result["status"], result.get("reason"), result.get("field_failures"))


def q(label, options=None, **more):
    return {"label": label, "mark": " *", **({"options": list(options)} if options else {}), **more}


SAME = {
    "the same words twice on one page": [[*WHO, q(LAPTOP, ["Yes", "No"]), q("City"), q(LAPTOP, ["Yes", "No"])]],
    "the same words on the next page": [[*WHO, q(LAPTOP, ["Yes", "No"])], [q("City"), q(LAPTOP, ["Yes", "No"])]],
    "one with a star, one with Required": [[*WHO, q(LAPTOP, ["Yes", "No"]), q(LAPTOP, ["Yes", "No"], mark="Required")]],
    "other words on the next page": [[*WHO, q(LAPTOP, ["Yes", "No"])], [q("City"), q(OWN_LAPTOP, ["Yes", "No"])]],
    "a list first, a text box later": [[*WHO, q(LAPTOP, ["Yes", "No"])], [q("City"), q(LAPTOP)]],
    "three pages": [[*WHO, q(LAPTOP, ["Yes", "No"])], [q("City"), q(OWN_LAPTOP, ["Yes", "No"])], [q("Country"), q(LAPTOP, ["Yes", "No"])]],
}


@pytest.mark.parametrize("person", ["grace", "lukas"])
@pytest.mark.parametrize("form", SAME)
def test_the_owner_is_asked_once_for_one_thing_in_one_form(apply, form, person):
    result, held, seen = apply(person, SAME[form], {"laptop": "Yes"})
    assert len(seen) == 1, seen
    sent(result)
    assert held, "the page did not show what it held"
    asked = [f"q{i}_{n}" for i, step in enumerate(SAME[form]) for n, x in enumerate(step) if "laptop" in x["label"]]
    assert {held[k] for k in asked} == {"Yes"}


@pytest.mark.parametrize("person", ["ira", "mateo"])
def test_pay_in_a_box_for_numbers_is_asked_once_in_the_whole_form(apply, person):
    steps = [[*WHO, q("Desired Salary:", type="number")], [q("City"), q("Desired Salary:", type="number")]]
    result, held, seen = apply(person, steps, {"salary": "21000"}, location="Remote")
    assert len(seen) == 1, seen
    sent(result)
    assert held["q0_2"] == held["q1_1"] == "21000"


def test_pay_in_a_box_for_text_is_not_asked_at_all_outside_india(apply):
    needs_rules("salary_without_currency")
    result, held, seen = apply("ira", [[*WHO, q("Desired Salary:")]], {"salary": "21000"}, location="Remote", answer_rules={"salary_without_currency": True})
    assert seen == []
    sent(result)
    assert "1800000" in held["q0_2"].replace(",", "") and "INR" in held["q0_2"] and "per year" in held["q0_2"]


@pytest.mark.parametrize("person", ["ira", "lukas", "camille", "grace"])
def test_a_form_that_asks_only_known_facts_with_glued_marks_asks_nothing(apply, person):
    labels = ["Legal First Name", "Legal Last Name", "Email", "Phone", "City", "Country", "Postal Code"]
    result, held, seen = apply(person, [[{"label": x, "mark": "Required"} for x in labels]], {})
    assert seen == []
    sent(result)
    assert len(held) == len(labels) and all(held.values()), held


DIFFERENT = {
    "two references": ([[*WHO, q("Name", section="Reference 1")], [q("City"), q("Name", section="Reference 2")]], {"reference 1": "Olena Marsh", "reference 2": "Tobias Lind"}, ("q0_2", "q1_1"), ("Olena Marsh", "Tobias Lind")),
    "the opposite": ([[*WHO, q(LAPTOP, ["Yes", "No"]), q("Do you need a laptop from us?", ["Yes", "No"])]], {"your own laptop": "Yes", "need a laptop": "No"}, ("q0_2", "q0_3"), ("Yes", "No")),
    "two units": ([[*WHO, q("What is your current monthly salary in EUR?"), q("What is your expected monthly salary in EUR?")]], {"current monthly": "2100", "expected monthly": "2600"}, ("q0_2", "q0_3"), ("2100", "2600")),
}


@pytest.mark.parametrize("person", ["grace", "camille"])
@pytest.mark.parametrize("form", DIFFERENT)
def test_two_different_things_are_asked_separately_and_kept_apart(apply, form, person):
    steps, answers, boxes, right = DIFFERENT[form]
    result, held, seen = apply(person, steps, answers)
    assert len(seen) == 2, seen
    sent(result)
    assert tuple(held[b] for b in boxes) == right


@pytest.mark.parametrize("person", ["grace", "mateo"])
def test_an_answer_from_another_employer_saves_the_question(apply, person):
    result, held, seen = apply(person, [[*WHO, q(OWN_LAPTOP, ["Yes", "No"])]], {"laptop": "No"}, saved=[(LAPTOP, "Yes", ("Northquill", "Ottawa, Canada"))])
    assert seen == []
    sent(result)
    assert held["q0_2"] == "Yes"
