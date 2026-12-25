"""Build 45 load-control and pause fixes (B2, B3, B4)."""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import autopilot
import core
import scheduler
import server

PASS = [sys.executable, "-c", "pass"]


def _fake_running(monkeypatch, running: set):
    real = core.run_status
    real_exit = core._has_exit_file

    def fake(rid, tail=1):
        r = real(rid, tail)
        if r.get("queued") or "error" in r:
            return r
        r["running"] = rid in running
        return r

    def fake_exit(log_path):
        return False if Path(str(log_path)).stem in running else real_exit(log_path)

    monkeypatch.setattr(core, "run_status", fake)
    monkeypatch.setattr(core, "_has_exit_file", fake_exit)


@pytest.fixture
def prof(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text(encoding="utf-8")
    src = src.replace("/app/data/resume.pdf", str(resume))
    f = tmp_path / "profile.yaml"
    f.write_text(src, encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", f)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    return core.load_profile()


def _insert_queued(rid: str, kind: str, *, dry_run: int = 1, queued_at: str, env: dict | None = None, args: dict | None = None):
    with core.db() as c:
        c.execute(
            "INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (rid, kind, json.dumps(PASS), str(core.ROOT), json.dumps(env or {}), dry_run,
             json.dumps(args or {}), "", queued_at),
        )


def _set_pause(platform: str, *, at: str, blocked_until: str, reason: str):
    with core.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO platform_state(platform,blocked_until,reason,at) VALUES(?,?,?,?)",
            (platform, blocked_until, reason, at),
        )


# ---------------------------------------------------------------- B2: pause applies to queued runs
@pytest.mark.parametrize("kind,platform,label", [
    ("apply-naukri", "naukri", "Naukri"),
    ("apply-linkedin", "linkedin", "LinkedIn"),
    ("naukri-resume", "naukri", "Naukri"),
])
@pytest.mark.parametrize("dry_run", [0, 1])
def test_b2_pause_after_queue_stops_queued_run(monkeypatch, prof, kind, platform, label, dry_run):
    monkeypatch.setattr(core, "live_apply_allowed", lambda p: (True, ""))
    monkeypatch.setattr(core, "apply_limits", lambda p: (10, 10))
    now = datetime.now().astimezone()
    queued_at = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
    paused_at = (now - timedelta(minutes=2)).isoformat(timespec="seconds")
    until = (now + timedelta(hours=2)).replace(microsecond=0)
    expected_reason = f"{label} is paused until {until.strftime('%H:%M')}; this run did not start"

    rid = f"{kind}-queued-test-{dry_run}"
    _insert_queued(rid, kind, dry_run=dry_run, queued_at=queued_at)
    _set_pause(platform, at=paused_at, blocked_until=until.replace(tzinfo=None).isoformat(),
               reason=f"{label} human_check not answered")

    launched = []
    monkeypatch.setattr(core, "_launch", lambda *a, **k: launched.append(a[0]))

    started = core.dispatch_queue()
    assert started == []
    assert launched == []
    assert core.queue_position(rid) == 0

    with core.db() as c:
        row = c.execute("SELECT id, pid, log FROM runs WHERE id=?", (rid,)).fetchone()
    assert row is not None and row["pid"] == 0
    assert Path(row["log"]).read_text(encoding="utf-8").strip() == expected_reason
    assert Path(str(row["log"]) + ".exit").exists()
    # A pause is a stop, not an error: the app must not count it as a failed task.
    assert core.run_status(rid)["state"] == "cancelled"


def test_b2_spawn_reports_not_started_when_pause_matches_queued_at(monkeypatch, prof):
    now = datetime.now().astimezone()
    future_at = (now + timedelta(seconds=30)).isoformat(timespec="seconds")
    until = (now + timedelta(hours=2)).replace(microsecond=0)
    expected_reason = f"Naukri is paused until {until.strftime('%H:%M')}; this run did not start"

    _set_pause("naukri", at=future_at, blocked_until=until.replace(tzinfo=None).isoformat(),
               reason="Naukri human_check not answered")

    launched = []
    monkeypatch.setattr(core, "_launch", lambda *a, **k: launched.append(a[0]))

    resp = core.spawn("apply-naukri", PASS, core.ROOT, {}, True, {})
    assert launched == []
    assert resp.get("not_started") is True
    assert resp.get("state") == "cancelled"
    assert resp.get("reason") == expected_reason


def test_b2_run_queued_after_pause_began_still_starts(monkeypatch, prof):
    now = datetime.now().astimezone()
    paused_at = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
    until = (now + timedelta(hours=2)).replace(microsecond=0)
    _set_pause("naukri", at=paused_at, blocked_until=until.replace(tzinfo=None).isoformat(),
               reason="Naukri human_check not answered")

    resp = core.spawn("apply-naukri", PASS, core.ROOT, {}, True, {"ignore_cooldown": True})
    assert resp.get("not_started") is not True
    assert resp.get("run_id")


def test_b2_expired_pause_allows_queued_run_to_start(monkeypatch, prof):
    now = datetime.now().astimezone()
    queued_at = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
    paused_at = (now - timedelta(minutes=5)).isoformat(timespec="seconds")
    until = (now - timedelta(minutes=1)).replace(microsecond=0)
    rid = "apply-naukri-expired-pause"
    _insert_queued(rid, "apply-naukri", dry_run=1, queued_at=queued_at)
    _set_pause("naukri", at=paused_at, blocked_until=until.replace(tzinfo=None).isoformat(),
               reason="Naukri human_check not answered")

    started = core.dispatch_queue()
    assert started == [rid]


def test_b2_unrelated_run_starts_during_naukri_pause(monkeypatch, prof):
    now = datetime.now().astimezone()
    queued_at = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
    paused_at = (now - timedelta(minutes=2)).isoformat(timespec="seconds")
    until = (now + timedelta(hours=2)).replace(microsecond=0)
    _insert_queued("apply-linkedin-ok", "apply-linkedin", dry_run=1, queued_at=queued_at)
    _insert_queued("hr-pune-ok", "hr-pune", dry_run=1, queued_at=queued_at)
    _set_pause("naukri", at=paused_at, blocked_until=until.replace(tzinfo=None).isoformat(),
               reason="Naukri human_check not answered")

    started = core.dispatch_queue()
    assert "apply-linkedin-ok" in started
    assert "hr-pune-ok" in started


# ---------------------------------------------------------------- B3: no stacked alarm runs
def test_b3_run_alarm_dedupes_running_and_queued_including_hr_family_and_toolrun(monkeypatch, prof):
    running = set()
    _fake_running(monkeypatch, running)

    # Pre-populate active runs (hr-pune running stands in for the entire "hr-..." family)
    r_hr = core.spawn("hr-pune-maharashtra-india", PASS, core.ROOT, {}, True, {})
    r_email = core.spawn("autopilot-email", PASS, core.ROOT, {}, True, {})
    r_bulk = core.spawn("task-send_hr_emails", PASS, core.ROOT, {}, True, {})
    r_li = core.spawn("apply-linkedin", PASS, core.ROOT, {}, True, {})
    running.update({r_hr["run_id"], r_email["run_id"], r_bulk["run_id"], r_li["run_id"]})

    # Queue apply-naukri behind the running board apply-linkedin
    q_naukri = core.spawn("apply-naukri", PASS, core.ROOT, {}, True, {})
    assert q_naukri.get("queued") is True

    # Alarm handlers route through real core.spawn
    monkeypatch.setitem(server.HANDLERS, "find_hr_emails",
                        lambda a: core.spawn("hr-mumbai-maharashtra-india", PASS, core.ROOT, {}, True, a))
    monkeypatch.setitem(server.HANDLERS, "autopilot_run",
                        lambda a: core.spawn("autopilot-email", PASS, core.ROOT, {}, bool(a.get("dry_run", True)), a))
    monkeypatch.setitem(server.HANDLERS, "apply_jobs",
                        lambda a: core.spawn("apply-" + a["platform"], PASS, core.ROOT, {}, bool(a.get("dry_run", True)), a))

    with core.db() as c:
        before_runs = c.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        before_q = c.execute("SELECT COUNT(*) FROM run_queue").fetchone()[0]

    al = {
        "id": "al-b3",
        "tasks": ["find_emails", "send_emails", "bulk_email", "linkedin_apply", "naukri_apply"],
        "dry_run": True,
        "bulk_limit": 5,
    }
    res = scheduler.run_alarm(al)
    by_task = {item["task"]: item for item in res}

    assert by_task["find_emails"] == {"task": "find_emails", "run_id": r_hr["run_id"], "queued": False, "duplicate": True, "error": None}
    assert by_task["send_emails"] == {"task": "send_emails", "run_id": r_email["run_id"], "queued": False, "duplicate": True, "error": None}
    assert by_task["bulk_email"] == {"task": "bulk_email", "run_id": r_bulk["run_id"], "queued": False, "duplicate": True, "error": None}
    assert by_task["linkedin_apply"] == {"task": "linkedin_apply", "run_id": r_li["run_id"], "queued": False, "duplicate": True, "error": None}
    assert by_task["naukri_apply"] == {"task": "naukri_apply", "run_id": q_naukri["run_id"], "queued": True, "duplicate": True, "error": None}

    with core.db() as c:
        assert c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == before_runs
        assert c.execute("SELECT COUNT(*) FROM run_queue").fetchone()[0] == before_q


def test_b3_run_alarm_fresh_sets_duplicate_false_and_second_tap_dedupes(monkeypatch, prof):
    running = set()
    _fake_running(monkeypatch, running)
    monkeypatch.setitem(server.HANDLERS, "find_hr_emails",
                        lambda a: core.spawn("hr-pune", PASS, core.ROOT, {}, True, a))
    al = {"id": "al-twice", "tasks": ["find_emails", "bulk_email"], "dry_run": True, "bulk_limit": 5}

    first = scheduler.run_alarm(al)
    assert all(r["duplicate"] is False and r["run_id"] for r in first)
    running.update(r["run_id"] for r in first)

    second = scheduler.run_alarm(al)
    assert [r["run_id"] for r in second] == [r["run_id"] for r in first]
    assert all(r["duplicate"] is True and r["queued"] is False for r in second)


def test_b3_run_alarm_different_dry_run_is_not_duplicate(monkeypatch, prof):
    running = set()
    _fake_running(monkeypatch, running)
    first = core.spawn("apply-linkedin", PASS, core.ROOT, {}, True, {})
    running.add(first["run_id"])
    monkeypatch.setitem(server.HANDLERS, "apply_jobs",
                        lambda a: core.spawn("apply-" + a["platform"], PASS, core.ROOT, {}, bool(a["dry_run"]), a))

    res = scheduler.run_alarm({"id": "al-live", "tasks": ["linkedin_apply"], "dry_run": False, "bulk_limit": 5})
    assert res[0]["duplicate"] is False
    assert res[0]["run_id"] != first["run_id"]


def test_b3_finished_run_does_not_block_next_alarm(monkeypatch, prof):
    running = set()
    _fake_running(monkeypatch, running)
    first = core.spawn("hr-pune", PASS, core.ROOT, {}, True, {})
    Path(first["log"] + ".exit").write_text("0\n")
    monkeypatch.setitem(server.HANDLERS, "find_hr_emails",
                        lambda a: core.spawn("hr-pune", PASS, core.ROOT, {}, True, a))

    res = scheduler.run_alarm({"id": "al-after", "tasks": ["find_emails"], "dry_run": True, "bulk_limit": 5})
    assert res[0]["duplicate"] is False
    assert res[0]["run_id"] != first["run_id"]


def test_b3_manual_spawn_still_queues_duplicates(monkeypatch, prof):
    running = set()
    _fake_running(monkeypatch, running)
    first = core.spawn("apply-linkedin", PASS, core.ROOT, {}, True, {})
    running.add(first["run_id"])

    second = core.spawn("apply-linkedin", PASS, core.ROOT, {}, True, {})
    assert second.get("queued") is True
    assert not second.get("duplicate")
    assert second["run_id"] != first["run_id"]


def test_b3_alarm_never_skips_a_run_whose_tasks_are_already_reserved(monkeypatch, prof):
    # selected_apply reserves application_tasks for a new run id before it spawns. Returning another run's id here
    # would leave those jobs "queued" forever.
    running = set()
    _fake_running(monkeypatch, running)
    first = core.spawn("applications-selected", PASS, core.ROOT, {}, True, {})
    running.add(first["run_id"])

    token = core.dedupe_active_spawn.set(True)
    try:
        second = core.spawn("applications-selected", PASS, core.ROOT, {}, True, {})
    finally:
        core.dedupe_active_spawn.reset(token)

    assert not second.get("duplicate")
    assert second["run_id"] != first["run_id"]


# ---------------------------------------------------------------- B4: pause wording in hub_status
def test_b4_hub_status_formats_human_check_and_login_pause_reasons(monkeypatch, prof):
    fixed_now = datetime(2026, 12, 25, 10, 45, 0)

    class _FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now.replace(tzinfo=tz) if tz is not None else fixed_now

    monkeypatch.setattr(server, "datetime", _FakeDT)
    _set_pause("naukri", at="2026-12-25T10:00:00+05:30",
               blocked_until="2026-12-25T23:08:00",
               reason="Naukri human_check not answered")
    _set_pause("linkedin", at="2026-12-25T10:00:00+05:30",
               blocked_until="2026-12-26T09:15:00",
               reason="LinkedIn login not answered")
    _set_pause("naukri_search", at="2026-12-25T10:00:00+05:30",
               blocked_until="2026-12-25T16:00:00",
               reason="Naukri HTTP 403 Access Denied")

    monkeypatch.setattr(autopilot, "platform_blocked", lambda name: {
        "naukri": "Naukri human_check not answered",
        "linkedin": "LinkedIn login not answered",
        "naukri_search": "Naukri HTTP 403 Access Denied",
    }.get(name, ""))

    st = server.hub_status({})
    cooldowns = st["autopilot"]["cooldowns"]
    # The app already prints "Paused for Naukri:" before this text.
    assert cooldowns["naukri"] == "'Are you human?' check was not solved. Resumes 23:08 today"
    assert cooldowns["linkedin"] == "Sign-in was not finished. Resumes 09:15 tomorrow"
    assert cooldowns["naukri_search"] == "Naukri HTTP 403 Access Denied"

    # Stored reason must remain untouched for naukri_routes
    with core.db() as c:
        stored = c.execute("SELECT reason FROM platform_state WHERE platform='naukri'").fetchone()["reason"]
    assert stored == "Naukri human_check not answered"
