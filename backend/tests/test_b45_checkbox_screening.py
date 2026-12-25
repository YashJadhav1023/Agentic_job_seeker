"""B45: a native screening checkbox carries value="on"; that must not read as a prefilled text answer."""
import form_qa
import pytest

from career_apply_decide import decide


def box(label, **kw):
    return dict({"kind": "checkbox", "label": label, "required": True, "value": "on", "checked": False}, **kw)


@pytest.mark.parametrize("answer, want", [("Yes", "check"), ("No", "uncheck")])
def test_known_profile_answer_ticks_or_clears(answer, want):
    d = box("I hold a valid passport")
    assert decide(d, {"has_valid_passport": answer}, {})[0] == want


def test_unknown_answer_stays_unresolved():
    d = box("I hold a valid passport")
    assert decide(d, {"has_valid_passport": ""}, {}) == ("unresolved", None, "screening answer unknown")


def test_optional_unknown_is_never_ticked():
    d = box("I hold a valid passport", required=False)
    assert decide(d, {"has_valid_passport": ""}, {})[0] == "skip"


@pytest.mark.parametrize("answer, want", [("Yes", "check"), ("No", "uncheck")])
def test_saved_answer_for_the_question_is_used(answer, want):
    d = box("I hold a valid passport")
    F = {"has_valid_passport": "", "qa": {form_qa.answer_key(d["label"]): answer}}
    assert decide(d, F, {})[0] == want
