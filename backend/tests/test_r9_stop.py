"""Regression tests for Round 9 STOP switch and live-action gates (R-01, R-08)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hub"))

import autopilot
import browser_runtime
import core
import server
import server_apply


def _synthetic_profile(tmp_path: Path, *, confirmed: bool = True) -> dict:
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4\n")
    (tmp_path / "data").mkdir(exist_ok=True)
    return {
        "applicant": {
            "name": "Test Candidate",
            "email": "candidate@example.invalid",
            "phone": "0000000000",
            "location": "Remote",
            "resume_path": str(resume_pdf),
        },
        "search": {
            "keywords": ["Software Engineer"],
            "locations": ["Remote"],
            "title_include": "engineer",
            "title_exclude": "intern",
        },
        "limits": {
            "max_applies_per_day_total": 10,
            "max_applies_per_run_per_platform": 5,
            "max_emails_per_day": 5,
            "delay_between_applies_sec": 1,
            "delay_between_searches_sec": 1,
        },
        "safety": {
            "confirmed_by_user": confirmed,
            "dry_run_default": True,
        },
        "browser": {"headless": True},
    }


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _pl: None)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(server, "_has_session", lambda _pl: True)
    monkeypatch.setattr(server, "prepare_linkedin", lambda *a, **kw: None)
    monkeypatch.setattr(server, "_write_job_automation_config", lambda *a, **kw: None)
    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "chrome-fake")
    prof = _synthetic_profile(tmp_path, confirmed=True)
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    return tmp_path, prof


@pytest.mark.parametrize("platform", ["linkedin", "naukri", "indeed"])
def test_apply_jobs_live_refused_when_stop_is_on(isolated_env, monkeypatch, platform):
    autopilot.STOP_FILE.write_text("paused\n")
    calls = []
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: calls.append((a, kw)) or {"run_id": "x"})

    res = server.apply_jobs({"platform": platform, "dry_run": False})

    assert "error" in res
    assert "paused" in res["error"].lower()
    assert calls == []


def test_apply_jobs_rejects_string_false_dry_run(isolated_env, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: calls.append((a, kw)) or {"run_id": "x"})

    res = server.apply_jobs({"platform": "linkedin", "dry_run": "false"})

    assert "error" in res
    assert "dry_run" in res["error"]
    assert calls == []


def test_apply_jobs_preview_with_stop_off_still_spawns(isolated_env, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: calls.append((kind, dry)) or {"run_id": "r1"})

    res = server.apply_jobs({"platform": "linkedin", "dry_run": True})

    assert "error" not in res
    assert res["run_id"] == "r1"
    assert calls == [("apply-linkedin", True)]


def test_queued_live_run_cancelled_on_stop_while_preview_launches(isolated_env, monkeypatch):
    launched = []
    monkeypatch.setattr(core, "_launch", lambda rid, kind, argv, cwd, env, dry, args: launched.append((rid, kind, dry)) or {})
    monkeypatch.setattr(core, "running_runs", lambda: [])

    with core.db() as c:
        c.execute(
            "INSERT INTO run_queue(id, kind, argv, cwd, env, dry_run, args, queued_at, parent) VALUES(?,?,?,?,?,?,?,?,?)",
            ("q-live", "apply-naukri", json.dumps(["py"]), ".", json.dumps({}), 0, json.dumps({}), "2026-12-16T00:00:00Z", ""),
        )
        c.execute(
            "INSERT INTO run_queue(id, kind, argv, cwd, env, dry_run, args, queued_at, parent) VALUES(?,?,?,?,?,?,?,?,?)",
            ("q-dry", "apply-naukri", json.dumps(["py"]), ".", json.dumps({}), 1, json.dumps({}), "2026-12-16T00:00:01Z", ""),
        )

    autopilot.STOP_FILE.write_text("paused\n")
    started = core.dispatch_queue()

    assert started == ["q-dry"]
    assert launched == [("q-dry", "apply-naukri", True)]

    st = core.run_status("q-live")
    assert st["state"] == "cancelled"
    assert st["running"] is False
    assert any("paused" in line.lower() for line in st["log_tail"])
    assert core.queue_position("q-live") == 0


def test_autopilot_stop_cancels_live_bulk_only_and_clears_on_false(isolated_env, monkeypatch):
    running = {
        "r-live-bulk": {"run_id": "r-live-bulk", "kind": "apply-linkedin", "running": True, "dry_run": False},
        "r-dry-bulk": {"run_id": "r-dry-bulk", "kind": "apply-naukri", "running": True, "dry_run": True},
        "r-selected": {"run_id": "r-selected", "kind": "applications-selected", "running": True, "dry_run": False},
    }
    monkeypatch.setattr(core, "running_runs", lambda: list(running.keys()))
    monkeypatch.setattr(core, "run_status", lambda rid, tail=0: dict(running[rid]))

    cancelled = []
    monkeypatch.setattr(core, "cancel_run", lambda rid: cancelled.append(rid) or {"cancelled": True, "run_id": rid})

    res_on = server_apply.autopilot_stop({"on": True})
    assert res_on["stopped"] is True
    assert cancelled == ["r-live-bulk"]

    res_off = server_apply.autopilot_stop({"on": False})
    assert res_off["stopped"] is False
    assert not autopilot.STOP_FILE.exists()


def test_sync_resume_live_refused_when_stop_on_or_unconfirmed(isolated_env, monkeypatch):
    tmp_path, _ = isolated_env
    calls = []
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: calls.append((a, kw)) or {"run_id": "x"})

    # 1) STOP on
    autopilot.STOP_FILE.write_text("paused\n")
    res_stop = server.sync_resume({"dry_run": False})
    assert "error" in res_stop
    assert calls == []

    # 2) STOP off, unconfirmed profile
    autopilot.STOP_FILE.unlink()
    unconfirmed = _synthetic_profile(tmp_path, confirmed=False)
    monkeypatch.setattr(core, "load_profile", lambda: unconfirmed)
    res_unconfirmed = server.sync_resume({"dry_run": False})
    assert "error" in res_unconfirmed
    assert calls == []
