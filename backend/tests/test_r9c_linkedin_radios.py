"""LinkedIn Easy Apply "Additional Questions" in its 2026 markup (post-deploy check C1b, jobs 408 and 413, 17 Dec).

The question text is a <p> before the radio group, each radio's aria-label repeats the question, its <label> is empty
and the option text ("Yes", "No") sits in a sibling <p>. The form reader saw options "on"/"on" and no question, so it
thought the group optional, skipped it and Next never advanced. Markup trimmed from the live step (classes shortened).
"""
import career_apply_browser as cb
from test_r9_redirect import browser  # noqa: F401 - pytest fixture

Q1 = "Do you have hands-on experience developing backend applications using Python frameworks such as FastAPI, Django, or Flask?"
Q2 = "Do you have hands-on experience with Docker, Kubernetes/AWS ECS, Terraform, and AWS/Azure cloud infrastructure?"


def _option(rid, group, q, text):
    return (f'<div class="kqz"><div class="g4m"><div class="kjr"><input id="{rid}" class="kjo" aria-label="{q}" tabindex="0" '
            f'type="radio" name="{group}"><label class="kjq" for="{rid}"></label></div><div class="kfm"><p class="jr9">{text}</p>'
            '</div></div></div>')


def _radio_question(n, q):
    group = f"radio-group-_r_{n}_"
    return (f'<div class="kfm" componentkey="easyApplyFieldFocus_ea_validation_p2_0_{n}"><p class="jr9">{q}*</p>'
            f'<fieldset aria-describedby="error-message-_r_{n}_" role="radiogroup"><div class="kfm">'
            + _option(f"_r_{n}a_", group, q, "Yes") + _option(f"_r_{n}b_", group, q, "No")
            + '</div></fieldset><p class="jr9 err">This field is required</p></div>')


STEP = (
    '<!doctype html><html><body><div role="dialog"><p>Additional Questions</p><div class="kfm">'
    '<div class="kfm"><p class="jr9">How many years of hands-on experience do you have in Python development and DevOps '
    'practices?*</p><div componentkey="easyApplyFieldFocus_ea_validation_p2_0_1"><div><input required="" id="_r_8b_" '
    'aria-describedby="_r_8b_-info" aria-label="How many years of hands-on experience do you have in Python development '
    'and DevOps practices?" type="text" value=""></div><div id="_r_8b_-info"><p aria-live="polite"><span aria-hidden="true">'
    '0/20</span><span>0 of 20 characters</span></p></div></div></div>'
    + _radio_question(2, Q1) + _radio_question(3, Q2)
    + '</div><button type="button">Back</button><button type="button">Review</button></div></body></html>')


def _radios(browser):
    page = browser.new_page()
    try:
        page.set_content(STEP)
        return [d for d in cb._collect(page) if d["kind"] == "radio"]
    finally:
        page.close()


def test_linkedin_radio_groups_have_their_question_and_option_texts(browser):
    radios = _radios(browser)
    assert [d["label"].rstrip("*") for d in radios] == [Q1, Q2]
    assert all(d["required"] for d in radios)  # the question ends with "*"
    assert [[o["text"] for o in d["options"]] for d in radios] == [["Yes", "No"], ["Yes", "No"]]
