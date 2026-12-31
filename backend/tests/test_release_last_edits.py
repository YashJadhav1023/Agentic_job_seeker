"""The last faults found before the release: another person's block, bare id labels, a start date he still works on, and what a
backup must not keep. Synthetic people only."""
import sqlite3
from datetime import date, timedelta

import pytest

import backup
import career_apply_decide as cad
import form_qa
import question_meaning as qm
from ats import kit

F = {"name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha.rao@example.com", "phone": "+919876543210", "qa": {}}


def _ask(title, section, label, company="Orion Systems"):
    return cad.decide({"kind": "text", "label": label, "section": section, "required": True, "options": []}, F,
                      {"title": title, "company": company, "location": "Pune, India"})


@pytest.mark.parametrize("title,company,section", [
    ("Emergency Nurse", "Orion", "Emergency contact"), ("Emergency Response Manager", "Orion", "Emergency contact 1"),
    ("Reference Data Engineer", "Orion", "Reference 1"), ("Family Support Lead", "Orion", "Family member"),
    ("DevOps Engineer", "Guardian Life", "Guardian"), ("Team Manager", "Orion", "Reporting manager")])
@pytest.mark.parametrize("label", ["Full name", "Phone number", "Email"])
def test_a_word_of_the_job_does_not_make_another_persons_block_his(title, company, section, label):
    act, value, _ = _ask(title, section, label, company)
    assert act != "fill" and value not in (F["name"], F["phone"], F["email"])


@pytest.mark.parametrize("title,section", [("DevOps Manager", "DevOps Manager"), ("Emergency Nurse", "Emergency Nurse"), ("DevOps Engineer", "Apply for DevOps Engineer")])
def test_the_page_heading_with_the_job_title_is_still_his(title, section):
    assert _ask(title, section, "Full name")[:2] == ("fill", "Asha Rao")


@pytest.mark.parametrize("label", ["Enter PAN as per Income tax records (mandatory)", "ID number", "Document number", "NIE", "SIN",
                                   "PAN as per Aadhaar", "Number as per Aadhaar", "Address and Aadhaar number as per Aadhaar"])
def test_a_bare_id_label_is_only_for_the_owner(label):
    assert qm.always_asked(qm.understand({"label": label, "kind": "text"})) and form_qa.owner_only(label)


@pytest.mark.parametrize("label", ["Date of birth as per Aadhaar", "Address as per Aadhaar card", "DOB as per PAN", "Permanent address as on your passport", "Employee ID", "User ID"])
def test_what_is_only_written_as_on_a_document_is_not_an_id(label):
    assert not qm.always_asked(qm.understand({"label": label, "kind": "text"})) and not form_qa.owner_only(label)


def test_a_start_date_on_which_he_still_works_is_not_used():
    last = date.today() + timedelta(days=20)
    who = {"serving_notice": "Yes", "last_working_day": last.isoformat(), "qa": {}}
    want = (last + timedelta(days=1)).isoformat()
    for stored in (last - timedelta(days=5), last):
        assert "-".join(kit.start_date_parts({**who, "earliest_start_date": stored.isoformat()}, True)) == want
    later = (last + timedelta(days=9)).isoformat()
    assert "-".join(kit.start_date_parts({**who, "earliest_start_date": later}, True)) == later
    assert kit.start_date_parts({**who, "earliest_start_date": last.isoformat()}, False) is None


def test_a_backup_holds_no_value_he_typed_for_one_form(tmp_path):
    path = tmp_path / "copy.db"
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE form_once(id INTEGER PRIMARY KEY, value TEXT); CREATE TABLE attention(id INTEGER PRIMARY KEY, value TEXT, title TEXT);"
                    "CREATE TABLE form_qa(question TEXT, answer TEXT);")
    c.execute("INSERT INTO form_once(value) VALUES('ZZZPX1234Z')")
    c.execute("INSERT INTO attention(value,title) VALUES('ZZZPX1234Z','PAN')")
    c.execute("INSERT INTO form_qa VALUES('Notice period?','45 days')")
    c.commit()
    backup._drop_typed_values(c)
    assert c.execute("SELECT count(*) FROM form_once").fetchone()[0] == 0
    assert c.execute("SELECT value,title FROM attention").fetchall() == [(None, "PAN")]
    assert c.execute("SELECT answer FROM form_qa").fetchall() == [("45 days",)]
    c.close()
    assert b"ZZZPX1234Z" not in path.read_bytes()
    empty = sqlite3.connect(tmp_path / "older.db")  # a database from before these tables existed
    backup._drop_typed_values(empty)
    empty.close()
