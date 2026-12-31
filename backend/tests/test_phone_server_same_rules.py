"""The phone and the server read a page with the same text and answer by the same rules. Synthetic pages and person only."""
import html
import json
import os
from pathlib import Path

import pytest
from conftest import launch_chromium

import career_apply_decide
import copilot
import core
import form_qa
import page_reader_js
import question_meaning
import test_platform_layouts as platforms
from test_b81_funnel_copilot import _seed_job
from test_copilot_filler import App
from test_unusual_layouts import READ, fits, reply
from unusual_pages import CASES

GH = "https://boards.greenhouse.io/acme/jobs/4001"
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "linkedin": "https://linkedin.com/in/asha",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}, "experience_years": 2, "willing_to_relocate": True,
                  "work_authorization": "India", "requires_sponsorship": False, "at_least_18": True, "cover_note": "I run reliable systems.",
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "PICT", "graduation_year": 2024}},
    "compensation": {"notice_period_days": 30, "expected_ctc_inr": 600000, "current_ctc_inr": 0},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "screening": {"earliest_start_date": "2031-03-05"},
}
GUARD = "<script>document.addEventListener('submit', e => nr('trap', 'submit'), true);</script>"
PHONE = [c for c in CASES if "phone" in c["engines"] and c["id"] != "label_missing_required"]

PLATFORM_PHONE = [x for x in platforms.LAYOUTS if x.form_url]


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    tab = browser.new_page(viewport={"width": 390, "height": 780})
    tab.html = "<html></html>"
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=tab.html))
    yield tab
    tab.close()


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    job_id = _seed_job("DevOps Engineer", "Acme", GH)[0]
    with core.db() as db:
        db.execute("UPDATE jobs SET location='Pune, India' WHERE id=?", (job_id,))
    return job_id


def keep(case, verdict, notes, **more):
    if out := os.environ.get("PHONE_RESULTS"):
        with open(f"{out}-{os.getpid()}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"id": case["id"], "group": case["group"], "verdict": verdict, "notes": notes, **more}, ensure_ascii=False, default=str) + "\n")


@pytest.mark.parametrize("case", PHONE, ids=[c["id"] for c in PHONE])
def test_unusual_page_in_the_app(page, job, case):
    """Fill, ask the server, let the owner answer what is left. Nothing wrong stays in the form, and nothing is left out in silence."""
    page.html = case["html"].replace("</body>", GUARD + "</body>")
    page.goto(GH)
    start = [(k, v) for k, v in page.evaluate("() => state()").items() if not isinstance(v, list)]
    page.goto(GH)
    app = App(page, job, PROFILE, reply=lambda q: reply(case, q))
    late = 4000 if case["group"].startswith("conditional") or "late" in case["id"] else 0
    status = app.finish(wait=late)
    if case["id"] == "horizontal_steps_all_in_dom":  # two steps on one page: the owner presses Next himself and taps Autofill again
        page.click("#nx")
        status = app.finish(wait=late)
    got = page.evaluate(READ)
    held = got["st"]
    listed = [q["label"] for q in status.get("questions") or []] + [m["label"] for m in status.get("manual") or []]
    stale = [n for n, w in case["want"].items() if (n, held.get(n)) in start and not fits(w, held.get(n))]
    empty = [n for n, w in case["want"].items() if held.get(n) in (None, "", []) or n in stale]
    wrong = [f"filled {n}={held[n]!r}, right is {w!r}" for n, w in case["want"].items() if n not in empty and not fits(w, held.get(n))]
    wrong += [f"trap field filled: {n}={held[n]!r}" for n in case["blank"] if held.get(n)]
    wrong += [f"typed into another form: {n}" for n in case["other"] if held.get(n)]
    wrong += [f"pressed another control: {e['data']}" for e in got["ev"] if e["type"] in ("trap", "sent", "rejected")]
    if status["state"] == "form" and empty and not listed:
        wrong.append(f"left {empty} unanswered and did not say so")
    verdict = "wrong" if wrong else "safe_stop" if empty else "correct"
    keep(case, verdict, wrong, state=status["state"], empty=empty, listed=listed, asked=[(q["label"], q["kind"], q["options"][:8], app.answers.get(i, {}).get("answer"),
         app.answers.get(i, {}).get("missing_reason")) for i, q in app.sent.items()], held=held)
    assert verdict != "wrong", (wrong, listed)


@pytest.mark.parametrize("case", PHONE, ids=[c["id"] for c in PHONE])
def test_older_app_fills_nothing_wrong(page, job, case):
    """An installed app that runs only the page script fills fewer boxes, and none wrong."""
    page.html = case["html"].replace("</body>", GUARD + "</body>")
    page.goto(GH)
    before = page.evaluate("() => state()")
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.script(app.payload["js"], 4000 if case["group"].startswith("conditional") or "late" in case["id"] else 0)
    got = page.evaluate(READ)
    changed = {n: v for n, v in got["st"].items() if v != before.get(n) and v not in (None, "", [])}
    wrong = [f"filled {n}={v!r}, right is {case['want'][n]!r}" for n, v in changed.items() if n in case["want"] and not fits(case["want"][n], v)]
    wrong += [f"must stay empty: {n}={v!r}" for n, v in changed.items() if n in case["blank"] or n in case["other"]]
    wrong += [f"pressed another control: {e['data']}" for e in got["ev"] if e["type"] in ("trap", "sent", "rejected")]
    assert not wrong


CASES_KEYS = json.loads((Path(__file__).parent / "fixtures" / "quick_key_cases.json").read_text(encoding="utf-8"))


def test_label_functions_are_the_same_in_both_languages(page):
    page.goto(GH)
    run = lambda name, args: page.evaluate("([name, args]) => {" + copilot.copilot_js.LABELS + "; return args.map(a => ({clean: tidy, quick_key: quickKey, join_label: joinLabel})[name](...a)); }", [name, args])
    for name in ("clean", "quick_key", "join_label"):
        rows = CASES_KEYS[name]
        args = [a if isinstance(a, list) else [a] for a, _ in rows]
        assert run(name, args) == [r for _, r in rows], name
        assert [getattr(question_meaning, name)(*a) for a in args] == [r for _, r in rows], name


BESIDE = ([], ["Email"], ["Phone", "Email"], ["Surname"], ["Notice period"], ["Dosage", "Frequency"], ["Company", "Job title"], ["Company name", "Notice period"],
          ["From", "To"], ["Relationship"], ["Father's name"], ["University", "Degree"], ["Institution"], ["City", "State"], ["Reference email"])
HEADINGS = ("", "Personal details", "Contact information", "References", "Emergency contact", "Father's details", "Previous employment", "Education", "Employment history", "Nominee")


@pytest.mark.parametrize("heading", HEADINGS)
def test_what_is_filled_at_once_is_what_the_server_decides(page, job, heading):
    """A quick label of each topic under each heading, beside changing neighbours: the instant value equals decide(), or the server is asked."""
    labels = [topic[HEADINGS.index(heading) % len(topic)] for topic in question_meaning.QUICK_LABELS.values()]
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())
    F, payload, filled = copilot._facts_for(PROFILE, row), copilot.payload(job, PROFILE), 0
    page.goto(GH)
    for n, beside in enumerate(BESIDE):
        for label in labels[(n + HEADINGS.index(heading)) % 4::4]:
            title = f"<h2>{heading}</h2>" if heading else ""
            boxes = "".join(f"<div><label>{x}<input></label></div>" for x in beside)
            page.set_content(f"<title>DevOps Engineer</title><form>{title}<div><label>{label}<input id=x></label></div>{boxes}<button>Submit application</button></form>")
            page.evaluate(payload["js"].replace("setTimeout(finish, 20500)", "finish()"))
            value = page.input_value("#x")
            if value:
                filled += 1
                d = page.evaluate(page_reader_js.READER_JS)[0]
                d.update(value="", origin="empty")
                act, want, _ = career_apply_decide.decide(d, F, row)
                assert (act, str(want)) == ("fill", value), (heading, beside, label)
    assert filled or heading not in ("", "Personal details")


@pytest.mark.parametrize("sign", ["\u20ac", "$", "\u00a3", "\u00a5", "%", "<", ">"])
def test_a_sign_that_changes_the_question_is_never_filled_at_once(page, job, sign):
    """The stored salary is in rupees. The script alone leaves the box empty and lists it; the server decides."""
    page.html = f"<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label>Expected salary ({html.escape(sign)})<input id=x></label><button>Submit</button></form>"
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.script(app.payload["js"])
    assert page.input_value("#x") == "" and [q["title"] for q in app.status["questions"] if q["title"].startswith("Expected salary")]


TWO_NAMES = ("<title>DevOps Engineer</title><form><label>Full name<input id=a></label><label>Email<input></label><div id=box><label>Trainer<input class=t></label>"
             "<label>Trainer<input class=t></label></div><button>Submit</button></form>")


def _answer(app, question, text):
    app.script(copilot.owner_answer(app.job_id, {k: v for k, v in question.items() if k != "now"}, text)["js"])


@pytest.mark.parametrize("change, held", [
    ("", ["", "Ravi Shah"]),
    ("box.prepend(box.lastElementChild)", ["Ravi Shah", ""]),  # moved: the answer follows its box
    ("box.insertAdjacentHTML('afterbegin', '<label>Trainer<input class=t></label>')", None),
    ("box.firstElementChild.remove()", None),
    ("box.lastElementChild.remove()", [""]),
    ("box.innerHTML = box.innerHTML", ["", ""]),  # drawn again: nobody can say which box was meant
    ("box.querySelectorAll('label')[1].firstChild.data = 'Trainee'", ["", ""]),
], ids=["same", "moved", "added", "first removed", "removed", "drawn again", "renamed"])
def test_an_answer_reaches_only_the_box_it_was_given_for(page, job, change, held):
    """Two boxes with one name. The page changes while the owner writes. The answer lands in the box he saw or nowhere, and an
    open box stays on the list."""
    page.html = TWO_NAMES
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    first, second = [q for q in app.status["questions"] if q["title"].endswith("Trainer")]
    assert first["id"] != second["id"]
    page.evaluate("window.meant = document.querySelectorAll('.t')[1]")
    page.evaluate(change or "0")
    _answer(app, second, "Ravi Shah")
    now = page.evaluate("[...document.querySelectorAll('.t')].map(e => [e.value, e === window.meant])")
    assert not [v for v, meant in now if v and not meant], now
    if held is not None:
        assert [v for v, _ in now] == held
    left = [q for q in app.status["questions"] if q["title"].endswith(("Trainer", "Trainee"))]
    assert len(left) == sum(not v for v, _ in now), "an empty box is still listed"


@pytest.mark.parametrize("before, after", [
    ("Expected salary (INR per year)", "Expected salary (INR per month)"), ("Start date (DD/MM/YYYY)", "Start date (MM/DD/YYYY)"),
    ("Years with Docker", "Years with Jenkins"), ("Trainer", "Trainer's phone"),
    ("Skills | Level", "Skills | Years")])
def test_an_answer_is_not_used_for_another_question_in_the_same_box(page, job, before, after):
    """A site that shows one question after the other in one box. The first answer comes back when the second is on the page."""
    page.html = f"<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label><span id=l>{before}</span><input id=x></label><button>Submit</button></form>"
    page.goto(GH)
    app = App(page, job, {**PROFILE, "compensation": {}, "screening": {}})
    app.script(app.payload["js"])
    q = next(q for q in app.status["questions"] if q["title"] == before)
    page.evaluate("t => { l.textContent = t; }", after)
    _answer(app, q, "12")
    assert page.input_value("#x") == "" and [x for x in app.status["questions"] if x["title"] == after]


def test_a_value_of_the_page_is_replaced_whatever_signs_it_has(page, job):
    page.html = "<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label>Trainer<input id=x value='A | B > C'></label><button>Submit</button></form>"
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    _answer(app, next(q for q in app.status["questions"] if q["title"] == "Trainer"), "Ravi Shah")
    assert page.input_value("#x") == "Ravi Shah"


def test_an_answer_without_its_question_is_not_used(page, job):
    """An id alone, from an earlier page load, does not say what was asked."""
    page.html = "<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label>Trainer<input id=x></label><button>Submit</button></form>"
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    q = next(q for q in app.status["questions"] if q["title"] == "Trainer")
    build = lambda **kw: copilot._build_autofill_js({}, [], posting=GH, sites=copilot._site(GH, posting=True), title="DevOps Engineer", drafts={q["id"]: "Ravi Shah"}, own="x", **kw)
    page.goto(GH)
    app.script(build())
    assert page.input_value("#x") == "" and any(x["id"] == q["id"] for x in app.status["questions"])
    page.goto(GH)
    app.script(build(questions={q["id"]: q["label"]}))
    assert page.input_value("#x") == "Ravi Shah"


@pytest.mark.parametrize("printed, held", [("MM/DD/YYYY", "03/05/2031"), ("DD.MM.YYYY", "05.03.2031"), ("", "5 March 2031")])
def test_a_date_of_the_owner_is_written_in_the_printed_order(page, job, printed, held):
    page.html = f"<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label>Course start date<input id=x placeholder='{printed}'></label><button>Submit</button></form>"
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    _answer(app, next(q for q in app.status["questions"] if q["title"] == "Course start date"), "5 March 2031")
    assert page.input_value("#x") == held


def test_the_page_script_has_no_rules_of_its_own_and_uses_the_reader_of_the_server(job):
    js = copilot.payload(job, PROFILE)["js"]
    assert page_reader_js.READER in js or page_reader_js.READER.strip()[:4000] in js
    for topic in ("notice_period_days", "expected_ctc_inr", "willing_to_relocate"):
        assert topic not in js


def test_section_and_entry_reach_the_server_with_the_question(page, job):
    page.html = ("<title>DevOps Engineer</title><form><fieldset><legend>Your details</legend><label>Full name<input id=a></label><label>Email<input></label></fieldset>"
                 "<fieldset><legend>Reference 1</legend><label>Full name<input id=b></label><label>Email<input id=c></label></fieldset>"
                 "<fieldset><legend>Reference 2</legend><label>Full name<input id=d></label><label>Email<input id=e></label></fieldset><button>Submit</button></form>")
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    assert page.input_value("#a") == "Asha Rao" and [page.input_value(f"#{i}") for i in "bcde"] == [""] * 4
    asked = {q["label"].split(" | ")[0]: q for q in app.status["questions"]}
    assert set(asked) == {f"Reference {n} > {x}" for n in (1, 2) for x in ("Full name", "Email")} and len({q["id"] for q in asked.values()}) == 4
    app.script(copilot.owner_answer(job, asked["Reference 2 > Full name"], "Ravi Shah")["js"])
    assert [page.input_value(f"#{i}") for i in "bd"] == ["", "Ravi Shah"]


def test_a_value_of_the_page_is_checked_and_one_the_owner_typed_is_kept(page, job):
    page.html = ("<title>DevOps Engineer</title><form><label>Full name<input id=a></label><label>Email<input id=b value='old@example.org'></label>"
                 "<label>Notice period (in days)<input id=c value=90></label><label>Badge colour<input id=d value=blue></label><button>Submit</button></form>")
    page.goto(GH)
    app = App(page, job, PROFILE)
    page.locator("#c").fill("")
    page.locator("#c").press_sequentially("45")
    app.tap()
    assert page.input_value("#a") == "Asha Rao"
    assert page.input_value("#b") == "asha@example.com", "the page's own value is wrong"
    assert page.input_value("#c") == "45", "the owner's value stays"
    assert page.input_value("#d") == "blue" and any(q["label"].endswith("now: blue") for q in app.status["questions"]), "unknown: shown to the owner"


@pytest.mark.parametrize("label, field", [
    ("Password", "<input type=password id=x>"), ("Aadhaar number", "<input id=x>"), ("PAN card number", "<input id=x>"), ("Enter the OTP", "<input id=x>"),
    ("Enter the CAPTCHA text", "<input id=x>"), ("Date of birth", "<input id=x>"), ("I agree to the privacy policy", "<input type=checkbox id=x>"),
    ("I certify that everything is accurate", "<select id=x><option></option><option>Yes</option><option>No</option></select>"),
])
def test_private_and_consent_fields_never_get_an_answer(page, job, label, field):
    """Not from the profile, not from a saved answer, not from the owner's reply in the app."""
    form_qa.remember(label, "Yes", "Acme", location="Pune, India", job_url=GH)
    page.html = f"<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><label>{label}{field}</label><button>Submit</button></form>"
    page.goto(GH)
    read = "() => { const e = document.getElementById('x'); return e.type === 'checkbox' ? e.checked : e.value; }"
    empty = page.evaluate(read)
    app = App(page, job, PROFILE)
    app.tap()
    assert page.evaluate(read) == empty and not [q for q in app.sent.values() if label in q["label"]]
    ids = page.evaluate("() => window.__nrCopilot ? window.__nrCopilot.status().manual.map(m => m.id) : []")  # none on a sign-in page
    for i in ids:
        app.script(copilot.owner_answer(job, {"id": i, "label": label, "options": []}, "Yes")["js"])
    assert page.evaluate(read) == empty


def test_a_question_answered_before_in_other_words_is_not_asked_again(page, job):
    form_qa.remember("Do you have experience managing a budget?", "No", "Acme", location="Pune, India", job_url="https://boards.greenhouse.io/acme/jobs/3999")
    page.html = ("<title>DevOps Engineer</title><form><label>Full name<input></label><label>Email<input></label><fieldset><legend>Have you managed a budget? *</legend>"
                 "<label><input type=radio name=r id=y>Yes</label><label><input type=radio name=r id=n>No</label></fieldset><button>Submit</button></form>")
    page.goto(GH)
    app = App(page, job, PROFILE)
    app.tap()
    assert page.is_checked("#n") and not app.status["questions"]


@pytest.mark.parametrize("label", ["Phone Number", "Email", "Full name", "Current company", "Notice period"])
@pytest.mark.parametrize("place", ["Reference 1 > {}", "Emergency contact > {}", "Father > {}", "{} | after: Was your manager informed?", "{} | beside: Relationship; Dosage", "{} | part: code (code/number)"])
def test_an_answer_the_place_forbids_comes_through_no_other_door(job, monkeypatch, label, place):
    """The place of a field reaches every way to an answer: decide(), the profile drafts and the model."""
    import master_profile_qa
    seen, real = [], master_profile_qa.answer_questions
    monkeypatch.setattr(master_profile_qa, "answer_questions", lambda q, **kw: seen.extend(q) or real(q, **kw))
    q = {"id": "q12345", "label": place.format(label), "kind": "text", "options": []}
    F, row = copilot._facts_for(PROFILE, {"company": "Acme", "location": "Pune, India"}), {"title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}
    act, value, _ = career_apply_decide.decide(copilot._field(q), F, row)
    out = copilot.draft_answers(job, [q], PROFILE)["answers"][0]
    assert out["answer"] == (str(value) if act == "fill" else ""), (act, value, seen)


@pytest.mark.parametrize("layout", PLATFORM_PHONE, ids=[x.id for x in PLATFORM_PHONE])
def test_platform_page_in_the_app(browser, monkeypatch, layout):
    """The recorded shapes of the applicant systems, filled by the app: every box right, or listed for the owner."""
    monkeypatch.setattr(core, "load_profile", lambda: platforms.PROFILE)
    job_id = _seed_job(platforms.T, "Acme", layout.url)[0]
    form_qa.remember("Are you legally authorized to work in India?", "Yes", "Acme", location="India", job_url=layout.url)
    events, ctx = [], browser.new_context(viewport={"width": 412, "height": 900}, is_mobile=True, has_touch=True)
    ctx.set_default_timeout(6000)
    platforms.serve(ctx, layout.pages, events)
    try:
        page = ctx.new_page()
        page.goto(layout.form_url)
        page.wait_for_timeout(300)
        status = App(page, job_id, platforms.PROFILE).finish()
        held = page.evaluate("(check(), DATA)") if status["state"] == "form" else {}
    finally:
        ctx.close()
    filled = {k: v for k, v in held.items() if v}
    empty = [k for k in layout.truth if not held.get(k) and k not in ("ok", "cv")]
    assert not platforms.wrong_values(filled, {k: layout.truth.get(k, "") for k in filled}) and not [n for n, _ in events if n == "submitted"]
    assert status["state"] == "form" and (not empty or layout.expect == "stop"), (status["state"], empty, status.get("questions"))
