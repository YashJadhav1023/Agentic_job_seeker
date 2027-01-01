"""Hosted career portals. Reuse the normal guarded navigation and decision engine.

Config-driven portal registry architecture informed by MIT-licensed patterns in
AbhishekMandapmalvi/AutoApply and michaeldinhmai/job-agent (unified multi-ATS schema,
strict readback verification, human-in-the-loop guardrails). Zero code copied from
unlicensed or copyleft repositories.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from ats import kit

# Scope portal-only labels to their actual recruiting hosts. Never guess an apply URL.
HOSTS = {
    "avature": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.avature\.net"),
    "smartrecruiters": re.compile(r"jobs\.smartrecruiters\.com"),
    "zohorecruit": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.zohorecruit\.(?:com|in|eu|com\.au)"),
    "icims": re.compile(r"(?:careers?|jobs?|recruiting)(?:-[a-z0-9-]+)?\.icims\.com"),
    "successfactors": re.compile(r"career\d*\.(?:successfactors|sapsf)\.(?:com|eu)"),
    "bamboohr": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.bamboohr\.com"),
    "oracle": re.compile(r"[a-z0-9][a-z0-9-]*\.fa(?:\.[a-z0-9-]+)?\.oraclecloud\.com"),
    "taleo": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.taleo\.net"),
    "jobvite": re.compile(r"jobs\.jobvite\.com"),
    "rippling": re.compile(r"ats\.rippling\.com"),
    "teamtailor": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.teamtailor\.com"),
    "recruitee": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.recruitee\.com"),
    "breezy": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.breezy\.hr"),
    "jazzhr": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.applytojob\.com"),
    "pinpoint": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.pinpointhq\.com"),
    "personio": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.jobs\.personio\.(?:com|de)"),
    "darwinbox": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.darwinbox\.(?:in|com)"),
    "keka": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.keka\.com"),
    "freshteam": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.freshteam\.com"),
    "gem": re.compile(r"jobs\.gem\.com"),
    "talentsoft": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.talent-soft\.com"),
    "ukg": re.compile(r"(?!www\.|api\.)[a-z0-9][a-z0-9-]*\.rec\.pro\.ukg\.net"),
}
DISPLAY_NAMES = {
    "avature": "Avature",
    "workday": "Workday", "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby",
    "workable": "Workable", "smartrecruiters": "SmartRecruiters", "zohorecruit": "Zoho Recruit",
    "icims": "iCIMS", "successfactors": "SuccessFactors", "bamboohr": "BambooHR",
    "oracle": "Oracle Recruiting Cloud", "taleo": "Taleo", "jobvite": "Jobvite",
    "rippling": "Rippling", "teamtailor": "Teamtailor", "recruitee": "Recruitee",
    "breezy": "Breezy HR", "jazzhr": "JazzHR", "pinpoint": "Pinpoint", "personio": "Personio",
    "darwinbox": "Darwinbox", "keka": "Keka", "freshteam": "Freshteam", "gem": "Gem",
    "talentsoft": "TalentSoft", "ukg": "UKG",
}
_DEFAULT_APPLY_LABEL = r"apply(?: now| for this (?:job|position|role|opening)| online)?|i(?:['’]m| am) interested"
LABELS = {
    "smartrecruiters": r"i(?:['’]m| am) interested|apply for this job",
    "zohorecruit": r"i(?:['’]m| am) interested|apply for this (?:opening|job)",
    "icims": r"apply for this job online|apply for this position online",
    "successfactors": r"apply (?:now|for job)|apply using my profile",
    "bamboohr": r"apply for this opening|apply for this position",
    "oracle": r"apply now|apply for this job",
    "taleo": r"apply online|apply now|apply for this job",
    "jobvite": r"apply|apply now|apply for this job",
    "rippling": r"apply now|apply for this job|apply",
    "teamtailor": r"apply for this job|apply now|express interest|apply",
    "recruitee": r"apply for this job|apply now|apply",
    "breezy": r"apply to position|apply now|apply",
    "jazzhr": r"apply for this position|apply now|apply",
    "pinpoint": r"apply now|apply for this job|apply",
    "personio": r"apply for this job|apply now|apply",
    "darwinbox": r"apply now|apply for this job|apply",
    "keka": r"apply now|apply for this job|apply",
    "freshteam": r"apply now|apply for this job|apply",
    "gem": r"apply now|apply for this job|apply",
    "talentsoft": r"apply for (?:this |the )?vacancy|apply now|apply",
    "ukg": r"apply now|apply for this (?:job|opportunity|position)|apply",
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


_LOCALE_RX = re.compile(r"[a-z]{2}(?:[_-][A-Za-z]{2})?")
_AFTER_LOCALE = {"rippling": (2, "jobs"), "teamtailor": (1, "jobs"), "recruitee": (1, "o"), "breezy": (1, "p")}


def _without_locale(kind: str, segments: list[str]) -> list[str]:
    """The same posting with or without a language in its address."""
    if kind == "recruitee" and len(segments) > 2 and segments[0].lower() == "l" and _LOCALE_RX.fullmatch(segments[1]):
        return segments[2:]
    place, word = _AFTER_LOCALE.get(kind, (0, ""))
    if word and len(segments) > place and segments[place].lower() == word and _LOCALE_RX.fullmatch(segments[0]):
        return segments[1:]
    return segments


def identity(kind: str, url: str) -> tuple[str, str] | None:
    """Tenant and requisition from the public posting, never inferred from a job title."""
    u = urlsplit(url)
    if detect(u) != kind:
        return None
    segments = [unquote(part) for part in u.path.split("/") if part]
    if any(part in {".", ".."} or "/" in part or "\\" in part for part in segments):
        return None
    host = (u.hostname or "").lower().rstrip(".")
    segments = _without_locale(kind, segments)
    if kind == "avature":
        # Locale may be added on redirect. The employer, career site and requisition must stay the same.
        if segments and re.fullmatch(r"[a-z]{2}[_-][a-z]{2}", segments[0], re.I):
            segments = segments[1:]
        if len(segments) < 2 or not re.fullmatch(r"[\w-]+", segments[0]):
            return None
        site = host + ":" + segments[0].lower()
        ids = _ci_query(u.query).get("jobid", [])
        if ids and (len(ids) != 1 or not re.fullmatch(r"[0-9]+", ids[0])):
            return None
        step = segments[1].lower()
        if step == "jobdetail" and len(segments) in (3, 4) and re.fullmatch(r"[0-9]+", segments[-1]):
            return (site, segments[-1]) if not ids or ids == [segments[-1]] else None
        if len(segments) == 2 and ids and re.fullmatch(r"[\w-]+", step):
            return site, ids[0]  # each employer names its steps itself; the requisition number is what counts
        if step in ("applicationmethods", "login", "applicationform", "register", "apply", "application",
                    "yourinformation", "registration", "personalinformation", "additionalquestions"):
            if len(segments) == 3 and re.fullmatch(r"[0-9]+", segments[-1]) and not ids:
                return site, segments[-1]
        return None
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
    if kind == "oracle":
        lower_segs = [part.lower() for part in segments]
        site_idxs = [i for i, part in enumerate(lower_segs) if part == "sites"]
        job_idxs = [i for i, part in enumerate(lower_segs) if part == "job"]
        if len(site_idxs) == 1 and len(job_idxs) == 1 and site_idxs[0] + 1 < job_idxs[0] and job_idxs[0] + 1 < len(segments):
            site_code = segments[site_idxs[0] + 1].lower()
            req_id = segments[job_idxs[0] + 1]
            if re.fullmatch(r"[a-z0-9_-]{1,64}", site_code) and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", req_id):
                return f"{host}:{site_code}", req_id.lower()
    if kind == "taleo" and len(segments) >= 3 and segments[0].lower() == "careersection":
        cs = segments[1].lower()
        page_name = segments[2].lower()
        if page_name in {"jobdetail.ftl", "jobapply.ftl"} and re.fullmatch(r"[a-z0-9_-]{1,40}", cs):
            jobs = [x.strip().lower() for x in _ci_query(u.query).get("job", []) if x.strip()]
            if len(set(jobs)) == 1 and re.fullmatch(r"[a-z0-9_-]{1,40}", jobs[0]):
                return f"{host}:{cs}", jobs[0]
    if kind == "jobvite" and len(segments) >= 3 and segments[1].lower() == "job":
        if re.fullmatch(r"[A-Za-z0-9_-]{3,40}", segments[2]):
            return segments[0].lower(), segments[2].lower()
    if kind == "rippling" and len(segments) >= 3 and segments[1].lower() == "jobs":
        if re.fullmatch(r"[A-Za-z0-9-]{6,64}", segments[2]):
            return segments[0].lower(), segments[2].lower()
    if kind == "teamtailor" and len(segments) >= 2 and segments[0].lower() == "jobs":
        if (job := re.fullmatch(r"(\d+)(?:-.*)?", segments[1])):
            return host, job[1]
    if kind == "recruitee" and len(segments) >= 2 and segments[0].lower() == "o" and segments[1]:
        return host, segments[1].lower()
    if kind == "breezy" and len(segments) >= 2 and segments[0].lower() == "p":
        if (job := re.match(r"([0-9a-f]{8,})(?:-|$)", segments[1], re.I)):  # the words after the number are only its title
            return host, job[1].lower()
        if re.fullmatch(r"[A-Za-z0-9_-]{4,64}", segments[1]):
            return host, segments[1].lower()
    if kind == "jazzhr" and len(segments) >= 2 and segments[0].lower() == "apply":
        if re.fullmatch(r"[A-Za-z0-9_-]{4,64}", segments[1]):
            return host, segments[1].lower()
    if kind == "pinpoint" and len(segments) >= 2 and segments[0].lower() == "postings":
        if re.fullmatch(r"[A-Za-z0-9_-]{4,64}", segments[1]):
            return host, segments[1].lower()
    if kind == "personio" and len(segments) >= 2 and segments[0].lower() == "job" and segments[1].isdigit():
        return host, segments[1]
    if kind == "darwinbox":
        lower_segs = [part.lower() for part in segments]
        if len(segments) >= 4 and lower_segs[:3] == ["ms", "candidate", "careers"] and re.fullmatch(r"[A-Za-z0-9_-]{6,64}", segments[3]):
            return host, segments[3].lower()
        if len(segments) >= 2 and lower_segs[0] == "careers" and re.fullmatch(r"[A-Za-z0-9_-]{6,64}", segments[1]):
            if lower_segs[1] not in {"home", "jobs", "search", "login", "apply"}:
                return host, segments[1].lower()
    if kind == "keka" and len(segments) >= 3 and segments[0].lower() == "careers":
        if segments[1].lower() in {"jobdetails", "applyjob"} and segments[2].isdigit():
            return host, segments[2]
    if kind == "freshteam" and len(segments) >= 2 and segments[0].lower() == "jobs":
        if re.fullmatch(r"[A-Za-z0-9_-]{4,64}", segments[1]):
            return host, segments[1].lower()
    if kind == "gem" and len(segments) >= 2 and re.fullmatch(r"[A-Za-z0-9_-]{4,64}", segments[1]):
        return segments[0].lower(), segments[1].lower()
    if kind == "talentsoft" and len(segments) >= 2 and segments[0].lower() == "job":
        if (m := re.search(r"_(\d+)\.aspx$", segments[1], re.I)):
            return host, m[1]
    if kind == "ukg":
        lower_segs = [part.lower() for part in segments]
        if "jobboard" in lower_segs:
            idx = lower_segs.index("jobboard")
            if idx + 1 < len(segments) and re.fullmatch(r"[0-9a-f-]{8,64}", segments[idx + 1], re.I):
                opps = [x.strip().lower() for x in _ci_query(u.query).get("opportunityid", []) if x.strip()]
                if len(set(opps)) == 1 and re.fullmatch(r"[0-9a-f-]{8,64}", opps[0], re.I):
                    return f"{host}:{segments[idx + 1].lower()}", opps[0]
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
        if kind == "avature":
            return False  # Require positive job identity on Avature login and upload steps.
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
        if kind == "taleo":
            query = _ci_query(dest.query)
            jobs = [x.strip().lower() for x in query.get("job", []) if x.strip()]
            segs = [p.lower() for p in decoded_path.split("/") if p]
            cs = segs[1] if len(segs) >= 2 and segs[0] == "careersection" else ""
            orig_cs = before[0].split(":", 1)[1] if ":" in before[0] else ""
            return (not cs or cs == orig_cs) and not jobs
        if kind == "smartrecruiters":
            return decoded_path.rstrip("/") in ("/login", "/sign-in")
        return not re.search(r"(?:^|[/\\])(?:jobs|careers|job|postings|o|p|apply|sites|careersection)(?:[/\\]|$)", decoded_path, re.I)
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
    if kind == "personio" and urlsplit(url).path.rstrip("/") == f"/job/{posting[1]}":
        # The desktop and sticky links can each wrap a second, identically labelled
        # button. Only navigate to the selected job's actual application URL.
        target = f"/job/{posting[1]}/apply"
        for b in buttons:
            if (b.get("tag") != "a" or not b.get("href") or b.get("form") or b.get("cookie")
                    or b.get("disabled") or b.get("data_urls")):
                continue
            if not re.fullmatch(r"apply(?: now| for this job)?|(?:auf diese stelle |jetzt )?bewerben|"
                                r"postuler(?: à cette offre)?|solicitar este puesto|candidati(?: ora)?",
                                (b.get("text") or b.get("aria") or "").strip(), re.I):
                continue
            try:
                dest = urlsplit(urljoin(url, b["href"]))
                if (dest.scheme == "https" and dest.netloc.lower() == urlsplit(url).netloc.lower()
                        and dest.path.rstrip("/") == target and not dest.query and not dest.fragment):
                    return [b]
            except ValueError:
                continue
    choices = []
    for b in buttons:
        is_ts_entry = (
            kind == "talentsoft" and b.get("tag") == "input"
            and re.fullmatch(r"apply for (?:this |the )?vacancy\W*", (b.get("text") or b.get("aria") or "").strip(), re.I)
        )
        if b.get("cookie") or b.get("disabled") or (b.get("form") and b.get("type") == "submit" and not is_ts_entry):
            continue
        if b not in generic and not any(
            re.fullmatch("(?:" + LABELS.get(kind, _DEFAULT_APPLY_LABEL) + r")\W*", b.get(key, ""), re.I)
            for key in ("text", "aria")
        ):
            continue
        if any(re.search(r"\b(?:submit|send|refer|share|withdraw)\b", b.get(key, ""), re.I)
               for key in ("text", "aria")):
            continue
        targets = [x for x in [b.get("href"), *b.get("data_urls", [])] if x]
        try:
            if kind == "avature":
                # Never accept a generic, script-only or unrelated button on a job list.
                if (b.get("tag") != "a" or not b.get("href") or b.get("data_urls")
                        or not re.search(r"/jobdetail(?:/|$)", urlsplit(url).path, re.I)):
                    continue
                dest = urlsplit(urljoin(url, b["href"]))
                if (not re.search(r"/(?:login|applicationmethods)(?:/[0-9]+)?/?$", dest.path, re.I)
                        or dest.fragment or set(parse_qs(dest.query, keep_blank_values=True)) - {"jobId"}):
                    continue
            if any(not _same_or_publication(kind, posting, identity(kind, urljoin(url, target)), allowed_publication)
                   for target in targets):
                continue
        except ValueError:
            continue
        choices.append(b)
    if kind == "avature":
        # Desktop/sticky copies can differ in whether the URL is absolute.
        return list({urljoin(url, b["href"]): b for b in reversed(choices)}.values())
    # A detail page can render the same non-submit action above and below the description.
    # Collapse only two explicitly identified copies with matching tag, aria, no independent
    # routing metadata, and identical text.
    if (kind == "zohorecruit" and len(choices) == 2
            and {b.get("zoho_entry") for b in choices} == {"header", "footer"}
            and all(b.get("tag") == "button" and b.get("type") == "button" and not b.get("form")
                    and not b.get("data_urls") and not b.get("href")
                    and re.fullmatch(LABELS[kind], b["text"].strip(), re.I) for b in choices)
            and choices[0]["text"].strip().casefold() == choices[1]["text"].strip().casefold()
            and choices[0].get("aria") == choices[1].get("aria")):
        return [b for b in choices if b["zoho_entry"] == "header"]
    if (kind == "smartrecruiters" and len(choices) == 2
            and all(b.get("smart_entry") and not b.get("form") and b.get("tag") in ("button", "a")
                    and not b.get("data_urls") for b in choices)
            and (choices[0].get("href") or "").strip() == (choices[1].get("href") or "").strip()
            and choices[0]["tag"] == choices[1]["tag"]
            and (choices[0].get("aria") or "").strip().casefold() == (choices[1].get("aria") or "").strip().casefold()
            and choices[0]["text"].strip().casefold() == choices[1]["text"].strip().casefold()):
        return choices[:1]
    return choices


def _pick(scope, control, label, required, facts, job, ask, **where):
    # Only inspect the list identified by this control. Other pickers can be open.
    list_id = control.get_attribute("aria-controls") or ""
    if not re.fullmatch(r"[\w:.-]{1,160}", list_id):
        return False
    control.click(timeout=2000)
    # Oracle draws the list as a grid with one row per choice.
    options = scope.locator(f'[id="{list_id}"][role=listbox]:visible [role=option]:visible, '
                            f'[id="{list_id}"][role=grid]:visible [role=row]:visible:not(:has([role=columnheader]))')
    options.first.wait_for(timeout=1800)
    labels = [text.strip() for text in options.all_inner_texts()]
    index = kit.answer(label, labels, required, facts, job, ask, **where)
    if index is None or labels.count(labels[index]) != 1:
        job.setdefault("_missing_options", {})[label] = labels[:50]
        return False
    chosen = options.nth(index)
    if chosen.get_attribute("aria-disabled") == "true" or chosen.inner_text().strip() != labels[index]:
        return False
    chosen.click(timeout=2000)
    is_input = bool(control.evaluate("e => e.tagName === 'INPUT'"))
    actual = control.input_value(timeout=1500) if is_input else control.inner_text(timeout=1500)
    return actual.strip().casefold() == labels[index].casefold()


def _international_parts(facts):
    from locale_options import calling_code
    phone = str(facts.get("phone") or "").strip()
    # Do not infer a calling code from residence or guess whether local digits
    # already include a prefix. Ask for international format instead.
    if not re.fullmatch(r"\+[1-9][0-9 ()-]+", phone) or "(0)" in phone:
        return False
    code = calling_code(phone)
    digits = re.sub(r"\D", "", phone)
    if not code or not digits.startswith(code):
        return False
    national = digits[len(code):]
    dial = "+" + code
    if len(national) < 6 or len(digits) > 15 or (code == "91" and len(national) != 10):
        return False
    return dial, national


def _keka_phone(scope, facts):
    """Keka renders a Select2 dial code beside a separate national number."""
    prefix = 'select.select2-hidden-accessible[name="mobilePhone.countryCode"]'
    number = 'input[name="mobilePhone.number"]:visible'
    group = scope.locator(f'.form-group:has({prefix}):has({number})')
    if not group.count():
        return True  # other layouts stay with the generic filler
    select = group.locator(prefix)
    rendered = group.locator(prefix + ' + .select2-container .select2-selection__rendered:visible')
    field = group.locator(number)
    if group.count() != 1 or select.count() != 1 or rendered.count() != 1 or field.count() != 1:
        return False
    parts = _international_parts(facts)
    if not parts:
        return False
    dial, national = parts
    existing = re.sub(r"\D", "", field.input_value())
    if existing and existing != national:
        return False
    if select.is_disabled() or not field.is_editable() or (existing and select.input_value() not in ("", dial)):
        return False
    if select.locator(f'option[value="{dial}"]:enabled').count() != 1:
        return False
    # The accessible Select2 display is visible, the backing select has aria-hidden.
    select.select_option(value=dial, force=True, timeout=2000)
    field.fill(national, timeout=2000)
    field.blur()
    if (select.input_value() != dial or rendered.inner_text().strip() != dial
            or re.sub(r"\D", "", field.input_value()) != national):
        return False
    kit.mark(field)
    return True


def _zoho_options(scope, control):
    # Lyte renders a floating menu outside the row. Associate it only if
    # opening this control created the sole visible list.
    if scope.locator("lyte-drop-item:visible").count():
        raise ValueError("another picker is open")
    control.click(timeout=2200)
    items = scope.locator("lyte-drop-item:visible")
    items.first.wait_for(timeout=2000)
    if items.evaluate_all("items => new Set(items.map(e => e.closest('lyte-drop-box') || e.parentElement)).size") != 1:
        raise ValueError("ambiguous dropdown")
    return items


def _zoho_phone(scope, facts):
    group = scope.locator('form crux-phone-component:has(input[name^="rec-form_"]:visible)')
    if not group.count():
        return True
    field = group.locator('input[name^="rec-form_"]:visible')
    control = group.locator("lyte-drop-button:visible")
    parts = _international_parts(facts)
    if not parts or field.count() != 1 or control.count() != 1 or not field.is_editable():
        return False
    dial, national = parts
    expected = f"({dial})"
    existing = re.sub(r"\D", "", field.input_value())
    if existing and (existing != national or control.inner_text().strip() != expected):
        return False
    if control.inner_text().strip() != expected:
        items = _zoho_options(scope, control)
        # Lyte separates the country and dial code visually, but textContent
        # can concatenate them ("India+91"). Check the rendered line too.
        match = items.filter(has_text=re.compile(re.escape(dial) + r"\s*$"))
        if match.count() != 1 or match.inner_text().split()[-1:] != [dial]:
            return False
        match.click(timeout=2000)
        if control.inner_text().strip() != expected:
            return False
    field.fill(national, timeout=2000)
    field.blur()
    if control.inner_text().strip() != expected or re.sub(r"\D", "", field.input_value()) != national:
        return False
    kit.mark(field)
    return True


def _zoho_pickers(scope, facts, job):
    import form_qa

    missing = []
    controls = scope.locator("form lyte-dropdown.mandatoryField lyte-drop-button:visible").all()
    names = [(loc.evaluate("e => e.closest('.crc-form-row')?.querySelector(':scope > label.crm-from-label')?.innerText")
              or "").strip(" *\n") for loc in controls]
    keys = [form_qa.answer_key(name) for name in names]
    for control, label, key in zip(controls, names, keys):
        shown = control.inner_text().strip()
        if shown not in ("", "-None-") and (kit.confirmed(label, shown, True, facts, job)
                                             or form_qa.saved(facts, f"Zoho job {job.get('id')}: {label}", job) == shown):
            kit.mark(control)  # done: the last look before Submit must not take it for a control nobody can operate
            continue
        if not key or keys.count(key) != 1:
            missing.append("Unidentified or repeated Zoho menu (review on company site)")
            continue
        # Keep a special menu answer (e.g. 'None') out of generic profile facts.
        question = f"Zoho job {job.get('id')}: {label or 'required selection'}"
        try:
            items = _zoho_options(scope, control)
            labels = [s.strip() for s in items.all_inner_texts()]
            choices = [s for s in labels if s and s != "-None-"]
            job.setdefault("_missing_options", {})[question] = choices[:50]
            answer = form_qa.saved(facts, question, job) if job.get("id") else None
            if not answer:
                index = kit.answer(label, choices, True, facts, job)
                answer = choices[index] if index is not None else None
            if answer in choices and choices.count(answer) == 1:
                choice = items.nth(labels.index(answer))
                if choice.inner_text().strip() == answer and choice.get_attribute("aria-disabled") != "true":
                    choice.click(timeout=2000)
                    if control.inner_text().strip() == answer:
                        kit.mark(control)
                        continue
        except Exception:  # noqa: BLE001 - keep the required field unresolved
            pass
        kit.escape(scope)
        missing.append(question)
    return missing


def prepare(kind, scope, F, job, ask=None):
    """Handle portal-specific controls before generic native inputs."""
    missing = []
    if kind == "zohorecruit":
        try:
            if not _zoho_phone(scope, F):
                kit.escape(scope)
                missing.append("Mobile phone with country code")
            missing.extend(_zoho_pickers(scope, F, job))
        except Exception:  # noqa: BLE001 - a changed widget needs review
            kit.escape(scope)
            missing.append("Zoho application fields")
    if kind == "keka":
        try:
            if not _keka_phone(scope, F):
                missing.append("Mobile phone with country code")
        except Exception:  # noqa: BLE001 - a changed widget needs review before submission
            missing.append("Mobile phone with country code")
    for w in kit.widgets(scope, 'button[role="combobox"][aria-controls]:not([type="submit"]), input[role="combobox"][aria-controls]'):
        loc = kit.at(scope, w)
        label = w["label"].strip()
        val = w["value"].strip()
        if not label:
            continue
        shown = "" if (re.fullmatch(r"(?:select|choose|please (?:select|choose))(?:[. …].*)?|", val, re.I)
                       or kit.PLACEHOLDER_RX.match(val) or is_placeholder(val)) else val
        if shown and kit.confirmed(label, shown, w["required"], F, job, **w["where"]):
            continue
        try:
            if _pick(scope, loc, label, w["required"], F, job, ask, **w["where"]):
                kit.mark(loc)
                continue
        except Exception:  # noqa: BLE001 - leave unresolved widgets for owner review
            pass
        kit.escape(scope)
        if w["required"] or shown:
            missing.append(label)
    return missing
