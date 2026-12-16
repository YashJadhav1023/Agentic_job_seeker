"""Regression tests for Round 9 speed optimizations (WS1-speed)."""
from pathlib import Path

import core
import server


def _insert_finished_runs(n: int, *, kind: str = "autopilot") -> list[str]:
    ids = []
    core.RUNS.mkdir(parents=True, exist_ok=True)
    with core.db() as c:
        for i in range(n):
            rid = f"{kind}-fin-{i:05d}"
            log = core.RUNS / f"{rid}.log"
            log.write_text("line 1\nline 2\n", encoding="utf-8")
            Path(str(log) + ".exit").write_text("0\n", encoding="utf-8")
            c.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                (rid, kind, "{}", core.now_iso(), str(log), 0, 1),
            )
            ids.append(rid)
    return ids


def _insert_live_run(rid: str, kind: str = "career") -> str:
    core.RUNS.mkdir(parents=True, exist_ok=True)
    log = core.RUNS / f"{rid}.log"
    log.write_text("started\n", encoding="utf-8")
    with core.db() as c:
        c.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
            (rid, kind, "{}", core.now_iso(), str(log), 12345, 1),
        )
    return rid


def test_running_runs_skips_finished_runs_and_returns_live(monkeypatch):
    _insert_finished_runs(2000)
    live_id = _insert_live_run("career-live-00001", kind="career")

    calls = []
    real_run_status = core.run_status

    def counted_run_status(rid, tail=40):
        calls.append(rid)
        if rid == live_id:
            return {"run_id": rid, "kind": "career", "running": True, "state": "running"}
        return real_run_status(rid, tail)

    monkeypatch.setattr(core, "run_status", counted_run_status)

    result = core.running_runs()
    assert result == [live_id]
    assert len(calls) <= 2


def test_running_conflict_skips_finished_runs(monkeypatch):
    _insert_finished_runs(100, kind="apply-naukri")
    live_id = _insert_live_run("apply-naukri-live", kind="apply-naukri")

    calls = []

    def counted_run_status(rid, tail=40):
        calls.append(rid)
        return {"run_id": rid, "kind": "apply-naukri", "running": rid == live_id}

    monkeypatch.setattr(core, "run_status", counted_run_status)

    assert core.running_conflict("apply-naukri") == live_id
    assert calls == [live_id]


def test_queue_state_mixed_fixture(monkeypatch):
    _insert_finished_runs(50, kind="autopilot")
    live_1 = _insert_live_run("career-live-1", kind="career")
    live_2 = _insert_live_run("hr-pune-live-2", kind="hr-pune")
    with core.db() as c:
        c.execute(
            "INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
            ("hr-delhi-q1", "hr-delhi", "[]", ".", "{}", 1, "{}", "", core.now_iso()),
        )

    calls = []

    def fake_run_status(rid, tail=40):
        calls.append(rid)
        return {"run_id": rid, "running": rid in (live_1, live_2), "state": "running"}

    monkeypatch.setattr(core, "run_status", fake_run_status)
    monkeypatch.setattr(core, "dispatch_queue", lambda: [])

    state = core.queue_state()
    assert state["max_parallel"] == core.MAX_PARALLEL
    assert sorted(r["run_id"] for r in state["running"]) == sorted([live_1, live_2])
    assert [q["run_id"] for q in state["queued"]] == ["hr-delhi-q1"]
    assert state["queued"][0]["position"] == 1
    assert state["queued"][0]["dry_run"] is True
    assert set(calls) == {live_1, live_2}


def test_run_status_large_log_tail_and_single_db_open(monkeypatch):
    core.RUNS.mkdir(parents=True, exist_ok=True)
    rid = "autopilot-biglog-1"
    log = core.RUNS / f"{rid}.log"
    lines = [f"log line {i:05d} " + ("x" * 80) for i in range(2500)]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path(str(log) + ".exit").write_text("0\n", encoding="utf-8")
    with core.db() as c:
        c.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
            (rid, "autopilot", "{}", core.now_iso(), str(log), 0, 1),
        )

    db_opens = 0
    real_db = core.db

    def counted_db():
        nonlocal db_opens
        db_opens += 1
        return real_db()

    monkeypatch.setattr(core, "db", counted_db)

    st_1 = core.run_status(rid, tail=1)
    assert db_opens == 1
    assert st_1["log_tail"] == lines[-1:]
    assert st_1["state"] == "ok"
    assert st_1["running"] is False

    db_opens = 0
    st_40 = core.run_status(rid, tail=40)
    assert db_opens == 1
    assert st_40["log_tail"] == lines[-40:]

    db_opens = 0
    st_0 = core.run_status(rid, tail=0)
    assert db_opens == 1
    assert st_0["log_tail"] == []


def test_hub_status_scans_running_runs_once_and_keeps_fields(monkeypatch):
    _insert_finished_runs(25, kind="autopilot")
    live_id = _insert_live_run("career-live-hub", kind="career")

    run_status_calls = []

    def fake_run_status(rid, tail=40):
        run_status_calls.append(rid)
        return {"run_id": rid, "running": rid == live_id, "state": "running"}

    monkeypatch.setattr(core, "run_status", fake_run_status)
    monkeypatch.setattr(core, "dispatch_queue", lambda: [])

    scan_calls = 0
    real_running_runs = core.running_runs

    def counted_running_runs():
        nonlocal scan_calls
        scan_calls += 1
        return real_running_runs()

    monkeypatch.setattr(core, "running_runs", counted_running_runs)

    res = server.hub_status({})
    assert scan_calls <= 1
    assert run_status_calls == [live_id]
    expected_keys = {
        "candidate",
        "target_ctc",
        "locations",
        "keywords",
        "dry_run_default",
        "real_actions_allowed",
        "real_actions_blocked_reason",
        "missing_profile_fields",
        "credentials",
        "key_cooldowns",
        "resume",
        "llm",
        "scheduler",
        "backup",
        "send_window",
        "runs",
        "login_sessions_saved",
        "chromium_installed",
        "chromium_error",
        "autopilot",
        "today",
        "commit",
    }
    assert expected_keys.issubset(res.keys())
    assert res["runs"]["running"] == [live_id]
    assert res["runs"]["max_parallel"] == core.MAX_PARALLEL
    assert res["runs"]["queued"] == []
