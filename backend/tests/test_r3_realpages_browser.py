"""Round 3 "real pages" traps in a real browser: RP-1, 3, 5, 6, 12, 13, 14. Invented people, companies and wordings."""
import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
from ats import greenhouse, onepage
from career_apply_js import FIELD_ERRORS_JS, UNANSWERED_REQUIRED_JS
from conftest import launch_chromium


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    ctx = browser.new_context()
    pg = ctx.new_page()
    yield pg
    ctx.close()


def html(page, body, script=""):
    page.set_content(f"<!doctype html><html><body>{body}<script>window.sent = 0; document.addEventListener('submit', "
                     f"e => {{ window.sent++; e.preventDefault(); }}); {script}</script></body></html>")


# ---------------------------------------------------------------- RP-1
@pytest.mark.parametrize("button", ["<button>Submit</button>", "<button>Add</button>", "<input type=submit>"])
def test_rp1_a_chip_box_never_sends_the_form(page, button):
    html(page, f"<form><div class=skills><input id=s type=text></div>{button}</form>")
    why = {}
    assert cb._fill_chip_list(page, page.locator("#s"), {"label": "Skills"}, "Go", why=why) is False
    assert page.evaluate("window.sent") == 0


def test_rp1_an_add_button_that_is_no_submit_still_adds(page):
    html(page, "<form><div class=skills><input id=s type=text><div id=list></div><button type=button onclick=\"const c = document.createElement('span');"
               " c.textContent = s.value; list.appendChild(c); s.value = '';\">Add</button></div><button>Send</button></form>")
    assert cb._fill_chip_list(page, page.locator("#s"), {"label": "Skills"}, "Go, Rust")
    assert page.evaluate("window.sent") == 0


# ---------------------------------------------------------------- RP-3
LEVER = """<form><label for=location-input>Current location *</label><input id=location-input required><input type=hidden id=selected-location>
  <div class=dropdown-results><div class=dropdown-location style="display:none" onclick="pick(this)">Stale, Nowhere</div>
  <div class=dropdown-location onclick="pick(this)">Pune, Maharashtra, India</div></div></form>"""


def test_rp3_the_visible_suggestion_that_was_read_is_clicked(page):
    html(page, LEVER, "window.pick = o => { const q = id => document.getElementById(id); q('selected-location').value = JSON.stringify({name: o.textContent});"
                      " q('location-input').value = o.textContent; };")
    assert onepage._lever_location(page, {"city": "Pune", "country": "India"}, {"company": "Fabrikam"}) == []
    assert page.locator("#location-input").input_value() == "Pune, Maharashtra, India"


def test_rp3_another_selected_location_is_not_accepted(page):
    html(page, LEVER, "window.pick = o => { const q = id => document.getElementById(id); q('selected-location').value = JSON.stringify({name: 'Stale, Nowhere'});"
                      " q('location-input').value = 'Stale, Nowhere'; };")
    assert onepage._lever_location(page, {"city": "Pune", "country": "India"}, {"company": "Fabrikam"})


# ---------------------------------------------------------------- RP-5
@pytest.mark.parametrize("first,second,yes", [("Nein", "Ja", "Ja"), ("Oui", "Non", "Oui"), ("No", "Yes", "Yes"), ("Sí", "No", "Sí"), ("Não", "Sim", "Sim")])
def test_rp5_yes_no_buttons_in_any_language_and_order(page, first, second, yes):
    html(page, f"<div class=fieldEntry><label>Question *</label><div><button type=button>{first}</button><button type=button>{second}</button></div></div>")
    groups = page.evaluate(onepage.ASHBY_YESNO_JS)
    assert len(groups) == 1
    assert page.locator(f'[data-ajs-yn-o="{groups[0]["k"]}_0"]').inner_text() == yes


# ---------------------------------------------------------------- RP-6
def test_rp6_only_the_lists_the_box_owns_count(page):
    html(page, "<input id=a role=combobox aria-controls='gone live'><input id=b role=combobox aria-controls='mine'>"
               "<div id=live></div><ul role=listbox><li role=option aria-selected=true>Elsewhere</li></ul>"
               "<div id=own></div>")
    page.focus("#b")
    assert page.locator("#b").evaluate(greenhouse.COMBO_READY_JS) is False
    assert page.locator("#b").evaluate(greenhouse.ACTIVE_OPTION_JS) == ""
    html(page, "<input id=a role=combobox aria-controls='note mine'><div id=note></div><ul id=mine role=listbox><li role=option aria-selected=true>Mine</li></ul>")
    page.focus("#a")
    assert page.locator("#a").evaluate(greenhouse.COMBO_READY_JS) is True
    assert page.locator("#a").evaluate(greenhouse.ACTIVE_OPTION_JS) == "Mine"


@pytest.mark.parametrize("prompt", ["Enter the security code", "Saisissez le code de vérification", "Introduce el código de seguridad",
                                    "Bitte den Sicherheitscode eingeben"])
def test_rp6_the_code_step_in_another_language(page, prompt):
    html(page, f"<p>{prompt}</p><input id=security_code maxlength=8>")
    assert page.evaluate(greenhouse.CODE_INPUTS_JS) == [8]


# ---------------------------------------------------------------- RP-12
def test_rp12_a_native_multiple_list_takes_and_reads_back_every_choice(page):
    html(page, "<form><label for=t>Tools</label><select id=t multiple required>" + "".join(f"<option value=v{n}>Tool {n}</option>" for n in range(80))
         + "</select></form>")
    d = next(x for x in cb._collect(page) if x["id"] == "t")
    assert d["multi"] and d["selected"] == []
    assert cb._apply_control(page, d, "select", [3, 41, 79])
    again = next(x for x in cb._collect(page) if x["id"] == "t")
    assert again["selected"] == [3, 41, 79]


# ---------------------------------------------------------------- RP-13
AGREE = """<form novalidate><fieldset><legend>Agreements *</legend>
  <label><input type=checkbox id=terms name=terms required> I accept the terms</label>
  <label><input type=checkbox id=privacy name=privacy required> I accept the privacy notice</label></fieldset></form>"""


def test_rp13_independent_required_boxes_in_one_fieldset(page):
    html(page, AGREE)
    page.check("#terms")
    assert any("privacy" in m for m in page.evaluate(FIELD_ERRORS_JS))
    assert any("privacy" in m for m in page.evaluate(UNANSWERED_REQUIRED_JS))
    assert [d["id"] for d in blanks.gaps(page)] == ["privacy"]


def test_rp13_a_group_that_says_at_least_one_is_satisfied_by_one(page):
    html(page, AGREE.replace("Agreements *", "Select at least one shift *"))
    page.check("#terms")
    assert page.evaluate(FIELD_ERRORS_JS) == []
    assert page.evaluate(UNANSWERED_REQUIRED_JS) == []
    assert blanks.gaps(page) == []


# ---------------------------------------------------------------- RP-14
def test_rp14_a_large_list_and_a_video_question_are_read(page):
    html(page, "<form><label for=v>Record a short video about yourself *</label><input id=v type=file accept='video/*' required>"
               "<label for=m>Start month</label><input id=m type=month></form>")
    got = {d["id"]: d for d in cb._collect(page)}
    assert got["v"]["kind"] == "file" and got["v"]["accept"] == "video/*"
    assert got["m"]["type"] == "month"
