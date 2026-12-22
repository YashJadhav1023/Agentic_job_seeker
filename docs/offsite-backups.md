# Encrypted offsite backups

`backend/scripts/offsite_backup.py` takes the local backup pair, checks it, encrypts it with a GPG **public** key, and can copy the ciphertext to S3-compatible storage. It complements `docs/backup.md` (same-disk copies). **Uploading is off by default.**

## What it handles

A pair is `hub-<YYYYMMDD-HHMMSS>.db.gz` plus `env-<YYYYMMDD-HHMMSS>.bak` with the **same** timestamp. The tool refuses:

- a newest timestamp that has only one of the two files (mixed or unmatched),
- symlinks, non-regular or empty files, and stamps containing path components,
- a gzip that does not decompress, or a database whose `PRAGMA integrity_check` is not `ok`. The check runs on a temporary decompressed copy **before** anything is encrypted.

Outputs in `--out`, all mode 0600, staged in a private temp dir and moved into place with an atomic rename:

```
hub-<stamp>.db.gz.gpg
env-<stamp>.bak.gpg
manifest-<stamp>.json    # written last; SHA-256 of each ciphertext and plaintext, recipient fingerprint
```

## One-time setup

1. On a **separate, trusted machine** (not the VM) create the recovery key and keep the private key offline (hardware token or offline media). Use a passphrase.
   ```bash
   gpg --full-generate-key
   gpg --fingerprint <you>        # read the 40-hex fingerprint from the key itself
   gpg --export <fingerprint> > ajs-backup-public.asc
   ```
2. Verify the fingerprint yourself (not copied from the VM or chat). The tool accepts only the full 40-character hex value, never a short id, email or `0x` form.
3. On the VM import **only the public key**:
   ```bash
   gpg --import ajs-backup-public.asc
   ```
   The tool refuses to run if the matching private key is present in the VM keyring.

## Configuration

| Variable | Meaning |
| --- | --- |
| `OFFSITE_GPG_FINGERPRINT` | Owner-verified 40-hex recipient fingerprint (or `--fingerprint`) |
| `OFFSITE_GPG_BIN` / `--gpg` | gpg path. Auto-detected from `PATH`; on Windows falls back to Git's `usr\bin\gpg.exe` |
| `OFFSITE_GPG_HOMEDIR` / `--gpg-homedir` | Optional GnuPG home |
| `OFFSITE_BACKUP_UPLOAD=1` / `--upload` | Enable upload. Without it nothing leaves the machine |
| `OFFSITE_S3_BUCKET`, `OFFSITE_S3_PREFIX` | Required for upload. The prefix must be non-empty |
| `OFFSITE_S3_ENDPOINT` or `OFFSITE_S3_REGION` | One is required for upload |
| `OFFSITE_RETENTION` / `--retention` | Number of sets kept remotely (default 14) |

S3 credentials come from the normal boto3 chain (environment, instance role). Install `boto3` only where upload is used. Use a bucket credential limited to the prefix with put/list/get/delete; also consider a bucket lifecycle rule as a second guard.

## Running

Note: `backend/hub/backup.py` writes uncompressed `hub-<stamp>.db`, `profile-<stamp>.yaml`, and `smart-<stamp>/` into `data/backups`. This script expects externally produced gzipped pairs (`hub-<YYYYMMDD-HHMMSS>.db.gz` and `env-<YYYYMMDD-HHMMSS>.bak`, for example from `/opt/ajs/backups/` created by `/usr/local/bin/ajs-backup.sh`).

```bash
# Encrypt only (safe default, no network)
python backend/scripts/offsite_backup.py backup --backup-dir /opt/ajs/backups --out /opt/ajs/offsite

# Encrypt, upload, prune old sets under the prefix
OFFSITE_BACKUP_UPLOAD=1 OFFSITE_S3_BUCKET=... OFFSITE_S3_REGION=... OFFSITE_S3_PREFIX=ajs/prod \
  python backend/scripts/offsite_backup.py backup --backup-dir /opt/ajs/backups --out /opt/ajs/offsite --upload
```

Note on passphrase-protected keys: `drill` runs GPG with `--batch --no-tty`, so unlock the offline recovery key into `gpg-agent` before running `drill`.

Upload sends ciphertext first and the manifest last. Pruning keeps the newest N sets and deletes only keys of the form `<prefix>/hub-…db.gz.gpg`, `env-…bak.gpg`, `manifest-….json`. Sibling prefixes, nested paths and other files are never touched.

## Restore drill and restore

Run on a machine that has the private key (never the VM):

```bash
# from S3 (needs the same OFFSITE_S3_* variables) or from a local directory
python backend/scripts/offsite_backup.py drill [--stamp 20261222-033000]
python backend/scripts/offsite_backup.py drill --from-dir ./downloaded
```

The drill verifies every SHA-256 digest (a mismatch aborts), decrypts into a temporary directory, decompresses, runs `integrity_check`, counts tables, prints JSON and deletes the temp files. It never opens or writes the live database.

To really restore, decrypt the verified files by hand (`gpg --decrypt hub-<stamp>.db.gz.gpg | gunzip > hub.db`) and then follow the "Restore steps" in `docs/backup.md` (stop the container, remove `hub.db-wal`/`-shm`, copy, check, start). Run the drill after setup and then regularly (for example monthly).

## Tests

```bash
python -m pytest backend/tests/test_offsite_backup.py
```

Tests create disposable keys in a temp dir and use a mock S3 client; GPG-dependent tests skip if `gpg` is missing.
