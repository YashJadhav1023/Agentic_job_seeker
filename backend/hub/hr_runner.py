"""Runs the vendored lead-finder search for HR contacts and stores them in the hub DB.
Invoked as a subprocess by the hub (venv python). Usage: hr_runner.py '<json params>'"""
import json, sys, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "tools" / "lead-finder"))
import core  # noqa: E402
import contacts  # noqa: E402
import finder  # noqa: E402

def log(msg):
    print(msg, flush=True)


def store_contacts(row, location):
    """row = one company result from lead-finder; keep ONLY HR-relevant, non-guessed-by-default contacts."""
    stored = 0
    cands = []
    for e in [x.strip() for x in row.get("hr_emails", "").split(",") if x.strip()]:
        cands.append((e, "", "HR inbox", "high", "published on company website; mailbox not verified", "hr_inbox"))
    for l in row.get("leads", []):
        if l.get("kind") == "hr":
            cands.append((l["email"], l.get("name", ""), l.get("role", ""), l.get("confidence", "low"),
                          l.get("note", ""), "hr_person"))
    with core.db() as c:
        for email, name, role, conf, note, kind in cands:
            cur = c.execute("INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                            " VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (email.lower(), name, role, row["company"], row["domain"], location, conf, note, kind, core.now_iso()))
            stored += cur.rowcount
            if not cur.rowcount and kind == "hr_inbox" and contacts.is_same_or_subdomain(
                    contacts.domain_of(email), row["domain"]):
                contacts.record_publication(c, email.lower(), row["company"], kind, note)
    log(f"[stored] {row['company']} ({row['domain']}): {stored} new / {len(cands)} HR candidates")
    return stored


RECRAWL_DAYS = 30       # an employer's site is read again after this long
SEARCH_PAGES = 5        # repeated searches of one location continue on the next result page
_CRAWLED_KEY = "hr_crawled_domains"


def _crawled() -> dict:
    """{domain: last crawl time} of employers read inside the recrawl window."""
    seen = core.kv_get(_CRAWLED_KEY)
    cutoff = time.time() - RECRAWL_DAYS * 86400
    if seen is None:  # first run with this list: employers whose contacts were stored lately count as read
        with core.db() as c:
            since = datetime.fromtimestamp(cutoff).astimezone().isoformat(timespec="seconds")
            seen = {r[0]: time.time() for r in c.execute(
                "SELECT DISTINCT lower(domain) FROM hr_contacts WHERE kind IN ('hr_inbox','hr_person')"
                " AND COALESCE(domain,'')<>'' AND found_at>=?", (since,))}
    return {d: at for d, at in seen.items() if isinstance(at, (int, float)) and at >= cutoff}


def main(params):
    location = ", ".join(params.get(k, "").strip() for k in ("city", "state", "country")
                         if params.get(k, "").strip())
    stored, seen = 0, _crawled()

    def emit(row):
        nonlocal stored
        stored += store_contacts(row, location)
        seen.update({d: time.time() for d in (row.get("domain"), row.get("found_domain")) if d})
        core.kv_set(_CRAWLED_KEY, {**_crawled(), **seen})  # searches of other locations may run at the same time

    # The same search returns the same companies: skip those already read and move on to later result pages.
    page = core.rotate(f"hr_page:{location}|{params.get('industry') or ''}".lower(), list(range(1, SEARCH_PAGES + 1)), 1)[0]
    params = {**params, "skip_domains": sorted({*seen, *(params.get("skip_domains") or [])}), "page": page}
    log(f"HR search: {location} | {params.get('industry') or 'All Industries'} | result page {page} | "
        f"{len(seen)} employers already read")
    finder.run_search(params, emit, log, lambda: False)
    log(f"DONE new_contacts={stored}")
    core.save_run_summary({"contacts_found": stored})
    return stored


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))
