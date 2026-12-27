"""Run queue capacity, browser-profile serialization and Linux lock recovery."""
import os
import sys
from pathlib import Path

import pytest

import core

PASS = [sys.executable, "-c", "pass"]


def _spawn(kind):
    return core.spawn(kind, PASS, core.ROOT, {}, True, {})


def _fake_running(monkeypatch, running: set):
    """Pretend the runs whose ids are in `running` are still executing; everything else has finished."""
    real = core.run_status
    real_exit = core._has_exit_file

    def fake(rid, tail=1):
        r = real(rid, tail)
        if r.get("queued"):
            return r
        if "error" in r:
            return r
        r["running"] = rid in running
        return r

    def fake_exit(log_path):
        # The "running" runs of these tests are real `python -c pass` children that already exited and left an
        # exit file; the fixture pretends they are still executing, so the exit-file shortcut must not hide them.
        return False if Path(str(log_path)).stem in running else real_exit(log_path)

    monkeypatch.setattr(core, "run_status", fake)
    monkeypatch.setattr(core, "_has_exit_file", fake_exit)


def test_default_limit_is_eight():
    assert core.MAX_PARALLEL == 8


def test_queue_snapshot_counts_a_running_id_once_and_renumbers_waiters(monkeypatch):
    monkeypatch.setattr(core, "dispatch_queue", lambda: None)
    monkeypatch.setattr(core, "_skip_exited_row", lambda row: False)
    monkeypatch.setattr(core, "run_status", lambda *a: {"running": True})
    with core.db() as db:
        db.execute("INSERT INTO runs(id,kind,pid,log,started) VALUES('one','career',1,'test','now')")
        for rid in ("one", "two"):
            db.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) "
                       "VALUES(?,'career','[]','.','{}',1,'{}','','now')", (rid,))
    snapshot = core.queue_state()
    assert [r["run_id"] for r in snapshot["running"]] == ["one"]
    assert [(q["run_id"], q["position"]) for q in snapshot["queued"]] == [("two", 1)]


def test_ninth_and_tenth_run_wait_in_fifo_order(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    ids = []
    for kind in ("career", "hr-pune", "verify", "hr-chennai", "hr-kolkata", "hr-hyderabad", "hr-goa", "hr-jaipur"):
        r = _spawn(kind)
        assert "queued" not in r
        running.add(r["run_id"])
        ids.append(r["run_id"])
    seventh, eighth = _spawn("hr-mumbai"), _spawn("hr-delhi")  # the 9th and 10th run
    assert seventh["queued"] and seventh["position"] == 1
    assert eighth["queued"] and eighth["position"] == 2
    assert core.run_status(seventh["run_id"])["state"] == "queued"

    # nothing free yet: nothing starts
    assert core.dispatch_queue() == []
    # one run finishes -> exactly the oldest queued run starts
    running.discard(ids[0])
    assert core.dispatch_queue() == [seventh["run_id"]]
    running.add(seventh["run_id"])
    assert core.queue_position(eighth["run_id"]) == 1
    # two finish -> the last one starts
    running.discard(ids[1])
    assert core.dispatch_queue() == [eighth["run_id"]]


def test_queue_state_lists_running_and_waiting(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    for kind in ("career", "hr-pune", "verify", "hr-chennai", "hr-kolkata", "hr-hyderabad", "hr-goa", "hr-jaipur"):
        running.add(_spawn(kind)["run_id"])
    waiting = _spawn("hr-mumbai")
    st = core.queue_state()
    assert st["max_parallel"] == 8
    assert len(st["running"]) == 8
    assert [q["run_id"] for q in st["queued"]] == [waiting["run_id"]]


def test_cancel_removes_a_queued_run(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    for kind in ("career", "hr-pune", "verify", "hr-chennai", "hr-kolkata", "hr-hyderabad", "hr-goa", "hr-jaipur"):
        running.add(_spawn(kind)["run_id"])
    waiting = _spawn("hr-mumbai")
    assert core.cancel_run(waiting["run_id"])["cancelled"] is True
    assert core.queue_position(waiting["run_id"]) == 0
    assert "error" in core.run_status(waiting["run_id"])


def test_same_browser_profile_waits_but_unrelated_run_goes_ahead(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    first = _spawn("apply-naukri")
    running.add(first["run_id"])
    same = _spawn("apply-naukri")            # shares the Naukri profile
    other = _spawn("apply-indeed")           # different profile, free slot
    assert same["queued"] is True
    assert "queued" not in other


def test_child_of_a_running_parent_is_not_blocked_by_it(monkeypatch):
    """The autopilot starts the platform bots itself and waits for them; it must not block its own child."""
    running = set()
    _fake_running(monkeypatch, running)
    parent = _spawn("autopilot")
    running.add(parent["run_id"])
    monkeypatch.setenv("JOBHUB_RUN_ID", parent["run_id"])
    child = _spawn("apply-naukri")
    assert "queued" not in child, child
    monkeypatch.delenv("JOBHUB_RUN_ID")
    stranger = _spawn("apply-naukri")        # not started by the autopilot -> still waits for it
    assert stranger["queued"] is True


@pytest.mark.skipif(os.name != "posix" or not Path("/proc").is_dir(), reason="Linux /proc browser-lock recovery")
def test_stale_browser_locks_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    prof = tmp_path / ".profiles" / "linkedin"
    prof.mkdir(parents=True)
    os.symlink("old-container-host-1868", prof / "SingletonLock")
    os.symlink("12345", prof / "SingletonCookie")
    keep = prof / "Cookies"
    keep.write_text("session")
    cleared = core.clear_stale_browser_locks()
    assert len(cleared) == 2
    assert not os.path.lexists(prof / "SingletonLock")
    assert keep.exists()


@pytest.mark.skipif(os.name != "posix" or not Path("/proc").is_dir(), reason="Linux /proc browser-lock recovery")
def test_locks_of_a_running_browser_are_kept(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setattr(core, "ROOT", tmp_path)
    prof = tmp_path / ".profiles" / "naukri"
    prof.mkdir(parents=True)
    os.symlink("host-1", prof / "SingletonLock")
    p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(20)", f"--user-data-dir={prof}"])
    try:
        assert core.clear_stale_browser_locks() == []
        assert os.path.lexists(prof / "SingletonLock")
    finally:
        p.kill()
        p.wait()


def test_career_apply_waits_for_autopilot_browser_profile(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    ap = _spawn("autopilot")
    running.add(ap["run_id"])
    ca = _spawn("career-apply")
    assert ca["queued"] is True


def test_parent_child_passes_older_outsider_but_waits_for_running_sibling(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    parent = _spawn("autopilot")
    running.add(parent["run_id"])
    outsider = _spawn("apply-naukri")
    assert outsider["queued"]

    monkeypatch.setenv("JOBHUB_RUN_ID", parent["run_id"])
    first_child = _spawn("apply-naukri")
    assert "queued" not in first_child
    running.add(first_child["run_id"])
    second_child = _spawn("apply-naukri")
    assert second_child["queued"]
    assert core.dispatch_queue() == []

    running.remove(first_child["run_id"])
    assert core.dispatch_queue() == [second_child["run_id"]]
    assert core.queue_position(outsider["run_id"]) == 1


def test_pending_run_remains_visible_during_launch(monkeypatch):
    launch = core._launch
    observed = []

    def checked_launch(rid, *args):
        observed.append(core.run_status(rid)["state"])
        return launch(rid, *args)

    monkeypatch.setattr(core, "_launch", checked_launch)
    result = _spawn("queue-visibility-fixture")
    assert observed == ["queued"]
    assert core.queue_position(result["run_id"]) == 0


def test_old_active_browser_is_not_hidden_by_finished_run_history(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    old = _spawn("apply-naukri")
    running.add(old["run_id"])
    with core.db() as db:
        for number in range(60):
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                       (f"finished-{number}", "fixture", "{}", "9999-01-01", str(core.RUNS / f"finished-{number}"), 0, 1))
    assert core.running_conflict("login-naukri") == old["run_id"]
    assert core.running_runs() == [old["run_id"]]
    assert _spawn("apply-naukri")["queued"]


def test_child_uses_waiting_parent_slot_at_capacity_one(monkeypatch):
    monkeypatch.setattr(core, "MAX_PARALLEL", 1)
    running = set()
    _fake_running(monkeypatch, running)
    parent = _spawn("autopilot")
    running.add(parent["run_id"])
    outsider = _spawn("apply-naukri")
    assert outsider["queued"]
    monkeypatch.setenv("JOBHUB_RUN_ID", parent["run_id"])
    child = _spawn("apply-naukri")
    assert "queued" not in child
    running.add(child["run_id"])
    sibling = _spawn("apply-linkedin")
    assert sibling["queued"]  # Borrowing a slot does not create more worker capacity.
    running.remove(child["run_id"])
    assert core.dispatch_queue() == [sibling["run_id"]]
    assert core.queue_position(outsider["run_id"]) == 1

