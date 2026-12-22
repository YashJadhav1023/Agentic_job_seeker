"""Offsite backup: pair discovery, verification, GPG encryption, mock-S3 upload/prune, restore drill."""
import gzip
import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import offsite_backup as ob  # noqa: E402

STAMP = "20261222-033000"
try:
    GPG = ob.find_gpg()
except ob.BackupError:
    GPG = None
needs_gpg = pytest.mark.skipif(GPG is None, reason="gpg not available")


def _make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE a(x); CREATE TABLE b(y); INSERT INTO a VALUES (1);")
    conn.commit()
    conn.close()


def _write_pair(d: Path, stamp: str = STAMP, env_stamp: str | None = None) -> None:
    raw = d / "raw.db"
    _make_db(raw)
    (d / f"hub-{stamp}.db.gz").write_bytes(gzip.compress(raw.read_bytes()))
    raw.unlink()
    (d / f"env-{env_stamp or stamp}.bak").write_bytes(b"SECRET=1\n")


@pytest.fixture
def backups(tmp_path):
    d = tmp_path / "backups"
    d.mkdir()
    _write_pair(d)
    return d


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    """Disposable keypair. 'recovery' holds the private key; 'vm' holds only the public key."""
    if GPG is None:
        pytest.skip("gpg not available")
    ob.find_gpg(GPG)  # other tests pass a fake --gpg, which resets the MSYS path flag
    root = tmp_path_factory.mktemp("gpg")
    rec, vm = root / "recovery", root / "vm"
    rec.mkdir()
    vm.mkdir()
    for h in (rec, vm):
        os.chmod(h, 0o700)
    batch = rec / "gen"
    batch.write_text("%no-protection\nKey-Type: RSA\nKey-Length: 2048\nKey-Usage: encrypt\n"
                     "Name-Real: Test\nName-Email: t@example.invalid\nExpire-Date: 0\n%commit\n")
    r = subprocess.run([GPG, "--batch", "--homedir", ob._p(rec), "--generate-key", ob._p(batch)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = subprocess.run([GPG, "--homedir", ob._p(rec), "--with-colons", "--list-keys"],
                         capture_output=True, text=True).stdout
    fpr = next(ln.split(":")[9] for ln in out.splitlines() if ln.startswith("fpr:"))
    pub = subprocess.run([GPG, "--homedir", ob._p(rec), "--export", fpr], capture_output=True).stdout
    imp = subprocess.run([GPG, "--batch", "--homedir", ob._p(vm), "--import"], input=pub, capture_output=True)
    assert imp.returncode == 0, imp.stderr
    return {"rec": rec, "vm": vm, "fpr": fpr}


class MockS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    def upload_file(self, filename, bucket, key):
        self.objects[key] = Path(filename).read_bytes()

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        return {"Contents": [{"Key": k} for k in keys], "IsTruncated": False}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        del self.objects[Key]


CFG = ob.S3Config(bucket="b", prefix="ajs/prod", region="us-east-1", retention=2)


# ------------------------------------------------------------------ pure-python checks

def test_find_pair_ok(backups):
    p = ob.find_pair(backups)
    assert p.stamp == STAMP and p.hub.name.endswith(".db.gz")


def test_mixed_timestamps_rejected(tmp_path):
    d = tmp_path / "b"
    d.mkdir()
    _write_pair(d, STAMP, env_stamp="20261222-033001")
    with pytest.raises(ob.BackupError, match="unmatched"):
        ob.find_pair(d)


def test_unmatched_explicit_stamp_rejected(backups):
    with pytest.raises(ob.BackupError, match="unmatched"):
        ob.find_pair(backups, "20250101-000000")


@pytest.mark.parametrize("bad", ["../x", "20261222-0330", "..\\..\\etc", "20261222-033000/../a"])
def test_path_traversal_stamp_rejected(backups, bad):
    with pytest.raises(ob.BackupError, match="invalid stamp"):
        ob.find_pair(backups, bad)


def test_symlink_rejected(tmp_path):
    d = tmp_path / "b"
    d.mkdir()
    real = tmp_path / "real.bak"
    real.write_text("x")
    _write_pair(d)
    (d / f"env-{STAMP}.bak").unlink()
    try:
        os.symlink(real, d / f"env-{STAMP}.bak")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted")
    with pytest.raises(ob.BackupError, match="symlink"):
        ob.find_pair(d)


def test_corrupt_gzip_rejected(tmp_path):
    p = tmp_path / "hub.db.gz"
    p.write_bytes(b"not gzip at all")
    with pytest.raises(ob.BackupError, match="gzip"):
        ob.verify_hub_gz(p)


def test_truncated_gzip_rejected(backups):
    p = backups / f"hub-{STAMP}.db.gz"
    p.write_bytes(p.read_bytes()[:-20])
    with pytest.raises(ob.BackupError, match="gzip"):
        ob.verify_hub_gz(p)


def test_corrupt_sqlite_rejected(tmp_path):
    p = tmp_path / "hub.db.gz"
    p.write_bytes(gzip.compress(b"this is not a sqlite database" * 100))
    with pytest.raises(ob.BackupError):
        ob.verify_hub_gz(p)


def test_verify_returns_table_count(backups):
    assert ob.verify_hub_gz(backups / f"hub-{STAMP}.db.gz") == 2


@pytest.mark.parametrize("bad", [
    "", "ABCD1234", "0x" + "A" * 38, "user@example.com", "A" * 39, "A" * 41, "G" * 40, "AB" * 20 + "00",
])
def test_invalid_fingerprint_rejected(bad):
    with pytest.raises(ob.BackupError):
        ob.normalize_fingerprint(bad)


def test_fingerprint_normalised():
    fpr = "0123456789abcdef0123456789abcdef01234567"
    spaced = " ".join(fpr[i:i + 4] for i in range(0, 40, 4))
    assert ob.normalize_fingerprint(spaced) == fpr.upper()


def test_upload_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OFFSITE_BACKUP_UPLOAD", raising=False)
    assert ob.upload_enabled(False) is False
    assert ob.upload_enabled(True) is True
    monkeypatch.setenv("OFFSITE_BACKUP_UPLOAD", "1")
    assert ob.upload_enabled(False) is True


def test_upload_requires_full_config():
    with pytest.raises(ob.BackupError):
        ob.s3_config_from_env({})
    with pytest.raises(ob.BackupError):
        ob.s3_config_from_env({"OFFSITE_S3_BUCKET": "b", "OFFSITE_S3_PREFIX": "p"})  # no endpoint/region
    with pytest.raises(ob.BackupError):
        ob.s3_config_from_env({"OFFSITE_S3_BUCKET": "b", "OFFSITE_S3_REGION": "r"})  # no prefix
    assert ob.s3_config_from_env({"OFFSITE_S3_BUCKET": "b", "OFFSITE_S3_REGION": "r",
                                  "OFFSITE_S3_PREFIX": "/p/"}).prefix == "p"


@pytest.mark.parametrize("bad", ["", "/", "a/../b", "..", "a//b", "a\\b"])
def test_unsafe_prefix_rejected(bad):
    with pytest.raises(ob.BackupError):
        ob.normalize_prefix(bad)


def test_cli_backup_does_not_upload_without_flag(backups, tmp_path, monkeypatch, capsys):
    """Without the flag the run must fail on gpg/fingerprint before any S3 client could be built."""
    monkeypatch.delenv("OFFSITE_BACKUP_UPLOAD", raising=False)
    monkeypatch.setattr(ob, "make_s3_client", lambda cfg: pytest.fail("S3 client must not be created"))
    rc = ob.main(["backup", "--backup-dir", str(backups), "--out", str(tmp_path / "o"),
                  "--fingerprint", "not-a-fingerprint"])
    assert rc == 2


def test_upload_flag_without_config_fails_before_encrypting(backups, tmp_path, monkeypatch):
    for k in ("OFFSITE_S3_BUCKET", "OFFSITE_S3_ENDPOINT", "OFFSITE_S3_REGION", "OFFSITE_S3_PREFIX"):
        monkeypatch.delenv(k, raising=False)
    out = tmp_path / "o"
    rc = ob.main(["--gpg", sys.executable, "backup", "--backup-dir", str(backups), "--out", str(out),
                  "--fingerprint", "0123456789ABCDEF0123456789ABCDEF01234567", "--upload"])
    assert rc == 2 and not out.exists()


# ------------------------------------------------------------------ retention (no gpg needed)

def _seed(client, stamps, extra=()):
    for st in stamps:
        for n in (f"hub-{st}.db.gz.gpg", f"env-{st}.bak.gpg", f"manifest-{st}.json"):
            client.objects[f"{CFG.prefix}/{n}"] = b"x"
    for k in extra:
        client.objects[k] = b"x"


def test_prune_is_prefix_scoped():
    c = MockS3()
    stamps = ["20261220-000000", "20261221-000000", "20261222-000000", "20261223-000000"]
    others = [
        "ajs/prod2/hub-20200101-000000.db.gz.gpg",       # sibling prefix sharing a leading string
        "ajs/hub-20200101-000000.db.gz.gpg",             # parent prefix
        "other/hub-20200101-000000.db.gz.gpg",
        "ajs/prod/nested/hub-20200101-000000.db.gz.gpg",  # deeper than the prefix
        "ajs/prod/notes.txt",                             # not ours
    ]
    _seed(c, stamps, others)
    deleted = ob.prune_remote(c, CFG)
    assert len(deleted) == 6
    assert all(k.startswith("ajs/prod/") and "nested" not in k for k in deleted)
    assert not any("20261222" in k or "20261223" in k for k in deleted)
    for k in others:
        assert k in c.objects


# ------------------------------------------------------------------ gpg-backed

@needs_gpg
def test_full_roundtrip_encrypt_manifest_upload_drill(backups, tmp_path, keys):
    out = tmp_path / "out"
    pair = ob.find_pair(backups)
    mpath = ob.encrypt_pair(pair, out, keys["fpr"], GPG, keys["vm"])
    assert sorted(p.name for p in out.iterdir()) == [
        f"env-{STAMP}.bak.gpg", f"hub-{STAMP}.db.gz.gpg", f"manifest-{STAMP}.json"]
    manifest = ob.load_manifest(mpath)
    assert manifest["recipient_fingerprint"] == keys["fpr"].upper()
    assert manifest["hub_table_count"] == 2
    ob.verify_ciphertext(out, manifest)
    if os.name != "nt":
        assert all((p.stat().st_mode & 0o777) == 0o600 for p in out.iterdir())
    assert not [p for p in out.iterdir() if p.name.startswith(".")]  # staging cleaned up

    c = MockS3()
    assert len(ob.upload_set(c, CFG, out, manifest)) == 3
    dl = tmp_path / "dl"
    got = ob.download_set(c, CFG, dl)
    res = ob.restore_drill(dl, got, GPG, keys["rec"])
    assert res == {"stamp": STAMP, "integrity": "ok", "tables": 2, "env_bytes": len("SECRET=1\n")}


@needs_gpg
def test_corrupt_inputs_never_encrypted(tmp_path, keys):
    d = tmp_path / "b"
    d.mkdir()
    (d / f"hub-{STAMP}.db.gz").write_bytes(b"junk")
    (d / f"env-{STAMP}.bak").write_text("x")
    out = tmp_path / "out"
    with pytest.raises(ob.BackupError):
        ob.encrypt_pair(ob.find_pair(d), out, keys["fpr"], GPG, keys["vm"])
    assert not out.exists() or not list(out.iterdir())


@needs_gpg
def test_unknown_fingerprint_rejected(backups, tmp_path, keys):
    with pytest.raises(ob.BackupError, match="not in the keyring"):
        ob.encrypt_pair(ob.find_pair(backups), tmp_path / "o", "0123456789ABCDEF0123456789ABCDEF01234567",
                        GPG, keys["vm"])


@needs_gpg
def test_private_key_on_vm_refused(backups, tmp_path, keys):
    with pytest.raises(ob.BackupError, match="private key"):
        ob.encrypt_pair(ob.find_pair(backups), tmp_path / "o", keys["fpr"], GPG, keys["rec"])


@needs_gpg
def test_digest_mismatch_rejected_on_download(backups, tmp_path, keys):
    out = tmp_path / "out"
    mpath = ob.encrypt_pair(ob.find_pair(backups), out, keys["fpr"], GPG, keys["vm"])
    c = MockS3()
    ob.upload_set(c, CFG, out, ob.load_manifest(mpath))
    k = f"{CFG.prefix}/hub-{STAMP}.db.gz.gpg"
    c.objects[k] = c.objects[k][:-1] + bytes([c.objects[k][-1] ^ 1])
    with pytest.raises(ob.BackupError, match="SHA-256 mismatch"):
        ob.download_set(c, CFG, tmp_path / "dl")


@needs_gpg
def test_upload_refuses_tampered_local_ciphertext(backups, tmp_path, keys):
    out = tmp_path / "out"
    mpath = ob.encrypt_pair(ob.find_pair(backups), out, keys["fpr"], GPG, keys["vm"])
    (out / f"env-{STAMP}.bak.gpg").write_bytes(b"tampered")
    c = MockS3()
    with pytest.raises(ob.BackupError, match="mismatch"):
        ob.upload_set(c, CFG, out, ob.load_manifest(mpath))
    assert not c.objects


@needs_gpg
def test_manifest_with_hostile_name_rejected(backups, tmp_path, keys):
    out = tmp_path / "out"
    mpath = ob.encrypt_pair(ob.find_pair(backups), out, keys["fpr"], GPG, keys["vm"])
    m = json.loads(mpath.read_text())
    m["files"][0]["name"] = "../../evil"
    with pytest.raises(ob.BackupError, match="not allowed"):
        ob.validate_manifest(m)


@needs_gpg
def test_drill_detects_wrong_plaintext(backups, tmp_path, keys):
    out = tmp_path / "out"
    mpath = ob.encrypt_pair(ob.find_pair(backups), out, keys["fpr"], GPG, keys["vm"])
    m = ob.load_manifest(mpath)
    m["files"][1]["plaintext_sha256"] = "0" * 64
    with pytest.raises(ob.BackupError, match="plaintext digest mismatch"):
        ob.restore_drill(out, m, GPG, keys["rec"])


@needs_gpg
def test_cli_backup_without_upload_creates_no_s3_client(backups, tmp_path, keys, monkeypatch):
    monkeypatch.delenv("OFFSITE_BACKUP_UPLOAD", raising=False)
    monkeypatch.setattr(ob, "make_s3_client", lambda cfg: pytest.fail("S3 client must not be created"))
    out = tmp_path / "out"
    rc = ob.main(["--gpg", GPG, "--gpg-homedir", str(keys["vm"]), "backup", "--backup-dir", str(backups),
                  "--out", str(out), "--fingerprint", keys["fpr"]])
    assert rc == 0 and (out / f"manifest-{STAMP}.json").is_file()
    rc = ob.main(["--gpg", GPG, "--gpg-homedir", str(keys["rec"]), "drill", "--from-dir", str(out)])
    assert rc == 0


@needs_gpg
def test_cli_upload_flow_prunes_with_mock(backups, tmp_path, keys, monkeypatch):
    c = MockS3()
    _seed(c, ["20200101-000000", "20200102-000000"])
    monkeypatch.setattr(ob, "make_s3_client", lambda cfg: c)
    for k, v in {"OFFSITE_S3_BUCKET": "b", "OFFSITE_S3_REGION": "r", "OFFSITE_S3_PREFIX": "ajs/prod"}.items():
        monkeypatch.setenv(k, v)
    rc = ob.main(["--gpg", GPG, "--gpg-homedir", str(keys["vm"]), "backup", "--backup-dir", str(backups),
                  "--out", str(tmp_path / "out"), "--fingerprint", keys["fpr"], "--upload", "--retention", "2"])
    assert rc == 0
    assert f"ajs/prod/manifest-{STAMP}.json" in c.objects
    assert "ajs/prod/manifest-20200101-000000.json" not in c.objects
    assert "ajs/prod/manifest-20200102-000000.json" in c.objects
