"""Tests for cross-process profile.yaml locking and atomic unique temp writes."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

import core
import profile_promote


HUB_DIR = str(Path(__file__).resolve().parent.parent / "hub")


def _base_profile() -> dict:
    return {
        "applicant": {"name": "Test User", "email": "test@example.com"},
        "compensation": {"current_ctc_inr": 1000000, "notice_period_days": 15},
        "screening": {},
        "search": {},
        "limits": {},
        "hr_outreach": {},
        "safety": {"confirmed_by_user": False},
        "smart_answers": {"enabled": False},
    }


def test_two_processes_promote_concurrently_preserve_both_changes(tmp_path):
    """Two separate Python processes promote different answers at the same time; both survive."""
    prof_path = tmp_path / "profile.yaml"
    prof_path.write_text(yaml.safe_dump(_base_profile(), sort_keys=False), encoding="utf-8")

    # Synchronization file so both processes start their promotion loops together.
    go_file = tmp_path / "go.flag"

    script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {HUB_DIR!r})\n"
        "import core, profile_promote\n"
        f"core.PROFILE_PATH = Path({str(prof_path)!r})\n"
        "go = Path(sys.argv[1])\n"
        "while not go.exists():\n"
        "    time.sleep(0.01)\n"
        "pairs = eval(sys.argv[2])\n"
        "for q, a in pairs:\n"
        "    assert profile_promote.promote_to_profile(q, a) is not None\n"
    )

    pairs_a = [
        ("Years of experience with Python", "5"),
        ("Years of experience with Go", "3"),
        ("Years of experience with Rust", "2"),
        ("Years of experience with SQL", "4"),
    ]
    pairs_b = [
        ("Notice period (days)", "45"),
        ("Are you willing to relocate?", "Yes"),
        ("Authorized to work in Japan?", "No"),
        ("Proficiency in French", "Basic"),
    ]

    env = os.environ.copy()
    env["JOBHUB_PROFILE"] = str(prof_path)

    p1 = subprocess.Popen(
        [sys.executable, "-c", script, str(go_file), repr(pairs_a)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-c", script, str(go_file), repr(pairs_b)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(0.15)
        go_file.write_text("go", encoding="utf-8")
        out1, err1 = p1.communicate(timeout=20)
        out2, err2 = p2.communicate(timeout=20)
    finally:
        for p in (p1, p2):
            if p.poll() is None:
                p.kill()

    assert p1.returncode == 0, f"p1 failed: {err1}"
    assert p2.returncode == 0, f"p2 failed: {err2}"

    saved = yaml.safe_load(prof_path.read_text(encoding="utf-8"))
    assert saved["screening"]["skill_years"] == {"python": 5, "go": 3, "rust": 2, "sql": 4}
    assert saved["compensation"]["notice_period_days"] == 45
    assert saved["screening"]["willing_to_relocate"] is True
    assert saved["applicant"]["work_authorization"] == {"Japan": "No"}
    assert saved["screening"]["languages"] == ["French (Basic)"]


def test_promotion_waits_for_lock_and_keeps_patch_edit(tmp_path, monkeypatch):
    """Promotion waits while core.profile_lock is held and keeps a PATCH-style edit made before it."""
    prof_path = tmp_path / "profile.yaml"
    prof_path.write_text(yaml.safe_dump(_base_profile(), sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", prof_path)

    lock_acquired = threading.Event()
    promote_result = {}

    def holder():
        with core.profile_lock(prof_path, timeout=5.0):
            lock_acquired.set()
            data = yaml.safe_load(prof_path.read_text(encoding="utf-8"))
            time.sleep(0.25)
            data["applicant"]["city"] = "Pune"
            prof_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    t = threading.Thread(target=holder)
    t.start()
    assert lock_acquired.wait(timeout=3.0)

    start = time.monotonic()
    promote_result["changes"] = profile_promote.promote_to_profile("Notice period (days)", "60")
    elapsed = time.monotonic() - start
    t.join(timeout=5.0)

    assert elapsed >= 0.2, f"promote_to_profile did not wait for lock (elapsed={elapsed:.3f}s)"
    assert promote_result["changes"] == {
        "compensation.notice_period_days": 60,
        "screening.notice_period_days": 60,
    }
    saved = yaml.safe_load(prof_path.read_text(encoding="utf-8"))
    assert saved["applicant"]["city"] == "Pune"
    assert saved["compensation"]["notice_period_days"] == 60


def test_profile_lock_times_out_when_held_by_another_process(tmp_path):
    """core.profile_lock raises TimeoutError with a clear message when another process holds it."""
    prof_path = tmp_path / "profile.yaml"
    prof_path.write_text(yaml.safe_dump(_base_profile(), sort_keys=False), encoding="utf-8")

    held_flag = tmp_path / "held.flag"
    release_flag = tmp_path / "release.flag"

    script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {HUB_DIR!r})\n"
        "import core\n"
        f"with core.profile_lock(Path({str(prof_path)!r}), timeout=5.0):\n"
        f"    Path({str(held_flag)!r}).write_text('1', encoding='utf-8')\n"
        f"    while not Path({str(release_flag)!r}).exists():\n"
        "        time.sleep(0.02)\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 10.0
        while not held_flag.exists():
            if proc.poll() is not None:
                _, err = proc.communicate(timeout=5)
                raise AssertionError(f"child exited early ({proc.returncode}): {err}")
            assert time.monotonic() < deadline, "child process never acquired lock"
            time.sleep(0.02)

        with pytest.raises(TimeoutError, match="profile lock"):
            with core.profile_lock(prof_path, timeout=0.15):
                pass
    finally:
        release_flag.write_text("1", encoding="utf-8")
        proc.communicate(timeout=5)


def test_promote_write_uses_unique_temp_file_per_write(tmp_path, monkeypatch):
    """Each _write_profile call uses a distinct temporary filename in the same folder and os.replace."""
    prof_path = tmp_path / "profile.yaml"
    prof_path.write_text(yaml.safe_dump(_base_profile(), sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", prof_path)

    seen_temps: list[Path] = []
    real_replace = os.replace

    def spy_replace(src, dst):
        seen_temps.append(Path(src))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)

    assert profile_promote.promote_to_profile("Notice period (days)", "30") is not None
    assert profile_promote.promote_to_profile("Years of experience with Python", "4") is not None

    assert len(seen_temps) == 2
    assert seen_temps[0] != seen_temps[1]
    for tmp in seen_temps:
        assert tmp.parent == prof_path.parent
        assert tmp.name != "profile.promote.tmp"
        assert not tmp.exists()
