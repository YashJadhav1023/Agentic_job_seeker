"""Job deduplication keeps distinct requisitions and rejects aliases atomically."""
from concurrent.futures import ThreadPoolExecutor

import autopilot
import composer
import core
from posting_identity import PostingIndex


def posting(url, **extra):
    return {"source": "career", "url": url, "title": "Engineer", "company": "Example", **extra}


def test_distinct_vacancies_with_same_title_and_company_survive_discovery_and_scoring(monkeypatch):
    assert autopilot.save_job(posting("https://careers.example.test/jobs/100"))
    assert autopilot.save_job(posting("https://careers.example.test/jobs/200"))
    monkeypatch.setattr(composer, "resume_profile", lambda p: {})
    monkeypatch.setattr(autopilot, "score_job", lambda *a: (70, ["Python"], ""))
    result = autopilot.score_new({}, autopilot.cfg({}))
    assert result == {"scored": 2, "skipped": 0}


def test_tracking_variants_are_one_posting_even_when_title_changes():
    assert autopilot.save_job(posting("https://careers.example.test/jobs/100?utm_source=old"))
    assert not autopilot.save_job(posting("https://CAREERS.example.test/jobs/100/?utm_source=new", title="Updated role title"))
    assert autopilot._job_id("https://careers.example.test/jobs/100?utm_source=new") == autopilot._job_id("https://careers.example.test/jobs/100?utm_source=old")


def test_requisition_query_and_hash_route_are_preserved():
    for url in ("https://careers.example.test/?job=100", "https://careers.example.test/?job=200",
                "https://careers.example.test/#/jobs/100", "https://careers.example.test/#/jobs/200"):
        assert autopilot.save_job(posting(url))


def test_jobspy_and_direct_linkedin_aliases_match():
    first = posting("https://www.linkedin.com/jobs/view/12345678", source="linkedin", ext_id="12345678")
    index = PostingIndex([first])
    alias = posting("https://in.linkedin.com/jobs/view/software-engineer-12345678/?trk=guest", source="jobspy-linkedin", ext_id="li-12345678")
    assert index.find(alias) is first


def test_explicit_requisitions_are_distinct_even_with_a_shared_provider_url():
    first = posting("https://careers.example.test/jobs", ext_id="100")
    assert PostingIndex([first]).find(posting("https://careers.example.test/jobs", ext_id="200")) is None


def test_legacy_matching_is_only_used_when_one_side_has_no_identity():
    old = posting("", id=1)
    current = posting("https://careers.example.test/jobs/100", id=2)
    assert PostingIndex([old]).find(current) is old
    assert PostingIndex([current]).find(old) is current
    assert PostingIndex([current]).find(posting("https://careers.example.test/jobs/200")) is None


def test_simultaneous_tracking_aliases_are_saved_once():
    with core.db():
        pass
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda value: autopilot.save_job(posting(f"https://careers.example.test/jobs/100?utm_source={value}")), (1, 2)))
    assert sorted(results) == [False, True]
    with core.db() as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
