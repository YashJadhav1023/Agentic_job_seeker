"""Questions that the owner settles once for every employer: relatives there, other paid work, days in an office of his cities ...

read() says which of his standing answers a question asks for, fact() gives the answer. A question is read only when it starts
like a yes/no question, holds the matter in one of the known forms and has no other word than the harmless ones listed beside
it. Any further word ("without pay", "tomorrow", "a competitor") may change what is asked, so the owner is asked. A decision he
has not made (null) means: ask. Pure functions: no page, no database, no model."""
from __future__ import annotations

import re
from typing import NamedTuple

import question_meaning as qm
from question_canonical_data import CITY_FORMS

_YOU = r"(?:do|did|have|are|were|will|would|can|could) you"
_NOW = r"(?: (?:currently|presently|now|also|already|ever|at present))*"
_READY = (r"(?:(?:are|would|will) you" + _NOW + r"(?: be)? (?:willing|able|open|ready|prepared|happy|comfortable|ok|okay|fine|available|interested|agreeable|flexible|free)(?: and (?:able|willing))?|(?:can|could|will|would) you" + _NOW + r"(?: be)?|"
          r"(?:willing|able|open|ready|comfortable|available|okay|ok|interested))(?: (?:to|with|for|in|about))?")
_ORG = r"(?:compan(?:y|ies)|organi[sz]ations?|employers?|entit(?:y|ies)|business(?:es)?|firms?)"
_MORE = re.compile(r"^(?:if (?:yes|so)\b|(?:please|kindly) (?:provide|share|give|mention|specify|state|explain|describe|list|name|add)\b|(?:provide|give|mention|specify) (?:the )?details?\b)")
_INTERNAL = re.compile(r"^(?:current|existing|present) (?:@co )?(?:employees?|staff) (?:of @co )?(?:should|must|please|can|are asked to|need to) (?:apply|use|go)\b(?! not)")
_AFFILIATES = r"(?:(?:any|one) of )?(?:(?:its|our|their|the|any) )?(?:subsidiar(?:y|ies)|affiliates?|affiliated companies|group companies|sister companies|business units?)(?: (?:,(?: (?:or|and))?|or|and) (?:subsidiar(?:y|ies)|affiliates?|business units?))*(?: of @co)?"
_KIN = (r"(?:(?:(?:first degree|blood|close|immediate|near|direct|domestic) (?:(?:/|or|and|,) )?)*(?:relatives?|family members?|partners?|members? of (?:your |my )?(?:immediate |close )?family|(?:anyone|anybody|someone) (?:in|from|of) your (?:immediate |close )?family|family)|"
        r"(?:spouse|domestic partners?|partner|parents?|siblings?|child(?:ren)?|brothers?|sisters?)(?:(?: ,| or| and| /)+ (?:(?:any |other |close |blood |near |domestic )*relatives?|spouse|domestic partners?|partner|parents?|siblings?|child(?:ren)?|brothers?|sisters?|relatives?))*)")
_JOINED = rf"(?:who |that )?(?:is |are )?(?:currently |presently |already )?(?:work(?:s|ing)?|employed|(?:an? )?(?:current )?(?:employees?|staff)(?= (?:of|at) ))(?: (?:here|(?:at|for|with|by|in|of) (?:this )?@co))(?: (?:or|and|/) {_AFFILIATES})?"
_DAYS = r"(?:[1-7] days?|once|twice)"
_TERM = r"(?:\d+ )?(?:months?|years?)"
_ZONE = r"(?:us|usa|uk|est|edt|cst|pst|pdt|gmt|bst|cet|eu|emea|australian?|aest|american|european|overseas)"
_ZONE_OF = {"us": "US", "usa": "US", "est": "US", "edt": "US", "cst": "US", "pst": "US", "pdt": "US", "american": "US", "uk": "GB", "gmt": "GB", "bst": "GB", "aest": "AU", "australia": "AU", "australian": "AU"}


class _Matter(NamedTuple):
    starts: str      # how the question begins
    core: tuple      # what it must hold; one that is found is taken out
    harmless: str    # words that may stand beside it


_LITTLE = "a an the any your you my of in at to for with and or , / currently presently now please is are be"
_MATTERS: dict[str, _Matter] = {
    "relatives_at_company": _Matter(
        rf"(?:do|does|are|is|have) |any |{_KIN} ", (rf"(?:{_KIN})(?: (?:or|and|/) (?:{_KIN}))? (?:of yours )?{_JOINED}", rf"(?:{_KIN}) (?:currently )?in @co", rf"you (?:in any way )?related (?:by (?:blood|marriage)(?: or (?:blood|marriage))? )?to (?:anyone|anybody|someone|any (?:current )?employees?|(?:a |any )?current employees?|an employee|any staff)(?: (?:who |that )?(?:is |are )?(?:currently )?(?:work(?:s|ing)?|employed))?(?: (?:here|(?:at|for|with|by|in|of) @co))"),
        "a an any your you of do does have is are or and , / currently other"),
    "other_paid_work": _Matter(
        rf"(?:do|have|are) you{_NOW} |any |besides |in addition to |apart from ", (
            r"(?:serve|serving|act|acting|sit|sitting) (?:as|on) (?:(?:a|an|the|any) )?(?:board(?: member| of directors)?|(?:company )?director|board member (?:or|/) (?:company )?director|member of (?:the |any |a )?board)(?: (?:or|/) (?:company )?director)?",
            r"(?:(?:an?|the) )?(?:board member|trustee|(?:company |managing )?director)(?: (?:or|/) (?:board member|trustee|(?:company )?director))? (?:of|at|in|on|for) (?:any other|another|any|other) (?:company|companies|organi[sz]ations?|business(?:es)?|firms?)",
            r"(?:employed|working|engaged) (?:(?:anywhere|somewhere|elsewhere|by anyone|for anyone)(?: else)? )?(?:besides|alongside|outside(?: of)?|apart from|in addition to|other than) (?:your )?(?:(?:primary|main|current|regular) )+(?:role|job|employment|position|employer)",
            r"(?:(?:paid|external|outside|other|current|any) )*(?:directorships?|board (?:positions?|seats?|memberships?|roles?))(?: (?:or|and) (?:directorships?|board (?:positions?|seats?|memberships?)))?",
            r"(?:employed|engaged|involved|working)(?: in (?:any |a )?(?:(?:paid|other|business) )*(?:work|activity|activities|employment|business|job))? outside (?:of )?(?:your )?(?:(?:primary|main|current|regular) )+(?:role|job|employment|position)",
            r"(?:(?:other|outside|external|secondary|second|additional|side) (?:or additional )?)(?:(?:paid|gainful|part time) )*(?:work|jobs?|employment|business(?:es)?(?: interests?)?|activit(?:y|ies))(?: (?:,|or|and) (?:(?:business|outside|other|paid|side|advisory|consulting) )*(?:interests?|employment|activit(?:y|ies)|business(?:es)?|work|jobs?|directorships?|board (?:positions?|seats?|memberships?|roles?)))*(?: (?:besides|alongside|outside(?: of)?|apart from|in addition to) (?:your )?(?:(?:primary|main|current|regular) )+(?:role|job|employment|position))?",
            r"(?:besides|alongside|outside(?: of)?|apart from|in addition to) (?:your )?(?:(?:primary|main|current|regular) )+(?:role|job|employment|position) , (?:do|have|are) you (?:do(?:ing)?|have|hold|engage in) (?:any )?(?:(?:other|outside|additional|secondary|second|side|paid) )+(?:work|jobs?|employment|business(?:es)?|activit(?:y|ies))",
            r"(?:own|operate|run|provide services to|work for)(?:(?: ,| or| and| /)+ (?:own|operate|run|manage|provide services to|work for))+ any (?:other|outside) (?:business(?:es)?|company|companies|organi[sz]ations?)(?: (?:or|and|/) (?:business(?:es)?|company|companies|organi[sz]ations?))?",
            r"(?:freelance|consulting|part time|paid) (?:work|jobs?|activit(?:y|ies)) (?:besides|alongside|outside(?: of)?|apart from|in addition to) (?:your )?(?:(?:primary|main|current|regular) )+(?:role|job|employment|position)"),
        _LITTLE + " do have hold run did company companies organization organisation organizations organisations other else engaged involved engaging continue would that you second job at the moment right"),
    "other_job_offers": _Matter(
        rf"(?:do you|are you|have you){_NOW} |any ", (r"(?:(?:other|pending|active|existing|competing|current|any|job|employment) )*offers?(?: letters?)?(?: in (?:your )?hand)?",),
        "a an any other another have hold holding from or and company companies employer employers organization organisation at the moment right now currently presently you do are in hand holding received receive got been given made extended already"),
    "fixed_term_contract": _Matter(
        rf"{_READY} |would you accept ", (
            rf"(?:{_TERM} )?(?:full time )?(?:fixed term|temporary|contractual)(?: full time)?(?: (?:contract|employment|position|role|job|basis|assignment|engagement))*(?: (?:of|for|lasting) {_TERM})?",
            rf"{_TERM} (?:full time )?contract(?: (?:position|role|job|basis|assignment))?", rf"contract(?: (?:position|role|job))? (?:of|for) {_TERM}",
            r"(?:job|position|role|contract|employment) (?:(?:that|which) )?(?:ends?|ending|expires?|expiring|(?:is )?limited to) (?:after |at |on )?(?:an? |the end of an? )?(?:agreed|fixed|set|certain|limited|specified|defined) (?:upon )?(?:time|period|date|term|duration)",
            r"(?:job|position|role|contract|employment) (?:(?:that|which) )?(?:has|have|with|comes with) (?:an? )?(?:(?:fixed|set|agreed|defined|specified|planned) )?(?:end|ending|expiry|expiration|termination) date"),
        _LITTLE + " do would will can could willing able open ready prepared happy comfortable ok okay fine available interested accept accepting take taking work working on consider considering exploring explore this opportunity role position job based located @city as it full time"),
    "night_or_overseas_shift": _Matter(
        rf"{_READY} ", (r"(?:(?:fixed|permanent|regular|occasional) )?night (?:based )?shifts?(?: (?:timings?|hours|work))?", rf"{_ZONE}(?: {_ZONE})?(?: (?:time|business|working|zone|shift))*(?: (?:hours|shifts?|timings?|zones?|time zone))"),
        _LITTLE + " would will can could willing able open ready prepared happy comfortable ok okay fine available work working do doing during on as per required this role position job overlap overlapping occasional am pm ist"),
    "restrictive_agreement": _Matter(
        rf"(?:are you|do you|is there|have you){_NOW} ", (
            r"non ?(?:compete|competition|solicit(?:ation)?)(?: (?:agreements?|clauses?|covenants?|obligations?))?",
            r"restrictive (?:covenants?|agreements?)",
            r"(?:employment )?agreements? and / or post employment restrictions?",
            r"post employment restrictions?",
            r"(?:agreements?|contracts?|obligations?|covenants?|clauses?) (?:that|which) (?:would |could |might |may |will )?(?:restricts?|prevents?|limits?|prohibits?|impacts?) (?:you from|your ability to) (?:work(?:ing)?|join(?:ing)?|accept(?:ing)?)"),
        _LITTLE + " do bound by subject under party have legally there contractually pending existing similar non ? compete competition solicit solicitation confidentiality disclosure nda agreement agreements clause clauses covenant covenants obligation obligations contract contracts"
                  " previous former current past another other employer employers entity entities company third party that would could impact restrict prevent limit ability work working join joining from @co this role position job us have signed entered into agreed still valid active effective applicable force applies apply"),
    "interview_on_working_days": _Matter(
        rf"{_READY} ", (r"interviews?(?: (?:process|rounds?|discussion|call))?",),
        _LITTLE + " would will can could willing able open ready prepared happy comfortable ok okay fine available free attend join take give virtual online video telephonic telephone phone remote during on take part part round rounds @workdays from"),
    "office_days_in_my_cities": _Matter(
        rf"{_READY} ", (
            r"(?:hybrid|onsite)", r"(?:work(?:ing)?|com(?:e|ing)|attend(?:ing)?|visit(?:ing)?|report(?:ing)?|commut(?:e|ing)|be|travel(?:ing)?) (?:(?:physically|regularly|daily) )?(?:(?:from|to|into|in|at) )?(?:(?:our|the|an?) )?(?:@city )?(?:offices?|location|site)",
            r"(?:work(?:ing)?|be) [1-5] days (?:a|1|per|in a|every|each) week (?:from|in|at) (?:our |the )?(?:@city )?office", r"commut(?:e|ing) (?:to|into) (?:@city|this job 's location|(?:the|this) (?:job|office|work) ?(?:location|site)?)", rf"{_DAYS} (?:(?:(?:a|1|per|in a|every|each) )?week )?(?:in |from |at )(?:the |our )?(?:@city )?office"),
        _LITTLE + " would will can could willing able open ready prepared happy comfortable ok okay fine available work working come coming visit commute commuting on from into our office offices @city onsite hybrid basis mode model set up setup schedule arrangement"
                  " environment team everyone colleagues role position job location site minimum least days day per week weekly every each once twice 1 2 3 4 5 wfh home remaining rest required requires require full time this that based requires require we expect physically regularly daily note visit visiting"
                  " during probation period shall will hours as then"),
}
_LEAD = re.compile(r"^(?:this|the|it|we|please note|our)\b")
_NOTE = re.compile(r"(?<=[?.])\s*\(\s*(please note\b[^()]*)\)?\s*[*\u2731]*\s*$", re.I)
_THIS = re.compile(rf"^(?:is (?:this|that|it) (?:ok|okay|fine|acceptable|alright|suitable|workable)(?: (?:for|with|to) you)?|(?:are|would|will) you (?:be )?(?:ok|okay|fine|comfortable|happy|open|willing)(?: (?:with|to))? (?:this|that|it|do so)|(?:does|would|will) (?:this|that|it) (?:work|suit)(?: for)? you|can you (?:do|manage|commit to) (?:this|that|it)|are you interested(?: in (?:this|it))?)$")
_WORKDAYS = re.compile(r"\b(?:(?:business|working|work|week) days?|weekdays?|monday (?:to|through|till|until) friday)\b")
_WORKED = re.compile(
    r"(?:(?:have|had) you|did you|were you|are you|do you have|have)(?: (?:ever|previously|formerly|currently|been|before|either|an?|the|any|now|already|or|current|former|previous|prior|past|ex|interned))*"
    r" (?:work|worked|working|employed|employee|employment|employment history|work experience|intern|contractor)(?: or (?:an? )?(?:work(?:ed)?|employed|contracted|interned|employee|contractor|intern|consultant))?(?: (?:ever|previously|before))? (?:for|at|by|with|of|in) (.+)|"
    r"are you (?:an? )?(?:current or )?(?:ex|former|previous|past)(?: or current)? (@co) employee")
_SPAN = re.compile(r"(?: ,)?(?: (?:before|previously|in the past|earlier|at any time|already))+$")
_KIND = r"(?:contractors?|interns?|consultants?|temps?|temporary (?:worker|employee|staff)|freelancers?|trainees?|apprentices?|(?:(?:full|part) time |permanent |regular )?employees?|contract (?:worker|staff)|vendor)"
_WHATEVER_KIND = re.compile(r"\b(?:including|even|any capacity|(?:full |part )?(?:time )?employees?)\b")
_ANY_KIND = re.compile(rf"(?: ,)? (?:(?:including|even) (?:as )?|in any capacity|either (?:as )?)(?:(?:an?|or|and|,|/|as|{_KIND}) ?)*$|(?: ,)? (?:as|in) an? {_KIND}(?: capacity)?(?: ?(?:,|or|and|/) ?(?:as )?(?:an? )?{_KIND})+$")
_ONE_KIND = re.compile(rf"(?: ,)? (?:as|in) an? {_KIND}(?: capacity| role)?$")
_MEETS = re.compile(r"(?:do|can|will) you (?:currently )?(?:meet|satisfy|fulfil|fulfill) (?:all )?(?:the |our )?(?:(?P<first>(?:office )?location) (?:and|/) )?work (?:authori[sz]ation|eligibility|permit)(?P<then> (?:and|/) (?:office )?location)? requirements?(?: (?:for|of) (?:this|the) (?:role|position|job))?(?: as (?:posted|advertised|described|listed))?")


def names(job: dict) -> list[str]:
    """Every name the posting gives its employer: "Quarry Data (formerly Slate Storage)" has two."""
    whole = qm.clean((job or {}).get("company"))
    parts = [p for p in re.split(r"[()|/]|\b(?:formerly|previously|now|f/k/a|a\.?k\.?a|part of|member of|(?:an?|the) (?=[A-Z]))\b", whole) if re.sub(r"\W", "", p or "")]
    return list(dict.fromkeys(x for p in [whole, *parts] if (x := re.sub(r"^(?:known as|an?|the)\b| (?:company|subsidiary)$", "", " ".join(re.sub(r"[()]", " ", p).split(" ")).strip(" ,.-"), flags=re.I).strip()) and qm._fold(x)))


def _short(name: str) -> set[str]:
    """The ways a form shortens an employer's name. A common first word ("Global", "First") is no name."""
    folded, core = qm._fold(name), qm._company(name)
    first = core.split()[:1]
    own = [w for w in first if len(w) > 3 and w not in qm.qc.data.WORDS and not qm._home_of(w) and not qm._iso(w)]
    return {x for x in (folded, core, *own) if len(x) > 1}


def _with_marks(plain: str, job: dict) -> tuple[str, list[str]]:
    """The question with "@co" for this employer and "@city" for the one city it names, and the cities."""
    for name in sorted({s for n in names(job) for s in _short(n)}, key=len, reverse=True):
        plain = re.sub(rf"(?<!\S){re.escape(name)}(?: (?:private limited|pvt ltd|ltd|limited|inc|llc|gmbh|plc|india))*(?!\S)", "@co", plain)
    plain = re.sub(r"\b(?:the|our|this|your) (?:company|organi[sz]ation|firm|group)\b(?! 's)|@co (?:group|team)\b", "@co", plain)
    plain = re.sub(r"\b(for|with|at|by|to) us(?=$| (?!hours|shifts?|time|based|est|pst|business))", r"\1 @co", plain)
    cities, words, out, i = [], plain.split(), [], 0
    here = _places(job) or set()  # a town that no list knows is a city all the same when the posting says that it is there
    while i < len(words):
        for size in (3, 2, 1):
            name = " ".join(words[i:i + size])
            if len(words) >= i + size and not re.search(r"[^\w ]", name) and (qm._city(name) in qm.CITY_COUNTRY or name in CITY_FORMS or name in here) and not name.isdigit():
                cities.append(qm._city(name))
                out.append("@city")
                i += size
                break
        else:
            out.append(words[i])
            i += 1
    return re.sub(r"@city , (?:india|maharashtra|karnataka|telangana|germany)\b", "@city", " ".join(out)), cities


# A question that touches a matter may ask for it in words read() does not know. No reply to another employer and no model answers
# it as long as he wants to decide the matter himself, so this list is wide on purpose: a word too many only asks him.
_FAMILY = (r"(?:relatives?|relations?|kin|family|spouse|husband|wife|partner|parents?|father|mother|siblings?|child(?:ren)?|sons?|daughters?|brothers?|sisters?|uncles?|aunts?|cousins?|nephews?|nieces?|"
           r"grand(?:father|mother|parents?)|in laws?)")
_CLOCK = r"\b\d{1,2}(?: ?[:.] ?\d\d)? ?(?:am|pm|a m|p m|h|hrs|hours|uhr)\b"
_TOUCHES = {rule: re.compile(rx) for rule, rx in {
    "relatives_at_company": rf"\b(?:{_FAMILY}|related)\b.*(?:@co|\b(?:here|staff|compan(?:y|ies)|employ\w*|work\w*|payroll|team)\b)",
    "worked_at_company_before": r"\breturning\b|\bre ?hire\w*|\balumn\w*|\bon (?:our|@co|the) payroll\b|\b(?:ever|previously|formerly|before|prior|past) (?:been )?(?:work\w*|employ\w*|intern\w*)\b.*(?:@co|\bhere\b)|\b(?:work(?:ed|ing)?|employ(?:ed)?|intern(?:ed)?)\b (?:at|for|by|with) (?:@co|\bhere\b).*\b(?:before|previously|formerly|past|prior)\b|\b(?:former|ex|previous|past)\b.*(?:@co|\bours\b|\bemployees?\b)",
    "other_paid_work": r"\b(?:side|second|secondary|another|other|additional|outside|external|extra) (?:[\w-]+ )?(?:jobs?|work|business(?:es)?|employment|activit\w*|income|gigs?|hustles?|projects?|occupations?|engagements?|positions?)(?! offers?\b)\b|"
                       r"\b(?:business|company|firm) of (?:your|my) own\b|\bown (?:a |an |any )?(?:business|company|firm|start ?up)\b|\bfreelanc\w*|\bmoonlight\w*|\bself employed\b|\bdirectorships?\b|\bboard\b|\b(?:besides|alongside|in addition to) (?:your|this|the)\b",
    "fixed_term_contract": rf"\b(?:fixed|limited)[ -]?(?:term|duration|period|time)\b|\btemporary\b|\btemp\b|\binterim\b|\bmaternity (?:cover|leave)\b|\b(?:contract|role|position|job|employment)\b.*\b(?:ends?|ending|expires?|limited|until|{_TERM}|(?:one|two|three|four|five|six|nine|twelve|eighteen) (?:month|year)s?)\b|"
                           r"\b(?:\d+|one|two|three|four|five|six|nine|twelve|eighteen) ?(?:month|year)s? (?:long )?(?:contract|role|position|job|employment|assignment)\b",
    "night_or_overseas_shift": rf"\bnights?\b|\bovernight\b|\bgraveyard\b|\bevenings?\b|\blate (?:hours|shifts?)\b|\b{_ZONE} (?:[\w-]+ )?(?:hours|shifts?|timings?|time|zones?)\b|\btime ?zones?\b|\boverlap\w*|{_CLOCK}.*{_CLOCK}",
    "other_job_offers": r"\boffers?\b",
    "restrictive_agreement": r"\bnon ?(?:compete|competition|solicit\w*|disclosure)\b|\bcovenants?\b|\b(?:agreement|contract|clause|obligation)s?\b.*\b(?:restrict|prevent|limit|prohibit|bound|stop|keep)\w*|\b(?:restrict|prevent|bound|prohibit)\w*\b.*\b(?:join|work|agreement|contract|clause|obligation)",
    "interview_on_working_days": r"\binterviews?\b.*(?:@workdays|\bweek ?days?\b|\b(?:working|business|work) (?:days?|hours|time)\b|\bdaytime\b|\bmonday\b)",
}.items()}
_HIS_PAST = re.compile(r"^(?:(?:how many|how long|what|which|describe|tell)\b|(?:have|had|did) you\b(?! (?:any|an?|other)\b)|do you have (?:[\w-]+ )*experience\b)")


def touched(d: dict, job: dict | None = None) -> set[str]:
    """The standing matters this field may be about, in whatever words."""
    english = qm.understand({"label": str(d.get("label") or "").split("|")[0]}, job or {}).english
    plain = _with_marks(qm._plain(english), job or {})[0]
    past = _HIS_PAST.match(plain)
    return {rule for rule, rx in _TOUCHES.items() if rx.search(plain) and not (past and rule in ("other_paid_work", "fixed_term_contract", "night_or_overseas_shift", "interview_on_working_days"))}


def left_open(d: dict, F: dict, job: dict | None = None) -> bool:
    """Is this field about a matter that he has not decided? A setting without a value means: ask me each time."""
    rules = F.get("answer_rules")
    return isinstance(rules, dict) and any(_decided(F, rule) is None for rule in touched(d, job))


class Ruled(NamedTuple):
    rule: str
    asked: qm.Asked
    cities: tuple = ()       # where the office is, when the question names it
    employers: tuple = ()    # who is meant by "have you worked for"
    more: bool = False       # it also wants details of a Yes
    note: str = ""


def read(d: dict, job: dict | None = None) -> Ruled | None:
    """Which standing answer settles this field, or None."""
    job, options = job or {}, [o for o in d.get("options") or [] if not o.get("placeholder")]
    if d.get("kind") not in ("text", "textarea", "radio", "select", None) or d.get("type") in ("number", "date", "month", "tel", "email", "url") or d.get("multi") or d.get("parent"):
        return None
    english = qm.understand({"label": str(d.get("label") or "").split("|")[0]}, job).english
    if (note := _NOTE.search(english)):  # "... 3 days a week? (Please note that it is hybrid after probation)": the note goes before the question
        said = re.sub(r"(?i)\b(?:post|after|following) (?:the |your )?(?:probation|confirmation)(?: period)?\b", "then", note[1].strip(" ."))
        english = f"{said}. {english[:note.start()].strip()}"
    marked, cities = _with_marks(qm._plain(english), job)
    marked = re.sub(r"\bwhether on a full time or part time basis\b", " ", marked)
    parts = [p.strip(" ,") for p in re.split(r"(?: |^)\.(?: |$)| , (?=(?:are|can|could|would|will|do) you )", marked) if p.strip(" ,")]
    more = [p for p in parts if _MORE.match(p)]
    parts = [p for p in parts if p not in more and not _INTERNAL.match(p) and not re.match(r"if no\b", p)]
    if not parts or not options and not re.match(rf"(?:{qm._AUX}) ", parts[-1]) and "?" not in english:
        return None

    def found(rule, **kw):
        return Ruled(rule, qm.Asked(topic=rule, wants="yesno", english=english), more=bool(more) and not options, **kw)
    if len(parts) == 1 and (at := _MEETS.fullmatch(parts[0])):
        return found("work_requirements", note="location" if at["first"] or at["then"] else "")
    if len(parts) == 1 and (worked := _worked(parts[0], english, job)):
        return found("worked_at_company_before", employers=worked[0], note=worked[1])
    for rule, matter in _MATTERS.items():
        if (at := _holds(matter, parts, rule)) is None:
            continue
        if rule not in ("office_days_in_my_cities", "fixed_term_contract") and cities or len(set(cities)) > 1:
            return None
        return found(rule, cities=tuple(cities), note=at)
    return None


def _holds(matter: _Matter, parts: list, rule: str) -> str | None:
    """The words that name the matter, when the question is about it and about nothing else."""
    *leads, asked = parts
    if leads and not all(_LEAD.match(p) for p in leads):
        return None
    whole = f"{' '.join(leads)} {asked}".strip()
    if _THIS.fullmatch(asked) and leads:
        rest = whole[:-len(asked)]
    elif re.match(matter.starts, asked):
        rest = whole
    else:
        return None
    if rule == "office_days_in_my_cities":  # who builds machines or runs a shop is asked for the plant or the branch, not for the office
        rest = re.sub(r"\b(?:plants?|factory|workshop|warehouse|branch|facility|premises|headquarters|hq)\b", "office", rest)
    if rule == "interview_on_working_days":
        if not _WORKDAYS.search(rest):
            return None
        rest = _WORKDAYS.sub("@workdays", rest)
    if rule == "other_paid_work" and re.search(r"\bactivit", rest) and not re.search(r"\b(?:paid|gainful|business|jobs?|work|employ\w*|freelance|consulting)\b", re.sub(r"\b(?:primary|main|current|regular) (?:role|job|employment|position|work)\b", "", rest)):
        return None  # an honorary office is an activity too
    allowed = set(matter.harmless.split()) | ({"role", "position", "job", "this", "it"} if leads else set())
    numbers = rule == "night_or_overseas_shift"  # "(7 PM - 4 AM IST)" are the hours of the shift
    for core in filter(None, (re.search(rf"(?<!\S)(?:{rx})(?!\S)", rest) for rx in matter.core)):
        if all(w in allowed or numbers and re.fullmatch(r"\d+", w) for w in f"{rest[:core.start()]} {rest[core.end():]}".split()):
            return whole
    return None


# "a Bluepeak company", "any Bluepeak group company", "a Bluepeak affiliated company": the employer and whoever belongs to it.
_OF_THE_GROUP = re.compile(r"(?:(?<=^)|(?<= ))(?:an?|any|another|one|the) @co (?:(?:affiliated|associated|group|related|owned) )?(?:compan(?:y|ies)|affiliates?|subsidiar(?:y|ies)|entity|entities|business(?:es)?)(?= |$)")


_LONGER_NAME = re.compile(r"^(?:an?|any|the) @co ((?!affiliated|associated|group|related|owned)[a-z]+(?: (?!affiliated|associated|group|related|owned)[a-z]+)?) (?:affiliated|group) (?:compan(?:y|ies)|entity|business(?:es)?)(?= |$)")


def _worked(plain: str, english: str, job: dict) -> tuple[tuple, str] | None:
    """(the employers named, how) of "Have you ever worked for ...?": every one is this company or a proper name beside it."""
    plain = re.sub(r"\b(?:(?:worked|interned) or )+(?=worked\b|interned\b)", "", plain)
    m = _WORKED.fullmatch(plain)
    if not m:
        return None
    text, kind, how = (m[1] or m[2]).strip(), "", plain[:m.start(1 if m[1] else 2)]
    if re.match(r"(?:are you|do you)\b(?! have\b)(?!.*\b(?:ever|former|formerly|previous|previously|past|prior|ex)\b)|do you (?:currently|presently|now) have\b", how):
        return None  # where he works now is another question than where he ever worked
    if re.search(r"\b(?:contractor|intern|consultant|contracted|interned)\b", how) and not re.search(r"\b(?:employees?|employed|work(?:ed|ing)?)\b", how):
        kind = "one kind"
    named, group = [], False
    if (wider := _OF_THE_GROUP.sub("@co", text)) != text:
        text, group = wider, True
    elif long := _LONGER_NAME.match(text):  # the posting says "Larch", the form "a Larch Associates affiliated company"
        if not re.search(rf"\b{' '.join(w.capitalize() for w in long[1].split())}\b", english):
            return None
        named, group, text = [f"{qm._company(job_name)} {long[1]}" for job_name in names(job)[:1]], True, f"@co{text[long.end():]}"
    for _ in range(3):
        text = _SPAN.sub("", f" {text}").strip()
        if any_kind := _ANY_KIND.search(f" {text}"):
            if not _WHATEVER_KIND.search(any_kind[0]):
                kind = "one kind"  # "as a contractor or consultant": an employee was neither
            text = f" {text}"[:any_kind.start()].strip()
        elif one := _ONE_KIND.search(f" {text}"):
            text, kind = f" {text}"[:one.start()].strip(), "one kind"
    if (wider := re.sub(rf"(?: ,)? (?:or|and|and / or|/) {_AFFILIATES}$", "", f" {text}").strip()) != text:
        text, group = wider, True
    kind = f"{kind} affiliates".strip() if group else kind
    said = [p.strip(" ,") for p in re.split(r" (?:or|and|,|/|formerly|previously|formerly known as|previously known as|now|part of) |^(?:formerly) ", re.sub(r"\bknown as\b", "", text)) if p.strip(" ,")]
    if "@co" not in said:
        return None
    for name in said:
        if name == "@co":
            continue
        original = re.search(re.escape(name).replace(r"\ ", r"[\s.,&-]+"), english, re.I)
        if not original or len(name.split()) > 4 or not all(w[:1].isupper() for w in re.findall(r"[^\W\d_]+", original[0])):
            return None
        named.append(name)
    return tuple(named), kind


_NUMBERS = {w: str(n) for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
# Words by which two questions about one matter may differ and still ask the same. Any other word (a number, "at least", "contractor") makes them two.
_NO_MATTER = frozenset(("a an the any all your you my of in at to for from by with and , . ? : is are be been do does did have has can could will would willing able open ready prepared happy comfortable ok okay fine available please kindly @co us our we here this"
                        " company organization organisation employer currently presently now moment right present who that anyone anybody someone relative family member work working job other another additional second pending existing active offer hand hold holding").split())


# A relative who works there, a member of the family employed there, somebody there he is related to.
_SAME_TIE = frozenset("members member related employed employee employees".split())


def alike(one: Ruled, other: Ruled, job: dict) -> bool:
    """Is a reply to one question a reply to the other? Two days in the office are not five, an employee is no contractor."""
    def words(r: Ruled) -> set:
        return {_NUMBERS.get(w) or (w if w in _NO_MATTER else re.sub(r"(?<=\w\w)s$", "", w)) for w in _with_marks(qm._plain(r.asked.english), job)[0].split()}
    small = _NO_MATTER | (_SAME_TIE if one.rule == "relatives_at_company" else set())
    return (one.rule, one.cities, one.employers) == (other.rule, other.cities, other.employers) and words(one) ^ words(other) <= small


def _decided(F: dict, name: str) -> bool | None:
    rules = F.get("answer_rules")
    return qm._yes(rules.get(name)) if isinstance(rules, dict) else None


def _places(job: dict) -> set[str] | None:
    """The cities a posting is in; None when one of its places is no city ("Remote", "India"). A town that no list knows is one
    when its country stands behind it: "Leipzig, Germany"."""
    out = set()
    for place in qm._PLACE_BREAK.split(str(job.get("location") or "")):
        first, *more = [p for p in re.split(r"[,()-]", place) if qm._fold(p)] or [""]
        if qm._city(first) not in qm.CITY_COUNTRY and (
                not more or not qm._iso(qm._fold(more[-1])) or qm._iso(qm._fold(first)) or set(qm._fold(first).split()) & qm.qc.data.WORDS):
            return None
        out.add(qm._city(first))
    return out or None


def _elsewhere(job: dict, F: dict) -> bool:
    """"London, Ontario": what stands behind the city is neither its country, nor his own state, nor a word about the job."""
    known = {qm._fold(F.get(k)) for k in ("state", "country", "city")} - {""}
    for place in qm._PLACE_BREAK.split(str(job.get("location") or "")):
        first, *more = [p for p in (qm._fold(p) for p in re.split(r"[,()-]", place)) if p] or [""]
        if more and first in {qm._fold(F.get("city"))} and not any(p in known or qm._iso(p) or qm._home_of(p) or set(p.split()) <= qm.qc.data.WORDS for p in more):
            return True
    return False


def _relative_named(F: dict, job: dict) -> bool:
    """Does his Master Prompt name this employer in a line about his family? Then "Relatives at the employer: No" does not hold here."""
    from master_profile_facts import whose_lines
    called = [re.compile(rf"(?<!\S){re.escape(x)}(?!\S)") for n in names(job) for x in {qm._fold(n), qm._company(n)} if len(x) > 1]
    kin = re.compile(rf"\b{_FAMILY}\b")
    return any(rx.search(text) for other, raw in whose_lines(str(F.get("master_prompt") or "")) if (text := qm._fold(raw)) and (other or kin.search(text)) for rx in called)


def _in_his_cities(ruled: Ruled, F: dict, job: dict) -> bool:
    his = {qm._city(x) for x in [F.get("city"), *(F.get("preferred_locations") or [])] if qm._fold(x)}
    there = set(ruled.cities) or _places(job)
    # "Hyderabad, Pakistan" is no "Hyderabad": the posting must be in the country of the city.
    home = next(iter(qm._countries_in(F.get("country"))), None)  # where his own towns are that no list knows
    return bool(there) and there <= his and qm._job_countries(job) <= {qm.CITY_COUNTRY.get(c) or home for c in there} and not _elsewhere(job, F)


def fact(ruled: Ruled, F: dict, job: dict) -> qm.Fact | None:
    """The answer his decisions and his profile give, or None: ask him."""
    rule, value = ruled.rule, _decided(F, ruled.rule)
    if rule == "work_requirements":
        allowed, needs = qm._permission(F, qm._job_countries(job))
        value = False if allowed is False else True if allowed and needs is False and (not ruled.note or _in_his_cities(ruled, F, job)) else None
    elif rule == "worked_at_company_before":
        value = _worked_there(ruled, F, job, value)
    elif rule == "relatives_at_company":
        value = None if value is False and _relative_named(F, job) else value
    elif rule == "office_days_in_my_cities":
        value = value if _in_his_cities(ruled, F, job) else None
    elif rule == "fixed_term_contract":
        value = value if not ruled.cities or _in_his_cities(ruled, F, job) else None
    elif rule == "night_or_overseas_shift":
        night, zone = "night" in ruled.note, re.search(rf"\b{_ZONE}\b", ruled.note)
        stored = qm._yes(F.get("night_shift_ok")) if night else None
        if stored is not None and value is not None and stored != value or not night and (not zone or _ZONE_OF.get(zone[0]) in qm._countries_in(F.get("country"))):
            value = None
        elif value is None:
            value = stored
    elif rule == "restrictive_agreement" and value is False and re.search(r"\b(?:confidentiality|disclosure|nda)\b", ruled.note):
        value = None  # nearly every contract of employment has a clause about confidentiality
    if value is None or value and ruled.more:
        return None
    return qm.Fact(rule, "yesno", value, source="answer_rules")


def _worked_there(ruled: Ruled, F: dict, job: dict, decided: bool | None) -> bool | None:
    history = [x for x in [F.get("company"), *(F.get("past_employers") or [])] if qm._fold(x)]
    seen = {qm._same_company(a, b) for a in [*names(job), *ruled.employers] for b in history}
    group = "affiliates" in ruled.note
    if True in seen:
        return True if "one kind" not in ruled.note else None  # he worked there; as what, the profile does not say
    supplied = next((v for k, v in (F.get("employer_answers") or {}).items() if qm._fold(k) == qm._fold(job.get("company"))), None)
    if isinstance(supplied, dict) and (told := qm._yes(supplied.get("previously_employed"))) is not None and (told or not group):
        return told if not told or "one kind" not in ruled.note else None
    if group and _posting_names(history, job):
        return None  # the text of the job speaks of an employer of his: it may belong to the group
    # His rule says No for every employer that is not in his work history. It covers the group too, as long as no name of his is related to it.
    return False if (history or F.get("worked_nowhere")) and None not in seen and decided is False else None


def _posting_names(history: list, job: dict) -> bool:
    text = f" {qm._fold(job.get('description'))} {qm._fold(job.get('page_text'))} "
    return any(f" {x} " in text for name in history for x in {qm._fold(name), qm._company(name)} if len(x) > 2)
