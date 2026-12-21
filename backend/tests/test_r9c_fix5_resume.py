"""Round 9 part 3, fix round 5 (Codex PR #26 review P13, P14, P19, P20, P21).

P13/P14: LinkedIn's refused-upload fallback picks a saved card only by a name of the CURRENT resume and selects the
matched card itself. P19-P21: profile promotion layers are keyed by the stored (employer-scoped) question, a second
answer that confirms a promoted value has its own layer, and layers link to their predecessor explicitly.
All data is synthetic; LinkedIn pages are served with ctx.route and nothing leaves the machine.
"""
import hashlib
from pathlib import Path

import pytest

import career_apply as ca
import core
import form_qa
from test_r9_answers import edit, load, prof  # noqa: F401 - prof is a fixture
from test_r9_linkedin_resume_fallback import F, PROFILE, _run, browser, isolated  # noqa: F401 - fixtures

PDF = b"%PDF-1.4\n%synthetic\n"
DIGEST = hashlib.sha256(PDF).hexdigest()


def _facts_with_generic_path(tmp_path):
    pdf = tmp_path / "data" / "resume.pdf"
    pdf.write_bytes(PDF)
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Built Python and SQL services.")


def _history(tmp_path, *names):
    history = tmp_path / "data" / "resumes"
    history.mkdir(parents=True, exist_ok=True)
    for name in names:
        (history / name).write_bytes(b"%PDF-1.4\n%older version\n")


# ------------------------------------------------------------------ P13: only the current resume's names count
def test_p13_card_named_like_older_upload_is_not_picked(browser, tmp_path):
    _history(tmp_path, "20261215-103000_Applicant_Custom_CV.pdf")
    cards = [("Another_Resume.pdf", "doc-1", True), ("Applicant_Custom_CV.pdf", "doc-2", False)]
    res, m = _run(browser, _facts_with_generic_path(tmp_path), tmp_path, cards, job_id="513001")
    assert res["status"] == "unresolved", res
    assert res["reason_code"] == "resume_not_selected"
    assert m["uploadAttempts"] == 1 and m["nextPresses"] == 0 and m["submitted"] == 0
    assert core.kv_get("linkedin_resume_sha256") != DIGEST


def test_p13_stale_upload_meta_for_other_content_is_not_picked(browser, tmp_path):
    _history(tmp_path, "20261215-103000_Applicant_Custom_CV.pdf")
    core.kv_set("resume:meta", {"original_filename": "Applicant_Custom_CV.pdf", "sha256": "0" * 64})
    cards = [("Another_Resume.pdf", "doc-1", True), ("Applicant_Custom_CV.pdf", "doc-2", False)]
    res, m = _run(browser, _facts_with_generic_path(tmp_path), tmp_path, cards, job_id="513002")
    assert res["status"] == "unresolved", res
    assert m["submitted"] == 0
    assert core.kv_get("linkedin_resume_sha256") != DIGEST


def test_p13_current_upload_name_is_picked_without_remembering_unverified_digest(browser, tmp_path):
    history = tmp_path / "data" / "resumes"
    history.mkdir(parents=True, exist_ok=True)
    (history / "20261217-090000_Applicant_Custom_CV.pdf").write_bytes(PDF)
    core.kv_set("resume:meta", {"original_filename": "Applicant_Custom_CV.pdf", "sha256": DIGEST})
    cards = [("Another_Resume.pdf", "doc-1", True), ("Applicant_Custom_CV.pdf", "doc-2", False)]
    res, m = _run(browser, _facts_with_generic_path(tmp_path), tmp_path, cards, job_id="513003")
    assert res["status"] == "applied", res
    assert res["resume_action"] == "selected_existing"
    assert m["selectedCardName"] == "Applicant_Custom_CV.pdf" and m["submitted"] == 1
    assert core.kv_get("linkedin_resume_sha256") != DIGEST
    card = core.kv_get("linkedin_resume_card") or {}
    assert card.get("sha256") != DIGEST and not card.get("pending")


def test_p13_pick_by_resume_path_name_alone_does_not_store_digest(browser, F, tmp_path):
    cards = [("Old_Unrelated_Resume.pdf", "doc-other", True), ("Test_Applicant_Resume.pdf", "doc-match", False)]
    res, m = _run(browser, F, tmp_path, cards, job_id="513004")
    assert res["status"] == "applied", res
    assert m["selectedCardName"] == "Test_Applicant_Resume.pdf"
    # The path name stays the same when the owner replaces the file, so it proves nothing about the content.
    assert core.kv_get("linkedin_resume_sha256") != DIGEST
    card = core.kv_get("linkedin_resume_card") or {}
    assert card.get("sha256") != DIGEST and not card.get("pending")


# ------------------------------------------------------------------ P14: the matched card itself is selected
def test_p14_numeric_document_value_is_not_read_as_position(browser, F, tmp_path):
    cards = [("Old_Unrelated_Resume.pdf", "2", True), ("Test_Applicant_Resume.pdf", "1", False)]
    res, m = _run(browser, F, tmp_path, cards, job_id="514001")
    assert res["status"] == "applied", res
    assert m["selectedCardName"] == "Test_Applicant_Resume.pdf"
    assert m["selectedCardId"] == "card_1"


# ------------------------------------------------------------------ P19: promotions keyed by the scoped question
AUTH_Q = "Are you legally authorized to work in Germany?"


def _row_id(question, company):
    return next(r["id"] for r in form_qa.all_questions()
                if r["question"] == question and r["company"] == company)


def _germany():
    return (load()["applicant"].get("work_authorization") or {}).get("Germany")


@pytest.mark.parametrize("first", ["Acme Corp", "Globex"])
def test_p19_deleting_one_employers_answer_keeps_the_others_promotion(prof, first):
    form_qa.remember(AUTH_Q, "Yes", "Acme Corp")
    form_qa.remember(AUTH_Q, "No", "Globex")
    assert form_qa.scope_for(AUTH_Q, "Acme Corp") != form_qa.scope_for(AUTH_Q, "Globex")  # two saved answers
    assert _germany() == "No"
    other = {"Acme Corp": ("Globex", "No"), "Globex": ("Acme Corp", "Yes")}[first]
    assert form_qa.delete_question(_row_id(AUTH_Q, first))
    assert _germany() == other[1]
    assert form_qa.delete_question(_row_id(AUTH_Q, other[0]))
    assert _germany() is None


def test_p19_record_saved_with_unscoped_key_still_reverts(prof):
    form_qa.remember(AUTH_Q, "Yes", "Acme Corp")
    fp = "applicant.work_authorization.Germany"
    core.kv_set(f"profile_promotion:{fp}", {"absent": True, "prev": None, "new": "Yes",
                                             "qkey": form_qa.answer_key(AUTH_Q)})
    assert form_qa.delete_question(_row_id(AUTH_Q, "Acme Corp"))
    assert _germany() is None
    assert core.kv_get(f"profile_promotion:{fp}") is None


# ------------------------------------------------------------------ P20: an equal answer keeps its own layer
def _notice():
    p = load()
    return p["compensation"]["notice_period_days"], p["screening"]["notice_period_days"]


def _qid(question):
    return next(r["id"] for r in form_qa.all_questions() if r["question"] == question)


def test_p20_second_answer_with_equal_value_keeps_value_after_first_is_deleted(prof):
    form_qa.remember("What is your notice period?", "45", "")
    form_qa.remember("Notice period (days)", "45", "")
    assert form_qa.delete_question(_qid("What is your notice period?"))
    assert _notice() == (45, 45)
    assert form_qa.delete_question(_qid("Notice period (days)"))
    assert _notice() == (30, 30)


def test_p20_equal_answer_deleted_first_leaves_first_promotion(prof):
    form_qa.remember("What is your notice period?", "45", "")
    form_qa.remember("Notice period (days)", "45", "")
    assert form_qa.delete_question(_qid("Notice period (days)"))
    assert _notice() == (45, 45)
    assert form_qa.delete_question(_qid("What is your notice period?"))
    assert _notice() == (30, 30)


def test_p20_equal_to_owner_value_records_nothing(prof):
    form_qa.remember("What is your notice period?", "30", "")
    assert core.kv_get("profile_promotion:compensation.notice_period_days") is None
    assert form_qa.delete_question(_qid("What is your notice period?"))
    assert _notice() == (30, 30)


# ------------------------------------------------------------------ P21: explicit predecessor links
def test_p21_owner_edit_is_not_erased_by_equal_value_on_buried_layer(prof):
    form_qa.remember("What is your notice period?", "45", "")

    def owner_edit(p):
        p["compensation"]["notice_period_days"] = 50
        p["screening"]["notice_period_days"] = 50
    edit(prof, owner_edit)
    form_qa.remember("Notice period (days)", "60", "")
    assert form_qa.save_answer(_qid("What is your notice period?"), "50")  # buried A now equals the owner's 50
    assert _notice() == (60, 60)
    assert form_qa.delete_question(_qid("What is your notice period?"))
    assert _notice() == (60, 60)
    assert form_qa.delete_question(_qid("Notice period (days)"))
    assert _notice() == (50, 50)


def test_p21_new_layers_store_their_predecessor(prof):
    form_qa.remember("What is your notice period?", "45", "")
    form_qa.remember("Notice period (days)", "60", "")
    layers = core.kv_get("profile_promotion:compensation.notice_period_days")
    assert len(layers) == 2
    assert layers[0]["after"] is None and layers[1]["after"] == layers[0]["id"]
