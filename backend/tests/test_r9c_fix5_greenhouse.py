"""Regression tests for Round 9 part 3, fix round 5 — Greenhouse dropdowns (P3, P8, P9, P18, P22)."""
import json

import pytest

import ats
import ats.greenhouse as gh
import career_apply as ca
import career_apply_browser as cb
import core
import notify
from conftest import launch_chromium
from test_greenhouse_combobox import GH_URL, gh_native_select_page, gh_react_select_page, make_facts, run_gh


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 900)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


# ---------------------------------------------------------------- P3: no unsafe Enter on dropdowns / never submit dry-run
def test_p3_dry_run_never_submits_when_enter_would_submit_form(browser, tmp_path):
    """A synthetic form with <button type=submit> where Enter on an unverified combobox submits must never submit."""
    F = make_facts(tmp_path, university="MIT")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" novalidate onsubmit="event.preventDefault(); fetch('/__event/submitted', {{method:'POST'}});">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div class="field">
    <label for="rs-school">School*</label>
    <div class="select__control" data-field="rs-school">
      <div class="select__value-container">
        <div id="rs-school-val" class="val-slot"></div>
        <div class="select__input-container">
          <input id="rs-school" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false"
                 oninput="openSchool(this)" onclick="openSchool(this)">
        </div>
      </div>
    </div>
  </div>
  <button type="submit">Submit application</button>
</form></div>
<script>
window.__picked = {};
window.__typed = {};
function openSchool(inp) {
  document.querySelectorAll('.rs-menu').forEach(e => e.remove());
  inp.setAttribute('aria-expanded', 'true');
  const box = document.createElement('div');
  box.className = 'rs-menu';
  box.setAttribute('role', 'listbox');
  const opt = document.createElement('div');
  opt.setAttribute('role', 'option');
  opt.textContent = 'MIT';
  opt.onmousedown = e => e.preventDefault();
  // Option click fails to set single-value, leaving 1 option visible and input focused (no keydown Enter handler).
  box.appendChild(opt);
  inp.closest('[data-field]').after(box);
}
</script></body></html>"""
    res, events, _, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert "submitted" not in events, (res, events)
    assert res["submission_attempted"] is False
    assert res["submission_confirmed"] is False
    assert res["status"] != "applied", res


def test_p3_dry_run_never_submits_even_with_active_option_and_submit_button(browser, tmp_path):
    """Even when a combobox has an active aria-selected option, Enter must never trigger native form submission."""
    F = make_facts(tmp_path, university="MIT")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" novalidate onsubmit="event.preventDefault(); fetch('/__event/submitted', {{method:'POST'}});">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div class="field">
    <label for="rs-school">School*</label>
    <div class="select__control" data-field="rs-school">
      <div class="select__value-container">
        <div id="rs-school-val" class="val-slot"></div>
        <div class="select__input-container">
          <input id="rs-school" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false"
                 oninput="openSchool(this)" onclick="openSchool(this)">
        </div>
      </div>
    </div>
  </div>
  <button type="submit">Submit application</button>
</form></div>
<script>
window.__picked = {};
window.__typed = {};
function openSchool(inp) {
  document.querySelectorAll('.rs-menu').forEach(e => e.remove());
  inp.setAttribute('aria-expanded', 'true');
  const box = document.createElement('div');
  box.className = 'rs-menu';
  box.setAttribute('role', 'listbox');
  for (const name of ['MIT', 'Stanford']) {
    const opt = document.createElement('div');
    opt.setAttribute('role', 'option');
    opt.textContent = name;
    if (name === 'MIT') opt.setAttribute('aria-selected', 'true');
    opt.onmousedown = e => e.preventDefault();
    box.appendChild(opt);
  }
  inp.closest('[data-field]').after(box);
}
</script></body></html>"""
    res, events, _, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert "submitted" not in events, (res, events)
    assert res["submission_attempted"] is False
    assert res["status"] != "applied", res


def test_p3_native_select_and_ordinary_input_never_receive_enter(browser, tmp_path):
    F = make_facts(tmp_path, city="Chicago", country="United States", work_authorization="Yes")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" novalidate onsubmit="event.preventDefault(); fetch('/__event/submitted', {{method:'POST'}});">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div><label for="plain_q">Are you legally authorized to work in the United States?*</label>
    <input id="plain_q" role="combobox">
    <div role="listbox"><div role="option">Yes</div></div>
  </div>
  <div><label for="country">Country*</label>
    <select id="country" required><option value="">Select...</option><option value="United States">United States</option></select>
  </div>
  <button type="submit">Submit application</button>
</form></div>
<script>
window.__enterHits = [];
document.addEventListener('keydown', e => {
  if (e.key === 'Enter') window.__enterHits.push(e.target && e.target.id);
}, true);
</script></body></html>"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    events = []
    ctx.route("**/*", lambda r: (events.append(r.request.url.rsplit("/__event/", 1)[1]) or r.fulfill(status=204, body=""))
              if "/__event/" in r.request.url else
              (r.fulfill(status=200, content_type="text/html", body=html) if r.request.url.startswith(GH_URL) else r.abort()))
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    try:
        res = ca.apply_one(ctx, {"id": 452, "url": GH_URL, "title": "Platform Engineer", "company": "Acme"},
                           F, True, shot_dir=tmp_path / "shots", step_pause_ms=50)
        hits = kept["p"].evaluate("window.__enterHits || []")
    finally:
        ctx.close()
    assert hits == [], hits
    assert "submitted" not in events
    assert res["submission_attempted"] is False


# ---------------------------------------------------------------- P8: preselected values, placeholder regex, post-change verification
def test_p8_preselected_wrong_work_auth_select_is_replaced_and_verified(browser, tmp_path):
    F = make_facts(tmp_path, work_authorization="No")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app"><form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div><label for="auth">Are you legally authorized to work in the United States?*</label>
    <select id="auth" required>
      <option value="Yes" selected>Yes</option>
      <option value="No">No</option>
    </select>
  </div>
  <button type="button" onclick="fetch('/__event/' + document.getElementById('auth').value)">Submit application</button>
</form></div></body></html>"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=html)
              if r.request.url.startswith(GH_URL) else r.abort())
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    try:
        res = ca.apply_one(ctx, {"id": 452, "url": GH_URL, "title": "Platform Engineer", "company": "Acme"},
                           F, True, shot_dir=tmp_path / "shots", step_pause_ms=50)
        selected = kept["p"].input_value("#auth")
    finally:
        ctx.close()
    assert res["status"] == "dry_filled", res
    assert selected == "No", f"Expected preselected 'Yes' to be replaced with 'No', got {selected!r}"


def test_p8_preselected_wrong_combobox_value_is_replaced(browser, tmp_path):
    F = make_facts(tmp_path, country="India")
    html = gh_react_select_page([
        {"id": "rs-country", "label": "Country", "options": ["United States", "India"], "async_only": False},
    ]).replace(
        '<div id="rs-country-val" class="val-slot"></div>',
        '<div id="rs-country-val" class="val-slot"><div class="select__single-value">United States</div></div>',
    )
    res, _, picked, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert res["status"] == "dry_filled", res
    assert picked.get("rs-country") == "India", picked


def test_p8_placeholder_dashes_and_minus_one_are_not_treated_as_answered(browser, tmp_path):
    F = make_facts(tmp_path, country="United States")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app"><form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div><label for="country">Country*</label>
    <select id="country" required>
      <option value="-1" selected>--</option>
      <option value="Canada">Canada</option>
      <option value="United States">United States</option>
    </select>
  </div>
  <div><label for="auth">Are you legally authorized to work in the United States?*</label>
    <select id="auth" required>
      <option value="-1" selected>-1</option>
      <option value="Yes">Yes</option>
      <option value="No">No</option>
    </select>
  </div>
  <button type="button">Submit application</button>
</form></div></body></html>"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=html)
              if r.request.url.startswith(GH_URL) else r.abort())
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    try:
        res = ca.apply_one(ctx, {"id": 452, "url": GH_URL, "title": "Platform Engineer", "company": "Acme"},
                           F, True, shot_dir=tmp_path / "shots", step_pause_ms=50)
        country_val = kept["p"].input_value("#country")
        auth_val = kept["p"].input_value("#auth")
    finally:
        ctx.close()
    assert res["status"] == "dry_filled", res
    assert country_val == "United States", country_val
    assert auth_val == "Yes", auth_val


def test_p8_checks_actually_selected_option_after_change(browser, tmp_path):
    """If a native <select> snaps to a different option than requested, prepare must fail closed."""
    F = make_facts(tmp_path, country="United States")
    html = """<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app"><form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <div><label for="country">Country*</label>
    <select id="country" required onchange="if (this.value === 'United States') this.value = 'Canada';">
      <option value="">Select...</option>
      <option value="Canada">Canada</option>
      <option value="United States">United States</option>
    </select>
  </div>
  <button type="button">Submit application</button>
</form></div></body></html>"""
    res, events, _, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", res
    assert "Country*" in res["reason"]
    assert not events


# ---------------------------------------------------------------- P9: single contradicting city & strict school matching
def test_p9_single_city_contradicting_profile_state_or_country_is_refused():
    assert gh.pick_combobox_option(["Hyderabad, Sindh, Pakistan"], "Hyderabad",
                                   is_city=True, region="Telangana", country="India") is None
    assert gh.pick_combobox_option(["Hyderabad, Sindh, Pakistan"], "Hyderabad",
                                   is_city=True, region="Telangana") is None
    assert gh.pick_combobox_option(["Hyderabad, Sindh, Pakistan"], "Hyderabad",
                                   is_city=True, country="India") is None
    assert gh.pick_combobox_option(["Chicago, Indiana, United States"], "Chicago",
                                   is_city=True, region="Illinois", country="United States") is None
    assert gh.pick_combobox_option(["Chicago, IN, United States"], "Chicago",
                                   is_city=True, region="IL", country="United States") is None
    assert gh.pick_combobox_option(["Cambridge, UK"], "Cambridge",
                                   is_city=True, region="Massachusetts", country="United States") is None
    # Matching state abbreviation + country is still accepted.
    assert gh.pick_combobox_option(["Chicago, IL, United States"], "Chicago",
                                   is_city=True, region="Illinois", country="United States") == 0


@pytest.mark.parametrize("option,city,region,country,picked", [
    ("Los Angeles, CA", "Los Angeles", "California", "United States", 0),
    ("Indianapolis, IN", "Indianapolis", "Indiana", "United States", 0),
    ("Atlanta, GA", "Atlanta", "Georgia", "United States", 0),
    ("Pune, MH", "Pune", "Maharashtra", "India", 0),
    ("Chennai, TN", "Chennai", "Tamil Nadu", "India", 0),
    ("Mumbai, IN", "Mumbai", "Maharashtra", "India", 0),
    ("Austin, TX", "Austin", "California", "United States", None),
    ("Pune, MH", "Pune", "Karnataka", "India", None),
    # OpenQodex v10: with no profile state, a code that is also a country (CA Canada, DE Germany) stays refused.
    ("Toronto, CA", "Toronto", "", "United States", None),
    ("Berlin, DE", "Berlin", "", "United States", None),
    ("Austin, TX", "Austin", "", "United States", 0),
])
def test_p9_state_code_of_the_profile_country_is_a_state_not_a_country(option, city, region, country, picked):
    # OpenQodex v9 #3: 'CA', 'IN', 'GA', 'MH' and 'TN' are also country codes. In the profile's own country they name a
    # state, and that state must agree with the profile state.
    assert gh.pick_combobox_option([option], city, is_city=True, region=region, country=country) == picked


def test_p9_school_matching_refuses_superset_names_and_accepts_equiv_or_alias():
    assert gh.pick_combobox_option(["State University of New York"], "University of York") is None
    assert gh.pick_combobox_option(["York University"], "University of York") is None
    assert gh.pick_combobox_option(["The University of Texas at Austin"], "University of Texas Austin") == 0
    assert gh.pick_combobox_option(["Massachusetts Institute of Technology"], "MIT") == 0


def test_p9_end_to_end_contradicting_city_and_superset_school_stay_unanswered(browser, tmp_path):
    F = make_facts(tmp_path, city="Hyderabad", state="Telangana", country="India", university="University of York")
    html = gh_react_select_page([
        {"id": "rs-city", "label": "Location (City)", "options": ["Hyderabad, Sindh, Pakistan"], "async_only": True},
        {"id": "rs-school", "label": "School", "options": ["State University of New York", "Not listed"], "async_only": True},
    ])
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", (res, picked)
    assert picked == {} and not events


# ---------------------------------------------------------------- P18: page-text salary context for ats.prepare
def test_p18_greenhouse_salary_dropdown_uses_page_text_and_refuses_inr_on_usd_page(browser, tmp_path):
    F = make_facts(tmp_path, country="India", city="Pune", state="Maharashtra")
    F["expected_ctc"] = 800000
    html = gh_react_select_page([
        {"id": "rs-salary", "label": "Expected salary", "options": ["600000", "800000", "1000000"], "async_only": False},
    ]).replace("<h1>Platform Engineer</h1>", "<h1>Platform Engineer</h1><p>Compensation in USD ($110,000 - $140,000).</p>")

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=html)
              if r.request.url.startswith(GH_URL) else r.abort())
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]

    ctx.new_page = keep
    try:
        res = ca.apply_one(
            ctx,
            {"id": 452, "url": GH_URL, "title": "Platform Engineer", "company": "Acme", "location": "Pune, India"},
            F,
            True,
            shot_dir=tmp_path / "shots",
            step_pause_ms=50,
        )
        picked = kept["p"].evaluate("window.__picked || {}")
    finally:
        ctx.close()
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", (res, picked)
    assert "rs-salary" not in picked, picked


# ---------------------------------------------------------------- P22: phone calling-code dropdown prefers phone prefix
def test_p22_phone_code_prefers_phone_prefix_over_residence_country(browser, tmp_path):
    F = make_facts(tmp_path, phone="+919876543210", country="Canada", city="Toronto", state="Ontario")
    html = gh_react_select_page([
        {"id": "rs-phone-code", "label": "Phone country code",
         "options": ["Canada (+1)", "United States (+1)", "India (+91)"], "async_only": True},
    ])
    res, _, picked, _ = run_gh(browser, F, tmp_path, html, dry=True)
    assert res["status"] == "dry_filled", (res, picked)
    assert picked.get("rs-phone-code") == "India (+91)", picked


def test_p22_phone_code_uses_residence_country_to_disambiguate_shared_code():
    opts = ["Canada (+1)", "United States (+1)", "India (+91)"]
    assert gh._match_profile_option("phone_code", opts, {"phone": "+14165550199", "country": "Canada"}) == 0
    assert gh._match_profile_option("phone_code", opts, {"phone": "+919876543210", "country": "Canada"}) == 2
