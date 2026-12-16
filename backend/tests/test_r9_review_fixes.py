"""OpenQodex finding on the round 9 branch: sibling resume readers must apply the same data/ PDF rule as the file endpoints."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_r9_resume_path import H, _pdf, client, tmp_profile  # noqa: E402,F401  (shared fixtures)

import core  # noqa: E402

MARKER = "OUTSIDE-FILE-MARKER"


def _point_profile_outside_data(tmp_profile, tmp_path) -> Path:
    """A profile saved before the data/ rule existed: resume_path names a real PDF outside data/."""
    victim = tmp_path / "outside.pdf"
    victim.write_bytes(_pdf((MARKER + " ") * 30))
    prof = core.load_profile()
    prof["applicant"]["resume_path"] = str(victim)
    tmp_profile.write_text(yaml.safe_dump(prof, sort_keys=False), encoding="utf-8")
    return victim


def test_resume_info_does_not_read_a_path_outside_data(client, tmp_profile, tmp_path):
    _point_profile_outside_data(tmp_profile, tmp_path)
    r = client.get("/api/v1/resume", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["exists"] is False
    assert MARKER not in r.text
    assert "sha256" not in body and "first_line" not in body and "bytes" not in body
    assert "inside data" in body["hint"]


def test_resume_info_still_reads_a_path_inside_data(client, tmp_profile, tmp_path):
    inside = tmp_path / "data" / "resume.pdf"
    inside.write_bytes(_pdf("Inside the data folder " * 20))
    body = client.get("/api/v1/resume", headers=H).json()
    assert body["exists"] is True and body["bytes"] > 0


def test_ats_check_refuses_a_path_outside_data(client, tmp_profile, tmp_path):
    _point_profile_outside_data(tmp_profile, tmp_path)
    r = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"})
    assert r.status_code == 422
    assert MARKER not in r.text


def test_sync_resume_refuses_a_path_outside_data_and_starts_no_run(tmp_profile, tmp_path, monkeypatch):
    import server
    _point_profile_outside_data(tmp_profile, tmp_path)
    monkeypatch.setattr(core, "spawn", lambda *a, **k: pytest.fail("a run must not start for an unsafe resume path"))
    out = server.sync_resume({"dry_run": True})
    assert "inside data" in out["error"]
