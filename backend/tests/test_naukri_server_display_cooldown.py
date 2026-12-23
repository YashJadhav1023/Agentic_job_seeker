"""Regression tests for Naukri DISPLAY-based headed launch and no_form cooldown wording."""
from datetime import datetime, timedelta, timezone


def _setup_apply_jobs(monkeypatch, *, attention_ok: bool, display: str | None):
    import attention
    import browser_runtime
    import core
    import server

    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "fixture-chrome")
    monkeypatch.setattr(attention, "available", lambda _profile=None: attention_ok)
    p = core.load_profile()
    p["safety"] = {"dry_run_default": True, "confirmed_by_user": False}
    p["browser"] = {"headless": True}
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(server, "_has_session", lambda _pl: True)
    monkeypatch.setattr(server, "_write_job_automation_config", lambda _p, _limit: None)
    if display is None:
        monkeypatch.delenv("DISPLAY", raising=False)
    else:
        monkeypatch.setenv("DISPLAY", display)
    got = {}
    monkeypatch.setattr(
        core,
        "spawn",
        lambda kind, argv, cwd, env, dry, args: got.update(env=env, kind=kind) or {"run_id": "r"},
    )
    return server, got


def test_apply_jobs_naukri_runs_headed_with_display_even_without_attention(monkeypatch):
    server, got = _setup_apply_jobs(monkeypatch, attention_ok=False, display=":99")
    result = server.apply_jobs({"platform": "naukri", "dry_run": True})
    assert got["env"]["JOBHUB_HEADLESS"] == "0"
    assert result["headless"] is False


def test_apply_jobs_naukri_stays_headless_without_display_or_attention(monkeypatch):
    server, got = _setup_apply_jobs(monkeypatch, attention_ok=False, display=None)
    result = server.apply_jobs({"platform": "naukri", "dry_run": True})
    assert got["env"]["JOBHUB_HEADLESS"] == "1"
    assert result["headless"] is True


def test_apply_jobs_naukri_respects_explicit_headless_arg(monkeypatch):
    server, got = _setup_apply_jobs(monkeypatch, attention_ok=False, display=":99")
    result = server.apply_jobs({"platform": "naukri", "dry_run": True, "headless": True})
    assert got["env"]["JOBHUB_HEADLESS"] == "1"
    assert result["headless"] is True


def test_no_form_cooldown_is_for_native_board_only(tmp_path, monkeypatch):
    import core
    import selected_apply

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    url = "https://agivant.zohorecruit.in/jobs/Careers/12345"
    board = "https://www.linkedin.com/jobs/view/123456789"
    until = (datetime.now(timezone.utc) + timedelta(hours=24)).replace(microsecond=0)
    for method, link in (("career", url), ("linkedin", board)):
        core.kv_set(selected_apply._retry_key(method, link, False), {"status": "no_form", "until": until.isoformat()})
    with core.db() as db:
        assert not selected_apply.retry_reason(db, "career", url, False)
        reason = selected_apply.retry_reason(db, "linkedin", board, False)
        assert selected_apply.retry_reason(db, "linkedin", board, False, fresh_preview=True) == reason
    assert "24-hour cooldown" in reason
    assert "no verified application form" in reason
    assert f"Retry after {until.strftime('%Y-%m-%d %H:%M UTC')}." in reason


def test_non_no_form_cooldown_keeps_existing_format(tmp_path, monkeypatch):
    import core
    import selected_apply

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    url = "https://example.com/jobs/closed-role"
    until = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
    core.kv_set(selected_apply._retry_key("career", url, False), {"status": "closed", "until": until})

    with core.db() as db:
        reason = selected_apply.retry_reason(db, "career", url, False)

    assert reason == f"Application route on cooldown (closed); retry after {until}."
