"""A stop with nothing to answer in the app must send the owner to the page, with a plain reason."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "hub"))
import core
import review_inbox


@pytest.mark.parametrize("code", ["consent_required", "second_confirmation", "several_forms", "value_replaced"])
def test_a_stop_without_a_question_opens_the_page(code):
    result = {"status": "unresolved", "reason_code": code, "submission_attempted": False, "reason": "why"}
    shown = core.application_display("requires_input", result, url="https://example.test/job")
    assert (shown["state"], shown["action"], shown["url"]) == ("company_site", "open_site", "https://example.test/job")
    assert review_inbox._need_for("requires_input", result) == "company_site"
    assert review_inbox._PLAIN_REASONS[code]
