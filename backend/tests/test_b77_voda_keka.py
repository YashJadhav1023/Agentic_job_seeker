"""Systemic Build 77 tests covering all 4 permanent cross-ATS fixes:
1. Universal CMP overlay dismissal via _safe_click() (OneTrust/Cookiebot/Didomi/etc.) across combobox & radio.
2. Universal body-portal combobox option lookup outside <form> scope (React/Angular/MUI/Eightfold/Workday/Oracle).
3. Dynamic vendor + employer data-processing consent stripping across any ATS (zero hardcoded single-vendor list).
4. Universal submit_disabled -> form_qa.record_unanswered() feedback loop (skips middle/file/marketing).
"""
from __future__ import annotations

import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab
import career_apply_decide as cad
import form_qa


def _checkbox(label: str, required: bool = False) -> dict:
    return {
        "kind": "checkbox",
        "type": "checkbox",
        "tag": "input",
        "label": label,
        "name": "consent",
        "id": "c",
        "required": required,
        "value": "1",
        "checked": False,
        "maxlength": 0,
        "role": "",
        "autocomplete": "",
        "options": [],
        "i": "e1",
    }


def test_generic_vendor_and_employer_consent_across_ats():
    # Keka
    keka = (
        "By applying, you hereby accept the data processing terms under the "
        "Privacy policy of CLARANET INDIA PRIVATE LIMITED and the Privacy policy of Keka , "
        "and give consent to the processing of your data as part of this job application."
    )
    assert cad.decide(
        _checkbox(keka), {"qa": {}},
        {"company": "CLARANET INDIA", "url": "https://claranet.keka.com/careers/jobdetails/169831"}, None
    )[0] == "check"

    # Workday (derived dynamically from myworkdayjobs.com -> workday)
    wd = (
        "By applying, you hereby accept the data processing terms under the "
        "Privacy policy of Acme Corp and the Privacy policy of Workday "
        "and give consent to the processing of your data as part of this job application."
    )
    assert cad.decide(
        _checkbox(wd), {"qa": {}},
        {"company": "Acme Corp", "url": "https://acme.wd3.myworkdayjobs.com/en-US/careers/job/123"}, None
    )[0] == "check"

    # Oracle Cloud (derived dynamically from ats='oracle')
    orc = (
        "By applying, you hereby accept the data processing terms under the "
        "Privacy policy of Global Bank and the Privacy policy of Oracle "
        "and give consent to the processing of your data as part of this job application."
    )
    assert cad.decide(
        _checkbox(orc), {"qa": {}},
        {"company": "Global Bank", "ats": "oracle", "url": "https://fa-ex.oraclecloud.com/hcmUI/CandidateExperience"}, None
    )[0] == "check"

    # Safety guards: foreign company, extra clause, or unmarked broad T&C must NOT be auto-ticked.
    for bad in (
        keka.replace("CLARANET INDIA PRIVATE LIMITED", "EVILCORP"),
        keka + " and agree to a background check",
        keka + " and keep my data in your talent pool",
        "Yes, I have read and consent to the terms and conditions.",
    ):
        assert cad.decide(
            _checkbox(bad), {"qa": {}},
            {"company": "CLARANET INDIA", "url": "https://claranet.keka.com/careers/jobdetails/169831"}, None
        )[0] != "check", bad


def test_safe_click_overlay_and_body_portal_combobox_in_chromium():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        page.set_content("""
        <!doctype html><html><body>
          <form id="app-form">
            <label for="cb">Title *</label>
            <input id="cb" type="text" role="combobox" aria-expanded="false" aria-controls="portal-list"
                   style="width:200px;height:32px;display:block">
            <div role="radio" id="r-yes" aria-checked="false" style="width:80px;height:32px;margin-top:8px">Yes</div>
          </form>
          <!-- Dropdown portal mounted directly under <body> OUTSIDE <form> -->
          <ul id="portal-list" role="listbox" style="display:none;position:relative;margin:0;padding:0;list-style:none">
            <li role="option" style="padding:6px">Miss</li>
            <li role="option" style="padding:6px">Mr.</li>
            <li role="option" style="padding:6px">Ms.</li>
          </ul>
          <!-- Late OneTrust-style dark backdrop covering the whole form -->
          <div id="onetrust-consent-sdk">
            <div class="onetrust-pc-dark-filter" style="position:fixed;inset:0;z-index:2147483645;background:rgba(0,0,0,0.4)"></div>
            <div id="onetrust-banner-sdk" style="position:fixed;bottom:0;left:0;right:0;z-index:2147483646;background:#fff;padding:12px">
              <button id="onetrust-reject-all-handler" type="button">Reject All</button>
            </div>
          </div>
          <script>
            document.getElementById('onetrust-reject-all-handler').addEventListener('click', () => {
              document.getElementById('onetrust-consent-sdk').style.display = 'none';
            });
            const cb = document.getElementById('cb');
            const list = document.getElementById('portal-list');
            cb.addEventListener('click', () => {
              cb.setAttribute('aria-expanded', 'true');
              list.style.display = 'block';
            });
            list.querySelectorAll('[role=option]').forEach(li => {
              li.addEventListener('click', () => {
                cb.value = li.textContent.trim();
                cb.setAttribute('aria-expanded', 'false');
                list.style.display = 'none';
              });
            });
            const r = document.getElementById('r-yes');
            r.addEventListener('click', () => r.setAttribute('aria-checked', 'true'));
          </script>
        </body></html>
        """)
        form_scope = page.locator("#app-form")
        descs = cab._collect(form_scope)
        t_d = next(d for d in descs if "Title" in (d.get("label") or ""))
        assert cab._apply_action(form_scope, t_d, "fill", "Mr.") is True
        assert page.locator("#cb").input_value() == "Mr."
        # Overlay was dismissed once by _safe_click() and subsequent radio click succeeds seamlessly.
        r_loc = form_scope.locator("#r-yes")
        cab._safe_click(page, r_loc, timeout=3000)
        assert r_loc.get_attribute("aria-checked") == "true"
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_record_unfilled_questions_captures_blockers_and_skips_noise(monkeypatch):
    recorded = []
    monkeypatch.setattr(form_qa, "record_unanswered", lambda lbl, opts, comp, **kw: recorded.append(lbl))
    descs = [
        {"kind": "text", "label": "Middle Name", "value": "", "options": []},
        {"kind": "text", "label": "How many years of experience in AWS Cloud", "value": "", "options": []},
        {"kind": "file", "label": "Resume", "uploaded": False, "options": []},
        {"kind": "checkbox", "label": "Send me marketing emails and job alerts", "checked": False, "options": []},
        {"kind": "checkbox", "label": "Yes, I have read and consent to the terms and conditions.", "checked": False, "options": []},
        {"kind": "text", "label": "First Name", "value": "Yash", "options": []},
    ]
    cab._record_unfilled_questions(descs, {"id": 1085, "company": "CLARANET INDIA", "title": "SRE", "url": "https://claranet.keka.com/x"})
    assert recorded == [
        "How many years of experience in AWS Cloud",
        "Yes, I have read and consent to the terms and conditions.",
    ]
