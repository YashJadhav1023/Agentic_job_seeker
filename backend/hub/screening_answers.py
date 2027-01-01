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
    "software as a service": "saas",
    "infrastructure as code": "iac",
    "continuous integration and continuous delivery": "ci/cd",
    "continuous integration and continuous deployment": "ci/cd",
    "azure kubernetes service": "aks",
    "elastic kubernetes service": "eks",
    "google kubernetes engine": "gke",
    "microsoft 365": "m365",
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


_QUALIFIER = (r"(?:work|working|hands.on|professional|practical|relevant|in.depth|industry|commercial|total|overall|"
              r"related|prior|direct)")
_QUALS = rf"(?:{_QUALIFIER}(?: and|,)? )*"
_USING = r"(?:with|in|on|using|(?:of )?working (?:with|on|in))"
_YEARS_PATTERNS = tuple(re.compile(p) for p in (
    rf"how much {_QUALS}experience do you have {_USING} (.+)",
    r"(?:for )?how (?:long|many years) have you (?:(?:worked|been working) (?:with|in|on)|used|been using|(?:programmed|coded|developed|been (?:programming|coding|developing)) (?:with|in)) (.+?)(?: \(?in years\)?)?",
    r"(?:years?|yrs?) (?:you have (?:used|worked with|worked on|been using)|(?:spent )?(?:working with|using)) (.+)",
    rf"how many years of (.+?) {_QUALS}experience (?:do )?you have",
    r"(.+?) experience (?:in years?|\((?:in )?years?\))",
    rf"(?:how (?:many|much) )?(?:years?|yrs?)(?: of)? {_QUALS}experience(?: do you have)? {_USING} (.+)",
    rf"what is your {_QUALS}experience {_USING} (.+?) (?:in )?years?",
    r"(?:how many )?(?:years?|yrs?)(?: of)? (.+?) (?:work )?experience(?: do you have)?",
    rf"(?:your )?experience {_USING} (.+?) \((?:in )?years?\)",
    rf"(?:your )?experience {_USING} (.+?) (?:in )?years?",
))
_NOT_ONE_SKILL_RX = re.compile(r"\b(?:and|or|at least|minimum|this|our|the role|years|months|experience)\b")


def _experience_text(question):
    q = re.sub(r"\s+", " ", str(question or "").split("|")[0].strip().lower())
    q = re.sub(r"\s*\(\d+\s*[-–]\s*\d+\)\s*[?*]*\s*$", "", q)  # an input range such as "(0-50)"
    q = q.lstrip("* ").rstrip(" ?*:.✱")
    q = re.sub(r"^([a-z0-9.+#/ -]{1,40}?) ?[-–:] (?:total )?((?:years?|yrs?) of experience)$", r"\2 with \1", q)
    return re.sub(r"^(?:please )?(?:(?:mention|enter|specify|state|provide|indicate|share) )?(?:(?:the|your) )?"
                  r"(?:total )?(?:number of )?(?=years?\b|yrs?\b|how many years\b)", "", q)


def _experience_subject(question):
    """What a request for an amount of experience is about: 'kubernetes, docker'. None when it is not such a request."""
    q = _experience_text(question)
    for pattern in _YEARS_PATTERNS:
        m = pattern.fullmatch(q)
        if m:
            return re.sub(r"\s*\((?:in )?years?\)$", "", m[1]).strip()
    return None


def _expand_acronym(skill):
    """'software as a service (saas)' -> 'saas'. A bracket that is not the same name in short form is kept."""
    m = re.fullmatch(r"([^()]+?)\s*\(([a-z0-9/+.# -]{2,12})\)", skill)
    if not m:
        return skill
    words = re.findall(r"[a-z0-9]+", m[1])
    short = re.sub(r"[^a-z0-9]", "", m[2])
    initials = {"".join(w[0] for w in words), "".join(w[0] for w in words if w not in ("and", "as", "a", "of", "the", "for"))}
    if skill_key(m[1]) == skill_key(m[2]) or len(words) > 1 and short in initials:
        return m[2].strip()
    return skill


def _one_skill(skill):
    # "What is your Docker experience in years" is about docker; "... using Docker professionally" as well.
    skill = re.sub(r"^(?:(?:what is|what's) )?(?:your|the|my) |^what is | (?:professionally|commercially)$", "", _expand_acronym(skill)).strip()
    if skill in ALIASES:
        return ALIASES[skill]
    if all(re.fullmatch(_QUALIFIER, word) for word in re.sub(r"\b(?:and|of|experience)\b", " ", skill).split()):
        return None  # "years of total professional experience" names no skill
    if skill == "it":
        return None  # "experience in IT" is the whole career
    if not re.fullmatch(r"\.?[a-z0-9][a-z0-9 .+#/_-]{0,60}", skill) or _NOT_ONE_SKILL_RX.search(skill):
        return None
    if re.search(r"\b(?:developer|engineer|architect|specialist|lead)s?$", skill) \
            or re.search(r"\b(?:project|product|engineering|devops|account|hiring|delivery|program|team|operations|it)\s+(?:manager|admin|administrator)s?$", skill):
        return None  # a job title ("terraform developer", "engineering manager"), not a skill
    return skill_key(skill)


def skill_question(question):
    """Recognize requests for an amount, never compound requirements or yes/no thresholds."""
    canonical = re.fullmatch(r"skill experience years: (.+)", _experience_text(question))
    if canonical:
        return skill_key(canonical[1])
    subject = _experience_subject(question)
    return _one_skill(subject) if subject else None


_SLASH_NAMES = ("ci/cd", "tcp/ip", "pl/sql", "qemu/kvm")
_SKILL_NOISE_RX = re.compile(r"\s+(?:services?|infrastructure|(?<!azure )(?<!data )pipelines?|implementation|technologies|tools?|"
                             r"platforms?|concepts?|scripting|programming)$")
_OPTIONAL_NOTE_RX = re.compile(r"\s*\([^()]*\b(?:prefer\w*|optional|nice to have|a plus)\b[^()]*\)")


def _skill_list(text):
    """-> (skills, any_of) for 'docker, kubernetes and aws' / 'powershell, python or bash'; None if a part is not a skill.
    Every named skill is kept, so nothing is answered from only some of them."""
    text = _OPTIONAL_NOTE_RX.sub("", text)
    text = re.sub(r"^(?:the )?(?:scripting|programming|coding) (?:using|with|in) ", "", text)
    text = re.sub(r"[^,;/()]+?\s*\([a-z0-9/+.# -]{2,12}\)", lambda m: " " + _expand_acronym(m[0].strip()), text).strip()
    for alias in ALIASES:
        if " and " in alias:
            text = re.sub(rf"\b{re.escape(alias)}\b", ALIASES[alias], text)
    for name in _SLASH_NAMES:
        text = text.replace(name, name.replace("/", "\0"))
    any_of = bool(re.search(r"\bor\b", text)) and not re.search(r"\band\b|[&/()]", text)
    skills = []
    for part in re.split(r"\s*(?:[,;/&()]|\band\b|\bor\b)\s*", text):
        part = part.replace("\0", "/").strip()
        while part and part not in ALIASES and (short := _SKILL_NOISE_RX.sub("", part)) != part:
            part = short
        if part.endswith(" cloud") and skill_key(part[:-6]) in ("aws", "azure", "gcp"):
            part = part[:-6]  # "Oracle Cloud" and "Oracle" are different products, "Azure cloud" is Azure
        if not part:
            continue
        skill = _one_skill(part)
        if not skill or len(skill.split()) > 4:
            return None
        if skill not in skills:
            skills.append(skill)
    return (tuple(sorted(skills)), any_of) if skills and len(skills) <= 25 else None


def experience_skills(question):
    """Skills named by one 'how many years' question: ('docker', 'kubernetes') for 'Kubernetes, Docker'. None if unclear."""
    if NEGATION_RX.search(str(question or "")) or re.search(r"\bmonths?\b", str(question or ""), re.I):
        return None
    single = skill_question(question)
    if single:
        return (single,)
    subject = _experience_subject(question)
    found = _skill_list(subject) if subject else None
    return found[0] if found else None


_PRESENCE_RX = re.compile(
    r"(?P<ask>do you have |have you got |i have )?(?:any |some |prior |previous )?"
    r"(?P<strong>(?:(?:strong|solid|extensive|proven|deep|expert|advanced|in.depth|significant)(?:,| and)? )*)"
    rf"{_QUALS}experience {_USING} (?P<skills>.+)|(?P<used>have you (?:ever )?(?:worked (?:hands.on )?(?:with|on)|used) |are you experienced (?:in|with) )(?P<more>.+?)(?: before| at work| professionally)?")


def skill_presence(question):
    """-> {'skills', 'any_of', 'strong', 'asks'} for a yes/no question or statement about having experience, else None.
    'strong' marks a claim about depth that a duration cannot prove; 'asks' is False for a bare 'Experience with X'."""
    text = _experience_text(question)
    if NEGATION_RX.search(text) or re.search(r"\b(?:years?|yrs?|months?|how|what|which|if|our|this|such as|like)\b|[?.!] |\d+\s*\+", text):
        return None
    m = _PRESENCE_RX.fullmatch(text)
    found = _skill_list(m["skills"] or m["more"]) if m else None
    if not found or any(re.match(r"(?:us|you|them|me)\b", skill) for skill in found[0]):  # "worked with us before"
        return None
    return {"skills": found[0], "any_of": found[1], "strong": bool(m["strong"]), "asks": bool(m["ask"] or m["used"])}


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


_RULE_WORDS = {"", "none", "true", "yes", "1", "on", "false", "no", "0", "off"}  # what the readers of these settings understand


def _validate_rules(profile) -> str | None:
    """A decision nobody can read would silently count as "not decided": the owner is told instead."""
    from question_meaning import ANSWER_RULES, STANDING_RULES
    rules = profile.get("answer_rules")
    if rules is not None and not isinstance(rules, dict):
        return "answer_rules must be an object"
    for name in (*ANSWER_RULES, "replace_old_resume", "follow_company", *STANDING_RULES):
        if str((rules or {}).get(name)).strip().casefold() not in _RULE_WORDS:
            return f"answer_rules.{name} must be true, false, or null (null = ask me)"
    return None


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
    amount = (profile.get("compensation") or {}).get("current_fixed_ctc_inr")
    if amount not in (None, "") and number(amount, 10**10) is None:
        return "compensation.current_fixed_ctc_inr must be an amount in rupees a year, or null"
    if error := _validate_rules(profile):
        return error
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
