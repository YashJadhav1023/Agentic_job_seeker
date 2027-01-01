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


_AMBIGUOUS_ZONES = frozenset(("IST", "BST", "CST", "GST"))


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
    shorts = tuple(s for s in (*zone.short, zone.short[0][0] + "T" if zone.minutes < -240 else zone.short[0]) if s not in _AMBIGUOUS_ZONES)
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
))
# A number of employers is about his past; the year in an education entry is read by the name of its section alone. Every other rule needs a question about him.
_ALSO = {_employers: "me_past", _end_year: "unknown"}
