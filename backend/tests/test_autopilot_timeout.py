"""Autopilot runs were killed by the launcher at 2700 s before the email phase ran.
Causes: email-only runs still ran the scanners and the browser form phase, the form phase's own limit equalled
the launcher's, and sync_existing_job_contacts re-verified every saved address on every run."""
import json
from pathlib import Path

import pytest

import autopilot  # noqa: E402
import career_apply  # noqa: E402
import career_resolve  # noqa: E402
import careerops  # noqa: E402
import career_scan  # noqa: E402
import contacts  # noqa: E402
import core  # noqa: E402


@pytest.fixture
def prof(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text()
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "resume.pdf"))
    f = tmp_path / "profile.yaml"
    f.write_text(src)
    (tmp_path / "resume.pdf").write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(core, "PROFILE_PATH", f)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    return core.load_profile()


def _boom(*a, **k):
    raise AssertionError("must not run in an email-only run")


def add_job(n, jd_emails=(), contact=""):
    url = f"https://c.example/{n}"
    autopilot.save_job({"source": "x", "ext_id": "", "url": url, "title": "DevOps Engineer", "company": f"Co{n}",
                        "location": "Pune", "posted": "", "description": "", "apply_type": "unknown"})
    jid = autopilot._job_id(url)
    with core.db() as c:
        c.execute("UPDATE jobs SET jd_emails=?, contact=? WHERE id=?", (json.dumps(list(jd_emails)), contact, jid))
    return jid


def test_email_only_run_skips_scanners_resolve_and_forms(prof, monkeypatch):
    monkeypatch.setenv("JOBHUB_CAREEROPS", "1")
    monkeypatch.setattr(careerops, "run", _boom)
    monkeypatch.setattr(career_scan, "api_key", lambda: "k")
    monkeypatch.setattr(career_scan, "run", _boom)
    monkeypatch.setattr(career_resolve, "resolve_phase", _boom)
    monkeypatch.setattr(autopilot, "form_phase", _boom)
    res = autopilot.run({"discover": False, "apply": False, "email": True, "dry_run": True})
    assert "email" in res
    assert "career_apply" not in res and "career_resolve" not in res and "careerops" not in res


def test_full_run_still_resolves_and_fills_forms(prof, monkeypatch):
    called = []
    monkeypatch.setattr(autopilot, "apply_platform", lambda *a, **k: {})
    monkeypatch.setattr(career_resolve, "resolve_phase", lambda *a, **k: called.append("resolve") or {})
    monkeypatch.setattr(autopilot, "form_phase", lambda *a, **k: called.append("form") or {})
    autopilot.run({"discover": False, "dry_run": True})
    assert called == ["resolve", "form"]


def test_form_phase_limit_leaves_time_for_email(prof, monkeypatch):
    seen = {}
    monkeypatch.setattr(career_apply, "eligible", lambda *a, **k: ([{"id": 1}], ""))

    def fake_run(*a, **k):
        seen["timeout"] = k["timeout"]
        raise autopilot.subprocess.TimeoutExpired("x", k["timeout"])

    monkeypatch.setattr(autopilot.subprocess, "run", fake_run)
    out = autopilot.form_phase(prof, autopilot.cfg(prof), True)
    assert "timed out" in out["error"]
    assert seen["timeout"] <= 25 * 60  # the launcher kills the whole run at 2700 s


def test_sync_does_not_reverify_known_contacts(prof, monkeypatch):
    checks = []
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: ["mx." + d])
    monkeypatch.setattr(contacts, "verify_email", lambda e: checks.append(e) or "valid")
    add_job(1, jd_emails=["hr@one.example"])
    assert autopilot.sync_existing_job_contacts() == 1
    assert autopilot.sync_existing_job_contacts() == 0
    assert checks == ["hr@one.example"]


def test_sync_caps_lookups_and_caches_mx(prof, monkeypatch):
    mx, checks = [], []
    monkeypatch.setattr(contacts, "mx_hosts", lambda d: mx.append(d) or ["mx." + d])
    monkeypatch.setattr(contacts, "verify_email", lambda e: checks.append(e) or "valid")
    for n in range(5):
        add_job(n, jd_emails=[f"hr{n}@same.example"])
    assert autopilot.sync_existing_job_contacts(limit=2) == 2
    assert len(checks) == 2
    assert mx == ["same.example"]
    assert autopilot.sync_existing_job_contacts(limit=10) == 3  # the rest are picked up on the next run
