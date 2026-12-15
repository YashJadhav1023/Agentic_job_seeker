"""Search must report a STOP refusal without starting any application."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hub"))

import autopilot
import core
import globalsearch
import server


@pytest.mark.parametrize("has_match", [True, False])
def test_search_auto_apply_reports_stop(monkeypatch, tmp_path, has_match):
    monkeypatch.setattr(core, "load_profile", lambda: {"search": {}})
    monkeypatch.setattr(autopilot, "cfg", lambda _: {"min_score": 50})
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    monkeypatch.setattr(autopilot, "score_new", lambda *_: {})
    monkeypatch.setattr(globalsearch, "RESULTS", tmp_path)
    monkeypatch.setenv("JOBHUB_RUN_ID", "fixture-search")

    def collect(_profile, _opts, _search, _log, *, outcomes):
        outcomes.append({"site": "linkedin", "status": "ok", "count": int(has_match)})
        return ["https://example.invalid/job"] if has_match else []

    def forbidden(_args):
        raise AssertionError("STOP must prevent the application launch")

    monkeypatch.setattr(globalsearch, "collect", collect)
    monkeypatch.setattr(globalsearch, "ranked", lambda _: [
        {"id": 1, "status": "scored", "score": 80},
    ] if has_match else [])
    monkeypatch.setattr(server, "apply_to_jobs", forbidden)
    result = globalsearch.run({"auto_apply": True}, search=lambda _: {}, log=lambda _: None)
    saved = json.loads((tmp_path / "fixture-search.json").read_text())
    assert result["search_status"] == ("ok" if has_match else "no_results")
    assert "STOP" in result["auto_apply"]["error"]
    assert saved["auto_apply"] == result["auto_apply"]
    assert "run_id" not in saved["auto_apply"]
