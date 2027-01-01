"""Regression tests for live issues found 2026-12-30:
1. Ashby City/State combobox: never stamps data-ajs-skip on unresolved required field,
   checks saved form_qa answer, and records options when unmatched.
2. Eightfold "resume.pdf Replace" optional dropzone: skips redundant re-upload when held.
3. FIELD_ERRORS_JS: resolves aria-labelledby / wrapper label instead of opaque input-9.
4. CAPTCHA fill dispatches input/change/keyup/blur, and disabled Submit after click keeps unconfirmed.
"""
from __future__ import annotations

from pathlib import Path
import pytest

import career_apply as ca
import career_apply_browser as cb
from ats import onepage


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def _facts(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    return ca.facts({
        "applicant": {
            "name": "Asha Rao",
            "email": "asha@example.com",
            "phone": "+919876543210",
            "resume_path": str(pdf),
            "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
        }
    })


def test_ashby_city_combobox_stays_retryable_and_uses_saved_qa(browser, tmp_path):
    F = _facts(tmp_path)
    page = browser.new_page()
    try:
        page.set_content("""
          <div class="fieldEntry">
            <label for="city">City/State*</label>
            <input id="city" role="combobox" required aria-controls="city-list" placeholder="Start typing...">
            <div id="city-list" role="listbox" style="display:none"></div>
          </div>
          <script>
            const ALL = ['Austin, TX', 'Boston, MA', 'Denver, CO'];
            const inp = document.getElementById('city');
            const list = document.getElementById('city-list');
            function show() {
              const q = inp.value.trim().toLowerCase();
              const hits = q ? ALL.filter(x => x.toLowerCase().includes(q)) : [];
              list.style.display = hits.length ? 'block' : 'none';
              list.innerHTML = hits.map(x => `<div role="option">${x}</div>`).join('');
              for (const el of list.children) {
                el.onclick = () => { inp.value = el.textContent; list.style.display = 'none'; };
              }
            }
            inp.onclick = show;
            inp.oninput = show;
          </script>
        """)
        job = {"id": 1371, "title": "Cloud Engineer", "company": "Acme"}
        assert onepage.prepare("ashby", page, F, job) == ["City/State*"]
        # Must remain retryable (never permanently marked data-ajs-skip).
        assert page.locator("#city").get_attribute("data-ajs-skip") is None

        # Saved answer fills and verifies on the second pass through the same DOM.
        import form_qa
        F.setdefault("qa", {})[form_qa.answer_key("City/State")] = "Austin, TX"
        assert onepage.prepare("ashby", page, F, job) == []
        assert page.locator("#city").input_value() == "Austin, TX"
        assert page.locator("#city").get_attribute("data-ajs-skip") == "1"
        assert "City/State*" not in (job.get("_missing_options") or {})
    finally:
        page.close()


def test_ashby_birth_city_does_not_auto_receive_current_city(browser, tmp_path):
    F = _facts(tmp_path)
    page = browser.new_page()
    try:
        page.set_content("""
          <div class="fieldEntry">
            <label for="bcity">City of birth*</label>
            <input id="bcity" role="combobox" required aria-controls="bcity-list">
            <div id="bcity-list" role="listbox" style="display:none"></div>
          </div>
          <script>
            const inp = document.getElementById('bcity');
            const list = document.getElementById('bcity-list');
            inp.onclick = () => {
              list.style.display = 'block';
              list.innerHTML = '<div role="option">Pune, Maharashtra, India</div>';
              list.firstChild.onclick = () => { inp.value = list.firstChild.textContent; list.style.display = 'none'; };
            };
          </script>
        """)
        assert onepage.prepare("ashby", page, F, {"id": 99, "company": "Acme"}) == ["City of birth*"]
        assert page.locator("#bcity").input_value() == ""
    finally:
        page.close()


def test_ashby_city_state_types_profile_city_even_when_intent_is_state(browser, tmp_path):
    """Live Ncontracts regression: intent('City/State') returns 'state', not 'city',
    so Ashby's search-only combobox previously received typed=None and returned 0 options."""
    F = _facts(tmp_path)
    page = browser.new_page()
    try:
        page.set_content("""
          <div class="fieldEntry">
            <label for="city">City/State*</label>
            <input id="city" role="combobox" required aria-controls="city-list" placeholder="Start typing...">
            <div id="city-list" role="listbox" style="display:none"></div>
          </div>
          <script>
            const ALL = ['Pune, Maharashtra, India', 'Punerot, Vosges, France', 'Austin, TX'];
            const inp = document.getElementById('city');
            const list = document.getElementById('city-list');
            function show() {
              const q = inp.value.trim().toLowerCase();
              const hits = q ? ALL.filter(x => x.toLowerCase().includes(q)) : [];
              list.style.display = hits.length ? 'block' : 'none';
              list.innerHTML = hits.map(x => `<div role="option">${x}</div>`).join('');
              for (const el of list.children) {
                el.onclick = () => { inp.value = el.textContent; list.style.display = 'none'; };
              }
            }
            inp.onclick = show;
            inp.oninput = show;
          </script>
        """)
        job = {"id": 1371, "title": "Cloud Engineer", "company": "Acme"}
        assert onepage.prepare("ashby", page, F, job) == []
        assert page.locator("#city").input_value() == "Pune, Maharashtra, India"
    finally:
        page.close()


def test_ashby_city_combobox_records_available_options_when_unmatched(browser, tmp_path):
    F = _facts(tmp_path)
    page = browser.new_page()
    try:
        page.set_content("""
          <div class="fieldEntry">
            <label for="city">City/State*</label>
            <input id="city" role="combobox" required aria-controls="city-list">
            <div id="city-list" role="listbox" style="display:none"></div>
          </div>
          <script>
            const inp = document.getElementById('city');
            const list = document.getElementById('city-list');
            inp.onclick = () => {
              list.style.display = 'block';
              list.innerHTML = '<div role="option">Austin, TX</div><div role="option">Chicago, IL</div>';
            };
          </script>
        """)
        job = {"id": 1371, "title": "Cloud Engineer", "company": "Acme"}
        assert onepage.prepare("ashby", page, F, job) == ["City/State*"]
        assert job.get("_missing_options", {}).get("City/State*") == ["Austin, TX", "Chicago, IL"]
        assert page.locator("#city").get_attribute("data-ajs-skip") is None
    finally:
        page.close()


def test_field_errors_js_resolves_aria_labelledby_and_wrapper_label(browser):
    page = browser.new_page()
    try:
        page.set_content("""
          <form>
            <span id="lbl9">Preferred work location</span>
            <input id="input-9" aria-labelledby="lbl9" aria-invalid="true">
            <div class="form-group">
              <label>Current notice period (days)</label>
              <input id="input-12" aria-invalid="true">
            </div>
          </form>
        """)
        errs = cb._field_errors(page)
        assert any("Preferred work location" in e for e in errs), errs
        assert any("Current notice period (days)" in e for e in errs), errs
        assert not any(e.startswith("input-9:") or e.startswith("input-12:") for e in errs), errs
    finally:
        page.close()


def test_optional_resume_replace_dropzone_is_skipped_when_already_held(browser, tmp_path):
    F = _facts(tmp_path)
    uploads = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    html = """
      <h1>Cloud Engineer</h1>
      <form>
        <div class="upload-box">
          <label for="res-up">resume.pdf Replace</label>
          <input id="res-up" type="file" name="resume">
          <span>resume.pdf</span>
        </div>
        <label for="fn">First name*</label><input id="fn" name="firstName" required>
        <label for="ln">Last name*</label><input id="ln" name="lastName" required>
        <label for="em">Email*</label><input id="em" type="email" name="email" required>
        <button type="submit">Submit application</button>
      </form>
      <script>
        document.getElementById('res-up').addEventListener('change', () => fetch('/__event/upload'));
      </script>
    """
    def route(r):
        if "/__event/upload" in r.request.url:
            uploads.append(1)
            return r.fulfill(status=204, body="")
        if r.request.url.startswith("https://careers.acme.test/"):
            return r.fulfill(status=200, content_type="text/html", body=html)
        return r.abort()
    ctx.route("**/*", route)
    try:
        res = ca.apply_one(ctx, {"id": 1316, "url": "https://careers.acme.test/job/1",
                                 "title": "Cloud Engineer", "company": "Acme"},
                           F, dry=True, shot_dir=tmp_path / "shots", step_pause_ms=50)
        assert uploads == [], (uploads, res)
        assert not any("resume.pdf" in f.lower() for f in res.get("field_failures") or []), res
        assert res["status"] == "dry_filled", res
    finally:
        ctx.close()


def test_captcha_events_and_disabled_submit_stays_unconfirmed(browser, tmp_path):
    F = _facts(tmp_path)
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    html = """
      <h1>DevOps Engineer</h1>
      <form onsubmit="return false;">
        <label for="fn">First name*</label><input id="fn" name="firstName" required>
        <label for="em">Email*</label><input id="em" type="email" name="email" required>
        <div>
          <img alt="captcha" width="120" height="40" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=">
          <label for="cap">Enter captcha*</label>
          <input id="cap" name="captcha" required>
        </div>
        <button id="sub" type="button">Apply Now</button>
      </form>
      <script>
        const cap = document.getElementById('cap');
        for (const ev of ['input', 'change', 'keyup', 'blur']) {
          cap.addEventListener(ev, () => fetch('/__event/' + ev));
        }
        document.getElementById('sub').onclick = () => {
          document.getElementById('sub').disabled = true;
          fetch('/__event/submit', {method:'POST'});
        };
      </script>
    """
    def route(r):
        if "/__event/" in r.request.url:
            events.append(r.request.url.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        if r.request.url.startswith("https://careers.acme.test/"):
            return r.fulfill(status=200, content_type="text/html", body=html)
        return r.abort()
    ctx.route("**/*", route)

    def ask_user(prompt, options, image=None):
        return "AB12C"
    ask_user.accepts_image = True

    try:
        res = ca.apply_one(ctx, {"id": 961, "url": "https://careers.acme.test/job/961",
                                 "title": "DevOps Engineer", "company": "Acme"},
                           F, dry=False, ask_user=ask_user, shot_dir=tmp_path / "shots", step_pause_ms=50)
        for ev in ("input", "change", "keyup", "blur", "submit"):
            assert ev in events, (events, res)
        assert res["status"] == "unconfirmed", res
        assert res["submission_attempted"] is True, res
        assert res.get("submit_button_disabled_after") is True, res
        assert "submit button appeared disabled" in res["reason"], res
    finally:
        ctx.close()
