"""Build 51 regression tests for Yash's 4 live-phone bugs (27 Dec 2026):
1. Cardinal Health: job-alert signup form (`af__Form` / `Interest Picker *`) must NOT be mistaken for an
   application form; real `role=combobox` questions with empty options should probe visible choices.
2. ORMAE: LinkedIn Easy Apply native radio fill must handle hidden/re-rendered inputs without 30s hangs,
   and review_inbox must not blame the owner's saved answer when the page failed to accept the fill.
3. Needs-review / attention: count wording tested in Flutter (`b51_ui_fixes_test.dart`).
4. Tarento / 10decoders (Keka): `_salary_context_text` must exclude unselected `<select>` currency options
   (166 currencies including AUD/EUR/USD) while keeping the SELECTED currency, and grouped/decimal integer
   salary verification must accept `5,00,000` / `500000.00`.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab  # noqa: E402
import career_apply_fields as caf  # noqa: E402
import review_inbox  # noqa: E402


def _playwright_or_skip():
    if os.environ.get("JOBHUB_OFFLINE_NO_BROWSER") == "1":
        pytest.skip("offline runner without Chromium")
    pw = pytest.importorskip("playwright.sync_api")
    return pw.sync_playwright


# ---------------------------------------------------------------- Bug 4: Keka salary context & verification
def test_salary_context_ignores_unselected_currency_options_but_keeps_selected():
    sync_playwright = _playwright_or_skip()
    html_inr = """<!doctype html><html><body>
      <h1>Azure DevOps</h1><p>Location: Bengaluru, India. CTC in INR.</p>
      <label for="currentSalary">Current Salary *</label>
      <div class="input-group-custom">
        <select name="currentSalary.currency">
          <option value="AUD">AUD</option>
          <option value="EUR">EUR</option>
          <option value="GBP">GBP</option>
          <option value="INR" selected>INR</option>
          <option value="USD">USD</option>
        </select>
        <input type="text" id="currentSalary" name="currentSalary.amount" required>
      </div>
    </body></html>"""
    html_usd = html_inr.replace('value="INR" selected>INR', 'value="INR">INR').replace(
        'value="USD">USD', 'value="USD" selected>USD'
    ).replace("CTC in INR.", "Global role.")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html_inr)
            txt_inr = cab._salary_context_text(page)
            job_inr = {"location": "KA, India", "description": "", "page_text": txt_inr}
            assert caf.money(600000, "Current Salary *", job=job_inr) == "600000"

            page.set_content(html_usd)
            txt_usd = cab._salary_context_text(page)
            job_usd = {"location": "KA, India", "description": "", "page_text": txt_usd}
            assert caf.money(600000, "Current Salary *", job=job_usd) is None
        finally:
            b.close()


def test_salary_fill_verifies_indian_comma_grouping_and_zero_decimals():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form>
        <label for="cs">Current Salary *</label>
        <input id="cs" type="text" name="currentSalary.amount" required>
      </form>
      <script>
        const el = document.getElementById('cs');
        el.addEventListener('input', () => {
          const d = el.value.replace(/\\D/g, '');
          if (d === '600000') el.value = '6,00,000.00';
          if (d === '600001') el.value = '6,00,000.50';
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            d = next(x for x in descs if "Current Salary" in x["label"])
            assert cab._apply_action(page, d, "fill", "600000") is True
            # Non-zero cents / wrong number must still fail verification.
            assert cab._apply_action(page, d, "fill", "600001") is False
        finally:
            b.close()


def test_probe_combobox_options_captures_dropdown_choices_for_app():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form>
        <label for="cb">Preferred track *</label>
        <input id="cb" type="text" role="combobox" aria-controls="lb" aria-expanded="false" required>
        <div id="lb" role="listbox" style="display:none">
          <div role="option">Cloud Engineering</div>
          <div role="option">Platform SRE</div>
          <div role="option">DevSecOps</div>
        </div>
      </form>
      <script>
        const cb = document.getElementById('cb');
        const lb = document.getElementById('lb');
        cb.addEventListener('click', () => { lb.style.display = 'block'; cb.setAttribute('aria-expanded', 'true'); });
        cb.addEventListener('keydown', e => { if (e.key === 'Escape') { lb.style.display = 'none'; cb.setAttribute('aria-expanded', 'false'); } });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            target = next(x for x in descs if "Preferred track" in x["label"])
            assert target["options"] == []
            cab._probe_combobox_options(page, descs)
            assert [o["text"] for o in target["options"]] == ["Cloud Engineering", "Platform SRE", "DevSecOps"]
            # Dropdown must be closed again after probing.
            assert page.locator("#lb").is_visible() is False
        finally:
            b.close()


def test_set_native_checked_verifies_replaced_radio_node_after_click():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <fieldset id="fs">
        <legend>Hands-on FastAPI? *</legend>
        <div id="wrap">
          <input type="radio" id="r-no" name="q1" value="No" style="position:absolute;opacity:0;width:1px;height:1px">
          <label for="r-no">No</label>
        </div>
      </fieldset>
      <script>
        document.getElementById('r-no').addEventListener('change', () => {
          // Simulate React replacing the <input> node with a fresh checked radio.
          document.getElementById('wrap').innerHTML =
            '<input type="radio" id="r-no-2" name="q1" value="No" checked style="position:absolute;opacity:0;width:1px;height:1px">' +
            '<label for="r-no-2">No</label>';
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            why: dict = {}
            ok = cab._set_native_checked(page, page.locator("#r-no"), True, why=why)
            assert ok is True
            assert page.locator("#r-no-2").is_checked() is True
        finally:
            b.close()


# ---------------------------------------------------------------- Bug 1: Cardinal Health job-alert form
def test_find_form_ignores_job_alert_widget_with_interest_picker():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <h1>Cloud Platforms Engineer</h1>
      <a href="https://cardinalhealth.wd1.myworkdayjobs.com/EXT/job/IND07/Cloud-Platforms-Engineer_20192359/apply">Apply Now</a>
      <form action="#" class="af__Form">
        <label for="email">Email Address *</label>
        <input id="email" name="email" type="email" aria-label="Email Address" aria-required="true">
        <label for="interestPicker">Interest Picker *</label>
        <input id="interestPicker" name="interestPicker" type="text" aria-label="Interest Picker" aria-required="true">
        <input id="rs" type="text" role="combobox" aria-label="Interest Picker" aria-autocomplete="list">
        <label><input type="checkbox" required> By checking this box, you agree to receive recruitment marketing messages.</label>
        <label><input type="checkbox" required> I agree to the Privacy Policy. *</label>
        <button id="interestpicker-add-button" type="button" aria-label="Add job alert">Add</button>
      </form>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            scope, descs = cab._find_form(page)
            assert scope is None and descs == []
        finally:
            b.close()


def test_real_application_form_with_email_and_resume_still_detected():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <h1>Cloud Platforms Engineer</h1>
      <form action="/submit">
        <label for="name">Full Name *</label><input id="name" type="text" required>
        <label for="email">Email *</label><input id="email" type="email" required>
        <label for="resume">Resume *</label><input id="resume" type="file" required>
        <button type="submit">Submit application</button>
      </form>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            scope, descs = cab._find_form(page)
            assert scope is not None and any(d["kind"] == "file" for d in descs)
        finally:
            b.close()


# ---------------------------------------------------------------- Bug 2: ORMAE radio fill + honest error copy
def test_set_native_checked_falls_back_when_label_click_does_not_toggle_radio():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <fieldset>
        <legend>Do you have hands-on experience with FastAPI? *</legend>
        <div>
          <input type="radio" id="r-yes" name="q1" value="Yes" style="position:absolute;opacity:0;width:1px;height:1px">
          <label for="r-yes" onclick="event.preventDefault()"><span>Yes</span></label>
        </div>
        <div>
          <input type="radio" id="r-no" name="q1" value="No" style="position:absolute;opacity:0;width:1px;height:1px">
          <label for="r-no" onclick="event.preventDefault()"><span>No</span></label>
        </div>
      </fieldset>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            why: dict = {}
            ok = cab._set_native_checked(page, page.locator("#r-no"), True, why=why)
            assert ok is True
            assert page.locator("#r-no").is_checked() is True
        finally:
            b.close()


def test_review_inbox_does_not_blame_saved_answer_on_browser_fill_failure():
    result = {
        "status": "unresolved",
        "reason_code": "input_required",
        "reason": "could not fill required field Do you have FastAPI experience?*",
        "field_failure_detail": [
            {"kind": "radio", "role": "", "tag": "input", "act": "choose", "error": "TimeoutError", "required": True}
        ],
    }
    questions = [{"id": 116, "question": "Do you have FastAPI experience?*", "answer": "No"}]
    msg = review_inbox._plain_reason("requires_input", result, questions, "")
    assert "could not" in msg.lower() or "did not accept" in msg.lower()
    assert "check your saved answer" not in msg.lower()


def test_review_inbox_keeps_saved_answer_message_when_no_fill_failure():
    result = {"status": "unresolved", "reason_code": "input_required", "reason": "check answer"}
    questions = [{"id": 1, "question": "Are you authorized?*", "answer": "No"}]
    msg = review_inbox._plain_reason("requires_input", result, questions, "")
    assert msg == "Check your saved answer for this form, then retry."


# ---------------------------------------------------------------- OpenQodex review regressions (Build 51)
def test_salary_context_js_defined_once():
    src = (HUB / "career_apply_js.py").read_text(encoding="utf-8")
    assert src.count("SALARY_CONTEXT_JS =") == 1


def test_salary_context_ignores_hidden_dom_currency_text():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <h1>Platform Engineer</h1>
      <p>Location: Pune, India. Compensation in INR.</p>
      <div style="display:none">Salary: USD 120000</div>
      <div style="visibility:hidden">Range: EUR 90000</div>
      <noscript>Pay: GBP 80000</noscript>
      <label for="cs">Current Salary *</label>
      <input id="cs" type="text" required>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            txt = cab._salary_context_text(page)
            assert "USD" not in txt and "EUR" not in txt and "GBP" not in txt
            job = {"location": "Pune, India", "description": "", "page_text": txt}
            assert caf.money(600000, "Current Salary *", job=job) == "600000"
        finally:
            b.close()


def test_relocate_input_matches_checkbox_value_not_wrong_sibling():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <fieldset>
        <input id="aws" type="checkbox" name="skills" value="AWS">
        <input id="gcp" type="checkbox" name="skills" value="GCP">
        <input id="solo" type="checkbox" name="consent" value="v2">
      </fieldset>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            rel = cab._relocate_input(page, {"kind": "checkbox", "name": "skills", "value": "GCP"})
            assert rel is not None and rel.get_attribute("id") == "gcp"
            missing = cab._relocate_input(page, {"kind": "checkbox", "name": "skills", "value": "Azure"})
            assert missing is None
            solo = cab._relocate_input(page, {"kind": "checkbox", "name": "consent", "value": "v1"})
            assert solo is not None and solo.get_attribute("id") == "solo"
        finally:
            b.close()


def test_set_native_checked_does_not_reclick_attached_input():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <input id="r" type="radio" name="q" value="No">
      <script>
        window.clicks = 0;
        const r = document.getElementById('r');
        r.addEventListener('click', e => { window.clicks++; e.preventDefault(); });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            why: dict = {}
            ok = cab._set_native_checked(page, page.locator("#r"), True, why=why)
            assert ok is False
            # Expect set_checked + dispatch_event("click") + e.click() = 3 (no fourth relocated click on attached node).
            assert why.get("first_error") is not None
            assert page.evaluate("() => window.clicks") == 3
        finally:
            b.close()


def test_probe_combobox_splits_aria_controls_and_ignores_existing_listbox():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <div id="pre" role="listbox"><div role="option">Unrelated</div></div>
      <form>
        <input id="cb1" type="text" role="combobox" aria-controls="other lb1" aria-expanded="false" required>
        <div id="lb1" role="listbox" style="display:none">
          <div role="option">Alpha</div><div role="option">Beta</div>
        </div>
        <input id="cb2" type="text" role="combobox" aria-expanded="false" required>
        <div id="lb2" role="listbox" style="display:none">
          <div role="option">Gamma</div>
        </div>
      </form>
      <script>
        const wire = (cid, lid) => {
          const c = document.getElementById(cid), l = document.getElementById(lid);
          c.addEventListener('click', () => { l.style.display = 'block'; c.setAttribute('aria-expanded', 'true'); });
          c.addEventListener('keydown', e => { if (e.key === 'Escape') { l.style.display = 'none'; c.setAttribute('aria-expanded', 'false'); } });
        };
        wire('cb1', 'lb1');
        wire('cb2', 'lb2');
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            cab._probe_combobox_options(page, descs)
            d1 = next(x for x in descs if x["id"] == "cb1")
            d2 = next(x for x in descs if x["id"] == "cb2")
            assert [o["text"] for o in d1["options"]] == ["Alpha", "Beta"]
            assert [o["text"] for o in d2["options"]] == ["Gamma"]
        finally:
            b.close()


def test_probe_combobox_truncated_over_50_omits_options():
    sync_playwright = _playwright_or_skip()
    opts_html = "".join(f'<div role="option">Choice {i}</div>' for i in range(55))
    html = f"""<!doctype html><html><body>
      <form>
        <input id="cb" type="text" role="combobox" aria-controls="lb" aria-expanded="false" required>
        <div id="lb" role="listbox" style="display:none">{opts_html}</div>
      </form>
      <script>
        const c = document.getElementById('cb'), l = document.getElementById('lb');
        c.addEventListener('click', () => {{ l.style.display = 'block'; c.setAttribute('aria-expanded', 'true'); }});
        c.addEventListener('keydown', e => {{ if (e.key === 'Escape') {{ l.style.display = 'none'; c.setAttribute('aria-expanded', 'false'); }} }});
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            d = next(x for x in descs if x["id"] == "cb")
            cab._probe_combobox_options(page, descs)
            assert d["options"] == []
            assert page.locator("#lb").is_visible() is False
        finally:
            b.close()


def test_probe_combobox_skips_escape_when_no_listbox_opened():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form>
        <input id="cb" type="text" role="combobox" aria-expanded="false" required>
      </form>
      <script>
        window.escaped = false;
        document.getElementById('cb').addEventListener('keydown', e => {
          if (e.key === 'Escape') window.escaped = true;
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            cab._probe_combobox_options(page, descs)
            assert page.evaluate("() => window.escaped") is False
        finally:
            b.close()


def test_review_inbox_optional_fill_failure_keeps_saved_answer_message():
    result = {
        "status": "unresolved",
        "reason_code": "input_required",
        "reason": "check answer",
        "field_failure_detail": [
            {"kind": "text", "role": "", "tag": "input", "act": "fill", "error": "TimeoutError", "required": False}
        ],
    }
    questions = [{"id": 1, "question": "Are you authorized?*", "answer": "No"}]
    msg = review_inbox._plain_reason("requires_input", result, questions, "")
    assert msg == "Check your saved answer for this form, then retry."


def test_relocate_input_matches_omitted_value_as_on():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <input id="r1" type="radio" name="agree">
      <input id="r2" type="radio" name="agree" value="no">
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            rel = cab._relocate_input(page, {"kind": "radio", "name": "agree", "value": "on"})
            assert rel is not None and rel.get_attribute("id") == "r1"
        finally:
            b.close()


def test_probe_combobox_ignores_non_listbox_aria_controls_for_escape():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <p id="helper">Type to search</p>
      <form>
        <input id="cb" type="text" role="combobox" aria-controls="helper" aria-expanded="false" required>
      </form>
      <script>
        window.escaped = false;
        document.getElementById('cb').addEventListener('keydown', e => {
          if (e.key === 'Escape') window.escaped = true;
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            cab._probe_combobox_options(page, descs)
            assert page.evaluate("() => window.escaped") is False
        finally:
            b.close()
