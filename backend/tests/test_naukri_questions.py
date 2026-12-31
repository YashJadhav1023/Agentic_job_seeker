"""Naukri's screening-question chat drawer (naukri_questions.answer_drawer) against local fixture pages.

The fixture mimics the drawer markup that open-source Naukri bots target (see naukri_questions.py): a
`.chatbot_Drawer` with `.chatbot_ListItem.botItem .msg` questions arriving one at a time, a contenteditable
`.textArea`, `.ssrc__label` radio options, `.mcc__label` checkbox options, and a `div.sendMsg` "Save" inside a
`#sendMsg__… .send.disabled` wrapper. Nothing here talks to naukri.com."""
import functools
import http.server
import json
import threading

import pytest

import career_apply as ca
import career_apply_browser as cb
import naukri_questions as nq

PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "experience_years": "2",
                  "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True,
                  "willing_to_relocate": "Yes", "headline": "DevOps Engineer",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"expected_ctc_inr": 600000, "current_ctc_inr": 0, "notice_period_days": 30},
    "search": {"skills": ["Kubernetes", "AWS"]},
}

LICENCE_Q = "Do you hold a valid two-wheeler driving licence?"
QUESTIONS = [
    {"q": "What is your notice period (in days)?", "type": "text"},
    {"q": "Are you willing to relocate?", "type": "radio", "options": ["YES", "NO"]},
    {"q": "How many years of experience do you have in Kubernetes?", "type": "text"},
    {"q": "Which office would you prefer to work from?", "type": "checkbox", "options": ["Hyderābād", "Bengalūru"]},
    {"q": LICENCE_Q, "type": "radio", "options": ["Yes", "No"]},
]

DRAWER_JS = """
const QUESTIONS = %s;
window.sent = [];
let at = 0;
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; }
function enable(on) { document.getElementById('sendMsg__1').className = on ? 'send' : 'send disabled'; }
function openDrawer() {
  const d = el('div', 'chatbot_Drawer'); d.id = '_xyzChatbotContainer';
  d.appendChild(el('div', 'chatbot_Overlay'));
  const list = el('ul', 'chatbot_MessageContainer'); list.id = 'list'; d.appendChild(list);
  const input = el('div', 'chatbot_InputContainer'); input.id = 'input'; d.appendChild(input);
  const sb = el('div', 'sendMsgbtn_container'); const w = el('div', 'send disabled'); w.id = 'sendMsg__1';
  const s = el('div', 'sendMsg', 'Save'); s.onclick = send; w.appendChild(s); sb.appendChild(w); d.appendChild(sb);
  document.body.appendChild(d);
  setTimeout(ask, 300);  // the drawer paints before its first question
}
function ask() {
  const q = QUESTIONS[at];
  const li = el('li', 'chatbot_ListItem botItem'); li.appendChild(el('div', 'msg', q.q));
  document.getElementById('list').appendChild(li);
  const box = document.getElementById('input'); box.innerHTML = ''; enable(false);
  if (q.type === 'text') {
    const t = el('div', 'textArea'); t.contentEditable = 'true';
    t.addEventListener('input', () => enable(t.innerText.trim().length > 0)); box.appendChild(t);
  } else if (q.type === 'password') {
    const t = el('input'); t.type = 'password'; box.appendChild(t);
  } else {
    const c = el('div', q.type === 'radio' ? 'singleselect-radiobutton-container' : 'multicheckboxes-container');
    q.options.forEach((o, i) => {
      const inp = el('input', q.type === 'radio' ? 'ssrc__radio' : 'mcc__checkbox'); inp.type = q.type; inp.name = 'q' + at;
      inp.id = 'opt' + at + '_' + i; inp.value = o; inp.style.display = 'none';
      inp.addEventListener('change', () => enable(true));
      const lab = el('label', q.type === 'radio' ? 'ssrc__label' : 'mcc__label', o); lab.htmlFor = inp.id;
      c.appendChild(inp); c.appendChild(lab);
    });
    box.appendChild(c);
  }
}
function answer() {
  const q = QUESTIONS[at];
  if (q.type === 'text') return document.querySelector('#input .textArea').innerText.trim();
  return [...document.querySelectorAll('#input input:checked')].map(x => x.value).join(', ');
}
function send() {
  if (document.getElementById('sendMsg__1').classList.contains('disabled')) return;
  const a = answer(); window.sent.push(a);
  const li = el('li', 'chatbot_ListItem userItem'); li.appendChild(el('div', 'msg', a));
  document.getElementById('list').appendChild(li);
  at += 1;
  if (at < QUESTIONS.length) { setTimeout(ask, 200); return; }
  setTimeout(() => {
    document.querySelector('.chatbot_Drawer').remove();
    document.getElementById('status').textContent = 'You have successfully applied to "DevOps Engineer"';
  }, 300);
}
"""


def drawer_page(questions=QUESTIONS, auto_open=True):
    script = DRAWER_JS % json.dumps(questions)
    button = "<button id=apply-button class=apply-button onclick='openDrawer()'>Apply</button>"
    opener = "<script>openDrawer()</script>" if auto_open else ""
    return (f"<!doctype html><title>DevOps Engineer</title><body><h1>DevOps Engineer</h1><p>Acme, Pune</p>{button}"
            f"<div id=status></div><script>{script}</script>{opener}</body>")


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 2500)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE, applicant=dict(PROFILE["applicant"], resume_path=str(pdf)))
    # changed on purpose (contract 4.6): years with a skill come from the profile, never from a model's unproven number
    p["screening"] = {**(PROFILE.get("screening") or {}), "skill_years": {"Kubernetes": 3}}
    return dict(ca.facts(p, "Worked at Beta Corp on Kubernetes for 3 years"), qa={"which office would you prefer to work from": "bengaluru"})


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    yield ctx.new_page()
    ctx.close()


def llm(question, options, kind):
    """A stand-in for the resume-aware model: answers the Kubernetes years from the resume, nothing else."""
    return "3" if "kubernetes" in question.lower() else None


class AskUser:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def __call__(self, question, options):
        self.asked.append((question, options))
        return self.replies.pop(0) if self.replies else None


JOB = {"id": 220, "title": "DevOps Engineer", "company": "Acme", "application_method": "naukri"}


def test_answers_each_question_from_the_profile_and_asks_the_user_once(page, F):
    import form_qa
    page.set_content(drawer_page())
    ask_user = AskUser("No")
    out = nq.answer_drawer(page, F, JOB, ask=llm, ask_user=ask_user, stop=lambda: False)
    assert out["status"] == "applied", out
    assert page.evaluate("window.sent") == ["30", "YES", "3", "Bengalūru", "No"]
    assert out["answered"] == 5 and "successfully applied" in out["evidence"]
    assert [q for q, _ in ask_user.asked] == [LICENCE_Q] and ask_user.asked[0][1] == ["Yes", "No"]
    assert F["qa"][form_qa.key(LICENCE_Q)] == "No"
    assert form_qa.answers("Acme").get(form_qa.key(LICENCE_Q)) == "No"


def test_saved_answer_is_used_next_time_without_asking(page, F):
    import form_qa
    form_qa.remember(LICENCE_Q, "Yes", "Acme")
    F["qa"][form_qa.key(LICENCE_Q)] = "Yes"
    page.set_content(drawer_page())
    ask_user = AskUser()
    out = nq.answer_drawer(page, F, JOB, ask=llm, ask_user=ask_user, stop=lambda: False)
    assert out["status"] == "applied", out
    assert page.evaluate("window.sent")[-1] == "Yes" and not ask_user.asked


def test_unknown_question_without_ask_user_requires_input(page, F):
    page.set_content(drawer_page())
    out = nq.answer_drawer(page, F, JOB, ask=llm, ask_user=None, stop=lambda: False)
    assert out["status"] == "requires_input", out
    assert out["questions"] == [LICENCE_Q]
    assert page.evaluate("window.sent") == ["30", "YES", "3", "Bengalūru"]  # stopped before the unknown one


def test_identity_numbers_never_go_to_the_model(page, F):
    asked = []
    F.pop("expected_ctc", None)
    page.set_content(drawer_page([{"q": "What is your expected CTC (in LPA)?", "type": "text"}]))
    out = nq.answer_drawer(page, dict(F, expected_ctc=None), JOB, ask=lambda *a: asked.append(a) or "99",
                           stop=lambda: False)
    assert out["status"] == "requires_input" and not asked, out
    assert page.evaluate("window.sent") == []


def test_dry_run_never_sends_an_answer(page, F):
    page.set_content(drawer_page())
    out = nq.answer_drawer(page, F, JOB, ask=llm, dry=True, stop=lambda: False)
    assert out["status"] == "preview_ready", out
    assert out["planned"] == [("What is your notice period (in days)?", "30")]
    assert page.evaluate("window.sent") == []


def test_stop_file_stops_before_any_answer(page, F):
    page.set_content(drawer_page())
    out = nq.answer_drawer(page, F, JOB, ask=llm, stop=lambda: True)
    assert out["status"] == "stopped" and page.evaluate("window.sent") == []


def test_password_in_the_drawer_is_never_typed(page, F):
    page.set_content(drawer_page([{"q": "Enter your password to continue", "type": "password"}]))
    out = nq.answer_drawer(page, F, JOB, ask=llm, stop=lambda: False)
    assert out["status"] == "blocked", out
    assert page.evaluate("document.querySelector('input[type=password]').value") == ""


def test_deadline_passed_stops(page, F):
    page.set_content(drawer_page())
    out = nq.answer_drawer(page, F, JOB, ask=llm, stop=lambda: False, deadline=0)
    assert out["status"] == "timeout" and page.evaluate("window.sent") == []


def test_no_drawer_is_reported_absent(page, F):
    page.set_content("<h1>DevOps Engineer</h1><p>Nothing to answer</p>")
    assert not nq.drawer_open(page)
    assert nq.answer_drawer(page, F, JOB, stop=lambda: False)["status"] == "absent"


# ---------------------------------------------------------------- through apply_one (Naukri one-click branch)
@pytest.fixture
def site(tmp_path, monkeypatch):
    import career_apply_browser as _cab
    _orig_refusal = _cab._navigation_url_refusal
    monkeypatch.setattr(_cab, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    served = tmp_path / "www"
    served.mkdir()
    (served / "drawer.html").write_text(drawer_page(auto_open=False), encoding="utf-8")
    (served / "unknown.html").write_text(drawer_page([{"q": LICENCE_Q, "type": "radio", "options": ["Yes", "No"]}],
                                                     auto_open=False), encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def naukri_run(browser, F, tmp_path, url, dry=False, ask_user=None):
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        return ca.apply_one(ctx, {"id": 220, "url": url, "title": "DevOps Engineer", "company": "Acme"}, F, dry, llm,
                            platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20, ask_user=ask_user)
    finally:
        ctx.close()


def test_apply_one_answers_the_drawer_and_confirms(browser, site, F, tmp_path):
    r = naukri_run(browser, F, tmp_path, site + "/drawer.html", ask_user=AskUser("No"))
    assert r["status"] == "applied" and r["submission_confirmed"], r
    assert "successfully applied" in r["evidence"] and r["filled"] == 5


def test_apply_one_unknown_question_is_reported_and_recorded(browser, site, F, tmp_path):
    """Apply was already clicked, so apply_one keeps its never-retry rule (status unconfirmed); the question is named
    in the reason and waits in form_qa for the user's answer."""
    import form_qa
    r = naukri_run(browser, F, tmp_path, site + "/unknown.html")
    assert r["status"] == "unconfirmed" and r.get("reason_code") == "naukri_question", (r["status"], r["reason"])
    assert LICENCE_Q in r["reason"] and r["submission_attempted"] and not r["submission_confirmed"]
    assert any(q["question"] == LICENCE_Q and q["options"] == ["Yes", "No"] for q in form_qa.pending())


def test_apply_one_dry_run_still_stops_before_apply(browser, site, F, tmp_path):
    r = naukri_run(browser, F, tmp_path, site + "/drawer.html", dry=True)
    assert r["status"] == "preview_ready" and not r["submission_attempted"], r


def test_apply_one_emits_stages_for_live_drawer_and_preview(browser, site, F, tmp_path):
    preview_stages = []
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        preview_job = {"id": 221, "url": site + "/drawer.html", "title": "DevOps Engineer", "company": "Acme",
                       "_emit_stage": preview_stages.append}
        preview_res = ca.apply_one(ctx, preview_job, F, True, llm, platform="naukri",
                                   shot_dir=tmp_path / "shots", step_pause_ms=20)
        assert preview_res["status"] == "preview_ready"
        assert preview_stages == ["navigation", "form_scan"]
        assert "apply_click" not in preview_stages

        live_stages = []
        live_job = {"id": 222, "url": site + "/drawer.html", "title": "DevOps Engineer", "company": "Acme",
                    "_emit_stage": live_stages.append}
        live_res = ca.apply_one(ctx, live_job, F, False, llm, platform="naukri",
                                shot_dir=tmp_path / "shots", step_pause_ms=20, ask_user=AskUser("No"))
        assert live_res["status"] == "applied"
        for expected in ("navigation", "form_scan", "apply_click", "drawer", "confirmation"):
            assert expected in live_stages
        assert [live_stages.index(s) for s in ("navigation", "form_scan", "apply_click", "drawer", "confirmation")] == sorted(
            live_stages.index(s) for s in ("navigation", "form_scan", "apply_click", "drawer", "confirmation")
        )
    finally:
        ctx.close()


TERRAFORM_Q = "How many years of experience do you have in Terraform?"


def _text_field(question):
    return {"kind": "text", "type": "text", "label": question, "name": "", "id": "", "autocomplete": "",
            "required": True, "value": "", "checked": False, "maxlength": 0, "role": "", "options": [], "i": "q"}


def test_user_reply_to_a_skill_question_is_saved_under_the_shared_skill_key(F):
    import form_qa
    d = _text_field(TERRAFORM_Q)
    assert nq._decide(d, F, JOB, ask=None) is None  # Terraform is not in the resume facts or saved answers
    assert nq._ask_user(d, F, JOB, AskUser("4")) == "4"
    assert nq._decide(d, F, JOB, ask=None)[:2] == ("fill", "4")  # the answer just given is used at once
    other = {**JOB, "company": "Other Co"}
    assert nq._decide(d, dict(F, qa=form_qa.answers("Other Co")), other, ask=None)[:2] == ("fill", "4")  # and for the next job


def test_non_numeric_reply_to_a_skill_question_is_not_saved_and_does_not_raise(F):
    import form_qa
    d = _text_field(TERRAFORM_Q)
    assert nq._ask_user(d, F, JOB, AskUser("a lot")) is None
    assert form_qa.answer_key("Years of experience with Terraform") not in form_qa.answers("Acme")
    assert nq._decide(d, F, JOB, ask=None) is None


def test_reply_to_a_compound_skill_question_is_used_at_once(F):
    d = _text_field("How many years of experience do you have in Spring Boot and Microservices?")
    assert nq._decide(d, F, JOB, ask=None) is None
    assert nq._ask_user(d, F, JOB, AskUser("3")) == "3"
    assert nq._decide(d, F, JOB, ask=None)[:2] == ("fill", "3")


def test_skill_question_with_range_options_is_asked_as_a_number(F):
    d = dict(_text_field(TERRAFORM_Q), kind="radio",
             options=[{"i": "o0", "text": "0-1"}, {"i": "o1", "text": "1-3"}, {"i": "o2", "text": "3+"}])
    ask_user = AskUser("2")
    assert nq._ask_user(d, F, JOB, ask_user) == "2"
    assert ask_user.asked[0][1] == []  # a plain number, like the career forms ask it
    assert nq._decide(d, F, JOB, ask=None)[:2] == ("choose", 1)  # 2 years is in the 1-3 range


# ---------------------------------------------------------------- B50: the page navigates after the last answer
NAV_QUESTIONS = [{"q": "What is your notice period (in days)?", "type": "text"}]


def navigating_posting(mark_applied: bool) -> str:
    """Infosys on Naukri (26 Dec 2026): after the last Save the page left for another URL, and the bot's next look at
    the drawer failed with NAVIGATION_ERROR. The posting shows an 'Applied' button once Naukri has the application."""
    script = DRAWER_JS % json.dumps(NAV_QUESTIONS)
    script = script.replace("if (at < QUESTIONS.length) { setTimeout(ask, 200); return; }",
                            "if (at < QUESTIONS.length) { setTimeout(ask, 200); return; }\n"
                            "  %s location.href = '/elsewhere.html'; return;"
                            % ("localStorage.setItem('applied', '1');" if mark_applied else ""))
    button = ("<script>localStorage.setItem('clicks', localStorage.getItem('clicks') || '0');"
              "document.write(localStorage.getItem('applied') ? "
              "'<button id=already-applied class=already-applied>Applied</button>' : "
              "'<button id=apply-button class=apply-button onclick=\"localStorage.setItem(\\'clicks\\', "
              "String(+localStorage.getItem(\\'clicks\\') + 1)); openDrawer()\">Apply</button>');</script>")
    return (f"<!doctype html><title>DevOps Engineer</title><body><h1>DevOps Engineer</h1><p>Acme, Pune</p>{button}"
            f"<div id=status></div><script>{script}</script></body>")


@pytest.fixture
def nav_site(tmp_path, monkeypatch):
    import career_apply_browser as _cab
    _orig_refusal = _cab._navigation_url_refusal
    monkeypatch.setattr(_cab, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    served = tmp_path / "navwww"
    served.mkdir()
    (served / "sent.html").write_text(navigating_posting(True), encoding="utf-8")
    (served / "unsure.html").write_text(navigating_posting(False), encoding="utf-8")
    (served / "elsewhere.html").write_text("<!doctype html><title>Jobs</title><h1>Recommended jobs</h1>", encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _clicks(browser_ctx_page) -> str:
    return browser_ctx_page.evaluate("localStorage.getItem('clicks')")


def test_b50_navigation_after_last_answer_is_checked_once_on_the_posting(browser, nav_site, F, tmp_path):
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        r = ca.apply_one(ctx, {"id": 1024, "url": nav_site + "/sent.html", "title": "DevOps Engineer", "company": "Acme"},
                         F, False, llm, platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(nav_site + "/elsewhere.html")
        clicks = _clicks(probe)
    finally:
        ctx.close()
    assert r["status"] == "applied" and r["submission_confirmed"], (r["status"], r["reason"])
    assert "Applied" in r["evidence"] and r.get("network_error") is None, r
    assert clicks == "1"  # the check only looked at the posting; Apply was never pressed again


def test_b50_navigation_without_applied_mark_stays_check_if_sent_and_never_reapplies(browser, nav_site, F, tmp_path):
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        r = ca.apply_one(ctx, {"id": 1026, "url": nav_site + "/unsure.html", "title": "DevOps Engineer", "company": "Acme"},
                         F, False, llm, platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(nav_site + "/elsewhere.html")
        clicks = _clicks(probe)
    finally:
        ctx.close()
    assert r["status"] == "unconfirmed" and not r["submission_confirmed"], r
    assert r.get("reason_code") != "browser_action_error" and "NAVIGATION_ERROR" not in r["reason"], r["reason"]
    assert clicks == "1"

def test_b50_browser_error_after_the_drawer_is_checked_once_on_the_posting(browser, nav_site, F, tmp_path, monkeypatch):
    """The live Infosys runs ended in 'browser action failed (NAVIGATION_ERROR)' right after the drawer."""
    from playwright.sync_api import Error as PlaywrightError
    real = nq.answer_drawer

    def drawer_then_navigation_error(*a, **k):
        real(*a, **k)
        raise PlaywrightError("Execution context was destroyed, most likely because of a navigation")
    monkeypatch.setattr(nq, "answer_drawer", drawer_then_navigation_error)
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        r = ca.apply_one(ctx, {"id": 1024, "url": nav_site + "/sent.html", "title": "DevOps Engineer", "company": "Acme"},
                         F, False, llm, platform="naukri", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = ctx.new_page()
        probe.goto(nav_site + "/elsewhere.html")
        clicks = _clicks(probe)
    finally:
        ctx.close()
    assert r["status"] == "applied" and r["submission_confirmed"], (r["status"], r["reason"])
    assert clicks == "1"


def test_an_answer_that_took_longer_than_the_drawer_budget_is_still_sent(page, F, monkeypatch):
    """Owner time is not the bot's work: a question promises 15 minutes, the drawer budget is three."""
    monkeypatch.setattr(nq, "OVERALL_SEC", 6.0)
    page.set_content(drawer_page([{"q": LICENCE_Q, "type": "radio", "options": ["Yes", "No"]}]))

    def slow_owner(question, options):
        page.wait_for_timeout(7000)
        return "No"
    out = nq.answer_drawer(page, F, JOB, ask_user=slow_owner, stop=lambda: False)
    assert out["status"] == "applied" and page.evaluate("window.sent") == ["No"], out


# ---------------------------------------------------------------- notes under a question are no questions
@pytest.mark.parametrize("bubbles, question, hint", [
    (["Hi, thank you for your interest!", "What is your current CTC?", "Please enter the amount in lakhs"], "What is your current CTC?", "Enter in lakhs"),
    (["Notice period", "Enter in days"], "Notice period", "Enter in days"),
    (["Hello", "How are you today?", "Notice period"], "Notice period", ""),
    (["Are you ready for a two year bond?", "Select one"], "Are you ready for a two year bond?", "Select one"),
    (["Enter your current CTC"], "Enter your current CTC", ""),
])
def test_the_question_is_the_bubble_that_asks_and_a_note_below_it_is_its_hint(bubbles, question, hint):
    assert nq._question_of(bubbles) == (question, hint)


def test_a_note_below_the_question_decides_the_unit_and_never_replaces_the_question():
    d = nq._descriptor({"kind": "text", "question": "What is your current CTC?", "hint": "Enter in lakhs", "options": []})
    assert nq._decide(d, {"current_ctc": 450000}, {"company": "Acme"}, None)[:2] == ("fill", "4.5")
    d["hint"] = ""
    assert nq._decide(d, {"current_ctc": 450000}, {"company": "Acme"}, None)[:2] == ("fill", "450000")
    assert nq._decide(d, {"current_ctc": 450000}, {"company": "Acme", "location": "Austin, United States"}, None) is None
