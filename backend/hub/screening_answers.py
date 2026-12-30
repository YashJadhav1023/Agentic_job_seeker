"""Optional, explicit screening facts and canonical skill-experience questions."""
from __future__ import annotations

from datetime import date
import math
import re

ALIASES = {
    "k8s": "kubernetes",
    "js": "javascript",
    "ts": "typescript",
    "nodejs": "node.js",
    "node js": "node.js",
    "postgres": "postgresql",
    "py": "python",
    "aws cloud": "aws",
    "amazon web services": "aws",
    "gcp cloud": "gcp",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "azure cloud": "azure",
    "microsoft azure": "azure",
    "docker containers": "docker",
    "ci/cd pipelines": "ci/cd",
}

BOOL_FIELDS = ("can_join_immediately", "notice_negotiable", "shift_ok", "night_shift_ok",
               "is_18_or_older", "previously_employed_here", "has_valid_passport")
TEXT_FIELDS = ("nationality", "how_did_you_hear", "reason_for_change")
# Legacy facts stay in their existing sections; these aliases are accepted for imported profiles.
LEGACY_FIELDS = ("total_experience_years", "notice_period_days", "current_company", "current_title",
                 "current_location", "preferred_locations", "willing_to_relocate")


# Negation, exclusion and antonym wording. A question with any of these means something different from its positive
# twin, so saved answers, the skills list and the model are never used for it (form_qa, career_apply_decide).
NEGATION_RX = re.compile(
    r"\b(?:not|no|never|without|except|excluding|besides|other than|apart from|avoid\w*|dislike\w*|refuse\w*|cannot|"
    r"lack\w*|none|neither|nor|least|weak\w*|worst|stop\w*|quit\w*|"
    r"un(?:able|aware|comfortable|familiar|willing|interested|happy|keen|qualified|skilled|experienced|prepared|"
    r"available|sure|certain|confident|trained|eligible|fit|used)\w*|"
    r"in(?:capable|experienced|competent|eligible|ability)\w*)\b|n['’]t\b", re.I)


def skill_key(skill):
    key = re.sub(r"\s+", " ", str(skill or "").strip().casefold())
    return ALIASES.get(key, key)


def skill_question(question):
    """Recognize requests for an amount, never compound requirements or yes/no thresholds."""
    q = re.sub(r"\s+", " ", str(question or "").split("|")[0].strip().lower()).rstrip(" ?*:.")
    canonical = re.fullmatch(r"skill experience years: (.+)", q)
    if canonical:
        return skill_key(canonical[1])
    patterns = (
        r"how much (?:work |hands.on |professional |practical )?experience do you have (?:with|in|using|on) (.+)",
        r"how (?:long|many years) have you (?:(?:worked|been working) (?:with|in|on)|used|been using) (.+)",
        r"(.+?) experience (?:in years?|\((?:in )?years?\))",
        r"(?:how many )?(?:years?|yrs?)(?: of)? (?:work |hands.on |professional |practical |relevant )?experience(?: do you have)? (?:with|in|using|on|(?:of )?working (?:with|on)) (.+)",
        r"what is your (?:relevant |work )?experience (?:in|with|on|using) (.+?) (?:in )?years?",
        r"(?:how many )?(?:years?|yrs?)(?: of)? (.+?) (?:work )?experience(?: do you have)?",
        r"(?:your )?experience (?:with|in|using|on) (.+?) \((?:in )?years?\)",
        r"(?:your )?experience (?:with|in|using|on) (.+?) (?:in )?years?",
    )
    for pattern in patterns:
        m = re.fullmatch(pattern, q)
        if not m:
            continue
        skill = re.sub(r"\s*\((?:in )?years?\)$", "", m[1]).strip()
        if skill in {"work", "professional", "total", "overall", "relevant", "related", "industry", "experience",
                     "total work", "overall work", "total professional", "overall professional"}:
            return None
        if not re.fullmatch(r"\.?[a-z0-9][a-z0-9 .+#/_-]{0,60}", skill) or re.search(r"\b(?:and|or|at least|minimum|this|our|the role|years|months|experience)\b", skill):
            return None
        if re.search(r"\b(?:developer|engineer|architect|specialist|lead)s?$", skill) \
                or re.search(r"\b(?:project|product|engineering|devops|account|hiring|delivery|program|team|operations|it)\s+(?:manager|admin|administrator)s?$", skill):
            return None  # a job title ("terraform developer", "engineering manager"), not a skill
        return skill_key(skill)
    return None


def month_skill(question):
    """Month replies have their own exact question keys, never saved as canonical years."""
    text = str(question or "").split("|")[0].lower().strip()
    if not re.search(r"\bmonths?\b", text) or re.search(r"\b(?:years?|yrs?)\b", text):
        return None
    return skill_question(re.sub(r"\bmonths?\b", "years", text))


def total_threshold(label):
    """A yes/no minimum for total experience has no skill or job title attached."""
    text = re.sub(r"\s+", " ", str(label or "").lower()).strip().rstrip("?*. ")
    match = re.fullmatch(
        r"do you have (?:(at least|a minimum of|more than|over) )?(\d{1,2}(?:\.\d{1,2})?)(\+)? "
        r"(?:years?|yrs?)(?: of)? (?:(?:total|overall|work|professional) ){0,2}experience", text)
    if match and (match[1] or match[3]):
        return float(match[2]), match[1] in ("over", "more than")
    return None


def skill_threshold(label):
    """Return an explicit comparison and a single normalized skill, or None for ordinary questions."""
    text = re.sub(r"\s+", " ", str(label or "").lower()).strip().rstrip("?*. ")
    presence = re.fullmatch(r"(?:do you have (?:any )?(?:hands.on |work )?experience (?:in|on|with|using)|have you worked with) (.+)", text)
    if presence:
        # Only a verified positive duration confirms experience. Missing data is not a "No".
        return skill_question("Years of experience with " + presence[1]), 0, True
    match = re.fullmatch(
        r"do you have (?:(at least|a minimum of|more than|over) )?(\d{1,2}(?:\.\d{1,2})?)(\+)? "
        r"(?:years?|yrs?)(?:(?: of)? (?:work )?experience)? (?:working )?(?:in|on|with|using) (.+)", text)
    if not match or (not match[1] and not match[3]):
        return None
    skill = skill_question("Years of experience with " + match[4])
    return skill, float(match[2]), match[1] in ("over", "more than")


def verified_skill_years(facts, skill):
    """Use a saved number or a single explicit resume line. Never derive years from a job title or date range."""
    if not skill:
        return None
    for source, key in ((facts.get("skill_years"), skill), (facts.get("qa"), "skill experience years:" + skill)):
        if source and key in source:
            return number(source[key], 50)
    found = set()
    for line in str(facts.get("resume_text") or "")[:24000].splitlines():
        match = re.fullmatch(r"\s*(?:[-•*]\s*)?([a-z0-9.+#/_ -]{1,60}?)\s*[:–—-]\s*"
                             r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:years?|yrs?)\.?\s*", line, re.I)
        if match and skill_key(match[1]) == skill:
            found.add(number(match[2], 50))
    return found.pop() if len(found) == 1 else None


def verified_skills(facts):
    """Profile skills with evidence: positive duration, explicit Master Profile list or resume 'Skills:' line.
    A job-search keyword alone isn't evidence of a skill."""
    listed = {skill_key(item) for item in facts.get("master_skills") or []}
    for line in str(facts.get("resume_text") or "")[:30000].splitlines():
        if re.fullmatch(r"(?:technical\s+)?(?:skills|technologies|tools)\s*:\s*.*", line, re.I):
            listed |= {skill_key(x) for x in re.split(r"[,;|]", line.split(":", 1)[1])}
    skills = []
    for item in str(facts.get("skills") or "").split(","):
        s = item.strip()
        if not s or s in skills:
            continue
        years = verified_skill_years(facts, skill_key(s))
        if (years > 0) if years is not None else skill_key(s) in listed:
            skills.append(s)
    return skills


def number(value, maximum):
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        n = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return n if math.isfinite(n) and 0 <= n <= maximum else None


def merge_identical_skill_aliases(profile):
    """Collapse equivalent imported skills only when the recorded durations agree."""
    screening = profile.get("screening") if isinstance(profile, dict) else None
    skills = screening.get("skill_years") if isinstance(screening, dict) else None
    if not isinstance(skills, dict):
        return False
    seen = {}
    duplicates = []
    for label, value in skills.items():
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 60:
            continue
        key = skill_key(label)
        years = number(value, 50)
        if years is not None and seen.get(key) == years:
            duplicates.append(label)
        else:
            seen[key] = years
    for label in duplicates:
        del skills[label]
    return bool(duplicates)


def validate(profile):
    """Return a validation error string or None; no implicit defaults for unknown facts."""
    s = profile.get("screening") or {}  # a bare "screening:" key in profile.yaml is None
    if not isinstance(s, dict):
        return "screening must be an object"
    for name in (*BOOL_FIELDS, "willing_to_relocate"):
        if name in s and s[name] is not None and type(s[name]) is not bool:
            return f"screening.{name} must be true, false, or null"
    for name in (*TEXT_FIELDS, "current_company", "current_title", "current_location"):
        if name in s and s[name] is not None and (not isinstance(s[name], str) or len(s[name]) > 500):
            return f"screening.{name} must be text of at most 500 characters"
    for name in ("languages", "preferred_locations"):
        if name in s and s[name] is not None and (not isinstance(s[name], list) or
                any(not isinstance(v, str) or not v.strip() or len(v) > 100 for v in s[name])):
            return f"screening.{name} must be a list of text values"
    if s.get("work_mode") not in (None, "", "remote", "hybrid", "onsite", "any"):
        return "screening.work_mode must be remote, hybrid, onsite, any, or null"
    if s.get("earliest_start_date") not in (None, ""):
        try:
            value = s["earliest_start_date"]
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except (TypeError, ValueError):
            return "screening.earliest_start_date must be YYYY-MM-DD"
    for section, key, maximum, whole in (
        (s, "total_experience_years", 50, False), (s, "notice_period_days", 180, True),
        (s, "willing_to_travel_percent", 100, False),
        (profile.get("applicant", {}), "experience_years", 50, False),
        (profile.get("compensation", {}), "notice_period_days", 180, True),
    ):
        v = section.get(key)
        if v not in (None, ""):
            n = number(v, maximum)
            if n is None or (whole and not n.is_integer()):
                return f"{key} must be between 0 and {maximum}" + (" (whole days)" if whole else "")
    skills = s.get("skill_years") or {}  # a bare "skill_years:" key is None
    if not isinstance(skills, dict):
        return "screening.skill_years must be an object"
    seen = set()
    for skill, years in skills.items():
        if not isinstance(skill, str) or not skill.strip() or len(skill) > 60:
            return "screening.skill_years requires nonempty skill names (up to 60 characters)"
        key = skill_key(skill)
        if key in seen:
            return f"screening.skill_years contains duplicate skill: {skill}"
        seen.add(key)
        if number(years, 50) is None:
            return f"screening.skill_years.{skill} must be between 0 and 50"
    return None
