# Backup and Restore

## What is backed up

Each daily backup creates a timestamped set (`<YYYYMMDD-HHMMSS>`) containing:

1. **Hub database** (`hub-<YYYYMMDD-HHMMSS>.db`) — copied using SQLite's online backup API (`sqlite3.Connection.backup`) and verified with `PRAGMA integrity_check`.
2. **Candidate profile** (`profile-<YYYYMMDD-HHMMSS>.yaml`) — copied while holding `core.profile_lock`.
3. **Smart-answer store** (`smart-<YYYYMMDD-HHMMSS>/`) — copied from `smart_memory.store_dir()` while holding `smart_memory._LOCK` (skipped if the folder does not exist).

## Where and how many copies

- **Location:** `data/backups/` next to `hub.db` (inside the container, `/app/data/backups/`).
- **Schedule:** Once per day at **03:30 local time** via `backend/hub/scheduler.py` (with the standard 90-minute catch-up window).
- **Retention:** The newest **7** backup sets are kept (`keep=7`); older sets created by `backup.py` are deleted automatically. Unrelated files in `data/backups/` are never touched.
- **Status:** The latest backup summary (`time`, `ok`, `size_bytes`, `integrity`, `error`) is stored in `kv` under `backup:last` and exposed in `hub_status`.

> **Important limitation:** These backup copies are stored on the **same server disk** as the live data. They protect against a corrupted database, a bad migration, or an accidental edit/delete, **not** against losing the server or disk itself. Copy `data/backups/` off the host if you need off-server disaster recovery.

## Restore steps

1. **Stop the container** so nothing writes to `hub.db`, `profile.yaml`, or the smart-answer store:
   ```bash
   docker compose stop jobhub
   ```
2. **Choose the backup timestamp** you want to restore (for example `20261216-033000`). The data folder is a Docker volume, so copy the files back with a one-off container that mounts the same volume. Delete the old `hub.db-wal` and `hub.db-shm` first: SQLite would otherwise replay the old journal onto the restored copy. Run this from the compose folder (`/opt/ajs/deploy` on the server):
   ```bash
   docker compose run --rm --no-deps --entrypoint sh jobhub -c '
     set -e
     cd /app/data
     rm -f hub.db-wal hub.db-shm
     cp backups/hub-20261216-033000.db hub.db
     cp backups/profile-20261216-033000.yaml profile.yaml
     if [ -d backups/smart-20261216-033000 ]; then rm -rf form_qa_qdrant && cp -r backups/smart-20261216-033000 form_qa_qdrant; fi
     sqlite3 hub.db "PRAGMA integrity_check" 2>/dev/null || python -c "import sqlite3; print(sqlite3.connect(\"hub.db\").execute(\"PRAGMA integrity_check\").fetchone()[0])"'
   ```
   The last line must print `ok`.
3. **Start the container**:
   ```bash
   docker compose start jobhub
   ```
4. **Verify** `/health` returns HTTP 200 and `hub_status` shows the expected data.
