#!/usr/bin/env python3
"""Allocate application attempts and update the existing tracker safely.

Posting identity answers which vacancy this is; application_id identifies one
attempt, including a later attempt at that same vacancy. Manifests reserve unique
document paths before drafting. Only record adds a completed draft to the CSV.
All mutations share an OS lock and CSV replacements are atomic. An interrupted
record/adopt can be retried using the saved application_id/request_id; no legacy
row or archive is automatically migrated. This tool never fetches or submits.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

if __package__:
    from .job_key import canonical_posting_url, make_identity, same_posting_identity
    from .rank_state import StateError, state_lock
else:
    from job_key import canonical_posting_url, make_identity, same_posting_identity
    from rank_state import StateError, state_lock

ROOT = Path(__file__).resolve().parent.parent
FIELDS = "date company sector role role_type channel status contact_person fit_rating notes cv_file cover_letter_file source deadline".split()
IDENTITY_FIELDS = ["application_id", "posting_id", "archive_dir"]
STATUSES = {"drafted", "applied", "interview", "offer", "hired", "rejected", "no_response", "offer_declined", "withdrawn"}
FINAL = {"hired", "rejected", "no_response", "offer_declined", "withdrawn"}
APP_ID = re.compile(r"app-[a-f0-9]{32}\Z")
POSTING_ID = re.compile(r"posting-[a-f0-9]{20}\Z")


class HistoryError(ValueError):
    def __init__(self, message, code="invalid_history"):
        super().__init__(message)
        self.code = code


def normalize_status(value):
    return value.strip().lower().replace(" ", "_")


def row_token(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def atomic_write(path, content):
    """Replace one file after a complete, flushed write in the same directory."""
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise HistoryError(f"cannot read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise HistoryError(f"{path}: expected a JSON object")
    return value


class History:
    def __init__(self, root=ROOT, lock_timeout=10.0):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise HistoryError("workspace must be an existing directory", "invalid_path")
        if not math.isfinite(lock_timeout) or lock_timeout < 0:
            raise HistoryError("lock timeout must be finite and non-negative", "invalid_input")
        self.timeout = lock_timeout
        self.tracker = self.path("job_search_tracker.csv")
        self.archives = self.path("documents/applications")

    def path(self, value):
        path = (self.root / value).resolve()
        try:
            path.relative_to(self.root)
        except ValueError:
            raise HistoryError(f"path escapes workspace: {value}", "invalid_path") from None
        return path

    def relative(self, path):
        return self.path(path).relative_to(self.root).as_posix()

    def lock(self):
        # Check the lock itself: a local symlink must not redirect lock writes.
        self.path(self.tracker.with_name(f".{self.tracker.name}.lock"))
        return state_lock(self.tracker, self.timeout)

    def read_tracker(self):
        if not self.tracker.exists():
            return list(FIELDS), []
        with self.tracker.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            fields = reader.fieldnames
            if not fields or len(set(fields)) != len(fields) or any(not field for field in fields):
                raise HistoryError("tracker must have unique, non-empty column names")
            if not {"company", "role", "status"}.issubset(fields):
                raise HistoryError("tracker is missing company, role or status columns")
            rows = []
            ids = set()
            for number, row in enumerate(reader, 1):
                if None in row:
                    raise HistoryError(f"tracker row {number} has more fields than its header")
                row = {field: value if value is not None else "" for field, value in row.items()}
                ident = row.get("application_id", "")
                if ident and (not APP_ID.fullmatch(ident) or ident in ids):
                    raise HistoryError(f"tracker row {number} has an invalid or duplicate application_id")
                if ident:
                    ids.add(ident)
                if row.get("posting_id") and not POSTING_ID.fullmatch(row["posting_id"]):
                    raise HistoryError(f"tracker row {number} has an invalid posting_id")
                if row.get("archive_dir"):
                    self.archive_path(row["archive_dir"])
                rows.append(row)
            return fields, rows

    def write_tracker(self, fields, rows):
        import io
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        atomic_write(self.tracker, output.getvalue().encode("utf-8"))

    def archive_path(self, value):
        path = self.path(value)
        # Only one application directory directly below this workspace's archive.
        if path.parent != self.archives or path == self.archives:
            raise HistoryError(f"archive_dir must be a direct child of documents/applications: {value}", "invalid_path")
        return path

    def manifests(self):
        if not self.archives.exists():
            return []
        result, ids, requests = [], set(), set()
        for file in sorted(self.archives.glob("*/application.json")):
            self.path(file)
            item = read_json(file)
            ident, request = item.get("application_id"), item.get("request_id")
            if item.get("version") != 1 or not isinstance(ident, str) or not APP_ID.fullmatch(ident):
                raise HistoryError(f"invalid application manifest: {file}")
            if not isinstance(request, str) or not request or request in requests or ident in ids:
                raise HistoryError(f"duplicate or invalid manifest identity: {file}")
            for field in ("company", "role", "source", "document_key", "archive_dir"):
                if not isinstance(item.get(field), str):
                    raise HistoryError(f"invalid manifest field {field}: {file}")
            for field in ("portal", "source_id", "canonical_url"):
                if item.get(field) is not None and not isinstance(item[field], str):
                    raise HistoryError(f"invalid manifest field {field}: {file}")
            if item.get("posting_id") and (not isinstance(item["posting_id"], str) or not POSTING_ID.fullmatch(item["posting_id"])):
                raise HistoryError(f"invalid posting_id: {file}")
            if not re.fullmatch(r"[a-z0-9_-]+", item["document_key"]):
                raise HistoryError(f"invalid document key: {file}")
            if self.archive_path(item["archive_dir"]) != file.parent.resolve():
                raise HistoryError(f"manifest does not belong to its archive: {file}")
            ids.add(ident)
            requests.add(request)
            result.append(item)
        return result

    def get(self, application_id):
        if not APP_ID.fullmatch(application_id):
            raise HistoryError("invalid application_id", "invalid_input")
        matches = [item for item in self.manifests() if item["application_id"] == application_id]
        if len(matches) != 1:
            raise HistoryError(f"application manifest not found: {application_id}", "not_found")
        return matches[0]

    @staticmethod
    def same_posting(left, right):
        return same_posting_identity(left, right)

    def public(self, manifest, row=None):
        value = dict(manifest)
        value.update(cv_stem=f"cv/main_{manifest['document_key']}", cover_letter_stem=f"cover_letters/cover_{manifest['document_key']}")
        self.path(value["cv_stem"])
        self.path(value["cover_letter_stem"])
        if row is not None:
            if any((row.get(field) or "") != (manifest.get(field) or "") for field in IDENTITY_FIELDS):
                raise HistoryError("tracker identity disagrees with its application manifest", "identity_conflict")
            value.update(row=row, row_token=row_token(row), recorded=True)
        else:
            value["recorded"] = False
        return value

    def create_manifest(self, company, role, source, portal, source_id, request_id, archive_dir=None, allow_legacy_source=False):
        if not isinstance(company, str) or not company.strip() or not isinstance(role, str) or not role.strip():
            raise HistoryError("company and role must be non-empty text", "invalid_input")
        if source and not canonical_posting_url(source) and not allow_legacy_source:
            raise HistoryError("source must be an absolute HTTP(S) posting URL or empty", "invalid_input")
        identity = make_identity(company, role, source, portal, source_id)
        if source_id and not identity["posting_id"]:
            raise HistoryError("source_id needs a portal or usable source URL", "invalid_input")
        ident = f"app-{uuid.uuid4().hex}"
        key = f"{identity['archive_key'][:80]}__{ident}"
        self.path(f"cv/main_{key}")
        self.path(f"cover_letters/cover_{key}")
        directory = self.archive_path(archive_dir or f"documents/applications/{key}")
        manifest_path = self.path(directory / "application.json")
        if manifest_path.parent != directory:
            raise HistoryError("manifest symlink escapes its application directory", "invalid_path")
        if manifest_path.exists():
            raise HistoryError("archive already belongs to an application", "archive_conflict")
        item = dict(version=1, application_id=ident, posting_id=identity["posting_id"], canonical_url=identity["canonical_url"],
                    company=company, role=role, source=source, portal=portal, source_id=source_id,
                    request_id=request_id, archive_dir=self.relative(directory), document_key=key,
                    created_at=datetime.now(timezone.utc).isoformat())
        directory.mkdir(parents=True, exist_ok=True)
        atomic_write(manifest_path, (json.dumps(item, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return item

    def allocate(self, company="", role="", source="", portal="", source_id="", request_id=None, application_id=None, new_attempt=False):
        with self.lock():
            _, rows = self.read_tracker()
            if application_id:
                if new_attempt:
                    raise HistoryError("resume application_id and --new-attempt are mutually exclusive", "invalid_input")
                item = self.get(application_id)
                if source and not self.same_posting(item, {"source": source, "portal": portal, "source_id": source_id}):
                    raise HistoryError("application_id belongs to another posting", "identity_conflict")
                return self.public(item, next((row for row in rows if row.get("application_id") == application_id), None))
            if source and not canonical_posting_url(source):
                raise HistoryError("source must be an absolute HTTP(S) posting URL or empty", "invalid_input")
            if request_id is not None and (not isinstance(request_id, str) or not request_id.strip()):
                raise HistoryError("request_id must be non-empty text", "invalid_input")
            identity = make_identity(company, role, source, portal, source_id)
            probe = {**identity, "source": source, "portal": portal, "source_id": source_id}
            manifests = self.manifests()
            if request_id:
                existing = next((item for item in manifests if item["request_id"] == request_id), None)
                if existing:
                    if existing["company"] != company or existing["role"] != role or ((identity["posting_id"] or existing.get("posting_id")) and not self.same_posting(existing, probe)):
                        raise HistoryError("request_id already belongs to different input", "identity_conflict")
                    return self.public(existing, next((row for row in rows if row.get("application_id") == existing["application_id"]), None))
            matches = [item for item in manifests if self.same_posting(item, probe)]
            legacy = [row for row in rows if not row.get("application_id") and self.same_posting(row, probe)]
            if not new_attempt:
                if legacy:
                    raise HistoryError("matching legacy tracker row needs explicit adopt; use --new-attempt only for another application", "legacy_match")
                open_items = [item for item in matches if normalize_status(next((row["status"] for row in rows if row.get("application_id") == item["application_id"]), "drafted")) not in FINAL]
                if len(open_items) > 1:
                    raise HistoryError("several open attempts match; resume an explicit application_id", "ambiguous_application")
                if open_items:
                    item = open_items[0]
                    return self.public(item, next((row for row in rows if row.get("application_id") == item["application_id"]), None))
                if matches:
                    raise HistoryError("this posting has a closed attempt; pass --new-attempt for a new application", "existing_closed")
            item = self.create_manifest(company, role, source, portal, source_id, request_id or str(uuid.uuid4()))
            return self.public(item)

    def list(self, company="", role="", application_id="", source=""):
        _, rows = self.read_tracker()
        manifests = {item["application_id"]: item for item in self.manifests()}
        results = []
        for number, row in enumerate(rows, 1):
            item = manifests.pop(row.get("application_id"), None)
            if row.get("application_id") and item is None:
                raise HistoryError(f"missing manifest for tracker row {number}; restore it before updating history", "not_found")
            value = self.public(item, row) if item else {"row": row, "row_token": row_token(row), "recorded": True,
                "application_id": row.get("application_id") or None, "archive_dir": row.get("archive_dir") or None,
                "company": row["company"], "role": row["role"], "source": row.get("source", "")}
            value["row_number"] = number
            results.append(value)
        results.extend(self.public(item) for item in manifests.values())
        return [item for item in results
                if (not company or item["company"].casefold() == company.casefold())
                and (not role or item["role"].casefold() == role.casefold())
                and (not application_id or item.get("application_id") == application_id)
                and (not source or self.same_posting(item, {"source": source}))]

    def adopt(self, number, expected_token, legacy_archive=None):
        """Explicit, compare-and-swap adoption of ONE legacy row. No file moves."""
        with self.lock():
            fields, rows = self.read_tracker()
            if number < 1 or number > len(rows):
                raise HistoryError("tracker row number no longer exists", "stale_row")
            row = rows[number - 1]
            request = f"adopt:{number}:{expected_token}"
            pending = next((item for item in self.manifests() if item["request_id"] == request), None)
            if pending and row.get("application_id") == pending["application_id"]:
                return self.public(pending, row)
            if row_token(row) != expected_token:
                raise HistoryError("tracker row changed; list and select it again", "stale_row")
            if row.get("application_id"):
                return self.public(self.get(row["application_id"]), row)
            if legacy_archive:
                directory = self.archive_path(legacy_archive)
                if not directory.is_dir():
                    raise HistoryError("explicit legacy archive must already exist", "invalid_path")
                if any(other.get("archive_dir") and self.archive_path(other["archive_dir"]) == directory for other in rows):
                    raise HistoryError("legacy archive already belongs to another tracker row", "archive_conflict")
                if pending and self.archive_path(pending["archive_dir"]) != directory:
                    raise HistoryError("this adoption already reserved a different archive; resume that reservation", "archive_conflict")
            item = pending or self.create_manifest(row["company"], row["role"], row.get("source", ""), "", "", request, legacy_archive, allow_legacy_source=True)
            for field in IDENTITY_FIELDS:
                if field not in fields:
                    fields.append(field)
                row[field] = item[field] or ""
            self.write_tracker(fields, rows)
            return self.public(item, row)

    def record(self, application_id, data):
        if not isinstance(data, dict) or set(data) - set(FIELDS):
            raise HistoryError("record data must use standard tracker fields", "invalid_input")
        for field, value in data.items():
            if not isinstance(value, str):
                raise HistoryError(f"record {field} must be text", "invalid_input")
        with self.lock():
            item = self.get(application_id)
            fields, rows = self.read_tracker()
            existing = next((row for row in rows if row.get("application_id") == application_id), None)
            for field in ("company", "role", "source"):
                if field in data and data[field] != item[field]:
                    raise HistoryError(f"{field} conflicts with application identity", "identity_conflict")
            status = normalize_status(data.get("status", "drafted"))
            if status not in STATUSES:
                raise HistoryError("unknown tracker status", "invalid_input")
            for field in ("date", "deadline"):
                if data.get(field):
                    self.check_date(data[field])
            for field in ("cv_file", "cover_letter_file"):
                if data.get(field):
                    file = self.path(data[field])
                    if not file.is_file():
                        raise HistoryError(f"{field} does not exist: {data[field]}", "invalid_path")
            if data.get("fit_rating"):
                try:
                    score = float(data["fit_rating"])
                except ValueError:
                    score = math.nan
                if not math.isfinite(score) or not 0 <= score <= 100:
                    raise HistoryError("fit_rating must be a finite number from 0 to 100", "invalid_input")
            for field in FIELDS + IDENTITY_FIELDS:
                if field not in fields:
                    fields.append(field)
            if existing is None:
                row = {field: "" for field in fields}
                row.update(data, company=item["company"], role=item["role"], source=item["source"], status=status)
                row["date"] = row.get("date") or date.today().isoformat()
                for field in IDENTITY_FIELDS:
                    row[field] = item[field] or ""
                rows.append(row)
            else:
                row = existing
                self.public(item, row)  # validate binding before any mutation
                if normalize_status(row["status"]) in FINAL:
                    raise HistoryError("closed attempts cannot be redrafted; allocate --new-attempt", "existing_closed")
                before = dict(row)
                for field in ("cv_file", "cover_letter_file", "fit_rating", "deadline"):
                    if data.get(field):
                        row[field] = data[field]
                if normalize_status(row["status"]) == "drafted" and data.get("date"):
                    row["date"] = data["date"]
                if row == before:
                    return self.public(item, row)
                self.append_note(row, "redrafted")
            self.write_tracker(fields, rows)
            return self.public(item, row)

    @staticmethod
    def check_date(value):
        try:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            raise HistoryError("date must be YYYY-MM-DD", "invalid_input") from None

    @staticmethod
    def append_note(row, note):
        if note and note not in row.get("notes", "").split(" | "):
            row["notes"] = " | ".join(filter(None, (row.get("notes", ""), note)))

    def update(self, application_id, expected_token, data):
        if not isinstance(data, dict) or not data or set(data) - {"status", "date", "note"} or any(not isinstance(value, str) for value in data.values()):
            raise HistoryError("update accepts text status, date and note fields only", "invalid_input")
        if "status" in data and normalize_status(data["status"]) not in STATUSES:
            raise HistoryError("unknown tracker status", "invalid_input")
        if "date" in data:
            self.check_date(data["date"])
        with self.lock():
            item = self.get(application_id)
            fields, rows = self.read_tracker()
            row = next((row for row in rows if row.get("application_id") == application_id), None)
            if row is None:
                raise HistoryError("application is reserved but not recorded", "not_recorded")
            self.public(item, row)  # fail closed on mismatched identity metadata
            if row_token(row) != expected_token:
                raise HistoryError("tracker row changed; list and review the update again", "stale_row")
            if "status" in data:
                status = normalize_status(data["status"])
                if normalize_status(row["status"]) == "drafted" and status != "drafted" and not data.get("date"):
                    raise HistoryError("leaving drafted requires the actual submission date", "invalid_input")
                row["status"] = status
            if "date" in data:
                if "date" not in fields:
                    fields.append("date")
                row["date"] = data["date"]
            if data.get("note"):
                if "notes" not in fields:
                    fields.append("notes")
                self.append_note(row, data["note"])
            self.write_tracker(fields, rows)
            return self.public(item, row)

    def archive(self, application_id, kind, source_file):
        """Immutable material snapshot. Same-byte retries succeed; conflicts fail."""
        with self.lock():
            item = self.get(application_id)
            source = self.path(source_file)
            if not source.is_file():
                raise HistoryError("archive source must be an existing workspace file", "invalid_path")
            if kind == "posting":
                name = "job_posting.md"
            elif kind in ("cv", "cover") and re.fullmatch(r"\.[a-zA-Z0-9]{1,10}", source.suffix):
                name = ("cv_draft" if kind == "cv" else "cover_letter") + source.suffix.lower()
            else:
                raise HistoryError("unknown archive kind or unsafe source extension", "invalid_input")
            directory = self.archive_path(item["archive_dir"])
            target = self.path(directory / name)
            if target.parent != directory:
                raise HistoryError("snapshot symlink escapes its application directory", "invalid_path")
            content = source.read_bytes()
            if target.exists():
                if target.read_bytes() != content:
                    raise HistoryError(f"archived {name} differs; the existing snapshot was preserved", "archive_conflict")
                return {"path": self.relative(target), "written": False}
            atomic_write(target, content)
            return {"path": self.relative(target), "written": True}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="workspace (default: repository root)")
    parser.add_argument("--lock-timeout", type=float, default=10.0)
    sub = parser.add_subparsers(dest="command", required=True)
    allocate = sub.add_parser("allocate", help="reserve unique paths; no tracker row until record")
    for field in ("company", "role", "source", "portal", "source-id", "request-id", "application-id"):
        allocate.add_argument(f"--{field}", default="")
    allocate.add_argument("--new-attempt", action="store_true")
    listing = sub.add_parser("list", help="read attempts and exact row tokens; never migrate")
    for field in ("company", "role", "source", "application-id"):
        listing.add_argument(f"--{field}", default="")
    adopt = sub.add_parser("adopt", help="explicitly tag one legacy row; no archive moves")
    adopt.add_argument("--row", type=int, required=True)
    adopt.add_argument("--expected-token", required=True)
    adopt.add_argument("--legacy-archive")
    for command in ("record", "update"):
        child = sub.add_parser(command)
        child.add_argument("--application-id", required=True)
        child.add_argument("--data", type=Path, required=True, help="workspace JSON file; never shell-interpolate its content")
        if command == "update":
            child.add_argument("--expected-token", required=True)
    archive = sub.add_parser("archive")
    archive.add_argument("--application-id", required=True)
    archive.add_argument("--kind", choices=("posting", "cv", "cover"), required=True)
    archive.add_argument("--file", required=True)
    args = parser.parse_args(argv)
    try:
        history = History(args.root, args.lock_timeout)
        if args.command == "allocate":
            result = history.allocate(args.company, args.role, args.source, args.portal, args.source_id,
                                      args.request_id or None, args.application_id or None, args.new_attempt)
        elif args.command == "list":
            result = {"applications": history.list(args.company, args.role, args.application_id, args.source)}
        elif args.command == "adopt":
            result = history.adopt(args.row, args.expected_token, args.legacy_archive)
        elif args.command == "record":
            result = history.record(args.application_id, read_json(history.path(args.data)))
        elif args.command == "update":
            result = history.update(args.application_id, args.expected_token, read_json(history.path(args.data)))
        else:
            result = history.archive(args.application_id, args.kind, args.file)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (HistoryError, StateError, OSError, UnicodeError, csv.Error, ValueError) as exc:
        print(json.dumps({"error": {"code": getattr(exc, "code", "history_io_error"), "message": str(exc)}}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
