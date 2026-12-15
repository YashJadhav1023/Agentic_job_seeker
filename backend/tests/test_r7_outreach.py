"""R7: HR outreach must say why nothing was sent. Offline: every lookup, probe and transport is synthetic."""
import pytest

import autopilot
import contacts
import core
import server_outreach as outreach


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"fixture")
    profile = {
        "applicant": {"name": "Candidate", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "expected_ctc_inr": None, "notice_period_days": 0},
        "hr_outreach": {"gmail_user": "candidate@example.com", "min_confidence": "medium",
                        "max_emails_per_day": 10, "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
        "search": {"keywords": ["Engineer"]},
        "safety": {"confirmed_by_user": True, "dry_run_default": True},
        "autopilot": {"send_window": None, "send_days": None},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "read_secret", lambda name: "fixture")
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", None)
    return profile


def add_job(apply_type="external", source="linkedin", company="Acme", jd_emails="[]"):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,status,apply_type,jd_emails) VALUES(?,?,?,?,?,?,?)",
                          (source, f"https://jobs.example.com/{company}", "Engineer", company, "scored", apply_type,
                           jd_emails)).lastrowid


def job_reason(jid):
    with core.db() as db:
        return db.execute("SELECT reason FROM jobs WHERE id=?", (jid,)).fetchone()["reason"]


def test_unverified_lookup_reports_the_verification_reason(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": f"{x}@acme.example.com", "confidence": "low", "source": "role_inbox", "verify": "unknown"}
        for x in ("careers", "hr")])
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert out["no_contact"] == 1 and out["lookups"] == 1
    assert out["reasons"] == {"no_contact:below_confidence,verification_unknown": 1}
    assert out["jobs"] == [{"job_id": jid, "company": "Acme", "result": "no_contact",
                            "reason": "below_confidence,verification_unknown", "candidates": 2}]
    assert "verification_unknown" in job_reason(jid)
    assert "@" not in str(out["jobs"]) and "@" not in job_reason(jid)


def test_lookup_without_candidates_reports_no_candidates(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [])
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert out["reasons"] == {"no_contact:no_candidates": 1}


def test_rejections_name_confidence_and_personal_mailbox(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": "someone@gmail.com", "confidence": "high", "source": "site", "verify": "valid"},
        {"email": "lead@acme.example.com", "confidence": "low", "source": "role_inbox", "verify": "valid"}])
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert out["jobs"][0]["reason"] == "below_confidence,personal_mailbox"


def test_job_without_a_lookup_route_does_not_use_the_lookup_budget(p, monkeypatch):
    jid = add_job(apply_type="easy", source="company")
    called = []
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: called.append(1) or [])
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert called == [] and out["lookups"] == 0
    assert all("@" not in str(j) for j in out.get("jobs", []))


def test_portal_job_counted_no_contact_says_no_lookup_was_made(p, monkeypatch):
    jid = add_job(apply_type="portal", source="company")
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: pytest.fail("no lookup expected"))
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert out["lookups"] == 0 and out["no_contact"] == 1
    assert out["reasons"] == {"no_contact:no_lookup_for_route": 1}
    assert "no_lookup_for_route" in job_reason(jid)


def test_lookup_cap_and_duplicate_company_carry_reasons(p, monkeypatch):
    a, b = add_job(company="Acme"), add_job(company="Beta")
    ct = {"email": "careers@acme.example.com", "confidence": "medium", "source": "role_inbox", "verify": "valid"}
    monkeypatch.setattr(autopilot, "pick_contact", lambda *args: dict(ct))
    monkeypatch.setattr(autopilot, "domain_recently_emailed", lambda *args: True)
    c = {**autopilot.cfg(p), "max_lookups": 1}
    out = autopilot.email_phase(p, c, True)
    assert out["skipped_dupe"] == 1 and out["deferred"] == 1
    assert out["reasons"] == {"skipped:recently_emailed": 1, "deferred:lookup_cap": 1}
    assert {j["job_id"] for j in out["jobs"]} == {a, b}


def test_blocked_port_25_is_reported_by_the_probe(p, monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: ["mx.acme.example.com"])
    monkeypatch.setattr(contacts.socket, "gethostbyname", lambda h: "192.0.2.10")

    def refuse(*a, **k):
        raise OSError(101, "Network is unreachable")
    monkeypatch.setattr(contacts.smtplib, "SMTP", refuse)
    assert contacts.smtp_port_status() == "untested"
    assert contacts.smtp_probe("hr@acme.example.com", "candidate@example.com") == "unknown"
    assert contacts.smtp_port_status() == "blocked"


def test_send_hr_emails_eligibility_names_blocked_smtp(p, monkeypatch):
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,domain,confidence,status) VALUES(?,?,?,?)",
                   ("hr@acme.example.com", "acme.example.com", "high", "new"))
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", False)
    monkeypatch.setattr(contacts, "verify_email", lambda *a, **k: "unknown")
    out = outreach.send_hr_emails({"dry_run": True})
    assert out["eligibility"]["excluded"] == {"verification_unknown": 1}
    assert out["eligibility"]["smtp_port_25"] == "blocked"
    assert "port 25" in out["note"]


def test_autopilot_summary_names_smtp_status(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", False)
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [])
    out = autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    assert out["smtp_port_25"] == "blocked"
