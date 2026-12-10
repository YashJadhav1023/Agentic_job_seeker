"""Question memory is exercised only against the per-test SQLite database."""
import core
import form_qa
import pytest


@pytest.fixture(autouse=True)
def no_notifications(monkeypatch):
    import notify
    monkeypatch.setattr(core, "load_profile", lambda: {})
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


def test_candidate_fact_is_reused_but_company_answers_are_separate():
    form_qa.remember("Notice period (days)", "30", "Acme")
    form_qa.remember("Why do you want to join us?", "Acme's engineering work", "Acme")
    form_qa.remember("Why do you want to join us?", "Beta's products", "Beta")
    assert form_qa.answers() == {form_qa.key("Notice period (days)"): "30"}
    assert form_qa.answers("Acme")[form_qa.key("Why do you want to join us?")] == "Acme's engineering work"
    assert form_qa.answers("Beta")[form_qa.key("Why do you want to join us?")] == "Beta's products"
    assert form_qa.key("Why do you want to join us?") not in form_qa.answers("Gamma")


@pytest.mark.parametrize("question", [
    "Are you authorized to work in the US?", "Do you require sponsorship?", "I agree to the privacy policy",
    "Are you willing to relocate?", "Do you have a conflict of interest?", "Unusual screening question?",
])
def test_sensitive_and_unknown_answers_do_not_cross_employers(question):
    form_qa.remember(question, "Yes", "Acme")
    assert form_qa.answers("Acme")[form_qa.key(question)] == "Yes"
    assert form_qa.key(question) not in form_qa.answers("Beta")
    assert form_qa.key(question) not in form_qa.answers()


def test_unknown_company_does_not_create_a_global_sensitive_answer():
    form_qa.remember("Why this company?", "An answer", "")
    assert form_qa.answers() == form_qa.answers("Acme") == {}


def test_passport_possession_is_reusable_but_country_eligibility_is_not():
    form_qa.remember("Do you have a valid passport? *", "Yes", "Acme")
    form_qa.remember("Does your passport authorize work in the US?", "No", "Acme")
    assert form_qa.answers("Beta") == {"do you have a valid passport": "Yes"}


def test_unanswered_questions_and_answers_keep_company_context():
    form_qa.record_unanswered("Would you work nights?", ["Yes", "No"], "Acme")
    form_qa.record_unanswered("Would you work nights?", ["Yes", "No"], "Beta")
    rows = form_qa.pending()
    assert {r["company"] for r in rows} == {"Acme", "Beta"}
    acme = next(r for r in rows if r["company"] == "Acme")
    assert form_qa.save_answer(acme["id"], "No")
    assert form_qa.answers("Acme")[form_qa.key(acme["question"])] == "No"
    assert form_qa.answers("Beta") == {}


def test_legacy_table_migration_preserves_answer_ids_and_adds_context():
    with core.db() as db:
        db.execute("CREATE TABLE form_qa(id INTEGER PRIMARY KEY,qkey TEXT UNIQUE,question TEXT,options TEXT,answer TEXT,"
                   "company TEXT,seen INTEGER DEFAULT 1,asked_at TEXT,answered_at TEXT)")
        for qid, question, answer in [(21, "Why this company?", "Their product"), (22, "Notice period (days)", "45")]:
            db.execute("INSERT INTO form_qa(id,qkey,question,options,answer,company) VALUES(?,?,?,'[]',?,'Acme')",
                       (qid, form_qa.key(question), question, answer))
    assert form_qa.answers("Acme")["why this company"] == "Their product"
    assert form_qa.answers("Beta") == {"notice period days": "45"}
    assert {r["id"] for r in form_qa.all_questions()} == {21, 22}
    form_qa.remember("Why this company?", "A different reason", "Beta")
    assert len(form_qa.all_questions()) == 3
