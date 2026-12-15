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


# ---- Owner's choice (15 Dec 2026): port 25 is blocked on the server, so most mailbox checks end "unknown". An address
# the employer published itself (job description, company site, hiring post) on a company domain with a mail server
# may still be emailed. Guessed addresses (role inboxes, name patterns) still need a proven mailbox.
from datetime import datetime, timedelta  # noqa: E402

MX = ["mx.acme.example.com"]


def store(email, kind, result, note="", days_old=0, confidence="high"):
    with core.db() as db:
        db.execute("INSERT OR REPLACE INTO hr_contacts(email,company,domain,confidence,note,kind,found_at,status)"
                   " VALUES(?,?,?,?,?,?,?,?)", (email, "Acme", contacts.domain_of(email), confidence, note, kind,
                                                core.now_iso(), "new"))
    check(email, result, days_old)


def check(email, result, days_old=0):
    with core.db() as db:
        contacts._invalidate_legacy_verification_cache(db)
        db.execute("INSERT OR REPLACE INTO email_checks(email,result,checked_at) VALUES(?,?,?)",
                   (email, result, (datetime.now() - timedelta(days=days_old)).isoformat()))


@pytest.mark.parametrize("kind, note", [("hr_inbox", ""), ("site", ""), ("jd", ""), ("post", "public hiring post: x"),
                                        ("job", "job listing: linkedin - Engineer")])
@pytest.mark.parametrize("result", ["unknown", "catch_all"])
def test_published_company_address_may_be_emailed_when_the_check_cannot_decide(p, monkeypatch, kind, note, result):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store("careers@acme.example.com", kind, result, note)
    assert autopilot.fresh_valid_contact("careers@acme.example.com")


@pytest.mark.parametrize("kind, note", [("role_inbox", ""), ("hr_person", ""), ("job", "job contact: linkedin - x"),
                                        ("", "")])
def test_guessed_address_still_needs_a_proven_mailbox(p, monkeypatch, kind, note):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store("hr@acme.example.com", kind, "unknown", note)
    assert not autopilot.fresh_valid_contact("hr@acme.example.com")
    check("hr@acme.example.com", "valid")
    assert autopilot.fresh_valid_contact("hr@acme.example.com")  # a proven mailbox is enough, as before


@pytest.mark.parametrize("email, result, mx, days_old, suppressed", [
    ("careers@acme.example.com", "invalid", MX, 0, False),     # the mailbox does not exist
    ("careers@acme.example.com", "no_mx", MX, 0, False),
    ("careers@acme.example.com", "unknown", [], 0, False),     # no mail server for the domain
    ("careers@acme.example.com", "unknown", MX, 20, False),    # the check is older than the cache window
    ("careers@acme.example.com", "unknown", MX, 0, True),      # bounced or opted out
    ("acme.hiring@gmail.com", "unknown", MX, 0, False),        # a personal mailbox is not a company address
])
def test_published_address_is_not_emailed_without_a_working_company_mail_server(p, monkeypatch, email, result, mx,
                                                                                  days_old, suppressed):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: mx)
    store(email, "hr_inbox", result, days_old=days_old)
    if suppressed:
        contacts.suppress(email, "bounced")
    assert not autopilot.fresh_valid_contact(email)


def test_where_this_run_found_an_address_counts_only_until_the_hub_stores_it(p, monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    check("careers@acme.example.com", "unknown")
    assert autopilot.fresh_valid_contact("careers@acme.example.com", "site")
    assert not autopilot.fresh_valid_contact("careers@acme.example.com", "role_inbox")
    assert not autopilot.fresh_valid_contact("careers@acme.example.com")
    store("careers@acme.example.com", "role_inbox", "unknown")  # stored as a guess: the stored provenance wins
    assert not autopilot.fresh_valid_contact("careers@acme.example.com", "site")


def test_lookup_picks_a_published_company_address(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    check("careers@acme.example.com", "unknown")
    check("hr@acme.example.com", "unknown")
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": "careers@acme.example.com", "confidence": "high", "source": "site", "verify": "unknown"},
        {"email": "hr@acme.example.com", "confidence": "medium", "source": "role_inbox", "verify": "unknown"}])
    why = {}
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    assert autopilot.pick_contact(p, autopilot.cfg(p), job, False, why)["email"] == "careers@acme.example.com"
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": "hr@acme.example.com", "confidence": "medium", "source": "role_inbox", "verify": "unknown"}])
    assert autopilot.pick_contact(p, autopilot.cfg(p), job, False, why) == {}
    assert why["reason"] == "verification_unknown"


def test_bulk_send_includes_published_addresses_and_sends_through_the_same_gate(p, monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store("careers@acme.example.com", "hr_inbox", "unknown")
    store("hr@beta.example.com", "role_inbox", "unknown", confidence="medium")
    store("asha@gamma.example.com", "hr_person", "unknown", confidence="medium")
    results = {"careers@acme.example.com": "unknown", "hr@beta.example.com": "unknown", "asha@gamma.example.com": "unknown"}
    monkeypatch.setattr(contacts, "verify_email", lambda e, *a, **k: results[e])
    diagnostics = {}
    picked = core.eligible_contacts(p, 10, diagnostics)
    assert [r["email"] for r in picked] == ["careers@acme.example.com"]
    assert diagnostics["excluded"] == {"verification_unknown": 2}

    sent = []
    monkeypatch.setattr(core, "real_actions_allowed", lambda prof: (True, ""))
    monkeypatch.setattr(autopilot, "in_send_window", lambda *a: True)
    monkeypatch.setattr(core, "send_via_gmail", lambda prof, to, *a, **k: sent.append(to))
    core.dispatch_outreach(p, "careers@acme.example.com", "Fixture", "Body")
    with pytest.raises(core.EmailRejected):
        core.dispatch_outreach(p, "hr@beta.example.com", "Fixture", "Body")
    assert sent == ["careers@acme.example.com"]
