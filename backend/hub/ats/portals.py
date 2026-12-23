"""Hosted career portals. Reuse the normal guarded navigation and decision engine."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from ats import kit

# Scope portal-only labels to their actual recruiting hosts. Never guess an apply URL.
HOSTS = {
    "smartrecruiters": re.compile(r"jobs\.smartrecruiters\.com"),
    "zohorecruit": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.zohorecruit\.(?:com|in|eu|com\.au)"),
    "icims": re.compile(r"(?:careers?|jobs?|recruiting)(?:-[a-z0-9-]+)?\.icims\.com"),
    "successfactors": re.compile(r"career\d*\.successfactors\.(?:com|eu)"),
    "bamboohr": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.bamboohr\.com"),
}
LABELS = {
    "smartrecruiters": r"i(?:['’]m| am) interested|apply for this job",
    "zohorecruit": r"i(?:['’]m| am) interested|apply for this (?:opening|job)",
    "icims": r"apply for this job online|apply for this position online",
    "successfactors": r"apply (?:now|for job)|apply using my profile",
    "bamboohr": r"apply for this opening|apply for this position",
}


def detect(parsed) -> str | None:
    try:
        if (parsed.scheme != "https" or parsed.port not in (None, 443)
                or parsed.username is not None or parsed.password is not None):
            return None
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    return next((name for name, pattern in HOSTS.items() if pattern.fullmatch(host)), None)


def identity(kind: str, url: str) -> tuple[str, str] | None:
    """Tenant and requisition from the public posting, never inferred from a job title."""
    u = urlsplit(url)
    if detect(u) != kind:
        return None
    segments = [unquote(part) for part in u.path.split("/") if part]
    if any(part in {".", ".."} or "/" in part or "\\" in part for part in segments):
        return None
    host = (u.hostname or "").lower().rstrip(".")
    if kind == "smartrecruiters" and len(segments) >= 2:
        if segments[0] == "oneclick-ui":
            if len(segments) >= 5 and segments[1] == "company" and segments[3] == "publication":
                return segments[2].lower(), segments[4].lower()
        elif (job := re.fullmatch(r"(\d+)(?:-.*)?", segments[1])):
            return segments[0].lower(), job[1]
    if kind == "zohorecruit":
        lower_segs = [part.lower() for part in segments]
        job_idxs = [i for i, part in enumerate(lower_segs) if part == "jobs"]
        if job_idxs:
            after = [part for part in segments[job_idxs[0] + 1:] if part.isdigit()]
            if len(after) == 1:
                return host, after[0]
            # Prefer a long requisition ID over a 4-digit year segment if multiple digits appear.
            long_ids = [part for part in after if len(part) >= 5]
            if len(long_ids) == 1:
                return host, long_ids[0]
    if kind in {"bamboohr", "icims"} and len(segments) >= 2 and segments[0].lower() in {"careers", "jobs"} and segments[1].isdigit():
        return host, segments[1]
    if kind == "successfactors":
        data = _ci_query(u.query)
        tenants = [t.strip().lower() for t in data.get("company", []) if t.strip()]
        req_ids = [x.strip() for x in data.get("career_job_req_id", []) if x.strip()]
        job_ids = [x.strip() for x in data.get("jobid", []) if x.strip()]
        if req_ids and job_ids and set(req_ids) != set(job_ids):
            return None
        ids = req_ids or job_ids
        if len(set(tenants)) == 1 and len(set(ids)) == 1 and ids[0].isdigit():
            return tenants[0], ids[0]
    return None


_DASH_PLACEHOLDER = re.compile(
    r"[-–—\s]*(?:select|choose|please (?:select|choose))[-–—\s.]*"
    r"|[-–—]+\s*(?:none)?[-–—\s.]*"
    r"|\s*none\s*[-–—]+[-–—\s.]*"
    r"|\s*",
    re.I,
)


def is_placeholder(val: str) -> bool:
    r"""Dash-only or dash-wrapped placeholders ("-- Select --") defeat PLACEHOLDER_RX's trailing \b."""
    return bool(_DASH_PLACEHOLDER.fullmatch(val))


def _ci_query(query: str) -> dict[str, list[str]]:
    """Case-fold query keys without losing values from keys that differ only in case."""
    out: dict[str, list[str]] = {}
    for k, v in parse_qs(query, keep_blank_values=True).items():
        out.setdefault(k.lower(), []).extend(v)
    return out


def consistent(source: str, target: str, allowed_publication: str | None = None) -> bool:
    """An unchanged hostname is insufficient on a shared recruiting portal."""
    if source == target:
        return True
    try:
        kind = detect(urlsplit(source))
        if not kind:
            return True
        before = identity(kind, source)
        if not before:
            return True
        after = identity(kind, target)
        if after:
            if before == after:
                return True
            if (kind == "smartrecruiters" and allowed_publication and before[1].isdigit()
                    and before[0] == after[0] and after[1] == allowed_publication.lower()):
                return True
            return False
        # A portal can navigate to an account or verification step without a posting ID.
        # A new tenant or a malformed job identifier is never such a transition.
        dest = urlsplit(target)
        decoded_path = dest.path
        for _ in range(5):
            step = unquote(decoded_path)
            if step == decoded_path:
                break
            decoded_path = step
        else:
            if "%" in decoded_path:
                return False
        if kind == "successfactors":
            query = _ci_query(dest.query)
            companies = [t.strip().lower() for t in query.get("company", []) if t.strip()]
            return ((not companies or companies == [before[0]])
                    and not any(key in query for key in ("jobid", "career_job_req_id")))
        if kind == "smartrecruiters":
            return decoded_path.rstrip("/") in ("/login", "/sign-in")
        return not re.search(r"(?:^|[/\\])(?:jobs|careers)(?:[/\\]|$)", decoded_path, re.I)
    except (TypeError, ValueError):
        return False


def capture_publication(kind: str, page) -> str | None:
    """Capture a single SmartRecruiters publication UUID from the posting's own referral/apply control."""
    if kind != "smartrecruiters":
        return None
    try:
        origin = identity(kind, getattr(page, "url", "") or "")
        if not origin or not origin[1].isdigit():
            return None
        hrefs = page.evaluate(
            """() => Array.from(document.querySelectorAll('#st-refer[href*="/publication/"], a[data-sr-track="referFriend"][href*="/publication/"], a[data-sr-track="apply"][href*="/publication/"], a.js-oneclick[href*="/publication/"], #st-apply[href*="/publication/"]'))
                .map(a => a.getAttribute('href') || '').filter(Boolean)"""
        )
    except Exception:  # noqa: BLE001 - fall back to strict numeric-id matching
        return None
    uuids = set()
    for href in hrefs or []:
        try:
            full = urljoin(page.url, href)
            u = urlsplit(full)
            if detect(u) != "smartrecruiters":
                continue
            segs = [unquote(part) for part in u.path.split("/") if part]
            if (len(segs) >= 5 and segs[0].lower() in {"external-referrals", "oneclick-ui"}
                    and segs[1].lower() == "company" and segs[3].lower() == "publication"
                    and segs[2].lower() == origin[0]
                    and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", segs[4], re.I)):
                uuids.add(segs[4].lower())
        except (TypeError, ValueError):
            continue
    return next(iter(uuids)) if len(uuids) == 1 else None


def _same_or_publication(kind, posting, target_id, allowed_publication):
    if target_id == posting:
        return True
    return bool(kind == "smartrecruiters" and allowed_publication and posting[1].isdigit() and target_id is not None
                and target_id[0] == posting[0] and target_id[1] == allowed_publication.lower())


def entry_buttons(kind, url, buttons, generic, allowed_publication: str | None = None):
    posting = identity(kind, url)
    if not posting:
        return []
    choices = []
    for b in buttons:
        if b.get("cookie") or b.get("disabled") or (b.get("form") and b.get("type") == "submit"):
            continue
        if b not in generic and not any(
            re.fullmatch("(?:" + LABELS[kind] + r")\W*", b.get(key, ""), re.I)
            for key in ("text", "aria")
        ):
            continue
        if any(re.search(r"\b(?:submit|send|refer|share|withdraw)\b", b.get(key, ""), re.I)
               for key in ("text", "aria")):
            continue
        targets = [x for x in [b.get("href"), *b.get("data_urls", [])] if x]
        try:
            if any(not _same_or_publication(kind, posting, identity(kind, urljoin(url, target)), allowed_publication)
                   for target in targets):
                continue
        except ValueError:
            continue
        choices.append(b)
    # A detail page can render the same non-submit action above and below the description.
    # Collapse only two explicitly identified copies with matching tag, aria, no independent
    # routing metadata, and identical text.
    if (kind == "smartrecruiters" and len(choices) == 2
            and all(b.get("smart_entry") and not b.get("form") and b.get("tag") in ("button", "a")
                    and not b.get("data_urls") for b in choices)
            and (choices[0].get("href") or "").strip() == (choices[1].get("href") or "").strip()
            and choices[0]["tag"] == choices[1]["tag"]
            and (choices[0].get("aria") or "").strip().casefold() == (choices[1].get("aria") or "").strip().casefold()
            and choices[0]["text"].strip().casefold() == choices[1]["text"].strip().casefold()):
        return choices[:1]
    return choices


def _pick(scope, control, label, required, facts, job, ask):
    # Only inspect the list identified by this control. Other pickers can be open.
    list_id = control.get_attribute("aria-controls") or ""
    if not re.fullmatch(r"[\w:.-]{1,160}", list_id):
        return False
    control.click(timeout=2000)
    options = scope.locator(f'[id="{list_id}"][role=listbox]:visible [role=option]:visible')
    options.first.wait_for(timeout=1800)
    labels = [text.strip() for text in options.all_inner_texts()]
    index = kit.answer(label, labels, required, facts, job, ask)
    if index is None or labels.count(labels[index]) != 1:
        job.setdefault("_missing_options", {})[label] = labels[:50]
        return False
    chosen = options.nth(index)
    if chosen.get_attribute("aria-disabled") == "true" or chosen.inner_text().strip() != labels[index]:
        return False
    chosen.click(timeout=2000)
    return control.inner_text(timeout=1500).strip().casefold() == labels[index].casefold()


def prepare(kind, scope, F, job, ask=None):
    """Native inputs stay with the generic filler. Only handle linked listbox buttons."""
    missing = []
    for w in kit.widgets(scope, 'button[role="combobox"][aria-controls][type="button"]'):
        loc = kit.at(scope, w)
        label = w["label"].strip()
        val = w["value"].strip()
        if not label or not (
            re.fullmatch(r"(?:select|choose|please (?:select|choose))(?:[. …].*)?|", val, re.I)
            or kit.PLACEHOLDER_RX.match(val)
            or is_placeholder(val)
        ):
            continue
        try:
            if _pick(scope, loc, label, w["required"], F, job, ask):
                kit.mark(loc)
                continue
        except Exception:  # noqa: BLE001 - leave unresolved widgets for owner review
            pass
        kit.escape(scope)
        if w["required"]:
            missing.append(label)
    return missing
