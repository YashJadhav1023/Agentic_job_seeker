"""Why HR lookups stopped finding contacts: permanent misses, wasted slots, repeated companies. Offline and synthetic."""
import json
import socket
import time
from types import SimpleNamespace

import dns.resolver
import pytest
import requests

import autopilot
import contacts
import core
import hr_runner
import verdict_tool
from hr_runner import finder

MX = ["mx.example"]


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(contacts, "_PORT_25_AVAILABLE", False)
    monkeypatch.setattr(contacts, "_reacher_url", lambda: None)
    monkeypatch.setattr(contacts, "_APPLICANT_ADDRESSES", set(), raising=False)
    getattr(contacts, "last_lookup", {}).clear()


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX)
    monkeypatch.setattr(contacts.socket, "gethostbyname", lambda h: "192.0.2.1")


def web(monkeypatch, pages):
    """pages: {url without trailing slash: html}; every other address is unreachable."""
    asked = []

    def get(url, **_):
        asked.append(url)
        if url.rstrip("/") not in pages:
            raise requests.ConnectionError("offline")
        return SimpleNamespace(status_code=200, text=pages[url.rstrip("/")])
    monkeypatch.setattr(requests, "get", get)
    return asked


def search(monkeypatch, result):
    import ddgs
    calls = []

    class Fake:
        def text(self, query, **_):
            calls.append(query)
            if isinstance(result, Exception):
                raise result
            return result
    monkeypatch.setattr(ddgs, "DDGS", Fake)
    return calls


def profile():
    return {"applicant": {"resume_path": "x.pdf"},
            "hr_outreach": {"gmail_user": "me@example.org", "max_emails_per_day": 10, "min_confidence": "medium",
                            "one_email_per_company_days": 60, "send_delay_sec": [0, 0]}}


def add_job(company, score=50, **cols):
    row = {"source": "indeed", "url": f"https://www.indeed.com/viewjob?jk={time.time_ns()}", "title": "Engineer",
           "company": company, "status": "scored", "apply_type": "external", "jd_emails": "[]", "score": score, **cols}
    with core.db() as db:
        return db.execute(f"INSERT INTO jobs({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid


def run(monkeypatch, max_lookups=15, **kw):
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "location_mismatch", lambda p, j: "")
    return autopilot.email_phase(profile(), {"max_lookups": max_lookups, "max_emails_per_run": 5, "polish_model": ""}, True, **kw)


# ---- company website
def test_failed_search_is_not_stored_as_no_website(mail, monkeypatch):
    web(monkeypatch, {})
    search(monkeypatch, RuntimeError("202 Ratelimit"))
    assert contacts.resolve_domain("Zentavia Private Limited") == ""
    assert contacts._stored_domain("Zentavia Private Limited") is None
    calls = search(monkeypatch, [{"href": "https://careers.zentavia.example/", "title": "Zentavia careers", "body": ""}])
    assert contacts.resolve_domain("Zentavia Private Limited") == "careers.zentavia.example"
    assert "private" not in calls[0].lower() and "limited" not in calls[0].lower()


def test_no_website_found_is_retried_after_some_days(mail, monkeypatch):
    web(monkeypatch, {})
    with core.db() as db:
        db.execute("INSERT INTO domains(company,domain,source,at) VALUES(?,?,?,?)",
                   ("zentavia", "", "", "2026-01-01T00:00:00+05:30"))
    search(monkeypatch, [{"href": "https://zentavia.example", "title": "Zentavia", "body": ""}])
    assert contacts.resolve_domain("Zentavia") == "zentavia.example"


def test_job_boards_and_ats_tenants_are_never_the_employer_site(monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX if d == "zentavia.example" else [])
    assert contacts.resolve_domain("Zentavia", "https://careers.zentavia.example/jobs/1") == "zentavia.example"
    for url in ("https://in.indeed.com/cmp/zentavia", "https://zentavia.wd3.myworkdayjobs.com/x", "https://boards.greenhouse.io/zentavia"):
        assert contacts.employer_host(url) == ""
    assert contacts.site_hint({"company": "Zentavia", "company_site": "https://in.indeed.com/cmp/zentavia",
                               "apply_url": "https://careers.zentavia.example/jobs/1"}) == "careers.zentavia.example"
    assert contacts.site_hint({"company": "Zentavia", "apply_url": "https://someboard.example/zentavia"}) == ""


def test_company_name_with_glued_legal_form():
    assert contacts.company_owns_domain("zentavialimited", "zentavia.example")
    assert contacts.company_key("Zentavia Pvt. Ltd.") == contacts.company_key("zentavialimited") == "zentavia"


# ---- published addresses
def test_crawl_follows_the_linked_careers_page_and_decodes_addresses(monkeypatch):
    web(monkeypatch, {"https://www.zentavia.example": '<a href="/company/careers-at-z">Careers</a> info@zentavia.example',
                      "https://www.zentavia.example/company/careers-at-z": "Send your resume to talent&#64;zentavia.example"})
    assert contacts.crawl_site_emails("zentavia.example") == ["info@zentavia.example", "talent@zentavia.example"]


def test_general_inbox_counts_only_where_the_employer_asks_for_applications(mail, monkeypatch):
    web(monkeypatch, {"https://zentavia.example": "Contact info@zentavia.example. Sales: sales@zentavia.example"})
    monkeypatch.setattr(contacts, "resolve_domain", lambda *a: "zentavia.example")
    assert all(c["source"] == "role_inbox" and c["confidence"] == "low" for c in contacts.find_contacts("Zentavia"))
    web(monkeypatch, {"https://zentavia.example": "To apply, send your CV to info@zentavia.example"})
    found = contacts.find_contacts("Zentavia")
    assert (found[0]["email"], found[0]["source"], found[0]["confidence"]) == ("info@zentavia.example", "site", "high")


def test_jd_address_on_a_differently_named_domain_needs_the_site_to_name_the_employer(mail, monkeypatch):
    search(monkeypatch, [])
    job = {"id": 1, "company": "Zentavia Labs Private Limited", "apply_type": "external",
           "description": "", "jd_emails": '["hr@ztv.example"]'}
    web(monkeypatch, {"https://ztv.example": "Some other firm"})
    assert autopilot.pick_contact(profile(), {}, job, False) == {}
    web(monkeypatch, {"https://ztv.example": "<h1>Zentavia</h1> builds things"})
    assert autopilot.pick_contact(profile(), {}, job, False)["email"] == "hr@ztv.example"


def test_published_address_replaces_an_earlier_guess(mail, monkeypatch):
    web(monkeypatch, {"https://zentavia.example": "careers@zentavia.example"})
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,company,domain,confidence,note,kind,found_at,status) VALUES(?,?,?,?,?,?,?,?)",
                   ("careers@zentavia.example", "Zentavia", "zentavia.example", "low", "guess", "role_inbox", core.now_iso(), "new"))
    job = {"id": 1, "company": "Zentavia", "apply_type": "external", "company_site": "https://zentavia.example"}
    assert autopilot.pick_contact(profile(), {}, job, False)["email"] == "careers@zentavia.example"


def test_guessed_inbox_stays_unsendable(mail, monkeypatch):
    web(monkeypatch, {"https://zentavia.example": "Zentavia"})
    job = {"id": 1, "company": "Zentavia", "apply_type": "external", "company_site": "https://zentavia.example"}
    why = {}
    assert autopilot.pick_contact(profile(), {}, job, False, why) == {}
    assert why["reason"] == "below_confidence,verification_unknown"


# ---- verification evidence
@pytest.mark.parametrize("error, result", [(dns.resolver.LifetimeTimeout(), "unknown"), (dns.resolver.NXDOMAIN(), "no_mx")])
def test_dns_timeout_is_not_a_missing_mail_server(monkeypatch, error, result):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(dns.resolver, "resolve", fail)
    assert contacts.smtp_probe("hr@zentavia.example", "me@example.org") == result


def test_any_resolvable_mail_host_is_enough(monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: ["old.example", "mx.example"])

    def lookup(host):
        if host == "old.example":
            raise socket.gaierror(socket.EAI_NONAME, "no such host")
        return "192.0.2.1"
    monkeypatch.setattr(contacts.socket, "gethostbyname", lookup)
    assert contacts.smtp_probe("hr@zentavia.example", "me@example.org") == "unknown"


def test_missing_microsoft_login_disproves_a_person_not_a_role_inbox(monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: ["zentavia.mail.protection.outlook.com"])
    monkeypatch.setattr(contacts.socket, "gethostbyname", lambda h: "192.0.2.1")
    monkeypatch.setattr(verdict_tool, "check_m365", lambda e, mx: False)
    assert contacts.smtp_probe("careers@zentavia.example", "me@example.org") == "unknown"
    assert contacts.smtp_probe("asha.rao@zentavia.example", "me@example.org") == "invalid"


# ---- lookup slots
def test_failed_jd_address_neither_repeats_every_run_nor_uses_a_slot(monkeypatch):
    jd = add_job("Zentavia", 90, jd_emails='["hr@zentavia.example"]')
    other = add_job("Orbilane", 10)
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    run(monkeypatch, max_lookups=1)
    assert looked == [jd, other]
    run(monkeypatch, max_lookups=1)
    assert looked == [jd, other]


def test_one_lookup_per_employer_unless_a_job_brings_new_evidence(monkeypatch):
    first = add_job("Zentavia Private Limited", 90)
    add_job("Zentavia", 80)
    evidence = add_job("Zentavia", 70, company_site="https://zentavia.example")
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    out = run(monkeypatch)
    assert looked == [first, evidence]
    assert out["reasons"]["deferred:lookup_cooldown"] == 1


def test_transient_miss_is_retried_within_hours_and_new_employers_go_first(monkeypatch):
    slow, new = add_job("Zentavia", 90), None
    looked = []

    def pick(p, c, j, r, why):
        looked.append(j["id"])
        why.update(reason="search_unavailable", gap="search_unavailable")
        return {}
    monkeypatch.setattr(autopilot, "pick_contact", pick)
    run(monkeypatch)
    new = add_job("Orbilane", 10)
    now = time.time()
    monkeypatch.setattr(autopilot.time, "time", lambda: now + 4 * 3600)
    out = run(monkeypatch, max_lookups=1)
    assert looked == [slow, new] and out["reasons"]["deferred:lookup_cap"] == 1
    run(monkeypatch, max_lookups=5)
    assert looked == [slow, new, slow]
    assert any("web search did not answer" in line for line in out["why_no_email"])


def test_contact_found_by_hr_discovery_serves_a_job_without_a_lookup(mail, monkeypatch):
    add_job("Zentavia Private Limited")
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,company,domain,confidence,note,kind,found_at,status) VALUES(?,?,?,?,?,?,?,?)",
                   ("careers@zentavia.example", "Zentavia", "zentavia.example", "high", "", "hr_inbox", core.now_iso(), "new"))
    monkeypatch.setattr(autopilot, "pick_contact", lambda *a: pytest.fail("no lookup needed"))
    monkeypatch.setattr(autopilot.composer, "compose", lambda *a, **k: {"subject": "s", "body": "b"})
    out = run(monkeypatch)
    assert out["lookups"] == 0 and out["dry_drafts"][0]["to"] == "careers@zentavia.example"


def test_recently_emailed_employer_uses_no_lookup(monkeypatch):
    add_job("Zentavia")
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,company,domain,confidence,kind,found_at) VALUES(?,?,?,?,?,?)",
                   ("hr@zentavia.example", "Zentavia Pvt Ltd", "zentavia.example", "high", "site", core.now_iso()))
        db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                   ("hr@zentavia.example", "zentavia.example", "s", core.now_iso(), "sent"))
    monkeypatch.setattr(autopilot, "pick_contact", lambda *a: pytest.fail("no lookup needed"))
    assert run(monkeypatch)["reasons"] == {"skipped:recently_emailed": 1}


# ---- HR discovery
def test_repeated_discovery_skips_known_employers_and_turns_the_result_page(monkeypatch):
    seen = []

    def fake(params, emit, log, stop):
        seen.append((params["skip_domains"], params["page"]))
        emit({"company": "Zentavia", "domain": "zentavia.example", "found_domain": "www2.zentavia.example",
              "hr_emails": "hr@zentavia.example", "leads": []})
    monkeypatch.setattr(finder, "run_search", fake)
    hr_runner.main({"country": "India"})
    hr_runner.main({"country": "India"})
    assert seen == [([], 1), (["www2.zentavia.example", "zentavia.example"], 2)]


def test_skipped_domains_do_not_fill_the_company_limit():
    hits = [{"href": f"https://firm{i}.example", "title": f"Firm {i}"} for i in range(6)]
    pages = []

    class Search:
        def text(self, q, max_results=20, page=1):
            pages.append(page)
            return [] if q.startswith("site:") else hits
    found = finder.discover_companies(Search(), "", "India", "", "", [], 1, lambda _: None,
                                      {f"firm{i}.example" for i in range(4)}, 3)
    assert set(found) == {"firm4.example", "firm5.example"} and set(pages) == {3}


def test_person_address_read_on_the_company_site_is_published():
    assert contacts.is_published_contact("hr_person", "published on website")
    assert not contacts.is_published_contact("hr_person", "pattern guess; mailbox unverified")


# ---- independent review: ways the above could write to the wrong person or loop
@pytest.mark.parametrize("local, recruiting", [
    ("chris", False), ("shruti.rao", False), ("hrithik", False), ("john.mehr", False),
    ("hr", True), ("hr.india", True), ("hrteam", True), ("indiahr", True), ("zentaviahr", True), ("careers", True)])
def test_a_person_whose_name_contains_hr_is_not_a_recruiting_inbox(mail, monkeypatch, local, recruiting):
    assert contacts.is_recruiting_local(local, "zentavia.example") is recruiting
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: ["zentavia.mail.protection.outlook.com"])
    monkeypatch.setattr(verdict_tool, "check_m365", lambda e, mx: False)
    assert contacts.smtp_probe(f"{local}@zentavia.example", "me@example.org") == ("unknown" if recruiting else "invalid")


def test_a_client_named_on_an_agency_site_is_not_the_owner_of_that_site(monkeypatch):
    web(monkeypatch, {"https://agency.example": "<title>Best Agency</title><p>Our clients: Zentavia, Orbilane</p>"})
    assert not contacts._site_names_employer("agency.example", "Zentavia Ltd")
    for page in ("<title>Zentavia | Home</title>", '<meta property="og:site_name" content="Zentavia">',
                 "<footer>&copy; 2026 Zentavia Private Limited</footer>"):
        web(monkeypatch, {"https://www.ztv.example": page})
        assert contacts._site_names_employer("ztv.example", "Zentavia Ltd"), page


def test_customer_page_of_an_unknown_ats_does_not_make_the_vendor_the_employer(monkeypatch):
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: MX if d == "someats.example" else [])
    web(monkeypatch, {"https://zentavia.someats.example": "Zentavia jobs", "https://someats.example": "<title>Some ATS</title>"})
    search(monkeypatch, [{"href": "https://zentavia.someats.example/", "title": "Zentavia careers", "body": "Zentavia"}])
    assert contacts.resolve_domain("Zentavia") == ""
    assert contacts.resolve_domain("Zentavia", "https://zentavia.someats.example/jobs/1") == ""


def test_job_board_domain_stored_earlier_is_looked_up_again(mail, monkeypatch):
    web(monkeypatch, {})
    with core.db() as db:
        db.execute("INSERT INTO domains(company,domain,source,at) VALUES(?,?,?,?)",
                   ("zentavia", "zentavia.darwinbox.in", "search", core.now_iso()))
    search(monkeypatch, [{"href": "https://zentavia.example", "title": "Zentavia", "body": ""}])
    assert contacts.resolve_domain("Zentavia") == "zentavia.example"


def test_postings_with_a_hidden_employer_are_not_one_company(monkeypatch):
    for name in ("Confidential", "Company Name Confidential", "Hiring for our client", "Not Disclosed"):
        assert contacts.company_key(name) == "", name
        assert contacts.resolve_domain(name) == ""
    assert contacts.company_key("Confidential Computing Labs") and contacts.company_key("Client Server Ltd")
    first, second = add_job("Confidential", 90), add_job("Confidential", 80)
    with core.db() as db:
        db.execute("INSERT INTO hr_contacts(email,company,domain,confidence,kind,found_at) VALUES(?,?,?,?,?,?)",
                   ("hr@zentavia.example", "Confidential", "zentavia.example", "high", "site", core.now_iso()))
        db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                   ("hr@zentavia.example", "zentavia.example", "s", core.now_iso(), "sent"))
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    run(monkeypatch)
    assert looked == [first, second]


def save_contact(email, **cols):
    row = {"email": email, "company": "Zentavia", "domain": "zentavia.example", "confidence": "high", "note": "",
           "kind": "hr_inbox", "found_at": core.now_iso(), "status": "new", **cols}
    with core.db() as db:
        db.execute(f"INSERT INTO hr_contacts({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))


def test_the_address_printed_in_the_job_wins_over_another_saved_contact(mail, monkeypatch):
    add_job("Zentavia", jd_emails='["jobs.pune@zentavia.example"]')
    save_contact("jobs.pune@zentavia.example", kind="job", confidence="medium", note="job listing: indeed - Engineer")
    save_contact("careers@zentavia.example")
    cold = []
    monkeypatch.setattr(autopilot.composer, "compose", lambda *a, **k: cold.append(k["cold"]) or {"subject": "s", "body": "b"})
    out = run(monkeypatch)
    assert out["dry_drafts"][0]["to"] == "jobs.pune@zentavia.example" and cold == [False]


def test_an_unsaved_job_address_is_looked_up_before_another_saved_contact(mail, monkeypatch):
    add_job("Zentavia", jd_emails='["jobs.pune@zentavia.example"]')
    save_contact("careers@zentavia.example")
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    monkeypatch.setattr(autopilot.composer, "compose", lambda *a, **k: {"subject": "s", "body": "b"})
    assert run(monkeypatch)["dry_drafts"] == [] and len(looked) == 1
    assert run(monkeypatch)["dry_drafts"][0]["to"] == "careers@zentavia.example" and len(looked) == 1


def test_new_evidence_on_the_same_job_ends_its_wait_once(monkeypatch):
    job = add_job("Zentavia")
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    run(monkeypatch), run(monkeypatch)
    assert looked == [job]
    with core.db() as db:
        db.execute("UPDATE jobs SET company_site='https://zentavia.example' WHERE id=?", (job,))
    run(monkeypatch), run(monkeypatch)
    assert looked == [job, job]


def test_many_different_sites_of_one_employer_never_loop(monkeypatch):
    for i in range(30):
        add_job("Zentavia", company_site=f"https://office{i}.zentavia{i}.example")
    looked = []
    monkeypatch.setattr(autopilot, "pick_contact", lambda p, c, j, r, why: looked.append(j["id"]) or {})
    run(monkeypatch, max_lookups=99), run(monkeypatch, max_lookups=99)
    assert len(looked) == 30


def test_unproven_employer_is_named_as_the_reason(mail, monkeypatch):
    search(monkeypatch, [])
    web(monkeypatch, {"https://other.example": "<title>Other</title>"})
    why, job = {}, {"id": 1, "company": "Zentavia", "apply_type": "external", "jd_emails": '["hr@other.example"]'}
    assert autopilot.pick_contact(profile(), {}, job, False, why) == {}
    assert "employer_not_confirmed" in why["reason"]


def test_first_discovery_after_the_update_and_parallel_searches_keep_known_employers(monkeypatch):
    save_contact("hr@zentavia.example")
    seen = []

    def fake(params, emit, log, stop):
        seen.extend(params["skip_domains"])
        core.kv_set(hr_runner._CRAWLED_KEY, {"parallel.example": time.time()})
        emit({"company": "Orbilane", "domain": "orbilane.example", "hr_emails": "", "leads": []})
    monkeypatch.setattr(finder, "run_search", fake)
    hr_runner.main({"country": "India"})
    assert seen == ["zentavia.example"]
    assert set(hr_runner._crawled()) == {"zentavia.example", "parallel.example", "orbilane.example"}
