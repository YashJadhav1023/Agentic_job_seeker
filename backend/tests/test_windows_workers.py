"""Exercise real local workers; no browsers, accounts, or network calls."""
import os
from pathlib import Path
import sys
import time

import pytest

import core


@pytest.mark.skipif(os.name != "nt", reason="Windows process-handle and tree-cancellation contract")
def test_status_polling_keeps_a_windows_worker_alive():
    result = core.spawn("worker-fixture", [sys.executable, "-u", "-c", "import time; print('started', flush=True); time.sleep(1); print('completed', flush=True)"],
                        core.ROOT, {}, True, {})
    observed_running = False
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = core.run_status(result["run_id"])
        observed_running |= state["running"]
        if not state["running"]:
            break
        time.sleep(0.05)
    assert observed_running
    assert state["state"] == "ok" and state["exit_code"] == 0
    assert "completed" in state["log_tail"]


@pytest.mark.skipif(os.name != "nt", reason="Windows process-handle and tree-cancellation contract")
def test_cancel_stops_the_windows_launcher_and_its_child():
    result = core.spawn("worker-cancel-fixture", [sys.executable, "-u", "-c", "import os,time; print(os.getpid(), flush=True); time.sleep(30)"],
                        core.ROOT, {}, True, {})
    log = Path(result["log"])
    deadline = time.monotonic() + 10
    child = None
    while time.monotonic() < deadline:
        lines = log.read_text().splitlines() if log.exists() else []
        if lines and lines[0].isdigit():
            child = int(lines[0])
            break
        time.sleep(0.05)
    assert child and core._alive(child)
    assert core.cancel_run(result["run_id"])["cancelled"]
    assert not core._alive(child)
    assert not core._alive(result["pid"])
    assert core.run_status(result["run_id"])["state"] == "cancelled"
