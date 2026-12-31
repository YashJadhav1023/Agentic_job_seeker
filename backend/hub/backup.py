"""Daily local backup for hub.db, profile.yaml, and the smart-answer store (R-02)."""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

import core
import smart_memory

_BACKUP_ITEM_RX = re.compile(
    r"^(?:hub-(\d{8}-\d{6})\.db|profile-(\d{8}-\d{6})\.yaml|smart-(\d{8}-\d{6}))$"
)


def _now() -> datetime:
    return datetime.now()


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _prune_old_sets(target_dir: Path, keep: int) -> None:
    keep_n = max(1, int(keep))
    matched: list[tuple[str, Path]] = []
    for entry in target_dir.iterdir():
        m = _BACKUP_ITEM_RX.match(entry.name)
        if not m:
            continue
        stamp = m.group(1) or m.group(2) or m.group(3)
        matched.append((stamp, entry))
    stamps = sorted({st for st, _ in matched}, reverse=True)
    stale = set(stamps[keep_n:])
    for st, entry in matched:
        if st not in stale:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


def _drop_typed_values(copy: sqlite3.Connection) -> None:
    """What the owner typed for one waiting form (a government id, a one-time code) is held for hours at most, so a copy that
    is kept for days must not hold it. After a restore he is simply asked again."""
    tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    copy.execute("PRAGMA secure_delete=ON")  # overwritten in the file, not only unlinked
    with copy:
        if "form_once" in tables:
            copy.execute("DELETE FROM form_once")
        if "attention" in tables and "value" in {r[1] for r in copy.execute("PRAGMA table_info(attention)")}:
            copy.execute("UPDATE attention SET value=NULL WHERE value IS NOT NULL")


def make_backup(dest_dir: Path | str | None = None, keep: int = 7) -> dict:
    """Create a consistent backup set of hub.db, profile.yaml, and smart_memory store."""
    now = _now()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    target_dir = Path(dest_dir) if dest_dir is not None else (Path(core.DB_PATH).parent / "backups")
    db_dest = target_dir / f"hub-{stamp}.db"
    prof_dest = target_dir / f"profile-{stamp}.yaml"
    smart_dest = target_dir / f"smart-{stamp}"
    # Files that were already there are not this attempt's output and must survive a failure.
    pre_existing = {p for p in (db_dest, prof_dest, smart_dest) if p.exists()}
    integrity = ""
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        src_conn = sqlite3.connect(core.DB_PATH, timeout=15.0)
        try:
            dst_conn = sqlite3.connect(db_dest)
            try:
                with dst_conn:
                    src_conn.backup(dst_conn)
                _drop_typed_values(dst_conn)
                row = dst_conn.execute("PRAGMA integrity_check").fetchone()
                integrity = str(row[0]) if row else ""
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        if integrity != "ok":
            raise RuntimeError(f"backup integrity_check failed: {integrity}")

        prof_src = Path(os.environ.get("JOBHUB_PROFILE") or core.PROFILE_PATH)
        if prof_src.exists():
            with core.profile_lock(prof_src):
                shutil.copy2(prof_src, prof_dest)

        with smart_memory._LOCK:
            sdir = smart_memory.store_dir()
            if sdir.exists():
                shutil.copytree(sdir, smart_dest, dirs_exist_ok=True)

        _prune_old_sets(target_dir, keep)
        total_bytes = _dir_size(db_dest) + _dir_size(prof_dest) + _dir_size(smart_dest)
        result = {
            "time": now.isoformat(timespec="seconds"),
            "ok": True,
            "size_bytes": total_bytes,
            "integrity": integrity,
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001
        # A failed set must leave nothing behind: partial files would count against the keep window and
        # look like a usable restore set.
        for leftover in (db_dest, prof_dest, smart_dest):
            if leftover in pre_existing:
                continue
            try:
                if leftover.is_dir():
                    shutil.rmtree(leftover, ignore_errors=True)
                else:
                    leftover.unlink(missing_ok=True)
            except OSError:
                pass
        result = {
            "time": now.isoformat(timespec="seconds"),
            "ok": False,
            "size_bytes": 0,
            "integrity": integrity,
            "error": f"{type(exc).__name__}: {exc}",
        }

    try:
        core.kv_set("backup:last", result)
    except Exception:  # noqa: BLE001
        pass
    return result
