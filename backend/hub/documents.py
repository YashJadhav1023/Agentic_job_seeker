"""Document Vault for non-resume application attachments with strict 3-tier safety.

Tiers (enforced in code, never just UI):
- auto:    cover_letter, certifications, degree, photo, portfolio
           Safe to attach automatically when a form requests that document.
- ask:     payslips, offer_letter, relieving_letter
           NEVER auto-attached silently. Always prompts the owner via in-app approval
           showing document type, filename, company, and job title.
- blocked: pan, aadhaar, passport, form16, bank_details
           Rejected at upload time AND never auto-attached (manual employer upload only).

Files are stored under data/documents/ (0700) with magic-byte, extension, size (5 MB),
and path-traversal verification. Metadata lives in SQLite table `documents`.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
from typing import Literal

import core

MAX_DOC_BYTES = 5 * 1024 * 1024

DOC_TYPES: dict[str, dict] = {
    # --- Safe to auto-attach when asked
    "cover_letter": {
        "tier": "auto",
        "label": "Cover letter",
        "description": "General cover letter attached when a form asks for one.",
        "exts": (".pdf", ".docx", ".doc"),
    },
    "certifications": {
        "tier": "auto",
        "label": "Certifications",
        "description": "Cloud / Kubernetes / Terraform certificates (combined or primary PDF).",
        "exts": (".pdf", ".png", ".jpg", ".jpeg"),
    },
    "degree": {
        "tier": "auto",
        "label": "Degree / Marksheets",
        "description": "Degree certificate, provisional certificate, or transcripts.",
        "exts": (".pdf", ".png", ".jpg", ".jpeg"),
    },
    "photo": {
        "tier": "auto",
        "label": "Passport-size photo",
        "description": "Headshot image used on Indian ATS portals (Keka, Zoho, etc.).",
        "exts": (".jpg", ".jpeg", ".png"),
    },
    "portfolio": {
        "tier": "auto",
        "label": "Portfolio / Architecture PDF",
        "description": "Optional project case study or architecture summary.",
        "exts": (".pdf",),
    },
    # --- Always prompt owner before attaching
    "payslips": {
        "tier": "ask",
        "label": "Last 3 months' payslips",
        "description": "HR / offer-stage only. The bot always asks your approval first.",
        "exts": (".pdf",),
    },
    "offer_letter": {
        "tier": "ask",
        "label": "Offer / Appraisal letter",
        "description": "Current offer, appointment, or hike letter. Always asks first.",
        "exts": (".pdf",),
    },
    "relieving_letter": {
        "tier": "ask",
        "label": "Relieving / Experience letter",
        "description": "Previous employer experience letter. Always asks first.",
        "exts": (".pdf",),
    },
    # --- Strictly blocked (manual only)
    "pan": {
        "tier": "blocked",
        "label": "PAN Card",
        "description": "Sensitive KYC document — never stored here or auto-uploaded.",
        "exts": (),
    },
    "aadhaar": {
        "tier": "blocked",
        "label": "Aadhaar Card",
        "description": "Sensitive KYC document — never stored here or auto-uploaded.",
        "exts": (),
    },
    "passport": {
        "tier": "blocked",
        "label": "Passport",
        "description": "Sensitive ID document — never stored here or auto-uploaded.",
        "exts": (),
    },
    "form16": {
        "tier": "blocked",
        "label": "Form 16 / UAN / PF statement",
        "description": "Sensitive tax/PF record — never stored here or auto-uploaded.",
        "exts": (),
    },
    "bank_details": {
        "tier": "blocked",
        "label": "Cancelled cheque / Bank details",
        "description": "Sensitive banking document — never stored here or auto-uploaded.",
        "exts": (),
    },
}

_EXT_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

_TABLE = """CREATE TABLE IF NOT EXISTS documents(
  doc_type TEXT PRIMARY KEY,
  tier TEXT NOT NULL,
  filename TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  mime_type TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
)"""


def _ensure(db) -> None:
    db.execute(_TABLE)


def docs_dir() -> Path:
    d = (core.ROOT / "data" / "documents").resolve()
    d.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass
    return d


def _safe_doc_type(doc_type: str) -> tuple[str, dict]:
    key = str(doc_type or "").strip().lower()
    spec = DOC_TYPES.get(key)
    if not spec:
        raise ValueError(f"Unsupported document type: {key or '(empty)'}")
    return key, spec


def _safe_filename(raw: str, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(raw or "document").stem).strip("._") or "document"
    return stem[:60] + ext


def _magic_matches(ext: str, data: bytes) -> bool:
    if not data:
        return False
    if ext == ".pdf":
        return data.startswith(b"%PDF-")
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == ".docx":
        return data.startswith(b"PK\x03\x04")
    if ext == ".doc":
        return data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    return False


def _resolve_stored(stored_name: str) -> Path:
    base = docs_dir()
    name = Path(str(stored_name or "")).name
    if not name or name != stored_name:
        raise ValueError("Invalid stored document name")
    resolved = (base / name).resolve()
    if resolved == base or not resolved.is_relative_to(base):
        raise ValueError("Invalid stored document path")
    return resolved


def tier_of(doc_type: str) -> Literal["auto", "ask", "blocked"] | None:
    spec = DOC_TYPES.get(str(doc_type or "").strip().lower())
    return spec["tier"] if spec else None


def save_upload(doc_type: str, data: bytes, filename: str) -> dict:
    """Validate and atomically store a document in the vault. Rejects blocked KYC types."""
    key, spec = _safe_doc_type(doc_type)
    if spec["tier"] == "blocked":
        raise PermissionError(
            f"{spec['label']} is a sensitive KYC/banking document and cannot be stored in the vault. "
            "Upload it directly on the employer portal when required."
        )
    if not data:
        raise ValueError("Uploaded file is empty")
    if len(data) > MAX_DOC_BYTES:
        raise ValueError("Document must be <= 5 MB")
    ext = Path(filename or "").suffix.lower()
    if ext not in spec["exts"]:
        allowed = ", ".join(spec["exts"])
        raise ValueError(f"{spec['label']} must be one of: {allowed}")
    if not _magic_matches(ext, data):
        raise ValueError(f"File contents do not match {ext}")

    orig = _safe_filename(filename, ext)
    stored_name = f"{key}{ext}"
    base = docs_dir()
    dest = _resolve_stored(stored_name)
    # Remove any prior file for this doc_type with a different extension.
    for old_ext in spec["exts"]:
        old_path = base / f"{key}{old_ext}"
        if old_path != dest and old_path.exists():
            old_path.unlink(missing_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".upload")
    tmp.write_bytes(data)
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    tmp.replace(dest)

    now = core.now_iso()
    digest = hashlib.sha256(data).hexdigest()
    mime = _EXT_MIME[ext]
    with core.db() as db:
        _ensure(db)
        db.execute(
            """INSERT INTO documents(doc_type, tier, filename, stored_name, mime_type, size_bytes, sha256, uploaded_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(doc_type) DO UPDATE SET
                 tier=excluded.tier, filename=excluded.filename, stored_name=excluded.stored_name,
                 mime_type=excluded.mime_type, size_bytes=excluded.size_bytes,
                 sha256=excluded.sha256, updated_at=excluded.updated_at""",
            (key, spec["tier"], orig, stored_name, mime, len(data), digest, now, now),
        )
    return get_entry(key) or {}


def get_entry(doc_type: str) -> dict | None:
    key, spec = _safe_doc_type(doc_type)
    if spec["tier"] == "blocked":
        return None
    with core.db() as db:
        _ensure(db)
        row = db.execute("SELECT * FROM documents WHERE doc_type=?", (key,)).fetchone()
    if not row:
        return None
    try:
        path = _resolve_stored(row["stored_name"])
    except ValueError:
        return None
    if not path.is_file():
        return None
    return {
        "doc_type": row["doc_type"],
        "tier": row["tier"],
        "label": spec["label"],
        "description": spec["description"],
        "filename": row["filename"],
        "mime_type": row["mime_type"],
        "size_bytes": int(row["size_bytes"] or 0),
        "sha256": str(row["sha256"] or "")[:16],
        "uploaded_at": row["uploaded_at"],
        "updated_at": row["updated_at"],
        "exists": True,
    }


def get_file(doc_type: str) -> tuple[Path, dict] | None:
    key, spec = _safe_doc_type(doc_type)
    if spec["tier"] == "blocked":
        return None
    with core.db() as db:
        _ensure(db)
        row = db.execute("SELECT * FROM documents WHERE doc_type=?", (key,)).fetchone()
    if not row:
        return None
    path = _resolve_stored(row["stored_name"])
    if not path.is_file():
        return None
    return path, {
        "doc_type": key,
        "tier": row["tier"],
        "filename": row["filename"],
        "mime_type": row["mime_type"],
        "size_bytes": int(row["size_bytes"] or 0),
    }


def delete_doc(doc_type: str) -> bool:
    key, spec = _safe_doc_type(doc_type)
    if spec["tier"] == "blocked":
        return False
    removed = False
    with core.db() as db:
        _ensure(db)
        row = db.execute("SELECT stored_name FROM documents WHERE doc_type=?", (key,)).fetchone()
        if row:
            try:
                _resolve_stored(row["stored_name"]).unlink(missing_ok=True)
            except ValueError:
                pass
            db.execute("DELETE FROM documents WHERE doc_type=?", (key,))
            removed = True
    return removed


def list_all() -> dict:
    """Return every supported category (auto, ask, blocked) merged with current uploaded state."""
    stored: dict[str, dict] = {}
    with core.db() as db:
        _ensure(db)
        rows = db.execute("SELECT * FROM documents").fetchall()
    for row in rows:
        key = row["doc_type"]
        spec = DOC_TYPES.get(key)
        if not spec or spec["tier"] == "blocked":
            continue
        try:
            path = _resolve_stored(row["stored_name"])
        except ValueError:
            continue
        if not path.is_file():
            continue
        stored[key] = {
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "size_bytes": int(row["size_bytes"] or 0),
            "sha256": str(row["sha256"] or "")[:16],
            "uploaded_at": row["uploaded_at"],
            "updated_at": row["updated_at"],
            "exists": True,
        }
    items = []
    for key, spec in DOC_TYPES.items():
        meta = stored.get(key) or {"exists": False}
        items.append({
            "doc_type": key,
            "tier": spec["tier"],
            "label": spec["label"],
            "description": spec["description"],
            "allowed_exts": list(spec["exts"]),
            **meta,
        })
    return {"documents": items, "max_bytes": MAX_DOC_BYTES}


def vault_paths() -> dict[str, dict]:
    """Return {doc_type: {path, tier, filename}} for auto/ask documents currently stored on disk."""
    out: dict[str, dict] = {}
    try:
        with core.db() as db:
            _ensure(db)
            rows = db.execute("SELECT doc_type, tier, filename, stored_name FROM documents").fetchall()
        for row in rows:
            key = row["doc_type"]
            if tier_of(key) not in ("auto", "ask"):
                continue
            path = _resolve_stored(row["stored_name"])
            if path.is_file():
                out[key] = {"path": str(path), "tier": row["tier"], "filename": row["filename"]}
    except Exception:  # noqa: BLE001 - vault lookup must never break apply runs
        return {}
    return out
