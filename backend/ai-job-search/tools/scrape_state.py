#!/usr/bin/env python3
"""Keep /scrape's growing history out of the agent context.

Pass a JSON array of search hits to `candidates` before fetching details, then
pass the enriched entries to `store`. Both commands deduplicate against the
current history and tracker; `store` writes the history atomically.
"""

import argparse
import json
import math
import sys
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .job_key import canonical_posting_url, make_identity
    from .rank_state import STATE, TRACKER, load_state, norm, posting_identifiers, posting_matches, save_state, state_lock, tracker_index
else:
    from job_key import canonical_posting_url, make_identity
    from rank_state import STATE, TRACKER, load_state, norm, posting_identifiers, posting_matches, save_state, state_lock, tracker_index


def read_jobs(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("results")
    if not isinstance(data, list):
        raise ValueError("results must be a JSON array of jobs")
    return data


def identity(job: dict) -> tuple[str, tuple[str, str]]:
    for field in ("title", "company", "url"):
        if not isinstance(job.get(field), str) or not job[field].strip():
            raise ValueError(f"job needs a non-empty {field}")
    url = job["url"].strip()
    canonical = canonical_posting_url(url)
    if not canonical:
        raise ValueError(f"job has an invalid posting URL: {url}")
    return canonical, (norm(job["company"]), norm(job["title"]))


def normalized_job(job):
    """Validate identity supplied by a portal and keep its stable namespaced ID."""
    url, pair = identity(job)
    portal = job.get("portal") or ""
    source_id = job.get("source_id", job.get("id", ""))
    if source_id is None:
        source_id = ""
    if not isinstance(portal, str) or isinstance(source_id, bool) or not isinstance(source_id, (str, int)):
        raise ValueError("portal and source_id must be text identifiers")
    source_id = str(source_id)
    result = make_identity(job["company"], job["title"], url, portal, source_id)
    if job.get("posting_id") and job["posting_id"] != result["posting_id"]:
        raise ValueError("posting_id disagrees with the posting URL/source ID")
    return {**job, "portal": portal, "source_id": source_id,
            "posting_id": result["posting_id"], "canonical_url": result["canonical_url"]}, pair, result["state_key"]


def add_to_index(entry, index):
    for identifier in posting_identifiers(entry):
        index.setdefault(identifier, []).append(entry)


def select(jobs: list, seen: dict, tracker, *, strict: bool = False) -> tuple[list[dict], dict]:
    seen_ids, pairs, legacy_pairs = {}, set(), set()
    for entry in seen.values():
        if not isinstance(entry, dict):
            raise ValueError("job_scraper/seen_jobs.json contains a non-object entry")
        pair = (norm(entry.get("company")), norm(entry.get("title")))
        pairs.add(pair)
        if not posting_identifiers(entry):
            legacy_pairs.add(pair)
        add_to_index(entry, seen_ids)
    # Compatibility for older callers that already supplied only legacy pairs.
    tracked_pairs, legacy_tracked, tracked_ids = (tracker, tracker, {}) if isinstance(tracker, set) else tracker

    selected = []
    counts = {"already_seen": 0, "already_applied": 0, "repeated_in_batch": 0, "invalid": []}
    batch_ids, batch_pairs, batch_legacy = {}, set(), set()
    for index, job in enumerate(jobs):
        try:
            if not isinstance(job, dict):
                raise ValueError("job is not an object")
            normalized, pair, _ = normalized_job(job)
            if not job.get("posting_id"):
                # A derived lookup ID is not a stored declaration. Preserve URL
                # continuity when an older/partial hit lacks the portal ID.
                normalized.pop("posting_id", None)
            identifiers = posting_identifiers(normalized)
        except ValueError as exc:
            if strict:
                raise ValueError(f"job {index + 1}: {exc}") from exc
            counts["invalid"].append({"index": index, "error": str(exc)})
            continue
        if posting_matches(normalized, seen_ids) or pair in legacy_pairs or (not identifiers and pair in pairs):
            counts["already_seen"] += 1
        elif posting_matches(normalized, tracked_ids) or pair in legacy_tracked or (not identifiers and pair in tracked_pairs):
            counts["already_applied"] += 1
        elif posting_matches(normalized, batch_ids) or pair in batch_legacy or (not identifiers and pair in batch_pairs):
            counts["repeated_in_batch"] += 1
        else:
            selected.append(job)
            batch_pairs.add(pair)
            if not identifiers:
                batch_legacy.add(pair)
            add_to_index(normalized, batch_ids)
    return selected, counts


def run(args) -> int:
    if args.command == "store":
        args.state.parent.mkdir(parents=True, exist_ok=True)
        with state_lock(args.state, getattr(args, "lock_timeout", 10.0)):
            return _run(args)
    return _run(args)


def _run(args) -> int:
    if args.state.exists():
        doc, seen = load_state(args.state)
    else:
        doc = {"seen": {}}
        seen = doc["seen"]
    if args.command == "history":
        domain = (args.domain or "").lower().strip(".")
        if not args.portal or not domain:
            raise ValueError("history needs --portal and --domain")
        count = 0
        for entry in seen.values():
            if not isinstance(entry, dict):
                continue
            if entry.get("portal") == args.portal:
                count += 1
            elif not entry.get("portal"):
                url = entry.get("url")
                try:
                    host = (urlsplit(url if isinstance(url, str) else "").hostname or "").lower()
                except ValueError:
                    continue
                if host == domain or host.endswith("." + domain):
                    count += 1
        print(json.dumps({"portal": args.portal, "prior_entries": count}))
        return 0

    jobs = read_jobs(args.results)
    selected, counts = select(jobs, seen, tracker_index(args.tracker), strict=args.command == "store")
    if args.command == "candidates":
        print(json.dumps({"selected": selected, **counts}, ensure_ascii=False))
        return 0

    added = []
    for job in selected:
        for field in ("first_seen", "posted_date", "deadline", "fit", "status", "portal", "source"):
            if field not in job:
                raise ValueError(f"job needs {field} before storage")
        if job["fit"] not in ("high", "medium", "low") or job["status"] not in ("new", "skipped", "expired"):
            raise ValueError("job has an invalid fit or status")
        if job["source"] not in ("cli", "websearch") or not isinstance(job["portal"], str):
            raise ValueError("job has an invalid portal or source")
        job, _, key = normalized_job(job)
        if key in seen:
            raise ValueError(f"canonical key already exists for another posting: {key}")
        seen[key] = job
        added.append(key)
    if selected:
        args.state.parent.mkdir(parents=True, exist_ok=True)
        save_state(args.state, doc)
    print(json.dumps({"added": added, **counts}, ensure_ascii=False))
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("candidates", "store", "history"))
    parser.add_argument("--results", type=Path)
    parser.add_argument("--portal")
    parser.add_argument("--domain")
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--tracker", type=Path, default=TRACKER)
    parser.add_argument("--lock-timeout", type=float, default=10.0)
    args = parser.parse_args()
    try:
        if not math.isfinite(args.lock_timeout) or args.lock_timeout < 0:
            raise ValueError("lock timeout must be finite and non-negative")
        if args.command != "history" and args.results is None:
            parser.error("candidates and store need --results")
        return run(args)
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"scrape_state: {exc}", file=sys.stderr)
        print(json.dumps({"error": {"code": getattr(exc, "code", "invalid_scrape"), "message": str(exc)}, "written": False}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
