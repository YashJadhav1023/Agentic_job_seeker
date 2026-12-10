"""Real synthetic workers: timeout/cancellation must stop owned descendants."""
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

import core


def alive(pid):
    if os.name == "nt":
        return core._windows_process(pid)[0]
    try:
        os.kill(pid, 0)
        stat = Path(f"/proc/{pid}/stat")
        return not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def wait_for(check, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.03)
    pytest.fail("synthetic process did not reach the expected state")


@pytest.fixture(autouse=True)
def isolated_worker_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_RUNS_DIR", str(core.RUNS))
    monkeypatch.setenv("JOBHUB_SECRETS_DIR", str(tmp_path / "empty-secrets"))
    monkeypatch.setenv("JOBHUB_PROFILE", str(core.ROOT / "profile.example.yaml"))
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)


def synthetic_tree(tmp_path, *, exits=False, nested_launcher=False):
    leaf = tmp_path / "leaf.py"
    leaf.write_text("import os,time\nfrom pathlib import Path\nPath(__file__).with_suffix('.pid').write_text(str(os.getpid()))\ntime.sleep(30)\n", encoding="utf-8")
    worker = tmp_path / "worker.py"
    launch = (f"[sys.executable, {str(core.ROOT / 'hub' / 'launcher.py')!r}, {str(tmp_path / 'nested.exit')!r}, sys.executable, {str(leaf)!r}]"
              if nested_launcher else f"[sys.executable, {str(leaf)!r}]")
    worker.write_text(
        "import os,subprocess,sys,time\nfrom pathlib import Path\n"
        "Path(__file__).with_suffix('.pid').write_text(str(os.getpid()))\n"
        f"child = subprocess.Popen({launch}, start_new_session=True, env={{**os.environ, 'JOBHUB_RUN_TIMEOUT':'30'}})\n"
        f"leaf = Path({str(leaf.with_suffix('.pid'))!r})\n"
        "deadline = time.monotonic() + 10\n"
        "while not leaf.exists() and time.monotonic() < deadline: time.sleep(0.02)\n"
        + ("sys.exit(7)\n" if exits else "time.sleep(30)\n"), encoding="utf-8")
    return worker, leaf


@pytest.mark.parametrize("nested_launcher", [False, True])
def test_timeout_stops_detached_descendants_before_completion(tmp_path, nested_launcher):
    worker, leaf = synthetic_tree(tmp_path, nested_launcher=nested_launcher)
    result = core.spawn("lifetime-timeout-fixture", [sys.executable, str(worker)], core.ROOT,
                        {"JOBHUB_RUN_TIMEOUT": "2"}, True, {})
    unrelated = None
    try:
        unrelated = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"], start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for(lambda: leaf.with_suffix(".pid").exists())
        pids = [int(path.with_suffix(".pid").read_text()) for path in (worker, leaf)]
        assert all(alive(pid) for pid in pids)
        exitfile = Path(result["log"] + ".exit")
        wait_for(exitfile.exists)
        assert exitfile.read_text().strip() == "124"
        assert all(not alive(pid) for pid in pids)
        assert unrelated.poll() is None  # Only descendants of this launcher are stopped.
        assert core.run_status(result["run_id"])["state"] == "failed"
    finally:
        core.cancel_run(result["run_id"])
        if unrelated is not None:
            unrelated.terminate()
            unrelated.wait(timeout=5)


def test_normal_exit_preserves_code_and_cleans_orphaned_child(tmp_path):
    worker, leaf = synthetic_tree(tmp_path, exits=True)
    result = core.spawn("lifetime-exit-fixture", [sys.executable, str(worker)], core.ROOT,
                        {"JOBHUB_RUN_TIMEOUT": "10"}, True, {})
    try:
        exitfile = Path(result["log"] + ".exit")
        wait_for(exitfile.exists)
        assert exitfile.read_text().strip() == "7"
        assert not alive(int(leaf.with_suffix(".pid").read_text()))
    finally:
        core.cancel_run(result["run_id"])


def test_cancel_stops_child_launcher_with_its_own_session(tmp_path):
    worker, leaf = synthetic_tree(tmp_path, nested_launcher=True)
    result = core.spawn("lifetime-cancel-fixture", [sys.executable, str(worker)], core.ROOT,
                        {"JOBHUB_RUN_TIMEOUT": "30"}, True, {})
    try:
        wait_for(lambda: leaf.with_suffix(".pid").exists())
        pids = [int(path.with_suffix(".pid").read_text()) for path in (worker, leaf)]
        assert core.cancel_run(result["run_id"])["cancelled"]
        wait_for(lambda: all(not alive(pid) for pid in pids))
        wait_for(lambda: core.run_status(result["run_id"])["state"] == "cancelled")
    finally:
        core.cancel_run(result["run_id"])


def test_register_failure_stops_the_started_launcher(tmp_path, monkeypatch):
    real_popen = core.subprocess.Popen
    created = []

    def capture(*args, **kwargs):
        proc = real_popen(*args, **kwargs)
        created.append(proc)
        return proc

    def failed_db():
        raise RuntimeError("synthetic registration failure")

    monkeypatch.setattr(core.subprocess, "Popen", capture)
    monkeypatch.setattr(core, "db", failed_db)
    with pytest.raises(RuntimeError, match="registration failure"):
        core._launch("unregistered-fixture", "fixture", [sys.executable, "-c", "import time;time.sleep(30)"],
                     core.ROOT, {}, True, {})
    assert len(created) == 1 and created[0].poll() is not None


def test_unavailable_pidfds_fall_back_only_for_matching_process_identity(monkeypatch):
    import errno
    from types import SimpleNamespace
    import launcher

    calls = []

    def unsupported(pid):
        raise OSError(errno.ENOSYS, "pidfds are not supported by this kernel")

    monkeypatch.setattr(launcher, "os", SimpleNamespace(pidfd_open=unsupported,
                        kill=lambda pid, sig: calls.append((pid, sig)), close=lambda fd: None))
    monkeypatch.setattr(launcher, "signal", SimpleNamespace(pidfd_send_signal=lambda *a: pytest.fail("no pidfd was opened")))
    tree = object.__new__(launcher._PosixTree)
    tree.linux = True
    tree.snapshot = lambda: {123: (1, "owned-start-time", "S")}
    tree.send(123, (1, "owned-start-time", "S"), 15)
    tree.send(123, (1, "reused-pid-start-time", "S"), 15)
    assert calls == [(123, 15)]
