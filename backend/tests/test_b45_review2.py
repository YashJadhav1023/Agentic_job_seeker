"""B45 review 2, findings 5 and 6 (findings 1-4 went away with the after-Submit 'not sent' guess, review 3:
see test_submit_rejected.py). Synthetic pages only (loopback)."""
import career_apply_browser as cb
import review_inbox
import selected_apply
from test_career_apply import browser, fixture_url, site  # noqa: F401
from test_review_inbox import _add_job, _add_task, client, tmp_profile  # noqa: F401

# Finding 5: a not-sent stop leaves nothing to answer: no 7-day hold and no "Answer needed" push.
NOT_SENT = ("resume_upload_failed",)  # resume_upload_pending is gone (final B45 shape: the wait never stops)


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
