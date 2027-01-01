"""Systemic regression tests for readonly non-text inputs, custom radiogroup labels,
unnamed radio groups, and the pre-submit unanswered-required gate (all portals)."""
from __future__ import annotations

import pytest

import career_apply as ca
import career_apply_browser as cb


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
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


def test_readonly_radios_checkboxes_selects_collected_while_readonly_text_skipped(browser):
    page = browser.new_page()
    try:
        page.set_content("""
          <form>
            <label for="ro-txt">Locked code</label>
            <input id="ro-txt" type="text" readonly value="ABC">

            <div class="grid-row">
              <label id="priv_label" for="priv_group" class="required-3upJY">
                <span>Make My Profile Visible to</span>
              </label>
              <div role="radiogroup" id="priv_group" aria-labelledby="missing_legend">
                <div class="radio-module_selector__tTwv3">
                  <input id="priv_all" name="priv" type="radio" readonly aria-required="true" value="all">
                  <label for="priv_all" aria-hidden="true">
                    <span class="radio-module_selector-label__jAzDf">Any company recruiter worldwide</span>
                  </label>
                </div>
                <div class="radio-module_selector__tTwv3">
                  <input id="priv_local" name="priv" type="radio" readonly aria-required="true" value="local">
                  <label for="priv_local" aria-hidden="true">
                    <span class="radio-module_selector-label__jAzDf">Only recruiters managing jobs I apply to</span>
                  </label>
                </div>
              </div>
            </div>

            <div>
              <p>You can choose whether you would like to opt out of the use of AI as part of your application review.</p>
              <div class="radio-module_selector__tTwv3">
                <input id="ai_no" name="ai_opt" type="radio" readonly aria-required="true" value="false">
                <label for="ai_no" aria-hidden="true">
                  <span class="radio-module_selector-label__jAzDf">Yes, use AI to help highlight my relevant skills</span>
                </label>
              </div>
              <div class="radio-module_selector__tTwv3">
                <input id="ai_yes" name="ai_opt" type="radio" readonly aria-required="true" value="true">
                <label for="ai_yes" aria-hidden="true">
                  <span class="radio-module_selector-label__jAzDf">No, I would like to opt out of the use of AI tools</span>
                </label>
              </div>
            </div>

            <label><input id="agree" type="checkbox" readonly required> I accept terms</label>
            <label for="sel">Country</label>
            <select id="sel" readonly required><option value="in">India</option></select>
          </form>
        """)
        descs = cb._collect(page)
        assert not any(d.get("label") == "Locked code" for d in descs), descs
        radios = [d for d in descs if d["kind"] == "radio"]
        assert len(radios) == 2, radios
        priv = next(r for r in radios if r["name"] == "priv")
        ai = next(r for r in radios if r["name"] == "ai_opt")
        assert priv["required"] is True and "Make My Profile Visible to" in priv["label"], priv
        assert [o["text"] for o in priv["options"]] == [
            "Any company recruiter worldwide",
            "Only recruiters managing jobs I apply to",
        ], priv["options"]
        assert ai["required"] is True and "opt out of the use of AI" in ai["label"], ai
        assert "Yes, use AI" not in ai["label"], ai
        assert any(d["id"] == "agree" for d in descs), descs
        assert any(d["id"] == "sel" for d in descs), descs
    finally:
        page.close()


def test_unnamed_radio_group_is_collected_once(browser):
    page = browser.new_page()
    try:
        page.set_content("""
          <form>
            <fieldset>
              <legend>Preferred shift*</legend>
              <label><input type="radio" required value="day"> Day</label>
              <label><input type="radio" required value="night"> Night</label>
            </fieldset>
          </form>
        """)
        radios = [d for d in cb._collect(page) if d["kind"] == "radio"]
        assert len(radios) == 1, radios
        assert len(radios[0]["options"]) == 2 and radios[0]["required"] is True
    finally:
        page.close()


def test_presubmit_gate_blocks_submit_on_missed_required_radio(browser, tmp_path, monkeypatch):
    F = _facts(tmp_path)
    events = []
    # Force COLLECT_JS to miss the radio group, proving the pre-submit gate alone prevents Submit.
    orig_collect = cb._collect
    monkeypatch.setattr(cb, "_collect", lambda sc: [d for d in orig_collect(sc) if d["kind"] != "radio"])

    html = """
      <h1>Cloud Engineer</h1>
      <form onsubmit="return false;">
        <label for="fn">First name*</label><input id="fn" name="firstName" required>
        <label for="ln">Last name*</label><input id="ln" name="lastName" required>
        <label for="em">Email*</label><input id="em" type="email" name="email" required>
        <fieldset>
          <legend>Visibility choice*</legend>
          <label><input type="radio" name="vis" aria-required="true" value="all"> All recruiters</label>
          <label><input type="radio" name="vis" aria-required="true" value="job"> Only this job</label>
        </fieldset>
        <button id="sub" type="button" onclick="fetch('/__event/submit', {method:'POST'})">Submit application</button>
      </form>
    """
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    def route(r):
        if "/__event/" in r.request.url:
            events.append(r.request.url.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        if r.request.url.startswith("https://careers.acme.test/"):
            return r.fulfill(status=200, content_type="text/html", body=html)
        return r.abort()
    ctx.route("**/*", route)
    try:
        res = ca.apply_one(ctx, {"id": 999, "url": "https://careers.acme.test/job/999",
                                 "title": "Cloud Engineer", "company": "Acme"},
                           F, dry=False, shot_dir=tmp_path / "shots", step_pause_ms=50)
        assert events == [], (events, res)
        assert res["status"] == "unresolved" and res["reason_code"] == "input_required", res
        assert res["submission_attempted"] is False, res
        assert "Visibility choice*" in (res.get("missing_questions") or []), res
    finally:
        ctx.close()


def test_presubmit_gate_allows_answered_radio_and_grouped_checkbox(browser, tmp_path):
    # One gate since the shared page reader: career_apply_blanks.gaps() lists what is still missing, UNANSWERED_REQUIRED_JS goes away.
    import career_apply_blanks as blanks
    page = browser.new_page()
    try:
        page.set_content("""
          <form>
            <fieldset>
              <legend>Visibility*</legend>
              <label><input type="radio" name="vis" required checked value="all"> All</label>
              <label><input type="radio" name="vis" required value="job"> Only this job</label>
            </fieldset>
            <fieldset>
              <legend>Regions*</legend>
              <label><input type="checkbox" name="reg" required checked> India</label>
              <label><input type="checkbox" name="reg" required> Remote</label>
            </fieldset>
          </form>
        """)
        assert blanks.gaps(page) == []
    finally:
        page.close()


def test_opacity_zero_radio_with_aria_hidden_label_collected_and_gated(browser):
    """The real radio is transparent and its drawn label is aria-hidden: read, required, and a gap until it is answered."""
    import career_apply_blanks as blanks
    page = browser.new_page()
    try:
        page.set_content("""
          <style>.opt{position:relative;height:32px} .opt input{position:absolute;opacity:0;width:320px;height:32px;margin:0}</style>
          <form>
            <div>
              <label for="ai_grp">AI-Assisted Application Review*</label>
              <div role="radiogroup" id="ai_grp">
                <div class="opt"><input type="radio" id="ai_y" name="ai" value="yes" required><label for="ai_y" aria-hidden="true">Yes, use AI</label></div>
                <div class="opt"><input type="radio" id="ai_n" name="ai" value="no" required><label for="ai_n" aria-hidden="true">No, opt out</label></div>
              </div>
            </div>
            <div style="display:none">
              <div role="radiogroup" aria-label="Hidden question*">
                <input type="radio" id="h_y" name="hid" required><label for="h_y" aria-hidden="true">Yes</label>
              </div>
            </div>
          </form>
        """)
        radio, = cb._collect(page)
        assert (radio["kind"], radio["label"], radio["required"]) == ("radio", "AI-Assisted Application Review*", True)
        assert [o["text"] for o in radio["options"]] == ["Yes, use AI", "No, opt out"]
        assert [blanks.name(d) for d in blanks.gaps(page)] == ["AI-Assisted Application Review*"]
        page.check("#ai_n")
        assert blanks.gaps(page) == []
    finally:
        page.close()
