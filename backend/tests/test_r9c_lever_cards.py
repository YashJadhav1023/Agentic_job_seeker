"""Lever custom-question cards (post-deploy check C3, job 483, 17 Dec 2026).

Lever puts a card question's text two boxes above its Yes/No radios, so the form reader found no question and the app
showed the owner the input name ("cards[<id>][field0]"). The reader now walks further up, but only while the box
holds this one question, so a radio group never borrows another field's label. Markup copied from the live posting.
"""
import career_apply_browser as cb
from test_r9_redirect import browser  # noqa: F401 - pytest fixture

LEVER_CARD = (
    '<li class="application-question custom-question"><div><div class="application-label full-width multiple-choice">'
    '<div class="text">{q}<span class="required">\u2731</span></div></div>'
    '<div class="application-field full-width required-field"><ul data-qa="multiple-choice">'
    '<li><label><input type="radio" name="cards[c1][{f}]" value="Yes" required="required" />'
    '<span class="application-answer-alternative">Yes</span></label></li>'
    '<li><label><input type="radio" name="cards[c1][{f}]" value="No" required="required" />'
    '<span class="application-answer-alternative">No</span></label></li></ul></div></div></li>')

LEVER_FORM = (
    '<!doctype html><html><body><form><ul><li class="application-question"><label>'
    '<div class="application-label">Full name</div><div class="application-field"><input type="text" name="name">'
    '</div></label></li></ul><div class="section page-centered application-form" data-qa="additional-cards">'
    '<h4 data-qa="card-name">Dallas - Hybrid</h4><input type="hidden" value="{}" name="cards[c1][baseTemplate]"><ul>'
    + LEVER_CARD.format(q="Are you comfortable working in a hybrid position?", f="field0")
    + LEVER_CARD.format(q="Are you able to commute to our Dallas, Texas location?", f="field1")
    + '</ul></div></form></body></html>')

# A radio group with no question text of its own, in a box that also holds another field: no label is borrowed.
SHARED_BOX = (
    '<!doctype html><html><body><form><div class="row"><div class="application-label">Phone</div>'
    '<input type="text" name="phone"><div><ul><li><label><input type="radio" name="pick" value="A">A</label></li>'
    '<li><label><input type="radio" name="pick" value="B">B</label></li></ul></div></div></form></body></html>')


def _radios(browser, html):
    page = browser.new_page()
    try:
        page.set_content(html)
        return {d["name"]: d for d in cb._collect(page) if d["kind"] == "radio"}
    finally:
        page.close()


def test_lever_card_questions_get_their_question_text(browser):
    radios = _radios(browser, LEVER_FORM)
    assert radios["cards[c1][field0]"]["label"].startswith("Are you comfortable working in a hybrid position?")
    assert radios["cards[c1][field1]"]["label"].startswith("Are you able to commute to our Dallas, Texas location?")
    assert all(d["required"] for d in radios.values())


def test_a_radio_group_never_borrows_another_fields_label(browser):
    assert "Phone" not in _radios(browser, SHARED_BOX)["pick"]["label"]
