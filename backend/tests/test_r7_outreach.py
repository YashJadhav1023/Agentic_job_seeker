"""R7: HR outreach must say why nothing was sent. Offline: every lookup, probe and transport is synthetic."""
from types import SimpleNamespace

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
    assert "mailbox could not be verified" in job_reason(jid)
    assert "@" not in str(out["jobs"]) and "@" not in job_reason(jid)


def test_no_contact_job_reason_uses_plain_words_without_raw_codes(p, monkeypatch):
    jid = add_job()
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [
        {"email": f"{x}@acme.example.com", "confidence": "low", "source": "role_inbox", "verify": "unknown"}
        for x in ("careers", "hr")])
    autopilot.email_phase(p, autopilot.cfg(p), True, [jid])
    reason = job_reason(jid)
    assert reason.startswith("No verified contact yet")
    assert reason.endswith("The application route is unchanged.")
    assert "below_confidence" not in reason
    assert "verification_unknown" not in reason
    assert "mailbox could not be verified" in reason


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
    assert "no contact lookup" in job_reason(jid)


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


# ---- Owner's choice (15 Dec / 18 Dec 2026): port 25 is blocked on the server, so most mailbox checks end "unknown".
# An address published by the employer (job description, company site, hr_inbox) or a corporate-domain work email from a
# public hiring post (Option 1) with an active company MX server may still be emailed; personal/guessed/unproven ones stay blocked.
from datetime import datetime, timedelta  # noqa: E402

MX = ["mx.acme.example.com"]


def store(email, kind, result, note="", days_old=0, confidence="high", company="Acme", domain=None):
    with core.db() as db:
        db.execute("INSERT OR REPLACE INTO hr_contacts(email,company,domain,confidence,note,kind,found_at,status)"
                   " VALUES(?,?,?,?,?,?,?,?)", (email, company, domain if domain is not None else contacts.domain_of(email),
                                                confidence, note, kind,
                                                core.now_iso(), "new"))
    check(email, result, days_old)


def check(email, result, days_old=0):
    with core.db() as db:
        contacts._invalidate_legacy_verification_cache(db)
        db.execute("INSERT OR REPLACE INTO email_checks(email,result,checked_at) VALUES(?,?,?)",
                   (email, result, (datetime.now() - timedelta(days=days_old)).isoformat()))


@pytest.mark.parametrize("kind, note", [("hr_inbox", ""), ("site", ""), ("jd", ""),
                                        ("job", "job listing: linkedin - Engineer"),
                                        ("post", "public hiring post: linkedin post by Recruiter")])
@pytest.mark.parametrize("result", ["unknown", "catch_all"])
def test_published_company_address_may_be_emailed_when_the_check_cannot_decide(p, monkeypatch, kind, note, result):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store("careers@acme.example.com", kind, result, note)
    assert autopilot.fresh_valid_contact("careers@acme.example.com")


@pytest.mark.parametrize("kind, note", [("role_inbox", ""), ("hr_person", ""), ("job", "job contact: linkedin - x"),
                                        ("post", ""), ("post", "untrusted post note"), ("", "")])
def test_address_without_employer_publication_still_needs_a_proven_mailbox(p, monkeypatch, kind, note):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store("hr@acme.example.com", kind, "unknown", note)
    assert not autopilot.fresh_valid_contact("hr@acme.example.com")
    check("hr@acme.example.com", "valid")
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: pytest.fail("proven mailboxes need no MX lookup"))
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
    assert autopilot.fresh_valid_contact("careers@acme.example.com", "site", "Acme")
    assert not autopilot.fresh_valid_contact("careers@acme.example.com", "role_inbox")
    assert not autopilot.fresh_valid_contact("careers@acme.example.com")
    store("careers@acme.example.com", "role_inbox", "unknown")  # stored as a guess: the stored provenance wins
    assert not autopilot.fresh_valid_contact("careers@acme.example.com", "site", "Acme")


def test_crawl_site_emails_keeps_only_the_company_domain_and_subdomains(monkeypatch):
    import requests

    page = SimpleNamespace(status_code=200, text="careers@acme.com hr@jobs.acme.com hr@notacme.com")
    monkeypatch.setattr(requests, "get", lambda *a, **k: page)

    assert contacts.crawl_site_emails("acme.com") == ["careers@acme.com", "hr@jobs.acme.com"]


@pytest.mark.parametrize("kind", ["site", "hr_inbox"])
def test_stored_published_address_on_an_unrelated_domain_is_refused(p, monkeypatch, kind):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    email = "hr@notacme.com"
    store(email, kind, "unknown", company="Acme Corp", domain="acme.com")

    assert not autopilot.fresh_valid_contact(email)


@pytest.mark.parametrize("company_domain, domain", [
    ("acme.com", "acme.com"),
    ("acme.com", "jobs.acme.com"),
    ("employer.example", "employer.example"),
    ("employer.example", "jobs.employer.example"),
])
def test_hr_inbox_can_match_the_stored_company_domain(p, monkeypatch, company_domain, domain):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    email = f"careers@{domain}"
    store(email, "hr_inbox", "unknown", company="Acme Corp", domain=company_domain)

    assert autopilot.fresh_valid_contact(email)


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


@pytest.mark.parametrize("email, allowed", [
    ("support@thirdparty.example", False),
    ("hr@notacme.example", False),
    ("careers@acme.example.com", True),
    ("hr@jobs.acme.co.in", True),
])
def test_job_listing_address_must_match_the_stored_company(p, monkeypatch, email, allowed):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store(email, "job", "unknown", "job listing: linkedin - Engineer")
    assert autopilot.fresh_valid_contact(email) is allowed


@pytest.mark.parametrize("kind, note", [("job", "job listing: linkedin - Engineer"), ("site", "")])
@pytest.mark.parametrize("source, domain, allowed", [
    ("search", "employer.example", True),
    ("search", "jobs.employer.example", True),
    ("search", "notemployer.example", False),
    ("guess", "employer.example", False),
])
def test_published_address_can_match_the_cached_search_domain(p, monkeypatch, kind, note, source, domain, allowed):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    monkeypatch.setattr(contacts, "resolve_domain", lambda *a: pytest.fail("the gate must only read the cache"))
    with core.db() as db:
        db.execute("INSERT INTO domains(company,domain,source,at) VALUES(?,?,?,?)",
                   ("acme", "employer.example", source, core.now_iso()))
    email = f"hr@{domain}"
    store(email, kind, "unknown", note)
    assert autopilot.fresh_valid_contact(email) is allowed


@pytest.mark.parametrize("domain, allowed", [("thirdparty.example", False), ("jobs.acme.co.in", True)])
def test_lookup_checks_the_job_company_for_a_jd_candidate(p, monkeypatch, domain, allowed):
    email = f"hr@{domain}"
    check(email, "unknown")
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    candidate = {"email": email, "confidence": "high", "source": "jd", "verify": "unknown"}
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [candidate])
    job = {"company": "Acme", "apply_type": "external"}
    why = {}
    assert autopilot.pick_contact(p, autopilot.cfg(p), job, False, why) == (candidate if allowed else {})
    if not allowed:
        assert why["reason"] in {"verification_unknown", "verification_stale_or_suppressed"}


@pytest.mark.parametrize("change", ["suppression", "check", "provenance"])
def test_gate_rechecks_contact_after_mx_lookup(p, monkeypatch, change):
    email = "hr@acme.example.com"
    store(email, "site", "unknown")

    def mx_hosts(domain):
        if change == "suppression":
            contacts.suppress(email, "bounced")
        elif change == "check":
            check(email, "invalid")
        else:
            store(email, "post", "unknown")
        return MX

    monkeypatch.setattr(contacts, "mx_hosts", mx_hosts)
    assert not autopilot.fresh_valid_contact(email)


def test_dispatch_rechecks_send_window_after_mailbox_gate(p, monkeypatch):
    window_open = True

    def gate(email):
        nonlocal window_open
        window_open = False
        return True

    monkeypatch.setattr(autopilot, "fresh_valid_contact", gate)
    monkeypatch.setattr(autopilot, "in_send_window", lambda *a: window_open)
    monkeypatch.setattr(core, "real_actions_allowed", lambda prof: (True, ""))
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: sent.append(True))
    with pytest.raises(core.EmailRejected, match="send window closed"):
        core.dispatch_outreach(p, "hr@acme.example.com", "Fixture", "Body")
    assert sent == []


@pytest.mark.parametrize("records, expected", [
    ([(0, ".")], []),
    ([(20, "backup.acme.example."), (0, "."), (10, "mx.acme.example.")],
     ["mx.acme.example", "backup.acme.example"]),
])
def test_mx_hosts_drops_null_exchanges(monkeypatch, records, expected):
    import dns.resolver

    answer = [SimpleNamespace(preference=preference, exchange=exchange) for preference, exchange in records]
    monkeypatch.setattr(dns.resolver, "resolve", lambda *a, **k: answer)
    assert contacts.mx_hosts("acme.example") == expected


@pytest.mark.parametrize("company, email, allowed", [
    ("Acme Corp", "support@corp.vendor.example", False),     # a generic word of the name is not the employer
    ("Tech Mahindra", "hr@tech.vendor.example", False),
    ("Data Corp", "hr@data.vendor.example", False),           # nothing distinctive in the name at all
    ("Tech Mahindra", "careers@techmahindra.com", True),      # the whole name as one label
    ("Tech Mahindra Limited", "careers@techmahindra.com", True),
    ("Global Logic", "jobs@globallogic.com", True),
    ("Acme Corp", "careers@acme.example.com", True),
    ("Acme Corp", "hr@jobs.acme.co.in", True),
    ("Northstar Health", "help@health.thirdparty.example", False),
    ("Northstar Health", "jobs@northstar.example", False),
    ("Northstar Health", "hr@northstarhealth.example", True),
    ("Northstar Health", "hr@jobs.northstar.health.example", True),
    ("Northstar Health Services", "hr@northstarhealth.example", True),
])
def test_job_listing_domain_requires_the_full_company_identity(p, monkeypatch, company, email, allowed):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    store(email, "job", "unknown", "job listing: linkedin - Engineer", company=company)
    assert autopilot.fresh_valid_contact(email) is allowed


def test_public_hiring_post_option1_allows_verified_mx_company_emails_and_keeps_safeguards(p, monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: [] if d == "nomx.example" else MX)
    store("hr@acme.example.com", "post", "unknown", "public hiring post: linkedin post by Gunjan (hiring)", company="Acme")
    store("recruiter@gmail.com", "post", "unknown", "public hiring post: linkedin post by Someone", company="Someone")
    store("bad@acme.example.com", "post", "invalid", "public hiring post: linkedin post by Bad", company="Acme")
    store("hr@notacme.example", "post", "unknown", "public hiring post: linkedin post by Wrong", company="Acme")
    store("hr@nomx.example", "post", "unknown", "public hiring post: linkedin post by Nomx", company="Nomx")

    assert autopilot.fresh_valid_contact("hr@acme.example.com") is True
    assert autopilot.fresh_valid_contact("recruiter@gmail.com") is False
    assert autopilot.fresh_valid_contact("bad@acme.example.com") is False
    assert autopilot.fresh_valid_contact("hr@notacme.example") is False
    assert autopilot.fresh_valid_contact("hr@nomx.example") is False

    results = {
        "hr@acme.example.com": "unknown",
        "recruiter@gmail.com": "unknown",
        "bad@acme.example.com": "invalid",
        "hr@notacme.example": "unknown",
        "hr@nomx.example": "unknown",
    }
    monkeypatch.setattr(contacts, "verify_email", lambda e, *a, **k: results[e])
    monkeypatch.setattr(outreach.composer, "compose", lambda *a, **k: {"subject": "Hi", "body": "Body"})
    out = outreach.send_hr_emails({"dry_run": True, "limit": 5})
    assert [r["to"] for r in out["results"]] == ["hr@acme.example.com"]
    assert out["eligibility"]["eligible"] == 1
