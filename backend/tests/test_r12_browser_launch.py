"""r12 Bug 6/8: browser path resolution, stale lock handling and launch retries."""
import json
import os
from types import SimpleNamespace

import browser_runtime
import core
import naukri_discover
import selected_apply
import pytest


# ---------------------------------------------------------------- Bug 6: browser path resolution
def test_subprocess_browsers_path_uses_the_environment(monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers")
    assert browser_runtime.subprocess_browsers_path() == "/opt/pw-browsers"


def test_subprocess_browsers_path_falls_back_to_the_container_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    opt = tmp_path / "pw-browsers"
    opt.mkdir()
    monkeypatch.setattr(browser_runtime, "_OPT_PW_BROWSERS", opt)
    assert browser_runtime.subprocess_browsers_path() == str(opt)


def test_subprocess_browsers_path_falls_back_to_root_browsers_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.setattr(browser_runtime, "_OPT_PW_BROWSERS", tmp_path / "pw-browsers")
    assert browser_runtime.subprocess_browsers_path() == str(browser_runtime.ROOT / ".browsers")


def test_naukri_discover_chrome_major_globs_the_subprocess_browsers_path(tmp_path, monkeypatch):
    base = tmp_path / "browsers"
    exe = base / "chromium-1" / "chrome-linux64" / "chrome"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setattr(browser_runtime, "subprocess_browsers_path", lambda *a, **k: str(base))
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout="Chrome 156.0.0.0", returncode=0)

    monkeypatch.setattr(naukri_discover.subprocess, "run", fake_run)
    assert naukri_discover.chrome_major() == "156"
    assert calls and calls[0][0] == str(exe)


def test_naukri_discover_chrome_major_does_not_execute_none(tmp_path, monkeypatch):
    monkeypatch.setattr(browser_runtime, "subprocess_browsers_path", lambda *a: str(tmp_path))
    def missing():
        raise RuntimeError("no browser")
    monkeypatch.setattr(browser_runtime, "installed_executable", missing)
    monkeypatch.setattr(naukri_discover.subprocess, "run", lambda *a, **k: pytest.fail("no executable"))
    assert naukri_discover.chrome_major() == "156"


def test_naukri_discover_sets_playwright_browsers_path_from_the_helper(tmp_path, monkeypatch):
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    opt = tmp_path / "opt" / "pw-browsers"
    opt.mkdir(parents=True)
    monkeypatch.setattr(browser_runtime, "_OPT_PW_BROWSERS", opt)
    import importlib
    import naukri_discover as nd
    importlib.reload(nd)
    assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == str(opt)


# ---------------------------------------------------------------- Bug 2: stale browser locks per profile dir
def test_clear_stale_browser_locks_with_profile_dir_removes_stale_locks(tmp_path, monkeypatch):
    prof = tmp_path / ".profiles" / "career-board"
    prof.mkdir(parents=True)
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        (prof / name).write_text("stale")
    (prof / "Cookies").write_text("session")
    proc = tmp_path / "proc"
    proc.mkdir()
    monkeypatch.setattr(core, "_PROC_ROOT", proc)
    cleared = core.clear_stale_browser_locks(prof)
    assert set(cleared) == {str(prof / n) for n in ("SingletonLock", "SingletonSocket", "SingletonCookie")}
    assert not any(os.path.lexists(prof / n) for n in ("SingletonLock", "SingletonSocket", "SingletonCookie"))
    assert (prof / "Cookies").exists()


def test_clear_stale_browser_locks_with_profile_dir_keeps_locks_of_a_running_browser(tmp_path, monkeypatch):
    prof = tmp_path / ".profiles" / "career-2"
    prof.mkdir(parents=True)
    (prof / "SingletonLock").write_text("live")
    proc = tmp_path / "proc"
    proc.mkdir()
    monkeypatch.setattr(core, "_PROC_ROOT", proc)
    (prof.parent / "other").mkdir()
    monkeypatch.setattr(core, "_active_browser_profile_dirs",
                        lambda: {str(prof.parent / "other" / ".." / prof.name)})
    assert core.clear_stale_browser_locks(prof) == []
    assert (prof / "SingletonLock").exists()


def test_cleanup_rechecks_active_browser_before_each_unlink(tmp_path, monkeypatch):
    prof = tmp_path / "career"
    prof.mkdir()
    lock, cookie = prof / "SingletonLock", prof / "SingletonCookie"
    lock.touch()
    cookie.touch()
    monkeypatch.setattr(core, "_PROC_ROOT", tmp_path)
    monkeypatch.setattr(core, "_active_browser_profile_dirs", lambda: set() if lock.exists() else {str(prof)})
    assert core.clear_stale_browser_locks(prof) == [str(lock)]
    assert cookie.exists()


def test_clear_stale_browser_locks_does_nothing_without_proc(tmp_path, monkeypatch):
    prof = tmp_path / ".profiles" / "career"
    prof.mkdir(parents=True)
    lock = prof / "SingletonLock"
    lock.write_text("possibly active")
    monkeypatch.setattr(core, "_PROC_ROOT", tmp_path / "missing-proc")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    assert core.clear_stale_browser_locks(prof) == []
    assert core.clear_stale_browser_locks() == []
    assert lock.read_text() == "possibly active"


@pytest.mark.parametrize("separate_arg", [False, True])
def test_active_browser_profile_dirs_parses_both_flag_forms(tmp_path, monkeypatch, separate_arg):
    prof = tmp_path / "profile with spaces"
    prof.mkdir()
    (tmp_path / "other").mkdir()
    spelling = str(tmp_path / "other" / ".." / prof.name)
    proc = tmp_path / "proc"
    pid = proc / "123"
    pid.mkdir(parents=True)
    flag = ["--user-data-dir", spelling] if separate_arg else ["--user-data-dir=" + spelling]
    (pid / "cmdline").write_bytes(os.fsencode("\0".join(["chrome", *flag, ""])))
    monkeypatch.setattr(core, "_PROC_ROOT", proc)
    assert core._active_browser_profile_dirs() == {str(prof.resolve())}


def test_clear_stale_browser_locks_preserves_locks_if_active_path_cannot_be_resolved(tmp_path, monkeypatch):
    prof = tmp_path / "profile"
    prof.mkdir()
    lock = prof / "SingletonLock"
    lock.write_text("possibly active")
    proc = tmp_path / "proc"
    pid = proc / "123"
    pid.mkdir(parents=True)
    (pid / "cmdline").write_bytes(b"chrome\0--user-data-dir\0profile\0")
    monkeypatch.setattr(core, "_PROC_ROOT", proc)
    assert core.clear_stale_browser_locks(prof) == []
    assert lock.exists()


# ---------------------------------------------------------------- Bug 6 part two: BrowserExecutor launch retry + diagnostic
@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    import autopilot
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda *a: "")
    with core.db():
        pass
    return profile


def _add_job(url="https://careers.example.test/jobs/100", *, source="linkedin", status="scored"):
    with core.db() as db:
        row = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES(?,?,?,?,?,80,'[]','')",
            (source, url, "Software Engineer", "ExampleCo", status),
        )
        return row.lastrowid


def test_concurrent_sweep_skips_launching_profile_on_both_attempts(candidate, monkeypatch, tmp_path):
    import subprocess
    import sys

    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "_PROC_ROOT", tmp_path / "proc")
    core._PROC_ROOT.mkdir()
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    profile = selected_apply.executor_profile_dir("career")
    other = profile.parent / "career-2"
    other.mkdir(parents=True)
    lock, stale = profile / "SingletonLock", other / "SingletonLock"
    observations = []

    def launch(*args, **kwargs):
        # Chrome has created its files but is not yet visible in the process table.
        lock.write_text("starting")
        stale.touch()
        subprocess.run([sys.executable, "-c",
                        "import core, pathlib, sys; core.ROOT = pathlib.Path(sys.argv[1]); "
                        "core._PROC_ROOT = core.ROOT / 'proc'; core.clear_stale_browser_locks()", str(tmp_path)],
                       cwd=os.path.dirname(core.__file__), check=True, timeout=5)
        observations.append((lock.exists(), stale.exists()))
        raise RuntimeError("simulated launch failure")

    executor = selected_apply.BrowserExecutor(candidate)
    executor.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch))
    executor({"id": 1, "url": "https://careers.example.test/jobs/100"}, "career", True)
    assert observations == [(True, False), (True, False)]
    assert core.clear_stale_browser_locks(profile) == [str(lock)]


def test_concurrent_sweep_skips_session_check_launch(candidate, monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import autopilot

    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "_PROC_ROOT", tmp_path / "proc")
    core._PROC_ROOT.mkdir()
    profile = selected_apply.executor_profile_dir("linkedin")
    profile.mkdir(parents=True)
    lock = profile / "SingletonLock"

    def gate(method, profile):
        lock.touch()
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(core.clear_stale_browser_locks).result(timeout=3) == []
        return False

    monkeypatch.setattr("session_check.gate", gate)
    autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", True)
    assert lock.exists()
    assert core.clear_stale_browser_locks() == [str(lock)]


def test_browser_start_failure_clears_stale_locks_and_retries_once(candidate, monkeypatch, tmp_path, capsys):
    import attention

    calls = []

    def always_fails(*a, **kw):
        calls.append(1)
        raise RuntimeError("profile busy")

    executor = selected_apply.BrowserExecutor(candidate)
    executor.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=always_fails))
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    cleared = []
    monkeypatch.setattr(core, "clear_stale_browser_locks", lambda profile_dir=None: cleared.append(profile_dir) or [])
    result = executor({"id": 1, "url": "https://careers.example.test/jobs/100"}, "career", False)
    assert result["status"] == "error" and result["submission_attempted"] is False
    assert len(calls) == 2  # first attempt plus the single retry
    assert len(cleared) == 2  # before the first launch and after the failure
    assert all(p == selected_apply.executor_profile_dir("career", executor.lane) for p in cleared)
    out = capsys.readouterr().out
    assert "RuntimeError" in out


def test_browser_start_failure_keeps_the_original_error_reason(candidate, monkeypatch, tmp_path):
    import attention

    def always_fails(*a, **kw):
        raise RuntimeError("profile busy")

    executor = selected_apply.BrowserExecutor(candidate)
    executor.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=always_fails))
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    result = executor({"id": 1, "url": "https://careers.example.test/jobs/100"}, "career", False)
    assert result["status"] == "error"
    assert result["reason"] == ("The browser could not start (RuntimeError). Check Chromium installation and "
                                "close any other window using this account.")


def test_browser_start_failure_logs_a_redacted_diagnostic(candidate, monkeypatch, tmp_path, capsys):
    import attention

    def always_fails(*a, **kw):
        raise RuntimeError("profile https://user:privatepass@example.test/?sig=private-signature password=supersecret123 token=abcdef123456")

    executor = selected_apply.BrowserExecutor(candidate)
    executor.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=always_fails))
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    result = executor({"id": 1, "url": "https://careers.example.test/jobs/100"}, "career", False)
    out = capsys.readouterr().out
    assert result["status"] == "error"
    assert "supersecret123" not in out and "abcdef123456" not in out
    assert "privatepass" not in out and "private-signature" not in out
    assert "RuntimeError" in out


# ---------------------------------------------------------------- Bug 8: apply_platform preserves recorded outcomes
def test_apply_platform_preserves_browser_start_failure_outcomes(candidate, monkeypatch):
    import autopilot

    jid = _add_job()
    monkeypatch.setattr("session_check.gate", lambda *a: True)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda *a: "")
    monkeypatch.setattr(selected_apply, "route", lambda job: {"application_method": "linkedin", "target_url": job["url"]})
    monkeypatch.setattr(selected_apply, "job_ineligible_reason", lambda *a, **k: ("", None))
    monkeypatch.setattr(selected_apply, "enqueue", lambda p, ids, dry: {"run_id": "rid-1", "jobs": len(ids)})
    task_result = {"status": "error",
                   "reason": "The browser could not start (RuntimeError). Check Chromium installation and close any other window using this account.",
                   "filled": 0, "submission_attempted": False, "submission_confirmed": False}
    with core.db() as db:
        now = core.now_iso()
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
                    "created_at,updated_at,result) VALUES(?,?,?,?,?,?,'failed',?,?,?,?)",
                    ("batch-1", jid, "rid-1", "linkedin", "https://careers.example.test/jobs/100", 1, "scored",
                     now, now, json.dumps(task_result)))
    monkeypatch.setattr(core, "run_status", lambda rid, tail=40: {"run_id": rid, "state": "ok", "running": False,
                                                                    "queued": False, "application_outcomes": []})
    out = autopilot.apply_platform(candidate, autopilot.cfg(candidate), "linkedin", True)
    assert out.get("application_outcomes"), out
    assert out["application_outcomes"][0]["status"] == "error"
    assert "The browser could not start" in out["application_outcomes"][0]["reason"]
