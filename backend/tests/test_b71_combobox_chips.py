"""Build 71 regression tests: React Select singleValue readback and idempotent chip_list widgets."""
from __future__ import annotations

import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as br
import career_apply_js as js

REACT_SELECT_HTML = """<!doctype html>
<html><body>
  <form>
    <div>
      <label id="currentLocation-label">Current Country<span>*</span></label>
      <div class="Dropdown_selectBox__d1GbF dropdown__control">
        <div class="dropdown__value-container css-hlgwow">
          <div class="dropdown__placeholder" id="ph">Select...</div>
          <div class="dropdown__input-container css-19bb58m" data-value="">
            <input id="react-select-2-input" role="combobox" type="text"
                   aria-autocomplete="list" aria-expanded="false" aria-haspopup="true"
                   aria-labelledby="currentLocation-label" aria-controls="rs-menu" value=""
                   style="width:120px;height:24px;display:inline-block">
          </div>
        </div>
      </div>
      <div id="rs-menu" role="listbox" style="display:none">
        <div role="option" data-val="Afghanistan">Afghanistan</div>
        <div role="option" data-val="British Indian Ocean Territory">British Indian Ocean Territory</div>
        <div role="option" data-val="India">India</div>
      </div>
    </div>
    <script>
      const inp = document.getElementById('react-select-2-input');
      const menu = document.getElementById('rs-menu');
      const vc = document.querySelector('.dropdown__value-container');
      const opts = [...menu.querySelectorAll('[role=option]')];
      const show = () => {
        const q = inp.value.trim().toLowerCase();
        menu.style.display = 'block';
        inp.setAttribute('aria-expanded', 'true');
        for (const o of opts) {
          o.style.display = (!q || o.textContent.toLowerCase().includes(q)) ? 'block' : 'none';
        }
      };
      inp.addEventListener('focus', show);
      inp.addEventListener('input', show);
      for (const o of opts) {
        o.addEventListener('click', () => {
          inp.value = '';
          const ph = document.getElementById('ph');
          if (ph) ph.remove();
          let sv = vc.querySelector('.dropdown__single-value');
          if (!sv) {
            sv = document.createElement('div');
            sv.className = 'dropdown__single-value';
            vc.prepend(sv);
          }
          sv.textContent = o.textContent;
          menu.style.display = 'none';
          inp.setAttribute('aria-expanded', 'false');
        });
      }
    </script>
  </form>
</body></html>
"""

AMBIGUOUS_COMBOBOX_HTML = """<!doctype html>
<html><body>
  <form>
    <div class="dropdown__control">
      <div class="dropdown__single-value">India</div>
      <input id="c1" role="combobox" aria-label="Country A" type="text" value="" style="width:120px;height:24px">
      <input id="c2" role="combobox" aria-label="Country B" type="text" value="" style="width:120px;height:24px">
    </div>
  </form>
</body></html>
"""

KEKA_CHIP_HTML = """<!doctype html>
<html><body>
  <form>
    <div class="form-group col-sm-12">
      <label for="skills">Skills <span>*</span></label>
      <div class="d-flex align-items-center flex-wrap" id="skills-container">
        <div id="skills-list"></div>
        <div class="flex-grow-1">
          <input type="text" placeholder="Add new skill" id="skills" required
                 onkeyup="checkSkillHasValue(this)" style="width:160px;height:28px">
        </div>
        <span id="skillCheck" style="display:none; width:24px; height:24px; cursor:pointer"
              onclick="addNewSkill()">+</span>
      </div>
    </div>
    <script>
      const added = new Set();
      function checkSkillHasValue(el) {
        const btn = document.getElementById('skillCheck');
        btn.style.display = el.value.trim().length > 0 ? 'inline-flex' : 'none';
      }
      function addNewSkill() {
        const el = document.getElementById('skills');
        const val = el.value.trim();
        if (!val) return;
        if (!added.has(val.toLowerCase())) {
          added.add(val.toLowerCase());
          const idx = added.size - 1;
          const chip = document.createElement('div');
          chip.id = 'skill-' + idx;
          chip.innerHTML = '<span>' + val + '</span><span class="ki-close" onclick="this.parentElement.remove()">x</span>'
            + '<div id="skill-' + idx + '-input-field"><input type="hidden" name="skills[' + idx + '].name" value="' + val + '"></div>';
          document.getElementById('skills-list').before(chip);
        }
        el.value = '';
        document.getElementById('skillCheck').style.display = 'none';
      }
    </script>
  </form>
</body></html>
"""


def _with_page(html: str, fn):
    from conftest import launch_chromium

    gen = launch_chromium()
    browser = next(gen)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    try:
        page.set_content(html)
        fn(page)
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_react_select_country_combobox_readback():
    def check(page):
        fields = page.evaluate(js.COLLECT_JS)
        country = next(f for f in fields if "Current Country" in f["label"])
        assert country["role"] == "combobox"
        assert country["value"] == ""
        why = {}
        assert br._apply_action(page, country, "fill", "India", why=why) is True
        assert why.get("error") is None
        fields2 = page.evaluate(js.COLLECT_JS)
        country2 = next(f for f in fields2 if "Current Country" in f["label"])
        assert country2["value"] == "India"

    _with_page(REACT_SELECT_HTML, check)


def test_ambiguous_combobox_container_does_not_borrow_single_value():
    def check(page):
        fields = page.evaluate(js.COLLECT_JS)
        assert [f["value"] for f in fields] == ["", ""]

    _with_page(AMBIGUOUS_COMBOBOX_HTML, check)


def test_keka_chip_list_is_idempotent_on_repass_and_reads_existing_chips():
    def check(page):
        fields = page.evaluate(js.COLLECT_JS)
        sk = next(f for f in fields if f["id"] == "skills")
        assert sk["widget"] == "chip_list"
        assert sk["value"] == ""
        loc = page.locator(f'[data-ajs="{sk["i"]}"]').first
        assert br._fill_chip_list(page, loc, sk, "Python, AWS") is True
        assert page.locator('#skills-container [id^="skill-"]:not([id$="-input-field"])').count() == 2
        assert br._fill_chip_list(page, loc, sk, "Python, AWS") is True
        assert page.locator('#skills-container [id^="skill-"]:not([id$="-input-field"])').count() == 2
        fields2 = page.evaluate(js.COLLECT_JS)
        sk2 = next(f for f in fields2 if f["id"] == "skills")
        assert sk2["value"] == "Python, AWS"

    _with_page(KEKA_CHIP_HTML, check)
