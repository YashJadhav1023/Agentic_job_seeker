"""The other side of the repairs L8 and L13 to L21 (test_more_layouts.py has the pages that must work): what must NOT be taken for
a submit button, a refusal, a chosen entry, a step or a list. Invented pages only."""
import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
import career_apply_js as js
import copilot
import more_layout_pages as pages
import test_more_layouts as more
import test_unusual_layouts as ul
from more_layout_pages import AREA, LEVEL, LV, OUT, OUTAGE, RADIO, TX, WANT, opts
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_more_layouts import site  # noqa: F401
from test_unusual_layouts import browser  # noqa: F401


def case(body="", want=None, owner=(), **k):
    """One page in the format of more_layout_pages, outside its table."""
    n = len(pages.CASES)
    pages.add("own", "own", body, want, owner, **k)
    return pages.CASES.pop(n)


@pytest.fixture
def run(browser, site, F, tmp_path, monkeypatch):  # noqa: F811
    def go(*a, **k):
        r, asked, events, _, _ = more.run_server(browser, site, F, tmp_path, monkeypatch, case(*a, **k))
        return r, asked, [e["type"] for e in events], [e["data"] for e in events if e["type"] == "sent"]
    return go


def sent_nothing(r, kinds):
    return "sent" not in kinds and not r["submission_attempted"] and r["status"] not in ("applied", "unconfirmed")


# ---------------------------------------------------------------- L15
def button(text, **k):
    return {"text": text, "tag": "button", "type": "submit", "form": True, "form_key": 0, "owns_fields": True, "only_submit": True, **k}


@pytest.mark.parametrize("text, kind", [
    ("გაგზავნა", "submit"), ("Ներկայացնել", "submit"), ("Отправить заявку", "submit"), ("שלח מועמדות", "submit"), ("تقديم الطلب", "submit"), ("Kirim lamaran", "submit"),
    ("التالي", "next"), ("Далее", "next"), ("הבא", "next"), ("ถัดไป", "next"),
    ("حفظ", None), ("Сохранить", None), ("Отмена", None), ("בטל", None), ("ביטול", None), ("Войти", None), ("Save", None), ("Tallenna", None), ("保存", None), ("सहेजें", None)])
def test_the_only_submit_button_of_a_language_nobody_reads(text, kind):
    assert cb._site_nav_kind(button(text)) == kind


@pytest.mark.parametrize("more_", [{"only_submit": False}, {"aux": True}, {"cookie": True}])
def test_an_unread_button_that_is_not_the_only_submit_is_none(more_):
    assert cb._site_nav_kind(button("გაგზავნა", **more_)) is None


@pytest.mark.parametrize("b, kind", [
    ({"text": "Submit application", "href": "#"}, "submit"), ({"text": "Submit application", "href": "javascript:void(0)"}, "submit"), ({"text": "Submit application", "href": "#!"}, "submit"),
    ({"text": "Submit application", "href": "#apply"}, None), ({"text": "Submit application", "href": "/apply/2"}, None), ({"text": "Submit application", "href": ""}, None),
    ({"text": "Apply now", "href": "#"}, None), ({"text": "Send", "href": "#"}, None), ({"text": "Submit application", "href": "#", "owns_fields": False}, None),
    ({"text": "Cancel application", "href": "#"}, None)])
def test_a_link_is_submit_only_without_a_target_and_inside_the_form(b, kind):
    b = {"tag": "a", "role": "", "form_key": 0, "owns_fields": True, **b}
    assert cb._site_nav_kind(b) == kind


def test_a_real_button_wins_over_a_link_with_the_same_words():
    link = {"i": "b1", "text": "Submit application", "tag": "a", "href": "#", "form_key": 0, "owns_fields": True, "disabled": False}
    real = {"i": "b2", "text": "Submit application", "tag": "button", "type": "submit", "form_key": 0, "owns_fields": True, "disabled": False}
    assert cb._nav_controls([link, real]) == ([], [real])


# ---------------------------------------------------------------- L8
REFUSE = "const old = send; f.setAttribute('onsubmit', ''); f.onsubmit = e => { old(e); $('err').textContent = %s; %s };"


def test_a_message_beside_a_request_stays_uncertain(run):
    r, _, _, _ = run(AREA("o1", pages.Q), {"o1": OUT}, OUTAGE, req=["o1"], script=REFUSE % ("'Bitte prüfen Sie Ihre Angaben.'", "fetch('/x/collect-form', {method: 'POST', body: new FormData(f)});"))
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r


@pytest.mark.parametrize("text", ["Bitte warten Sie einen Moment", "Ihre Daten werden geprüft..."])
def test_a_page_that_is_still_at_work_has_refused_nothing(run, text):
    r, _, _, _ = run(AREA("o1", pages.Q), {"o1": OUT}, OUTAGE, req=["o1"], script=REFUSE % (repr(text), ""))
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r


# ---------------------------------------------------------------- L13, L14
def place_list(entries, ms=500):
    return f"""const E = {entries!r}; lo.oninput = () => {{ f.lat.value = ''; setTimeout(() => {{ m1.innerHTML = E.map(x => '<li>' + x + '</li>').join(''); m1.hidden = !lo.value; }}, {ms}); }};
m1.onmousedown = e => {{ lo.value = e.target.textContent; f.lat.value = '18.5'; m1.hidden = true; }};"""


PLACE = """<div class=row><label for=lo>Location *</label><input id=lo name=loc autocomplete=off><input type=hidden name=lat><ul id=m1 class=results hidden></ul></div>"""


def test_a_late_list_without_his_place_is_asked(run):
    r, asked, kinds, _ = run(PLACE, {"loc": "Pune", "lat": "18.5"}, req=["loc", "lat"], script=place_list(["Pune, Somewhere Else, Narnia", "Pune, Fujian, China"]))
    assert sent_nothing(r, kinds) and any("Pune, Fujian, China" in o for _, o in asked), (r, asked)


def test_an_entry_that_only_stands_in_the_open_list_is_no_tag(browser):  # noqa: F811
    page = browser.new_page()
    try:
        page.set_content("""<label for=i>Tools</label><div><input id=i role=combobox><ul role=listbox><li role=option>Python</li></ul><p>Python and more</p></div>
          <div><input id=j role=combobox><span>Python x</span></div><div><div><input id=k role=combobox></div><div><span>Go</span><input></div></div>
          <div><input id=l role=combobox><button>Linux</button></div><div><input id=m role=combobox><button aria-label="Remove Linux">Linux</button></div>""")
        assert [bool(page.locator(s).evaluate(cb._CHIP_JS, t)) for s, t in (("#i", "Python"), ("#j", "Python"), ("#k", "Go"), ("#l", "Linux"), ("#m", "Linux"))] == [False, True, False, False, True]
    finally:
        page.close()


# ---------------------------------------------------------------- L17, L18
def test_a_question_that_moves_nothing_on_ends_without_a_press(run):
    r, _, kinds, _ = run(submit="", base=f"""<section class=st>{pages.BASE}<button type=button onclick="$('two').hidden = false; this.parentNode.hidden = true">Next</button></section>
<section class=st id=two hidden>{RADIO("rel", "Are you willing to relocate? *")}</section>""", want={**WANT, "rel": "Yes"}, req=["rel"])
    assert sent_nothing(r, kinds) and r["reason"], r


TABS = """<div role=tablist><button type=button role=tab aria-controls=p1 onclick="p1.hidden = false; p2.hidden = true">{a}</button><button type=button role=tab aria-controls=p2 onclick="p2.hidden = false; p1.hidden = true; window.opened2 = 1">{b}</button></div>
<div role=tabpanel id=p1>{one}</div><div role=tabpanel id=p2 hidden>{two}</div>"""


def test_two_ways_to_give_the_resume_are_no_steps(browser):  # noqa: F811
    page = browser.new_page()
    try:
        for one, opened in (("<label>CV *<input type=file></label>", ""), ("<label>City *<input name=c></label>", "Second")):
            page.set_content(f"<form><label>Name *<input data-ajs=e1 name=n value=x></label>{TABS.format(a='First', b='Second', one=one, two='<label>Paste it here *<textarea name=t></textarea></label>')}</form>")
            assert page.evaluate(blanks._OPEN_TAB_JS, []) == opened and bool(page.evaluate("() => window.opened2")) == bool(opened)
            page.evaluate("() => { window.opened2 = 0; }")
        page.locator("[name=c]").evaluate("e => { e.value = 'Pune'; }")
        assert page.evaluate(blanks._OPEN_TAB_JS, ["Second"]) == ""
    finally:
        page.close()


def test_what_the_form_does_not_need_never_holds_it_back(browser):  # noqa: F811
    page = browser.new_page()
    try:
        page.set_content("""<form><label>Name *<input data-ajs=e1 name=n value=x></label><label><input type=checkbox disabled> Send me news</label><label><input type=checkbox disabled checked required> Read *</label>
          <iframe srcdoc="<label>Nickname<input></label><label>City *<input value=Pune></label>"></iframe></form>
          <iframe srcdoc="<label>Your email *<input required></label>"></iframe><label><input type=checkbox disabled required> Other form *</label>""")
        page.wait_for_timeout(300)
        assert page.evaluate(blanks._UNLISTED_JS) == []
    finally:
        page.close()


# ---------------------------------------------------------------- L20
@pytest.mark.parametrize("shown, after", [
    (False, ""), (False, "<p>We never read this</p>"), (False, "<div role=combobox class=select>Select</div>"), (False, "<div class=select hidden>Select</div>"),
    (True, "<div class='nice-select'><span>Select</span></div>"), (True, "<div class='chosen-container'><a><span>Pick one</span></a></div>")])
def test_a_hidden_select_is_shown_only_behind_a_drawing_nobody_can_operate(browser, shown, after):  # noqa: F811
    page = browser.new_page()
    try:
        page.set_content(f"<form><div><select id=s style='display:none'><option value=''>Select</option><option>A</option></select>{after}</div></form>")
        page.evaluate(js.UNFOLD_JS.join(["() => ", "(document)"]))
        assert page.locator("#s").is_visible() is shown
    finally:
        page.close()


def test_a_menu_inside_its_trigger_is_not_its_value(browser):  # noqa: F811
    page = browser.new_page()
    try:
        page.set_content(f"<div id=b role=combobox><span>Select</span><ul role=listbox>{opts(LV)}</ul></div>")
        assert page.locator("#b").evaluate(cb._TRIGGER_TEXT_JS) == "Select"
    finally:
        page.close()


# ---------------------------------------------------------------- phone
@pytest.fixture
def phone(browser, monkeypatch):  # noqa: F811
    def go(*a, **k):
        seen = {}
        monkeypatch.setattr(ul, "keep", lambda engine, case, verdict, notes, **more_: seen.update(more_, verdict=verdict, notes=notes))
        monkeypatch.setattr(ul, "reply", more._phone_reply)
        try:
            ul.test_phone_autofill(browser, case(*a, **k))
        except AssertionError as e:
            seen["error"] = str(e)
        return seen
    return go


def test_phone_a_late_list_without_his_place_is_asked_and_the_box_is_empty(phone):
    seen = phone(PLACE, {"loc": "Pune", "lat": "18.5"}, req=["loc", "lat"], script=place_list(["Pune, Somewhere Else, Narnia", "Pune, Fujian, China"]))
    assert seen["held"]["loc"] == "" and any("Pune, Fujian, China" in o for _, o in seen["asked"]), seen


def test_phone_a_place_box_without_a_list_keeps_its_text(phone):
    seen = phone(TX("city", "City *"), {"city": "Pune"}, req=["city"])
    assert seen["verdict"] == "correct" and not seen["asked"], seen


def test_phone_a_list_that_never_arrives_is_named(phone):
    seen = phone("""<div class=row><label id=l1>Linux level *</label><button type=button id=b1 aria-haspopup=listbox aria-expanded=false aria-labelledby="l1 b1">Select...</button><ul id=m1 role=listbox hidden><li role=option>Loading...</li></ul></div>""",
                 {"lv": "Intermediate"}, LEVEL, req=["lv"], script="G.lv = () => ''; $('b1').onclick = () => { m1.hidden = !m1.hidden; $('b1').setAttribute('aria-expanded', String(!m1.hidden)); };")
    names = [q for q, _ in seen["asked"]] + [m["label"] for m in seen["manual"]]
    assert "lv" in seen["empty"] and any("Linux level" in n for n in names) and not any("Loading..." in o for _, o in seen["asked"]), seen


def test_phone_the_cursor_stays_where_the_owner_put_it_while_a_list_is_awaited(browser):  # noqa: F811
    """He taps the box while the script waits for its list, and types a moment later: nothing of his text may be lost."""
    page = browser.new_page()
    try:
        page.set_content("""<form><label for=n>Full name *</label><input id=n><label for=m>Email *</label><input id=m type=email>
          <label for=x>City *</label><input id=x role=combobox aria-expanded=false aria-controls=l><ul id=l role=listbox hidden></ul><button>Submit application</button></form>""")
        page.evaluate(copilot._build_autofill_js({}, []))
        page.wait_for_timeout(400)
        page.click("#x")
        page.wait_for_timeout(1500)
        page.keyboard.type("Nagpur")
        page.wait_for_timeout(300)
        assert page.input_value("#x") == "Nagpur"
    finally:
        page.close()
