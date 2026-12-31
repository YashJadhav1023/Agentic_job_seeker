"""Offline acceptance checks for the Naukri drawer and LinkedIn Easy Apply.
Place in backend/tests/ in an isolated checkout. Only synthetic pages and facts
are used. A failing assertion describes a required behavior, not an expected bug.
"""
import time

import pytest

import career_apply_browser as cb
import career_apply_decide as answers
import form_qa
import naukri_questions as nq
from test_career_apply import fixture_url, site
from test_naukri_questions import (
    F, JOB, LICENCE_Q, _text_field, browser, drawer_page, isolated, page,
)
from test_r7_easyapply import wizard

SKILL_PROMPTS = (
    "How many years of experience do you have with Kubernetes and Helm?",
    "How many years of experience do you have working with AWS?",
)


@pytest.mark.parametrize("label", SKILL_PROMPTS)
def test_linkedin_no_total_years_for_unknown_skills(F, label):
    facts = dict(F, years=7, skill_years={}, qa={}, resume_text="")
    action, value, source = answers.decide(
        _text_field(label), facts, dict(JOB, application_method="linkedin"), ask=None
    )
    assert action == "unresolved", (action, value, source)


@pytest.mark.parametrize("label", SKILL_PROMPTS)
def test_naukri_no_total_years_for_unknown_skills(F, label):
    facts = dict(F, years=7, skill_years={}, qa={}, resume_text="")
    assert nq._decide(_text_field(label), facts, JOB, ask=None) is None


def test_total_experience_still_works(F):
    field = _text_field("How many years of total experience do you have?")
    assert answers.decide(field, dict(F, years=7), JOB)[:2] == ("fill", "7")


def test_linkedin_exact_company_answer_beats_generic_skills(F):
    label = "Which monitoring tools do you use?"
    facts = dict(F, qa={form_qa.answer_key(label): "Grafana"})
    choice = answers.decide(
        _text_field(label), facts, dict(JOB, application_method="linkedin"), ask=None
    )
    assert choice[:2] == ("fill", "Grafana"), choice


def test_naukri_native_dropdown(page, F):
    # No outbound request. The fake Save button records only a local string.
    page.set_content("""
    <div class="chatbot_Drawer">
      <div class="chatbot_ListItem botItem"><div class="msg">Are you willing to relocate?</div></div>
      <select id="choice"><option disabled selected>Select</option>
        <option value="n">No</option><option value="y">Yes</option></select>
      <button class="sendMsg" onclick="window.choiceSent=document.getElementById('choice').value;
       document.body.innerHTML='You have successfully applied to &quot;DevOps Engineer&quot;'">Save</button>
    </div>""")
    result = nq.answer_drawer(page, F, JOB, stop=lambda: False, deadline=time.monotonic() + 4)
    assert page.evaluate("window.choiceSent || null") == "y", result
    assert result["status"] == "applied" and result["answered"] == 1


def test_naukri_stop_while_waiting_for_owner(page, F):
    # Inject a local flag. Never read, create or remove the real STOP file.
    page.set_content(drawer_page([{"q": LICENCE_Q, "type": "radio", "options": ["Yes", "No"]}]))
    flags = {"stop": False}

    def owner_reply(question, options):
        flags["stop"] = True
        return "No"

    result = nq.answer_drawer(page, F, JOB, ask_user=owner_reply,
                              stop=lambda: flags["stop"], deadline=time.monotonic() + 6)
    assert flags["stop"]
    assert page.evaluate("window.sent") == [], result
    assert result["status"] == "stopped"


def test_naukri_wait_for_reply_options_reordered(page, F):
    # A framework rerender swaps the options while the owner answers.
    page.set_content(drawer_page([{"q": LICENCE_Q, "type": "radio", "options": ["Yes", "No"]}]))

    def owner_reply(question, options):
        page.evaluate("""() => {
          const c = document.querySelector('.singleselect-radiobutton-container');
          const second = c.querySelectorAll('label')[1];
          c.prepend(second);
        }""")
        return "No"

    result = nq.answer_drawer(page, F, JOB, ask_user=owner_reply,
                              stop=lambda: False, deadline=time.monotonic() + 6)
    sent = page.evaluate("window.sent")
    assert sent == ["No"] or (sent == [] and result["status"] in
                               {"stalled", "requires_input", "stopped"}), (sent, result)


def test_linkedin_stuck_next_has_safe_diagnostics(browser, site, F, tmp_path, monkeypatch):
    # Reuse the project's local Easy Apply fixture with a Next button that does nothing.
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 400)
    html = wizard('<button type="button">Next</button>', "Review", "")
    url = fixture_url(tmp_path, site, "no-next.html", html)
    context = browser.new_context()
    context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(site + "/") else r.abort())
    try:
        result = cb.apply_one(context, dict(JOB, url=url, application_method="linkedin"),
                              F, True, platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        context.close()
    assert result.get("reason_code") == "step_stuck", result
    assert not result.get("submission_attempted") and not result.get("submission_confirmed")
    # Proposed safe result contract. Adapt field naming to the project if needed.
    diagnostic = result.get("step_diagnostics") or {}
    assert diagnostic.get("controls"), "Record control type and validation state at the stuck step"
    assert "alex@example.com" not in str(diagnostic)


def test_naukri_stop_while_save_is_disabled(page, F):
    page.set_content(drawer_page([{"q": "What is your notice period (in days)?", "type": "text"}]))
    page.wait_for_selector(".textArea")
    # The simulated owner pauses after typing, while Save is still disabled.
    page.evaluate("""() => {
        window.paused = false;
        document.querySelector('.textArea').addEventListener('input', () => {
            window.paused = true;
            enable(false);
            setTimeout(() => enable(true), 500);
        });
    }""")
    result = nq.answer_drawer(page, F, JOB, stop=lambda: page.evaluate("window.paused"),
                              deadline=time.monotonic() + 6)
    assert page.evaluate("window.paused")
    assert page.evaluate("window.sent") == [], result
    assert result["status"] == "stopped"


def test_linkedin_known_aws_years_in_browser(browser, site, F, tmp_path):
    html = wizard(
        """<button type="button" onclick="localStorage.setItem('answer',document.getElementById('yrs').value);
        s1.remove(); f1.remove(); s2.hidden=false; f2.hidden=false">Next</button>""",
        "Review your application",
        """<button onclick="localStorage.setItem('submit','yes')">Submit application</button>""",
        extra="""<label for="yrs">How many years of experience do you have working with AWS?</label>
        <input type="number" id="yrs" required>""",
    )
    url = fixture_url(tmp_path, site, "skills.html", html)
    context = browser.new_context()
    context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(site + "/") else r.abort())
    try:
        # The page shows the address of the account; an address the profile does not know would rightly be asked about first.
        facts = dict(F, years=7, skill_years={"aws": 2}, email="alex@example.com")
        result = cb.apply_one(context, dict(JOB, url=url, application_method="linkedin"),
                              facts, True, platform="linkedin", shot_dir=tmp_path / "shots", step_pause_ms=20)
        probe = context.new_page()
        probe.goto(url)
        assert probe.evaluate("localStorage.getItem('submit')") is None
        assert result["status"] == "dry_filled", result
        assert probe.evaluate("localStorage.getItem('answer')") == "2"
    finally:
        context.close()


def test_naukri_known_aws_years_in_drawer(page, F):
    page.set_content(drawer_page([{"q": SKILL_PROMPTS[1], "type": "text"}]))
    facts = dict(F, years=7, skill_years={"aws": 2})
    result = nq.answer_drawer(page, facts, JOB, stop=lambda: False, deadline=time.monotonic() + 6)
    assert page.evaluate("window.sent") == ["2"], result
    assert result["status"] == "applied" and result["answered"] == 1
