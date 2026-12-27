"""Build 53 regression tests for real ATS widget patterns and review question scoping:
1. Keka `#skills-container` / `Add new skill` / `#skillCheck` detected as `chip_list` (`multi: True`)
   and filled one item at a time (triggering keyup + click add trigger or Enter) with verification.
2. Unscoped short `form_qa` rows (like Tarento's `Skills * | Add new skill`) must NOT leak onto
   unrelated companies (like Particle41) whose prose happens to contain the word "skills".
3. `review_inbox._question_dict` exposes `multi` and `qtype` (`chip_list` vs `checkbox_group`).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab  # noqa: E402
import career_apply_decide as cad  # noqa: E402
import review_inbox  # noqa: E402


def _playwright_or_skip():
    if os.environ.get("JOBHUB_OFFLINE_NO_BROWSER") == "1":
        pytest.skip("offline runner without Chromium")
    pw = pytest.importorskip("playwright.sync_api")
    return pw.sync_playwright


def test_keka_skills_widget_detected_and_filled_via_check_button():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form>
        <div class="form-group">
          <label for="skills">Skills <span>*</span></label>
          <div id="skills-container">
            <div id="skills-list"></div>
            <input type="text" placeholder="Add new skill" id="skills" onkeyup="checkSkillHasValue(this)" required>
            <span id="skillCheck" style="display:none" onclick="addNewSkill()">Add</span>
          </div>
        </div>
      </form>
      <script>
        function checkSkillHasValue(el) {
          document.getElementById('skillCheck').style.display = el.value.trim() ? 'inline-block' : 'none';
        }
        function addNewSkill() {
          const el = document.getElementById('skills');
          const v = el.value.trim();
          if (!v) return;
          const chip = document.createElement('span');
          chip.className = 'skill-chip';
          chip.textContent = v;
          document.getElementById('skills-list').appendChild(chip);
          el.value = '';
          checkSkillHasValue(el);
        }
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            skill = next(d for d in descs if d["id"] == "skills")
            assert skill.get("multi") is True
            assert skill.get("widget") == "chip_list"
            assert cab._apply_action(page, skill, "fill", json.dumps(["AWS", "Docker", "Kubernetes"])) is True
            chips = page.locator("#skills-list .skill-chip").all_inner_texts()
            assert chips == ["AWS", "Docker", "Kubernetes"]
        finally:
            b.close()


def test_chip_list_falls_back_to_enter_when_no_add_button():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form>
        <div id="skills-container">
          <div id="skills-list"></div>
          <label for="s">Skills *</label>
          <input id="s" type="text" placeholder="Add a skill" required>
        </div>
      </form>
      <script>
        document.getElementById('s').addEventListener('keydown', e => {
          if (e.key === 'Enter') {
            e.preventDefault();
            const v = e.target.value.trim();
            if (!v) return;
            const c = document.createElement('span');
            c.className = 'tag';
            c.textContent = v;
            document.getElementById('skills-list').appendChild(c);
            e.target.value = '';
          }
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            skill = next(d for d in descs if d["id"] == "s")
            assert skill.get("widget") == "chip_list"
            assert cab._apply_action(page, skill, "fill", "Python, Terraform, Python") is True
            assert page.locator("#skills-list .tag").all_inner_texts() == ["Python", "Terraform"]
        finally:
            b.close()


def test_parse_chip_items_handles_json_csv_and_dedup():
    assert cab._parse_chip_items('["AWS", "Docker", "aws", " "]') == ["AWS", "Docker"]
    assert cab._parse_chip_items("Python, Linux; kubernetes\npython") == ["Python", "Linux", "kubernetes"]
    assert cab._parse_chip_items("") == []


def test_review_inbox_does_not_leak_unscoped_skills_onto_unrelated_prose():
    pending = [
        {"id": 146, "question": "Skills * | Add new skill", "options": [], "scope": "", "company": "Tarento", "multi": True},
        {"id": 200, "question": "4,00,000 to 6,00,000 per year", "options": [], "scope": "particle41", "company": "Particle41"},
    ]
    detail_particle = (
        "The form waited for your answer to "
        "\"Our compensation is based on experience, expertise, and skills. "
        "To offer a competitive package, what is your desired annual compensation range? *\": "
        "4,00,000 to 6,00,000 per year"
    )
    got_p41 = review_inbox._matched_questions(pending, "Particle41", detail_particle, location="India")
    assert [q["id"] for q in got_p41] == [200]

    detail_tarento = "required fields not answerable: Skills * (needs specific verified skills)"
    got_tarento = review_inbox._matched_questions(pending, "Tarento", detail_tarento, location="KA, India")
    assert [q["id"] for q in got_tarento] == [146]


def test_question_dict_exposes_multi_and_qtype():
    q_chips = review_inbox._question_dict({"id": 1, "question": "Skills *", "options": [], "multi": 1})
    assert q_chips["multi"] is True and q_chips["qtype"] == "chip_list"
    q_group = review_inbox._question_dict({"id": 2, "question": "Salary?", "options": ["A", "B"], "multi": 1})
    assert q_group["multi"] is True and q_group["qtype"] == "checkbox_group"
    q_plain = review_inbox._question_dict({"id": 3, "question": "Notice?", "options": [], "multi": 0})
    assert q_plain["multi"] is False and q_plain["qtype"] == ""


def test_ask_missing_marks_chip_list_question_multi(tmp_path, monkeypatch):
    import attention
    import core
    import form_qa

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    seen_meta = {}
    orig_remember = form_qa.remember
    called = {}

    def spy_remember(*args, **kwargs):
        called.update(args=args, kwargs=kwargs)
        return orig_remember(*args, **kwargs)

    class _CM:
        def __init__(self, **kw):
            seen_meta.update(kw)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(attention, "question_meta", _CM)
    monkeypatch.setattr(form_qa, "remember", spy_remember)
    d = {"kind": "text", "label": "Skills * | Add new skill", "required": True, "options": [], "multi": True, "widget": "chip_list"}
    n = cad._ask_missing([d], {"qa": {}}, {"company": "Tarento", "location": "India"},
                         lambda prompt, opts: '["AWS", "Docker"]', {"left": 3})
    assert n == 1
    assert seen_meta.get("multi") is True and seen_meta.get("qtype") == "chip_list"
    assert called["kwargs"].get("multi") is True
    rows = form_qa.pending() + form_qa.all_questions()
    saved = next(r for r in rows if "skills" in (r.get("qkey") or ""))
    assert saved["multi"] is True


def test_chip_list_does_not_false_positive_on_broad_stage_class_or_substring():
    sync_playwright = _playwright_or_skip()
    html = """<!doctype html><html><body>
      <form class="form-stage">
        <div class="required-tag">
          <label for="city">City *</label>
          <input id="city" type="text" required>
        </div>
        <div class="stage-note">
          <label for="note">Notes</label>
          <input id="note" type="text">
          <button type="button">Add</button>
        </div>
        <div id="skills-container">
          <div id="skills-list"><span>Google</span></div>
          <label for="skills">Skills *</label>
          <input id="skills" type="text" placeholder="Add new skill" required>
          <span id="skillCheck" onclick="addOnlyFirst()">Add</span>
        </div>
      </form>
      <script>
        window.n = 0;
        function addOnlyFirst() {
          const el = document.getElementById('skills');
          if (el.value.trim().toLowerCase() === 'go') {
            el.value = '';
            return; // silently fails to add "go" (must NOT match "Google")
          }
          const s = document.createElement('span');
          s.textContent = el.value.trim();
          document.getElementById('skills-list').appendChild(s);
          el.value = '';
        }
      </script>
    </body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page()
            page.set_content(html)
            descs = cab._collect(page)
            city = next(d for d in descs if d["id"] == "city")
            note = next(d for d in descs if d["id"] == "note")
            skill = next(d for d in descs if d["id"] == "skills")
            assert not city.get("widget")
            assert not note.get("widget")
            assert skill.get("widget") == "chip_list"
            assert cab._apply_action(page, skill, "fill", '["AWS", "Go"]') is False
        finally:
            b.close()
