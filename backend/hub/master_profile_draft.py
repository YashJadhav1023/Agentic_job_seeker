"""Reconcile AI drafts with facts the application worker can actually use."""
from __future__ import annotations

from datetime import date
import math
import re

from master_profile_facts import _lines, parse_master_facts
from screening_answers import month_skill, number, skill_key, skill_question

# Values rendered here use the same labels as the runtime profile reader.
_LABELS = {
    "title": "Current job title", "company": "Current company", "years": "Total experience",
    "city": "Current city", "state": "State", "country": "Country",
    "degree": "Degree", "university": "University", "grad_year": "Graduation year",
    "degree_level": "Highest qualification", "branch": "Branch",
    "earliest_start_date": "Earliest start date", "last_working_day": "Last working day",
    "willing_to_travel_percent": "Willing to travel", "reason_for_change": "Reason for change",
    "name": "Full name", "headline": "Headline", "linkedin": "LinkedIn",
    "github": "GitHub", "portfolio": "Portfolio",
    "notice_days": "Notice period", "serving_notice": "Serving notice",
    "notice_negotiable": "Notice negotiable", "can_join_immediately": "Can join immediately",
    "relocate": "Willing to relocate", "work_mode": "Work mode",
    "preferred_locations": "Preferred locations", "languages": "Languages",
    "shift_ok": "Shift OK", "night_shift_ok": "Night shift OK",
    "current_ctc": "Current CTC INR", "expected_ctc": "Expected CTC INR", "min_ctc": "Minimum CTC INR",
}
_FLAGS = {"serving_notice", "notice_negotiable", "can_join_immediately", "relocate", "shift_ok", "night_shift_ok"}
_PROTECTED_CONTACT_FIELDS = frozenset({"phone", "email", "postal_code"})


def _duration(n):
    if 0 < n < 1 and math.isclose(n * 12, round(n * 12)):
        return f"{round(n * 12)} months"
    return f"{n:g} year" + ("" if n == 1 else "s")


def _format_field(key, value):
    if value is None or value == "" or value == []:
        return None
    if key in _FLAGS:
        return {"yes": "Yes", "true": "Yes", "no": "No", "false": "No"}.get(str(value).strip().lower())
    if key in {"languages", "preferred_locations"} and isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    if key == "years":
        n = number(value, 50)
        return _duration(n) if n is not None else None
    if key == "willing_to_travel_percent":
        n = number(value, 100)
        return f"{n:g}%" if n is not None else None
    if key in {"earliest_start_date", "last_working_day"}:
        s = str(value).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return None
        try:
            return date.fromisoformat(s).isoformat()
        except ValueError:
            return None
    if key == "notice_days" or key.endswith("_ctc"):
        n = number(value, 180 if key == "notice_days" else 999999999)
        if n is None or not n.is_integer():
            return None
        return f"{int(n)} days" if key == "notice_days" else str(int(n))
    return str(value).strip()


def reconcile(draft, profile, existing, brief, resume, additions):
    """Validate runtime-readable facts, including values omitted by the model."""
    from career_apply_fields import facts
    base = facts({**profile, "applicant": {**(profile.get("applicant") or {}), "master_prompt": ""}})
    missing = []
    recorded = {}

    def record(skill, value):
        n = number(value, 50)
        if n is not None:
            recorded.setdefault(skill, set()).add(n)

    for label, value in ((profile.get("screening") or {}).get("skill_years") or {}).items():
        record(skill_key(label), value)
    for row in additions:
        if row.get("scope"):
            continue
        q = str(row.get("question") or "")
        months = month_skill(q)
        skill = months or skill_question(q)
        n = number(row.get("answer"), 600 if months else 50)
        if skill and n is not None:
            record(skill, n / 12 if months else n)

    explicit = {}
    historical = {}
    for text, is_resume in ((existing, False), (brief, False), (resume, True)):
        for line in _lines(text):
            fields, years = parse_master_facts(line)
            for name, duration in years.items():
                record(name, duration)
            for key, value in fields.items():
                if key not in _LABELS or value is None:
                    continue
                if not is_resume:
                    explicit[key] = value
                elif key in {"degree", "university", "grad_year", "degree_level", "branch",
                             "name", "linkedin", "github", "portfolio"}:
                    historical[key] = value if historical.get(key, value) == value else None

    verified = {}
    for key, label in _LABELS.items():
        value = base.get(key)
        if value in (None, "", []):
            value = explicit.get(key, historical.get(key))
        display = _format_field(key, value)
        if not display or "\n" in display or "\r" in display:
            continue
        line = f"{label}: {display}"
        parsed, _ = parse_master_facts(line)
        if parsed.get(key) is not None:
            verified[key] = line

    prose = []
    for raw in draft["master_prompt"].splitlines():
        line = raw.strip()
        if re.match(r"^(?:[-*] )?\[missing\b|^## (?:Verified profile facts|Verified skill durations)$", line, re.I):
            continue
        if re.match(r"^(?:[-*] )?(?:(?:phone |telephone )?device type|phone type|referral source|"
                    r"how did you (?:hear|find)[^:]*|previously employed here|which application source[^:]*)"
                    r"\s*[:?]", line.replace("**", ""), re.I):
            continue
        fields, years = parse_master_facts(line)
        segments = [seg.strip() for seg in re.split(r"[;|]", line) if seg.strip()]
        if (len(segments) >= 2
                and any(parse_master_facts(seg)[0].keys() & _PROTECTED_CONTACT_FIELDS for seg in segments)):
            items = [(seg, *parse_master_facts(seg)) for seg in segments]
        else:
            items = [(raw, fields, years)]
        for item_raw, item_fields, item_years in items:
            # Contact details stay in their existing profile fields. A generated
            # address or number must never replace the address used for sign-in.
            stripped_contact = bool(item_fields.keys() & _PROTECTED_CONTACT_FIELDS)
            if stripped_contact:
                item_fields = {k: v for k, v in item_fields.items() if k not in _PROTECTED_CONTACT_FIELDS}
            if item_years:
                for name in item_years:
                    if name not in recorded:
                        missing.append(f"Confirm experience with {name} in years or months.")
            if item_fields.keys() & _LABELS.keys():
                for key in item_fields.keys() & _LABELS.keys():
                    if key not in verified:
                        missing.append(f"Confirm {_LABELS[key].lower()}.")
            if stripped_contact or item_years or (item_fields.keys() & _LABELS.keys()):
                continue
            prose.append(item_raw)

    lines = []
    if verified:
        lines += ["## Verified profile facts", *("- " + v for v in verified.values())]
    durations = []
    for skill, values in sorted(recorded.items()):
        if len(values) != 1:
            missing.append(f"Conflicting durations for {skill}. Confirm one value.")
            continue
        n = next(iter(values))
        if not re.fullmatch(r"[a-z0-9.+#/_ -]{1,60}", skill):
            continue
        line = f"{skill}: {_duration(n)}"
        _, parsed = parse_master_facts(line)
        if parsed.get(skill) == n:
            durations.append("- " + line)
        else:
            missing.append(f"Review the experience duration for {skill}.")
    if durations:
        lines += ["## Verified skill durations", *durations]
    result = "\n".join(prose).strip()
    if lines:
        result = (result + "\n\n" + "\n".join(lines)).strip()
    known = {re.sub(r"\W+", " ", _LABELS[k].lower()).strip() for k in verified}
    pending = []
    seen = set()
    for note in missing + draft["missing_items"]:
        key = re.sub(r"\W+", " ", note.lower()).strip()
        if key and key not in seen and key not in known:
            pending.append(note)
            seen.add(key)
    return {"master_prompt": result, "missing_items": pending}
