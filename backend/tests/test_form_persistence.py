"""Submission bookkeeping must survive interruptions without fabricating success."""
import sqlite3

import pytest

import career_apply as ca
import core


def job(url="https://jobs.example.test/role/1"):
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(url,title,company,status) VALUES(?, 'Engineer', 'Acme', 'scored')", (url,)).lastrowid
    return {"id": jid, "url": url, "company": "Acme", "title": "Engineer"}


@pytest.mark.parametrize("status", ["applied", "already_applied", "unconfirmed", "closed", "error"])
def test_dry_record_cannot_change_jobs_or_application_ledger(status):
    j = job()
    ca.record(j, {"status": status, "submission_confirmed": True, "reason": "fixture"}, True, platform="linkedin")
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (j["id"],)).fetchone()[0] == "scored"
        assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
        assert db.execute("SELECT dry FROM form_attempts").fetchone()[0] == 1


def test_success_without_confirmation_is_persisted_as_uncertain():
    j = job()
    result = {"status": "applied", "reason": "guess"}
    ca.record(j, result, False, platform="naukri")
    assert result["status"] == "unconfirmed"
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "form_unconfirmed"
        assert tuple(db.execute("SELECT platform,status,url FROM applications").fetchone()) == ("naukri", "unconfirmed", j["url"])


def test_already_applied_blocks_duplicate_without_counting_new_submission():
    j = job()
    ca.record(j, {"status": "already_applied", "historical_confirmation": True}, False, platform="linkedin")
    with core.db() as db:
        assert db.execute("SELECT status FROM applications WHERE url=?", (j["url"],)).fetchone()[0] == "already_applied"
        assert db.execute("SELECT COUNT(*) FROM applications WHERE status='applied'").fetchone()[0] == 0
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "applied"


def test_duplicate_record_preserves_original_submission_time(monkeypatch):
    j = job()
    monkeypatch.setattr(core, "now_iso", lambda: "2020-01-01T00:00:00")
    ca.record(j, {"status": "applied", "submission_confirmed": True}, False)
    monkeypatch.setattr(core, "now_iso", lambda: "2030-01-01T00:00:00")
    ca.record(j, {"status": "already_applied"}, False, platform="naukri")
    with core.db() as db:
        assert tuple(db.execute("SELECT status,at,platform FROM applications").fetchone()) == ("applied", "2020-01-01T00:00:00", "career")
        assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1


def test_record_rolls_back_attempt_and_job_if_ledger_write_fails():
    j = job()
    with core.db() as db:
        db.execute("CREATE TRIGGER fail_application BEFORE INSERT ON applications BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="fixture failure"):
        ca.record(j, {"status": "applied", "submission_confirmed": True}, False)
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM form_attempts").fetchone()[0] == 0
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "scored"


def test_exact_target_url_dedup_also_applies_to_explicit_selection(tmp_path, monkeypatch):
    import autopilot
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    first, second = job("https://jobs.example.test/role/1"), job("https://jobs.example.test/role/10")
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('career',?,'unconfirmed',?)", (first["url"], core.now_iso()))
    profile = {"applicant": {"resume_path": str(resume)}}
    monkeypatch.setattr(ca, "_cfg", lambda _: autopilot.cfg({}))
    selected, _ = ca.eligible(profile, ids=[first["id"], second["id"]], limit=10, dry=True)
    assert [j["id"] for j in selected] == [second["id"]]
