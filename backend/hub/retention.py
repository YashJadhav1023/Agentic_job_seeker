"""Deletes old run logs and form screenshots. Database rows are never deleted.

Kept whatever the age: after-submit pictures and every file of a job that was applied to, may have been, or still waits;
the log of a run with such an application; the small .exit / .cancel files that hold how a run ended. A file this module
cannot assign to a finished run or a known job is kept too.

    python hub/retention.py            count only
    python hub/retention.py --delete   delete, and let the daily timer do it from now on (take a backup first)
"""
from __future__ import annotations

import re
import stat
import sys
import time
from pathlib import Path

import core

DAYS = 30
SHOT_RX = re.compile(r"(?:redirect-|step-stuck-)?(?P<job>\d+)-(?:step\d+-)?(?P<at>\d{10})\.png")
# Attempts that ended without anything sent and wait for nothing. Every other state keeps its files.
FINISHED = ("cancelled", "previewed", "closed", "retryable")
_MAYBE_SENT = "result LIKE '%\"submission_attempted\": true%'"  # also after the owner closed it: what was sent stays provable
FINISHED_JOBS = ("skip", "closed", "dead", "no_contact", "error", "scored", "new", "dry_ready")


def _files(folder: Path, before: float):
    """Old regular files directly in the app's own folder. No links, no subfolders."""
    if folder.is_symlink() or not folder.is_dir():
        return
    for path in sorted(folder.iterdir()):
        info = path.lstat()
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_mtime < before:
            yield path, info.st_size


def _job_is_finished(db, job_id: int) -> bool:
    job = db.execute("SELECT status,url,apply_url FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job or job["status"] not in FINISHED_JOBS:
        return False
    marks = ",".join("?" * len(FINISHED))
    if db.execute(f"SELECT 1 FROM application_tasks WHERE job_id=? AND (state NOT IN ({marks}) OR {_MAYBE_SENT})", (job_id, *FINISHED)).fetchone():
        return False
    if db.execute("SELECT 1 FROM form_attempts WHERE job_id=? AND (dry=0 OR dry IS NULL) AND status NOT IN ('closed','stopped','no_form')",
                  (job_id,)).fetchone():
        return False
    return not db.execute("SELECT 1 FROM applications WHERE url IN (?,?)", (job["url"] or "", job["apply_url"] or "")).fetchone()


def _run_is_finished(db, run_id: str, log: Path) -> bool:
    run = db.execute("SELECT kind,log,dry_run FROM runs WHERE id=?", (run_id,)).fetchone()
    if not run or Path(run["log"]) != log or not Path(str(log) + ".exit").is_file():
        return False
    tasks = [r[0] for r in db.execute(f"SELECT CASE WHEN {_MAYBE_SENT} THEN 'maybe sent' ELSE state END FROM application_tasks WHERE run_id=?", (run_id,))]
    if "appl" in run["kind"] and not run["dry_run"] and not tasks:  # an older bot: what it sent stands only in its log
        return False
    return all(s in FINISHED for s in tasks)


def clean(delete: bool = False, days: float = DAYS, now=time.time) -> dict:
    """-> {"files", "mb", "kept_old", "deleted"}: what is old enough and may go, and how many old files are kept."""
    import career_apply_browser
    before = float(now()) - days * 86400
    files = size = kept = 0
    for folder, kind in ((core.RUNS, "log"), (Path(career_apply_browser.SHOTS), "shot")):
        for path, bytes_ in _files(Path(folder), before):
            if kind == "log" and path.suffix != ".log":
                continue
            try:
                with core.db() as db:
                    if kind == "log":
                        go = _run_is_finished(db, path.stem, path)
                    else:
                        m = SHOT_RX.fullmatch(path.name)
                        go = bool(m) and int(m["at"]) < before and _job_is_finished(db, int(m["job"]))
                if go and delete:
                    path.unlink()
            except Exception as exc:  # noqa: BLE001 - any doubt keeps the file
                print(f"[retention] kept one file: {type(exc).__name__}", flush=True)
                go = False
            files, size, kept = files + go, size + bytes_ * go, kept + (not go)
    out = {"files": files, "mb": round(size / 1e6, 1), "kept_old": kept, "deleted": bool(delete)}
    print(f"[retention] {'deleted' if delete else 'could delete'} {files} files, {out['mb']} MB; kept {kept} old files", flush=True)
    return out


def daily() -> dict | None:
    """The daily timer. It does nothing until somebody ran `--delete` once by hand."""
    return clean(delete=True) if core.kv_get("retention:on") else None


if __name__ == "__main__":
    want = "--delete" in sys.argv[1:]
    clean(delete=want)
    if want:
        core.kv_set("retention:on", core.now_iso())
