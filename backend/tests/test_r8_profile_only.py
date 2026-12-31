"""Tests for profile-only values and safe form-filling defaults (no hardcoded facts)."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
HUB = ROOT / "hub"
BOT_DIR = ROOT / "tools" / "multi-platform-job-apply-bot"
PATCH_PATH = ROOT / "vendor-patches" / "job-automation.patch"
GUARD_PATH = ROOT / "vendor-patches" / "job-automation-hubguard.py"

if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))


def _load_hubguard():
    spec = importlib.util.spec_from_file_location("job_automation_hubguard", GUARD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_linkedin_bot(monkeypatch, config_attrs):
    cfg = types.ModuleType("config")
    for k, v in config_attrs.items():
        setattr(cfg, k, v)
    monkeypatch.setitem(sys.modules, "config", cfg)
    # Stub selenium & webdriver_manager if not installed or to avoid side effects
    for mod_name in (
        "selenium",
        "selenium.webdriver",
        "selenium.webdriver.common",
        "selenium.webdriver.common.by",
        "selenium.webdriver.common.keys",
        "selenium.webdriver.support",
        "selenium.webdriver.support.ui",
        "selenium.webdriver.support.expected_conditions",
        "selenium.common",
        "selenium.common.exceptions",
        "selenium.webdriver.chrome",
        "selenium.webdriver.chrome.service",
        "selenium.webdriver.chrome.options",
        "webdriver_manager",
        "webdriver_manager.chrome",
    ):
        if mod_name not in sys.modules:
            monkeypatch.setitem(sys.modules, mod_name, types.ModuleType(mod_name))

    sys.modules["selenium.webdriver.common.by"].By = types.SimpleNamespace(
        CSS_SELECTOR="css", XPATH="xpath"
    )
    sys.modules["selenium.webdriver.common.keys"].Keys = types.SimpleNamespace()
    sys.modules["selenium.webdriver.support.ui"].WebDriverWait = lambda *a, **kw: None
    sys.modules["selenium.webdriver.support.ui"].Select = object
    sys.modules["selenium.webdriver.support"].expected_conditions = types.SimpleNamespace()
    excs = sys.modules["selenium.common.exceptions"]
    for exc_name in (
        "NoSuchElementException",
        "TimeoutException",
        "ElementNotInteractableException",
        "StaleElementReferenceException",
    ):
        setattr(excs, exc_name, type(exc_name, (Exception,), {}))
    sys.modules["webdriver_manager.chrome"].ChromeDriverManager = object
    sys.modules["selenium.webdriver.chrome.service"].Service = object
    sys.modules["selenium.webdriver.chrome.options"].Options = object

    spec = importlib.util.spec_from_file_location("linkedin_bot_test", BOT_DIR / "linkedin_bot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _distinctive_profile(tmp_path):
    return {
        "applicant": {
            "name": "Test Owner",
            "email": "owner@example.com",
            "phone": "+919876500001",
            "current_location": "Testville",
            "location": {"city": "Testville", "state": "Teststate", "country": "Testland"},
            "linkedin": "https://linkedin.com/in/test-owner",
            "resume_path": str(tmp_path / "resume.pdf"),
            "experience_years": "3",
            "willing_to_relocate": "Yes",
            "work_authorization": "Yes",
            "requires_sponsorship": "No",
            "education": {
                "highest_level": "Master's",
                "degree": "M.Tech AI",
                "university": "Test University",
                "graduation_year": "2024",
                "gpa": "9.1",
            },
            "cover_note": "Custom cover note",
        },
        "experience": {
            "current_company": "TestCorp",
            "current_title": "Platform Engineer",
        },
        "compensation": {
            "expected_ctc_inr": 777777,
            "current_ctc_inr": 333333,
            "min_ctc_inr": 666666,
            "notice_period_days": 45,
        },
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Testville"],
            "experience_years_filter": "2-5",
            "title_include": "",
            "title_exclude": "",
        },
        "limits": {
            "max_applies_per_run_per_platform": 5,
            "max_applies_per_day_total": 10,
            "delay_between_jobs_sec": 1,
            "delay_between_searches_sec": 1,
        },
        "safety": {"dry_run_default": True, "confirmed_by_user": False},
        "autopilot": {"company_blocklist": []},
        "screening_answers": {},
    }


def test_server_passes_distinctive_profile_values_to_workers(monkeypatch, tmp_path):
    import core
    import server

    profile = _distinctive_profile(tmp_path)
    tools_dir = tmp_path / "tools"
    (tools_dir / "job-automation").mkdir(parents=True)
    (tools_dir / "multi-platform-job-apply-bot").mkdir(parents=True)
    monkeypatch.setattr(core, "TOOLS", tools_dir)
    monkeypatch.setattr(core, "load_profile", lambda: profile)

    server._write_job_automation_config(profile, limit=5)
    ja_cfg = yaml.safe_load((tools_dir / "job-automation" / "config.yaml").read_text())
    app = ja_cfg["applicant"]
    assert app["expected_ctc"] == "777777"
    assert app["current_ctc"] == "333333"
    assert app["min_ctc"] == "666666"
    assert app["notice_period"] == "45"
    assert app["experience_years"] == "3"
    assert app["current_location"] == "Testville"
    assert app["phone"] == "+919876500001"
    assert app["work_authorization"] == "Yes"
    assert app["requires_sponsorship"] == "No"
    assert app["education_level"] == "Master's"
    assert app["country"] == "Testland"

    server.prepare_linkedin({}, limit=5)
    li_cfg_text = (tools_dir / "multi-platform-job-apply-bot" / "config.py").read_text()
    ns = {}
    exec(li_cfg_text, ns)
    assert ns["EXPERIENCE"]["expected_salary"] == "777777"
    assert ns["EXPERIENCE"]["current_salary"] == "333333"
    assert ns["EXPERIENCE"]["min_salary"] == "666666"
    assert ns["EXPERIENCE"]["total_years"] == "3"
    assert ns["WORK_AUTH"]["notice_period"] == "45"
    assert ns["WORK_AUTH"]["authorized_to_work"] == "Yes"
    assert ns["WORK_AUTH"]["require_sponsorship"] == "No"
    assert ns["PERSONAL"]["city"] == "Testville"
    assert ns["PERSONAL"]["phone"] == "+919876500001"
    assert ns["EDUCATION"]["highest_level"] == "Master's"


def test_server_missing_profile_values_write_empty_never_none_or_defaults(monkeypatch, tmp_path):
    import core
    import server

    profile = _distinctive_profile(tmp_path)
    profile["compensation"] = {}
    profile["applicant"]["experience_years"] = None
    profile["applicant"]["current_location"] = ""
    profile["applicant"]["location"] = {}
    profile["applicant"]["work_authorization"] = None
    profile["applicant"]["requires_sponsorship"] = None
    profile["applicant"]["education"] = {}

    tools_dir = tmp_path / "tools"
    (tools_dir / "job-automation").mkdir(parents=True)
    (tools_dir / "multi-platform-job-apply-bot").mkdir(parents=True)
    monkeypatch.setattr(core, "TOOLS", tools_dir)
    monkeypatch.setattr(core, "load_profile", lambda: profile)

    server._write_job_automation_config(profile, limit=5)
    ja_cfg = yaml.safe_load((tools_dir / "job-automation" / "config.yaml").read_text())
    app = ja_cfg["applicant"]
    for key in ("expected_ctc", "current_ctc", "min_ctc", "notice_period", "experience_years",
                "current_location", "work_authorization", "requires_sponsorship", "education_level"):
        assert app[key] == "", f"{key} should be empty when missing, got {app[key]!r}"

    server.prepare_linkedin({}, limit=5)
    li_cfg_text = (tools_dir / "multi-platform-job-apply-bot" / "config.py").read_text()
    ns = {}
    exec(li_cfg_text, ns)
    assert ns["EXPERIENCE"]["expected_salary"] == ""
    assert ns["EXPERIENCE"]["current_salary"] == ""
    assert ns["EXPERIENCE"]["min_salary"] == ""
    assert ns["EXPERIENCE"]["total_years"] == ""
    assert ns["WORK_AUTH"]["notice_period"] == ""
    assert ns["WORK_AUTH"]["authorized_to_work"] == ""
    assert ns["WORK_AUTH"]["require_sponsorship"] == ""


def test_job_automation_patch_has_no_fixed_indeed_values():
    patch_text = PATCH_PATH.read_text(encoding="utf-8")  # the patch holds UTF-8 emoji; Windows defaults to cp1252
    indeed_section = patch_text.split("diff --git a/platforms/naukri.py")[0]
    added_lines = [ln[1:] for ln in indeed_section.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    added = "\n".join(added_lines)
    assert "500000" not in added
    assert "Pune, Maharashtra" not in added
    assert '(["experience", "year"], "0")' not in added
    assert "APPLICANT" in added


def _run_js_dom(script_body: str, args: list, dom_setup_js: str):
    import json, subprocess
    harness = f"""
const CSS = {{ escape: s => String(s) }};
class Event {{ constructor(t, o) {{ this.type = t; }} }}
class HTMLInputElement {{}}
class HTMLTextAreaElement {{}}
class HTMLSelectElement {{}}
Object.defineProperty(HTMLInputElement.prototype, 'value', {{
  get() {{ return this._value ?? ''; }},
  set(v) {{ this._value = String(v); }},
  configurable: true,
}});
Object.defineProperty(HTMLTextAreaElement.prototype, 'value', {{
  get() {{ return this._value ?? ''; }},
  set(v) {{ this._value = String(v); }},
  configurable: true,
}});
Object.defineProperty(HTMLSelectElement.prototype, 'value', {{
  get() {{ return this._value ?? ''; }},
  set(v) {{
    this._value = String(v);
    const idx = this.options.findIndex(o => o.value === this._value);
    if (idx >= 0) this.selectedIndex = idx;
  }},
  configurable: true,
}});
function makeEl(tag, attrs = {{}}, props = {{}}) {{
  const proto = tag === 'select' ? HTMLSelectElement.prototype
              : tag === 'textarea' ? HTMLTextAreaElement.prototype
              : HTMLInputElement.prototype;
  const el = Object.create(proto);
  el.tagName = tag.toUpperCase();
  el.attrs = attrs;
  el.id = attrs.id || '';
  el.type = attrs.type || '';
  el.name = attrs.name || '';
  el.placeholder = attrs.placeholder || '';
  el.disabled = !!props.disabled;
  el.readOnly = !!props.readOnly;
  el.offsetWidth = 100;
  el.offsetHeight = 20;
  el.checked = !!props.checked;
  el.innerText = props.innerText || '';
  el.options = props.options || [];
  el.selectedIndex = props.selectedIndex ?? 0;
  el._value = props.value ?? (el.options[el.selectedIndex]?.value ?? '');
  el.getAttribute = k => el.attrs[k] ?? null;
  el.getClientRects = () => [1];
  el.dispatchEvent = () => true;
  el.closest = sel => (sel === 'label' ? props.closestLabel || null : null);
  el.click = () => {{
    if (el._forInput) {{ el._forInput.checked = true; }}
    else {{ el.checked = !el.checked; }}
  }};
  return el;
}}
{dom_setup_js}
const fn = new Function({json.dumps(script_body)});
const res = fn.apply(null, {json.dumps(args)});
console.log(JSON.stringify({{ res, state: snapshot() }}));
"""
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_hubguard_fill_all_uses_profile_values_and_no_default_dropdowns():
    import asyncio
    import inspect
    hubguard = _load_hubguard()

    # Default select_prefs must be empty
    sig = inspect.signature(hubguard.fill_all)
    assert sig.parameters["select_prefs"].default == ()

    dom_js = """
const lCity = makeEl('label', {for: 'city'}, {innerText: 'City'});
const iCity = makeEl('input', {id: 'city', type: 'text'});
const lSal = makeEl('label', {for: 'sal'}, {innerText: 'Expected Salary'});
const iSal = makeEl('input', {id: 'sal', type: 'text'});
const lExp = makeEl('label', {for: 'exp'}, {innerText: 'Years of Experience'});
const iExp = makeEl('input', {id: 'exp', type: 'text'});
const lNotice = makeEl('label', {for: 'notice'}, {innerText: 'Notice Period'});
const sNotice = makeEl('select', {id: 'notice'}, {
  options: [{value: '', text: 'Select...'}, {value: '0', text: 'Immediately'}, {value: '45', text: '45 days'}],
  selectedIndex: 0,
});
const lSpons = makeEl('label', {for: 'spons'}, {innerText: 'Require Sponsorship?'});
const sSpons = makeEl('select', {id: 'spons'}, {
  options: [{value: '', text: 'Select...'}, {value: 'yes', text: 'Yes'}, {value: 'no', text: 'No'}],
  selectedIndex: 0,
});
const labels = { city: lCity, sal: lSal, exp: lExp, notice: lNotice, spons: lSpons };
const document = {
  querySelector: sel => {
    const m = sel.match(/label\\[for="([^"]+)"\\]/);
    return m ? labels[m[1]] || null : null;
  },
  querySelectorAll: sel => {
    if (sel.includes('input')) return [iCity, iSal, iExp];
    if (sel === 'textarea') return [];
    if (sel === 'select') return [sNotice, sSpons];
    return [];
  },
};
const snapshot = () => ({
  city: iCity.value, sal: iSal.value, exp: iExp.value,
  notice: sNotice.value, spons: sSpons.value,
});
"""

    class FakePage:
        async def evaluate(self, js, cfg):
            out = _run_js_dom(f"return ({js})(arguments[0]);", [cfg], dom_js)
            self.last_state = out["state"]
            return out["res"]

    page = FakePage()
    rules = [
        (["city", "location"], "Testville"),
        (["salary", "ctc"], "777777"),
        (["experience", "year"], "3"),
        (["notice"], "45"),
    ]
    asyncio.run(hubguard.fill_all(page, rules))
    assert page.last_state == {
        "city": "Testville",
        "sal": "777777",
        "exp": "3",
        "notice": "45",
        "spons": "",
    }

    # Missing profile values leave fields empty
    page2 = FakePage()
    asyncio.run(hubguard.fill_all(page2, [(["city"], ""), (["notice"], None)]))
    assert page2.last_state["city"] == ""
    assert page2.last_state["notice"] == ""


def test_linkedin_bot_find_answer_uses_profile_only_and_never_defaults(monkeypatch):
    bot = _load_linkedin_bot(monkeypatch, {
        # changed on purpose (contract 10.3): pay and work permission are answered only for a job whose country is known
        "PERSONAL": {"city": "Testville", "country": "India", "location": "Testville, Teststate", "phone": "+919876500001"},
        "SEARCH": {"location": "India"},
        "WORK_AUTH": {"authorized_to_work": "Yes", "require_sponsorship": "No", "notice_period": "45"},
        "EDUCATION": {"highest_level": "Master's", "degree": "M.Tech AI", "university": "Test University", "graduation_year": "2024", "gpa": "9.1"},
        "EXPERIENCE": {"total_years": "3", "expected_salary": "777777", "current_salary": "333333", "min_salary": "666666"},
        "SAVED_ANSWERS": {},
    })

    assert bot.find_answer("What is your expected CTC?") == "777777"
    assert bot.find_answer("What is your current salary?") == "333333"
    assert bot.find_answer("What is your minimum salary?") == "666666"
    assert bot.find_answer("What is your notice period in days?") == "45"
    assert bot.find_answer("How many years of experience do you have?") == "3"
    assert bot.find_answer("What is your current city?") == "Testville"
    assert bot.find_answer("What is your highest level of education?") == "Master's"
    assert bot.find_answer("Are you legally authorized to work?") == "Yes"
    assert bot.find_answer("Will you now or in the future require sponsorship?") == "No"
    assert bot.find_answer("Do you hold a top secret clearance?") == ""
    assert bot.find_answer("Some completely unknown question") == ""


def test_linkedin_bot_legal_answers_use_the_shared_country_rules(monkeypatch):
    # "Yes" in the profile means authorized where the owner lives, not in every country.
    bot = _load_linkedin_bot(monkeypatch, {
        "PERSONAL": {"city": "Testville", "location": "Testville, India", "country": "India", "phone": ""},
        "WORK_AUTH": {"authorized_to_work": "Yes", "require_sponsorship": "No", "notice_period": "45"},
        "EDUCATION": {}, "EXPERIENCE": {}, "SAVED_ANSWERS": {}, "SEARCH": {"location": "India"},
    })
    assert bot.find_answer("Are you legally authorized to work in India?") == "Yes"
    assert bot.find_answer("Are you legally authorized to work in the United States?") != "Yes"
    assert bot.find_answer("Are you authorized to work in Canada?") != "Yes"
    assert bot.find_answer("Do you hold a valid work visa for Germany?") in ("No", "")
    assert bot.find_answer("Will you now or in the future require sponsorship?") == "No"


def test_linkedin_bot_find_answer_missing_values_stay_empty(monkeypatch):
    bot = _load_linkedin_bot(monkeypatch, {
        "PERSONAL": {"city": "", "location": "", "phone": ""},
        "WORK_AUTH": {"authorized_to_work": "", "require_sponsorship": "", "notice_period": ""},
        "EDUCATION": {"highest_level": "", "degree": ""},
        "EXPERIENCE": {"total_years": "", "expected_salary": "", "current_salary": "", "min_salary": ""},
        "SAVED_ANSWERS": {},
    })
    for q in (
        "What is your expected CTC?",
        "What is your notice period in days?",
        "When can you start?",
        "How many years of experience do you have?",
        "What is your current city?",
        "What is your highest level of education?",
        "Are you legally authorized to work?",
        "Will you require visa sponsorship?",
        "Are you comfortable with travel?",
    ):
        assert bot.find_answer(q) == "", f"Question {q!r} must stay unanswered when missing"


def test_linkedin_bot_fill_js_unsafe_defaults_fixed(monkeypatch):
    bot = _load_linkedin_bot(monkeypatch, {
        "PERSONAL": {}, "WORK_AUTH": {}, "EDUCATION": {}, "EXPERIENCE": {}, "SAVED_ANSWERS": {},
    })
    dom_js = """
const r1 = makeEl('input', {id: 'r1', type: 'radio', name: 'q1'}, {value: 'yes'});
const r2 = makeEl('input', {id: 'r2', type: 'radio', name: 'q1'}, {value: 'no'});
const lr1 = makeEl('label', {for: 'r1'}, {innerText: 'Yes'}); lr1._forInput = r1;
const lr2 = makeEl('label', {for: 'r2'}, {innerText: 'No'}); lr2._forInput = r2;
const sel1 = makeEl('select', {id: 'sel1'}, {
  options: [{value: 'opt0', text: 'Select an option'}, {value: 'opt1', text: 'Option One'}],
  selectedIndex: 0,
});
const cb1 = makeEl('input', {id: 'cb1', type: 'checkbox'}, {value: 'agree'});
const lcb1 = makeEl('label', {for: 'cb1'}, {innerText: 'I agree'}); lcb1._forInput = cb1;
const labels = { r1: lr1, r2: lr2, cb1: lcb1 };

function makeBlock(qSelMap) {
  return {
    querySelector: s => qSelMap[s] || null,
    querySelectorAll: s => qSelMap[s] || [],
  };
}
const blocks = [
  makeBlock({ "input[type='radio']": [r1, r2] }),
  makeBlock({ "select": sel1 }),
  makeBlock({ "input[type='checkbox']": [cb1] }),
];
const document = {
  querySelector: sel => {
    const m = sel.match(/label\\[for="([^"]+)"\\]/);
    return m ? labels[m[1]] || null : null;
  },
  querySelectorAll: () => blocks,
};
const snapshot = () => ({
  r1: r1.checked, r2: r2.checked, sel1_idx: sel1.selectedIndex, cb1: cb1.checked,
});
"""
    out = _run_js_dom(bot._FILL_JS, [bot._BLOCK_SEL, ["Maybe", "", ""]], dom_js)
    assert out["res"] == 0
    assert out["state"] == {"r1": False, "r2": False, "sel1_idx": 0, "cb1": False}

    # Explicit "No" on a checkbox must also leave it unchecked
    out_no = _run_js_dom(bot._FILL_JS, [bot._BLOCK_SEL, ["Maybe", "", "No"]], dom_js)
    assert out_no["res"] == 0
    assert out_no["state"]["cb1"] is False


def test_linkedin_bot_unanswered_question_reports_for_review_and_does_not_submit(monkeypatch):
    bot = _load_linkedin_bot(monkeypatch, {
        "PERSONAL": {}, "WORK_AUTH": {}, "EDUCATION": {}, "EXPERIENCE": {}, "SAVED_ANSWERS": {},
    })
    reviewed = []
    monkeypatch.setattr(bot, "report_for_review", lambda job, qs: reviewed.append((job, qs)), raising=False)
    monkeypatch.setattr(bot, "sleep", lambda *a, **kw: None)

    clicked = []

    class FakeBtn:
        def __init__(self, name):
            self.name = name
        def click(self):
            clicked.append(self.name)

    class FakeDriver:
        window_handles = ["h1"]
        def execute_script(self, script, *args):
            if script == bot._LABELS_JS:
                return ["Do you have security clearance?"]
            if script == bot._FILL_JS:
                return 0
            return None
        def find_element(self, by, sel):
            if "Dismiss" in sel:
                return FakeBtn("dismiss")
            if "Submit" in sel:
                return FakeBtn("submit")
            raise sys.modules["selenium.common.exceptions"].NoSuchElementException()

    ok = bot.handle_easy_apply_modal(FakeDriver(), "DevOps Engineer @ Acme")
    assert ok is False
    assert "submit" not in clicked
    assert reviewed == [("DevOps Engineer @ Acme", ["Do you have security clearance?"])]


def test_linkedin_bot_fill_field_ignores_empty_and_no_checkbox(monkeypatch):
    bot = _load_linkedin_bot(monkeypatch, {
        "PERSONAL": {}, "WORK_AUTH": {}, "EDUCATION": {}, "EXPERIENCE": {}, "SAVED_ANSWERS": {},
    })
    actions = []

    class FakeEl:
        def __init__(self, tag, ftype=""):
            self.tag_name = tag
            self._ftype = ftype
        def get_attribute(self, name):
            return self._ftype if name == "type" else None
        def is_selected(self):
            return False
        def click(self):
            actions.append(("click", self.tag_name, self._ftype))
        def clear(self):
            actions.append(("clear", self.tag_name, self._ftype))
        def send_keys(self, ch):
            actions.append(("type", ch))

    for ans in ("", None):
        bot.fill_field(FakeEl("select"), ans)
        bot.fill_field(FakeEl("input", "radio"), ans)
        bot.fill_field(FakeEl("input", "checkbox"), ans)
        bot.fill_field(FakeEl("input", "text"), ans)
    bot.fill_field(FakeEl("input", "checkbox"), "No")
    assert actions == []


def test_job_automation_patch_applies_cleanly(tmp_path):
    import re as _re
    import subprocess
    patch_bytes = PATCH_PATH.read_bytes()
    # Reconstruct pre-image files from the unified diff (preserving CRLF and no-newline-at-EOF)
    repo = tmp_path / "job_automation_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)

    current_file = None
    lines_by_file = {}
    no_eof_nl = set()
    in_hunk = False
    last_kind = None
    for raw in patch_bytes.splitlines(keepends=True):
        if raw.startswith(b"diff --git "):
            parts = raw.decode().split()
            current_file = parts[2][2:]  # strip a/
            lines_by_file.setdefault(current_file, [])
            in_hunk = False
            last_kind = None
        elif raw.startswith(b"@@ "):
            m = _re.match(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", raw)
            assert m, f"Invalid hunk header: {raw!r}"
            old_start = int(m.group(1))
            buf = lines_by_file[current_file]
            while len(buf) < old_start - 1:
                buf.append(f"# pad {len(buf) + 1}\n".encode())
            in_hunk = True
            last_kind = None
        elif in_hunk:
            if raw.startswith(b" ") or raw.startswith(b"-"):
                lines_by_file[current_file].append(raw[1:])
                last_kind = "old"
            elif raw.startswith(b"+"):
                last_kind = "new"
            elif raw.startswith(b"\\ No newline at end of file") and last_kind == "old":
                no_eof_nl.add(current_file)

    for rel, file_lines in lines_by_file.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        content = b"".join(file_lines)
        if rel in no_eof_nl:
            content = content.rstrip(b"\r\n")
        p.write_bytes(content)

    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    # CI runners have no git identity; give this throwaway repo its own.
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                    "commit", "-q", "-m", "base"], cwd=repo, check=True)
    res = subprocess.run(["git", "apply", "--check", str(PATCH_PATH)], cwd=repo, capture_output=True, text=True)
    assert res.returncode == 0, f"git apply --check failed: {res.stderr}"
    res2 = subprocess.run(["git", "apply", str(PATCH_PATH)], cwd=repo, capture_output=True, text=True)
    assert res2.returncode == 0, f"git apply failed: {res2.stderr}"


def test_per_country_work_auth_resolves_for_job_automation_and_stays_dict_for_linkedin(monkeypatch, tmp_path):
    import core
    import server
    import server_apply

    tools_dir = tmp_path / "tools"
    (tools_dir / "job-automation").mkdir(parents=True)
    (tools_dir / "multi-platform-job-apply-bot").mkdir(parents=True)
    monkeypatch.setattr(core, "TOOLS", tools_dir)

    work_auth = {"India": "Yes", "Japan": "No"}
    sponsorship = {"India": "No", "Japan": "Yes"}

    # Residence India -> job-automation gets "Yes" for work_authorization, "No" for requires_sponsorship, no dict strings anywhere
    profile_in = _distinctive_profile(tmp_path)
    profile_in["applicant"]["location"] = {"city": "Pune", "state": "Maharashtra", "country": "India"}
    profile_in["applicant"]["work_authorization"] = work_auth
    profile_in["applicant"]["requires_sponsorship"] = sponsorship
    monkeypatch.setattr(core, "load_profile", lambda: profile_in)

    def _assert_no_dict_strings(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                _assert_no_dict_strings(v)
        elif isinstance(obj, list):
            for v in obj:
                _assert_no_dict_strings(v)
        else:
            s = str(obj)
            assert "{" not in s and "'Japan'" not in s

    server._write_job_automation_config(profile_in, limit=5)
    ja_text_in = (tools_dir / "job-automation" / "config.yaml").read_text()
    ja_cfg_in = yaml.safe_load(ja_text_in)
    assert ja_cfg_in["applicant"]["work_authorization"] == "Yes"
    assert ja_cfg_in["applicant"]["requires_sponsorship"] == "No"
    assert "'Japan'" not in ja_text_in
    _assert_no_dict_strings(ja_cfg_in)

    # Residence Canada -> job-automation gets "" for unknown country
    profile_ca = _distinctive_profile(tmp_path)
    profile_ca["applicant"]["location"] = {"city": "Toronto", "state": "ON", "country": "Canada"}
    profile_ca["applicant"]["work_authorization"] = work_auth
    profile_ca["applicant"]["requires_sponsorship"] = sponsorship
    server._write_job_automation_config(profile_ca, limit=5)
    ja_text_ca = (tools_dir / "job-automation" / "config.yaml").read_text()
    ja_cfg_ca = yaml.safe_load(ja_text_ca)
    assert ja_cfg_ca["applicant"]["work_authorization"] == ""
    assert ja_cfg_ca["applicant"]["requires_sponsorship"] == ""
    assert "'Japan'" not in ja_text_ca
    _assert_no_dict_strings(ja_cfg_ca)

    # LinkedIn config keeps dict literal and _legal_answer / find_answer decides per country
    monkeypatch.setattr(core, "load_profile", lambda: profile_in)
    server_apply.prepare_linkedin({}, limit=5)
    li_cfg_text = (tools_dir / "multi-platform-job-apply-bot" / "config.py").read_text()
    ns = {}
    exec(li_cfg_text, ns)
    assert ns["WORK_AUTH"]["authorized_to_work"] == work_auth
    assert ns["WORK_AUTH"]["require_sponsorship"] == sponsorship

    bot = _load_linkedin_bot(monkeypatch, ns)
    assert bot.find_answer("Are you authorized to work in Japan?") == "No"
    assert bot.find_answer("Are you authorized to work in India?") == "Yes"
    assert bot.find_answer("Are you authorized to work in the United States?") != "Yes"

