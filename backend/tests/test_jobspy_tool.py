"""multi_board_search: Naukri job pages are never fetched one by one (Naukri answers 406 'rate limited' to them)."""
import core
import jobspy_tool

PROFILE = {"search": {"keywords": ["DevOps"], "locations": ["Pune"], "title_include": "devops", "title_exclude": "senior"}}


def _fake_scrape(calls):
    def scrape(**kw):
        calls.append(kw)
        return [{"site": s, "title": f"DevOps Engineer {s}", "job_url": f"https://{s}.example.com/1"} for s in kw["site_name"]]
    return scrape


def test_naukri_is_searched_without_per_job_detail_requests(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    calls = []
    res = jobspy_tool.multi_board_search(
        {"sites": ["linkedin", "indeed", "naukri"], "fetch_description": True}, scrape=_fake_scrape(calls))
    by_sites = {tuple(c["site_name"]): c["linkedin_fetch_description"] for c in calls}
    assert by_sites == {("linkedin", "indeed"): True, ("naukri",): False}
    assert sorted(j["site"] for j in res["jobs"]) == ["indeed", "linkedin", "naukri"]


def test_single_call_when_descriptions_are_not_requested(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    calls = []
    res = jobspy_tool.multi_board_search({"sites": ["linkedin", "naukri"]}, scrape=_fake_scrape(calls))
    assert [c["site_name"] for c in calls] == [["linkedin", "naukri"]]
    assert res["count"] == 2


def test_naukri_only_search_still_skips_detail_requests(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    calls = []
    jobspy_tool.multi_board_search({"sites": ["naukri"], "fetch_description": True}, scrape=_fake_scrape(calls))
    assert [(c["site_name"], c["linkedin_fetch_description"]) for c in calls] == [(["naukri"], False)]


def test_provider_metadata_and_partial_results(monkeypatch):
    import pandas as pd
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    df = pd.DataFrame([{"site": "indeed", "title": "DevOps", "job_url": "https://example.invalid/1"}])
    df.attrs = {"errors": {"linkedin": "HTTP 429"}, "warnings": {"indeed": ["partial description"]}}
    out = jobspy_tool.multi_board_search({"sites": ["linkedin", "indeed"]}, scrape=lambda **kw: df)
    assert out["search_status"] == "partial" and out["count"] == 1
    assert out["errors"][0]["site"] == "linkedin"
    assert out["warnings"] == [{"site": "indeed", "message": "partial description"}]
    assert "error" not in out


def test_provider_failure_vs_empty(monkeypatch):
    import pandas as pd
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    df = pd.DataFrame()
    args = {"sites": ["linkedin"]}
    assert jobspy_tool.multi_board_search(args, scrape=lambda **kw: df)["search_status"] == "no_results"
    df.attrs = {"errors": {"linkedin": "HTTP 429"}}
    out = jobspy_tool.multi_board_search(args, scrape=lambda **kw: df)
    assert out["search_status"] == "failed" and out["error"]


def test_batch_failure_does_not_discard_other_results(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    def scrape(**kw):
        if kw["site_name"] == ["naukri"]:
            raise RuntimeError("unavailable")
        return [{"site": "linkedin", "title": "DevOps", "job_url": "https://example.invalid/1"}]
    out = jobspy_tool.multi_board_search({"sites": ["linkedin", "naukri"], "fetch_description": True}, scrape=scrape)
    assert out["search_status"] == "partial" and out["count"] == 1
    assert out["errors"][0]["site"] == "naukri"


def test_glassdoor_and_google_server_ip_blocks_give_clear_guidance(monkeypatch):
    # Direct formatter still translates raw JobSpy block errors cleanly without suggesting proxies.
    g_msg = jobspy_tool.friendly_provider_error("glassdoor", "response status code 403 (blocked: use a proxy)")
    assert "server's IP" in g_msg and "proxy" not in g_msg.lower()
    goog_msg = jobspy_tool.friendly_provider_error("google", "no job data returned")
    assert "server's IP" in goog_msg and "blocked" in goog_msg.lower()

    # multi_board_search now routes google/glassdoor through job_apis (no blocked JobSpy HTML call).
    import keys
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(keys, "get", lambda name: "")
    monkeypatch.setattr(keys, "present", lambda name: False)
    scrape_called = []
    out = jobspy_tool.multi_board_search({"sites": ["glassdoor", "google"]}, scrape=lambda **kw: scrape_called.append(kw))
    assert not scrape_called
    assert out["search_status"] == "failed"
    by_site = {o["site"]: o["error"] for o in out["errors"]}
    assert "OpenWeb Ninja" in by_site["glassdoor"] and "OpenWeb Ninja" in by_site["google"]
