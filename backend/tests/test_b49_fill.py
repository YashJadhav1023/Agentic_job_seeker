import pytest
import career_apply as ca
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


# Job 901 (10decoders, 15:22): "Available To Join (in days) *" went to the owner although the profile has the notice period.
@pytest.mark.parametrize("label", ["Available To Join (in days) *", "Joining time in days*", "Joining Time (Days)",
                                   "In how many days can you join? *", "Days required to join",
                                   "Number of days needed to join", "Days needed to join *"])
def test_b49_available_to_join_in_days_is_the_profile_notice_period(label):
    import career_apply_fields as caf
    F = {"notice_days": 45}
    d = {"kind": "text", "label": label, "required": True, "options": []}
    assert caf.intent(d) == "notice", label
    assert ca.decide(d, F, {})[:2] == ("fill", "45")


@pytest.mark.parametrize("label", ["Are you available to join a call this week?", "Available to join our weekend hackathon?",
                                   "Days worked per week", "Which team would you like to join?", "Date of joining your last company",
                                   "Can you relocate within 15 days to join?",
                                   "How many days a week can you travel to join meetings?",
                                   "How many office days per week to join the team onsite?",
                                   "Days per week you can commute to join the office"])
def test_b49_other_join_questions_are_not_the_notice_period(label):
    import career_apply_fields as caf
    assert caf.intent({"kind": "text", "label": label, "required": True, "options": []}) != "notice", label
