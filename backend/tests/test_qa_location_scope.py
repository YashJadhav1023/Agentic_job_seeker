"""Visa / work-permit / relocation / office answers are scoped by `company@country` (multi-country employers)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import core  # noqa: E402
import form_qa  # noqa: E402
import review_inbox  # noqa: E402
import selected_apply  # noqa: E402

VISA = "Do you require visa sponsorship or a work permit to work in the country where this role is located?"
OFFICE = "This role is hybrid, 3 days in office. Are you comfortable with that?"


@pytest.mark.parametrize("loc,expected", [
    ("San Jose, Costa Rica", "costa rica"),
    ("Pune, India", "india"),
    ("Bangalore, India", "india"),
    ("Bangalore", "india"),
    ("San Jose, CA, USA", "united states"),
    ("London, UK", "united kingdom"),
    ("U.K.", "united kingdom"),
    ("Türkiye", "turkey"),
    ("New Jersey", "new jersey"),
    ("Remote - New Jersey", "remote new jersey"),
    ("London, ON", "london on"),
    ("Delhi, NY", "delhi ny"),
    ("Pune, India / San Jose, Costa Rica", "costa rica/india"),
    ("Remote", "remote"),
    ("Dublin", "dublin"),
    ("", ""),
])
def test_location_country_key(loc, expected):
    assert form_qa.location_country_key(loc) == expected


@pytest.mark.parametrize("q,expected", [
    ("What is the country where this role is located?", True),
    ("Do you need a visa, work permit or sponsor?", True),
    (OFFICE, True),
    ("Are you willing to relocate?", True),
    ("Are you comfortable working from the office 3 days a week?", True),
    ("Are you eligible to work in U.K.?", False),
    ("Are you authorized to work in India?", False),
    ("Do you need visa sponsorship to work in the US?", False),
    ("How many years of Kubernetes experience do you have?", False),
    ("What is your notice period?", False),
])
def test_is_location_dependent(q, expected):
    assert form_qa.is_location_dependent(q) is expected


def test_scope_for_company_and_country():
    assert form_qa.scope_for(VISA, "Veeam Software", "San Jose, Costa Rica") == "veeam software@costa rica"
    assert form_qa.scope_for(VISA, "Veeam Software", "Pune, India") == "veeam software@india"
    assert form_qa.scope_for(VISA, "Veeam Software") == "veeam software@__unknown_location__"
    assert form_qa.scope_for(VISA, "", "Pune, India") == "__unknown_company__"
    assert form_qa.scope_for("Are you authorized to work in India?", "Veeam Software", "Pune, India") == "veeam software"
    assert form_qa.scope_for("Skill experience years: python", "Veeam Software", "Pune, India") == ""
    assert form_qa.scope_for("postal code", "Veeam Software", "Pune, India") == ""
    assert form_qa.scope_for("Country of residence*", "Veeam Software", "Pune, India") == ""


def _legacy_row(question, answer, company="Veeam Software"):
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,options,answer,company,asked_at,scope) VALUES(?,?,?,?,?,?,?)",
                  (form_qa.key(question) + "\x1f" + form_qa.key(company), question, "[]", answer, company,
                   core.now_iso(), form_qa.key(company)))


def test_answers_isolate_countries_and_ignore_legacy_bare_rows():
    form_qa.remember(VISA, "No", "Veeam Software", "Pune, India")
    form_qa.remember(VISA, "Yes", "Veeam Software", "San Jose, Costa Rica")
    _legacy_row("Do you need a work permit?", "No")
    _legacy_row("Do you hold the right to work here?", "Yes")
    key = form_qa.answer_key(VISA)
    india = form_qa.answers("Veeam Software", location="Pune, India")
    crc = form_qa.answers("Veeam Software", location="San Jose, Costa Rica")
    usa = form_qa.answers("Veeam Software", location="San Jose, CA, USA")
    assert india[key] == "No" and crc[key] == "Yes" and key not in usa
    assert key not in form_qa.answers("Veeam Software")
    for got in (india, crc, usa):
        assert form_qa.answer_key("Do you need a work permit?") not in got
        assert form_qa.answer_key("Do you hold the right to work here?") not in got


def test_record_unanswered_stores_location_and_separates_rows(monkeypatch):
    import notify
    pushed = []
    monkeypatch.setattr(notify, "push", lambda profile, title, body, **k: pushed.append(body))
    form_qa.record_unanswered(VISA, ["Yes", "No"], "Veeam Software", location="San Jose, Costa Rica")
    form_qa.record_unanswered(VISA, ["Yes", "No"], "Veeam Software", location="Pune, India")
    rows = sorted(form_qa.pending(), key=lambda r: r["id"])
    assert [r["scope"] for r in rows] == ["veeam software@costa rica", "veeam software@india"]
    assert [r["location"] for r in rows] == ["San Jose, Costa Rica", "Pune, India"]
    assert "Location: San Jose, Costa Rica" in pushed[0] and "Location: Pune, India" in pushed[1]


def test_location_filled_on_existing_row():
    with form_qa._db() as c:
        k, scope = form_qa._storage_key(VISA, "Veeam Software", "Pune, India")
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                  (k, VISA, "[]", "Veeam Software", core.now_iso(), scope))
    form_qa.record_unanswered(VISA, [], "Veeam Software", location="Pune, India")
    assert form_qa.pending()[0]["location"] == "Pune, India"


def _job(idx, company, location):
    now = "2026-12-16T10:00:00+05:30"
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source, ext_id, url, title, company, location, status, found_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            ("linkedin", str(idx), f"https://www.linkedin.com/jobs/view/{idx}/", "SRE", company, location,
             "scored", now, now)).lastrowid
        db.execute(
            "INSERT INTO application_tasks(batch_id, job_id, run_id, method, target_url, dry_run, state, "
            "previous_status, created_at, updated_at, result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"b{idx}", jid, "r", "career", f"https://example.com/{idx}", 0, "requires_input", "scored", now, now,
             json.dumps({"status": "unresolved", "reason_code": "ats_unanswered", "reason": "x"})))
    return jid


def test_review_inbox_matches_company_and_country():
    pune = _job(1, "Veeam Software", "Pune, India")
    crc = _job(2, "Veeam Software", "San Jose, Costa Rica")
    form_qa.record_unanswered(VISA, ["Yes", "No"], "Veeam Software", location="San Jose, Costa Rica")
    by_job = {i["job_id"]: i for i in review_inbox.items()}
    assert by_job[pune]["location"] == "Pune, India" and by_job[pune]["questions"] == []
    qs = by_job[crc]["questions"]
    assert len(qs) == 1 and qs[0]["scope"] == "veeam software@costa rica"
    assert qs[0]["location"] == "San Jose, Costa Rica"
    form_qa.record_unanswered(VISA, ["Yes", "No"], "Veeam Software", location="Pune, India")
    by_job = {i["job_id"]: i for i in review_inbox.items()}
    assert [q["scope"] for q in by_job[pune]["questions"]] == ["veeam software@india"]
    assert [q["scope"] for q in by_job[crc]["questions"]] == ["veeam software@costa rica"]


def test_review_inbox_hides_legacy_answered_bare_visa_row():
    crc = _job(3, "Veeam Software", "San Jose, Costa Rica")
    _legacy_row("Do you need visa sponsorship?", "No")
    with core.db() as db:
        db.execute("UPDATE application_tasks SET result=? WHERE job_id=?", (json.dumps(
            {"status": "unresolved", "reason_code": "ats_unanswered",
             "reason": "required fields not answerable: Do you need visa sponsorship?"}), crc))
    assert review_inbox.items()[0]["questions"] == []


def test_release_qa_holds_by_company_country():
    pune = _job(4, "Veeam Software", "Pune, India")
    crc = _job(5, "Veeam Software", "San Jose, Costa Rica")
    for jid, name in ((pune, "a"), (crc, "b")):
        core.kv_set(f"apply_hold:{name}", {"reason_code": "ats_unanswered", "company": "Veeam Software", "job_id": jid})
    core.kv_set("apply_hold:orphan", {"reason_code": "ats_unanswered", "company": "Veeam Software", "job_id": None})
    core.kv_set("apply_hold:missing", {"reason_code": "ats_unanswered", "company": "Veeam Software", "job_id": 99999})
    assert selected_apply.release_qa_holds(scope="veeam software@costa rica") == 1
    assert core.kv_get("apply_hold:a") and core.kv_get("apply_hold:b") is None
    assert core.kv_get("apply_hold:orphan") and core.kv_get("apply_hold:missing")
    assert selected_apply.release_qa_holds(company="Veeam Software", scope="veeam software@__unknown_location__") == 0
    assert core.kv_get("apply_hold:a")


def test_location_scoped_relocation_not_promoted_globally(monkeypatch):
    promoted = []
    monkeypatch.setattr(form_qa, "_replace_promoted", lambda *a, **k: promoted.append(a))
    form_qa.remember("Are you willing to relocate?", "No", "Veeam Software", location="San Jose, Costa Rica")
    assert promoted == []
    row = [r for r in form_qa.all_questions() if "relocate" in r["question"].lower()][0]
    assert form_qa.save_answer(row["id"], "Yes") is True
    assert promoted == []


def test_legacy_unanswered_bare_visa_row_hidden_and_empty_location_not_copied():
    _job(6, "Veeam Software", "San Jose, Costa Rica")
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope,location) VALUES(?,?,?,?,?,?,?)",
                  ("visa\x1fveeam software", VISA, "[]", "Veeam Software", core.now_iso(), "veeam software", ""))
    assert review_inbox.items()[0]["questions"] == []
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope,location) VALUES(?,?,?,?,?,?,?)",
                  ("visa\x1fbeta@__unknown_location__", VISA, "[]", "Beta", core.now_iso(), "beta@__unknown_location__", ""))
    _job(7, "Beta", "Pune, India")
    beta = [i for i in review_inbox.items() if i["company"] == "Beta"][0]
    assert all(q["location"] == "" for q in beta["questions"])


def test_missing_country_must_be_confirmed_and_only_reused_in_that_country():
    _legacy_row(VISA, None)
    item = form_qa.pending()[0]
    assert item["requires_country"]
    for country in ("", "Anywhere", "India / United Kingdom"):
        with pytest.raises(ValueError, match="country of employment"):
            form_qa.save_answer(item["id"], "No", country=country)
    assert form_qa.save_answer(item["id"], "No", country="India")
    key = form_qa.answer_key(VISA)
    assert form_qa.answers("Veeam Software", location="Pune, India")[key] == "No"
    assert key not in form_qa.answers("Veeam Software", location="London, UK")
    assert key not in form_qa.answers("Other Company", location="India")
    with pytest.raises(ValueError, match="changed"):
        form_qa.save_answer(item["id"], "Yes", country="United Kingdom")


def test_country_correction_cannot_overwrite_existing_answer():
    _legacy_row(VISA, None)
    item = form_qa.pending()[0]
    form_qa.remember(VISA, "Yes", "Veeam Software", "Pune, India")
    with pytest.raises(ValueError, match="already exists"):
        form_qa.save_answer(item["id"], "No", country="India")
    assert form_qa.answers("Veeam Software", location="India")[form_qa.answer_key(VISA)] == "Yes"


def test_qa_fingerprint_tracks_company_country_answers():
    fp_before = selected_apply._qa_fingerprint("Veeam Software", location="San Jose, Costa Rica")
    form_qa.remember(VISA, "Yes", "Veeam Software", location="San Jose, Costa Rica")
    fp_crc = selected_apply._qa_fingerprint("Veeam Software", location="San Jose, Costa Rica")
    fp_india = selected_apply._qa_fingerprint("Veeam Software", location="Pune, India")
    assert fp_crc != fp_before
    assert fp_india == fp_before
