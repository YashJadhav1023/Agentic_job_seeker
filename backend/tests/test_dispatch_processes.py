"""Offline multiprocessing tests for dispatcher ownership and crash recovery."""
import json
import multiprocessing
import os
from pathlib import Path
import sys
import time

import pytest

import core


def _configure(db_path, runs_path):
    core.DB_PATH = Path(db_path)
    core.RUNS = Path(runs_path)
    core._INITIALIZED_DBS.clear()


def _competing_dispatcher(db_path, runs_path, limit, ready, results):
    _configure(db_path, runs_path)
    core.MAX_PARALLEL = limit
    core._alive = lambda *args: True

    def synthetic_launch(rid, kind, argv, cwd, env, dry, args):
        # Leave enough overlap to expose a missing cross-process claim. No
        # browser or task is executed: these rows model an occupied run slot.
        with core.db() as db:
            db.execute("INSERT INTO fixture_launches(id,owner) VALUES(?,?)", (rid, os.getpid()))
        time.sleep(0.12)
        with core.db() as db:
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                       (rid, kind, json.dumps(args), core.now_iso(), str(core.RUNS / f"{rid}.log"), os.getpid(), int(dry)))
        return {"run_id": rid}

    core._launch = synthetic_launch
    try:
        ready.wait(timeout=10)
        results.put(("ok", core.dispatch_queue()))
    except BaseException as exc:
        results.put(("error", f"{type(exc).__name__}: {exc}"))


def _hold_dispatcher(db_path, runs_path, ready):
    _configure(db_path, runs_path)
    with core._dispatcher_guard():
        ready.set()
        time.sleep(20)


@pytest.fixture(autouse=True)
def isolated_process_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_RUNS_DIR", str(core.RUNS))
    monkeypatch.setenv("JOBHUB_SECRETS_DIR", str(tmp_path / "empty-secrets"))
    monkeypatch.setenv("JOBHUB_PROFILE", str(core.ROOT / "profile.example.yaml"))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)


def _enqueue(kinds):
    with core.db() as db:
        db.execute("CREATE TABLE fixture_launches(id TEXT, owner INTEGER)")
        for number, kind in enumerate(kinds):
            db.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                       (f"fixture-{number}", kind, json.dumps([sys.executable, "-c", "pass"]), str(core.ROOT), "{}", 1, "{}", "", core.now_iso()))


def test_guard_waits_for_another_process_holding_a_new_lock_file():
    # Windows race seen in full runs: two dispatchers both found the lock file empty; the second one's first byte hit
    # the first one's byte-range lock and raised PermissionError instead of waiting for the lock.
    lock_path = core.DB_PATH.with_name(core.DB_PATH.name + ".dispatch.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_bytes(b"")
    with lock_path.open("a+b", buffering=0) as other:
        other.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(other.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with pytest.raises(TimeoutError):
                with core._dispatcher_guard(timeout=0.2):
                    pass
        finally:
            other.seek(0)
            if os.name == "nt":
                msvcrt.locking(other.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(other.fileno(), fcntl.LOCK_UN)


@pytest.mark.parametrize(("kinds", "limit", "launched"), [
    (["fixture-a", "fixture-b", "fixture-c"], 6, 3),
    (["fixture-a", "fixture-b", "fixture-c"], 1, 1),
    (["apply-naukri", "login-naukri", "apply-linkedin"], 6, 2),
])
def test_competing_dispatchers_respect_single_launch_capacity_and_profiles(kinds, limit, launched):
    _enqueue(kinds)
    context = multiprocessing.get_context("spawn")
    ready, results = context.Barrier(2), context.Queue()
    processes = [context.Process(target=_competing_dispatcher,
                                 args=(str(core.DB_PATH), str(core.RUNS), limit, ready, results)) for _ in range(2)]
    try:
        for process in processes:
            process.start()
        reports = [results.get(timeout=15) for _ in processes]
        for process in processes:
            process.join(timeout=5)
        assert all(process.exitcode == 0 for process in processes)
        assert all(report[0] == "ok" for report in reports), reports
        with core.db() as db:
            calls = [row[0] for row in db.execute("SELECT id FROM fixture_launches")]
            assert len(calls) == len(set(calls)) == launched
            assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == launched
            assert db.execute("SELECT count(*) FROM run_queue").fetchone()[0] == len(kinds) - launched
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
            process.join(timeout=5)
        results.close()


def test_dispatcher_wait_is_bounded_and_crashed_owner_releases_lock():
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    owner = context.Process(target=_hold_dispatcher, args=(str(core.DB_PATH), str(core.RUNS), ready))
    owner.start()
    try:
        assert ready.wait(timeout=10)
        start = time.monotonic()
        with pytest.raises(TimeoutError, match="dispatcher is busy"):
            with core._dispatcher_guard(timeout=0.15):
                pytest.fail("the other process still owns the dispatcher")
        assert time.monotonic() - start < 2
        owner.terminate()
        owner.join(timeout=5)
        assert not owner.is_alive()
        with core._dispatcher_guard(timeout=1):
            pass
    finally:
        if owner.is_alive():
            owner.terminate()
        owner.join(timeout=5)


def test_registered_run_left_in_queue_is_not_launched_again(monkeypatch):
    _enqueue(["fixture"])
    with core.db() as db:
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                   ("fixture-0", "fixture", "{}", core.now_iso(), str(core.RUNS / "registered.log"), 0, 1))
    monkeypatch.setattr(core, "_launch", lambda *args: pytest.fail("already registered run was launched twice"))
    assert core.dispatch_queue() == []
    assert core.queue_position("fixture-0") == 0
