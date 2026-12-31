"""One table of the settings in profile.yaml: what each may hold and what counts when it is empty or wrong.

* `problem(profile, stored)` is used when a profile is saved: a wrong value is refused in words.
* `section(profile, name)` and `effective(profile)` are used when it is read: a wrong value that is already in the file (an
  edit by hand, an older version) becomes its safe default, so it never stops the search, the forms or the mails.
* `title_filter(profile)` is the one filter on job titles: the owner's own, else made from the job titles he chose.
"""
from __future__ import annotations

import math
import re

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CONFIDENCE = ("low", "medium", "high")
# The filter of profile.example.yaml. It is copied at the first start, so it says nothing about what this owner wants.
SAMPLE_INCLUDE = r"devops|cloud|sre|site reliability|kubernetes|platform engineer|infrastructure"
SAMPLE_EXCLUDE = r"senior|\bsr\b|\blead\b|manager|architect|principal|\bhead\b|\bstaff\b|director|\bvp\b|\bintern\b"

# name: (kind, value that counts when it is empty or wrong, lowest, highest). None = "not set" is a value of its own.
# The two daily limits for applications are not here: a missing or wrong one blocks real applications (core.apply_limits).
# A switch: (kind, value when it is not set, value when nobody can tell what is meant). What acts on its own is then off.
_NUMBER, _WHOLE, _SWITCH = "number", "whole number", "switch"
TABLE = {
    "search": {"keywords": ("list", []), "locations": ("list", []), "skills": ("list", []),
               "title_include": ("pattern", ""), "title_exclude": ("pattern", ""), "auto_from_resume": (_SWITCH, False, False)},
    "autopilot": {"min_score": (_NUMBER, 45, 0, 100), "alert_score": (_NUMBER, None, 0, 1000), "max_years_tolerance": (_NUMBER, 1, 0, 30),
                  "per_query": (_WHOLE, 8, 1, 100), "max_search_queries": (_WHOLE, 6, 1, 1000), "job_age_days": (_WHOLE, 1, 0, 365),
                  "max_emails_per_run": ("count", 8, 0, 1000), "max_lookups": (_WHOLE, 15, 0, 1000),
                  "career_apply_company_days": (_WHOLE, 30, 0, 3650), "career_apply_retry_days": (_WHOLE, 3, -1, 3650),
                  "career_apply_max_attempts": (_WHOLE, 2, 0, 1000), "career_resolve_max_per_run": (_WHOLE, 15, 0, 1000),
                  "careerops_companies": (_WHOLE, 8, 0, 1000), "platform_apply_minutes": (_NUMBER, 20, 0, 120),
                  "platform_cooldown_hours": (_NUMBER, 24, 0, 168), "schedule_every_hours": (_NUMBER, 0, 0, 8760),
                  "company_blocklist": ("list", []), "jobspy_sites": ("list", []),
                  "career_apply": (_SWITCH, True, False), "career_resolve": (_SWITCH, True, False), "career_resolve_firecrawl": (_SWITCH, True, False),
                  "scan_posts": (_SWITCH, False, False), "use_jobspy": (_SWITCH, False, False),
                  "send_window": ("hours", [9, 18]), "send_days": ("days", list(DAYS[:5]))},
    "hr_outreach": {"min_confidence": ("choice", "medium"), "max_emails_per_day": ("count", 20, 0, 100000),
                    "one_email_per_company_days": (_WHOLE, 60, 0, 3650), "send_delay_sec": ("range", [45, 90], 0, 3600),
                    "gmail_user": ("text", "")},
    "limits": {"delay_between_jobs_sec": (_NUMBER, 8, 0, 3600), "delay_between_searches_sec": (_NUMBER, 5, 0, 3600),
               "apply_job_timeout_sec": (_NUMBER, None, 0, 3600), "naukri_job_timeout_sec": (_NUMBER, None, 0, 3600)},
    "post_scan": {"schedule_every_hours": (_NUMBER, 0, 0, 8760), "max_queries": (_WHOLE, 12, 1, 1000), "scrolls": (_WHOLE, 30, 1, 1000),
                  "max_posts_per_query": (_WHOLE, 80, 1, 10000), "feed_scrolls": (_WHOLE, 12, 0, 1000), "companies": ("list", ["all"]),
                  "extra_queries": ("list", []), "include_feed": (_SWITCH, False, False), "alert_telegram": (_SWITCH, True, True)},
    "human_help": {"wait_minutes": (_NUMBER, 15, 0, 1440), "enabled": (_SWITCH, True, True)},
    "browser": {"headless": (_SWITCH, True, True)},
    "applicant": {"resume_path": ("text", "")},
    "notifications": {"alert_posts": (_SWITCH, False, False)},
    "llm": {"timeout_sec": (_WHOLE, 60, 1, 3600), "batch_size": (_WHOLE, 8, 1, 1000)},
}
_FILLED = ("search", "hr_outreach")  # read by name in many places: here a missing setting is put in as well
_SAID = {**dict.fromkeys(("true", "yes", "on", "1"), True), **dict.fromkeys(("false", "no", "off", "0"), False)}
_WRONG = object()


def _number(value):
    try:
        number = float(value) if type(value) is not bool else math.nan
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _matches_all(pattern: str) -> bool:
    """`senior|` or an empty text finds something in every title."""
    return bool(re.search(pattern, "\u00a4", re.I))


def _read(value, kind: str, low=None, high=None):
    """The value as the code uses it, or _WRONG."""
    if kind in (_NUMBER, _WHOLE, "count"):
        number = _number(value)
        if number is None or not low <= number <= high or (kind != _NUMBER and not number.is_integer()):
            return _WRONG
        return int(number) if number.is_integer() else number
    if kind == _SWITCH:
        return _SAID.get(str(value).strip().lower(), _WRONG)  # "false" in quotes is a no
    if kind == "list":
        value = [value] if isinstance(value, str) else value
        if not isinstance(value, (list, tuple)) or any(isinstance(x, (dict, list)) for x in value):
            return _WRONG
        return [str(x) for x in value if x is not None and str(x).strip()]
    if kind == "pattern":
        try:
            return value if isinstance(value, str) and re.compile(value) else _WRONG
        except re.error:
            return _WRONG
    if kind == "choice":
        return str(value).strip().lower() if str(value).strip().lower() in CONFIDENCE else _WRONG
    if kind == "range":
        ends = [_number(x) for x in value] if isinstance(value, (list, tuple)) else []
        return ends if len(ends) == 2 and None not in ends and low <= ends[0] <= ends[1] <= high else _WRONG
    if kind == "hours":
        if value in ("", "always", "any", [], False):
            return None
        ends = [_number(x) for x in value] if isinstance(value, (list, tuple)) else []
        return [int(x) for x in ends] if len(ends) == 2 and all(x is not None and x.is_integer() and 0 <= x <= 24 for x in ends) else _WRONG
    if kind == "days":
        value = [value] if type(value) in (str, int) and value != "" else value or []
        named = isinstance(value, (list, tuple)) and all(str(x).strip().lower()[:3] in DAYS or str(x).strip() in tuple("01234567") for x in value)
        return list(value) if named else _WRONG
    return value if isinstance(value, str) else _WRONG


_WORDS = {"list": "must be a list of texts", "choice": "must be low, medium or high",
          "range": "must be two numbers of seconds, the smaller one first, e.g. [45, 90]",
          "hours": "must be two full hours from 0 to 24, e.g. [9, 19], or null for any time",
          _SWITCH: "must be true or false", "days": "must be a list of days, e.g. [mon, tue], or null for every day", "text": "must be a text"}


def problem(profile: dict, stored: dict | None = None) -> str:
    """The first wrong setting in words, or "". One that is wrong in the saved profile already and was not touched is not
    named: it must not block another change, and reading it is safe."""
    for name, settings in TABLE.items():
        part, old = profile.get(name), (stored or {}).get(name)
        if part is None:
            continue
        if not isinstance(part, dict):
            return f"{name} must be an object"
        for key, (kind, default, *limits) in settings.items():
            if key not in part or isinstance(old, dict) and key in old and old[key] == part[key] and type(old[key]) is type(part[key]):
                continue
            value = part[key]
            if value is None and kind != "count":
                continue  # not set: the built-in value counts
            if _read(value, kind, *limits) is not _WRONG:
                if key == "title_exclude" and value and _matches_all(value):
                    return "search.title_exclude fits every job title, so no job would be left. Look for a | without a word beside it."
                continue
            if kind == "pattern":
                return f"search.{key} is not a valid search pattern. Write words with | between them, e.g. nurse|midwife; a plain ( + or * needs \\ before it."
            return f"{name}.{key} " + (_WORDS.get(kind) or f"must be a {_WHOLE if kind == 'count' else kind} from {limits[0]} to {limits[1]}"
                                       + ("; it has no \"no limit\"" if kind == "count" else ""))
    return ""


def section(profile: dict, name: str) -> dict:
    """One section with every setting usable. What the table does not know stays as it is."""
    part = (profile or {}).get(name)
    part = dict(part) if isinstance(part, dict) else {}
    for key, (kind, default, *limits) in TABLE[name].items():
        if key not in part and name not in _FILLED:
            continue
        value = part.get(key)
        if value is None:
            part[key] = None if kind in ("hours", "days") else list(default) if isinstance(default, list) else default
        elif kind == "pattern":
            part[key] = _pattern(value)
        elif (value := _read(value, kind, *limits)) is _WRONG:
            part[key] = list(default) if isinstance(default, list) else limits[0] if kind == _SWITCH else default
        else:
            part[key] = value
    return part


def effective(profile):
    """The profile as the program uses it. It is never written back: see core.stored_profile."""
    if not isinstance(profile, dict):
        return profile
    out = {**profile, **{name: section(profile, name) for name in TABLE if isinstance(profile.get(name), dict)}}
    search = profile.get("search")
    if isinstance(search, dict) and not {"title_include", "title_exclude"} & set(search):  # no filter in the file: nothing is added
        out["search"] = {k: v for k, v in out["search"].items() if k in search}
    elif isinstance(search, dict):
        found = title_filter(profile)
        out["search"].update(title_include=found["include"], title_exclude=found["exclude"] or "(?!)")  # "" would fit every title
    return out


# ---------------------------------------------------------------- job titles
_FILLER = {"i", "ii", "iii", "iv", "the", "and", "of", "for", "a", "an", "to", "in", "at", "with", "remote", "hybrid", "onsite"}
_LEVEL = {"senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "chief", "registered", "certified", "licensed",
          "chartered", "associate", "trainee", "intern", "internship", "graduate", "experienced", "entry", "level"}
_ENGINEER = "engineer(?:ing)?|engg|eng|developer|development|programmer|dev"
_SAME = {w: _ENGINEER for w in ("engineer", "engineering", "engg", "eng", "developer", "programmer", "dev")}


def _pattern(value) -> str:
    """A pattern that can be used. A broken one is taken as plain words; one that fits every title is no pattern."""
    if isinstance(value, (list, tuple)):
        value = "|".join(re.escape(str(x)) for x in value if x)
    if not isinstance(value, str):
        return ""
    try:
        re.compile(value)
    except re.error:
        value = "|".join(re.escape(x.strip()) for x in value.split("|") if x.strip())
    return value


def _whole(words: str) -> str:
    return rf"(?<!\w)(?:{words})(?!\w)"


def _title_pattern(title: str) -> str:
    """Fits a posting that names every word of this job title, in any order. Level and licence words do not count."""
    words = [w for w in re.findall(r"\w[\w+#]*", re.sub(r"\(.*?\)|\[.*?\]", " ", title.lower())) if w not in _FILLER and not w.isdigit()]
    if not words:
        return ""
    words = [w for w in words[:-1] if w not in _LEVEL] + words[-1:]
    parts = []
    for i, word in enumerate(words):
        forms = [_whole(_SAME.get(word) or re.escape(word) + "(?:e?s)?")]
        forms += [_whole(re.escape(a + b)) for a, b in zip(words, words[1:]) if word in (a, b)]  # Front End = Frontend
        parts.append(rf"(?=[\s\S]*(?:{'|'.join(forms)}))")
    short = "".join(w[0] for w in words)
    return "^" + "".join(parts) + (rf"|{_whole(short)}" if len(words) > 2 and short.isalpha() else "")


def title_filter(profile: dict) -> dict:
    """-> {"include", "exclude", "source": "own" | "job titles", "left_out": chosen titles that the owner's own filter refuses}.
    The filter of the sample file, or one the server made from a resume, never refuses a job title he chose."""
    search = (profile or {}).get("search")
    search = search if isinstance(search, dict) else {}
    titles = _read(search.get("keywords") or [], "list")
    titles = [] if titles is _WRONG else titles
    include, exclude = _pattern(search.get("title_include")), _pattern(search.get("title_exclude"))
    if exclude and _matches_all(exclude):
        exclude = "|".join(x for x in exclude.split("|") if x.strip())
        exclude = "" if _pattern(exclude) != exclude or _matches_all(exclude) else exclude

    def given(key, text, sample):  # not written by the owner
        return text in (sample, search.get(key + "_from_resume"))
    every = isinstance(search.get("title_include"), str) and not search["title_include"].strip()  # he left it empty: any title
    own = every or bool(include) and not given("title_include", include, SAMPLE_INCLUDE)
    if not own and titles:
        fits = [t for t in titles if include and re.search(include, t, re.I)]
        if len(fits) < len(titles):
            made = [p for t in titles if (p := _title_pattern(t))]
            include = "|".join(([include] if fits else []) + made)
    if exclude and given("title_exclude", exclude, SAMPLE_EXCLUDE):
        exclude = "|".join(x for x in exclude.split("|") if not any(re.search(x, t, re.I) for t in titles))
    refused = [t for t in titles if include and not re.search(include, t, re.I) or exclude and re.search(exclude, t, re.I)]
    return {"include": include, "exclude": exclude, "source": "own" if own else "job titles", "left_out": refused}
