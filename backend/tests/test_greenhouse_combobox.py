"""Greenhouse React-Select combobox and native <select> tests (offline fixtures via ctx.route).

Covers: exact match (case/punctuation-insensitive), single contains-all-words match, city 'City, ST, Country'
style match, tie -> unanswered, no match -> unanswered, never picking Other/Not listed unless profile says Other,
never typing when profile value is absent, 300ms async delayed options, native <select> variant, and dry-run never
submitting.
"""
import json
from pathlib import Path

import pytest

import ats
import career_apply as ca
import career_apply_browser as cb
import core
import form_qa
import notify
from conftest import launch_chromium


GH_URL = "https://job-boards.greenhouse.io/acme/jobs/9001"

SYNTHETIC_PROFILE = {
    "applicant": {
        "name": "Jordan Lee",
        "email": "jordan.lee@example.invalid",
        "phone": "+13125550199",
        "experience_years": "3",
        "work_authorization": "Yes",
        "requires_sponsorship": "No",
        "at_least_18": True,
        "willing_to_relocate": "Yes",
        "headline": "Platform Engineer",
        "linkedin": "https://linkedin.com/in/jordan-lee-test",
        "location": {"city": "Chicago", "state": "Illinois", "country": "United States", "postal_code": "60601"},
        "education": {
            "highest_level": "Bachelor's",
            "degree": "B.S. Computer Science",
            "university": "University of Illinois Urbana-Champaign",
            "graduation_year": "2023",
        },
    },
    "experience": {"current_company": "Northwind Labs", "current_title": "Platform Engineer"},
    "compensation": {"expected_ctc_inr": 0, "current_ctc_inr": 0, "notice_period_days": 30},
    "screening": {"nationality": "American"},
    "search": {"skills": ["Python", "Kubernetes"]},
}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "load_profile", lambda: SYNTHETIC_PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def make_facts(tmp_path, **overrides):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic")
    p = {
        "applicant": {
            **SYNTHETIC_PROFILE["applicant"],
            "location": dict(SYNTHETIC_PROFILE["applicant"]["location"]),
            "education": dict(SYNTHETIC_PROFILE["applicant"]["education"]),
            "resume_path": str(pdf),
        },
        "experience": dict(SYNTHETIC_PROFILE["experience"]),
        "compensation": dict(SYNTHETIC_PROFILE["compensation"]),
        "screening": dict(SYNTHETIC_PROFILE["screening"]),
        "search": dict(SYNTHETIC_PROFILE["search"]),
    }
    for k, v in overrides.items():
        if k in ("city", "state", "country"):
            p["applicant"]["location"][k] = v
        elif k in ("university", "degree", "highest_level", "graduation_year"):
            p["applicant"]["education"][k] = v
        elif k in ("nationality",):
            p["screening"][k] = v
        else:
            p["applicant"][k] = v
    return ca.facts(p, "Built Python and Kubernetes systems at Northwind Labs.")


def gh_react_select_page(fields: list[dict], delay_ms: int = 300, emotion_classes: bool = False) -> str:
    """Build a synthetic Greenhouse React-Select page.

    Each field dict: {id, label, options, required (default True), async_only (default True)}.
    Supports click on [role=option] AND Enter on highlighted option, 300ms async population, and
    records typed queries in window.__typed[id] and picked values in window.__picked[id].
    """
    ctrl_cls = "css-13cymwt-control" if emotion_classes else "select__control"
    val_cls = "css-1dimb5e-singleValue" if emotion_classes else "select__single-value"
    val_wrap_cls = "css-hlgwow-valueContainer" if emotion_classes else "select__value-container"
    inp_wrap_cls = "css-19bb58m-inputContainer" if emotion_classes else "select__input-container"

    blocks = []
    options_map = {}
    async_map = {}
    required_ids = []
    for f in fields:
        fid = f["id"]
        req = f.get("required", True)
        if req:
            required_ids.append(fid)
        options_map[fid] = f["options"]
        async_map[fid] = f.get("async_only", True)
        star = "*" if req else ""
        aria_req = ' aria-required="true"' if req else ""
        blocks.append(
            f'<div class="field">'
            f'<label for="{fid}">{f["label"]}{star}</label>'
            f'<div class="{ctrl_cls}" data-field="{fid}">'
            f'<div class="{val_wrap_cls}">'
            f'<div id="{fid}-val" class="val-slot"></div>'
            f'<div class="{inp_wrap_cls}">'
            f'<input id="{fid}" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false"{aria_req} '
            f'onfocus="openField(this, false)" onclick="openField(this, false)" oninput="onType(this)" onkeydown="onKey(event, this)">'
            f'</div></div></div></div>'
        )

    return f"""<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  {"".join(blocks)}
  <button type="button" onclick="doSubmit()">Submit application</button>
</form></div>
<script>
const OPTS = {json.dumps(options_map)};
const ASYNC_ONLY = {json.dumps(async_map)};
const REQ = {json.dumps(required_ids)};
const DELAY = {int(delay_ms)};
const VAL_CLS = {json.dumps(val_cls)};
window.__typed = {{}};
window.__picked = {{}};
let timers = {{}}, activeIdx = -1;

function closeLists() {{
  document.querySelectorAll('.rs-menu').forEach(e => e.remove());
  document.querySelectorAll('input[role=combobox]').forEach(e => e.setAttribute('aria-expanded', 'false'));
  activeIdx = -1;
}}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeLists(); }});

function pickOption(inp, text) {{
  window.__picked[inp.id] = text;
  document.getElementById(inp.id + '-val').innerHTML = '<div class="' + VAL_CLS + '">' + text + '</div>';
  inp.value = '';
  closeLists();
}}

function renderList(inp, items) {{
  closeLists();
  inp.setAttribute('aria-expanded', 'true');
  const box = document.createElement('div');
  box.className = 'rs-menu';
  box.setAttribute('role', 'listbox');
  if (!items.length) {{
    const msg = document.createElement('div');
    msg.className = 'rs-empty';
    msg.textContent = 'No options';
    box.appendChild(msg);
  }} else {{
    items.forEach((t, idx) => {{
      const o = document.createElement('div');
      o.setAttribute('role', 'option');
      o.id = inp.id + '-opt-' + idx;
      o.textContent = t;
      o.onmousedown = e => e.preventDefault();
      o.onclick = () => pickOption(inp, t);
      box.appendChild(o);
    }});
  }}
  inp.closest('[data-field]').after(box);
}}

function scheduleRender(inp, query) {{
  clearTimeout(timers[inp.id]);
  const all = OPTS[inp.id] || [];
  const q = (query || '').trim().toLowerCase();
  const filtered = q ? all.filter(o => o.toLowerCase().includes(q)) : all;
  if (DELAY > 0 && q) {{
    // Show a transient Loading indicator (not role=option) while fetching async results.
    closeLists();
    const loading = document.createElement('div');
    loading.className = 'rs-menu rs-loading';
    loading.textContent = 'Loading...';
    inp.closest('[data-field]').after(loading);
    timers[inp.id] = setTimeout(() => renderList(inp, filtered), DELAY);
  }} else if (!ASYNC_ONLY[inp.id] || q) {{
    renderList(inp, filtered);
  }} else {{
    closeLists();
  }}
}}

function openField(inp, fromType) {{
  if (!fromType && ASYNC_ONLY[inp.id] && !inp.value) {{ closeLists(); return; }}
  scheduleRender(inp, inp.value);
}}

function onType(inp) {{
  window.__typed[inp.id] = (window.__typed[inp.id] || []).concat([inp.value]);
  scheduleRender(inp, inp.value);
}}

function onKey(e, inp) {{
  const opts = [...document.querySelectorAll('.rs-menu [role=option]')];
  if (e.key === 'ArrowDown' && opts.length) {{
    e.preventDefault();
    activeIdx = (activeIdx + 1) % opts.length;
    opts.forEach((o, i) => o.setAttribute('aria-selected', i === activeIdx ? 'true' : 'false'));
  }} else if (e.key === 'Enter' && opts.length) {{
    e.preventDefault();
    const target = activeIdx >= 0 ? opts[activeIdx] : opts[0];
    pickOption(inp, target.textContent);
  }}
}}

function doSubmit() {{
  const ok = document.getElementById('first_name').value === 'Jordan'
    && document.getElementById('last_name').value === 'Lee'
    && document.getElementById('email').value
    && document.getElementById('resume').files.length
    && REQ.every(id => !!window.__picked[id]);
  if (!ok) {{ fetch('/__event/rejected'); return; }}
  fetch('/__event/submitted', {{method:'POST'}});
  document.getElementById('app').innerHTML = '<h2>Thank you for applying.</h2><p>Your application has been received.</p>';
}}
</script></body></html>"""


def gh_native_select_page(fields: list[dict]) -> str:
    """Greenhouse form variant using plain native <select> elements."""
    blocks = []
    required_ids = []
    for f in fields:
        fid = f["id"]
        req = f.get("required", True)
        if req:
            required_ids.append(fid)
        star = "*" if req else ""
        req_attr = " required" if req else ""
        opts_html = '<option value="">Select...</option>' + "".join(
            f'<option value="{o}">{o}</option>' for o in f["options"]
        )
        blocks.append(f'<div><label for="{fid}">{f["label"]}{star}</label><select id="{fid}"{req_attr}>{opts_html}</select></div>')
    return f"""<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  {"".join(blocks)}
  <button type="button" onclick="doSubmit()">Submit application</button>
</form></div>
<script>
const REQ = {json.dumps(required_ids)};
function doSubmit() {{
  const ok = document.getElementById('first_name').value === 'Jordan'
    && document.getElementById('last_name').value === 'Lee'
    && document.getElementById('email').value
    && document.getElementById('resume').files.length
    && REQ.every(id => !!document.getElementById(id).value);
  if (!ok) {{ fetch('/__event/rejected'); return; }}
  fetch('/__event/submitted', {{method:'POST'}});
  document.getElementById('app').innerHTML = '<h2>Thank you for applying.</h2><p>Your application has been received.</p>';
}}
</script></body></html>"""


def run_gh(browser, F, tmp_path, html, dry=False, location=""):
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)

    def route(r):
        u = r.request.url
        if "/__event/" in u:
            events.append(u.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        if u.startswith(GH_URL):
            return r.fulfill(status=200, content_type="text/html", body=html)
        return r.abort()

    ctx.route("**/*", route)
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
            {"id": 452, "url": GH_URL, "title": "Platform Engineer", "company": "Acme", "location": location},
            F,
            dry,
            shot_dir=tmp_path / "shots",
            step_pause_ms=50,
        )
        picked = kept["p"].evaluate("window.__picked || {}") if "p" in kept else {}
        typed = kept["p"].evaluate("window.__typed || {}") if "p" in kept else {}
    finally:
        ctx.close()
    return res, events, picked, typed


def test_greenhouse_exact_match_ignoring_case_and_punctuation(browser, tmp_path):
    F = make_facts(tmp_path, university="St. Mary's College", country="United States")
    html = gh_react_select_page([
        {"id": "rs-country", "label": "Country", "options": ["Canada", "United States", "United Kingdom"], "async_only": True},
        {"id": "rs-school", "label": "School", "options": ["Other", "st marys college", "MIT"], "async_only": True},
    ])
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-country"] == "United States"
    assert picked["rs-school"] == "st marys college"


def test_greenhouse_contains_all_words_match_and_delayed_options(browser, tmp_path):
    F = make_facts(tmp_path, university="University of Illinois Urbana-Champaign")
    html = gh_react_select_page([
        {
            "id": "rs-school",
            "label": "School",
            "options": [
                "Other",
                "Not listed",
                "Stanford University",
                "The University of Illinois at Urbana-Champaign",
                "University of Chicago",
            ],
            "async_only": True,
        },
    ], delay_ms=350, emotion_classes=True)
    res, events, picked, typed = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-school"] == "The University of Illinois at Urbana-Champaign"
    assert typed.get("rs-school")


def test_greenhouse_city_chicago_comma_match(browser, tmp_path):
    F = make_facts(tmp_path, city="Chicago")
    html = gh_react_select_page([
        {
            "id": "rs-city",
            "label": "Location (City)",
            "options": [
                "North Chicago, IL, United States",
                "Chicago Heights, IL, United States",
                "Chicago, IL, United States",
            ],
            "async_only": True,
        },
    ], delay_ms=300)
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert picked["rs-city"] == "Chicago, IL, United States"


def test_greenhouse_several_equal_matches_stay_unanswered(browser, tmp_path):
    F = make_facts(tmp_path, university="Springfield", city="Springfield", state="")  # no state: nothing tells IL from MA
    html = gh_react_select_page([
        {
            "id": "rs-school",
            "label": "School",
            "options": ["Springfield College", "Springfield University"],
            "async_only": True,
        },
        {
            "id": "rs-city",
            "label": "Location (City)",
            "options": ["Springfield, IL, United States", "Springfield, MA, United States"],
            "async_only": True,
        },
    ])
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", res
    assert "School*" in res["reason"] and "Location (City)*" in res["reason"]
    assert picked == {} and not events and res["submission_attempted"] is False


def test_greenhouse_no_match_stays_unanswered_and_never_picks_other(browser, tmp_path):
    F = make_facts(tmp_path, university="Unknown Institute of Tech", branch="Aerospace Engineering")
    html = gh_react_select_page([
        {
            "id": "rs-discipline",
            "label": "Discipline",
            "options": ["Accounting", "Biology", "Other", "Not listed"],
            "async_only": False,
        },
        {
            "id": "rs-school",
            "label": "School",
            "options": ["MIT", "Stanford University", "Not listed"],
            "async_only": False,
        },
    ])
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", res
    assert "Discipline*" in res["reason"] and "School*" in res["reason"]
    assert picked == {} and not events and res["submission_attempted"] is False


def test_greenhouse_missing_profile_value_never_types_anything(browser, tmp_path):
    F = make_facts(tmp_path, university="")
    html = gh_react_select_page([
        {
            "id": "rs-school",
            "label": "School",
            "options": ["MIT", "Other"],
            "async_only": True,
        },
    ])
    res, events, picked, typed = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", res
    assert not typed.get("rs-school"), typed
    assert picked == {} and not events


def test_greenhouse_native_select_variant(browser, tmp_path):
    F = make_facts(tmp_path, city="Chicago", university="University of Illinois Urbana-Champaign")
    html = gh_native_select_page([
        {"id": "country", "label": "Country", "options": ["Canada", "United States"]},
        {"id": "city", "label": "Location (City)", "options": ["New York, NY, United States", "Chicago, IL, United States"]},
        {"id": "school", "label": "School", "options": ["Stanford University", "The University of Illinois at Urbana-Champaign", "Other"]},
        {"id": "sponsorship", "label": "Do you require sponsorship to work in the United States?", "options": ["Yes", "No"]},
    ])
    res, events, _, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], res
    assert events == ["submitted"]


def test_greenhouse_native_select_tie_stays_unanswered(browser, tmp_path):
    F = make_facts(tmp_path, city="Chicago", state="")  # no state: nothing tells IL from IN
    html = gh_native_select_page([
        {"id": "city", "label": "Location (City)", "options": ["Chicago, IL, United States", "Chicago, IN, United States"]},
    ])
    res, events, _, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", res
    assert not events and res["submission_attempted"] is False


def test_greenhouse_dry_run_fills_comboboxes_and_never_submits(browser, tmp_path):
    F = make_facts(tmp_path, city="Chicago", university="University of Illinois Urbana-Champaign")
    html = gh_react_select_page([
        {"id": "rs-country", "label": "Country", "options": ["Canada", "United States"]},
        {"id": "rs-residence", "label": "Country of residence", "options": ["Canada", "United States"]},
        {"id": "rs-phone-code", "label": "Phone country code", "options": ["Canada (+1)", "United States (+1)", "India (+91)"]},
        {"id": "rs-nationality", "label": "Please indicate your nationality:", "options": ["American", "Canadian"]},
        {"id": "rs-city", "label": "Location (City)", "options": ["Chicago, IL, United States", "North Chicago, IL, United States"]},
        {"id": "rs-school", "label": "School", "options": ["The University of Illinois at Urbana-Champaign", "Other"]},
        {"id": "rs-sponsor", "label": "Do you require sponsorship to work?", "options": ["Yes", "No"], "async_only": False},
        {"id": "rs-auth", "label": "Are you eligible to work in the country?", "options": ["Yes", "No"], "async_only": False},
    ], delay_ms=300)
    # changed on purpose (contract 10.3): the right to work is answered only for a job whose country is known
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=True, location="Chicago, IL, United States")
    assert res["status"] == "dry_filled", (res, picked)
    assert events == []
    assert res["submission_attempted"] is False and res["submission_confirmed"] is False
    assert picked["rs-country"] == "United States"
    assert picked["rs-residence"] == "United States"
    assert picked["rs-phone-code"] == "United States (+1)"
    assert picked["rs-nationality"] == "American"
    assert picked["rs-city"] == "Chicago, IL, United States"
    assert picked["rs-school"] == "The University of Illinois at Urbana-Champaign"
    assert picked["rs-sponsor"] == "No"
    assert picked["rs-auth"] == "Yes"


def test_greenhouse_enter_selection_and_other_when_profile_is_other(browser, tmp_path):
    F = make_facts(tmp_path, university="Other", city="Chicago")
    html = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Other", "Not listed"], "async_only": True},
        {"id": "rs-city", "label": "Location (City)", "options": ["Chicago, IL, United States", "Austin, TX, United States"], "async_only": True},
    ]).replace("o.onclick = () => pickOption(inp, t);", "/* click disabled: Enter-only */")
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-school"] == "Other"
    assert picked["rs-city"] == "Chicago, IL, United States"


def test_greenhouse_optional_unmatched_combobox_does_not_block_submit(browser, tmp_path):
    F = make_facts(tmp_path, university="Unknown School")
    html = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Other", "Not listed"], "required": False},
    ])
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert picked == {} and events == ["submitted"]


def test_pick_combobox_option_unit_rules():
    from ats.greenhouse import pick_combobox_option

    assert pick_combobox_option(["Select...", "MIT", "Other", "Not listed"], "mit") == 1
    assert pick_combobox_option(["St Marys College", "Other"], "St. Mary's College") == 0
    assert pick_combobox_option(["Stanford", "The University of Texas at Austin"], "University of Texas Austin") == 1
    assert pick_combobox_option(["North Chicago, IL, United States", "Chicago, IL, United States"], "Chicago", is_city=True) == 1
    assert pick_combobox_option(["Chicago Heights, IL, United States"], "Chicago", is_city=True) is None
    assert pick_combobox_option(["Springfield College", "Springfield University"], "Springfield") is None
    assert pick_combobox_option(["Chicago, IL, United States", "Chicago, IN, United States"], "Chicago", is_city=True) is None
    assert pick_combobox_option(["MIT", "Other", "Not listed"], "Unknown") is None
    assert pick_combobox_option(["MIT", "Other", "Not listed"], "Other") == 1
    assert pick_combobox_option(["British Indian Ocean Territory", "United States"], "Indian", is_nationality=True) is None
    assert pick_combobox_option(["British Indian Ocean Territory", "Indian"], "Indian", is_nationality=True) == 1


def test_greenhouse_phone_country_dial_single_value_with_school_and_discipline(browser, tmp_path):
    """Live Greenhouse phone Country* renders '+91' in single-value after picking 'India +91'; School* & Discipline* match education."""
    F = make_facts(tmp_path, country="India", university="STEMS, Solapur", degree="B.Tech Computer Science")
    html = gh_react_select_page([
        {
            "id": "country",
            "label": "Country",
            "options": ["United States +1", "British Indian Ocean Territory +246", "India +91"],
            "async_only": False,
        },
        {
            "id": "school--0",
            "label": "School",
            "options": ["MIT", "STEMS, Solapur", "Other"],
            "async_only": True,
        },
        {
            "id": "discipline--0",
            "label": "Discipline",
            "options": ["Accounting", "Computer Science", "Other"],
            "async_only": True,
        },
    ], delay_ms=300).replace(
        "function pickOption(inp, text) {",
        "function pickOption(inp, text) {\n"
        "  const display = (inp.id === 'country') ? (text.match(/\\+\\d+/) || [text])[0] : text;",
        1,
    ).replace(
        "document.getElementById(inp.id + '-val').innerHTML = '<div class=\"' + VAL_CLS + '\">' + text + '</div>';",
        "document.getElementById(inp.id + '-val').innerHTML = '<div class=\"' + VAL_CLS + '\">' + display + '</div>';",
        1,
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["country"] == "India +91"
    assert picked["school--0"] == "STEMS, Solapur"
    assert picked["discipline--0"] == "Computer Science"


def test_greenhouse_required_school_other_fallback(browser, tmp_path):
    """Required School combobox: picks Other when school not listed; picks school when listed; unanswered if neither."""
    # 1. School not listed, Other is listed -> picks Other.
    F = make_facts(tmp_path, university="STEMS, Solapur")
    html_other = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Stanford University", "Other"], "async_only": True},
    ], delay_ms=300)
    res, events, picked, _ = run_gh(browser, F, tmp_path, html_other, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-school"] == "Other"

    # 2. School IS listed alongside Other -> picks the profile's school, not Other.
    html_listed = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "STEMS, Solapur", "Other"], "async_only": True},
    ], delay_ms=300)
    res2, events2, picked2, _ = run_gh(browser, F, tmp_path, html_listed, dry=False)
    assert res2["status"] == "applied" and res2["submission_confirmed"], (res2, picked2)
    assert events2 == ["submitted"]
    assert picked2["rs-school"] == "STEMS, Solapur"

    # 3. Neither school nor Other is listed -> stays unanswerable.
    html_neither = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Stanford University", "Not listed"], "async_only": True},
    ], delay_ms=300)
    res3, events3, picked3, _ = run_gh(browser, F, tmp_path, html_neither, dry=False)
    assert res3["status"] == "unresolved" and res3.get("reason_code") == "ats_unanswered", res3
    assert "School*" in res3["reason"]
    assert picked3 == {} and not events3 and res3["submission_attempted"] is False


def test_greenhouse_native_select_required_school_other_fallback(browser, tmp_path):
    """Required native School <select>: picks Other when not listed, school when listed, unanswered if neither."""
    F = make_facts(tmp_path, university="STEMS, Solapur")
    html_other = gh_native_select_page([
        {"id": "school", "label": "School", "options": ["MIT", "Stanford University", "Other"]},
    ])
    res, events, _, _ = run_gh(browser, F, tmp_path, html_other, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], res
    assert events == ["submitted"]

    html_listed = gh_native_select_page([
        {"id": "school", "label": "School", "options": ["MIT", "STEMS, Solapur", "Other"]},
    ])
    res2, events2, _, _ = run_gh(browser, F, tmp_path, html_listed, dry=False)
    assert res2["status"] == "applied" and res2["submission_confirmed"], res2
    assert events2 == ["submitted"]

    html_neither = gh_native_select_page([
        {"id": "school", "label": "School", "options": ["MIT", "Stanford University", "Not listed"]},
    ])
    res3, events3, _, _ = run_gh(browser, F, tmp_path, html_neither, dry=False)
    assert res3["status"] == "unresolved" and res3.get("reason_code") == "ats_unanswered", res3
    assert "School*" in res3["reason"]
    assert not events3 and res3["submission_attempted"] is False


def _track_native_select(html: str, field_id: str = "school") -> str:
    hook = (
        f"<script>window.__picked = {{{field_id}: document.getElementById('{field_id}').value}};"
        f"document.getElementById('{field_id}').addEventListener('change', "
        f"e => {{ window.__picked['{field_id}'] = e.target.value; }});</script>"
    )
    return html.replace("</body>", hook + "</body>")


def test_greenhouse_saved_school_answer_stays_unresolved_on_combobox_over_other_fallback(browser, tmp_path):
    """Saved owner answer on required School* combobox must not fall back to 'Other'."""
    F = make_facts(tmp_path, university="STEMS, Solapur")
    F["qa"] = {form_qa.answer_key("School*"): "V.V.P Institute of Technology, Solapur"}
    html = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Stanford University", "Other"], "async_only": True},
    ], delay_ms=300)
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", (res, picked)
    assert "School*" in res["reason"]
    assert picked == {} and not events and res["submission_attempted"] is False


def test_greenhouse_saved_school_answer_never_picks_other_on_preselected_native_select(browser, tmp_path):
    """Saved owner answer on preselected native School* <select> must not fall back to 'Other'."""
    F = make_facts(tmp_path, university="STEMS, Solapur")
    F["qa"] = {form_qa.answer_key("School*"): "V.V.P Institute of Technology, Solapur"}
    html = _track_native_select(
        gh_native_select_page([
            {"id": "school", "label": "School", "options": ["MIT", "Stanford University", "Other"]},
        ]).replace('<option value="MIT">MIT</option>', '<option value="MIT" selected>MIT</option>')
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved", (res, picked)
    assert picked.get("school") != "Other", picked
    assert not events and res["submission_attempted"] is False


def test_greenhouse_saved_school_answer_never_picks_other_on_placeholder_native_select(browser, tmp_path):
    """Saved owner answer on sentinel-placeholder native School* <select> must not fall back to 'Other'."""
    F = make_facts(tmp_path, university="STEMS, Solapur")
    F["qa"] = {form_qa.answer_key("School*"): "V.V.P Institute of Technology, Solapur"}
    html = _track_native_select(
        gh_native_select_page([
            {"id": "school", "label": "School", "options": ["MIT", "Stanford University", "Other"]},
        ]).replace('<option value="">Select...</option>', '<option value="-1" selected>Select...</option>')
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "unresolved" and res.get("reason_code") == "ats_unanswered", (res, picked)
    assert picked.get("school") != "Other", picked
    assert not events and res["submission_attempted"] is False


def test_greenhouse_saved_other_answer_selects_other_on_async_school_combobox(browser, tmp_path):
    """Guard (job 452): saved answer 'Other' on async-only School* combobox selects 'Other'."""
    F = make_facts(tmp_path, university="STEMS, Solapur")
    F["qa"] = {form_qa.answer_key("School*"): "Other"}
    html = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Stanford University", "Other"], "async_only": True},
    ], delay_ms=300)
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-school"] == "Other"


def test_greenhouse_saved_other_folded_case_spaces_selects_other_even_without_profile_school(browser, tmp_path):
    """Saved answer matching 'Other' after folding case and spaces authorizes 'Other' fallback."""
    F = make_facts(tmp_path, university="")
    F["qa"] = {form_qa.answer_key("School*"): "  oThEr  "}
    html = gh_react_select_page([
        {"id": "rs-school", "label": "School", "options": ["MIT", "Stanford University", "Other"], "async_only": True},
    ], delay_ms=300)
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked["rs-school"] == "Other"


def _gh_education_sections_page(edu_inner: str, emp_inner: str = "", submit_check: str = "true") -> str:
    """Greenhouse application form with explicit Education (and optional Employment) sections."""
    emp_block = f'<section id="employment"><h2>Employment</h2>{emp_inner}</section>' if emp_inner else ""
    return f"""<!doctype html><html><head><title>Platform Engineer at Acme</title></head><body>
<h1>Platform Engineer</h1><p>Acme</p>
<div id="app">
<form id="application" onsubmit="event.preventDefault()">
  <div><label for="first_name">First Name*</label><input id="first_name" required></div>
  <div><label for="last_name">Last Name*</label><input id="last_name" required></div>
  <div><label for="email">Email*</label><input id="email" type="email" required></div>
  <div><label for="resume">Resume/CV*</label><input id="resume" type="file" required></div>
  <section id="education"><h2>Education</h2>{edu_inner}</section>
  {emp_block}
  <button type="button" onclick="doSubmit()">Submit application</button>
</form></div>
<script>
window.__picked = {{}};
window.__typed = {{}};
function recordInputs() {{
  document.querySelectorAll('#app input:not([type=file]), #app select').forEach(el => {{
    if (el.id && el.getAttribute('role') !== 'combobox') window.__picked[el.id] = el.value;
  }});
}}
document.addEventListener('input', e => {{
  const t = e.target;
  if (t && t.id && t.getAttribute('role') !== 'combobox') window.__picked[t.id] = t.value;
}});
document.addEventListener('change', e => {{
  const t = e.target;
  if (t && t.id && t.getAttribute('role') !== 'combobox') window.__picked[t.id] = t.value;
}});
function doSubmit() {{
  recordInputs();
  const ok = document.getElementById('first_name').value === 'Jordan'
    && document.getElementById('last_name').value === 'Lee'
    && document.getElementById('email').value
    && document.getElementById('resume').files.length
    && ({submit_check});
  if (!ok) {{ fetch('/__event/rejected'); return; }}
  fetch('/__event/submitted', {{method:'POST'}});
  document.getElementById('app').innerHTML = '<h2>Thank you for applying.</h2><p>Your application has been received.</p>';
}}
</script></body></html>"""


def test_greenhouse_education_end_date_year_text_input_from_graduation_year(browser, tmp_path):
    """Education End date year* text input is answered 2025 from graduation_year; Start date year is left blank."""
    F = make_facts(tmp_path, university="MIT", graduation_year="2025")
    html = _gh_education_sections_page(
        edu_inner=(
            '<div><label for="school--0">School*</label><input id="school--0" required></div>'
            '<div><label for="start-year--0">Start date year</label><input id="start-year--0" type="text"></div>'
            '<div><label for="end-year--0">End date year*</label><input id="end-year--0" type="text" required></div>'
        ),
        submit_check=(
            "document.getElementById('school--0').value === 'MIT' "
            "&& document.getElementById('end-year--0').value === '2025' "
            "&& document.getElementById('start-year--0').value === ''"
        ),
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked.get("end-year--0") == "2025", picked
    assert picked.get("start-year--0", "") == "", picked


def test_greenhouse_education_end_date_year_combobox_and_select_from_graduation_year(browser, tmp_path):
    """Education End date year* (combobox and native select of years) is answered 2025; Start date year stays unselected."""
    F = make_facts(tmp_path, university="MIT", degree="B.S. Computer Science", graduation_year="2025")
    # 1. React-Select combobox of years inside an Education section.
    combo_html = gh_react_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"], "async_only": True},
        {"id": "start-year--0", "label": "Start date year", "options": ["2021", "2022", "2025"], "required": False, "async_only": False},
        {"id": "end-year--0", "label": "End date year", "options": ["2023", "2024", "2025", "2026"], "required": True, "async_only": True},
    ], delay_ms=150).replace(
        '<div class="field"><label for="school--0">',
        '<section id="education"><h2>Education</h2><div class="field"><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, combo_html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]
    assert picked.get("end-year--0") == "2025", picked
    assert "start-year--0" not in picked, picked

    # 2. Native <select> of years inside an Education section.
    select_html = gh_native_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"]},
        {"id": "start-year--0", "label": "Start date year", "options": ["2021", "2022", "2025"], "required": False},
        {"id": "end-year--0", "label": "End date year", "options": ["2023", "2024", "2025", "2026"], "required": True},
    ]).replace(
        '<div><label for="school--0">',
        '<section id="education"><h2>Education</h2><div><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    ).replace(
        "REQ.every(id => !!document.getElementById(id).value);",
        "REQ.every(id => !!document.getElementById(id).value) "
        "&& document.getElementById('end-year--0').value === '2025' "
        "&& document.getElementById('start-year--0').value === '';",
    )
    res2, events2, _, _ = run_gh(browser, F, tmp_path, select_html, dry=False)
    assert res2["status"] == "applied" and res2["submission_confirmed"], res2
    assert events2 == ["submitted"]


def test_greenhouse_employment_end_date_year_never_filled_from_graduation_year(browser, tmp_path):
    """Employment-history End date year is never filled from graduation_year, while Education End date year is."""
    F = make_facts(tmp_path, university="MIT", graduation_year="2025")
    # 1. Required Employment End date year (text + select) stays empty and unresolved; Education gets 2025.
    html_req = _gh_education_sections_page(
        edu_inner=(
            '<div><label for="school--0">School*</label><input id="school--0" required></div>'
            '<div><label for="edu-end-year">End date year*</label><input id="edu-end-year" type="text" required></div>'
        ),
        emp_inner=(
            '<div><label for="company--0">Company name*</label><input id="company--0" required></div>'
            '<div><label for="emp-end-year-text">End date year*</label><input id="emp-end-year-text" type="text" required></div>'
            '<div><label for="emp-end-year-sel">End date year*</label>'
            '<select id="emp-end-year-sel" required><option value="">Select...</option><option value="2025">2025</option></select></div>'
        ),
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, html_req, dry=False)
    assert picked.get("edu-end-year") == "2025", (res, picked)
    assert picked.get("emp-end-year-text", "") == "", picked
    assert picked.get("emp-end-year-sel", "") == "", picked
    assert res["status"] == "unresolved" and not events and res["submission_attempted"] is False, res

    # 2. Optional Employment End date year stays empty while Education End date year* fills 2025 and submits.
    html_opt = _gh_education_sections_page(
        edu_inner=(
            '<div><label for="school--0">School*</label><input id="school--0" required></div>'
            '<div><label for="edu-end-year">End date year*</label><input id="edu-end-year" type="text" required></div>'
        ),
        emp_inner=(
            '<div><label for="company--0">Company name*</label><input id="company--0" required></div>'
            '<div><label for="emp-end-year-text">End date year</label><input id="emp-end-year-text" type="text"></div>'
            '<div><label for="emp-end-year-sel">End date year</label>'
            '<select id="emp-end-year-sel"><option value="">Select...</option><option value="2025">2025</option></select></div>'
        ),
        submit_check=(
            "document.getElementById('edu-end-year').value === '2025' "
            "&& document.getElementById('emp-end-year-text').value === '' "
            "&& document.getElementById('emp-end-year-sel').value === ''"
        ),
    )
    res2, events2, picked2, _ = run_gh(browser, F, tmp_path, html_opt, dry=False)
    assert res2["status"] == "applied" and res2["submission_confirmed"], (res2, picked2)
    assert events2 == ["submitted"]
    assert picked2.get("edu-end-year") == "2025", picked2
    assert picked2.get("emp-end-year-text", "") == "", picked2
    assert picked2.get("emp-end-year-sel", "") == "", picked2


def test_greenhouse_education_end_date_year_empty_graduation_year_stays_unresolved(browser, tmp_path):
    """Non-empty graduation_year fills Education End date year*; empty graduation_year leaves text/combobox/select unresolved."""
    text_html = _gh_education_sections_page(
        edu_inner=(
            '<div><label for="school--0">School*</label><input id="school--0" required></div>'
            '<div><label for="end-year--0">End date year*</label><input id="end-year--0" type="text" required></div>'
        ),
        submit_check="document.getElementById('end-year--0').value === '2025'",
    )
    F_ok = make_facts(tmp_path, university="MIT", graduation_year="2025")
    res_ok, events_ok, picked_ok, _ = run_gh(browser, F_ok, tmp_path, text_html, dry=False)
    assert res_ok["status"] == "applied" and events_ok == ["submitted"], (res_ok, picked_ok)

    F_empty = make_facts(tmp_path, university="MIT", graduation_year="")
    res_text, events_text, picked_text, _ = run_gh(browser, F_empty, tmp_path, text_html, dry=False)
    assert res_text["status"] == "unresolved", res_text
    assert "End date year*" in res_text["reason"], res_text
    assert picked_text.get("end-year--0", "") == "", picked_text
    assert not events_text and res_text["submission_attempted"] is False

    combo_html = gh_react_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"], "async_only": True},
        {"id": "end-year--0", "label": "End date year", "options": ["2024", "2025"], "required": True, "async_only": True},
    ], delay_ms=150).replace(
        '<div class="field"><label for="school--0">',
        '<section id="education"><h2>Education</h2><div class="field"><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    )
    res_combo, events_combo, picked_combo, typed_combo = run_gh(browser, F_empty, tmp_path, combo_html, dry=False)
    assert res_combo["status"] == "unresolved" and res_combo.get("reason_code") == "ats_unanswered", res_combo
    assert "End date year*" in res_combo["reason"], res_combo
    assert "end-year--0" not in picked_combo and not typed_combo.get("end-year--0")
    assert not events_combo and res_combo["submission_attempted"] is False

    select_html = gh_native_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"]},
        {"id": "end-year--0", "label": "End date year", "options": ["2024", "2025"], "required": True},
    ]).replace(
        '<div><label for="school--0">',
        '<section id="education"><h2>Education</h2><div><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    )
    res_sel, events_sel, _, _ = run_gh(browser, F_empty, tmp_path, select_html, dry=False)
    assert res_sel["status"] == "unresolved" and res_sel.get("reason_code") == "ats_unanswered", res_sel
    assert "End date year*" in res_sel["reason"], res_sel
    assert not events_sel and res_sel["submission_attempted"] is False


def test_greenhouse_saved_end_date_year_answer_beats_profile_combobox(browser, tmp_path):
    """Saved owner answer '2024' on Education End date year* combobox wins over profile graduation_year '2025'."""
    F = make_facts(tmp_path, university="MIT", degree="B.S. Computer Science", graduation_year="2025")
    # changed on purpose (contract 4.5): "End date year" is saved with its section, an unclear label alone answers nothing
    F["qa"] = {form_qa.answer_key(*form_qa.place({"label": "End date year*", "section": "Education"})): "2024"}
    combo_html = gh_react_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"], "async_only": True},
        {"id": "end-year--0", "label": "End date year", "options": ["2023", "2024", "2025", "2026"], "required": True, "async_only": False},
    ], delay_ms=150).replace(
        '<div class="field"><label for="school--0">',
        '<section id="education"><h2>Education</h2><div class="field"><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    )
    res, events, picked, _ = run_gh(browser, F, tmp_path, combo_html, dry=False)
    assert picked.get("end-year--0") == "2024", (res, picked)
    assert res["status"] == "applied" and res["submission_confirmed"], (res, picked)
    assert events == ["submitted"]


def test_greenhouse_saved_end_date_year_answer_beats_profile_native_select(browser, tmp_path):
    """Guard: saved owner answer '2024' on Education End date year* native <select> wins over profile graduation_year '2025'."""
    F = make_facts(tmp_path, university="MIT", degree="B.S. Computer Science", graduation_year="2025")
    # changed on purpose (contract 4.5): "End date year" is saved with its section, an unclear label alone answers nothing
    F["qa"] = {form_qa.answer_key(*form_qa.place({"label": "End date year*", "section": "Education"})): "2024"}
    select_html = gh_native_select_page([
        {"id": "school--0", "label": "School", "options": ["MIT", "Other"]},
        {"id": "end-year--0", "label": "End date year", "options": ["2023", "2024", "2025", "2026"], "required": True},
    ]).replace(
        '<div><label for="school--0">',
        '<section id="education"><h2>Education</h2><div><label for="school--0">',
        1,
    ).replace(
        '<button type="button" onclick="doSubmit()">',
        '</section><button type="button" onclick="doSubmit()">',
        1,
    ).replace(
        "REQ.every(id => !!document.getElementById(id).value);",
        "REQ.every(id => !!document.getElementById(id).value) "
        "&& document.getElementById('end-year--0').value === '2024';",
    )
    res, events, _, _ = run_gh(browser, F, tmp_path, select_html, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], res
    assert events == ["submitted"]

