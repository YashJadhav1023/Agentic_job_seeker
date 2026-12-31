"""Posting identity, human answers and the external UKG sign-in boundary."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hub"))
import career_apply_browser as browser
import career_apply_decide as decide
import form_qa

BASE = "https://careers.example.com/global/en/job/1234567/Engineer"
UKG = ("https://example.rec.pro.ukg.net/acme/JobBoard/12345678-1234-1234-1234-123456789abc/"
       "OpportunityDetail?opportunityId=abababab-1234-1234-1234-123456789abc")


def entry(seq):
    return {"tag": "a", "text": "Apply now", "disabled": False, "href": "/global/en/hvhapply?jobSeqNo=" + seq}


@pytest.mark.parametrize("seq", ["", "9999999", "ABC12345670", "ABC1234567&jobSeqNo=", "1234567&jobseqno=7654321"])
def test_never_choose_one_mismatched_apply_link(seq):
    assert browser._match_posting_seq_links(BASE, [entry(seq)]) == []


def test_wrong_links_stop_before_fallback_or_click(monkeypatch):
    page = SimpleNamespace(url=BASE)
    result = {"submission_attempted": False}
    monkeypatch.setattr(browser, "_blocked", lambda *args: False)
    monkeypatch.setattr(browser, "_find_form", lambda p: (None, []))
    monkeypatch.setattr(browser, "_body_text", lambda p: "Engineer")
    monkeypatch.setattr(browser, "_buttons", lambda p: [entry("9999999"), entry("8888888")])
    monkeypatch.setattr(browser, "_apply_link", lambda *a: pytest.fail("unexpected fallback"))
    monkeypatch.setattr(browser, "_open_apply", lambda *a: pytest.fail("unexpected click"))
    _, scope, fields = browser._reach_form(None, page, {"url": BASE}, result, check_title=False, on_stage=lambda s: None)
    assert scope is None and not fields
    assert result["reason_code"] == "posting_mismatch"
    assert result["submission_attempted"] is False


def test_preserve_real_targets_even_with_duplicate_ctas():
    a = entry("ABC1234567EXT")
    b = entry("ABC1234567EXT")
    assert browser._match_posting_seq_links(BASE, [a, entry("DEF12345678"), b]) == [a, b]
    assert browser._match_posting_seq_links(BASE, [a, entry("1234567")]) == [entry("1234567")]
    generic = [{"tag": "button"}, {"href": "/apply"}]
    assert browser._match_posting_seq_links(BASE, generic) == generic
    assert browser._match_posting_seq_links("https://careers.example.com/jobs", [a]) == [a]


def test_direct_application_link_cannot_change_requisition():
    initial = "https://careers.example.com/apply?jobSeqNo=ACME1234567"
    changed = SimpleNamespace(url="https://careers.example.com/apply?jobSeqNo=ACME1234568")
    result = {"submission_attempted": False}
    assert browser._route_changed({"url": initial}, result, changed)
    assert result["reason_code"] == "posting_mismatch"
    assert browser._posting_seq_switched({"url": initial}, BASE.replace("1234567", "1234568"))
    assert not browser._posting_seq_switched({"url": initial}, BASE)


@pytest.mark.parametrize("iframe,attempted", [(True, False), (False, False), (False, True)])
def test_redirect_cannot_switch_verified_sequence(iframe, attempted):
    job = {"url": BASE}
    browser._pin_posting_seq(job, BASE, entry("ABC1234567EXT"))
    page = SimpleNamespace(url="https://careers.example.com/apply?jobSeqNo=ABC1234567EXT")
    result = {"submission_attempted": attempted}
    assert not browser._route_changed(job, result, page)
    changed = SimpleNamespace(url="https://careers.example.com/apply?jobSeqNo=XYZ1234567EXT")
    assert browser._route_changed(job, result, page if iframe else changed, changed if iframe else None)
    assert result["reason_code"] == "posting_mismatch"
    assert result["status"] == ("unconfirmed" if attempted else "no_form")
    assert result["submission_attempted"] == attempted


@pytest.mark.parametrize("challenge,denied,expected", [
    (False, False, "account_required"), (True, False, "human_verification"), (False, True, "access_denied"),
])
def test_ukg_login_halts_without_trust_or_account_automation(monkeypatch, challenge, denied, expected):
    job = {"url": UKG}
    result = {"submission_attempted": False, "ats": "ukg"}
    page = SimpleNamespace(url="https://signin-us.ukg.net/u/login?state=opaque")
    monkeypatch.setattr(browser, "_blockers", lambda p: {"challenge": challenge, "denied": denied})
    assert browser._route_changed(job, result, page)
    assert result["status"] in {"no_form", "error"}
    assert result["reason_code"] == expected
    assert "opaque" not in str(result)
    assert result["submission_attempted"] is False
    assert job == {"url": UKG}


@pytest.mark.parametrize("target", [
    "http://signin-us.ukg.net/u/login", "https://signin-us.ukg.net:8080/u/login",
    "https://signin-us.ukg.net.example.com/u/login", "https://signin-us.ukg.net/unrelated",
    "https://foo@signin-us.ukg.net/u/login",
])
def test_ukg_handoff_requires_both_posting_and_exact_destination(target):
    assert not browser._ukg_sign_in(UKG, target)
    assert not browser._ukg_sign_in(BASE, "https://signin-us.ukg.net/u/login")


@pytest.mark.parametrize("label,choices,answer", [
    ("Device Type*", ["Telephone", "Mobile"], "Telephone"),
    ("Device Type* | Contact details", ["Telephone", "Mobile"], "Mobile"),
    ("Phone Device Type *", ["Home", "Other", "Personal Mobile"], "Personal Mobile"),
])
def test_ask_for_phone_type_and_accept_only_explicit_choice(monkeypatch, label, choices, answer):
    field = {"kind": "select", "label": label, "required": True, "value": "",
             "options": [{"text": "Please Select", "value": "", "placeholder": True}] +
                        [{"text": v, "value": v} for v in choices]}
    facts = {"phone": "dummy", "qa": {}}
    monkeypatch.setattr(form_qa, "semantic_match", lambda *a, **k: pytest.fail("device type cannot be inferred"))
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: None)
    assert decide.decide(field, facts, {}, lambda *a: pytest.fail("no model guess"))[0] == "unresolved"
    assert decide.decide(dict(field, required=False), facts, {})[0] == "skip"
    # changed on purpose (contract 4.4): a value the page put there is not the owner's answer, so it is asked, and shown
    act, _, note = decide.decide(dict(field, value=choices[0]), facts, {})
    assert act == "unresolved" and choices[0] in note
    prompts = []

    def ask(prompt, options):
        prompts.append(options)
        return answer

    assert decide._ask_missing([field], facts, {}, ask, {"left": 1}) == 1
    assert prompts == [choices]
    assert decide.decide(field, facts, {})[:2] == ("select", choices.index(answer) + 1)


def test_phone_type_does_not_infer_personal_or_work_from_mobile(monkeypatch):
    d = {"kind": "radio", "required": True, "label": "Phone Type", "options": [
        {"text": "Personal Mobile"}, {"text": "Work Mobile"}]}
    facts = {"qa": {form_qa.answer_key("Phone Type"): "Mobile"}}
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: pytest.fail("invalid choice was saved"))
    assert decide.decide(d, facts, {})[0] == "unresolved"
    assert decide._ask_missing([d], facts, {}, lambda *a: "Mobile", {"left": 1}) == 0
