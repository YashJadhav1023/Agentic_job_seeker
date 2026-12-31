"""Round 9 part 3, fix round 5 (inherited findings P6, P11, P12). Synthetic data only; no site is contacted."""
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace

import pytest

import autopilot
import career_apply
import core
import selected_apply
from test_selected_apply import add_job, candidate  # noqa: F401 - pytest fixture reused

BACKEND = Path(__file__).resolve().parent.parent
CONCEALMENT = re.compile(r"AutomationControlled|enable-automation|excludeSwitches|useAutomationExtension|"
                         r"navigator, 'webdriver'")


# ---------------------------------------------------------------- P12: no automation concealment
def test_no_backend_source_hides_browser_automation():
    hits = []
    for folder in ("hub", "tools"):
        for path in (BACKEND / folder).rglob("*.py"):
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if CONCEALMENT.search(line):
                    hits.append(f"{path.relative_to(BACKEND)}:{n}")
    assert hits == []


def _fake_playwright(calls):
    def record(name):
        def fn(*args, **kwargs):
            calls.append((name, kwargs))
            return SimpleNamespace(pages=[object()])
        return fn
    return SimpleNamespace(chromium=SimpleNamespace(launch=record("launch"),
                                                    launch_persistent_context=record("persistent")))


def test_local_chromium_launches_pass_no_concealment_argument(tmp_path, monkeypatch):
    import browser_runtime
    monkeypatch.setattr(browser_runtime, "executable", lambda p: "")
    monkeypatch.setattr(career_apply, "ROOT", tmp_path)
    calls = []
    p = _fake_playwright(calls)
    career_apply.launch(p, headless=False)
    career_apply.launch_visible(p)
    assert [name for name, _ in calls] == ["launch", "persistent"]
    for _, kwargs in calls:
        assert not any(CONCEALMENT.search(a) for a in kwargs.get("args") or [])


# ---------------------------------------------------------------- P6: live actions need explicit profile caps
@pytest.fixture
def live_profile(tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    return {"applicant": {"resume_path": str(resume)},
            "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
            "safety": {"confirmed_by_user": True},
            "limits": {"max_applies_per_day_total": 7},
            "autopilot": {"career_apply_max_per_day": 3}}


def test_valid_profile_caps_allow_live_actions(live_profile):
    assert core.real_actions_allowed(live_profile) == (True, "")
    assert core.live_apply_allowed(live_profile) == (True, "")


@pytest.mark.parametrize("section,key,value", [
    ("limits", "max_applies_per_day_total", None),
    ("limits", "max_applies_per_day_total", 0),
    ("limits", "max_applies_per_day_total", -2),
    ("limits", "max_applies_per_day_total", 2.5),
    ("limits", "max_applies_per_day_total", "many"),
    ("limits", "max_applies_per_day_total", True),
    ("autopilot", "career_apply_max_per_day", None),
    ("autopilot", "career_apply_max_per_day", 0),
    ("autopilot", "career_apply_max_per_day", "x"),
])
def test_missing_or_invalid_caps_block_live_applications_only(live_profile, section, key, value):
    if value is None:
        live_profile[section].pop(key)
    else:
        live_profile[section][key] = value
    allowed, reason = core.live_apply_allowed(live_profile)
    assert allowed is False and f"{section}.{key}" in reason
    # Emails, replies and WhatsApp have their own caps; the application caps never block them.
    assert core.real_actions_allowed(live_profile) == (True, "")


def test_live_run_rechecks_caps_before_each_job(candidate):  # noqa: F811
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], False)
    del candidate["limits"]["max_applies_per_day_total"]
    calls = []
    result = selected_apply.run(queued["task_id"], profile=candidate, execute=lambda *a: calls.append(a),
                                emit=lambda *a, **kw: None)
    assert calls == [] and result["applied"] == 0
    assert "limits.max_applies_per_day_total" in result["results"][0]["reason"]


def test_live_cap_check_uses_no_hardcoded_default(live_profile):
    del live_profile["limits"]["max_applies_per_day_total"]
    with core.db() as db:
        assert selected_apply.career_cap_available(live_profile, db, False) is False
        assert selected_apply.career_cap_available(live_profile, db, True) is True  # previews keep working
    live_profile["limits"]["max_applies_per_day_total"] = 7
    del live_profile["autopilot"]["career_apply_max_per_day"]
    with core.db() as db:
        assert selected_apply.career_cap_available(live_profile, db, False) is False


def test_live_enqueue_without_career_cap_is_blocked_but_preview_runs(candidate):  # noqa: F811
    jid = add_job()
    candidate["autopilot"].pop("career_apply_max_per_day", None)
    assert "Live applications blocked" in selected_apply.enqueue(candidate, [jid], False)["error"]
    assert selected_apply.enqueue(candidate, [jid], True).get("task_id")


# ---------------------------------------------------------------- P11: signed URLs never reach results or the run log
SIGNED = [
    "https://ats.example/done?token=SECRETA1&job=7",
    "https://ats.example/done?job=7&signature=SECRETB2",
    "https://ats.example/done?sig=SECRETC3",
    "https://ats.example/done?job=7&key=SECRETD4#top",
    "https://ats.example/cb?code=SECRETE5&state=ok",
    "https://ats.example/cb#access_token=SECRETF6&expires=3600",
    "https://files.example/r.pdf?X-Amz-Signature=SECRETG7&X-Amz-Expires=60",
]


@pytest.mark.parametrize("url", SIGNED)
def test_redact_url_masks_signed_parameters(url):
    out = core.redact_url(url)
    assert "SECRET" not in out and "<redacted>" in out
    assert out.split("?")[0].split("#")[0] == url.split("?")[0].split("#")[0]
    assert core.redact_url(f"reason: {url}") == "reason: " + out
    assert "SECRET" not in core.redact(url)


def test_redact_url_keeps_ordinary_parameters_and_json():
    plain = "https://careers.example/jobs?keywords=python&page=2&id=9"
    assert core.redact_url(plain) == plain
    line = json.dumps({"confirmation_url": SIGNED[0], "status": "applied"})
    assert json.loads(core.redact_url(line)) == {"confirmation_url": core.redact_url(SIGNED[0]), "status": "applied"}


def _wait_exit(log: Path, seconds=60):
    end = time.monotonic() + seconds
    exitf = Path(str(log) + ".exit")
    while time.monotonic() < end and not exitf.exists():
        time.sleep(0.1)
    return exitf.read_text().strip() if exitf.exists() else None


def test_worker_output_is_sanitised_before_it_reaches_the_run_log(tmp_path):
    code = ("import json,sys; print('RESULT ' + json.dumps({'confirmation_url': %r, 'status': 'applied'})); "
            "print('plain %s'); sys.exit(3)") % (SIGNED[0], SIGNED[5])
    run = core._launch("r9c-log-redact", "fixture", [core.PY, "-c", code], tmp_path, {}, True, {})
    assert _wait_exit(Path(run["log"])) == "3"
    text = Path(run["log"]).read_text(encoding="utf-8", errors="replace")
    assert "SECRET" not in text
    assert "job=7" in text and "expires=3600" in text
    result = json.loads(next(l for l in text.splitlines() if l.startswith("RESULT "))[7:])
    assert result["status"] == "applied" and "<redacted>" in result["confirmation_url"]


def test_selected_apply_results_and_emitted_lines_are_sanitised(candidate, monkeypatch):  # noqa: F811
    jid = add_job()
    queued = selected_apply.enqueue(candidate, [jid], True)
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    lines = []

    def execute(job, method, dry):
        return {"status": "dry_filled", "filled": 1, "confirmation_url": SIGNED[0],
                "reason": "Reviewed at " + SIGNED[4]}

    summary = selected_apply.run(queued["task_id"], profile=candidate, execute=execute,
                                 emit=lambda line, **kw: lines.append(line))
    assert lines and not any("SECRET" in line for line in lines)
    assert "SECRET" not in json.dumps(summary["results"]) and "SECRET" not in json.dumps(summary["held_jobs"])
    assert "<redacted>" in summary["results"][0]["confirmation_url"]
