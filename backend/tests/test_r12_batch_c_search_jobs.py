"""R12 Batch C TDD tests: Bug 11 (globalsearch run_summary + run_id/job_ids scoping in list_jobs)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import core
import globalsearch
import server_apply


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    monkeypatch.setattr(globalsearch, "RESULTS", tmp_path / "data" / "search_results")
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    with core.db():
        pass
    yield tmp_path


def test_bug11_globalsearch_saves_run_summary_and_list_jobs_filters_by_run_id(monkeypatch):
    monkeypatch.setenv("JOBHUB_RUN_ID", "gs-run-42")
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["devops"], "locations": ["Pune"], "title_include": "devops", "title_exclude": "intern"},
        "scoring": {"min_score": 40},
        "autopilot": {"min_score": 40},
    })
    with core.db() as c:
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(1,'linkedin','https://ex.com/old','Old Role','OldCo','Pune',99,'scored')"
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(2,'indeed','https://ex.com/new1','DevOps Engineer','NewCo','Pune',85,'scored')"
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(3,'naukri','https://ex.com/new2','Cloud DevOps','CloudCo','Pune',72,'scored')"
        )

    def fake_search(opts):
        return {
            "jobs": [
                {"site": "indeed", "url": "https://ex.com/new1", "title": "DevOps Engineer"},
                {"site": "naukri", "url": "https://ex.com/new2", "title": "Cloud DevOps"},
            ],
            "provider_outcomes": [{"site": "indeed", "query": "devops", "location": "Pune", "count": 1, "status": "ok", "warnings": []}],
        }

    monkeypatch.setattr(globalsearch.autopilot, "score_new", lambda *a, **k: {"scored": 2})
    out = globalsearch.run({"queries": ["devops"], "locations": ["Pune"], "sites": ["indeed", "naukri"]}, search=fake_search, log=lambda *a: None)
    assert out["found"] == 2

    saved = core.kv_get("run_summary:gs-run-42")
    assert isinstance(saved, dict), f"Expected run_summary:gs-run-42 dict, got {saved}"
    assert set(saved.get("job_ids") or []) == {2, 3}
    assert len(saved.get("discovered_jobs") or []) == 2

    filtered = server_apply.list_jobs({"run_id": "gs-run-42"})
    assert [j["id"] for j in filtered["jobs"]] == [2, 3]
    assert filtered["total"] == 2

    by_ids = server_apply.list_jobs({"job_ids": [3]})
    assert [j["id"] for j in by_ids["jobs"]] == [3]

    empty = server_apply.list_jobs({"run_id": "gs-nonexistent"})
    assert empty["jobs"] == [] and empty["total"] == 0

    # Booleans inside kv run_summary job_ids must not match integer job IDs 0/1
    core.kv_set("run_summary:gs-bool-test", {"job_ids": [True, False, 3]})
    bool_filtered = server_apply.list_jobs({"run_id": "gs-bool-test"})
    assert [j["id"] for j in bool_filtered["jobs"]] == [3]


def test_bug11_globalsearch_saves_run_summary_for_search_global_kind(monkeypatch):
    rid = "search-global-20261221-205435-fcee"
    monkeypatch.setenv("JOBHUB_RUN_ID", rid)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["devops"], "locations": ["Pune"], "title_include": "devops", "title_exclude": "intern"},
        "scoring": {"min_score": 40},
        "autopilot": {"min_score": 40},
    })
    with core.db() as c:
        c.execute(
            "INSERT INTO runs(id, kind) VALUES(?, 'search-global')",
            (rid,),
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(10,'linkedin','https://ex.com/s1','DevOps Engineer','Acme','Pune',88,'scored')"
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(11,'naukri','https://ex.com/s2','Cloud DevOps','Beta','Pune',76,'scored')"
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(12,'indeed','https://ex.com/other','Old DevOps','Gamma','Pune',95,'scored')"
        )

    def fake_search(opts):
        return {
            "jobs": [
                {"site": "linkedin", "url": "https://ex.com/s1", "title": "DevOps Engineer"},
                {"site": "naukri", "url": "https://ex.com/s2", "title": "Cloud DevOps"},
            ],
            "provider_outcomes": [{"site": "linkedin", "query": "devops", "location": "Pune", "count": 2, "status": "ok", "warnings": []}],
        }

    monkeypatch.setattr(globalsearch.autopilot, "score_new", lambda *a, **k: {"scored": 2})
    out = globalsearch.run({"queries": ["devops"], "locations": ["Pune"], "sites": ["linkedin", "naukri"]}, search=fake_search, log=lambda *a: None)
    assert out["found"] == 2

    saved = core.kv_get("run_summary:" + rid)
    assert isinstance(saved, dict), f"Expected run_summary:{rid} dict for kind='search-global', got {saved}"
    assert set(saved.get("job_ids") or []) == {10, 11}

    filtered = server_apply.list_jobs({"run_id": rid})
    assert [j["id"] for j in filtered["jobs"]] == [10, 11]
    assert filtered["total"] == 2


def test_bug11_globalsearch_refuses_to_overwrite_non_search_run_kind(monkeypatch):
    rid = "apply-naukri-20261221-000000-abcd"
    monkeypatch.setenv("JOBHUB_RUN_ID", rid)
    monkeypatch.setattr(core, "load_profile", lambda: {
        "search": {"keywords": ["devops"], "locations": ["Pune"]},
        "scoring": {"min_score": 40},
        "autopilot": {"min_score": 40},
    })
    with core.db() as c:
        c.execute(
            "INSERT INTO runs(id, kind) VALUES(?, 'apply-naukri')",
            (rid,),
        )
        c.execute(
            "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(20,'naukri','https://ex.com/x1','DevOps','XCo','Pune',80,'scored')"
        )

    def fake_search(opts):
        return {"jobs": [{"site": "naukri", "url": "https://ex.com/x1", "title": "DevOps"}], "provider_outcomes": []}

    monkeypatch.setattr(globalsearch.autopilot, "score_new", lambda *a, **k: {"scored": 1})
    globalsearch.run({"queries": ["devops"], "locations": ["Pune"], "sites": ["naukri"]}, search=fake_search, log=lambda *a: None)
    assert core.kv_get("run_summary:" + rid) is None
