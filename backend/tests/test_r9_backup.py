"""Tests for daily backup (R-02): online SQLite backup, retention, scheduler, hub_status."""
import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

import backup  # noqa: E402
import core  # noqa: E402
import scheduler  # noqa: E402
import server  # noqa: E402
import smart_memory  # noqa: E402


@pytest.fixture
def env_setup(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text(encoding="utf-8")
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "resume.pdf"))
    # The example profile is blank; the leak check needs values it could find.
    for blank, value in (('name: ""', 'name: "Rovena Quillstone"'), ('email: ""', 'email: "rovena.quillstone@example.com"')):
        assert blank in src
        src = src.replace(blank, value, 1)
    prof = tmp_path / "profile.yaml"
    prof.write_text(src, encoding="utf-8")
    (tmp_path / "resume.pdf").write_bytes(b"%PDF-1.4 test")
    monkeypatch.setenv("JOBHUB_PROFILE", str(prof))
    monkeypatch.setattr(core, "PROFILE_PATH", prof)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    (tmp_path / "secrets").mkdir()
    with core.db() as c:
        c.execute("INSERT INTO jobs(title, company, url) VALUES(?, ?, ?)", ("DevOps", "Acme", "https://example.com/1"))
        c.execute("INSERT INTO jobs(title, company, url) VALUES(?, ?, ?)", ("SRE", "Beta", "https://example.com/2"))
    return tmp_path


def test_make_backup_online_with_concurrent_writer_and_integrity(env_setup):
    dest_dir = env_setup / "backups"
    smart_dir = smart_memory.store_dir()
    smart_dir.mkdir(parents=True, exist_ok=True)
    (smart_dir / "meta.json").write_text('{"ok": true}', encoding="utf-8")

    stop = threading.Event()
    errors = []

    def writer():
        i = 0
        while not stop.is_set():
            try:
                with core.db() as c:
                    c.execute(
                        "INSERT INTO jobs(title, company, url) VALUES(?, ?, ?)",
                        (f"Role-{i}", "WriterCo", f"https://example.com/w/{i}"),
                    )
                i += 1
                time.sleep(0.005)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                break

    t = threading.Thread(target=writer, daemon=True)
    t.start()
    time.sleep(0.02)
    res = backup.make_backup(dest_dir=dest_dir, keep=7)
    stop.set()
    t.join(timeout=2)

    assert not errors
    assert res["ok"] is True
    assert res["integrity"] == "ok"
    assert res["size_bytes"] > 0
    assert not res["error"]

    db_copies = list(dest_dir.glob("hub-*.db"))
    assert len(db_copies) == 1
    assert list(dest_dir.glob("profile-*.yaml"))
    assert list(dest_dir.glob("smart-*"))

    conn = sqlite3.connect(db_copies[0])
    try:
        chk = conn.execute("PRAGMA integrity_check").fetchone()[0]
        copy_count = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    finally:
        conn.close()
    assert chk == "ok"
    assert copy_count >= 2

    last = core.kv_get("backup:last")
    assert last["ok"] is True
    assert last["integrity"] == "ok"
    assert last["size_bytes"] == res["size_bytes"]
    # Never store profile values in backup:last
    prof_data = core.load_profile()
    serialized = json.dumps(last)
    assert prof_data["applicant"]["name"] not in serialized
    assert prof_data["applicant"]["email"] not in serialized


def test_make_backup_skips_missing_smart_store(env_setup):
    dest_dir = env_setup / "backups"
    assert not smart_memory.store_dir().exists()
    res = backup.make_backup(dest_dir=dest_dir, keep=7)
    assert res["ok"] is True
    assert list(dest_dir.glob("hub-*.db"))
    assert list(dest_dir.glob("profile-*.yaml"))
    assert not list(dest_dir.glob("smart-*"))


def test_make_backup_retention_and_preserves_unrelated_files(env_setup, monkeypatch):
    dest_dir = env_setup / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    unrelated_txt = dest_dir / "notes.txt"
    unrelated_db = dest_dir / "manual.db"
    unrelated_txt.write_text("keep me", encoding="utf-8")
    unrelated_db.write_bytes(b"sqlite-unrelated")

    stamps = [
        datetime(2026, 12, 10, 3, 30, 0),
        datetime(2026, 12, 11, 3, 30, 0),
        datetime(2026, 12, 12, 3, 30, 0),
        datetime(2026, 12, 13, 3, 30, 0),
        datetime(2026, 12, 14, 3, 30, 0),
    ]
    idx = {"i": 0}

    def fake_now():
        val = stamps[idx["i"]]
        idx["i"] += 1
        return val

    monkeypatch.setattr(backup, "_now", fake_now)
    for _ in stamps:
        res = backup.make_backup(dest_dir=dest_dir, keep=3)
        assert res["ok"] is True

    remaining_dbs = sorted(p.name for p in dest_dir.glob("hub-*.db"))
    assert remaining_dbs == [
        "hub-20261212-033000.db",
        "hub-20261213-033000.db",
        "hub-20261214-033000.db",
    ]
    remaining_profiles = sorted(p.name for p in dest_dir.glob("profile-*.yaml"))
    assert remaining_profiles == [
        "profile-20261212-033000.yaml",
        "profile-20261213-033000.yaml",
        "profile-20261214-033000.yaml",
    ]
    assert unrelated_txt.exists()
    assert unrelated_db.exists()


def test_scheduler_runs_backup_once_per_day_and_swallows_error(env_setup, monkeypatch):
    calls = []
    monkeypatch.setattr(backup, "make_backup", lambda *a, **kw: calls.append(1) or {"ok": True, "size_bytes": 10})

    # Before 03:30 -> does not run
    out_early = scheduler.tick(datetime(2026, 12, 16, 3, 29, 0))
    assert "backup" not in out_early
    assert len(calls) == 0

    # At 03:30 -> runs once
    out_due = scheduler.tick(datetime(2026, 12, 16, 3, 30, 0))
    assert "backup" in out_due
    assert len(calls) == 1

    # Later same day -> does not run again
    out_again = scheduler.tick(datetime(2026, 12, 16, 3, 35, 0))
    assert "backup" not in out_again
    assert len(calls) == 1

    # Next day at 03:30, if make_backup raises -> logged & recorded, never raised into loop
    def boom(*a, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(backup, "make_backup", boom)
    out_err = scheduler.tick(datetime(2026, 12, 17, 3, 30, 0))
    assert "backup" in out_err
    assert out_err["backup"]["ok"] is False
    assert "disk full" in out_err["backup"]["error"]
    assert core.kv_get("backup:last")["ok"] is False


def test_hub_status_includes_backup(env_setup):
    backup.make_backup(dest_dir=env_setup / "backups", keep=7)
    st = server.hub_status({})
    assert "backup" in st
    assert st["backup"]["ok"] is True


# ---------------------------------------------------------------- OpenQodex finding: a failed backup leaves no files
@pytest.mark.parametrize("failing_step", ["profile", "smart"])
def test_failed_backup_removes_its_own_partial_files_and_keeps_older_sets(env_setup, monkeypatch, failing_step):
    dest_dir = env_setup / "backups"
    smart_dir = smart_memory.store_dir()
    smart_dir.mkdir(parents=True, exist_ok=True)
    (smart_dir / "meta.json").write_text('{"ok": true}', encoding="utf-8")

    monkeypatch.setattr(backup, "_now", lambda: datetime(2026, 12, 10, 3, 30, 0))
    assert backup.make_backup(dest_dir=dest_dir, keep=7)["ok"] is True
    older = sorted(p.name for p in dest_dir.iterdir())
    assert "hub-20261210-033000.db" in older

    def boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_now", lambda: datetime(2026, 12, 11, 3, 30, 0))
    monkeypatch.setattr(backup.shutil, "copy2" if failing_step == "profile" else "copytree", boom)
    res = backup.make_backup(dest_dir=dest_dir, keep=7)

    assert res["ok"] is False and "disk full" in res["error"]
    # The failed stamp left nothing behind, so it cannot displace a good set from the keep=7 window.
    assert sorted(p.name for p in dest_dir.iterdir()) == older
    assert core.kv_get("backup:last")["ok"] is False


def test_failed_backup_keeps_a_complete_set_with_the_same_stamp(env_setup, monkeypatch):
    dest_dir = env_setup / "backups"
    monkeypatch.setattr(backup, "_now", lambda: datetime(2026, 12, 10, 3, 30, 0))
    assert backup.make_backup(dest_dir=dest_dir, keep=7)["ok"] is True
    before = sorted(p.name for p in dest_dir.iterdir())

    monkeypatch.setattr(backup.shutil, "copy2", lambda *a, **kw: (_ for _ in ()).throw(OSError("disk full")))
    assert backup.make_backup(dest_dir=dest_dir, keep=7)["ok"] is False  # same second, same file names
    # Files that existed before this attempt are not this attempt's partial output.
    assert sorted(p.name for p in dest_dir.iterdir()) == before
