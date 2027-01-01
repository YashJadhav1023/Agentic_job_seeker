"""Questions that one clear rule settles from what the owner wrote down: his time zone, the number of his employers, the languages
he codes in, whether he has resigned, a background check, the board he came from, the follow-up of a question answered No.

answer() reads the whole question in a closed form. One word more ("abroad", "would you like to", "of your family") and the rule
does not fit, so the owner is asked. A rule answers only what the profile proves: a list of jobs counts only when it adds up to
his total experience, an offset fits only when it is the same all year. Pure functions: no page, no database, no model."""
from __future__ import annotations

import re
from datetime import date
from typing import NamedTuple

import locale_options
import master_profile_facts
import question_meaning as qm
import question_standing
from screening_answers import skill_key, verified_skills

_ORG = r"(?:companies|employers|organi[sz]ations|firms)"


def answer(d: dict, a, F: dict, job: dict):
    """A Fact, the index of an option, or None: this is no question with a clear rule, or the profile does not prove the answer."""
    if d.get("multi") or d.get("kind") not in ("text", "textarea", "radio", "select", None) or a.subject not in ("me", "me_past", "unknown") or a.shape in ("trap", "ai_instruction", "instruction", "consent"):
        return None
    if d.get("parent"):
        return None  # a follow-up is settled by the question it hangs on: after_no()
    plain = qm._plain(a.english)
    for form, rule in _RULES:
        if (m := form.fullmatch(plain)) and (a.subject == "me" or a.subject == _ALSO.get(rule)):
            return rule(m, d, a, F, job)
    return None


def _free_text(d: dict) -> bool:
    return not d.get("options") and d.get("type") in (None, "", "text", "textarea") and not d.get("parts") and not qm._form(d)


def _yes_no(value) -> qm.Fact | None:
    return None if value is None else qm.Fact("", "yesno", value, source="clear rule")


def _text(d: dict, value: str) -> qm.Fact | None:
    return qm.Fact("", "text", value, source="clear rule") if value and _free_text(d) else None


# ------------------------------------------------------------------------------------------------ time zone
class _Zone(NamedTuple):
    name: str
    short: tuple     # how it is abbreviated, winter and summer
    minutes: int     # ahead of UTC, in winter
    summer: bool     # does the clock change?
    places: tuple    # names a list may use for it
    written: str


def _fixed(name, short, minutes, *places):
    sign, n = "+" if minutes >= 0 else "-", abs(minutes)
    offset = f"UTC{sign}{n // 60}" + (f":{n % 60:02d}" if n % 60 else "")
    return _Zone(name, (short,), minutes, False, places, f"{name} ({short}, {offset})")


_CENTRAL = _Zone("Central European Time", ("CET", "CEST"), 60, True, (), "Central European Time (CET / CEST)")
_EASTERN_EU = _Zone("Eastern European Time", ("EET", "EEST"), 120, True, (), "Eastern European Time (EET / EEST)")
_US = {k: _Zone(f"{k} Time", tuple(f"{k[0]}{x}T" for x in "SD"), -60 * n, True, (), f"{k} Time ({k[0]}T, US)") for k, n in (("Eastern", 5), ("Central", 6), ("Mountain", 7), ("Pacific", 8))}
# Countries with one time zone. A country with several (Spain and Portugal have islands) is settled by a city or a state below.
_COUNTRY_ZONES = {
    "IN": _fixed("India Standard Time", "IST", 330, "Asia/Kolkata", "Asia/Calcutta", "Kolkata", "New Delhi"), "NP": _fixed("Nepal Time", "NPT", 345, "Asia/Kathmandu", "Kathmandu"),
    "PK": _fixed("Pakistan Standard Time", "PKT", 300, "Asia/Karachi", "Karachi"), "AE": _fixed("Gulf Standard Time", "GST", 240, "Asia/Dubai", "Abu Dhabi", "Dubai"), "SG": _fixed("Singapore Time", "SGT", 480, "Asia/Singapore", "Singapore"),
    "JP": _fixed("Japan Standard Time", "JST", 540, "Asia/Tokyo", "Tokyo"), "KR": _fixed("Korea Standard Time", "KST", 540, "Asia/Seoul", "Seoul"), "PH": _fixed("Philippine Time", "PHT", 480, "Asia/Manila", "Manila"),
    "VN": _fixed("Indochina Time", "ICT", 420, "Asia/Ho_Chi_Minh", "Hanoi"), "TH": _fixed("Indochina Time", "ICT", 420, "Asia/Bangkok", "Bangkok"), "NG": _fixed("West Africa Time", "WAT", 60, "Africa/Lagos", "West Central Africa"),
    "KE": _fixed("East Africa Time", "EAT", 180, "Africa/Nairobi", "Nairobi"), "ZA": _fixed("South Africa Standard Time", "SAST", 120, "Africa/Johannesburg", "Pretoria"),
    "GB": _Zone("UK time", ("GMT", "BST"), 0, True, ("Europe/London", "London", "Greenwich Mean Time"), "UK time (GMT / BST)"),
    **{iso: _CENTRAL._replace(places=(f"Europe/{city}", city)) for iso, city in {"DE": "Berlin", "AT": "Vienna", "CH": "Zurich", "FR": "Paris", "BE": "Brussels", "NL": "Amsterdam", "IT": "Rome", "PL": "Warsaw", "CZ": "Prague", "SK": "Bratislava",
                                                                                  "HU": "Budapest", "SE": "Stockholm", "DK": "Copenhagen", "NO": "Oslo", "HR": "Zagreb", "SI": "Ljubljana", "LU": "Luxembourg"}.items()},
    **{iso: _EASTERN_EU._replace(places=(f"Europe/{city}", city)) for iso, city in {"FI": "Helsinki", "RO": "Bucharest", "BG": "Sofia", "GR": "Athens", "EE": "Tallinn", "LV": "Riga", "LT": "Vilnius"}.items()},
}
_MADRID = _CENTRAL._replace(places=("Europe/Madrid", "Madrid"))
_CITY_ZONES = {**{("ES", c): _MADRID for c in ("madrid", "barcelona", "valencia", "sevilla", "zaragoza", "bilbao", "malaga")},
               **{("US", c): _US["Eastern"] for c in ("new york", "boston", "atlanta", "miami")}, **{("US", c): _US["Central"] for c in ("chicago", "dallas", "houston", "austin")}, ("US", "denver"): _US["Mountain"],
               **{("US", c): _US["Pacific"] for c in ("san francisco", "seattle", "los angeles", "san jose", "san diego")}}
# States that lie in one zone as a whole. Texas, Florida or Arizona do not, or do not change their clocks.
_STATE_ZONES = {**{s: _US["Eastern"] for s in "new york|new jersey|massachusetts|connecticut|pennsylvania|virginia|maryland|georgia|north carolina|south carolina|ohio|vermont|maine|new hampshire|rhode island|delaware|west virginia".split("|")},
                **{s: _US["Central"] for s in "illinois|wisconsin|minnesota|iowa|missouri|oklahoma|arkansas|louisiana|mississippi".split("|")},
                **{s: _US["Mountain"] for s in "colorado|utah|wyoming|montana|new mexico".split("|")}, **{s: _US["Pacific"] for s in ("california", "washington")}}
_OFFSET = re.compile(r"(?:(?:UTC|GMT)\s*)?([+\u2212-])\s*(\d{1,2})(?:[:.]?([0-5]\d))?(?!\d)")
_RANGE = re.compile(r"(?:UTC|GMT)?\s*([+\u2212-]\s*\d{1,2}(?::?[0-5]\d)?)\s*(?:to|until|through|-|\u2013|\u2014|/)\s*(?:UTC|GMT)?\s*([+\u2212-]\s*\d{1,2}(?::?[0-5]\d)?)(?!\d)", re.I)
_REGIONS = ({"apac", "asia", "asia pacific", "apac asia pacific", "asia pacific apac"}, {"emea", "europe", "europe middle east africa", "europe middle east and africa"}, {"americas", "amer", "the americas", "north america", "noram"})
_OTHER_IST = re.compile(r"\b(?:irish|ireland|israel|dublin|jerusalem)\b", re.I)


def _zone(F: dict) -> _Zone | None:
    iso, city, state = qm._iso(qm.clean(F.get("country"))), qm._city(F.get("city")), qm._fold(F.get("state"))
    if zone := _COUNTRY_ZONES.get(iso):
        return zone
    by_city = _CITY_ZONES.get((iso, city))
    by_state = _STATE_ZONES.get(state) if iso == "US" else None
    return None if by_city and by_state and by_city != by_state else by_city or by_state


def _region(iso: str) -> set[str]:
    return _REGIONS[0 if iso in ("IN", "NP", "PK", "SG", "JP", "KR", "PH", "VN", "TH") else 2 if iso == "US" else 1]


def _offsets(text: str) -> set[int]:
    text = re.sub(r"(?<=\d)\.(5|25|75)(?!\d)", lambda m: {"5": ":30", "25": ":15", "75": ":45"}[m[1]], text)  # "GMT +5.5"
    return {(1 if m[1] == "+" else -1) * (int(m[2]) * 60 + int(m[3] or 0)) for m in _OFFSET.finditer(text)}


_AMBIGUOUS_ZONES = frozenset(("BST", "CST", "GST"))


def _time_zone(m, d, a, F, job):
    zone = _zone(F)
    if not zone:
        return None
    if not d.get("options"):
        return _text(d, zone.written)
    texts = {i: qm.clean(o.get("text")) for i, o in enumerate(d["options"]) if not qm._is_placeholder(o)}
    right = {zone.minutes, zone.minutes + 60} if zone.summer else {zone.minutes}
    fits = {i: t for i, t in texts.items() if _offsets(t) <= right and not (zone.short == ("IST",) and _OTHER_IST.search(t))}
    land = locale_options._NAMES.get(qm._iso(qm.clean(F.get("country"))), [])[:1] if zone in _COUNTRY_ZONES.values() else []
    names = {qm._fold(x) for x in (*land, "Indian Standard Time" if zone.minutes == 330 else zone.name, zone.name, zone.name.replace(" Time", " Standard Time"), *zone.places)}
    ist_ambig = zone.short == ("IST",) and any(_OTHER_IST.search(t) or re.search(r"\bBST\b", t) for t in texts.values())
    shorts = tuple(s for s in (*zone.short, zone.short[0][0] + "T" if zone.minutes < -240 else zone.short[0]) if s not in _AMBIGUOUS_ZONES and not (s == "IST" and ist_ambig))
    tests = (lambda t: any(f" {n} " in f" {qm._fold(t)} " for n in names),
             lambda t: any(re.search(rf"(?<![A-Za-z]){s}(?![A-Za-z])", t) for s in shorts) if shorts else False,
             lambda t: not zone.summer and _offsets(t) == right)
    for test in tests:
        if hits := [i for i, t in fits.items() if test(t)]:
            return hits[0] if len(hits) == 1 else None
    # "UTC+4 to UTC+6", "APAC": wide, and still one entry only is true for him, in summer as in winter.
    spans = {}
    for i, t in texts.items():
        if r := _RANGE.search(t):
            bounds = [next(iter(_offsets(x)), None) for x in r.groups()]
            if None not in bounds:
                spans[i] = sorted(bounds)
    hits = [i for i, (low, high) in spans.items() if low <= min(right) and max(right) <= high] or [i for i, t in texts.items() if qm._fold(t) in _region(qm._iso(qm.clean(F.get("country"))))]
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------------------------------------ employers
def _months(text: str) -> int | None:
    m = re.fullmatch(r"((?:19|20)\d\d)-(0[1-9]|1[0-2])", str(text or "").strip())
    return int(m[1]) * 12 + int(m[2]) - 1 if m else None


def _this_month() -> int:
    return date.today().year * 12 + date.today().month - 1


_LEARNING = re.compile(r"\b(?:intern\w*|trainee\w*|apprentice\w*|student\w*|working student|volunt\w*|placement|freelanc\w*|self employed|consultant|contract\w*)\b")


def _dated_jobs(F: dict) -> list[dict] | None:
    """Every job of his Master Prompt with the month it began and ended, or None when the list is not complete beyond doubt: it
    must name each employer the profile knows and add up to his total experience."""
    now, years, jobs = _this_month(), qm.number(F.get("years"), 60), []
    for job in master_profile_facts.work_history(str(F.get("master_prompt") or "")):
        begin, end = _months(job.get("start")), now if str(job.get("end") or "").lower() in ("present", "now", "today") else _months(job.get("end"))
        if not job.get("employer") or begin is None or end is None or not begin <= end <= now:
            return None
        jobs.append({**job, "begin": begin, "stop": end})
    if not jobs or years is None:
        return None
    worked = {n for j in jobs for n in range(j["begin"], j["stop"])}
    known = [F.get("company"), *(F.get("past_employers") or [])]
    named = all(any(qm._same_company(k, j["employer"]) for j in jobs) for k in known if qm._fold(k))
    return jobs if named and abs(len(worked) / 12 - years) <= .3 else None


def _employers(m, d, a, F, job):
    jobs, found = _dated_jobs(F), m.groupdict()
    if jobs is None or any(_LEARNING.search(qm._fold(f"{j.get('title')} {j.get('type')}")) for j in jobs):
        return None  # does an internship count as a company he worked for?
    span = found.get("before") or found.get("after")
    since = _this_month() - int(span) * 12 if span else 0
    if any(j["stop"] in (since - 1, since, since + 1) for j in jobs if since):
        return None  # he changed at the very edge of the time asked about
    counted = [j for j in jobs if j["stop"] > since]
    if found.get("degree"):
        year = qm.number(F.get("grad_year"), 2200)
        if not year or qm._level(F.get("degree_level")) not in ("bachelor", "") or any(j["begin"] < (int(year) + 1) * 12 for j in counted):
            return None  # a job from before, or from the year of, his degree
    names: list[str] = []
    for j in counted:
        same = {qm._same_company(j["employer"], n) for n in names}
        if None in same:
            return None
        if True not in same:
            names.append(j["employer"])
    return qm.Fact("", "number", len(names), source="clear rule")


# ------------------------------------------------------------------------------------------------ skills
_CODE = {skill_key(x): x for x in ("Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go", "Ruby", "PHP", "Rust", "Kotlin", "Swift", "Scala", "Perl", "R", "MATLAB", "Groovy", "Lua", "Dart", "Objective-C", "Haskell", "Elixir",
                                   "Clojure", "Fortran", "COBOL", "Julia", "Erlang", "F#", "Visual Basic", "VBA", "ABAP", "Solidity", "Assembly")} | {"golang": "Go"}
_SCRIPT = {skill_key(x) for x in ("Bash", "Shell", "Shell scripting", "PowerShell")}


def _coding_languages(m, d, a, F, job):
    mine = verified_skills(F)
    code = [x for x in mine if skill_key(x) in _CODE]
    return _text(d, ", ".join([*code, *(f"{x} (scripting)" for x in mine if skill_key(x) in _SCRIPT)])) if code else None


def _relevant_skills(m, d, a, F, job):
    """The skills of his that the posting names; all of them when the job is his own role and names none."""
    mine = verified_skills(F)
    posting = " ".join(re.sub(r"[^\w+#.]+", " ", qm.clean(job.get(k))).casefold() for k in ("title", "description", "page_text"))
    named = [x for x in mine if re.search(rf"(?<![\w+#]){re.escape(' '.join(re.sub(r'[^\w+#.]+', ' ', x).casefold().split()))}(?![\w+#])", posting)] if posting.strip() else []
    own = qm._role(job.get("title")) and qm._role(job.get("title")) == qm._role(F.get("title"))
    return _text(d, ", ".join((named or (mine if own else []))[:15]))


# ------------------------------------------------------------------------------------------------ notice, checks, form of address
def _resigned(m, d, a, F, job):
    return _yes_no(False if qm._fold(F.get("company")) and F.get("currently_employed") is not False and qm._yes(F.get("serving_notice")) is False else None)


def _background(m, d, a, F, job):
    return _yes_no(F.get("background_check_ok"))


_FORM_OF = {"male": {"mr"}, "man": {"mr"}, "female": {"ms"}, "woman": {"ms"}}


def _salutation(m, d, a, F, job):
    """"Mr" or "Ms" from a list of such words. Mrs and Miss say whether she is married, which no profile states."""
    texts = {i: qm._fold(o.get("text")) for i, o in enumerate(d.get("options") or []) if not qm._is_placeholder(o)}
    known = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "professor", "sir", "madam", "rev", "prefer not to say", "other", "none"}
    hits = [i for i, t in texts.items() if t in _FORM_OF.get(qm._fold(F.get("gender")), ())]
    return hits[0] if len(hits) == 1 and set(texts.values()) <= known else None


# ------------------------------------------------------------------------------------------------ source, education, other work
_BOARDS = {"linkedin": "LinkedIn", "naukri": "Naukri", "naukri com": "Naukri", "indeed": "Indeed", "glassdoor": "Glassdoor", "monster": "Monster", "foundit": "foundit", "instahyre": "Instahyre", "wellfound": "Wellfound", "hirist": "Hirist", "cutshort": "Cutshort"}


def _which_board(m, d, a, F, job):
    """The board this posting was found on, else the one he names for every form when the source is unknown."""
    source = qm._fold(job.get("source"))
    board = _BOARDS.get(source) or ("" if source else _BOARDS.get(qm._fold(F.get("how_did_you_hear")), ""))
    if not board or not d.get("options"):
        return _text(d, board)
    hits = [i for i, o in enumerate(d["options"]) if _BOARDS.get(qm._fold(o.get("text"))) == board]
    return hits[0] if len(hits) == 1 else None


def _end_year(m, d, a, F, job):
    """The year his studies ended, in the first entry of a section that is about education."""
    at = qm.split_label(d.get("label") or "")
    section, entry = qm._fold(d.get("section") or at["section"]), int(d.get("entry") or at["entry"] or 0)
    year = qm.number(F.get("grad_year"), 2200)
    if not year or entry > 1 or not re.fullmatch(r"(?:your )?(?:highest )?educat\w+(?: (?:history|details|background|information))?(?: 1)?", section):
        return None
    if d.get("options"):
        return qm.match(d["options"], str(int(year)))
    return qm.Fact("", "text", str(int(year)), source="clear rule") if d.get("type") != "date" else None


def _still_these_roles(m, d, a, F, job):
    """"If you answered Yes, will you continue these roles?" Who has no other paid work has nothing to continue."""
    if question_standing._decided(F, "other_paid_work") is not False:
        return None
    none = [i for i, o in enumerate(d.get("options") or []) if qm._fold(o.get("text")) in _NOT_APPLICABLE]
    return none[0] if len(none) == 1 else _yes_no(False) if not none else None


_NOT_APPLICABLE = {"n a", "na", "not applicable", "does not apply", "not applicable to me"}
_IF_YES = re.compile(r"if (?:you (?:have )?answered )?(?:yes|so)(?: (?:to (?:the )?(?:question )?above|above|to the (?:previous|above) question))? , (?!or\b|and\b|no\b)\S.*|if (?:yes|so) (?:please |kindly )?(?:provide|give|specify|state|explain|mention|list|describe|share|name|tell|enter|when|which|what|who|where)\b.*")

_EU_NATIONALITIES = frozenset((
    "austrian", "belgian", "bulgarian", "croatian", "cypriot", "czech", "danish", "dutch", "estonian",
    "finnish", "french", "german", "greek", "hungarian", "irish", "italian", "latvian", "lithuanian",
    "luxembourgish", "maltese", "polish", "portuguese", "romanian", "slovak", "slovenian", "spanish", "swedish",
))
_LANG_RANKS = {
    "none": 0, "no": 0,
    "a1": 1, "a2": 1, "basic": 1, "elementary": 1, "beginner": 1, "novice": 1,
    "b1": 2, "intermediate": 2, "conversational": 2,
    "b2": 3, "upper intermediate": 3, "limited working": 3,
    "c1": 4, "c2": 4, "fluent": 4, "advanced": 4, "proficient": 4, "professional": 4, "business fluent": 4, "full professional": 4,
    "native": 5, "mother tongue": 5, "bilingual": 5,
}
_NOT_IN_US_RX = re.compile(r"^(?:i )?(?:do not|don'?t) (?:live|reside) in (?:the )?u\.?s\.?(?:a\.?)?\.?$", re.I)


def _city_and_state(m, d, a, F, job):
    city, state = qm.clean(F.get("city")), qm.clean(F.get("state"))
    return _text(d, f"{city}, {state}") if city and state else None


def _postal_residence(m, d, a, F, job):
    return _text(d, qm.clean(F.get("postal_code")))


def _auth_named_no_sponsor(m, d, a, F, job):
    countries = qm._countries_in(m["country"])
    if not countries:
        return None
    allowed, needs = qm._permission(F, countries)
    if allowed is None or needs is None:
        return None
    return _yes_no(bool(allowed and not needs))


def _adult_confirmation(m, d, a, F, job):
    adult = qm._yes(F.get("adult"))
    if adult is None or not d.get("options"):
        return None
    texts = {i: qm._fold(o.get("text")) for i, o in enumerate(d["options"]) if not qm._is_placeholder(o)}
    if adult:
        hits = [i for i, t in texts.items() if re.search(r"\b18\b.*\b(?:older|over|above)\b|\b(?:older|over|above)\b.*\b18\b", t) and not re.search(r"\b(?:not|under|younger|17)\b", t)]
    else:
        hits = [i for i, t in texts.items() if re.search(r"\b(?:under 18|17\b.*younger|not 18|younger than 18)\b", t)]
    return hits[0] if len(hits) == 1 else None


def _not_in_us(m, d, a, F, job):
    iso = qm._iso(qm.clean(F.get("country")))
    if not iso or iso == "US" or not d.get("options"):
        return None
    hits = [i for i, o in enumerate(d["options"]) if not qm._is_placeholder(o) and _NOT_IN_US_RX.fullmatch(qm.clean(o.get("text")))]
    return hits[0] if len(hits) == 1 else None


def _eu_citizen(m, d, a, F, job):
    nat = qm._fold(F.get("nationality"))
    # Single EU nationality proves EU citizenship; non-EU alone stays None (dual citizenship possible).
    return _yes_no(True) if nat in _EU_NATIONALITIES else None


def _currently_employed(m, d, a, F, job):
    if isinstance(F.get("currently_employed"), bool):
        return _yes_no(F["currently_employed"])
    # A company name alone may be left over from an old resume. A dated job that runs to the present says he works.
    prompt = str(F.get("master_prompt") or "")
    if re.search(r"(?i)\b(?:unemployed|not (?:currently )?employed|employed(?: now)?\s*:|current (?:job|employment)\s*:|no (?:current )?job|between jobs|laid off|not (?:currently )?working|employment status|volunteer\w*|unpaid)", prompt):
        return None  # he wrote about it in words that set no clear yes or no, and an old job entry must not overrule them
    jobs = master_profile_facts.work_history(prompt)
    return _yes_no(True) if any(qm._fold(j.get("end")) in ("present", "now", "today") for j in jobs) else None


def _last_school(m, d, a, F, job):
    at = qm.split_label(d.get("label") or "")  # "Graduation > Last university attended": the words around the box
    first = qm.graduation_only(d.get("section") or at["section"], at["question"].partition("|")[2], at["hint"], d.get("hint"))
    return _text(d, qm.clean(F.get("university"))) if qm.school_fits(F, a.english, "bachelor" if first else a.scope.limit) else None


def _preferred_cities(m, d, a, F, job):
    places = [qm.clean(x) for x in F.get("preferred_locations") or [] if qm.clean(x) and not qm._mode(x)]
    return _text(d, ", ".join(places)) if places else None


def _languages_text(m, d, a, F, job):
    langs = [qm.clean(x) for x in F.get("languages") or [] if qm.clean(x)]
    return _text(d, ", ".join(langs)) if langs else None


def _language_threshold(m, d, a, F, job):
    lang, need_word = qm._fold(m["lang"]), qm._fold(m["level"])
    need = 4 if need_word in ("professional", "proficient", "fluent", "fluently", "advanced", "business", "business fluent") else 5 if need_word in ("native", "bilingual") else 2 if need_word in ("conversational", "intermediate") else None
    if need is None:
        return None
    for raw in F.get("languages") or []:
        parts = re.split(r"\s*(?:[-:\u2013]|\()\s*", str(raw), maxsplit=1)
        if qm._fold(parts[0]) == lang and len(parts) > 1:
            lvl = qm._fold(parts[1].rstrip(") "))
            # Exactly one rank, and only words that leave it as it is: "not fluent", "fluent reading only" are his to answer
            ranks = {_LANG_RANKS[tok] for tok in re.findall(r"\b(?:a1|a2|b1|b2|c1|c2|native|bilingual|fluent|advanced|proficient|professional|intermediate|conversational|basic|elementary|beginner|novice|none)\b", lvl) if tok in _LANG_RANKS}
            if len(ranks) != 1 or any(w not in _LANG_RANKS and w not in ("speaker", "level", "proficiency", "working", "full", "business", "cefr", "or") or w == "no" for w in lvl.split()):
                return None
            have = ranks.pop()
            if have >= need:
                return _yes_no(True)
            if need == 4 and have == 3:  # B2 vs professional/fluent sits on the borderline: ask
                return None
            return _yes_no(False)
    return None


def _live_or_relocate(m, d, a, F, job):
    opts = d.get("options") or []
    if not opts:
        return None
    his_city = qm._city(F.get("city"))
    job_places = question_standing._places(job) or set()
    here = bool(his_city and job_places and {his_city} <= job_places and qm._job_countries(job) <= qm._countries_in(F.get("country")))
    reloc = qm._yes(F.get("relocate"))
    texts = {i: qm._fold(o.get("text")) for i, o in enumerate(opts) if not qm._is_placeholder(o)}
    # "No, but I am willing to relocate" says where he is not; every other "no" takes the move back
    refused = {i for i, t in texts.items() if re.search(r"\b(?:no|not|never|unwilling|unable|cannot|(?:won|can|don|wouldn) t)\b", re.sub(r"^no (?=but\b)", "", t))}
    if here:
        hits = [i for i, t in texts.items() if re.search(r"\b(?:currently live|live in|reside in|located in)\b", t) and "relocat" not in t and "not" not in t]
        return hits[0] if len(hits) == 1 else None
    if reloc is True:
        hits = [i for i, t in texts.items() if re.search(r"\b(?:willing|open|ready|happy|able|prepared|planning|plan|intend|will|would|can|need)(?: to)? relocat(?:e|ing)\b", t) and i not in refused]
        movers = [i for i, t in texts.items() if "relocat" in t and i not in refused]
        # one way to move, and no terms (help, cost, a condition) that his Yes never covered
        return hits[0] if len(hits) == 1 and movers == hits and not re.search(r"\b(?:assistance|support|expense|cost|package|paid|without|only|if)\b", texts[hits[0]]) else None
    if reloc is False:
        hits = [i for i, t in texts.items() if re.search(r"\b(?:(?:not (?:willing|able|open|ready|prepared|planning)|unwilling|unable)(?: to)?|(?:will not|cannot|can not|won t|can t|don t want to|do not want to)) relocat(?:e|ing)\b", t) and "but" not in t.split()]
        return hits[0] if len(hits) == 1 else None
    return None


def _prev_employer(m, d, a, F, job):
    """The employer before the present one. Without a present job there is no such question to answer."""
    if F.get("currently_employed") is False:
        return None
    hist = master_profile_facts.work_history(str(F.get("master_prompt") or ""))
    if hist:  # newest first: confirm exactly one present job and that hist[1] has the latest end date among ended jobs
        ended = [j for j in hist[1:] if qm._fold(j.get("end")) not in ("present", "now", "today")]
        if qm._fold(hist[0].get("end")) not in ("present", "now", "today") or len(ended) != len(hist) - 1 or not ended:
            return None
        ends = [re.sub(r"\D", "", str(j.get("end") or "")) for j in ended]
        if any(len(e) not in (4, 6, 8) for e in ends):
            return None
        pad = [e.ljust(8, "0") for e in ends]
        top = max(pad)
        winners = [ended[i] for i, e in enumerate(pad) if e == top]
        before = qm.clean(winners[0].get("employer")) if len(winners) == 1 else ""
        return _text(d, before) if before and qm._same_company(before, hist[0].get("employer")) is False else None
    cur = qm._fold(F.get("company"))
    past = [qm.clean(x) for x in F.get("past_employers") or [] if qm.clean(x) and qm._same_company(x, cur) is not True]
    one = F.get("currently_employed") is True and cur and len(dict.fromkeys(qm._fold(x) for x in past)) == 1
    return _text(d, past[0]) if one else None

def _years_at_least(m, d, a, F, job):
    years = qm.number(F.get("years"), 60)
    need = float(m["years"])
    return _yes_no(years >= need) if years is not None else None


def _notice_shortened(m, d, a, F, job):
    return _yes_no(qm._yes(F.get("notice_negotiable")))


def _travel_requirement(m, d, a, F, job):
    share = qm.number(F.get("willing_to_travel_percent"), 100)
    if share is None:
        return None
    need = float(m["pct"])
    return _yes_no(share >= need)


def _office_schedule(m, d, a, F, job):
    if F.get("answer_rules", {}).get("office_days_in_my_cities") is not True:
        return None
    city = qm._city(m["city"])
    his = {qm._city(x) for x in [F.get("city"), *(F.get("preferred_locations") or [])] if qm._fold(x)}
    if city and city in his and qm._job_countries(job) <= {qm.CITY_COUNTRY.get(city) or next(iter(qm._countries_in(F.get("country"))), None)}:
        return _yes_no(True)
    return None


def _auth_three_way(m, d, a, F, job):
    opts = d.get("options") or []
    if len(opts) < 3:
        return None
    allowed, needs = qm._permission(F, qm._job_countries(job))
    if allowed is None:
        return None
    texts = {i: qm._fold(o.get("text")) for i, o in enumerate(opts) if not qm._is_placeholder(o)}
    if allowed and needs is False:
        hits = [i for i, t in texts.items() if re.search(r"\byes\b", t) and re.search(r"\bno restriction|without (?:any )?sponsor", t)]
        return hits[0] if len(hits) == 1 else None
    if allowed and needs is True:
        hits = [i for i, t in texts.items() if re.search(r"\byes\b", t) and "sponsor" in t and "without" not in t]
        return hits[0] if len(hits) == 1 else None
    if allowed is False:
        hits = [i for i, t in texts.items() if re.fullmatch(r"no\b.*", t) and "restriction" not in t]
        return hits[0] if len(hits) == 1 else None
    return None


def _start_with_company(m, d, a, F, job):
    if not question_standing.names(job):
        return None
    day, days = qm._date(F.get("earliest_start_date")), qm._notice(F)
    later = qm.number(F.get("start_after_days"), 730)
    ahead = (day - date.today()).days if day and day > date.today() else None
    if F.get("start_unclear") and not day or days is None and later is not None and ahead is None:
        return None
    waits = [x for x in (days, later) if x is not None]
    if ahead is not None and ahead >= max(waits, default=0):  # never sooner than the longest wait he stated
        return _text(d, day.isoformat())
    if waits:
        return _text(d, "Immediately" if max(waits) == 0 else f"In {int(max(waits))} days")
    return None


def _country_from_live(m, d, a, F, job):
    opts = d.get("options") or []
    if len(opts) < 3:
        return None
    country = qm.clean(F.get("country"))
    if not country:
        return None
    real = [o for o in opts if not qm._is_placeholder(o)]
    if sum(bool(qm._iso(o.get("text"))) for o in real) < max(3, int(len(real) * 0.7)):
        return None
    handled, idx = locale_options.match_locale_option(opts, country)
    return idx if handled and idx is not None else None


def _named_country(words: str) -> set[str]:
    iso = qm._iso(words.strip())
    return {iso} if iso else set()


def _sponsorship_for_employer(m, d, a, F, job):
    countries = _named_country(m["country"])
    if not countries or qm._same_company(m["company"], job.get("company")) is not True:
        return None
    return _yes_no(qm._permission(F, countries)[1])


def _work_permit(m, d, a, F, job):
    countries = _named_country(m["country"])
    return _yes_no(qm._permission(F, countries)[0]) if countries else None


def _night_shifts(m, d, a, F, job):
    """His wish about night shifts, unless he also said no to them or wants to be asked."""
    wish = F.get("night_shift_ok")
    if not isinstance(wish, bool) or "night_or_overseas_shift" in (F.get("asked_each_time") or ()):
        return None
    return _yes_no(None if wish and question_standing._decided(F, "night_or_overseas_shift") is False else wish)


def _paid_work_besides(m, d, a, F, job):
    return _yes_no(question_standing._decided(F, "other_paid_work"))


def _story(heading: str):
    """The paragraph he wrote under this heading, word for word."""
    def rule(m, d, a, F, job):
        found = re.findall(rf"(?m)^[-*\s]*\**{heading}\**\s*:\**\s*(.+?)\s*$", str(F.get("master_prompt") or ""))
        return _text(d, found[0]) if len(set(found)) == 1 and len(found[0].split()) >= 5 else None
    return rule


def after_no(d: dict, a) -> int | str | None:
    """What a follow-up takes when the question it hangs on was answered No: the entry "N/A", or the same in a box for words."""
    plain = qm._plain(a.english)
    if not _IF_YES.fullmatch(plain) or re.search(r"\bif (?:no|not)\b", plain) or a.shape in ("trap", "ai_instruction", "consent"):
        return None
    if options := d.get("options"):
        hits = [i for i, o in enumerate(options) if qm._fold(o.get("text")) in _NOT_APPLICABLE]
        return hits[0] if len(hits) == 1 else None
    return "Not applicable" if _free_text(d) and d.get("kind") in ("text", "textarea") else None


_NOW = r"(?:(?:currently|presently|now|already|formally|officially) )?"
_SPAN = r"(?:in|over|during|within) the (?:past|last) (?P<{}>\d{{1,2}}) years"
_HIS_JOB = r"(?:from |at )?(?:your )?(?:current|present) (?:employer|company|organi[sz]ation|job|role|position)"
_CHECK = r"(?:(?:detailed|standard|pre ?employment|thorough|full|complete|routine) )*background (?:check|verification|screening)(?: (?:check|process|procedure))?"
_RULES = tuple((re.compile(form), rule) for form, rule in (
    (rf"(?:(?:what|which) (?:is )?(?:your )?{_NOW}time ?zone (?:are you|do you live)(?: {_NOW.rstrip()})?(?: ?(?:based|located|living|residing))? ?in|(?:what (?:is|'s) )?(?:your )?(?:(?:current|local|home) )?time ?zone)", _time_zone),
    (rf"(?:{_SPAN.format('before')} , )?(?P<degree>(?:(?:looking|counting) )?only (?:at )?(?:the )?time since you (?:graduated|completed|finished|received) (?:from )?(?:with )?your (?:first )?(?:undergraduate|bachelor 's|bachelors) degree , )?"
     rf"how many (?:different )?{_ORG} have you (?:(?:worked|been employed) (?:for|at|with|by)|had)(?: (?:so far|in total|till (?:date|now)|until now|to date|in your (?:entire |whole )?career))?(?: {_SPAN.format('after')})?", _employers),
    (r"(?:we are looking for (?:candidates|people|someone) (?:(?:who|that) (?:has|have)|with) experience in coding(?: as well)? , )?if you have (?:any )?experience in coding ,? ?(?:what|which) languages have you worked (?:on|with|in)", _coding_languages),
    (r"(?:(?:what|which) )?(?:programming|coding) languages?(?: (?:(?:do|can) you (?:know|use|code in|work with|write)|have you (?:used|worked (?:on|with|in))|are you (?:proficient|experienced|fluent) (?:in|with)|known|you know))?", _coding_languages),
    (r"(?:(?:what|which) (?:are )?(?:your )?)?relevant skills?(?: (?:sets?|related))?(?: (?:related )?(?:to|for) (?:the|this) (?:job|role|position))?|skills? (?:relevant|related) (?:to|for) (?:the|this) (?:job|role|position)", _relevant_skills),
    (rf"have you {_NOW}(?:resigned(?: {_HIS_JOB})?|(?:submitted|handed in|put in|tendered|given) your resignation(?: (?:letter|{_HIS_JOB}))?)", _resigned),
    (rf"(?:if (?:you are )?(?:extended|offered|given|selected|hired)[^,?]{{0,30}} , )?(?:(?:are|would|will) you (?:be )?(?:willing|ready|able|comfortable|ok|okay|happy|open|prepared)(?: (?:to|with))?|(?:will|would|do) you) "
     rf"(?:(?:submit to|undergo|undergoing|complete|completing|agree to|consent to|go through|going through|take|pass through) )?(?:an? |our |the )?{_CHECK}", _background),
    (r"(?:title|salutation|prefix|name prefix|form of address|courtesy title)", _salutation),
    (r"(?:which |what )?(?:is the )?(?:application |job )?source (?:under|within|of|in|from) (?:the )?job boards?|which (?:online )?job board(?: (?:did you (?:use|find (?:us|this (?:job|role|position))(?: on)?|see (?:us|this (?:job|role|position))(?: on)?)))", _which_board),
    (r"(?:end|ending|completion) (?:date )?year|(?:end|completion) date \(? ?year ?\)?|year of completion", _end_year),
    (r"if you (?:have )?answered yes(?: to (?:either|any|both|one)(?: of (?:the|these))?(?: (?:above|previous))? questions?| above| to the (?:above|previous)(?: questions?)?)? , (?:will|would|do) you (?:(?:plan|intend|want|like|wish) to )?continue (?:with |in )?"
     r"(?:these|this|those|that|such|your) (?:other |outside |additional )?(?:roles?|positions?|jobs?|employment|directorships?|business(?:es)?|engagements?)(?: (?:if|when|once|after) .+)?", _still_these_roles),
    (r"(?:what|which) city and state (?:are you (?:located|based|living|residing)(?: in)?|do you live in)", _city_and_state),
    (r"(?:please )?(?:provide|enter|share) (?:the )?(?:zip|postal|pin) ?code of your (?:primary |current )?residence", _postal_residence),
    (r"where do you currently (?:live|reside)", _country_from_live),
    (r"(?:what|which) u\.?s\.?(?: ?\.)? state do you currently (?:reside|live) in", _not_in_us),
    (r"are you an? (?:eu|european union) citizen(?: a citizen of (?:an? )?european union member state)?", _eu_citizen),
    (r"(?:right to work )?do you currently have the legal right to work in (?P<country>[a-z ]+?) ,? ?without requiring (?:visa |immigration )?sponsorship", _auth_named_no_sponsor),
    (r"(?:all employees must be 18 years of age or older \. )?are you (?:at least )?18 years of age or older", _adult_confirmation),
    (r"are you (?:currently|presently) employed", _currently_employed),
    (r"(?:education )?(?:last|most recent) (?:university|school|college)(?: attended)?", _last_school),
    (r"(?:in )?(?:which|what) cities would you like to work", _preferred_cities),
    (r"(?:what|which) languages do you speak and how proficient are you", _languages_text),
    (r"(?:do|can) you speak (?P<lang>[a-z]+) at a (?P<level>professional|proficient|fluent|native|bilingual|conversational|intermediate) level", _language_threshold),
    (r"(?:do|can) you speak (?P<lang>[a-z]+) (?P<level>fluently)", _language_threshold),
    (r"do you currently live or are you willing to relocate to (?:the |this )?job 's location", _live_or_relocate),
    (r"previous employer \(? ?the one before your (?:current|present) (?:job|one) ?\)?", _prev_employer),
    (r"(?:do you now ,? or will you in the future ,? |will you now or in the future |do you |will you )require (?:immigration |visa )?sponsorship to work (?:for|at|with) (?P<company>.+?) in (?:the )?(?P<country>[a-z ]+)", _sponsorship_for_employer),
    (r"do you (?:have|hold) (?:a )?valid work (?:permit|authori[sz]ation) for (?:the )?(?P<country>[a-z ]+)", _work_permit),
    (r"(?:this (?:position|role|job) (?:will )?(?:requires?|involves?) (?:(?:occasional|some|regular) )?night (?:shifts?|work) \. )?are you (?:willing and able|willing|able) to work night shifts(?: as (?:required|needed))?", _night_shifts),
    (r"(?:besides|apart from|aside from|outside of|other than) your (?:main|current|day|present) (?:job|employment|role) , (?:do you (?:do|have|hold) (?:any )?|are you (?:doing|engaged in) any )(?:other )?paid (?:work|employment|jobs?)", _paid_work_besides),
    (r"(?:please )?(?:introduce yourself|describe yourself|tell (?:us|me) about yourself)(?: briefly)?(?: in (?:a few|a couple of|two or three) (?:sentences|lines|words))?", _story("About me")),
    (r"what kind of (?:role|job|position) are you looking for(?: next)? and why", _story("Why I want this kind of role")),
    (r"why are you (?:looking for a (?:new job|new role|job change)|leaving your (?:current|present) (?:job|role|company|position))", _story("Reason for change")),
    (r"do you have (?P<years>\d{1,2}) or more years of (?:work |professional )?experience", _years_at_least),
    (r"(?:can|could) your notice period be (?:shortened|reduced|negotiated)(?: if (?:needed|necessary|required))?", _notice_shortened),
    (r"this (?:role|position|job) requires (?:up to |about |around |at least )?(?P<pct>\d{1,3}) ?% travel \. (?:can|are) you (?:commit to this travel requirement|willing to travel)", _travel_requirement),
    (r"are you (?:able|willing) to travel (?:up to |about |around |at least )?(?P<pct>\d{1,3}) ?% of (?:your|the) (?:working |work )?time", _travel_requirement),
    (r"this (?:role|position|job) requires a hybrid (?:work )?schedule of [1-5] days in the office in (?P<city>[a-z ]+?) per week \. are you able to meet this requirement", _office_schedule),
    (r"are you able to reliably commute to our (?P<city>[a-z ]+?) office [1-5] ?x ?/ ?week", _office_schedule),
    (r"are you legally authori[sz]ed to work(?: full time)? in the country where this job is (?:based|located)", _auth_three_way),
    (r"when are you available to start with .+", _start_with_company),
))
# A number of employers is about his past; the year in an education entry is read by the name of its section alone. Every other rule needs a question about him.
_ALSO = {_employers: "me_past", _prev_employer: "me_past", _end_year: "unknown", _last_school: "unknown"}


# ------------------------------------------------------------------------------------------------ topic guess
# A model may only name the topic of a question that no rule read. What is answered comes from the rule of that topic, and only
# when the question holds no word that the topic does not know: "employed or studying", "a check and a drug test" stay questions.
class _Topic(NamedTuple):
    template: str      # the plainest wording; the rule of the topic must read it
    rule: object       # a clear rule of _RULES, or the name of a standing matter
    holds: tuple       # each group: one of these words must stand in the question
    words: str         # the other words that may stand in it
    never: str = ""    # words of _LITTLE that change this topic


def _topic(template, rule, *holds, words="", never=""):
    return _Topic(template, rule, tuple(frozenset(h.split()) for h in holds), words, never)


_LITTLE_WORDS = frozenset(question_standing._LITTLE.split())
_EMPLOYER = "@co here us company organisation organization"
_BESIDE = "current main primary role position job employment"
TEMPLATES: dict[str, _Topic] = {
    "time_zone": _topic("what is your time zone", _time_zone, "zone timezone", words="what which time are do you based located living current local live"),
    "job_board": _topic("which job board did you use", _which_board, "board", words="which what job did you use find us this on see"),
    "coding_languages": _topic("which programming languages do you know", _coding_languages, "programming coding", "languages language",
                               words="what which do you know use code work with write have used worked proficient experienced fluent familiar list your"),
    "relevant_skills": _topic("what are your relevant skills", _relevant_skills, "relevant related", "skills skill",
                              words="what which are your set sets to for this job role position list"),
    "resigned": _topic("have you resigned from your current job", _resigned, "resigned resignation",
                       words="have you already from your current present job role employer company submitted handed given tendered put formally officially yet"),
    "background_check": _topic("are you willing to undergo a background check", _background, "background",
                               words="check checks verification screening pre employment willing able ok okay comfortable happy open prepared undergo undergoing submit complete completing go going through take pass would will do are you to our before"),
    "currently_employed": _topic("are you currently employed", _currently_employed, "employed working job", words="are you do have working employed at moment in a job"),
    "last_school": _topic("most recent university attended", _last_school, "university college school", words="which what was your name of most recent last latest attended did you attend"),
    "preferred_cities": _topic("in which cities would you like to work", _preferred_cities, "city cities", "work working prefer preferred",
                               words="which what cities city would like want do you prefer preferred to work working location locations"),
    "spoken_languages": _topic("which languages do you speak and how proficient are you", _languages_text, "languages", "speak spoken proficient fluent proficiency",
                               words="what which do you speak spoken how proficient fluent proficiency level each list"),
    "previous_employer": _topic("previous employer the one before your current job", _prev_employer, "previous prior", "employer company",
                                words="what which is was who your the name of one before current present job"),
    "notice_negotiable": _topic("can your notice period be shortened", _notice_shortened, "notice", "shortened reduced negotiated negotiable shorten reduce negotiate",
                                words="can could will would your notice period be is are you able to if needed necessary required"),
    "city_and_state": _topic("which city and state do you live in", _city_and_state, "city", "state",
                             words="what which are do you located based living residing live reside current currently of residence"),
    "postal_code": _topic("please provide the postal code of your residence", _postal_residence, "postal zip pin",
                          words="provide enter share what your code of residence home address current primary"),
    "years_at_least": _topic("do you have {n} or more years of experience", _years_at_least, "experience", "years",
                             words="do you have at least minimum more work professional total overall"),
    "travel_percent": _topic("are you willing to travel {n} % of your working time", _travel_requirement, "travel",
                             words="willing able open ready comfortable happy to of your working work time this role position job requires require up about around travelling traveling % percent can are you commit"),
    "relatives_at_company": _topic("do you have any relatives who work at {company}", "relatives_at_company", "relative relatives family related", _EMPLOYER,
                                   words="do does have you any is are relative relatives family member members related to anyone someone who work works working employed employee employees"),
    "worked_at_company_before": _topic("have you worked for {company} before", "worked_at_company_before", "worked employed employee", "previously before ever formerly former past previous", _EMPLOYER,
                                       words="have you did do are ever previously before formerly former been worked work employed employee employment past", never="currently presently now"),
    "other_paid_work": _topic("do you have any other paid work", "other_paid_work", "paid business directorship directorships freelance employment job work", "other outside additional besides alongside side second secondary",
                              words=f"do have are you any other outside additional side second secondary paid work job jobs employment business besides alongside apart from addition your engaged hold {_BESIDE}"),
    "other_job_offers": _topic("do you have any other job offers", "other_job_offers", "offers offer", "other pending competing another active",
                               words="do have you any other another pending competing active job offers offer holding hand moment right received"),
    "fixed_term_contract": _topic("are you willing to accept a fixed term contract", "fixed_term_contract", "fixed temporary", "contract term position role",
                                  words="willing would will can open accept take work on fixed term temporary contract position role basis employment this"),
    "night_shifts": _topic("are you willing to work night shifts", "night_or_overseas_shift", "night nights", words="willing able open ready comfortable happy okay ok fine available would will can could work working do night nights shift shifts as required needed during on"),
    "interview_on_working_days": _topic("are you available for an interview on a working day", "interview_on_working_days", "interview interviews", "weekday weekdays working business work",
                                        words="willing able available would can attend join take interview interviews on working business work week weekday weekdays day days during"),
}


def _words_of(plain: str) -> list[str]:
    return [w for w in (x.strip(".,?!:;") for x in plain.split()) if w]


def topic_question(key: str, english: str, slots: dict, job: dict) -> dict | None:
    """The field that stands for this question when the guessed topic passes every check, else None. Returns
    {"label": the filled template, "match": the rule's match or None}."""
    topic = TEMPLATES.get(key)
    if topic is None:
        return None
    plain = qm._plain(english)
    company = qm.clean(job.get("company"))
    n = str(slots.get("n") or "")
    # every value the model gave stands in the question itself
    if n and n not in qm.qc._numbers(english) or "{n}" in topic.template and not n.isdigit():
        return None
    if slots.get("country") and qm._countries_in(str(slots["country"])) != qm._countries_in(english):
        return None
    if slots.get("company") and (qm._same_company(str(slots["company"]), company) is not True or qm._fold(company) not in qm._fold(english)):
        return None
    if "{company}" in topic.template and not company:
        return None
    filled = topic.template.format(n=n, company=company)
    # the filled template is read by the rule of this topic
    match = None
    if callable(topic.rule):
        said = qm._plain(filled)
        match = next((m for form, rule in _RULES if rule is topic.rule and (m := form.fullmatch(said))), None)
        if match is None:
            return None
    else:
        read = question_standing.read({"label": filled, "kind": "radio", "options": [{"text": "Yes"}, {"text": "No"}]}, job)
        if read is None or read.rule != topic.rule:
            return None
    if qm.negated(english) is None or qm.negated(english) != qm.negated(filled) or qm.qc.conflicts(english, filled, "en"):
        return None
    # no word of the question is left over
    said = plain
    for name in sorted({s for x in question_standing.names(job) for s in question_standing._short(x)}, key=len, reverse=True):
        said = re.sub(rf"(?<!\S){re.escape(name)}(?!\S)", "@co", said)
    words = _words_of(said)
    known = set(_words_of(topic.template)) | set(topic.words.split()) | (_LITTLE_WORDS - set(topic.never.split())) | {w for h in topic.holds for w in h}
    known -= set(topic.never.split())
    if n:
        known.add(n)
    if not all(w in known for w in words) or not all(h & set(words) for h in topic.holds):
        return None
    return {"label": filled, "match": match}