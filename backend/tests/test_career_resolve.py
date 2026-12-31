"""Board job -> the same role on the company's own careers site (career_resolve), and the hand-off to the form filler."""
import json
from datetime import datetime, timedelta

import pytest

import autopilot
import career_apply
import career_resolve as cr
import contacts
import core


class R:
    def __init__(self, body, status=200):
        self._b, self.status_code = body, status

    def json(self):
        return self._b


def fake_http(boards: dict):
    """boards: {url_prefix: body}. Anything else is a 404, like an ATS that does not know the slug."""
    calls = []

    def get(url, headers=None, timeout=None):
        calls.append(url)
        for prefix, body in boards.items():
            if url.startswith(prefix):
                return R(body)
        return R({}, 404)
    get.calls = calls
    return get


GH = {"jobs": [{"title": "Senior Data Scientist", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "location": {"name": "Pune"}},
               {"title": "DevOps Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/2", "location": {"name": "Pune, India"}},
               {"title": "DevOps Engineer II", "absolute_url": "https://boards.greenhouse.io/acme/jobs/3", "location": {"name": "Austin"}}]}


def board_job(**kw):
    j = {"id": 1, "url": "https://www.linkedin.com/jobs/view/123", "title": "DevOps Engineer", "company": "Acme Technologies Pvt Ltd",
         "location": "Pune, Maharashtra", "apply_url": "", "company_site": ""}
    j.update(kw)
    return j


def test_title_matching_rejects_different_roles():
    assert cr.title_similarity("DevOps Engineer", "DevOps Engineer (Remote)") >= cr.TITLE_MIN
    assert cr.title_similarity("Sr. DevOps Engineer", "Senior DevOps Engineer") >= cr.TITLE_MIN
    assert cr.title_similarity("DevOps Engineer", "Senior Data Scientist") < cr.TITLE_MIN
    assert cr.title_similarity("Cloud Engineer", "Sales Executive") == 0
    assert cr.title_similarity("DevOps Engineer", "Distinguished Engineer, Core DevOps") == 0     # seniority added
    assert cr.title_similarity("Site Reliability Engineer", "Lead Software Engineer - Site Reliability") == 0


def test_slugs_strip_company_suffixes():
    assert cr.slugs("Acme Technologies Pvt Ltd") == ["acme"]
    assert cr.slugs("Blue Yonder India", "blueyonder.com") == ["blueyonder", "blue-yonder", "blue"]


def test_finds_the_role_on_the_public_greenhouse_board_and_prefers_the_same_city():
    http = fake_http({"https://boards-api.greenhouse.io/v1/boards/acme/": GH})
    r = cr.resolve(board_job(), http=http, use_firecrawl=False)
    assert r["apply_url"] == "https://boards.greenhouse.io/acme/jobs/2" and "greenhouse" in r["how"]


def test_lever_board_and_direct_link_from_the_board_win():
    lever = [{"text": "DevOps Engineer", "applyUrl": "https://jobs.lever.co/acme/x/apply", "categories": {"location": "Pune"}}]
    http = fake_http({"https://api.lever.co/v0/postings/acme": lever})
    assert cr.resolve(board_job(), http=http, use_firecrawl=False)["apply_url"] == "https://jobs.lever.co/acme/x/apply"
    direct = cr.resolve(board_job(apply_url="https://careers.acme.com/jobs/77"), http=fake_http({}))
    assert direct["apply_url"] == "https://careers.acme.com/jobs/77" and "direct" in direct["how"]
    board = cr.resolve(board_job(apply_url="https://www.indeed.com/applystart?x=1"), http=fake_http({}), use_firecrawl=False,
                       domain_of=lambda c: "")
    assert "apply_url" not in board  # a board link is not a company page


def test_web_search_accepts_only_the_companys_own_page():
    hits = [{"href": "https://jobfound.org/job/acme-is-hiring-devops-engineer", "title": "DevOps Engineer - Acme"},
            {"href": "https://careers.acme.com/job/R-1/DevOps-Engineer", "title": "DevOps Engineer | Acme Careers"},
            {"href": "https://careers.acme.com/job/R-2/Lead-DevOps-Engineer", "title": "Lead DevOps Engineer | Acme"}]
    r = cr.resolve(board_job(), http=fake_http({}), use_firecrawl=False, domain_of=lambda c: "", search=lambda q: hits)
    assert r["apply_url"] == "https://careers.acme.com/job/R-1/DevOps-Engineer" and r["how"].startswith("web search")
    only_copies = [hits[0], {"href": "https://devsunite.com/jobs/acme-devops-engineer", "title": "DevOps Engineer"}]
    assert "apply_url" not in cr.resolve(board_job(), http=fake_http({}), use_firecrawl=False, domain_of=lambda c: "",
                                         search=lambda q: only_copies)


def test_no_matching_role_means_no_apply_link():
    http = fake_http({"https://boards-api.greenhouse.io/v1/boards/acme/": GH})
    r = cr.resolve(board_job(title="Chief Financial Officer"), http=http, search=False)
    assert "apply_url" not in r and "none matching" in r["why"]


def test_keyless_resolution_reads_the_employer_careers_page(monkeypatch):
    import career_scan

    monkeypatch.setattr(career_scan.keys, "get", lambda *a: "")
    monkeypatch.setattr(career_scan, "_fetch_direct", lambda url: ("", ["https://acme.com/careers"]))
    monkeypatch.setattr(career_scan, "extract_jobs", lambda page: [{"title": "DevOps Engineer", "url": "/jobs/42"}])
    result = cr.resolve(board_job(company_site="acme.com"), http=fake_http({}), search=False)
    assert result["apply_url"] == "https://acme.com/jobs/42"


def test_falls_back_to_the_careers_page_through_firecrawl():
    class FC:
        def find_career_url(self, domain):
            return f"https://{domain}/careers"

        def extract_jobs(self, page):
            return [{"title": "Marketing Lead", "url": "/careers/9"}, {"title": "DevOps Engineer", "url": "/careers/42"}]
    r = cr.resolve(board_job(), http=fake_http({}), domain_of=lambda c: "acme.com", firecrawl=FC())
    assert r["apply_url"] == "https://acme.com/careers/42" and r["domain"] == "acme.com"


def test_board_job_does_not_auto_resolve_guessed_role(tmp_path, monkeypatch):
    p = core.load_profile()
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    p["applicant"]["resume_path"] = str(pdf)
    autopilot.save_job({"source": "jobspy-linkedin", "url": "https://www.linkedin.com/jobs/view/5", "title": "DevOps Engineer",
                        "company": "Acme", "apply_url": ""})
    with core.db() as db:
        jid = db.execute("SELECT id FROM jobs").fetchone()[0]
        db.execute("UPDATE jobs SET status='scored', score=80 WHERE id=?", (jid,))
    assert career_apply.eligible(p, [jid])[0] == []                     # board link only: nothing to fill
    def unexpected_lookup(*args, **kwargs):
        pytest.fail("Board posting must not resolve a speculative employer role")
    monkeypatch.setattr(cr, "resolve", unexpected_lookup)
    out = cr.resolve_phase([jid], log=lambda *_: None)
    assert out == {"checked": 0, "found": 0, "not_found": 0}
    assert career_apply.eligible(p, [jid])[0] == []


def test_verified_explicit_link_is_what_the_form_filler_opens(tmp_path):
    p = core.load_profile()
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    p["applicant"]["resume_path"] = str(pdf)
    target = "https://boards.greenhouse.io/acme/jobs/2"
    job = board_job(company="Acme", location="Pune")
    autopilot.save_job({**job, "source": "jobspy-linkedin"})
    def get(url, **kwargs):
        assert url == "https://boards-api.greenhouse.io/v1/boards/acme/jobs/2"
        assert kwargs["allow_redirects"] is False
        return R({"id": 2, "title": job["title"], "location": {"name": "Pune, India"}})
    verified = cr.verify_explicit_route(job, target, http=get)
    assert verified == target
    with core.db() as db:
        jid = db.execute("SELECT id FROM jobs").fetchone()[0]
        db.execute("UPDATE jobs SET status='scored',score=80,apply_url=?,resolve_note=? WHERE id=?",
                   (verified, "verified explicit employer application link", jid))
    jobs, _ = career_apply.eligible(p, [jid])
    assert jobs[0]["url"] == "https://boards.greenhouse.io/acme/jobs/2" and jobs[0]["board_url"].startswith("https://www.linkedin.com")


@pytest.mark.parametrize("change", [
    {"id": 3}, {"title": "Senior DevOps Engineer"}, {"location": {"name": "Austin"}},
])
def test_explicit_route_rejects_mismatched_posting(change):
    body = {"id": 2, "title": "DevOps Engineer", "location": {"name": "Pune"}, **change}
    assert cr.verify_explicit_route(board_job(company="Acme"), "https://boards.greenhouse.io/acme/jobs/2",
                                    http=lambda *a, **k: R(body)) == ""


def test_explicit_route_rejects_wrong_tenant_or_untrusted_destination():
    def unexpected(*a, **k):
        pytest.fail("Untrusted URL must not be requested")
    job = board_job(company="Acme")
    # Greenhouse names the company of every board, so a board under another name is asked, and its answer decides.
    other = R({"id": 2, "title": job["title"], "location": {"name": "Pune"}, "company_name": "Othercorp"})
    assert cr.verify_explicit_route(job, "https://boards.greenhouse.io/othercorp/jobs/2", http=lambda *a, **k: other) == ""
    for target in ("http://boards.greenhouse.io/acme/jobs/2",
                   "https://careers.acme.com/jobs/2",
                   "https://boards.greenhouse.io:444/acme/jobs/2"):
        assert cr.verify_explicit_route(job, target, http=unexpected) == ""


def test_queued_job_reuses_its_contact_without_a_new_lookup():
    autopilot.save_job({"source": "jobspy-indeed", "url": "https://in.indeed.com/viewjob?jk=1", "title": "DevOps Engineer", "company": "Acme"})
    with core.db() as db:
        contacts._invalidate_legacy_verification_cache(db)
        jid = db.execute("SELECT id FROM jobs").fetchone()[0]
        db.execute("UPDATE jobs SET status='queued', contact='hr@acme.com' WHERE id=?", (jid,))
        db.execute("INSERT INTO hr_contacts(email,domain,confidence,kind) VALUES('hr@acme.com','acme.com','high','site')")
        db.execute("INSERT INTO email_checks VALUES(?,?,?)", ("hr@acme.com", "valid", core.now_iso()))
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    assert autopilot.known_contact(job) == {"email": "hr@acme.com", "confidence": "high", "source": "site"}
    with core.db() as db:
        db.execute("INSERT INTO suppression(key,reason,at) VALUES('hr@acme.com','bounce','now')")
    assert autopilot.known_contact(job) == {}
    assert autopilot.known_contact({**job, "status": "scored"}) == {}


@pytest.mark.parametrize("result,age", [(None, 0), ("valid", 15), ("valid", -1), ("invalid", 0), ("catch_all", 0), ("unknown", 0)])
def test_contact_requires_fresh_valid_mailbox(result, age, monkeypatch):
    email = "hr@acme.com"
    with core.db() as db:
        contacts._invalidate_legacy_verification_cache(db)
        db.execute("INSERT INTO hr_contacts(email,domain,confidence,kind) VALUES(?,?,?,?)",
                   (email, "acme.com", "high", "jd"))
        if result:
            db.execute("INSERT INTO email_checks VALUES(?,?,?)",
                       (email, result, (datetime.now() - timedelta(days=age)).isoformat()))
    job = {"status": "queued", "contact": email, "company": "Acme",
           "apply_type": "easy", "jd_emails": json.dumps([email])}
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k:
                        [{"email": email, "confidence": "high", "source": "jd", "verify": "valid"}])
    assert autopilot.known_contact(job) == {}
    assert autopilot.pick_contact(core.load_profile(), {}, job, False) == {}


def test_jd_contact_with_verified_mailbox_and_domain_suppression(monkeypatch):
    email = "hr@acme.com"
    candidate = {"email": email, "confidence": "high", "source": "jd", "verify": "valid"}
    with core.db() as db:
        contacts._invalidate_legacy_verification_cache(db)
        db.execute("INSERT INTO email_checks VALUES(?,?,?)", (email, "valid", core.now_iso()))
    job = {"status": "queued", "contact": email, "company": "Acme",
           "apply_type": "easy", "jd_emails": json.dumps([email])}
    monkeypatch.setattr(contacts, "find_contacts", lambda *a, **k: [candidate])
    assert autopilot.pick_contact(core.load_profile(), {}, job, False) == candidate
    with core.db() as db:
        db.execute("INSERT INTO suppression(key,reason,at) VALUES('acme.com','opt-out','now')")
    assert autopilot.pick_contact(core.load_profile(), {}, job, False) == {}


def test_old_database_gets_the_new_columns(tmp_db):
    import sqlite3
    c = sqlite3.connect(core.DB_PATH)
    c.execute("CREATE TABLE jobs(id INTEGER PRIMARY KEY, source TEXT, ext_id TEXT, url TEXT UNIQUE, title TEXT, company TEXT, "
              "location TEXT, posted TEXT, description TEXT, company_site TEXT, recruiter TEXT, apply_type TEXT, jd_emails TEXT, "
              "score REAL, matched TEXT, status TEXT DEFAULT 'new', reason TEXT, contact TEXT, found_at TEXT, updated_at TEXT)")
    c.commit()
    c.close()
    with core.db() as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
    assert {"apply_url", "resolve_note"} <= cols
    json.dumps(sorted(cols))
