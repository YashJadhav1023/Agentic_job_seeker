import pytest
import core
from test_r7_routes import linkedin_external, run_one
from test_selected_apply import add_job, candidate


@pytest.mark.parametrize("link", [
    "https://careers.acme.com/",
    "https://www.acme.com/careers",
    "https://jobs.acme.com/jobs/",
    "https://www.acme.com/en/careers/search-jobs",
])
def test_company_careers_index_stays_manual(candidate, link):
    jid = add_job(company="Acme", title="DevOps Engineer")
    seen = []

    def execute(job, method, dry):
        seen.append((method, job["url"]))
        return linkedin_external(link)

    state, result = run_one(candidate, jid, execute, dry=False)
    assert [method for method, _ in seen] == ["linkedin"]
    assert state == "needs_review"
    assert result["reason_code"] == "company_site_manual"
    assert "careers index" in result["fallback_reason"]
    with core.db() as db:
        assert not db.execute("SELECT apply_url FROM jobs WHERE id=?", (jid,)).fetchone()[0]


@pytest.mark.parametrize("link", [
    "https://careers.acme.com/jobs/123",
    "https://career.acme.com/jobdesc?jobReferenceCode=ACME-EXT-1",
    "https://careers.acme.com/job/-/-/22681/99747270032",
])
def test_company_posting_url_still_routed(candidate, link):
    jid = add_job(company="Acme", title="DevOps Engineer")
    seen = []

    def execute(job, method, dry):
        seen.append((method, job["url"]))
        if method == "linkedin":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    run_one(candidate, jid, execute, dry=False)
    assert ("career", link) in seen
