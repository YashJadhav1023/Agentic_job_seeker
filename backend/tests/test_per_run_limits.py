"""The app reads each tool's `maximum` to cap its number fields. The owner's daily caps are 100, so a single run of
send_hr_emails or apply_jobs must be allowed to ask for up to 100 (the daily caps still apply on the server)."""
import server  # noqa: E402


def _limit(tool, field="limit"):
    return server.TOOLS[tool][1]["properties"][field]


def test_send_hr_emails_allows_100_per_run():
    assert _limit("send_hr_emails")["maximum"] == 100


def test_apply_jobs_allows_100_per_run():
    assert _limit("apply_jobs")["maximum"] == 100


def test_search_apply_limits_allow_100():
    assert _limit("search_jobs", "apply_limit")["maximum"] == 100
    assert _limit("global_search", "apply_limit")["maximum"] == 100


# A live send waits 45-90 s between mails, so 100 mails take 1-2 hours: far past the app's and Caddy's 300 s timeouts.
# Called from the app it must start a background run (log, queue, no HTTP timeout) instead of sending inline.
import core  # noqa: E402


def _live(monkeypatch):
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    spawned = []
    monkeypatch.setattr(core, "spawn", lambda kind, argv, *a, **k: spawned.append((kind, argv)) or {"run_id": "r1"})
    monkeypatch.setattr(core, "eligible_contacts", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent inline")))
    return spawned


def test_live_send_from_the_app_runs_in_the_background(monkeypatch):
    spawned = _live(monkeypatch)
    res = server.send_hr_emails({"limit": 100, "dry_run": False})
    assert res["run_id"] == "r1"
    assert spawned and spawned[0][0] == "task-send_hr_emails" and "toolrun.py" in str(spawned[0][1][1])


def test_live_send_inside_a_background_run_sends_inline(monkeypatch):
    spawned = _live(monkeypatch)
    monkeypatch.setenv("JOBHUB_RUN_ID", "task-send_hr_emails-1")
    monkeypatch.setattr(core, "eligible_contacts", lambda *a, **k: [])
    res = server.send_hr_emails({"limit": 100, "dry_run": False})
    assert not spawned and "no eligible contacts" in res["result"]


def test_two_email_runs_never_overlap():
    g = core._profile_groups("task-send_hr_emails")
    assert g and g & core._profile_groups("task-send_hr_emails")


def test_background_email_run_gets_enough_time(monkeypatch):
    # launcher.py kills a run after JOBHUB_RUN_TIMEOUT (default 2700 s); 100 mails at up to 90 s each need ~2.5 h
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    prof = core.load_profile()
    prof["hr_outreach"]["max_emails_per_day"] = 100  # the owner's cap; the run is sized by min(limit, remaining)
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    seen = {}
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, *a, **k: seen.update(env) or {"run_id": "r1"})
    server.send_hr_emails({"limit": 100, "dry_run": False})
    hi = core.load_profile()["hr_outreach"]["send_delay_sec"][1]
    assert int(seen["JOBHUB_RUN_TIMEOUT"]) >= 100 * hi


def test_inline_send_stops_when_the_send_window_closes(monkeypatch):
    import autopilot
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.setenv("JOBHUB_RUN_ID", "task-send_hr_emails-1")
    cts = [{"email": f"hr{i}@c{i}.example", "company": f"C{i}", "domain": f"c{i}.example", "confidence": "high"}
           for i in range(3)]
    monkeypatch.setattr(core, "eligible_contacts", lambda *a, **k: cts)
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda email: True)
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda p, to, *a, **k: sent.append(to))
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    checks = iter([True, True, False])  # open for the up-front check and the first mail, then it closes
    monkeypatch.setattr(autopilot, "in_send_window", lambda c, *a: next(checks, False))
    res = server.send_hr_emails({"limit": 3, "dry_run": False})
    assert sent == ["hr0@c0.example"]
    assert res["stopped"].startswith("send window closed")


def test_scheduled_bulk_email_run_gets_enough_time(monkeypatch):
    import scheduler
    seen = {}
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, *a, **k: seen.update(env) or {"run_id": "r1"})
    scheduler.run_alarm({"tasks": ["bulk_email"], "bulk_limit": 100})
    hi = core.load_profile()["hr_outreach"]["send_delay_sec"][1]
    assert int(seen["JOBHUB_RUN_TIMEOUT"]) >= 100 * hi


def test_background_run_is_limited_to_what_its_time_covers(monkeypatch):
    # the child recounts the daily remaining; if it waits past midnight it must not send more than the timeout covers
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    seen = {}
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: seen.update(args) or {"run_id": "r1"})
    cap = core.load_profile()["hr_outreach"]["max_emails_per_day"]
    server.send_hr_emails({"limit": 100, "dry_run": False})
    assert seen["limit"] == min(100, cap)
