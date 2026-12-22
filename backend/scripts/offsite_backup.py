#!/usr/bin/env python3
"""Encrypted offsite backups: verify, GPG-encrypt, (optionally) upload to S3, prune, and drill a restore.

Inputs are the local pairs ``hub-<YYYYMMDD-HHMMSS>.db.gz`` + ``env-<YYYYMMDD-HHMMSS>.bak``.
Nothing is uploaded unless ``--upload`` (or OFFSITE_BACKUP_UPLOAD=1) is set AND bucket, endpoint or
region, and the recipient fingerprint are all configured. The private key never lives on the VM.

Subcommands:
  backup  verify the newest (or --stamp) pair, encrypt it into --out, write a manifest, optionally upload + prune
  prune   delete old sets under the configured S3 prefix only
  drill   decrypt + verify a set (from --from-dir or downloaded from S3) into a temp dir; no real DB is touched
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from urllib.parse import quote

STAMP = r"\d{8}-\d{6}"
HUB_RX = re.compile(rf"^hub-({STAMP})\.db\.gz\Z")
ENV_RX = re.compile(rf"^env-({STAMP})\.bak\Z")
STAMP_RX = re.compile(rf"^{STAMP}\Z")
# Names of objects this tool creates (and is allowed to delete remotely).
OBJECT_RX = re.compile(rf"^(?:hub-({STAMP})\.db\.gz\.gpg|env-({STAMP})\.bak\.gpg|manifest-({STAMP})\.json)\Z")
FPR_RX = re.compile(r"^[0-9A-F]{40}\Z")
MAX_PLAINTEXT = 16 * 1024**3
CHUNK = 1024 * 1024


_MSYS_GPG = False  # Git-for-Windows gpg wants /c/... paths


class BackupError(Exception):
    pass


# --------------------------------------------------------------------------- helpers

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_fingerprint(value: str | None) -> str:
    """Return an upper-case 40-hex fingerprint, or raise. Short ids, 0x prefixes and emails are refused."""
    fpr = re.sub(r"\s+", "", value or "").upper()
    if not FPR_RX.match(fpr):
        raise BackupError("recipient must be an owner-verified full 40-character hex fingerprint")
    if len(set(fpr)) < 4:
        raise BackupError("recipient fingerprint looks like a placeholder")
    return fpr


def find_gpg(configured: str | None = None) -> str:
    candidates = [configured, os.environ.get("OFFSITE_GPG_BIN"), shutil.which("gpg"), shutil.which("gpg2")]
    if os.name == "nt":
        for root in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if root:
                candidates.append(str(Path(root) / "Programs" / "Git" / "usr" / "bin" / "gpg.exe"))
                candidates.append(str(Path(root) / "Git" / "usr" / "bin" / "gpg.exe"))
    for c in candidates:
        if c and (Path(c).is_file() or shutil.which(c)):
            global _MSYS_GPG
            _MSYS_GPG = "\\usr\\bin\\" in str(Path(shutil.which(c) or c)).lower()
            return c
    raise BackupError("gpg binary not found (set OFFSITE_GPG_BIN or --gpg)")


def _p(path) -> str:
    """Forward-slash paths: MSYS gpg (Git for Windows) mangles backslash paths."""
    s = Path(path).resolve().as_posix() if os.name == "nt" else str(path)
    if os.name == "nt" and _MSYS_GPG and re.match(r"^[A-Za-z]:/", s):
        s = f"/{s[0].lower()}{s[2:]}"
    return s


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=3600, **kw,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupError(f"gpg failed to run: {exc}") from exc


def _gpg_base(gpg: str, homedir: Path | str | None) -> list[str]:
    cmd = [gpg, "--no-options", "--batch", "--no-tty", "--yes"]
    if homedir:
        cmd += ["--homedir", _p(homedir)]
    return cmd


def _private_file(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _staging_dir(parent: Path) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix=".stage-", dir=parent))  # mkdtemp is 0700
    return d


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------- local pairs

@dataclass(frozen=True)
class Pair:
    stamp: str
    hub: Path
    env: Path


def _check_safe_file(path: Path, root: Path) -> None:
    if path.is_symlink():
        raise BackupError(f"refusing symlink: {path.name}")
    if not path.is_file():
        raise BackupError(f"not a regular file: {path.name}")
    if path.resolve().parent != root.resolve():
        raise BackupError(f"path escapes backup directory: {path.name}")
    if path.stat().st_size == 0:
        raise BackupError(f"empty file: {path.name}")


def find_pair(backup_dir: Path | str, stamp: str | None = None) -> Pair:
    """Newest (or requested) timestamp for which BOTH hub and env files exist. Mixed stamps are refused."""
    root = Path(backup_dir)
    if not root.is_dir() or root.is_symlink():
        raise BackupError(f"backup directory is missing or a symlink: {root}")
    hubs: dict[str, Path] = {}
    envs: dict[str, Path] = {}
    for entry in root.iterdir():
        m = HUB_RX.match(entry.name)
        if m:
            hubs[m.group(1)] = entry
            continue
        m = ENV_RX.match(entry.name)
        if m:
            envs[m.group(1)] = entry
    if stamp is not None:
        if not STAMP_RX.match(stamp):
            raise BackupError("invalid stamp (expected YYYYMMDD-HHMMSS)")
        chosen = stamp
    else:
        all_stamps = sorted(set(hubs) | set(envs))
        if not all_stamps:
            raise BackupError("no backup files found")
        chosen = all_stamps[-1]
    if chosen not in hubs or chosen not in envs:
        raise BackupError(
            f"unmatched backup timestamp {chosen}: hub={'yes' if chosen in hubs else 'no'}, "
            f"env={'yes' if chosen in envs else 'no'}"
        )
    pair = Pair(chosen, hubs[chosen], envs[chosen])
    _check_safe_file(pair.hub, root)
    _check_safe_file(pair.env, root)
    return pair


def check_sqlite(db_path: Path) -> int:
    """integrity_check must be 'ok' and the DB must be non-empty with at least one table."""
    if not db_path.is_file() or db_path.stat().st_size == 0:
        raise BackupError("SQLite database file is empty")
    try:
        encoded = quote(db_path.resolve().as_posix(), safe="/:")
        conn = sqlite3.connect(f"file:{encoded}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"cannot open SQLite file: {exc}") from exc
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
        if [r[0] for r in rows] != ["ok"]:
            raise BackupError(f"integrity_check failed: {rows[:3]}")
        tables = int(conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0])
        if tables < 1:
            raise BackupError("SQLite database contains no tables")
        return tables
    except sqlite3.Error as exc:
        raise BackupError(f"SQLite file is corrupt: {exc}") from exc
    finally:
        conn.close()


def _open_private_write(dest: Path):
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    return os.fdopen(fd, "wb")


def gunzip_to(src: Path, dest: Path, limit: int = MAX_PLAINTEXT) -> None:
    written = 0
    try:
        with gzip.open(src, "rb") as zin, _open_private_write(dest) as out:
            for chunk in iter(lambda: zin.read(CHUNK), b""):
                written += len(chunk)
                if written > limit:
                    raise BackupError("decompressed size exceeds limit")
                out.write(chunk)
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        raise BackupError(f"corrupt gzip archive {src.name}: {exc}") from exc


def verify_hub_gz(path: Path) -> int:
    """Decompress to a throwaway temp copy and run integrity_check. Returns table count."""
    with tempfile.TemporaryDirectory(prefix="verify-") as td:
        tmp = Path(td) / "hub.db"
        gunzip_to(path, tmp)
        return check_sqlite(tmp)


# --------------------------------------------------------------------------- encryption

def _require_public_only_recipient(gpg: str, homedir, fpr: str, allow_secret: bool) -> None:
    pub = _run(_gpg_base(gpg, homedir) + ["--with-colons", "--fingerprint", "--list-keys", fpr])
    found = [ln.split(":")[9] for ln in pub.stdout.splitlines() if ln.startswith("fpr:")]
    if pub.returncode != 0 or fpr not in [f.upper() for f in found]:
        raise BackupError("recipient public key with that exact fingerprint is not in the keyring")
    if not allow_secret:
        sec = _run(_gpg_base(gpg, homedir) + ["--with-colons", "--list-secret-keys", fpr])
        if any(ln.startswith("sec:") or ln.startswith("ssb:") for ln in sec.stdout.splitlines()):
            raise BackupError("private key for the recipient is present on this machine; keep it offline")


def gpg_encrypt(src: Path, dest: Path, fpr: str, gpg: str, homedir=None, allow_secret: bool = False) -> None:
    _require_public_only_recipient(gpg, homedir, fpr, allow_secret)
    cmd = _gpg_base(gpg, homedir) + [
        "--no-encrypt-to", "--no-default-recipient",
        "--trust-model", "always",  # the owner verified the fingerprint; we only accept the exact full value
        "--recipient", fpr, "--output", _p(dest), "--encrypt", _p(src),
    ]
    res = _run(cmd)
    if res.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise BackupError(f"gpg encryption failed: {res.stderr.strip()[:300]}")
    _private_file(dest)


def gpg_decrypt(src: Path, dest: Path, gpg: str, homedir=None) -> None:
    res = _run(_gpg_base(gpg, homedir) + ["--output", _p(dest), "--decrypt", _p(src)])
    if res.returncode != 0 or not dest.is_file():
        raise BackupError(f"gpg decryption failed: {res.stderr.strip()[:300]}")
    _private_file(dest)


def encrypt_pair(pair: Pair, out_dir: Path | str, fpr: str, gpg: str, homedir=None,
                 allow_secret: bool = False) -> Path:
    """Verify, encrypt, and publish ciphertext + manifest into out_dir. Returns the manifest path."""
    fpr = normalize_fingerprint(fpr)
    tables = verify_hub_gz(pair.hub)  # BEFORE anything is encrypted
    out = Path(out_dir)
    stage = _staging_dir(out)
    try:
        files = []
        for kind, src in (("hub", pair.hub), ("env", pair.env)):
            name = f"{src.name}.gpg"
            staged = stage / name
            gpg_encrypt(src, staged, fpr, gpg, homedir, allow_secret)
            files.append({
                "kind": kind,
                "name": name,
                "size": staged.stat().st_size,
                "sha256": sha256_file(staged),
                "plaintext_sha256": sha256_file(src),
            })
        manifest = {
            "version": 1,
            "stamp": pair.stamp,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "recipient_fingerprint": fpr,
            "hub_table_count": tables,
            "files": files,
        }
        for f in files:
            os.replace(stage / f["name"], out / f["name"])
        mpath = out / f"manifest-{pair.stamp}.json"
        _atomic_write_bytes(mpath, json.dumps(manifest, indent=2, sort_keys=True).encode())
        return mpath
    finally:
        shutil.rmtree(stage, ignore_errors=True)


# --------------------------------------------------------------------------- manifest

def load_manifest(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupError(f"unreadable manifest: {exc}") from exc
    return validate_manifest(data)


def validate_manifest(data: dict) -> dict:
    if (not isinstance(data, dict) or type(data.get("version")) is not int or data.get("version") != 1
            or not isinstance(data.get("stamp"), str) or not STAMP_RX.match(data["stamp"])):
        raise BackupError("invalid manifest")
    files = data.get("files")
    if not isinstance(files, list) or len(files) != 2 or not all(isinstance(f, dict) for f in files):
        raise BackupError("manifest must list exactly a hub and an env file")
    kinds = set()
    for f in files:
        kind = f.get("kind")
        if kind not in {"hub", "env"} or kind in kinds:
            raise BackupError("manifest must list exactly one hub and one env file")
        kinds.add(kind)
        m = OBJECT_RX.match(str(f.get("name", "")))
        expected_stamp = m.group(1) if m and kind == "hub" else (m.group(2) if m and kind == "env" else None)
        if not m or expected_stamp != data["stamp"]:
            raise BackupError(f"manifest file name not allowed: {f.get('name')!r}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(f.get("sha256", ""))):
            raise BackupError("manifest has an invalid sha256")
        if not re.fullmatch(r"[0-9a-f]{64}", str(f.get("plaintext_sha256", ""))):
            raise BackupError("manifest has an invalid plaintext_sha256")
    return data


def verify_ciphertext(directory: Path, manifest: dict) -> None:
    for f in manifest["files"]:
        p = Path(directory) / f["name"]
        if p.is_symlink() or not p.is_file():
            raise BackupError(f"missing or unsafe ciphertext: {f['name']}")
        if sha256_file(p) != f["sha256"]:
            raise BackupError(f"SHA-256 mismatch for {f['name']}")


# --------------------------------------------------------------------------- S3

def normalize_prefix(prefix: str | None) -> str:
    p = (prefix or "").strip().strip("/")
    if not p or ".." in p.split("/") or "\\" in p or "//" in p or "\x00" in p:
        raise BackupError("a non-empty, safe S3 prefix is required")
    return p


@dataclass
class S3Config:
    bucket: str
    prefix: str
    endpoint: str | None = None
    region: str | None = None
    retention: int = 14

    def __post_init__(self) -> None:
        self.prefix = normalize_prefix(self.prefix)


def upload_enabled(flag: bool = False, env=None) -> bool:
    env = os.environ if env is None else env
    return bool(flag) or str(env.get("OFFSITE_BACKUP_UPLOAD", "")).strip().lower() in {"1", "true", "yes"}


def s3_config_from_env(env=None, retention: int | None = None) -> S3Config:
    env = os.environ if env is None else env
    bucket = (env.get("OFFSITE_S3_BUCKET") or "").strip()
    endpoint = (env.get("OFFSITE_S3_ENDPOINT") or "").strip() or None
    region = (env.get("OFFSITE_S3_REGION") or "").strip() or None
    if not bucket or not (endpoint or region):
        raise BackupError("upload requires OFFSITE_S3_BUCKET and OFFSITE_S3_ENDPOINT or OFFSITE_S3_REGION")
    raw_keep = env.get("OFFSITE_RETENTION", "14")
    if retention is not None:
        keep = retention
    else:
        try:
            keep = int(raw_keep)
        except (TypeError, ValueError) as exc:
            raise BackupError("OFFSITE_RETENTION must be an integer") from exc
    if keep < 1:
        raise BackupError("retention must be at least 1")
    return S3Config(bucket, normalize_prefix(env.get("OFFSITE_S3_PREFIX")), endpoint, region, keep)


def make_s3_client(cfg: S3Config):
    try:
        import boto3  # type: ignore
    except ImportError as exc:
        raise BackupError("boto3 is required for upload (pip install boto3)") from exc
    return boto3.client("s3", endpoint_url=cfg.endpoint, region_name=cfg.region)


def _key(cfg: S3Config, name: str) -> str:
    if not OBJECT_RX.match(name):
        raise BackupError(f"refusing unexpected object name {name!r}")
    return f"{cfg.prefix}/{name}"


def upload_set(client, cfg: S3Config, directory: Path, manifest: dict) -> list[str]:
    """Ciphertext first, manifest last, so a visible manifest always has all its objects."""
    verify_ciphertext(directory, manifest)
    keys = []
    for f in manifest["files"]:
        k = _key(cfg, f["name"])
        client.upload_file(str(Path(directory) / f["name"]), cfg.bucket, k)
        keys.append(k)
    mname = f"manifest-{manifest['stamp']}.json"
    k = _key(cfg, mname)
    client.upload_file(str(Path(directory) / mname), cfg.bucket, k)
    keys.append(k)
    return keys


def _list_keys(client, cfg: S3Config) -> list[str]:
    keys, token = [], None
    while True:
        kw = {"Bucket": cfg.bucket, "Prefix": cfg.prefix + "/"}
        if token:
            kw["ContinuationToken"] = token
        resp = client.list_objects_v2(**kw)
        keys += [o["Key"] for o in resp.get("Contents", [])]
        if not resp.get("IsTruncated"):
            return keys
        token = resp.get("NextContinuationToken")


def prune_remote(client, cfg: S3Config) -> list[str]:
    """Keep the newest cfg.retention complete sets. Only keys directly under the prefix with our file names are deleted."""
    prefix = normalize_prefix(cfg.prefix)
    if type(cfg.retention) is not int or cfg.retention < 1:
        raise BackupError("retention must be at least 1")
    pfx = prefix + "/"
    by_stamp: dict[str, dict[str, str]] = {}
    for key in _list_keys(client, cfg):
        if not key.startswith(pfx):
            continue
        rest = key[len(pfx):]
        m = OBJECT_RX.match(rest)
        if not m:
            continue
        kind = "hub" if m.group(1) else ("env" if m.group(2) else "manifest")
        stamp = m.group(1) or m.group(2) or m.group(3)
        by_stamp.setdefault(stamp, {})[kind] = key
    complete = [st for st in sorted(by_stamp, reverse=True) if set(by_stamp[st]) == {"hub", "env", "manifest"}]
    keep = set(complete[:cfg.retention])
    # Keep newest cfg.retention complete sets; incomplete stamps never consume retention slots.
    stale = sorted(complete[cfg.retention:], reverse=True)
    deleted = []
    for st in stale:
        if st in keep:
            continue
        for key in sorted(by_stamp[st].values()):
            client.delete_object(Bucket=cfg.bucket, Key=key)
            deleted.append(key)
    return deleted


def _download(client, cfg: S3Config, name: str, dest: Path) -> None:
    body = client.get_object(Bucket=cfg.bucket, Key=_key(cfg, name))["Body"]
    with _open_private_write(dest) as f:
        for chunk in iter(lambda: body.read(CHUNK), b""):
            f.write(chunk)


def download_set(client, cfg: S3Config, dest_dir: Path, stamp: str | None = None) -> dict:
    """Fetch manifest + ciphertext into dest_dir and verify every SHA-256 digest. Raises on mismatch."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    pfx = normalize_prefix(cfg.prefix) + "/"
    if stamp is None:
        stamps = sorted(m.group(3) for k in _list_keys(client, cfg)
                        if k.startswith(pfx) and (m := OBJECT_RX.match(k[len(pfx):])) and m.group(3))
        if not stamps:
            raise BackupError("no manifests found under the prefix")
        stamp = stamps[-1]
    if not STAMP_RX.match(stamp):
        raise BackupError("invalid stamp")
    mpath = dest_dir / f"manifest-{stamp}.json"
    _download(client, cfg, mpath.name, mpath)
    manifest = load_manifest(mpath)
    if manifest["stamp"] != stamp:
        raise BackupError("manifest stamp does not match requested stamp")
    for f in manifest["files"]:
        _download(client, cfg, f["name"], dest_dir / f["name"])
    verify_ciphertext(dest_dir, manifest)
    return manifest


# --------------------------------------------------------------------------- restore drill

def restore_drill(directory: Path | str, manifest: dict, gpg: str, homedir=None) -> dict:
    """Decrypt into a temp dir, check digests, gunzip, integrity_check, count tables. Real data is never touched."""
    directory = Path(directory)
    verify_ciphertext(directory, manifest)
    with tempfile.TemporaryDirectory(prefix="drill-") as td:
        td = Path(td)
        result = {"stamp": manifest["stamp"]}
        for f in manifest["files"]:
            plain = td / f["kind"]
            gpg_decrypt(directory / f["name"], plain, gpg, homedir)
            if sha256_file(plain) != f["plaintext_sha256"]:
                raise BackupError(f"plaintext digest mismatch for {f['name']}")
            if f["kind"] == "hub":
                db = td / "hub-restored.db"
                gunzip_to(plain, db)
                result["integrity"] = "ok"  # check_sqlite raises unless integrity_check is 'ok'
                result["tables"] = check_sqlite(db)
            else:
                result["env_bytes"] = plain.stat().st_size
        return result


# --------------------------------------------------------------------------- CLI

def _cmd_backup(a) -> int:
    gpg = find_gpg(a.gpg)
    fpr = normalize_fingerprint(a.fingerprint or os.environ.get("OFFSITE_GPG_FINGERPRINT"))
    do_upload = upload_enabled(a.upload)
    cfg = s3_config_from_env(retention=a.retention) if do_upload else None  # fail before encrypting
    pair = find_pair(a.backup_dir, a.stamp)
    mpath = encrypt_pair(pair, a.out, fpr, gpg, a.gpg_homedir or os.environ.get("OFFSITE_GPG_HOMEDIR"))
    print(f"encrypted set {pair.stamp} -> {mpath}")
    if cfg:
        manifest = load_manifest(mpath)
        keys = upload_set(make_s3_client(cfg), cfg, Path(a.out), manifest)
        print(f"uploaded {len(keys)} objects")
        print(f"pruned {len(prune_remote(make_s3_client(cfg), cfg))} objects")
    else:
        print("upload disabled (use --upload or OFFSITE_BACKUP_UPLOAD=1)")
    return 0


def _cmd_prune(a) -> int:
    cfg = s3_config_from_env(retention=a.retention)
    print(f"pruned {len(prune_remote(make_s3_client(cfg), cfg))} objects")
    return 0


def _cmd_drill(a) -> int:
    gpg = find_gpg(a.gpg)
    home = a.gpg_homedir or os.environ.get("OFFSITE_GPG_HOMEDIR")
    if a.from_dir:
        d = Path(a.from_dir)
        stamps = sorted(m.group(1) for p in d.iterdir() if (m := re.match(rf"^manifest-({STAMP})\.json\Z", p.name)))
        if not stamps:
            raise BackupError("no manifest in --from-dir")
        chosen = a.stamp or stamps[-1]
        if not STAMP_RX.match(chosen):
            raise BackupError("invalid stamp (expected YYYYMMDD-HHMMSS)")
        mpath = d / f"manifest-{chosen}.json"
        if mpath.is_symlink() or not mpath.is_file() or mpath.resolve().parent != d.resolve():
            raise BackupError(f"missing or unsafe manifest: {mpath.name}")
        manifest = load_manifest(mpath)
        if manifest["stamp"] != chosen:
            raise BackupError("manifest stamp does not match requested stamp")
        print(json.dumps(restore_drill(d, manifest, gpg, home)))
        return 0
    cfg = s3_config_from_env()
    with tempfile.TemporaryDirectory(prefix="dl-") as td:
        manifest = download_set(make_s3_client(cfg), cfg, Path(td), a.stamp)
        print(json.dumps(restore_drill(td, manifest, gpg, home)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--gpg", help="path to gpg binary (default: auto-detect or OFFSITE_GPG_BIN)")
    p.add_argument("--gpg-homedir", help="GnuPG home directory (or OFFSITE_GPG_HOMEDIR)")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--backup-dir", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--stamp")
    b.add_argument("--fingerprint", help="40-hex recipient fingerprint (or OFFSITE_GPG_FINGERPRINT)")
    b.add_argument("--upload", action="store_true", help="enable S3 upload (off by default)")
    b.add_argument("--retention", type=int)
    b.set_defaults(fn=_cmd_backup)
    r = sub.add_parser("prune")
    r.add_argument("--retention", type=int)
    r.set_defaults(fn=_cmd_prune)
    d = sub.add_parser("drill")
    d.add_argument("--from-dir")
    d.add_argument("--stamp")
    d.set_defaults(fn=_cmd_drill)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
