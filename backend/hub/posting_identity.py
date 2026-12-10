"""Share posting identity with the vendored search framework without duplicating it."""
from __future__ import annotations

from collections import defaultdict
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "_jobhub_posting_keys", Path(__file__).resolve().parent.parent / "ai-job-search" / "tools" / "job_key.py")
if _spec is None or _spec.loader is None:
    raise ImportError("The job search identity helper is missing")
_keys = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_keys)
canonical_posting_url = _keys.canonical_posting_url


def identity(job: dict) -> dict:
    source = str(job.get("source") or "").strip().lower().removesuffix("-search")
    identifier = str(job.get("ext_id") or "").strip()
    if source.startswith("jobspy-"):
        source = source.removeprefix("jobspy-")
        prefix = {"linkedin": "li-", "naukri": "nk-", "indeed": "in-", "glassdoor": "gd-"}.get(source)
        if prefix:
            identifier = identifier.removeprefix(prefix)
    result = _keys.make_identity(job.get("company") or "", job.get("title") or "", job.get("url") or "",
                                 portal=source, source_id=identifier)
    result["explicit_source"] = source if identifier else ""
    return result


class PostingIndex:
    """Use source IDs/URLs first, and legacy names only when an identifier is absent."""
    def __init__(self, rows=()):
        self.by_id = {}
        self.by_url = defaultdict(list)
        self.by_legacy = {}
        self.legacy_only = {}
        for row in rows:
            self.add(row)

    def add(self, row: dict) -> None:
        key = identity(row)
        if key["posting_id"]:
            self.by_id.setdefault(key["posting_id"], row)
        if key["canonical_url"]:
            self.by_url[key["canonical_url"]].append((key, row))
        if row.get("company") and row.get("title"):
            self.by_legacy.setdefault(key["archive_key"], row)
            if not key["posting_id"]:
                self.legacy_only.setdefault(key["archive_key"], row)

    def find(self, row: dict) -> dict | None:
        key = identity(row)
        if key["posting_id"] and key["posting_id"] in self.by_id:
            return self.by_id[key["posting_id"]]
        for existing, record in self.by_url.get(key["canonical_url"], ()):
            # Two explicitly identified requisitions stay distinct even when
            # providers supply a generic shared careers URL.
            if key["explicit_source"] and existing["explicit_source"]:
                continue
            return record
        if row.get("company") and row.get("title"):
            names = self.legacy_only if key["posting_id"] else self.by_legacy
            return names.get(key["archive_key"])
        return None
