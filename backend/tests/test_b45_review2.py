"""B45 review 2, findings 1-6: a Submit is 'not sent' only when that is provable; otherwise it stays unconfirmed.

Provable means: the same form with an enabled Submit, no security-code step, every value filled before Submit still
there, and an error from the form itself tied to a field the bot left empty. Synthetic pages only (loopback)."""
import career_apply_browser as cb
import review_inbox
import selected_apply
from test_career_apply import (APPLY_FORM, F, browser, fixture_url, isolated_form_environment,  # noqa: F401
                               platform_run, site)
from test_review_inbox import _add_job, _add_task, client, tmp_profile  # noqa: F401

# An optional-looking field the bot leaves empty, and the place the employer writes its error.
REFERRAL = '<label for=rc>Badge number</label><input id=rc name=badge_number><div id=err class="helper-text error"></div>'
SAYS_REQUIRED = "document.getElementById('err').textContent='Badge number is required.'"


def _run(browser, F, tmp_path, site, name, on_submit, extra=REFERRAL):
    url = fixture_url(tmp_path, site, name, APPLY_FORM.format(on_submit=on_submit, extra=extra))
    return platform_run(browser, F, tmp_path, url, "career")


def _uncertain(r):
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True, r
    assert r.get("reason_code") != "submit_rejected", r


def test_provable_refusal_is_still_not_sent(browser, site, F, tmp_path):
    r = _run(browser, F, tmp_path, site, "ok.html", SAYS_REQUIRED)
    assert r["status"] == "unresolved" and r["reason_code"] == "submit_rejected", r
    assert r["submission_attempted"] is False and "Badge number is required" in r["reason"], r


# Finding 1: the employer took it, reset the form and showed a thank-you the bot does not know.
def test_f1_form_reset_after_submit_stays_unconfirmed(browser, site, F, tmp_path):
    reset = ("document.getElementById('f').reset(); document.getElementById('out').textContent=\"We'll be in touch.\";"
             + SAYS_REQUIRED)
    _uncertain(_run(browser, F, tmp_path, site, "reset.html", reset))


# Finding 2: benign "... is required." wording, and an error inside another frame, prove nothing.
def test_f2_benign_required_wording_stays_unconfirmed(browser, site, F, tmp_path):
    benign = "document.getElementById('out').textContent='No further action is required.'"
    _uncertain(_run(browser, F, tmp_path, site, "benign.html", benign))


def test_f2_error_in_another_frame_stays_unconfirmed(browser, site, F, tmp_path):
    frame = REFERRAL.replace('<div id=err class="helper-text error"></div>', '') + "<iframe id=chat srcdoc='<p id=m></p>'></iframe>"
    other = "document.getElementById('chat').contentDocument.getElementById('m').textContent='Badge number is required.'"
    _uncertain(_run(browser, F, tmp_path, site, "frame.html", other, extra=frame))


def test_f2_error_on_a_field_the_bot_filled_stays_unconfirmed(browser, site, F, tmp_path):
    filled = ("document.getElementById('ln').setAttribute('aria-invalid','true');"
              "document.getElementById('err').textContent='Last name is invalid.'")
    _uncertain(_run(browser, F, tmp_path, site, "filled.html", filled))


# OpenQodex on dec13e7: a novalidate form takes Submit although a filled field fails native validity. No confirmation
# shown: that is uncertain, never 'not sent'. (An invalid field seen BEFORE the click already stops the bot without
# pressing Submit, so the field turns invalid as the form takes the click.)
NOVALIDATE = REFERRAL + "<script>document.getElementById('f').noValidate = true;</script>"
TAKES_WITH_INVALID_EMAIL = "document.getElementById('em').pattern = 'zzz';"


def test_novalidate_form_with_native_validity_error_on_a_filled_field_stays_unconfirmed(browser, site, F, tmp_path):
    _uncertain(_run(browser, F, tmp_path, site, "novalidate.html", TAKES_WITH_INVALID_EMAIL, extra=NOVALIDATE))


# Finding 3: Submit disabled after the click (a site that took it and blocks a double click).
def test_f3_disabled_submit_after_click_stays_unconfirmed(browser, site, F, tmp_path):
    disabled = "document.querySelector('button[type=submit]').disabled=true;" + SAYS_REQUIRED
    _uncertain(_run(browser, F, tmp_path, site, "disabled.html", disabled))


# Finding 4: after a security-code step the bot pressed Submit twice; nothing about it is provable.
def test_f4_no_refusal_after_a_security_code_step(browser, site, tmp_path):
    url = fixture_url(tmp_path, site, "code.html", APPLY_FORM.format(on_submit="", extra=REFERRAL))
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(url)
        scope = page.main_frame
        descs = cb._collect(scope)
        before = cb._form_state(scope)
        page.evaluate(SAYS_REQUIRED)  # the error the code step left on the page
        res = {"security_code": "entered"}
        assert cb._submit_refused(scope, descs, "career", "greenhouse", before, res) == []
        assert cb._submit_refused(scope, descs, "career", "greenhouse", before, {}) != []  # the same page without it
    finally:
        ctx.close()


# Finding 5: a not-sent stop leaves nothing to answer: no 7-day hold and no "Answer needed" push.
NOT_SENT = ("submit_rejected", "resume_upload_failed", "resume_upload_pending", "required_unfilled")


def test_f5_not_sent_codes_set_no_answer_hold(tmp_profile):
    for n, code in enumerate(NOT_SENT):
        url = f"https://example.com/apply/{900 + n}"
        res = {"status": "unresolved", "reason_code": code, "submission_attempted": False, "reason": "Not sent."}
        selected_apply.remember_route("career", url, False, res, profile={}, company="Acme")
        with __import__("core").db() as db:
            assert selected_apply.hold_reason(db, "career", url, False, profile={}) == "", code


def test_f5_not_sent_codes_send_no_answer_needed_push():
    for code in NOT_SENT:
        res = {"status": "unresolved", "reason_code": code, "submission_attempted": False}
        assert selected_apply.needs_owner_answer(res) is False, code
    assert selected_apply.needs_owner_answer({"status": "unresolved", "reason_code": "ats_unanswered"}) is True
    assert selected_apply.needs_owner_answer({"status": "unresolved", "submission_attempted": False}) is True


def test_f5_not_sent_codes_are_errors_not_questions_in_review(tmp_profile):
    for n, code in enumerate(NOT_SENT):
        jid = _add_job(80 + n)
        _add_task(jid, state="requires_input", result={"status": "unresolved", "reason_code": code,
                                                       "submission_attempted": False, "reason": "Not sent."})
        item = next(i for i in review_inbox.items() if i["job_id"] == jid)
        assert item["need"] == "error", (code, item)
        assert "nothing was sent" in item["reason"].lower(), (code, item)


# Finding 6: a label tag left from an earlier control must not receive the click meant for this one.
STALE = """<!doctype html><body>
<label data-ajs-label=1 style="display:block;width:200px;height:20px"><input type=checkbox id=old style="display:none"> Old</label>
<label for=new style="display:block;width:200px;height:20px">New</label><input type=checkbox id=new style="display:none">
</body>"""


def test_f6_stale_label_tag_is_cleared_before_tagging(browser, site, tmp_path):
    url = fixture_url(tmp_path, site, "stale.html", STALE)
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(url)
        scope = page.main_frame
        assert cb._set_native_checked(scope, scope.locator("#new"), True) is True
        assert page.evaluate("document.getElementById('old').checked") is False
    finally:
        ctx.close()
