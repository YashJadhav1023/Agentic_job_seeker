"""Build 63 regression tests from live read-only DOM probes:
1. Minfy Keka (#1152): real Keka inserts <div id="skill-0"><span>AWS</span>...</div> BEFORE empty
   <div id="skills-list"></div> inside #skills-container (with hidden <input name="skills[0].name">).
   _fill_chip_list() must fall back to #skills-container when #skills-list is empty.
2. PLANON TalentSoft (#1153): detect(), identity(), consistent(), APPLY_RX for "Apply for vacancy",
   and strict entry_buttons() allowance for TalentSoft's postback <input type="submit" value="Apply for vacancy">.
3. verify_mail accepts talent-soft.com verification sender domain.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import ats  # noqa: E402
from ats import portals  # noqa: E402
import career_apply_browser as cab  # noqa: E402
from career_apply_fields import APPLY_RX  # noqa: E402
from test_career_apply import browser  # noqa: E402,F401 - uses installed chromium-1248
import verify_mail  # noqa: E402


def test_real_keka_sibling_skills_chips_verify_cleanly(browser):  # noqa: F811
    html = """<!doctype html><html><body>
      <form>
        <div class="form-group">
          <label for="skills">Skills</label>
          <div id="skills-container">
            <div id="skills-list"></div>
            <div>
              <input type="text" placeholder="Add new skill" id="skills" onkeyup="checkSkillHasValue(this)">
            </div>
            <span id="skillCheck" style="display:none;width:24px;height:24px;" onclick="addNewSkill()"></span>
          </div>
        </div>
      </form>
      <script>
        const skillsList = [];
        function checkSkillHasValue(el) {
          document.getElementById('skillCheck').style.display = el.value.trim() ? 'inline-flex' : 'none';
        }
        function addNewSkill() {
          const el = document.getElementById('skills');
          const v = el.value.trim();
          if (!v) return;
          const idx = skillsList.length;
          skillsList.push({name: v});
          const chip = document.createElement('div');
          chip.id = 'skill-' + idx;
          chip.innerHTML = '<span>' + v + '</span><span onclick="this.parentElement.remove()"></span>'
            + '<div id="skill-' + idx + '-input-field"><input type="hidden" name="skills[' + idx + '].name" value="' + v + '"></div>';
          const list = document.getElementById('skills-list');
          list.parentElement.insertBefore(chip, list);
          el.value = '';
          checkSkillHasValue(el);
        }
      </script>
    </body></html>"""
    ctx = browser.new_context()
    try:
        pg = ctx.new_page()
        pg.set_content(html)
        descs = cab._collect(pg)
        skill = next(d for d in descs if d["id"] == "skills")
        assert skill.get("widget") == "chip_list" and skill.get("multi") is True
        assert cab._apply_action(pg, skill, "fill", json.dumps(["AWS", "Docker", "Kubernetes"])) is True
        hidden_vals = pg.evaluate("() => [...document.querySelectorAll('input[type=hidden]')].map(e => e.value)")
        assert hidden_vals == ["AWS", "Docker", "Kubernetes"]
        assert pg.locator("#skills-list").inner_html() == ""
    finally:
        ctx.close()


def test_talentsoft_detect_identity_and_postback_apply_button():
    url = "https://planon-employee.talent-soft.com/job/job-cloud-engineer-_1895.aspx"
    other = "https://planon-employee.talent-soft.com/job/job-other-role-_9999.aspx"
    assert ats.detect(url) == "talentsoft"
    assert portals.identity("talentsoft", url) == ("planon-employee.talent-soft.com", "1895")
    assert portals.consistent(url, url) is True
    assert portals.consistent(url, other) is False
    assert ats.detect("https://www.talent-soft.com/job/x_1.aspx") is None
    assert APPLY_RX.match("Apply for vacancy")
    assert APPLY_RX.match("Apply for this vacancy")

    apply_btn = {"tag": "input", "type": "submit", "form": True, "text": "Apply for vacancy", "aria": "", "disabled": False, "cookie": False, "href": "", "data_urls": []}
    submit_btn = {"tag": "input", "type": "submit", "form": True, "text": "Submit application", "aria": "", "disabled": False, "cookie": False, "href": "", "data_urls": []}
    picked = portals.entry_buttons("talentsoft", url, [apply_btn, submit_btn], [apply_btn])
    assert picked == [apply_btn]
    # Non-TalentSoft portals still refuse form+submit controls.
    assert portals.entry_buttons("keka", "https://acme.keka.com/careers/jobdetails/123", [apply_btn], [apply_btn]) == []


def test_verify_mail_accepts_talentsoft_sender():
    got = verify_mail.extract(
        "Verify email",
        "Your verification code is 314159.",
        "planon-employee.talent-soft.com",
        sender="Careers <no-reply@talent-soft.com>",
    )
    assert got["code"] == "314159"
