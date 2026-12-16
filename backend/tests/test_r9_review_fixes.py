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


# ---------------------------------------------------------------- Codex finding: the vacancy guard looked at 500 rows only
def test_vacancy_guard_finds_an_old_copy_beyond_the_newest_500_rows():
    from test_r9_dupes import _guard_for, add_job
    old = add_job("https://in.indeed.com/viewjob?jk=old", source="indeed", company="Acme Corp", title="Backend Engineer",
                  location="Bengaluru, India", status="applied")
    for i in range(520):  # newer, unrelated applications push the old copy past a 500-row window
        add_job(f"https://example.invalid/other/{i}", source="indeed", company=f"Other Co {i}", title=f"Role {i}",
                location="Pune, India", status="applied")
    new = add_job("https://www.linkedin.com/jobs/view/new", source="linkedin", company="Acme Corp", title="Backend Engineer",
                  location="Bengaluru, India")
    out = _guard_for(new)
    assert out is not None and out["blocking_job_id"] == old


# ---------------------------------------------------------------- Codex finding: STOP written while a dispatch pass is running
def test_dispatch_rechecks_stop_right_before_it_launches_a_live_run(monkeypatch):
    import autopilot
    calls = {"n": 0}

    def stop_appears_during_the_pass():
        calls["n"] += 1
        return calls["n"] > 1  # False for the snapshot taken at the start of the pass, True afterwards

    launched = []
    monkeypatch.setattr(core, "_launch", lambda *a, **k: launched.append(a))
    monkeypatch.setattr(autopilot, "stopped", stop_appears_during_the_pass)
    out = core.spawn("apply-linkedin", [sys.executable, "-c", "pass"], core.ROOT, {}, False, {})
    assert launched == []  # no live run starts after STOP
    with core.db() as c:
        log = c.execute("SELECT log FROM runs WHERE id=?", (out["run_id"],)).fetchone()["log"]
    assert "paused" in Path(log).read_text().lower()
    assert Path(str(log) + ".cancel").exists()
