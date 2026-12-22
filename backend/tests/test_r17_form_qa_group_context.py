"""R17: a checkbox option (e.g. '$36,000 to $45,000 per year') is saved with the group's
question as context, so the app can show 'Which salary range...: $36,000 to $45,000'
instead of the bare option text. The saved key and answer matching are unchanged."""
import core
import form_qa
import pytest


@pytest.fixture(autouse=True)
def no_notifications(monkeypatch):
    import notify
    monkeypatch.setattr(core, "load_profile", lambda: {})
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


def test_group_prompt_is_stored_as_context_and_key_is_unchanged():
    form_qa.record_unanswered("$36,000 to $45,000 per year", [], "Particle41",
                              group="Which monthly salary range are you comfortable with?*")
    row = [r for r in form_qa.all_questions() if r["question"] == "$36,000 to $45,000 per year"][0]
    assert row["context"] == "Which monthly salary range are you comfortable with?*"
    # Matching still uses the option text, so answers already saved keep working.
    form_qa.remember("$36,000 to $45,000 per year", "Yes", "Particle41")
    assert form_qa.answers("Particle41")[form_qa.key("$36,000 to $45,000 per year")] == "Yes"


def test_plain_question_has_empty_context():
    form_qa.record_unanswered("Notice period?", [], "Acme")
    row = [r for r in form_qa.all_questions() if r["question"] == "Notice period?"][0]
    assert row["context"] == ""


def test_context_is_filled_in_later_if_first_seen_without_it():
    form_qa.record_unanswered("Debian", [], "Canonical")
    form_qa.record_unanswered("Debian", [], "Canonical", group="Which Linux distributions have you used?")
    row = [r for r in form_qa.all_questions() if r["question"] == "Debian"][0]
    assert row["context"] == "Which Linux distributions have you used?"
    assert row["seen"] == 2


def test_same_option_under_two_different_prompts_shows_no_wrong_prompt():
    form_qa.record_unanswered("Yes", [], "Acme", group="Are you over 18?")
    form_qa.record_unanswered("Yes", [], "Acme", group="Can you start next month?")
    row = [r for r in form_qa.all_questions() if r["question"] == "Yes"][0]
    assert row["context"] == ""
    # Seeing the same prompt again keeps it.
    form_qa.record_unanswered("Python", [], "Acme", group="Which languages do you use?")
    form_qa.record_unanswered("Python", [], "Acme", group="Which languages do you use?")
    row = [r for r in form_qa.all_questions() if r["question"] == "Python"][0]
    assert row["context"] == "Which languages do you use?"


def test_existing_database_without_context_column_is_migrated():
    with core.db() as c:
        c.execute("DROP TABLE IF EXISTS form_qa")
        c.execute("""CREATE TABLE form_qa(id INTEGER PRIMARY KEY, qkey TEXT UNIQUE, question TEXT, options TEXT,
                     answer TEXT, company TEXT, seen INTEGER DEFAULT 1, asked_at TEXT, answered_at TEXT,
                     scope TEXT NOT NULL DEFAULT '')""")
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at) VALUES('k','Old question','[]','Acme','2026-01-01')")
    rows = form_qa.all_questions()
    assert rows[0]["question"] == "Old question" and rows[0]["context"] == ""
