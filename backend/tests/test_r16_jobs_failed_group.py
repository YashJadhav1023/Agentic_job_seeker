"""R16: Jobs Pipeline has one Failed tab (error + failed + retryable) and its
Needs Review tab can leave failures out, so no job is listed under two tabs."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import core
import server_apply


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "data" / ".secrets")
    core.SECRETS.mkdir(parents=True, exist_ok=True)
    with core.db() as c:
        for jid, status in [(1, "error"), (2, "form_unconfirmed"), (3, "applied"), (4, "scored")]:
            c.execute(
                "INSERT INTO jobs(id,source,url,title,company,location,score,status) VALUES(?,?,?,?,?,?,?,?)",
                (jid, "linkedin", f"https://ex.com/{jid}", f"Role {jid}", "Co", "Pune", 80, status),
            )
    yield tmp_path


def _ids(result):
    return sorted(j["id"] for j in result["jobs"])


def test_statuses_filter_matches_any_listed_status():
    out = server_apply.list_jobs({"statuses": ["error", "applied"]})
    assert _ids(out) == [1, 3]
    assert out["total"] == 2


def test_statuses_filter_ignores_empty_and_non_string_values():
    out = server_apply.list_jobs({"statuses": ["", None, 5, "applied"]})
    assert _ids(out) == [3]


def test_needs_review_exclude_failed_leaves_error_jobs_to_failed_tab():
    everything = server_apply.list_jobs({"needs_review": True})
    assert _ids(everything) == [1, 2]
    owner_only = server_apply.list_jobs({"needs_review": True, "exclude_failed": True})
    assert _ids(owner_only) == [2]


def test_single_status_still_works():
    assert _ids(server_apply.list_jobs({"status": "scored"})) == [4]
