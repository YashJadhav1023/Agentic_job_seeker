"""Right before Submit: no required control unanswered, no form sent that could not be read, no government id in a picture."""
import re

import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
from test_unusual_layouts import F, _apply, _form, browser, serve  # noqa: F401 - fixtures

pytestmark = pytest.mark.filterwarnings("ignore")
STAR = "<span aria-hidden=true>*</span>"
# (page body, the page's own state, answer of the owner, value that must be sent; None = Submit is not pressed)
MENU = ("<div class=row><label id=l1>Preferred shift</label><button type=button id=c1 aria-haspopup=listbox aria-expanded=false {req} aria-controls=u1 aria-labelledby='l1 c1' "
        "onclick=\"u1.hidden=false\">Select One</button><ul id=u1 role=listbox hidden>"
        "<li role=option onclick=\"c1.innerText='Day';G.sh=()=>'Day';u1.hidden=true\">Day</li><li role=option onclick=\"c1.innerText='Night';G.sh=()=>'Night';u1.hidden=true\">Night</li></ul></div>")
CLOSES = "document.addEventListener('keydown', e => { if (e.key === 'Escape') u1.hidden = true; });"  # like every real menu
REQUIRED = {
    "button_menu_aria_required": (MENU.format(req="aria-required=true"), CLOSES, "Day"),
    "button_menu_star": (MENU.format(req="").replace("shift</label>", "shift *</label>"), CLOSES, "Day"),
    "text_div_combobox": ("<div class=row><label id=l1>Preferred shift *</label><div id=c1 role=combobox tabindex=0 aria-labelledby=l1 style='height:30px;border:1px solid'>Select...</div></div>", "", None),
    "aria_required_combobox": ("<div class=row><label id=l1>Preferred shift</label><div id=c1 role=combobox tabindex=0 aria-required=true aria-labelledby=l1 style='height:30px;border:1px solid'></div></div>", "", None),
    "radio_group_star_in_legend": (f"<fieldset><legend>Preferred shift {STAR}</legend><label><input type=radio name=sh value=Day>Day</label><label><input type=radio name=sh value=Night>Night</label></fieldset>", "", "Day"),
    "checkbox_required": ("<div class=row><label><input type=checkbox name=sh value=Day required> I can start in the Day shift</label></div>", "", None),
    "select_with_dummy": ("<div class=row><label for=sh>Preferred shift *</label><select id=sh name=sh required><option value=''>Select</option><option>Day</option><option>Night</option></select></div>", "", "Day"),
    "text_required_by_class": ("<div class='row required'><label for=sh class=required>Preferred shift</label><input id=sh name=sh aria-required=true></div>", "", "Day"),
    "readonly_empty": ("<div class=row><label for=sh>Preferred shift *</label><input id=sh name=sh readonly required></div>", "", None),
}


@pytest.mark.parametrize("name", REQUIRED)
@pytest.mark.parametrize("answered", [False, True])
def test_a_required_control_is_answered_or_the_form_is_not_sent(browser, serve, F, tmp_path, monkeypatch, name, answered):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    body, script, want = REQUIRED[name]
    r, asked, events = _apply(browser, serve, F, tmp_path, _form(body, script, []), [("shift", "Day")] if answered else [])
    sent = [e["data"] for e in events if e["type"] == "sent"]
    if sent:
        assert answered and want and sent[0]["sh"] == want, (sent, r["reason"], asked)
    else:
        assert not r["submission_attempted"], r["reason"]
        assert not (answered and want), (r["status"], r["reason"], asked)


@pytest.mark.parametrize("name", ["look", "standing"])
def test_a_form_that_cannot_be_read_is_not_sent(browser, serve, F, tmp_path, monkeypatch, name):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    real = getattr(blanks, name)

    def broken(scope, strict=False):
        if strict:
            raise RuntimeError("page gone")
        return real(scope)
    monkeypatch.setattr(blanks, name, broken)
    r, _, events = _apply(browser, serve, F, tmp_path, _form("", "", []))
    assert not [e for e in events if e["type"] == "sent"] and not r["submission_attempted"]
    assert r["status"] == "unresolved" and "could not be read" in r["reason"], r


def test_a_form_that_can_be_read_the_second_time_is_sent(browser, serve, F, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    real, failed = blanks.standing, []

    def once(scope, strict=False):
        if strict and not failed:
            failed.append(1)
            raise RuntimeError("busy")
        return real(scope, strict)
    monkeypatch.setattr(blanks, "standing", once)
    r, _, events = _apply(browser, serve, F, tmp_path, _form("", "", []))
    assert failed and r["status"] == "applied" and [e["type"] for e in events] == ["sent"], r


def test_a_government_id_is_covered_in_the_picture_and_sent_as_typed(browser, serve, F, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    from playwright.sync_api import Page
    styles, real = [], Page.screenshot

    def shot(page, **k):
        styles.append(page.evaluate("() => { const e = document.querySelector('[name=pan]'); return e && [e.value, e.style.webkitTextSecurity]; }"))
        return real(page, **k)
    monkeypatch.setattr(Page, "screenshot", shot)
    r, asked, events = _apply(browser, serve, F, tmp_path, _form("<div class=row><label for=pan>PAN number *</label><input id=pan name=pan required></div>", "", ["pan"]), [("PAN", "ABCDE1234F")])
    assert [e["data"]["pan"] for e in events if e["type"] == "sent"] == ["ABCDE1234F"], (r["reason"], asked)
    assert ["ABCDE1234F", "disc"] in styles and not [x for x in styles if x and x[0] == "ABCDE1234F" and x[1] != "disc"], styles
    assert not re.search("ABCDE1234F", str({k: v for k, v in r.items()})), r
