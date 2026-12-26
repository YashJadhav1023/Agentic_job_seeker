import career_apply_browser as cb
from test_career_apply import F, _li_radio_html, browser, isolated_form_environment  # noqa: F401  (fixtures reused)
# ---------------------------------------------------------------- B49 (26 Dec 2026)
# Job 901 (Keka): "Current Salary *" groups the typed rupees as 12,00,000, so the exact-text check refused a correct fill.
_B49_GROUPING = ("<form><label for=cs>Current Salary *</label><input id=cs required "
                 "oninput=\"const d=this.value.replace(/\\D/g,''); this.value=d ? Number(d).toLocaleString('en-IN') : ''\"></form>")


def test_b49_salary_field_that_groups_digits_is_verified(browser, F):
    page = browser.new_page()
    try:
        page.set_content(_B49_GROUPING)
        d = next(x for x in cb._collect(page) if x["label"].startswith("Current Salary"))
        assert cb._apply_action(page, d, "fill", "1200000", F) is True
        assert page.locator("#cs").input_value() == "12,00,000"
    finally:
        page.close()


def test_b49_salary_field_that_changes_the_number_is_still_refused(browser, F):
    page = browser.new_page()
    try:
        page.set_content(_B49_GROUPING.replace("Number(d)", "Number(d.slice(0, 5))"))
        d = next(x for x in cb._collect(page) if x["label"].startswith("Current Salary"))
        assert cb._apply_action(page, d, "fill", "1200000", F) is False
    finally:
        page.close()


# Job 408 (ORMAE, LinkedIn): the saved answer's radio and its label were both under another layer, so the forced check
# and the label click hit that layer (Error, then TimeoutError) and the answered question failed as unfillable.
def test_b49_radio_under_an_overlay_is_chosen_and_verified(browser, F):
    page = browser.new_page()
    try:
        page.set_content('<form><div style="position:relative">' + _li_radio_html("", question="Do you use Python?*")
                         + '<div style="position:absolute;inset:0;background:transparent"></div></div></form>')
        d = next(x for x in cb._collect(page) if x["kind"] == "radio")
        assert cb._apply_action(page, d, "choose", 1, F) is True
        assert page.locator("#qb").is_checked() and not page.locator("#qa").is_checked()
    finally:
        page.close()
