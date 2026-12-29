"""Build 74 regression tests: Eightfold combobox click-before-fill, Oracle form-footer buttons,
Workday post-login render wait & verification wording, and Groq gpt-oss reasoning_effort default."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from conftest import launch_chromium

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import account_step
import career_apply_browser as cab
import career_apply_js as js
import llm


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


# Eightfold AI combobox stays collapsed (no visible options) if fill() is called without clicking first.
EIGHTFOLD_COMBOBOX_HTML = """<!doctype html>
<html><body>
  <form>
    <label id="sal_label" for="input-8">Title</label>
    <input id="input-8" role="combobox" type="text" aria-labelledby="sal_label"
           aria-controls="list-6" aria-expanded="false" aria-required="true"
           placeholder="No selection" value="" style="width:160px;height:28px;display:inline-block">
    <ul id="list-6" role="listbox" style="display:none">
      <li><button type="button" role="option" id="opt-0">Miss</button></li>
      <li><button type="button" role="option" id="opt-1">Mr.</button></li>
      <li><button type="button" role="option" id="opt-2">Mrs.</button></li>
    </ul>
    <script>
      const inp = document.getElementById('input-8');
      const lb = document.getElementById('list-6');
      const opts = [...lb.querySelectorAll('[role=option]')];
      let armed = false;
      inp.addEventListener('click', () => {
        armed = true;
        lb.style.display = 'block';
        inp.setAttribute('aria-expanded', 'true');
      });
      inp.addEventListener('input', () => {
        if (!armed) return; // mimics Eightfold: bare fill('Mr.') leaves dropdown collapsed
        const q = inp.value.trim().toLowerCase();
        lb.style.display = 'block';
        inp.setAttribute('aria-expanded', 'true');
        for (const o of opts) {
          o.style.display = (!q || o.textContent.toLowerCase().includes(q)) ? 'block' : 'none';
        }
      });
      for (const o of opts) {
        o.addEventListener('click', () => {
          inp.value = o.textContent;
          lb.style.display = 'none';
          inp.setAttribute('aria-expanded', 'false');
        });
      }
    </script>
  </form>
</body></html>
"""

ORACLE_FORM_FOOTER_HTML = """<!doctype html>
<html><body>
  <main>
    <form>
      <label for="primary-email-0">Email Address</label>
      <input id="primary-email-0" name="primary-email" type="email" required style="width:220px;height:28px">
      <label><input id="legal-disclaimer-checkbox" type="checkbox" required> I agree with the terms and conditions</label>
      <footer class="apply-flow-pagination__buttons">
        <button id="oracle-next" type="submit">NEXT</button>
      </footer>
    </form>
  </main>
  <footer id="site-footer">
    <form>
      <button id="footer-sub" type="submit">Subscribe</button>
    </form>
  </footer>
</body></html>
"""


def test_eightfold_combobox_clicked_before_fill(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.set_content(EIGHTFOLD_COMBOBOX_HTML)
        descs = page.evaluate(js.COLLECT_JS)
        title_desc = next(d for d in descs if d.get("id") == "input-8")
        ok = cab._apply_action(page, title_desc, "fill", "Mr.")
        assert ok is True
        assert page.locator("#input-8").input_value() == "Mr."
        assert page.locator("#input-8").get_attribute("aria-expanded") == "false"
    finally:
        ctx.close()


def test_buttons_js_keeps_form_footer_next_and_excludes_site_footer(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.set_content(ORACLE_FORM_FOOTER_HTML)
        btns = page.evaluate(js.BUTTONS_JS)
        ids = {b.get("id") for b in btns}
        assert "oracle-next" in ids
        assert "footer-sub" not in ids
    finally:
        ctx.close()


def test_reach_form_waits_for_spa_render_after_login(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    url = "https://acme.wd3.myworkdayjobs.com/en-US/Careers/job/Remote/SRE_R-123/apply/applyManually"
    delayed_html = """<!doctype html><html><body>
      <header><button type="button">candidate@example.com</button></header>
      <main id="root"></main>
      <script>
        setTimeout(() => {
          document.getElementById('root').innerHTML = `
            <div data-automation-id="progressBarActiveStep">My Information</div>
            <form>
              <label for="fn">First Name</label><input id="fn" type="text" required>
              <label for="ln">Last Name</label><input id="ln" type="text" required>
              <label for="em">Email</label><input id="em" type="email" required>
              <button type="button">Save and Continue</button>
            </form>`;
        }, 1200);
      </script>
    </body></html>"""
    try:
        ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=delayed_html)
                  if r.request.url == url else r.abort())
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        res = {"application_method": "career", "ats": "workday", "submission_attempted": False}
        job = {"title": "SRE", "company": "Acme", "url": url}
        _, scope, descs = cab._reach_form(ctx, page, job, res, check_title=False)
        assert scope is not None
        assert len(descs) >= 3
    finally:
        ctx.close()


def test_workday_verify_text_matches_email_has_been_sent():
    assert account_step.VERIFY_TEXT_RX.search("An email has been sent to verify your account.")
    assert account_step.VERIFY_TEXT_RX.search("A verification email was sent.")
    assert account_step.VERIFY_TEXT_RX.search("Please confirm your email address.")


def test_groq_gpt_oss_defaults_reasoning_effort_low():
    captured = []

    def fake_http(url, payload, headers, timeout):
        captured.append(payload)
        return {"choices": [{"message": {"content": '{"ok": true}'}}], "usage": {}}

    with patch.object(llm, "_http_json", side_effect=fake_http), patch.object(llm, "_openai_key", return_value="k"):
        llm._openai("hi", {"base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b"})
        llm._openai("hi", {"base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b", "reasoning_effort": "medium"})
        llm._openai("hi", {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3.5-flash-lite"})

    assert captured[0].get("reasoning_effort") == "low"
    assert captured[1].get("reasoning_effort") == "medium"
    assert "reasoning_effort" not in captured[2]


def test_any_career_portal_account_required_triggers_signin_and_saves(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    job_url = "https://careers.example.com/jobs/42"
    home_url = "https://careers.example.com/candidate/home"
    job_html = """<!doctype html><html><body>
      <h1>Platform Engineer</h1>
      <button type="button" id="open-signin" onclick="document.getElementById('dlg').style.display='block'">Sign In</button>
      <div id="dlg" role="dialog" style="display:none">
        <form onsubmit="event.preventDefault(); location.href='""" + home_url + """';">
          <label for="em">Email</label><input id="em" type="email">
          <label for="pw">Password</label><input id="pw" type="password">
          <button type="submit">Sign In</button>
        </form>
      </div>
    </body></html>"""
    home_html = "<!doctype html><html><body><h1>Candidate Home</h1></body></html>"
    applied_html = """<!doctype html><html><body>
      <h1>Platform Engineer</h1>
      <form id="application-form">
        <label for="fn">First Name</label><input id="fn" type="text" required>
        <label for="ln">Last Name</label><input id="ln" type="text" required>
        <label for="em">Email</label><input id="em" type="email" required>
        <label for="ph">Phone</label><input id="ph" type="tel" required>
        <button type="submit">Submit Application</button>
      </form>
    </body></html>"""
    state = {"authed": False}

    def handle(route):
        if route.request.url == job_url:
            body = applied_html if state["authed"] else job_html
            route.fulfill(status=200, content_type="text/html", body=body)
        elif route.request.url == home_url:
            state["authed"] = True
            route.fulfill(status=200, content_type="text/html", body=home_html)
        else:
            route.abort()

    called = {"account": 0}

    def fake_account(page):
        called["account"] += 1
        page.locator("#em").fill("candidate@example.com")
        page.locator("#pw").fill("Secret1234!")
        page.locator("#dlg button[type=submit]").click()
        page.wait_for_url(home_url, timeout=5000)
        return "ok"

    try:
        ctx.route("**/*", handle)
        job = {"id": 42, "title": "Platform Engineer", "company": "Example", "url": job_url}
        facts = {"name": "Asha Rao", "first": "Asha", "last": "Rao", "email": "candidate@example.com", "phone": "+919000000000"}
        res = cab.apply_one(ctx, job, facts, dry=True, account=fake_account)
        assert called["account"] == 0  # dry run never creates/signs in to accounts
        res_live = cab.apply_one(ctx, job, facts, dry=False, account=fake_account, step_pause_ms=50)
        assert called["account"] == 1
        # Returned from Candidate Home back to job_url and reached the real application form.
        assert res_live["status"] in ("unresolved", "applied", "unconfirmed", "error")
        assert res_live.get("reason_code") != "account_required"
    finally:
        ctx.close()


def test_account_step_signs_in_with_newly_created_account_after_verify():
    calls = []
    pw_checks = iter([True, True, True, False, False])  # init, post-pw, still-login -> signs in -> post-signin, cleared
    saved = {"email": "asha@example.com", "password": "GeneratedPassword1!"}
    with (
        patch.object(account_step, "_blockers", side_effect=lambda p: {"challenge": False, "denied": False, "password": next(pw_checks), "body": ""}),
        patch.object(account_step, "_scope", return_value=(None, [])),
        patch.object(account_step, "kind", return_value="login"),
        patch.object(account_step, "_password_step", return_value="ok"),
        patch.object(account_step, "_verify", return_value="ok"),
        patch.object(account_step, "_sign_in", side_effect=lambda p, acct, **kw: (calls.append(acct), "ok")[1]),
        patch.object(account_step.site_accounts, "get", side_effect=[None, saved]),
        patch.object(account_step, "_stopped", return_value=False),
    ):
        assert account_step.run(object(), {"email": "asha@example.com"}, "careers.example.com", dry=False) == "ok"
    assert calls == [saved]

