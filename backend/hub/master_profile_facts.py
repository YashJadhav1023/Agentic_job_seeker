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
    "full name": "name", "candidate name": "name", "name": "name", "middle name": "middle",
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
_DURATION = r"(\d{1,3}(?:\.\d{1,2})?)\s*(years?|yrs?|months?|mos?)"
_YEARS_AND_MONTHS = re.compile(r"(\d{1,2})\s*(?:years?|yrs?)\s*(?:and\s*)?(\d{1,2})\s*(?:months?|mos?)", re.I)
# How he wants to be answered at every employer: the label in the Master Prompt -> the name in `answer_rules`.
STANDING = {
    "relatives at the employer": "relatives_at_company", "worked for the employer before": "worked_at_company_before",
    "office days in my preferred locations": "office_days_in_my_cities", "office days in my cities": "office_days_in_my_cities",
    "interviews on working days": "interview_on_working_days", "other paid work or directorships": "other_paid_work", "other paid work": "other_paid_work",
    "fixed term contracts": "fixed_term_contract", "fixed term contract": "fixed_term_contract",
    "night or overseas shifts": "night_or_overseas_shift", "night or overseas shift": "night_or_overseas_shift",
    "holding other job offers": "other_job_offers", "other job offers": "other_job_offers",
    "non compete or similar agreement": "restrictive_agreement", "non compete or similar agreements": "restrictive_agreement",
}
_LISTS = ("master_skills", "languages", "preferred_locations", "certifications", "employers_named")
_SPONSOR_COUNTRY = re.compile(r"(?:needs?|requires?) (?:a )?(?:visa )?sponsorship in (?:the )?([a-z][a-z .&-]{1,50})\s*:\s*(yes|no)", re.I)
_NO_JOB = re.compile(r"(?:i (?:have|am) )?(?:no (?:current )?job (?:now|at the moment|right now)|(?:currently|now) (?:unemployed|not employed|without a job))|current (?:job|employment)\s*:\s*(?:no|none|no job)|(?:currently )?employed(?: now)?\s*:\s*no", re.I)
_HAS_JOB = re.compile(r"(?:currently )?employed(?: now)?\s*:\s*yes", re.I)
_PAY_LINE = re.compile(r"(current|expected|minimum|min) (?:annual )?(?:salary|pay|ctc|compensation)(?: in (?P<country>.+)| (?P<open>when a form names no currency))?")
_CURRENCIES = {"\u20ac": "EUR", "euro": "EUR", "euros": "EUR", "\u00a3": "GBP", "\u20b9": "INR", **{c: c.upper() for c in
               "inr eur gbp usd cad aud nzd sgd hkd aed sar qar chf sek nok dkk pln czk huf ron jpy cny krw zar myr thb php idr brl mxn try ils ngn kes ghs egp mad tnd tzs ugx zmw etb pkr bdt lkr npr vnd twd khr clp cop pen ars uyu bgn rsd isk uah gel amd azn kzt bhd kwd omr jod mur".split()}}
_COUNTRY_MONEY = {**dict.fromkeys("DE FR ES IT NL BE AT IE PT FI GR LU SK SI EE LV LT MT CY HR".split(), "EUR"), "IN": "INR", "GB": "GBP", "US": "USD", "CA": "CAD", "AU": "AUD", "NZ": "NZD",
                  "SG": "SGD", "HK": "HKD", "AE": "AED", "SA": "SAR", "QA": "QAR", "CH": "CHF", "SE": "SEK", "NO": "NOK", "DK": "DKK", "PL": "PLN", "CZ": "CZK", "HU": "HUF", "RO": "RON", "JP": "JPY",
                  "CN": "CNY", "KR": "KRW", "ZA": "ZAR", "MY": "MYR", "TH": "THB", "PH": "PHP", "ID": "IDR", "BR": "BRL", "MX": "MXN", "TR": "TRY", "IL": "ILS",
                  "NG": "NGN", "KE": "KES", "GH": "GHS", "EG": "EGP", "MA": "MAD", "TN": "TND", "TZ": "TZS", "UG": "UGX", "ZM": "ZMW", "ET": "ETB", "PK": "PKR", "BD": "BDT", "LK": "LKR", "NP": "NPR",
                  "VN": "VND", "TW": "TWD", "CL": "CLP", "CO": "COP", "PE": "PEN", "AR": "ARS", "BG": "BGN", "RS": "RSD", "IS": "ISK", "UA": "UAH", "BH": "BHD", "KW": "KWD", "OM": "OMR", "JO": "JOD"}
_PERIODS = {"year": "year", "annum": "year", "yearly": "year", "annually": "year", "annual": "year", "month": "month", "monthly": "month", "week": "week", "weekly": "week", "day": "day", "hour": "hour", "hourly": "hour"}
_BASIS = ("gross", "net", "base", "fixed", "part time")
_SKILL_HEADING = re.compile(r"\b(?:skills?|technolog\w+|tools?|tech stack|competenc\w+|expertise)\b", re.I)
_OPEN_HEADING = re.compile(r"^#*\s*(?:.*\b(?:notes?|facts?|details?|summary|profile|about me|information)\b.*)?$", re.I)
# "Project management: 3 years" is a skill where skills are listed; anywhere else such a label is the length of something.
_NOT_A_SKILL = re.compile(r"\b(?:jobs?|projects?|roles?|employers?|company|position|certificates?|education|courses?|degree|diploma|training|internships?|apprenticeship|probation\w*|notice|contracts?|gaps?|"
                          r"breaks?|career|duration|tenure|periods?|length|time|experience|employment|work|stay|residence|residency|living|visa|permit|passport|licen[cs]e|validity|valid|lease|bond|age|start|end|"
                          r"commute|travel|leave|sabbatical|stud(?:y|ies)|school|university|warranty|membership|marriage|married|service)\b", re.I)
_NEVER_A_SKILL = re.compile(r"(?:job|project|education|certificate|employer) ?\d+\b.*|(?:probation|notice|contract|internship|career|employment|visa|permit|education|study|work)(?: (?:period|gap|break|length|duration|time|validity))?", re.I)
# "Rust (learning)": what stands in the brackets says that it is no skill to claim.
_NOT_CLAIMED = re.compile(r"\b(?:learn\w*|basics?|beginner|novice|elementary|stud\w+|theor\w+|course\w*|some|little|no|not|never|only|plan\w*|want\w*|rusty|old|since|until|ago|former\w*|expired|university|college|school|hobby|exposure)\b", re.I)
_MISSING = re.compile(r"(?:n/?a|none|unknown|not (?:provided|specified|stated|available)|tbd|[-?]+|<.*>|\[.*\])", re.I)


def _skill_items(value: str) -> list[str]:
    """The names of a skill list. A note in brackets costs at most its own item, never the whole line."""
    from question_meaning import _known_skill
    out = []
    for item in re.split(r"[,;](?![^(]*\))", value):
        note = " ".join(re.findall(r"\(([^()]*)\)", item))
        name = re.sub(r"\s+", " ", re.sub(r"\([^()]*\)", " ", item)).strip()
        if note and _NOT_CLAIMED.search(note):
            continue
        inner = [x.strip() for x in re.split(r"[,;/]", note) if x.strip()]
        out += [x for x in (name, *(inner if inner and all(_known_skill(skill_key(x)) for x in inner) else ()))
                if re.fullmatch(r"[a-zA-Z0-9.+#/_ -]{1,60}", x) and not re.search(r"\b(?:years?|months?)\b", x, re.I)]
    return out


def _amount(value: str) -> dict | None:
    """"EUR 52,000 gross per year" as {amount, currency, period, basis, text}. None when a part is missing or anything else is said."""
    text = re.sub(r"(?i)\bpart[- ]time\b", "part time", value)
    lakh = re.fullmatch(r"(?:INR\s*|\u20b9\s*)?(\d{1,3}(?:\.\d{1,3})?)\s*LPA", text.strip(), re.I)
    if lakh:
        return {"amount": round(float(lakh[1]) * 100000), "currency": "INR", "period": "year", "basis": "", "text": f"INR {round(float(lakh[1]) * 100000)} per year"}
    numbers = re.findall(r"(?<![\w.,])\d[\d,.' ]*(?<! )", text)
    if len(numbers) != 1:
        return None
    digits = numbers[0].strip(" .,'")
    if re.fullmatch(r"\d{1,3}(?:[,.' ]\d{2,3})*[,.' ]\d{3}", digits):
        digits = re.sub(r"\D", "", digits)
    elif re.fullmatch(r"\d{1,3}(?:,\d{2,3})+\.\d{1,2}", digits):
        digits = digits.replace(",", "")
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", digits):
        return None
    rest = text.replace(numbers[0], " ", 1).lower()
    basis = [b for b in _BASIS if re.search(rf"\b{b}\b", rest)]
    words = re.findall(r"[^\W\d_]+|[\u20ac\u00a3\u20b9$]|[^\w\s/]", re.sub("|".join(_BASIS), " ", rest))
    money = {_CURRENCIES[w] for w in words if w in _CURRENCIES}
    period = {_PERIODS[w] for w in words if w in _PERIODS}
    if len(money) != 1 or len(period) != 1 or len(basis) > 2 or {"gross", "net"} <= set(basis) or any(w not in _CURRENCIES and w not in _PERIODS and w not in ("per", "a", "an") for w in words):
        return None
    n = float(digits)
    return {"amount": int(n) if n.is_integer() else n, "currency": money.pop(), "period": period.pop(), "basis": " ".join(basis), "text": value.strip()}


def _pay(key: str, value: str) -> list[tuple]:
    """[(where the amount is kept, amount)] of a pay line. A yearly amount in rupees is the CTC of the profile."""
    from question_meaning import _iso
    line = _PAY_LINE.fullmatch(key)
    found = _amount(value) if line else None
    if not found:
        return []
    kind, country = {"minimum": "min"}.get(line[1], line[1]), _iso(line["country"] or "")
    if line["open"]:
        return [(("pay_without_currency",), found)] if kind == "expected" else []
    if line["country"] and not country:
        return []
    if found["currency"] == "INR" and found["period"] == "year" and found["basis"] in ("", "gross") and country in ("", "IN"):
        return [((f"{kind}_ctc",), found["amount"])]
    return [(("pay_in", country, kind) if country else ("pay", kind), found)]


def _other_facts(line: str, key: str, value: str) -> list[tuple] | None:
    """Lines of the universal Master Prompt that are no single stored value; None when this is none of them."""
    from question_meaning import _iso
    if _NO_JOB.fullmatch(line) or _HAS_JOB.fullmatch(line):
        return [(("currently_employed",), bool(_HAS_JOB.fullmatch(line)))]
    if match := _SPONSOR_COUNTRY.fullmatch(line):
        country = _iso(match[1])
        return [(("sponsorship_in", country), match[2].lower() == "yes")] if country else []
    if key == "education 2 degree" and re.search(r"\b(?:not finished|in progress|expected|ongoing|current|pursuing)\b", value, re.I):
        return [(("currently_studying",), True)]
    if key == "education 2 year" and re.fullmatch(r"(?:19|20)\d\d", value):
        return [(("expected_grad_year",), value)]
    if key in STANDING:
        said = {"yes": True, "no": False}.get(value.lower())
        return [(("standing", STANDING[key]), said)] if said is not None else []
    if key == "background check":
        return [(("background_check_ok",), value.lower() == "yes")] if value.lower() in ("yes", "no") else []
    if re.fullmatch(r"job \d{1,2} employer", key):
        return [(("employers_named",), [value])]
    if re.fullmatch(r"certificate \d{1,2} name", key):
        return [(("certifications",), [value])]
    if key in ("earliest start date", "earliest joining date") and not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        after = re.fullmatch(r"(\d{1,3}) (days?|weeks?|months?) (?:after|from) (?:an? |the |your |receiving (?:an? |the )?)?(?:job )?offer", value, re.I)
        if after:
            return [(("start_after_days",), int(after[1]) * {"d": 1, "w": 7, "m": 30}[after[2][0].lower()])]
        # Something about his start that nobody here can work out: today plus the notice period would be a guess.
        return [] if value.lower() == "ask me" else [(("start_unclear",), True)]
    if _PAY_LINE.fullmatch(key):
        return _pay(key, value) or (None if "ctc" in key else [])
    return None


def _duration(amount: str, unit: str):
    n = float(amount)
    if unit.lower().startswith("m"):
        n /= 12
    return number(n, 50)


_COMPANY_DATE_NOTE = re.compile(r"\s*\(\s*(?:since|from|as of)\s+(?:[a-z]+\.?\s+)?(?:19|20)\d{2}(?:\s*[-\u2013]\s*(?:present|now|current|(?:19|20)\d{2}))?\s*\)\s*$", re.I)


def _strip_company_note(value: str) -> str:
    return _COMPANY_DATE_NOTE.sub("", value).strip()


def _field(key: str, value: str):
    if key in ("skills", "technical skills", "tech stack", "tools"):
        return "master_skills", _skill_items(value)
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
    if key in ("willing to travel", "willing to travel percent", "travel") and (most := re.fullmatch(r"(?:up to |at most |max(?:imum)? )?(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)", value, re.I)):
        return "willing_to_travel_percent", number(most[1], 100)
    if key in _TEXT and len(value) <= 250:
        if _TEXT[key] == "company":
            value = _strip_company_note(value)
        return _TEXT[key], value
    if key in _BOOL and value.lower() in ("yes", "no", "true", "false"):
        return _BOOL[key], value.lower() in ("yes", "true")
    if key in _TOTAL:
        if both := _YEARS_AND_MONTHS.fullmatch(value):
            return "years", number(int(both[1]) + int(both[2]) / 12, 50)
        match = re.fullmatch(_DURATION, value, re.I)
        return "years", _duration(*match.groups()) if match else number(value, 50)
    if key in ("notice period", "notice period days"):
        match = re.fullmatch(r"(\d{1,3})\s*(days?|weeks?|months?)", value, re.I)  # a month is 30 days here as everywhere on forms
        days = str(int(match[1]) * {"d": 1, "w": 7, "m": 30}[match[2][0].lower()]) if match else "0" if value.lower() in ("immediate", "immediately", "none") else value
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


_SOMEBODY = (r"(?:(?:my|the|an?|current|former|previous|direct|line|hiring|professional|personal|first|second|third|1st|2nd|3rd) )*(?:references?|referees?|emergency(?: contacts?)?|next of kin|spouse|wife|husband|(?:life )?partner|father|mother|parents?|guardians?|"
             r"family(?: members?)?|child(?:ren)?|sons?|daughters?|brothers?|sisters?|siblings?|nominees?|managers?|supervisors?|boss|recruiters?|colleagues?|friends?|relatives?|landlord|dependents?)")
_SOMEBODY_HEADING = re.compile(rf"\W*{_SOMEBODY}(?: ?(?:#|no\.?|number)? ?\d{{1,2}})?(?: (?:details?|contacts?|information|info|person|person's details|s details))*\s*(?:[:(\u2013\u2014-].*)?", re.I)


def about_somebody_else(heading: str) -> bool:
    """"Reference 1", "Emergency contact", "Spouse": the lines under such a heading are the data of that person, not his."""
    return bool(heading) and _SOMEBODY_HEADING.fullmatch(re.sub(r"[*_]+|['\u2019]", "", heading.strip().lstrip("#")).strip()) is not None


def whose_lines(prompt: str):
    """(is it the data of another person, raw line) of a Master Prompt. A deeper heading belongs to the one above it, and a bare
    "Emergency contact:" opens a block that ends with an empty line."""
    level, other, block = 0, False, False
    for raw in prompt.splitlines():
        text = raw.strip()
        if text.startswith("#"):
            depth = len(text) - len(text.lstrip("#"))
            if not (other and depth > level):
                level, other = depth, about_somebody_else(text)
            block = False
        elif not text:
            block = False
        elif re.fullmatch(r"[*_]*[^:|]{3,60}:?[*_]*:?", text) and about_somebody_else(text.rstrip("*_ :")) and (text.rstrip("*_ ").endswith(":") or text.startswith("**")):
            block = True
        yield other or block, raw


def _headed_lines(prompt: str):
    """(heading it stands under, line) with a list of complete durations taken apart. The lines about another person are left out,
    but for his standing answers ("Relatives at the employer: No"), which are about himself wherever they stand."""
    heading = ""
    for other, raw in whose_lines(prompt[:24000]):
        if other and re.sub(r"[-\s]+", " ", re.sub(r"^(?:[-•*] )", "", raw.strip()).replace("**", "").partition(":")[0].strip().lower()) not in STANDING:
            continue
        if raw.lstrip().startswith("#"):
            heading = raw.strip()
        line = re.sub(r"^(?:[-•*] |#{1,6} )", "", raw.strip()).replace("**", "").strip().rstrip(".")
        # Accept lists of complete durations, without splitting locations, prose or currency values.
        durations = re.sub(r"^(?:skill years|skill experience|skills):\s*", "", line, flags=re.I)
        entries = re.split(r"[,;]\s*", durations)
        if all(re.fullmatch(r"[a-z0-9.+#/_ -]{1,60}?\s*:\s*" + _DURATION, entry, re.I) for entry in entries):
            yield from ((heading, entry) for entry in entries)
        else:
            yield heading, line


def _lines(prompt: str):
    return (line for _, line in _headed_lines(prompt))


_JOB_LINE = re.compile(r"job (\d{1,2}) (employer|title|type|start|end|city|tools)")


def work_history(prompt: str) -> list[dict]:
    """The jobs of the lines "Job 1 employer: ...", "Job 1 start: 2021-10", in their order. Two different lines about one thing leave it empty."""
    jobs: dict[int, dict] = {}
    for line in _lines(prompt):
        label, colon, value = line.partition(":")
        at = _JOB_LINE.fullmatch(re.sub(r"[-\s]+", " ", label.strip().lower())) if colon else None
        if at and (value := value.strip()):
            job = jobs.setdefault(int(at[1]), {})
            job[at[2]] = value if job.get(at[2], value) == value else ""
    return [jobs[n] for n in sorted(jobs)]


def _may_be_skill(label: str, heading: str) -> bool:
    """A bare length of time is experience with a skill only where skills are listed, or when the name is one we know."""
    from question_meaning import _known_skill
    if _NEVER_A_SKILL.fullmatch(label.strip()):
        return False
    return bool(heading and _SKILL_HEADING.search(heading)) or _known_skill(skill_key(label)) or bool(_OPEN_HEADING.match(heading)) and not _NOT_A_SKILL.search(label)


def effective_stored_rules(profile: dict) -> dict:
    """Stored answer_rules with untouched profile.example.yaml null keys ignored so Master Prompt standing answers and
    guided questions are not suppressed for new users. Explicit nulls (from PATCH or unit tests) still mean 'ask me'."""
    stored = (profile or {}).get("answer_rules")
    if not isinstance(stored, dict):
        return {}
    explicit = set((profile or {}).get("answer_rules_asked") or ())
    template_keys = set(answer_rule_names()) | {"follow_company"}
    if set(stored) == template_keys and all(v is None for v in stored.values()) and not explicit:
        return {}
    return stored


def answer_rules(profile: dict) -> dict[str, bool]:
    """How the owner wants to be answered where a fact alone does not decide, from profile.yaml `answer_rules` and, for a
    rule that does not stand there at all, from the standing answers of his Master Prompt.

    Only what he really decided is in the result: a missing, empty or unreadable value means that he is asked."""
    stored = effective_stored_rules(profile)
    words = {"true": True, "yes": True, "1": True, "on": True, "false": False, "no": False, "0": False, "off": False}
    read = {name: words.get(str(stored.get(name)).strip().casefold()) for name in dict.fromkeys((*answer_rule_names(), *STANDING.values()))}
    applicant = (profile or {}).get("applicant")
    prompt = str((applicant if isinstance(applicant, dict) else {}).get("master_prompt") or "")
    for name, value in (parse_master_facts(prompt)[0].get("standing") or {}).items():
        if name not in stored:  # a null there is his newer "ask me"
            read[name] = value
    return {name: value for name, value in read.items() if value is not None}


def answer_rule_names() -> tuple[str, ...]:
    from question_meaning import ANSWER_RULES, STANDING_RULES
    return *ANSWER_RULES, "replace_old_resume", *STANDING_RULES


def parse_work_authorization(prompt: str) -> dict:
    """{country: bool} from explicit 'Authorized to work in <country>: Yes/No' lines. Conflicting lines are dropped."""
    from career_apply_decide import _authorization_countries
    from question_meaning import _iso
    found: dict = {}
    for line in _lines(prompt):
        match = _WORK_COUNTRY.fullmatch(line)
        countries = _authorization_countries(match[1], profile=True) if match else set()
        if match and not countries and _iso(match[1]):
            countries = {match[1].strip().lower()}
        if len(countries) == 1:
            country, answer = next(iter(countries)), match[2].lower() == "yes"
            found[country] = answer if found.get(country, answer) == answer else None
    return {country: answer for country, answer in found.items() if answer is not None}


def _join(field: str, have: list | None, more: list) -> list:
    """Two lists under one label are one list. Two levels for one language are none."""
    out, seen = list(have or []), {}
    for item in [*out]:
        seen[_item_key(field, item)] = item
    for item in more:
        key = _item_key(field, item)
        if key not in seen:
            out.append(item)
            seen[key] = item
        elif field == "languages" and seen[key].casefold() != item.casefold():
            out = [x for x in out if _item_key(field, x) != key]
    return out


def _item_key(field: str, item) -> str:
    return re.split(r"\s*(?:[-:\u2013]|\()\s*", str(item), maxsplit=1)[0].casefold() if field == "languages" else skill_key(str(item)) if field == "master_skills" else str(item).casefold()


def parse_master_facts(prompt: str) -> tuple[dict, dict]:
    """Read runtime-supported assertions without mutating the caller's facts."""
    fields, years, nested = {}, {}, {}
    for heading, line in _headed_lines(prompt):
        notice = _PROSE_NOTICE.fullmatch(line)
        if notice:
            line = f"Notice period: {notice[1]} days"
        label, sep, value = line.partition(":")
        key = re.sub(r"['\u2019]", " ", skill_key(label.replace("_", " ")))
        value = value.strip()
        if value.startswith("(") and value.endswith(")"):
            continue  # a hint of the universal prompt that was never filled in
        plain = re.sub(r"[-\s]+", " ", label.strip().lower())
        others = _other_facts(line, plain, value) if not _MISSING.fullmatch(value) or _NO_JOB.fullmatch(line) else None
        if others is not None:
            for path, parsed in others:
                if path[0] in _LISTS:
                    fields[path[0]] = _join(path[0], fields.get(path[0]), parsed)
                elif len(path) == 1:
                    fields[path[0]] = parsed if fields.get(path[0], parsed) == parsed else None
                else:
                    nested[path] = parsed if nested.get(path, parsed) == parsed else None
            continue
        if sep and value and not _MISSING.fullmatch(value):
            field, parsed = _field(key, value)
            if field in _LISTS:
                fields[field] = _join(field, fields.get(field), parsed)
                continue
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
        if "|" in label or label.casefold() in {"skills", "skill", "notice period", "notice", "duration", "tenure"} or not _may_be_skill(label, heading):
            continue
        skill = skill_question("Years of experience with " + label.strip())
        n = _duration(amount, unit)
        if skill and n is not None:
            years[skill] = n if years.get(skill, n) == n else None

    for (name, *path), value in nested.items():
        at = fields.setdefault(name, {})  # None: two of his lines disagree, and that stays known
        for step in path[:-1]:
            at = at.setdefault(step, {})
        at[path[-1]] = value
    return fields, years


def _beside(old: dict, new: dict) -> dict:
    """Both, and `new` where they speak of the same thing: "Expected salary in Germany" does not erase the current one."""
    return {k: _beside(old[k], new[k]) if isinstance(old.get(k), dict) and isinstance(new.get(k), dict) and "amount" not in new[k] else new[k] if k in new else old[k] for k in {**old, **new}}


def _empty(value) -> bool:
    return value in (None, "", [], {}, "None")


def apply_master_facts(facts: dict) -> None:
    """Fill what the profile leaves open from the labeled lines of the Master Prompt, for this run only. The settings of the
    profile win, so an old line can not undo a newer choice. Never turn total tenure into per-skill years.
    facts["before_master"] keeps what the profile alone said of everything changed here (answer_sources reads it)."""
    prompt = facts.get("master_prompt") or ""
    if not prompt:
        return
    before = dict(facts)
    # A generated summary is a snapshot of the profile: his own lines outside the generated sections count before it.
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
            if isinstance(value, dict):
                fields[key] = _beside(value, fields.get(key) or {})
            else:
                fields.setdefault(key, value)
        for key, value in durations.items():
            years.setdefault(key, value)
    fields.pop("standing", None)  # read by answer_rules()
    if facts.get("languages") and fields.get("languages"):
        known = {_item_key("languages", x) for x in facts["languages"]}
        facts["languages"] = [*facts["languages"], *(x for x in fields["languages"] if _item_key("languages", x) not in known)]
    # None: two of his own lines disagree. Then he is asked, also when the profile agrees with one of them.
    new = {key: value for key, value in fields.items() if value is None or _empty(facts.get(key)) or key == "master_skills"}
    facts.update(new)
    _name_parts(facts, "name" in new, fields.get("name") or "")
    countries = parse_work_authorization(prompt)
    if countries:
        from career_apply_decide import _authorization_countries, explicit_bool
        stored = facts.get("work_auth")
        home = _authorization_countries(facts.get("country"), profile=True)
        general = explicit_bool(stored)
        if isinstance(stored, dict):
            facts["work_auth"] = {**countries, **stored}
        elif stored in (None, ""):
            facts["work_auth"] = countries
        elif general is not None and set(countries) - home:
            # A plain profile Yes/No is about the home country only. Keep it, and add the countries the owner named.
            facts["work_auth"] = {**countries, **{c: general for c in home}}
    if facts.get("sponsorship_in") and facts.get("sponsorship") in (None, ""):
        from question_meaning import _countries_in
        said = {facts["sponsorship_in"].get(iso) for iso in _countries_in(facts.get("country"))} - {None}
        if len(said) == 1:
            facts["sponsorship"] = said.pop()
    known = facts["skill_years"]
    # A conflict in his lines must also suppress a duration from the profile or resume until the draft is corrected.
    facts["skill_years"] = {**years, **known, **{k: None for k, v in years.items() if v is None}}
    if years or facts.get("master_skills"):
        existing = [s.strip() for s in facts.get("skills", "").split(",") if s.strip()]
        keys = {skill_key(s) for s in existing}
        for name in facts.get("master_skills") or []:
            if skill_key(name) not in keys:
                existing.append(name)
                keys.add(skill_key(name))
        existing.extend(k for k, v in years.items() if k not in keys and v)
        facts["skills"] = ", ".join(existing)
    facts["before_master"] = {key: before.get(key) for key in facts if facts[key] != before.get(key)}


def _name_parts(facts: dict, new: bool, master_name: str = "") -> None:
    """First, middle and last name. A middle name or initial inside the full name is no part of the last name."""
    parts = str(facts.get("name") or "").split()
    if new:
        facts.update(first=parts[0] if parts else "", last=" ".join(parts[1:]))
    middle = str(facts.get("middle") or "").split()

    def plain(words) -> list:
        return [w.casefold().strip(".") for w in words]
    if middle and len(parts) > len(middle) + 1 and plain(parts[1:1 + len(middle)]) == plain(middle):
        facts.update(first=parts[0], last=" ".join(parts[1 + len(middle):]))
    elif middle and len(parts) == 3 and len(plain(parts[1:2])[0]) == 1 and middle[0][:1].casefold() == plain(parts[1:2])[0]:
        facts.update(first=parts[0], last=parts[2])
    elif master_name and len(parts) >= 3:
        mp = master_name.split()
        if len(mp) >= 2 and plain(mp[:1]) == plain(parts[:1]) and plain(mp[-1:]) == plain(parts[-1:]) and len(mp) < len(parts):
            facts.update(first=mp[0], last=" ".join(mp[1:]))
            if not facts.get("middle"):
                facts["middle"] = " ".join(parts[1:len(parts) - (len(mp) - 1)])


_PAY_TOPICS = {"current_ctc": "current", "expected_ctc": "expected", "min_ctc": "min"}


# "in thousands", "in k EUR", "('000)", "TEUR": the box counts in another size than the amount he wrote.
_THOUSANDS = re.compile(r"\bin (?:the )?(?:thousands?|tausend|milliers?|miles|k)\b|\bthousands? of\b|\b(?:k|t) ?(?:eur|usd|gbp|inr|chf|jpy|cad|aud)\b|\b(?:eur|usd|gbp|inr|chf|cad|aud) ?k\b|(?<![\d,.])['\u2019`]?000['\u2019]?s?\b|\((?:in )?k\)", re.I)
_OTHER_SIZE = re.compile(r"\b(?:lakhs?|lacs?|lpa|crores?|millions?|mio|mn)\b", re.I)


def _written(amount) -> str:
    """Every digit of an amount: 8512345 is no "8.51234e+06"."""
    return str(int(amount)) if float(amount).is_integer() else f"{amount:.2f}"


def pay_answer(question: str, facts: dict, job: dict | None, *, kind: str = "text", hint: str = "") -> str | None:
    """His pay in the currency he gave it, written with currency and period, or None: he is asked. Nothing is converted.
    An amount in rupees a year stands in the profile and is answered by question_meaning.fact_for. hint: what stands below the box."""
    import question_meaning as qm
    job = job or {}
    asked = qm.understand({"label": question, "kind": "text"}, job)
    # "pro Monat" and "par an" count like "per month": the English reading is read together with the wording of the form.
    english = asked.english if asked.english and qm._fold(asked.english) != qm._fold(question) else ""
    thousands = bool(_THOUSANDS.search(f"{question} {hint}"))
    if thousands:
        question = re.sub(r"\(\s*\)", " ", _THOUSANDS.sub(lambda m: " ".join(w for w in re.findall(r"[a-z]{3}", m[0].lower()) if w in _CURRENCIES), question))
    said, question = " ".join((question, english, hint)).lower(), english or question
    if asked.topic not in _PAY_TOPICS or asked.rest:  # "Expected gross monthly salary (NGN)": currency and basis are read below, word by word
        aside = "|".join(sorted((re.escape(w) for w in (*_CURRENCIES, *_BASIS) if w.isalpha()), key=len, reverse=True))
        plain = re.sub(rf"\(\s*(?:(?:in|as)\s*)?\)|\bin(?=\s*(?:[?.*)]|$))", " ", re.sub(rf"\b(?:{aside})\b", " ", question, flags=re.I))
        plain = re.sub(r"\((?:[\s,;/]*)([^(),;/]*?)[\s,;/]*\)", r" \1 ", plain)  # "(gross, EUR, per year)" is left as "( , , per year)"
        asked = qm.understand({"label": " ".join(plain.split()), "kind": "text"}, job)
    which = _PAY_TOPICS.get(asked.topic)
    if not which or asked.shape != "question" or asked.subject != "me" or asked.negated is not False or asked.parts or set(asked.rest) - {*_BASIS, "part", "time"} or asked.wants != "money":
        return None
    words = re.findall(r"[^\W\d_]+|[\u20ac\u00a3\u20b9$]", said)
    money = {_CURRENCIES[w] for w in words if w in _CURRENCIES}
    period = {_PERIODS[w] for w in words if w in _PERIODS}
    basis = [b for b in _BASIS if re.search(rf"\b{b}\b", said.replace("part-time", "part time"))]
    if len(money) > 1 or len(period) > 1 or not money and asked.scope.currency in ("INR", "foreign", "ctc") or "$" in words:
        return None
    place = qm._job_country(job)
    by_country, general, rule = (facts.get("pay_in") or {}).get(place, {}).get(which), (facts.get("pay") or {}).get(which), facts.get("pay_without_currency") if which == "expected" else None
    if which in (facts.get("pay_in") or {}).get(place, {}) and by_country is None or which in (facts.get("pay") or {}) and general is None and not by_country:
        return None  # two of his lines give different amounts
    if money:
        found = next((x for x in (by_country, general, rule) if x and x["currency"] in money), None)
    else:
        at_home = general if general and place and _COUNTRY_MONEY.get(place) == general["currency"] else None
        found = by_country or at_home or rule
    if not found or period and found["period"] not in period or any(b not in found["basis"] for b in basis):
        return None
    if kind == "number":  # the box itself has to say currency and period
        if not money or not period or _OTHER_SIZE.search(said) or any(b in found["basis"] and b not in basis for b in ("net", "part time")):
            return None
        return _written(found["amount"]) if not thousands else _written(found["amount"] // 1000) if found["amount"] % 1000 == 0 else None
    return found["text"] if kind in ("text", "textarea") else None
