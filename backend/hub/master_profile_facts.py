"""Read explicit facts in the candidate's Master Profile without changing stored settings."""

from __future__ import annotations

from datetime import date
import re
from urllib.parse import urlsplit

from screening_answers import number, skill_key, skill_question


_TEXT = {
    "current role": "title", "current title": "title", "current job title": "title",
    "current company": "company", "current employer": "company",
    "current location": "city", "current city": "city", "city": "city",
    "state": "state", "country": "country", "postal code": "postal_code",
    "headline": "headline", "degree": "degree", "university": "university",
    "branch": "branch", "specialization": "branch", "specialisation": "branch", "reason for change": "reason_for_change",
    "nationality": "nationality",
    "full name": "name", "candidate name": "name", "name": "name",
    "highest qualification": "degree_level", "degree level": "degree_level",
    "gpa": "gpa", "cgpa": "gpa",
}
_BOOL = {
    "willing to relocate": "relocate", "serving notice": "serving_notice",
    "notice negotiable": "notice_negotiable", "notice period negotiable": "notice_negotiable",
    "can join immediately": "can_join_immediately", "immediate joiner": "can_join_immediately",
    "shift ok": "shift_ok", "night shift ok": "night_shift_ok",
    "open to shifts": "shift_ok", "open to night shifts": "night_shift_ok",
    "willing to work night shifts": "night_shift_ok",
    "at least 18 years old": "adult", "valid passport": "has_valid_passport",
    # A licence for a car. "Forklift licence" or "Two wheeler licence" is another fact and stays text.
    **{f"{valid}{who} licen{letter}e": "driving_licence" for valid in ("", "valid ") for who in ("driving", "driver s", "drivers", "driver") for letter in "cs"},
}
GENERATED_HEADINGS = ("## Verified profile facts", "## Verified skill durations", "## Work authorization by country")
_WORK_COUNTRY = re.compile(r"authori[sz]ed to work in (?:the )?([a-z][a-z .&-]{1,50})\s*:\s*(yes|no)", re.I)
# Sentences written by earlier drafts. Like the generated sections, they are a snapshot: a later profile edit wins.
_DRAFT_SENTENCE = re.compile(r"[-•*\s]*(?:[a-z0-9.+#/_ -]{1,60}? experience totals .*|my notice period is \d.*)", re.I)
_PROSE_NOTICE = re.compile(r"my notice period is (\d{1,3}) days?", re.I)
_TOTAL = {"total experience", "overall experience", "total years of experience",
          "total work experience", "years of experience", "experience", "experience years"}
_DURATION = r"(\d{1,2}(?:\.\d{1,2})?)\s*(years?|yrs?|months?|mos?)"
_MISSING = re.compile(r"(?:n/?a|none|unknown|not (?:provided|specified|stated|available)|tbd|[-?]+|<.*>|\[.*\])", re.I)


def _duration(amount: str, unit: str):
    n = float(amount)
    if unit.lower().startswith("m"):
        n /= 12
    return number(n, 50)


def _field(key: str, value: str):
    if key in ("skills", "technical skills", "tech stack", "tools"):
        items = [item.strip() for item in re.split(r"[,;]", value) if item.strip()]
        if all(re.fullmatch(r"[a-zA-Z0-9.+#/_ -]{1,60}", item) and not re.search(r"\b(?:years?|months?)\b", item, re.I)
               for item in items):
            return "master_skills", items
    if key in ("email", "email address") and re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", value):
        return "email", value
    if key in ("mobile", "phone", "mobile number", "phone number") and re.fullmatch(r"\+?[\d ()-]{7,24}", value):
        if 7 <= len(re.sub(r"\D", "", value)) <= 15:
            return "phone", value
    link = re.fullmatch(r"(linkedin|github|portfolio|website)(?: profile)?(?: url)?", key)
    if link and re.fullmatch(r"https://[^\s<>]+", value):
        try:
            url = urlsplit(value)
        except ValueError:
            return "", None
        host = (url.hostname or "").lower()
        target = link[1]
        if host and not url.username and (target in ("website", "portfolio") or
                                         host == target + ".com" or host.endswith("." + target + ".com")):
            return "portfolio" if target == "website" else target, value
    if key in ("last working day", "earliest start date", "earliest joining date"):
        try:
            return ("last_working_day" if key == "last working day" else "earliest_start_date"), date.fromisoformat(value).isoformat()
        except ValueError:
            return "", None
    if key in ("willing to travel", "willing to travel percent", "travel") and value.endswith("%"):
        return "willing_to_travel_percent", number(value[:-1], 100)
    if key in _TEXT and len(value) <= 250:
        return _TEXT[key], value
    if key in _BOOL and value.lower() in ("yes", "no", "true", "false"):
        return _BOOL[key], value.lower() in ("yes", "true")
    if key in _TOTAL:
        match = re.fullmatch(_DURATION, value, re.I)
        return "years", _duration(*match.groups()) if match else number(value, 50)
    if key in ("notice period", "notice period days"):
        match = re.fullmatch(r"(\d{1,3})\s*days?", value, re.I)
        days = match[1] if match else value
        return "notice_days", number(days, 180) if days.isdigit() else None
    ctc = re.fullmatch(r"(current|expected|minimum|min) (?:annual )?ctc(?: \(?inr\)?)?", key)
    if ctc:
        # Only unambiguous annual INR amounts. Currency/unit checks still run on the employer's question.
        amount = None
        lpa = re.fullmatch(r"(?:INR\s*|₹\s*)?(\d{1,3}(?:\.\d{1,3})?)\s*LPA", value, re.I)
        rupees = re.fullmatch(r"(INR\s*|₹\s*)?(\d{5,9}|\d{1,2}(?:,\d{2}){1,3},\d{3}|\d{2,3},\d{3})(\s*INR)?", value, re.I)
        if lpa:
            amount = round(float(lpa[1]) * 100000)
        elif rupees and ("inr" in key or rupees[1] or rupees[3]):
            amount = int(rupees[2].replace(",", ""))
        return ctc[1].replace("minimum", "min") + "_ctc", amount
    if key in ("preferred locations", "languages", "languages spoken", "languages known"):
        return ("preferred_locations" if key == "preferred locations" else "languages"), [
            s.strip() for s in re.split(r"[,;]", value) if s.strip()]
    if key == "work mode":
        match = re.fullmatch(r"(any|remote|hybrid|on-?site)(?:\s*\([^()]*\))?", value, re.I)
        if match:
            return "work_mode", match[1]
    if key in ("graduation year", "year of graduation") and re.fullmatch(r"(?:19|20)\d\d", value):
        return "grad_year", value
    return "", None


def _lines(prompt: str):
    for raw in prompt[:24000].splitlines():
        line = re.sub(r"^(?:[-•*] |#{1,6} )", "", raw.strip()).replace("**", "").strip().rstrip(".")
        # Accept lists of complete durations, without splitting locations, prose or currency values.
        durations = re.sub(r"^(?:skill years|skill experience|skills):\s*", "", line, flags=re.I)
        entries = re.split(r"[,;]\s*", durations)
        if all(re.fullmatch(r"[a-z0-9.+#/_ -]{1,60}?\s*:\s*" + _DURATION, entry, re.I) for entry in entries):
            yield from entries
        else:
            yield line


def answer_rules(profile: dict) -> dict[str, bool]:
    """How the owner wants to be answered where a fact alone does not decide, from profile.yaml `answer_rules`.

    Only what he really decided is in the result: a missing, empty or unreadable value means that he is asked."""
    stored = (profile or {}).get("answer_rules")
    words = {"true": True, "yes": True, "1": True, "on": True, "false": False, "no": False, "0": False, "off": False}
    read = {name: words.get(str(stored.get(name)).strip().casefold()) for name in answer_rule_names()} if isinstance(stored, dict) else {}
    return {name: value for name, value in read.items() if value is not None}


def answer_rule_names() -> tuple[str, ...]:
    from question_meaning import ANSWER_RULES, STANDING_RULES
    return *ANSWER_RULES, "replace_old_resume", *STANDING_RULES


def parse_work_authorization(prompt: str) -> dict:
    """{country: bool} from explicit 'Authorized to work in <country>: Yes/No' lines. Conflicting lines are dropped."""
    from career_apply_decide import _authorization_countries
    found: dict = {}
    for line in _lines(prompt):
        match = _WORK_COUNTRY.fullmatch(line)
        countries = _authorization_countries(match[1], profile=True) if match else set()
        if len(countries) == 1:
            country, answer = next(iter(countries)), match[2].lower() == "yes"
            found[country] = answer if found.get(country, answer) == answer else None
    return {country: answer for country, answer in found.items() if answer is not None}


def parse_master_facts(prompt: str) -> tuple[dict, dict]:
    """Read runtime-supported assertions without mutating the caller's facts."""
    fields, years = {}, {}
    for line in _lines(prompt):
        notice = _PROSE_NOTICE.fullmatch(line)
        if notice:
            line = f"Notice period: {notice[1]} days"
        label, sep, value = line.partition(":")
        key = re.sub(r"['\u2019]", " ", skill_key(label.replace("_", " ")))
        value = value.strip()
        if sep and value and not _MISSING.fullmatch(value):
            field, parsed = _field(key, value)
            if field:
                if parsed is not None:
                    fields[field] = parsed if fields.get(field, parsed) == parsed else None
                continue

        # Require a complete assertion, never a number in a requirement or a job description.
        match = re.fullmatch(r"([a-z0-9.+#/_ -]{1,60}?)\s*(?:[:–—-]|\|)\s*" + _DURATION, line.strip("| "), re.I)
        if not match and not re.match(r"(?:total|overall|my|i)\b", line, re.I):
            # "AWS experience totals 1 year": the sentence form earlier drafts used for each skill.
            match = re.fullmatch(r"([a-z0-9.+#/_ -]{1,60}?) experience (?:totals|is) " + _DURATION, line, re.I)
        if match:
            label, amount, unit = match.groups()
            label = re.sub(r"^(?:experience (?:in|with) )|(?: experience)$", "", label.strip(), flags=re.I)
        else:
            match = re.fullmatch(r"(?:I have )?" + _DURATION + r"(?: of)? (?:(?:hands.on )?experience )?(?:in|with|using) (.+)", line, re.I)
            if not match:
                continue
            amount, unit, label = match.groups()
        if "|" in label or label.casefold() in {"skills", "skill", "notice period", "notice", "duration", "tenure"}:
            continue
        skill = skill_question("Years of experience with " + label.strip())
        n = _duration(amount, unit)
        if skill and n is not None:
            years[skill] = n if years.get(skill, n) == n else None

    return fields, years


def apply_master_facts(facts: dict) -> None:
    """Overlay labeled facts for this run only. Never turn total tenure into per-skill years."""
    prompt = facts.get("master_prompt") or ""
    if not prompt:
        return
    # A generated summary is a snapshot. A later profile edit must win, while
    # explicit notes outside the generated sections retain their usual priority.
    notes, generated = [], []
    snapshot = False
    for line in prompt.splitlines():
        if line.lstrip().startswith("#"):
            snapshot = line.strip() in GENERATED_HEADINGS
        (generated if snapshot or _DRAFT_SENTENCE.fullmatch(line) else notes).append(line)
    fields, years = parse_master_facts("\n".join(notes))
    if generated:
        extra, durations = parse_master_facts("\n".join(generated))
        for key, value in extra.items():
            if facts.get(key) in (None, "", []):
                fields.setdefault(key, value)
        for key, value in durations.items():
            if key not in facts["skill_years"]:
                years.setdefault(key, value)
    facts.update(fields)
    if "name" in fields:
        parts = (fields["name"] or "").split()
        facts.update(first=parts[0] if parts else "", last=" ".join(parts[1:]))
    countries = parse_work_authorization(prompt)
    if countries:
        from career_apply_decide import _authorization_countries, explicit_bool
        stored = facts.get("work_auth")
        home = _authorization_countries(facts.get("country"), profile=True)
        general = explicit_bool(stored)
        if isinstance(stored, dict):
            facts["work_auth"] = {**countries, **stored}
        elif set(countries) - home and (stored in (None, "") or general is not None):
            # A plain profile Yes/No is about the home country only. Keep it, and add the countries the owner named.
            facts["work_auth"] = {**countries, **({c: general for c in home} if general is not None else {})}
    # A conflict must also suppress older stored durations until the draft is corrected.
    facts["skill_years"].update(years)
    if years or facts.get("master_skills"):
        existing = [s.strip() for s in facts.get("skills", "").split(",") if s.strip()]
        keys = {skill_key(s) for s in existing}
        for name in facts.get("master_skills") or []:
            if skill_key(name) not in keys:
                existing.append(name)
                keys.add(skill_key(name))
        existing.extend(k for k, v in years.items() if k not in keys and v)
        facts["skills"] = ", ".join(existing)
