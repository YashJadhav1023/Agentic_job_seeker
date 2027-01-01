"""What a form question asks, and the only door from there to a stored fact of the owner.

understand() reads a field, fact_for() looks the answer up, render() writes it the way the field wants it. A fact is given
only for a complete reading: one closed sentence form (FRAMES) around one naming phrase (TOPICS) with known slots. Every
other word lands in Asked.rest, and a question with a rest is never answered from the profile. So an unknown word costs a
question to the owner; it can not send a wrong answer, and the lists here need not grow to stay safe.

Pure functions: no page, no database, no model. The profile comes in as F (career_apply_fields.facts)."""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import NamedTuple

import locale_options
import question_canonical as qc
from question_canonical_data import CITY_FORMS, LANGUAGE_NAMES, SKILLS
from screening_answers import (ALIASES, experience_skills, month_skill, number, skill_key, skill_presence, skill_threshold,
                               total_threshold, verified_skill_years, verified_skills)

# What the owner prefers where a fact alone does not decide. They stand in his profile and arrive as F["answer_rules"]
# = {name: True}. A rule that is not switched on there means: ask.
RULE_RELEVANT = "relevant_experience_is_total_in_own_role"      # only when the job title is his own role
RULE_UNPAID_MOVE = "relocate_when_costs_are_not_paid"           # the willingness to move, never a bond or a named cost
RULE_SPONSOR = "sponsorship_needed_outside_authorized_countries"
RULE_LONGER_NOTICE = "notice_takes_next_longer_option"          # choices only; numbers and limits use the real notice
ANSWER_RULES = (RULE_RELEVANT, RULE_UNPAID_MOVE, RULE_SPONSOR, RULE_LONGER_NOTICE)
# What he answers at every employer (question_standing). Here False is an answer too: "No". The last one is about pay: True
# writes his saved amount with its currency when a form outside India names none.
RULE_SALARY = "salary_without_currency"
STANDING_RULES = ("relatives_at_company", "worked_at_company_before", "office_days_in_my_cities", "interview_on_working_days", "other_paid_work",
                  "fixed_term_contract", "night_or_overseas_shift", "other_job_offers", "restrictive_agreement", RULE_SALARY)


@dataclass(frozen=True)
class Scope:
    employer: str = ""
    period: str = ""
    place: str = ""
    country: str = ""
    skill: str = ""
    currency: str = ""
    limit: str = ""  # "<=30 days", ">=18 years", "hybrid", "relevant", "all" / "any" (several skills)


@dataclass(frozen=True)
class Asked:
    topic: str = ""              # "" = not known
    negated: bool | None = False  # None = cannot tell
    subject: str = "me"          # me | me_past | other | company | unknown
    entry: int = 0
    scope: Scope = Scope()
    wants: str = "prose"         # yesno number duration money date year place name email phone url level choice list prose rating
    unit: str = ""
    parts: tuple = ()            # tuple[Asked, ...]; () for one question
    rest: tuple = ()             # meaning nobody understood
    shape: str = "question"      # question | placeholder | dependent | instruction | ai_instruction | trap | consent
    english: str = ""
    context: str = ""            # section + entry + parent, normalised; "" when the label stands alone


class Topic(NamedTuple):
    core: str                    # regex of the whole naming phrase, not single words
    allowed: str                 # regex of harmless extra phrases
    wants: tuple
    unit: str
    fact: str                    # key in facts()
    slots: tuple = ()            # which Scope slots this topic can handle


@dataclass(frozen=True)
class Fact:
    topic: str
    type: str
    value: object
    unit: str = ""
    scope: Scope = Scope()
    source: str = "profile"


# ------------------------------------------------------------------------------------------------ text
_INVISIBLE = re.compile("[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_MARKS = re.compile(r"[*\u2731\u2022\u25cf]+")
_REQUIRED = re.compile(r"\(\s*(?:required|mandatory|optional)\s*\)|\s-\s(?:required|mandatory|optional)$", re.I)


def clean(text) -> str:
    """The text a person sees: no invisible characters, single spaces."""
    return re.sub(r"\s+", " ", _INVISIBLE.sub("", unicodedata.normalize("NFKC", str(text or "")))).strip()


def _fold(text) -> str:
    """Letters and digits only, without case and accents: 'Bachelor\u2019s Degree' -> 'bachelor s degree'."""
    out = "".join(c for c in unicodedata.normalize("NFKD", clean(text)) if not unicodedata.category(c).startswith("M")).casefold()
    return re.sub(r"[\W_]+", " ", out).strip()


# "EmailRequired", "Phone Required", "CityBegin typing to search": the mark and the help text of a box, read as part of its label.
_MARK = r"(?:Required|REQUIRED|Mandatory|MANDATORY|Optional|OPTIONAL)"
_TYPING = (r"(?:(?:Begin|Start) typing\b.{0,60}|Type to search\b.{0,40}|(?:Please )?[Ss]elect (?:an?|one|your) (?:option|answer|value|item)\b.{0,30}|(?:Please )?(?:[Ee]nter|[Tt]ype|[Ww]rite) (?:your|an?|the) (?:(?:answer|response|reply|value)\b.{0,30}|text(?: here)?)|(?:This (?:field|question) is|this (?:field|question) is) (?:required|mandatory)|"
           r"Required (?:field|question))")
_AFTER = re.compile(rf"(?:(?<=[a-z)\]?*:.!\u2731])|(?<=[A-Z][A-Z])|(?<=\s))\W*(?:{_MARK}|{_TYPING})[\s*.:\u2731]*$")
_LOWER_AFTER = re.compile(r"(?:(?<=[?*:.)\]\u2731])|(?<=[?*:.)\]\u2731] )|\s)(?:required|mandatory|optional)[\s*.:\u2731]*$")
_GLUED = re.compile(r"(?<=[^\W\d_])(?:required|mandatory|optional)[\s*.:\u2731]*$")   # "Cityrequired": only behind the name of a known box
# Beside these words "required" is what is asked: "Visa required", "Relocation Required", "Skills required".
_NEEDED = frozenset("""sponsorship visa visas permit notice relocation accommodation accommodations adjustment adjustments assistance support travel training clearance license licence licenses licences certification certifications certificate experience
    qualification qualifications degree skills skill pay time days weeks months hours years equipment documents document transport transportation parking insurance authorization authorisation passport money leave shift shifts overtime help approval
    tools software laptop hardware is are be was not if when where as what which who how why languages language level education number of people team members size deposit investment vaccination test tests assessment""".split())


_BOXES = frozenset("name first last email phone phone_code linkedin github portfolio city state country postal_code company title current_ctc expected_ctc notice start university grad_year gender nationality hear".split())


# "Q3. ", "Question 4: ", "2) ", "(v) ", "a) ", "6 - ": the place of a question in a list. "5 years", "2 - 3 years" and "C. Programming" are none.
_COUNTER = re.compile(r"(?:(?:q|que|question)[ .]{0,2}\d{1,3}(?: ?(?:of|/) ?\d{1,3})?(?: ?[.):\u2013-]+| (?!(?:years?|months?|weeks?|days?)\b))|\(?(?:\d{1,2}|[ivx]{1,5}|[a-z])\)|\d{1,2}[.:]|(?:i{1,3}|iv|vi{0,3}|ix)[.:](?= )|"
                      r"\d{1,2} ?[\u2013-](?= )(?! *(?:years?|yrs?|months?|weeks?|days?|hours?|lakhs?|lacs?|lpa)\b)) *(?=[\"'\u201c\u2018(\u00bf]?[^\W\d_])", re.I)


def without_counter(label) -> str:
    """The question without its number in the list: "Q3. Current company" -> "Current company"."""
    text = clean(label)
    return text[m.end():] if (m := _COUNTER.match(text)) else text


def bare_label(label) -> str:
    """A label without its number in the list, the word "Required" and the help text that a page glues to its end. Nothing is
    taken away where the word has a meaning: "Is sponsorship required?", "Visa required"."""
    text = without_counter(label)
    for _ in range(3):
        m = _AFTER.search(text) or _LOWER_AFTER.search(text) or _GLUED.search(text)
        signs = re.match(r"\W*", text[m.start():])[0] if m else ""
        rest = (text[:m.start()] + signs).rstrip(" -\u2013*:\u2731([") if m else ""
        words = _fold(rest).split()
        if not m or not words:
            break
        sentence = rest.endswith(("?", ".", ")", "]")) or re.search(r"[:*\u2731]", signs) or re.search(r"yping|elect|earch|field|question|(?:nter|ype|rite) (?:your|an?|the)\b", m[0])
        known = {t for t, _ in _readings(_plain(rest))} & _BOXES
        if not sentence and not known and (words[-1] in _NEEDED or re.match(rf"(?:{_AUX}|will|what|which|how|why)\b", words[0]) or m.re is not _AFTER):
            break
        text = rest
    return text


_NUMBER_WORDS = {w: str(i) for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_REWRITE = [(re.compile(p), r) for p, r in (
    (r"\((?:e\.? ?g|i\.? ?e|for example|such as|example)\b[^()]*\)", " "),
    (r"\byyyy\b", " "), (r"(?<=[a-z])\(s\)", "s"), (r"\bincl\b\.?", "including"), (r"\bwork ex\b\.?", "work experience"),
    (r"\(\s*\d+ ?[-\u2013] ?\d+\s*\)", " "),                                    # the input range "(0-50)"
    (r"\b(what|who|where|when|that|how)'?s\b|\b(it)'s\b", lambda m: (m[1] or m[2]) + " is"), (r"\bi'm\b", "i am"), (r"'re\b", " are"), (r"'ve\b", " have"),
    (r"'ll\b", " will"), (r"\bcan'?t\b|\bcannot\b", "can not"), (r"\bwon'?t\b", "will not"), (r"\b(do|does|did|is|are|have|has|had|was|were|would|could|should)n'?t\b", r"\1 not"), (r"n't\b", " not"),
    (r"\b(years|months|weeks|days)' ", r"\1 of "),
    (r"(?<=s)'(?=\s|$)|'s\b", " 's"), (r"\bp\.? ?a\b\.?", "pa"), (r"\brs\.(?=\s|$)", "rs"), (r"\bp\.m\b\.?", "pm"), (r"\be[- ]?mail\b", "email"), (r"\bon[- ]site\b", "onsite"),
    (r"\?\s*(?=\()", " "),                                                       # "What is your notice period? (in days)"
    (r"&", " and "), (r"(?<=[a-z])[-\u2013\u2014](?=[a-z0-9])|(?<=\d)[-\u2013\u2014](?=[a-z])", " "), (r"\s[-\u2013\u2014>\u203a]+\s", " "),
    (r",(?!\d)|(?<!\d),", " , "), (r"/", " / "), (r"(?<=\d)\s*\+", " + "), (r"[?!;]|\.(?=\s|$)", " . "), (r"[\"'\u201c\u201d\u2018()\[\]:_|]+(?!s\b)", " "),
    (r"([$\u20ac\u00a3\u00a5\u20b9%])", r" \1 "),
    (r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|an?)(?= (?:day|week|month|year)s?\b)", lambda m: _NUMBER_WORDS.get(m[1], "1")),
    (r"\beighteen\b", "18"), (r"\bphysically (?=(?:able to|capable of) (?:lift|carry|stand|sit|climb|move|push|pull|bend|kneel|drive)\w*\b)", ""),
    (r"\bbeen (?:directly )?responsible for managing\b", "managed"),
    (r"\s+", " "),
)]
# A date pattern in any language: two or three runs of one repeated letter, "DD/MM/YYYY", "TT.MM.JJJJ", "JJ/MM/AAAA".
_FORMAT_RX = re.compile(r"(?<!\w)" + r"\s*[/. -]\s*".join(r"([^\W\d_])\%d{1,3}" % n for n in (1, 2)) + r"(?:\s*[/. -]\s*([^\W\d_])\3{1,3})?(?!\w)", re.I)


_THIS_JOB = r"(?:this|the|our) (?:job|role|position|vacancy|opportunity|opening|company|job posting|posting)"


def _plain(text: str) -> str:
    """Lower-case words and separators of an English question, the form all patterns here are written in."""
    out = _FORMAT_RX.sub(" ", _REQUIRED.sub(" ", _MARKS.sub(" ", clean(text))))
    out = "".join(c for c in unicodedata.normalize("NFKD", out) if not unicodedata.combining(c)).casefold().replace("\u2019", "'")
    for rx, to in _REWRITE:
        out = rx.sub(to, out)
    out = out.strip(" .,-")
    out = re.sub(rf"^(?:(?:hi|hello|hey|greetings)(?: there)? (?:[,.] )?|for {_THIS_JOB} , )+", "", out)
    out = re.sub(r"^if (?:you are |i am )?(?:selected|hired|offered|shortlisted|successful|given an offer|extended an offer)"
                 r"(?: (?:the|this) (?:job|role|position))? , ", "", out)
    said = out
    for rx, to in _NORMAL:
        said = rx.sub(to, said)
    return said if said != out and _normal_ok(out, said) else out


# Words a form puts around a question without changing it.
_NORMAL = tuple((re.compile(p), r) for p, r in (
    (r"^(?:(?:and|also) , )?(?:we (?:would (?:like|love)|are (?:keen|curious|interested)) to (?:know|understand)|may (?:we|i) (?:know|ask)|"
     r"(?:could|can|would) you (?:please |kindly )?(?:let (?:us|me) know|tell (?:us|me)))(?: ,)? (?=(?:are|do|does|have|has|is|what|which|where|how|when)\b)", ""),
    (r"\b(?:presently|at present|at the moment|at this point in time)\b", "currently"),
    (r"\bcurrently currently\b", "currently"),
    (r" \. (?:thank you|thanks)(?: in advance)?$", ""),
))


def _normal_ok(before: str, after: str) -> bool:
    """A shorter wording counts only when nothing that carries meaning went with the dropped words."""
    return bool(after) and qc.positive(before)[1] == qc.positive(after)[1] and qc._numbers(before) == qc._numbers(after) \
        and qc._countries(before) == qc._countries(after) and not qc.conflicts(before, after, "en")


# ------------------------------------------------------------------------------------------------ polarity
negated = qc.negated      # the one source of polarity
_AUX, _positive = qc.AUX, qc.positive


# ------------------------------------------------------------------------------------------------ sentence frames
_VERB = (r"(?:enter|provide|mention|specify|state|indicate|share|give|write|type|fill in|add|select|choose|pick|confirm|tell|re enter|know|have|let)"
         r"(?: us| me)?(?: know)?(?: with)?")
_POLITE = rf"(?:(?:(?:please|kindly) )?(?:(?:can|could|would|may) (?:you|i|we) (?:please |kindly )?)?{_VERB} )?"
_CONFIRM = (r"(?:(?:(?:please|kindly|can you|could you) )*(?:confirm|state|indicate|specify|tell us)(?: that| if| whether)? |(?:i|do you) confirm (?:that )?)?"
            r"(?:is it (?:correct|true|right) that )?")
_NOW = r"(?: (?:currently|now|right now|at present|presently|at the moment|as of (?:now|today|date)|today))?"
_CUR = r"(?:currently |presently |now |already )?"
_READY = r"(?:willing(?: and able)?|able(?: and willing)?|open|ready|prepared|happy|comfortable|okay|ok|fine|available|flexible|agreeable)"
_FRAMES = {
    "noun": (_POLITE + r"(?:(?:what|who|which) (?:is|are|was|were) )?(?:the |your |my |(?:the )?(?:candidate|applicant)(?: 's)? )?{x}(?: of (?:the )?(?:candidate|applicant))?(?: if (?:any|applicable|available))?",),
    "willing": (_CONFIRM + rf"(?:are you|would you be|will you be|is the candidate|i am|i will be|i would be|you are) {_CUR}{_READY} (?:(?:to|with|for|about) )?{{x}}",
                _CONFIRM + rf"(?:can you|could you|will you|would you|i can|i will|i would) {_CUR}(?:consider )?{{x}}",
                rf"(?:{_READY}|willingness) (?:(?:to|with|for) )?{{x}}"),
    "have": (_CONFIRM + rf"(?:(?:do you|does the candidate|i|you)(?: do)? {_CUR})?(?:have|hold|possess|own) (?:(?:a|an|any|your|the) )?{{x}}",
             r"(?:have you got|are you in possession of) (?:(?:a|an|any|your) )?{x}", r"{x} available"),
    "be": (_CONFIRM + rf"(?:are you|i am|you are|is the candidate|were you) {_CUR}{{x}}",),
    "sentence": (_CONFIRM + r"{x}",),
}
FRAMES = tuple(f for forms in _FRAMES.values() for f in forms)
_TAIL = r"(?: yes (?:/|or) no| y / n)?(?: \. is (?:this|that|it) (?:correct|right|true))?(?: please)?"

_IF_HIRED = (r"(?: if (?:(?:you are |i am )?(?:selected|hired|offered|required|needed|necessary|successful)(?: (?:the|this) (?:job|role|position))?|"
             r"we (?:hire|select|choose|employ) you|(?:we|you) (?:make|offer|get|receive) (?:you )?(?:(?:a|an|the|this) )?(?:job|role|position|offer)))?")
_ONBOARD = r"(?:(?:join|start|begin)(?: with)?(?: us| our (?:team|company|organi[sz]ation))?(?: work(?:ing)?(?: (?:with|for|at) (?:us|our (?:team|company|organi[sz]ation)))?)?)"
_WAY_OF_WORK = r"(?:(?:work|working) (?:mode|arrangement|model|set ?up|location type|style)|(?:mode|way|form) of work(?:ing)?)"
_CAN_TRAVEL = r"(?:are you (?:willing|able|open|ready|prepared|happy) to|(?:can|could|would|will) you(?: be (?:willing|able|open|ready|prepared|happy) to)?)"
_UNIT = r"(?: (?:in )?(?:number of |no of )?(?P<unit>days?|weeks?|months?|years?)(?: only)?)?"
_CURRENT = r"(?:current(?: (?:/|or) (?:most recent|last|latest|previous|present))?|present|most recent|latest)"
_ORG = r"(?:company|employer|organi[sz]ation)"
_LIVE = r"(?:live|living|reside|residing|based|located|stay|staying)"
_ADDRESS = r"(?:(?:(?:current|present|home|residential) )?address )?"
_HERE = r"(?: (?:of|in|for|at) (?:(?:the|your) )?(?:current|present) (?:address|residence|location)| (?:current|present) (?:address|residence|location)| (?:where |in which |that )?you (?:currently |presently |now )?(?:live|reside|stay|are (?:currently )?(?:living|residing|based|located|staying))(?: in)?)?"
_FOREIGN_MONEY = (r"usd|eur|gbp|cad|aud|sgd|aed|jpy|chf|nzd|hkd|sek|nok|dkk|pln|zar|myr|cny|rmb|krw|brl|mxn|us dollars?|dollars?|euros?|pounds?|yen|"
                  r"dirhams?|\$|\u20ac|\u00a3|\u00a5")
_MONEY_WORD = (rf"(?:(?:per|a|/) (?:annum|year|month)|annually|annual|yearly|monthly|pa|pm|inr|rs|(?:indian )?rupees?|\u20b9|lpa|lakhs?|lacs?|thousands?|k|crores?|"
               rf"figures|numbers|{_FOREIGN_MONEY})")
_PAY = rf"(?:(?:annual|yearly|monthly|total|inr|{_FOREIGN_MONEY}) )*(?:ctc|salary|compensation|pay|package|remuneration|salary package)"
_MONEY_TAIL = rf"(?: (?:(?:and|,|/) )?(?:in )?{_MONEY_WORD})*(?: only)?(?: for (?:{_THIS_JOB}|(?:your|this|the) next (?:role|position|job)))?"
_AUTH = r"(?:(?:legally|currently|fully) )*(?:authori[sz]ed|eligible|permitted|allowed|entitled)"
_FUTURE = r"(?:(?: ,)? (?:now|currently|at present|either now))?(?:(?: ,)? (?:or|and|/|and / or))?(?: at any time)?(?: in (?:the )?future)?(?: ,)?"
_AFTER_OFFER = r"(?: (?:of|from|after) (?:(?:receiving|getting|accepting) )?(?:(?:the|an|our|your|a) )?(?:job )?(?:offer|selection)(?: letter| date)?)?"
_SIGNATURE = r"(?:(?:electronic|digital|e) )?signature"
_VISA_NAME = r"(?:(?:work|employment|h 1b) )*visa"
_TO_WORK = r"(?: to (?:legally )?(?:continue )?work(?:ing)?(?: legally)?(?: (?:for|at|with) (?:us|(?:our|this|the) company))?)?"
_SPONSOR = r"(?:(?:visa|employer|employment|company|work|immigration|h 1b) )*sponsorship"
_18 = r"18(?: years?)?(?: old| of age)?"
_EXP = r"(?:(?:total|overall|work|working|professional) )*(?P<it>it )?(?:(?:work|working|professional) )*experience"
_EDU_DONE = r"(?: (?:obtained|completed|attained|achieved|earned|received|you have (?:completed|attained|obtained|achieved|earned|received)))?"
_SCHOOL = r"(?:college|university|school|institute|institution)"
_ID_DOC = r"(?: as (?:on|per|in|it appears on|shown on|mentioned (?:in|on)) (?:your |the )?(?:(?:government|official|photo|issued) )*(?:id|passport|aadhaar|aadhar|pan|resume|cv|documents?|records?)(?: card| proof)?)?"


class _Rule(NamedTuple):
    wants: str
    fact: str
    phrases: tuple               # ((frame, regex), ...)
    unit: str = ""
    slots: tuple = ()


def _r(wants, fact, *phrases, unit="", slots=()):
    return _Rule(wants, fact, tuple(phrases), unit, slots)


# Numbers and cards of the state. They are recognised, so that no other fact and no model answers them; the owner types them.
_DOCUMENTS = {"pan": r"pan(?: card)?|permanent account(?: number)?(?: pan)?", "aadhaar": r"a+dh?a+r|a+dh?a+r card|uidai?", "passport": r"passport", "ssn": r"ssn|social security(?: card)?", "driving licence": r"(?:driving|driver|driver 's|drivers) licen[cs]e",
              "voter id": r"voter(?: 's|s)? (?:(?:id|identity)(?: card)?|card)|epic(?= (?:number|no))", "national id": r"(?:(?:national|government|govt|state)(?: issued)? )?(?:id|identity|identification) card|(?:national|government|govt)(?: issued)? (?:id|identity|identification)|emirates id|nric(?: / fin)?|fin(?= (?:number|no))|hkid|cnic|iqama",
              "residence permit": r"(?:visa|green card|(?:permanent )?residen(?:t|ce|cy)(?: permit| card)?|work permit|alien registration)(?= (?:number|no))",
              "uan": r"uan|universal account|(?:pf|epf|provident fund|esic?)(?: account)?(?= (?:number|no))", "tax id": r"tax (?:id|identification)|tin|tax file(?= (?:number|no))|gstin",
              "social insurance": r"(?:national|social) insurance|nino|ni(?= (?:number|no))|sin(?= (?:number|no))|medicare(?= (?:number|no))", "ration card": r"ration card", "health id": r"abha(?: id| card)?"}
ALWAYS_ASKED = frozenset({"government_id", "has_government_id"})
_DOCUMENT = "|".join(f"(?:{rx})" for rx in _DOCUMENTS.values())
_OWN_CARD = "|".join(f"(?:{_DOCUMENTS[k]})" for k in ("pan", "aadhaar", "voter id", "national id", "ssn", "uan", "tax id", "social insurance", "ration card", "health id"))
_NAMES_A_DOCUMENT = re.compile(rf"^pan\b(?! (?:india|asia|europe|america|africa|arab|global|regional|gulf|emea|apac|nordic))|\b(?:pan(?: card| number| no)|permanent account|a+dh?a+r|ssn|social security|voter(?: 's|s)? id|(?:{_DOCUMENT}) (?:number|no))\b")
_RULES: dict[str, _Rule] = {
    # ---- identity and contact
    "name": _r("name", "name", ("noun", rf"(?:(?:full|complete|legal|official|candidate|applicant) )*name(?: first (?:, )?(?:and )?(?:middle (?:, )?(?:and )?)?last)?{_ID_DOC}"),
               # Only a box that says itself that the typed name is the signature; a bare "Signature" is left to him.
               ("noun", rf"{_SIGNATURE} (?:by )?(?:(?:please )?(?:type|typing|enter|entering|write) )(?:your )?(?:(?:full|legal|complete) )*name(?: here| below)?"),
               ("noun", rf"(?:(?:full|legal|complete) )*name as (?:(?:your|an|a) )?{_SIGNATURE}")),
    "first": _r("name", "first", ("noun", rf"(?:(?:legal|official) )?(?:first|given|fore) ?names?{_ID_DOC}|fname")),
    "last": _r("name", "last", ("noun", rf"(?:(?:legal|official) )?(?:(?:last|family) names?(?: surname)?|sur ?names?(?: (?:last|family) name)?|lname){_ID_DOC}")),
    "middle": _r("name", "middle", ("noun", rf"(?:(?:legal|official) )?middle names?{_ID_DOC}")),
    "email": _r("email", "email", ("noun", r"(?:(?:personal|primary|best|contact|valid) )*email(?: address| id)?")),
    "phone": _r("phone", "phone", ("noun", r"(?:(?:personal|primary|best|valid|active|current) )*(?:(?:(?:mobile|cell|cellular|telephone|phone|mobile phone|cell phone)(?: number)?)|phone(?: number)? mobile|"
                                           r"(?P<national>10 digits? )?(?:mobile|phone|contact|contact phone|contact mobile) number)(?: (?:with|including) (?:the )?country code| 10 digits?(?: only)?| without country code)?")),
    "phone_code": _r("phone", "phone", ("noun", r"(?:(?:phone|mobile|telephone) )?(?:country(?: calling| dialing| dialling| phone)?|isd|dial|dialing|dialling|calling)(?: number)? code(?: for (?:phone|mobile))?")),
    "linkedin": _r("url", "linkedin", ("noun", r"(?:(?:link|url) (?:to|of) (?:your )?)?linkedin(?: (?:profile|account|page))?(?: (?:url|link|address))?")),
    "github": _r("url", "github", ("noun", r"(?:(?:link|url) (?:to|of) (?:your )?)?github(?: (?:profile|account|page))?(?: (?:url|link|address))?")),
    "portfolio": _r("url", "portfolio", ("noun", r"(?:(?:link|url) (?:to|of) (?:your )?)?(?:(?:online|personal|professional) )?(?:portfolio(?: website| site)?|website|web site)(?: (?:url|link|address))?")),
    # ---- where the candidate lives
    "city": _r("place", "city",
               ("noun", rf"{_ADDRESS}(?:(?:current|present|residence|residential) )*(?:city(?: (?:/|or) town)?|town(?: (?:/|or) city)?|location(?: city)?)|(?:(?:current|present) )?(?:city|place|town) of (?:current )?residence|(?:city|town){_HERE}"),
               ("sentence", rf"where (?:are|do) you {_CUR}{_LIVE}(?: in)?{_NOW}|(?:in )?(?:which|what) (?:city|town) (?:are|do) you {_CUR}{_LIVE}(?: in)?{_NOW}"),
               ("noun", r"(?:city|town|location|place) (?:that )?you (?:would|will) (?:be )?relocat(?:e|ing) from")),
    "state": _r("place", "state", ("noun", rf"{_ADDRESS}(?:(?:current|present|residence|residential) )*(?:state|province|state (?:/|or) (?:province|region|territory|county|union territory)(?: (?:/|or) (?:region|county|territory))?|(?:province|county) (?:/|or) state)(?: of (?:current )?residence)?{_HERE}"),
                ("sentence", rf"(?:in )?(?:which|what) (?:state|province) (?:are|do) you {_CUR}{_LIVE}(?: in)?{_NOW}")),
    "country": _r("place", "country", ("noun", rf"{_ADDRESS}(?:(?:current|present|residence|residential) )*country(?: (?:/|or) region)?(?: of (?:current )?residence)?{_HERE}"),
                  ("sentence", rf"(?:in )?(?:which|what) country (?:are|do) you {_CUR}(?:{_LIVE}|work|working)(?: in)?{_NOW}")),
    "postal_code": _r("place", "postal_code", ("noun", rf"{_ADDRESS}(?:(?:current|present) )?(?:(?:postal|zip|pin|post) ?code|zip){_HERE}")),
    "nationality": _r("choice", "nationality", ("noun", r"nationality(?: (?:/|or) citizenship)?|citizenship(?: (?:/|or) nationality)?")),
    "based_in": _r("yesno", "city", ("be", r"(?:based|located|living|residing|staying)(?: out)? (?:of|in|at|from) (?P<place>.+)"),
                   ("sentence", rf"do you {_CUR}(?:live|reside|stay) in (?P<place>.+)"), slots=("place",)),
    # ---- where and how he would work
    "preferred_locations": _r("list", "preferred_locations", ("noun", r"(?:preferred|desired|target) (?:(?:work|job|working|office) )?(?:locations?|city|cities)(?: (?:to|for) work)?"),
                              ("sentence", r"(?:if (?:relocating|you relocate|you were to relocate) , )?(?:which|what) (?:locations?|city|cities) (?:do|would) you prefer(?: to work)?(?: (?:from|in|at))?")),
    "relocate": _r("yesno", "relocate",
                   ("willing", rf"(?:relocate|relocating|move|moving|shift|shifting) (?:to|for) (?:a |an |some )?(?:another|other|different|new) (?:city|town|place|location)(?: for {_THIS_JOB})?{_IF_HIRED}"),
                   ("willing", rf"(?:relocate|relocating|relocation|(?:move|moving|shift|shifting)(?= to ))(?: (?:to|for|within) (?P<place>.+?))??(?: for {_THIS_JOB})?{_IF_HIRED}"), slots=("place",)),
    "work_mode": _r("choice", "work_mode", ("noun", r"(?:(?:preferred|desired) )?(?:work|working) (?:mode|arrangement|model|set ?up|location type)(?: preference)?|(?:preferred|desired) (?:mode|way) of work(?:ing)?"),
                    ("sentence", rf"(?:which|what|what kind of|what type of) {_WAY_OF_WORK} (?:do|would|will) you (?:prefer|like|want|choose|favou?r|wish for)(?: (?:the )?(?:most|best))?"),
                    ("sentence", r"how (?:do|would) you (?:prefer|like|want) to work (?:remote|onsite|hybrid)(?: ?(?:,|/|or) ?(?:or )?(?:remote|onsite|hybrid))+")),
    "work_mode_wish": _r("yesno", "work_mode",
                         ("sentence", r"(?:do|would) you (?:want|like|prefer|wish) to (?:work(?:ing)? )?(?:in |with |on )?(?:(?:a|an) )?(?P<limit>hybrid|remote|remotely|onsite|from home|from (?:the )?office)(?: (?:position|role|job|set ?up|mode|model|environment|arrangement|schedule|basis))?"), slots=("limit",)),
    "work_mode_ok": _r("yesno", "work_mode",
                       ("willing", r"(?:(?:a|an) )?(?:work(?:ing)? )?(?:in |with |on )?(?:(?:a|an) )?(?P<limit>hybrid|remote|remotely|onsite|from home|from (?:the )?office)(?: work(?:ing)?)?(?: (?:position|role|job|set ?up|mode|model|environment|arrangement|schedule|basis))?"),
                       ("willing", rf"(?:work(?:ing)? )?(?P<limit>onsite|(?:from|in|at) (?:the |our )?office) (?:for )?(?P<days>[1-5]) days (?:(?:in )?(?:1|a|per|every|each|/) )?week"),
                       ("willing", r"work(?:ing)? (?:from|at|in) (?:our|the) (?P<place>.+?) (?:office|location) (?:in|on) (?:a |an )?(?P<limit>hybrid|remote|onsite) (?:position|set ?up|mode|model|role|arrangement|basis)"),
                       slots=("place", "limit")),
    "shift_ok": _r("yesno", "shift_ok", ("willing", r"(?:work(?:ing)? )?(?:(?:in|on) )?(?:(?:a|any|the) )?(?:(?:rotational|rotating|flexible) shifts?(?: (?:timings?|schedules?|basis|work))?|shifts|shift (?:work|timings?|schedules?))")),
    "night_shift_ok": _r("yesno", "night_shift_ok", ("willing", r"(?:(?:work(?:ing)?|do|doing|undertake|cover) )?(?:(?:in|on|during) )?(?:(?:a|the) )?night shifts?")),
    "travel_percent": _r("number", "willing_to_travel_percent",
                         ("sentence", r"(?:(?:are you |i am )?willing to|willingness to|(?:are you )?(?:able|open|ready) to) travel (?:(?:in|as) )?(?:a )?(?:%|percentage|percent)(?: of (?:the )?time)?"),
                         ("noun", r"(?:percentage|percent|%) of (?:(?:the|your) )?time (?:(?:that )?you are (?:willing|able|open|ready) to|(?:that )?you (?:can|could|would)) travel"),
                         ("sentence", r"(?:what|which) (?:percentage|percent|%) of (?:(?:the|your) )?time (?:are you (?:willing|able|open|ready) to|(?:can|could|would) you) travel"),
                         ("noun", r"(?:percentage|percent|%) of travel(?: you are (?:comfortable with|willing to do))?|willingness to travel(?: in)? (?:percentage|percent|%)"),
                         ("sentence", r"(?:what percentage|what percent|how much)(?: of)? travel(?:ing)? (?:are|would) you (?:be )?(?:comfortable with|willing to do|able to do|ok with)|how much (?:are|would) you (?:be )?(?:willing|able) to travel(?: (?:in )?(?:%|percentage|percent))?"),
                         ("sentence", rf"how (?:much|many) (?:(?:%|percent) )?(?:of (?:the |your )?(?:working |work )?time )?{_CAN_TRAVEL} travel(?: (?:for (?:work|business|us)|in total))?(?: (?:in )?(?:%|percentage|percent))?"),
                         ("sentence", rf"(?:what|which) (?:percentage|percent|%|share|amount) of (?:(?:business|work) )?travel(?:ing)? (?:is|would be) (?:acceptable|ok|okay|fine|possible|suitable) (?:to|for|with) you(?: (?:in )?(?:%|percentage|percent))?"),
                         ("sentence", rf"(?:what is )?(?:the )?(?:most|maximum|highest)(?: (?:amount|percentage|percent|%|share)(?: of)?)? (?:(?:business|work) )?travel(?:ing)? (?:that )?(?:you (?:would|could|can|will) (?:accept|do|manage|agree to)|(?:is )?acceptable (?:to|for) you)(?: (?:in )?(?:%|percentage|percent))?"),
                         unit="%"),
    "travel_ok": _r("yesno", "willing_to_travel_percent", ("willing", rf"(?:undertake )?(?:(?:work|business) related )?travel(?:ing)?(?: (?:up to )?(?P<limit>\d+) ?(?:%|percent)(?: of the time)?)?(?: for (?:work|business))?{_IF_HIRED}"), slots=("limit",)),
    "full_time": _r("yesno", "job_types", ("be", r"interested in (?:a )?full time (?:employment|position|role|job|work|contract)"), ("willing", r"(?:work(?:ing)? )?full time")),
    # ---- the present job
    "company": _r("name", "company", ("noun", rf"(?:{_CURRENT} )?{_ORG}(?: name)?|name of (?:the |your )?(?:{_CURRENT} )?{_ORG}|{_ORG}(?: name)? (?:current|present)"),
                  ("sentence", rf"(?:which|what|who) (?:{_ORG} )?(?:do|are) you (?:(?:currently|presently|now) (?:work|working|employed)|(?:work|working|employed) (?:currently|presently|now))(?: (?:for|at|with|by|in)(?: (?:currently|now|at present))?)?"),
                  ("sentence", rf"(?:for |at |by )?(?:which|what|who|whom) (?:{_ORG} )?(?:do|are) you (?:work|working|employed)(?: (?:for|at|with|by))? (?:today|currently|now|at present|presently|at the moment|right now)")),
    "title": _r("name", "title", ("noun", rf"{_CURRENT} (?:job )?(?:title|designation|role|position)|(?:job )?designation|job title|(?:job title|designation|role) (?:current|present)")),
    "skills": _r("list", "skills", ("noun", r"(?:(?:technical|key|core|primary|main|it) )?(?:skills|skill ?sets?)|tech(?:nology)? stack")),
    "certifications": _r("list", "certifications", ("noun", r"(?:(?:please |kindly )?list (?:of )?(?:(?:all|any) )?(?:your )?)?(?:(?:professional|technical|relevant|it) )*certifications(?: (?:held|obtained|earned|(?:that )?you (?:have|hold)))?")),
    "reason_for_change": _r("prose", "reason_for_change",
                            ("noun", rf"reason (?:for|of|behind) (?:(?:a|the|your) )?(?:(?:job|career) )?change|reason for (?:leaving|changing)(?: (?:(?:your|the) )?(?:current|present) (?:job|role|{_ORG}))?"),
                            ("sentence", rf"why (?:are you|do you want to) (?:looking for a|seeking a|looking to|leaving|changing|leave|change)(?: (?:job )?change)?(?: (?:(?:your|the) )?(?:current|present) (?:job|role|{_ORG})|(?: your)? jobs?)?")),
    # ---- experience in general (one skill: _skill_reading)
    "years": _r("number", "years", ("noun", rf"(?:(?:(?:total|overall) )?number of |total |overall )?years of (?:(?:total|overall|work|working|professional|full time) )*experience(?: (?:in total|overall|till date|to date|so far))?|"
                                            rf"(?P<span>{_EXP})(?: (?:in )?(?P<unit>years?(?: and months)?|months?))?(?: (?:till date|to date|so far))?"),
                ("sentence", rf"how (?:many (?:total |full time )?(?P<unit>years|months)(?: of)?|much) (?:full time )?{_EXP} do you have(?: (?:in total|overall|till date|to date|so far))?|how (?:many (?P<unit>years|months)|long) have you been working(?: professionally)?(?: in total)?|how many (?P<unit>years|months) in total have you worked|how many (?P<unit>years|months) have you worked in total"), unit="years", slots=("limit",)),
    "relevant_years": _r("number", "years", ("noun", r"(?:(?:number of )?years of )?(?:(?:total|work|professional) )*relevant (?:(?:work|professional) )*experience(?: (?:in )?(?P<unit>years?|months?))?"),
                         ("sentence", rf"how (?:many (?P<unit>years|months) of|much) (?:(?:work|professional) )*(?:relevant (?:(?:work|professional) )*experience|experience relevant to {_THIS_JOB}) do you have"), unit="years", slots=("limit",)),
    # ---- notice and start
    "notice": _r("duration", "notice_days",
                 ("noun", rf"(?:(?:current|official|standard) )?notice period(?: (?:duration|length))?{_UNIT}(?: if (?:any|applicable))?|notice period (?:at|in|with|for) (?:your )?(?:current|present) (?:{_ORG}|job|role){_UNIT}|(?:length|duration) of (?:(?:the|your) )?(?:(?:current|official) )?notice period{_UNIT}|notice (?:in )?(?P<unit>days|weeks|months)|(?:number of )?(?P<unit>days|weeks|months) (?:of|in) (?:your )?notice(?: period)?"),
                 ("sentence", rf"(?:what|which) notice period do you have|how (?:long|many (?P<unit>days|weeks|months)) is your (?:(?:current|official) )?notice(?: period)?(?: if (?:any|applicable))?|how long is your (?:(?:current|official) )?notice(?: period)?{_UNIT}|how (?:many (?P<unit>days|weeks|months)(?: 's)?(?: of)?|much|long a) notice(?: period)? (?:do|must|should) you (?:have|need|give|serve)(?: to (?:give|serve))?(?: (?:to )?(?:your )?(?:(?:current|present) )?{_ORG})?"), unit="days"),
    "join_in": _r("duration", "notice_days",
                  ("sentence", rf"how (?:soon|quickly|fast|early) (?:(?:can|could|would|will) you (?:be (?:able|available|ready) to )?|are you (?:able|available|ready) to ){_ONBOARD}{_IF_HIRED}|(?:in|within) how many (?P<unit>days|weeks|months) (?:can|could|will|would) you (?:join|start)(?: us)?{_IF_HIRED}|"
                               r"how many (?P<unit>days|weeks|months) (?:do|will|would) you (?:need|require|take) to (?:join|start)(?: us)?|"
                               rf"how (?:much (?:time|notice)|long) (?:do|will|would) you (?:need|require|take) (?:to|before you (?:can|could|will|would|are able to)|until you (?:can|could|will)) {_ONBOARD}{_UNIT}{_IF_HIRED}"),
                  ("noun", r"(?:number of )?(?P<unit>days|weeks) (?:required|needed) to join|(?:available|availability) to join in (?P<unit>days|weeks)|time (?:needed|required|taken) to join(?: (?:in )?(?P<unit>days|weeks))?|joining (?:time|period)(?: (?:in )?(?P<unit>days|weeks|months))?"), unit="days"),
    "start": _r("date", "earliest_start_date",
                ("noun", r"(?:(?:earliest|desired|preferred|expected|available|possible|potential|tentative)(?: (?:possible|available))? )?(?:start|starting|joining) date|date of joining|(?:earliest )?date you (?:can|could) (?:start|join)|available from|earliest availability(?: date)?|earliest available date|(?:earliest|soonest) date (?:that )?you (?:can|could|would be able to) (?:start|join)|date of availability|availability (?:date|to (?:start|join))"),
                ("sentence", rf"when (?:(?:can|could|would|will) you (?:be (?:able|available|ready|free) to )?|are you (?:able|available|ready|free) to ){_ONBOARD}(?: (?:on a )?full time(?: basis)?)?{_IF_HIRED}|(?:from (?:which|what) date|from when) (?:can|could|would|will) you (?:be (?:able|available|ready|free) to )?(?:start|join|begin)")),
    "last_day": _r("date", "last_working_day", ("noun", rf"(?:(?:official|expected|confirmed) )?last work(?:ing)? (?:day|date)(?: (?:at|with|in) (?:your )?(?:current|present) (?:{_ORG}|job|role))?"),
                   ("sentence", r"when (?:is|was|will be) your (?:official )?last work(?:ing)? (?:day|date)"),
                   ("sentence", r"when (?:does|will) your (?:current|present) (?:employment|job|position|employment contract)(?: contract)? (?:end|finish|stop)")),
    "serving_notice": _r("yesno", "serving_notice", ("be", rf"(?:serving|on) (?:(?:a|the|your) )?notice(?: period)?{_NOW}")),
    "has_notice": _r("yesno", "notice_days", ("have", r"notice period(?: to serve)?"), ("sentence", r"do you (?:have|need) to (?:serve|give) (?:(?:a|any|your) )?notice(?: period)?")),
    "notice_limit": _r("yesno", "notice_days", ("sentence", r"is your (?:(?:current|official) )?notice period (?P<sign>more than|over|longer than|less than(?: or equal to)?|under|at least|up to|within|at most) (?P<limit>\d+ (?:days?|weeks?|months?))|"
                                                               r"is your (?:(?:current|official) )?notice period (?P<limit>\d+ (?:days?|weeks?|months?)) or (?P<sign>less|more)"), slots=("limit",)),
    "notice_negotiable": _r("yesno", "notice_negotiable", ("sentence", r"(?:is )?(?:your )?notice period (?:negotiable|flexible)|(?:can|could) your notice period be (?:negotiated|reduced|shortened)")),
    "join_now": _r("yesno", "can_join_immediately", ("willing", rf"(?:join|start|joining|starting)(?: us| our (?:team|company|organi[sz]ation)| work(?:ing)?)? (?:immediately|right away){_IF_HIRED}"), ("be", r"(?:(?:an )?immediate joiner|available immediately)")),
    "join_within": _r("yesno", "notice_days", ("willing", rf"(?:join|start|joining|starting)(?: us| our (?:team|company|organi[sz]ation)| work(?:ing)?)? (?:within|in|in under|in less than) (?P<limit>\d+ (?:days?|weeks?|months?)){_AFTER_OFFER}{_IF_HIRED}"), slots=("limit",)),
    # ---- pay
    "current_ctc": _r("money", "current_ctc", ("noun", rf"(?:current|present|existing|last drawn|latest|current (?:/|or) last drawn) {_PAY}{_MONEY_TAIL}|{_PAY} (?:current|present){_MONEY_TAIL}"),
                      ("sentence", rf"(?:what|how much)(?: {_PAY})? (?:are you {_CUR}(?:earning|drawing)|do you {_CUR}(?:earn|draw))(?: (?:currently|now|at present|presently|at the moment))?{_MONEY_TAIL}"), unit="INR/year", slots=("currency",)),
    # The fixed part is not the whole CTC: it has a fact of its own.
    "current_fixed_ctc": _r("money", "current_fixed_ctc", ("noun", rf"(?:current|present|existing|last drawn|latest) (?:(?:annual|yearly|monthly|total) )*(?:fixed|base) {_PAY}{_MONEY_TAIL}|(?:current|present|existing|last drawn) {_PAY} fixed(?: (?:part|component))?{_MONEY_TAIL}"), unit="INR/year", slots=("currency",)),
    "expected_ctc": _r("money", "expected_ctc", ("noun", rf"(?:expected|desired|target) {_PAY}(?: expectations?)?{_MONEY_TAIL}|{_PAY} (?:expectations?|expected){_MONEY_TAIL}|expectations? (?:of|on|for|regarding) {_PAY}{_MONEY_TAIL}|{_PAY} requirements?{_MONEY_TAIL}"),
                       ("sentence", rf"(?:what|how much) {_PAY} (?:are you (?:expecting|looking for|seeking)|(?:do|would) you (?:expect|require|want|seek|desire|like|wish for|ask for|have in mind|like to (?:earn|have|receive|get))){_MONEY_TAIL}"), unit="INR/year", slots=("currency",)),
    "min_ctc": _r("money", "min_ctc", ("noun", rf"(?:min|minimum|lowest)(?: (?:expected|acceptable|desired|required))? {_PAY}(?: expectations?)?(?: (?:that )?(?:you (?:would|will|could|can) (?:accept|consider|agree to|take)|(?:is )?acceptable (?:to|for) you))?{_MONEY_TAIL}"),
                  ("sentence", rf"what is the (?:min|minimum|lowest|least) {_PAY} (?:that )?you (?:would|will|could|can) (?:accept|consider|agree to|take){_MONEY_TAIL}"), unit="INR/year", slots=("currency",)),
    # ---- legal
    "work_auth": _r("yesno", "work_auth", ("be", rf"{_AUTH} to work(?: (?:in|within) (?P<country>.+?))??(?: (?:on a )?full time(?: basis)?)?{_NOW}"),
                    ("have", r"(?:(?:legal|valid) )?(?:(?:right|authori[sz]ation|permission) to work|work authori[sz]ation)(?: (?:in|for) (?P<country>.+))?"),
                    ("sentence", rf"(?:can|could|may) you (?:legally|lawfully) work(?: in (?P<country>.+?))??{_NOW}"), slots=("country",)),
    "auth_no_sponsorship": _r("yesno", "work_auth", ("be", rf"(?:{_AUTH}|able) to work(?: in (?P<country>.+?))? without (?:(?:the need for|requiring|needing|any) )?{_SPONSOR}{_FUTURE}"),
                              ("sentence", rf"(?:can|could) you (?:legally )?work(?: in (?P<country>.+?))? without (?:(?:the need for|requiring|needing|any) )?{_SPONSOR}{_FUTURE}"), slots=("country",)),
    "sponsorship": _r("yesno", "sponsorship", ("sentence", rf"(?:(?:do|will|would) (?:you|i)|you|i)(?: do| will)?{_FUTURE}(?: (?:will|do|would) (?:you|i){_FUTURE})? (?:require|need)(?: (?:a|an|any|the))? {_SPONSOR}(?: for (?:an? |your )?(?:(?:employment|work) visa(?: status)?|work|employment))?{_FUTURE}{_TO_WORK}(?: in (?P<country>.+?))??{_FUTURE}(?: or will you (?:need|require) it{_FUTURE})?"),
                      ("sentence", rf"(?:do|will|would) (?:you|i){_FUTURE} (?:require|need) (?:us|(?:our|this|the) company|(?:an|any|your) employer|your future employer) to sponsor (?:you(?: for (?:(?:a|an) )?{_VISA_NAME})?|(?:(?:a|an|any|your) )?{_VISA_NAME}(?: for you)?){_FUTURE}{_TO_WORK}(?: in (?P<country>.+?))??{_FUTURE}"),
                      ("sentence", rf"(?:would|will|do|does) (?:we|(?:our|this|the) (?:company|organi[sz]ation|firm)) {_FUTURE}\s?(?:have|need) to sponsor (?:you(?: for (?:(?:a|an|your) )?{_VISA_NAME})?|(?:(?:a|an|any|your) )?{_VISA_NAME}(?: for you)?){_FUTURE}{_TO_WORK}(?: in (?P<country>.+?))??{_FUTURE}"),
                      ("sentence", rf"(?:would|will|do|does) (?:we|(?:our|this|the) (?:company|organi[sz]ation|firm)) (?:have|need) to sponsor (?:your|a|an) (?P<country>[a-z]+(?: kingdom| states)?) {_VISA_NAME}(?: for you)?{_FUTURE}"), slots=("country",)),
    "adult": _r("yesno", "adult", ("be", rf"(?:(?:at least|over|above) (?:the age of )?{_18}(?: (?:or|and) (?:older|over|above))?|{_18} (?:or|and|/) (?:older|over|above)|18 \+(?: years?)?(?: old| of age)?|{_18} \+)"),
                ("sentence", rf"(?:at least {_18}|{_18} or (?:older|over|above))|have you (?:attained|reached|completed) (?:the age of )?{_18}"), slots=("limit",)),
    "citizen": _r("yesno", "nationality", ("be", r"(?:an? )?(?P<nation>[a-z]+) (?:citizen|national)")),
    "passport": _r("yesno", "has_valid_passport", ("have", r"(?:(?:valid|current)(?: ,)? )*(?:(?P<nation>[a-z]+) )?(?:(?:valid|current) )*passport")),
    "driving_licence": _r("yesno", "driving_licence", ("have", r"(?:(?:valid|current|full) )*(?:driving|driver|driver 's|drivers|car|car driving|car driver 's) licen[cs]e|(?:valid )?licen[cs]e to drive(?: a car)?")),
    "prev_employee": _r("yesno", "past_employers", ("sentence", r"(?:(?:have you|i have)(?: (?:ever|previously|formerly))*(?: been)? (?:worked|employed|an employee)|did you (?:ever|previously) work)(?: (?:ever|previously))? (?P<how>for|at|by|with|in|of) (?P<employer>.+?)(?: (?:before|previously|in the past|earlier))?"),
                        ("be", r"(?:previously|ever|formerly) employed (?P<how>by|at|with) (?P<employer>.+?)(?: (?:before|previously|in the past))?|(?:an? )?(?:former|previous|ex) employee (?P<how>of|at) (?P<employer>.+)|(?:an? )?(?:former|previous|ex) (?P<employer>.+) employee"), slots=("employer",)),
    "current_employee": _r("yesno", "company", ("be", r"(?:a |an )?(?:current(?:ly)? )?(?:a |an )?(?:employee|employed|working) (?:of|at|by|for|with) (?P<employer>.+)"), slots=("employer",)),
    "government_id": _r("prose", "", ("noun", rf"(?P<document>{_OWN_CARD})|(?P<document>{_DOCUMENT}) (?:numbers?|no|id)|number of (?:(?:your|the) )?(?P<document>{_DOCUMENT})"), slots=("limit",)),
    "has_government_id": _r("yesno", "", ("have", rf"(?:valid )?(?P<document>{_OWN_CARD})"), slots=("limit",)),
    # ---- protected
    "pronouns": _r("choice", "pronouns", ("noun", r"(?:(?:preferred|personal|gender) )*pronouns?")),
    "gender": _r("choice", "gender", ("noun", r"gender(?: identity)?|sex")),
    "disability": _r("choice", "disability", ("noun", r"disability(?: status)?"), ("have", r"disability|disabilities")),
    "veteran": _r("choice", "veteran", ("noun", r"(?:protected )?veteran(?: status)?"), ("be", r"(?:a )?(?:protected )?veteran")),
    "protected": _r("choice", "", ("noun", r"race|ethnicity|race (?:/|or|and) ethnicity|ethnic (?:origin|group|background)|sexual orientation|religion|caste(?: category)?|marital status")),
    # ---- education
    "degree_level": _r("level", "degree_level", ("noun", rf"highest (?:(?:level of )?(?:(?:educational|education|academic) )?(?:qualification|degree|education)|(?:educational|education|academic|qualification) level)(?: level)?{_EDU_DONE}|education(?:al)? (?:level|qualification)|level of education")),
    "has_degree": _r("yesno", "degree_level", ("have", r"(?P<limit>(?:bachelor|master|doctorate|diploma)(?: 's|s)?(?: degree)?(?: or (?:higher|above))?)"),
                     ("sentence", r"have you (?:already )?(?:completed|obtained|earned|received|attained|achieved|finished) (?:(?:the following|this) (?:level of education|education level|degree|qualification) )?(?:(?:a|an|your) )?(?P<limit>(?:bachelor|master|doctorate|diploma)(?: 's|s)?(?: degree)?(?: or (?:higher|above))?)"), slots=("limit",)),
    "degree": _r("name", "degree", ("noun", r"degree(?: (?:name|obtained|type|title))?|name of (?:the )?degree"), ("sentence", r"(?:what|which) degree do you (?:have|hold)")),
    "branch": _r("name", "branch", ("noun", r"branch|stream|(?:academic )?discipline|speciali[sz]ation|major|(?:field|area) of study|(?:(?:main|major|primary) )?(?:subject|field|area) of (?:(?:your|the) )?(?:study|studies|degree)"),
                 ("sentence", r"(?:what|which) (?:(?:main|major|primary) )?(?:subject|field|major) did you (?:study|major in|graduate in)|what did you (?:study|major in)")),
    "university": _r("name", "university", ("noun", rf"{_SCHOOL}(?: (?:/|or) {_SCHOOL})?(?: (?:name|attended))?|name of (?:(?:the|your) )?{_SCHOOL}|{_SCHOOL} (?:that )?you (?:graduated from|attended|studied (?:at|in))"),
                     ("noun", rf"(?:name of (?:(?:the|your) )?)?{_SCHOOL}(?: name)? (?:(?:of|for|at) )?(?:your )?(?P<grad>graduation)"),
                     ("sentence", rf"(?:which|what) {_SCHOOL} did you (?:attend|graduate from|study (?:at|in))")),
    "grad_year": _r("year", "grad_year", ("noun", r"(?:graduation|passing|passout|completion) year|year of (?:graduation|passing|completion|passout)(?: out)?(?: of (?:your )?(?:degree|graduation))?"), ("sentence", r"(?:in )?(?:which|what) year did you graduate(?: in)?|when did you graduate")),
    "graduated": _r("yesno", "grad_year", ("sentence", r"(?:have|are) you (?:already )?graduated|did you graduate|have you (?:already )?(?:completed|finished) your (?:graduation|degree)")),
    "gpa": _r("number", "gpa", ("noun", r"(?:cumulative )?c?gpa(?: score)?(?: (?:/|or) percentage)?(?: (?P<limit>out of 10))?|percentage (?:/|or) c?gpa|(?P<unit>percentage)(?: (?:/|or) marks)?")),
    # ---- languages
    "languages": _r("list", "languages", ("noun", r"language known|languages(?: (?:spoken|known|(?:that )?you (?:can |are able to )?(?:speak|know)))?"), ("sentence", r"(?:which|what) languages? (?:do|can) you (?:speak|know)")),
    "language_level": _r("level", "languages", ("noun", r"highest (?:level of )?(?:(?:proficiency|fluency) )?(?:level )?(?:in |of )?(?P<skill>[a-z]+)|(?:level of )?(?P<skill>[a-z]+) (?:language )?(?:proficiency|fluency|skills?|level)(?: level)?|level of (?P<skill>[a-z]+)|(?:level of )?(?:proficiency|fluency|skill level) (?:in|of) (?P<skill>[a-z]+)(?: language)?|language (?:skills?|proficiency|level)(?: in)? (?P<skill>[a-z]+)"),
                         ("sentence", r"(?:please |how (?:would|do) you )?rate your (?:level of )?(?P<skill>[a-z]+) (?:language )?(?:proficiency|skills?)|how (?:fluent|proficient) are you in (?P<skill>[a-z]+)|how (?:well|good|fluently) (?:do|can) you (?:speak|know|use|write|understand) (?P<skill>[a-z]+)|how good is your (?:(?:spoken|written) )?(?P<skill>[a-z]+)"), slots=("skill",)),
    "speaks": _r("yesno", "languages", ("sentence", r"(?:do|can) you speak (?P<skill>[a-z]+)"), slots=("skill",)),
    # ---- the application
    "hear": _r("choice", "how_did_you_hear", ("sentence", rf"(?:how|where) did you (?:(?:first|originally) )?(?:hear|find out|learn|come to know|get to know|find)(?: (?:about|of))? (?:{_THIS_JOB}|us)"), ("noun", r"(?:application|job|referral) source")),
    "cover": _r("prose", "cover_note", ("noun", r"cover(?:ing)? (?:letter|note)(?: text)?")),
}
_SKILL_TOPICS = {"skill_years": ("number", "years"), "skill_presence": ("yesno", ""), "skill_threshold": ("yesno", "")}
TOPICS: dict[str, Topic] = {name: Topic("|".join(x for _, x in r.phrases), _NOW + _IF_HIRED + _TAIL, (r.wants,), r.unit, r.fact, r.slots) for name, r in _RULES.items()}
TOPICS |= {name: Topic("", "", (wants,), unit, "skill_years", ("skill", "limit")) for name, (wants, unit) in _SKILL_TOPICS.items()}

QUICK_LABELS: dict[str, tuple[str, ...]] = {
    "name": ("Name", "Full name", "Your name", "Your full name", "Candidate name", "Applicant name", "Legal name", "Full legal name", "Name (as per Aadhaar)"),
    "first": ("First name", "Given name", "Legal first name"), "last": ("Last name", "Surname", "Family name", "Legal last name"),
    "email": ("Email", "Email address", "E-mail", "Email ID", "Your email", "Personal email"),
    "phone": ("Phone", "Phone number", "Mobile", "Mobile number", "Contact number", "Mobile no.", "Phone no."),
    "linkedin": ("LinkedIn", "LinkedIn URL", "LinkedIn profile", "LinkedIn profile URL", "LinkedIn link"),
    "github": ("GitHub", "GitHub URL", "GitHub profile", "GitHub link"), "portfolio": ("Portfolio", "Portfolio URL", "Website", "Personal website", "Portfolio link"),
    "city": ("City", "Current city", "Current location", "Location", "Location (City)", "Where are you currently based?", "Where are you based?", "Which city do you live in?"),
    "state": ("State", "Province", "State / Province", "State/Province"), "country": ("Country", "Country of residence", "Current country", "Country/Region"),
    "postal_code": ("Postal code", "Zip code", "Pin code", "Pincode", "Zip", "Zip / Postal code"),
    "company": ("Current company", "Current employer", "Current company name", "Current organization", "Present company", "Name of your current company", "Company name"),
    "title": ("Current title", "Current job title", "Current designation", "Designation", "Job title", "Current role", "Current position"),
    "years": ("Total experience", "Total work experience", "Total experience in years", "Total years of experience", "Years of experience", "Overall experience",
              "How many years of experience do you have?", "Total experience (in years)", "How many years of total experience do you have?"),
    "notice": ("Notice period", "Notice period (in days)", "Notice period in days", "What is your notice period?", "Current notice period", "Official notice period"),
    "join_in": ("How soon can you join?", "How soon can you join us?", "How soon can you start?"), "start": ("Earliest start date", "When can you start?", "When can you join?", "Available from"),
    "current_ctc": ("Current CTC", "Current salary", "Current CTC (LPA)", "Current CTC in lakhs", "Current annual CTC", "Current CTC (INR)", "Present salary"),
    "expected_ctc": ("Expected CTC", "Expected salary", "Expected CTC (LPA)", "Expected CTC in lakhs", "Expected annual CTC", "Expected CTC (INR)", "Salary expectations", "Desired salary"),
    "relocate": ("Are you willing to relocate?", "Willing to relocate", "Willing to relocate?", "Are you open to relocation?", "Would you be willing to relocate?"),
    "work_auth": ("Are you legally authorized to work in India?", "Are you authorized to work in India?"),
    "sponsorship": ("Do you require visa sponsorship?", "Will you now or in the future require visa sponsorship?"),
    "adult": ("Are you at least 18 years old?", "Are you 18 years of age or older?", "Are you over 18?"),
    "degree": ("Degree",), "degree_level": ("Highest qualification", "Highest level of education", "Education level", "Highest degree"),
    "university": ("University", "College", "University name", "College name", "College/University"), "branch": ("Branch", "Specialization", "Major", "Field of study"),
    "grad_year": ("Graduation year", "Year of graduation", "Year of passing", "Passing year"), "gpa": ("CGPA", "GPA"),
    "preferred_locations": ("Preferred location", "Preferred work location", "Preferred locations"), "gender": ("Gender",), "nationality": ("Nationality",),
    "passport": ("Do you have a valid passport?",), "languages": ("Languages known", "Languages spoken", "Languages"),
}


@lru_cache(maxsize=1)
def _patterns() -> list:
    out = []
    for topic, rule in _RULES.items():
        for frame, phrase in rule.phrases:
            for form in _FRAMES[frame]:
                # One group name may stand in several alternatives; only one of them can match.
                for alternative in _alternatives(phrase):
                    out.append((topic, re.compile(form.replace("{x}", f"(?:{alternative})") + _TAIL)))
    return out


def _alternatives(phrase: str) -> list[str]:
    """The top-level alternatives of a pattern, so that each may use the same group names."""
    if not re.search(r"\(\?P<", phrase):
        return [phrase]
    parts, depth, start, i = [], 0, 0, 0
    while i < len(phrase):
        c = phrase[i]
        if c == "\\":
            i += 1
        elif c in "()":
            depth += 1 if c == "(" else -1
        elif c == "|" and not depth:
            parts.append(phrase[start:i])
            start = i + 1
        i += 1
    return [*parts, phrase[start:]]


# ------------------------------------------------------------------------------------------------ places
CITY_COUNTRY, _CITY_ALIAS, _HOME_STATES = locale_options.CITY_COUNTRY, locale_options.CITY_ALIAS, locale_options.HOME_STATES
_THE_JOB = r"(?:this|the|our) (?:job|role|position|office|vacancy|opening|opportunity|posting|advert(?:isement)?)"
_PLACED = r"(?:located|based|posted|advertised|listed|published|offered)"
_JOB_PLACE = re.compile(r"(?:this|the|that) (?:location|city|job location|job 's location|office|office location|place of work|role|position|job|country)|your office|your location|our office|our location|"
                        rf"(?:the )?(?:country|location|city) (?:(?:where|in which|that) )?{_THE_JOB} (?:is|was|will be)(?: being)? {_PLACED}(?: (?:in|for))?|(?:the )?(?:country|location|city) of {_THE_JOB}")


def _city(text) -> str:
    folded = _fold(text)
    return _CITY_ALIAS.get(folded) or CITY_FORMS.get(folded, folded).casefold()


def _iso(text, bare_us: bool = True) -> str:
    """ISO code of a text that is one country name and nothing else, else ''."""
    text = re.sub(r"^the\s+", "", clean(text), flags=re.I).replace(".", "").strip()
    if _fold(text) in ("us", "uk", "usa", "uae") and bare_us:
        return {"us": "US", "usa": "US", "uk": "GB", "uae": "AE"}[_fold(text)]
    return locale_options._country(text) or ""


# States and provinces: a two-letter one is often a country code as well ("Gary, IN" is in Indiana, "Cambridge, MA" is not in Morocco).
_STATE_NAMES = {**dict.fromkeys("alabama alaska arizona arkansas california colorado connecticut delaware florida hawaii idaho illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri "
                                "montana nebraska nevada ohio oklahoma oregon pennsylvania tennessee texas utah vermont virginia washington wisconsin wyoming".split(), "US"),
                **dict.fromkeys(("new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "rhode island", "south carolina", "south dakota", "west virginia", "district of columbia"), "US"),
                **dict.fromkeys(("alberta", "british columbia", "manitoba", "new brunswick", "newfoundland", "newfoundland and labrador", "nova scotia", "ontario", "prince edward island", "quebec", "saskatchewan", "yukon", "nunavut"), "CA")}
_STATE_CODES = {**dict.fromkeys("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split(), "US"),
                **dict.fromkeys("AB BC MB NB NL NS NT NU ON PE QC SK YT".split(), "CA")}

_HOME_STATE_CODES = frozenset("AP AR AS BR CG CT DL GA GJ HR HP JK JH KA KL LA MP MH MN ML MZ NL OD OR PB RJ SK TN TG TS TR UK UP UT WB".split())


def _town(words: list, i: int, size: int) -> bool:
    """The country name is only a part of the name of a place: "New Mexico", "New Jersey", "Jamaica Plain"."""
    after = _fold(words[i + size]) if i + size < len(words) else ""
    return i > 0 and _fold(words[i - 1]) == "new" or after in ("plain", "plains", "grove", "heights", "beach", "springs", "falls", "county", "township") or after == "city" and _fold(words[i]) == "jersey"


def _countries_and_rest(text) -> tuple[set, list]:
    """Every country a profile text or a job location names, and the words that are no part of a name."""
    words = re.findall(r"[^\W\d_]+(?:\.[^\W\d_]\.?)*|\d+", clean(text))
    found, rest, i = set(), [], 0
    while i < len(words):
        for size in range(min(4, len(words) - i), 0, -1):
            name = " ".join(words[i:i + size])
            if (size > 1 or len(name) > 3 or name.isupper()) and (iso := _iso(name)) and not _town(words, i, size):
                found.add(iso)
                i += size - 1
                break
        else:
            rest.append(_fold(words[i]))
        i += 1
    return found, rest


def _countries_in(text) -> set:
    return _countries_and_rest(text)[0]


_PLACE_BREAK = re.compile(r"\s*[/;|+&\n\r\u2022\u00b7]\s*|\s+(?:or|and)\s+")
# Towns that carry the name of a country ("Lebanon, NH, USA"), and big cities with a namesake abroad ("Hyderabad, Pakistan").
_TOWN_NAMES = frozenset("lebanon peru cuba mexico jamaica poland holland norway sweden denmark china belgium wales scotland ireland jordan chile brazil panama egypt palestine greece italy angola malta monaco cyprus".split())
_NAMESAKES = {"hyderabad": {"PK"}, "london": {"CA"}, "birmingham": {"US"}, "manchester": {"US"}, "san jose": {"CR"}}
# Wider than one country. "APAC, India" is India; India is no part of these, so beside it they are another place.
_NOT_AROUND_INDIA = re.compile(r"(?:the )?(?:europe|eu|european union|emea|eea|dach|nordics?|benelux|americas?|north america|south america|latin america|latam|africa|middle east|gcc|worldwide|world wide|global|globally|anywhere|international|multiple countries)")


def _job_countries(job: dict) -> set:
    """ISO codes of the countries a job can be done in; empty when the posting leaves one of its places open."""
    if stated := _countries_in(job.get("country")):
        return stated
    found, wide = set(), False
    for place in _PLACE_BREAK.split(str(job.get("location") or "")):
        place = re.sub(r"\b(?:fully|100%|remote|hybrid|on-?site|wfh|only)\b", " ", place, flags=re.I)
        parts = [p.strip() for p in re.split(r"[,():\u2013\u2014-]", place) if _city(p)]
        if not parts:
            continue  # "Remote / Pune": the other place decides
        if any(_NOT_AROUND_INDIA.fullmatch(_fold(p)) for p in parts):
            wide, parts = True, [p for p in parts if not _NOT_AROUND_INDIA.fullmatch(_fold(p))]
            if not parts:
                continue
        named = _countries_of(parts)
        if not named or "" in named:
            return set()  # an unknown place, or "London, Ontario"
        found |= named
    return set() if wide and "IN" in found else found


def _state_of(part: str) -> str:
    """The country of a part that may be a state or a province, else ''. Georgia is both a state and a country."""
    return _STATE_CODES.get(part) or _STATE_NAMES.get(_fold(part)) or ("US" if _fold(part) == "georgia" else "")


def _home_of(part: str) -> str:
    return CITY_COUNTRY.get(_city(part)) or ("IN" if _city(part) in _HOME_STATES else "")


def _is_code(part: str) -> bool:
    return len(part) == 2 and part.isupper() and part not in ("US", "UK")


def _state_in(part: str, before: str, country: str) -> bool:
    """Is this part a state of the country that follows it? "TN, India", "Gary, IN, USA", "Milan, MI, Italy"; not "Pune, IN, USA"."""
    if _is_code(part) and before and _iso(part) and _home_of(before) == _iso(part) or part == "IN" and not before:
        return False
    if country == "IN":
        return part in _HOME_STATE_CODES or _home_of(part) == "IN" or _is_code(part) and _home_of(before) == "IN"
    if _state_of(part) == country:
        return True
    return _is_code(part) and country not in ("", "US", "CA") and not (_state_of(part) and _home_of(before) == _state_of(part))


def _places(parts: list) -> list[list]:
    """"Berlin, Germany, Pune, India" is a list of two places: one ends at its country, or at a state no country follows."""
    out, place = [], []
    for i, part in enumerate(parts):
        after = parts[i + 1] if i + 1 < len(parts) else ""
        place.append(part)
        if not after:
            break
        before = place[-2] if len(place) > 1 else ""
        code_next = _is_code(after) and bool(_state_of(after))
        if _state_in(part, before, _iso(after)) and _iso(after):
            continue
        if _state_of(part) or _is_code(part):
            ends = not code_next  # "Ontario, CA" and "New York, NY" are one place
        else:
            ends = bool(_iso(part)) and not (code_next and _fold(part) in _TOWN_NAMES)
        if ends:
            out.append(place)
            place = []
    return [*out, place] if place else out


def _countries_of(parts: list) -> set:
    """The countries that a list of places names; empty when one of them contradicts itself or says too little."""
    places = _places(parts)
    found = [_countries_of_place(p) for p in places]
    if len(found) > 1 and "" in found[-1] and found[-1] == {_home_of(p) for p in places[-1]}:
        found[-1] = found[-1] - {""} or set(found[0])  # "India, Hinjewadi": a place nobody knows, after its country
    return set() if any(not f or "" in f for f in found) else set().union(*found)


def _countries_of_place(parts: list) -> set:
    last, before = parts[-1], parts[:-1]
    if own := _state_of(last):
        code = _iso(last)
        if not before:
            return {code or own} if last in _STATE_CODES or not code else set()  # "IN" alone is the country
        homes = {h for p in before if (h := _iso(p) if len(p) > 2 else "") or (h := _home_of(p))}
        if len(homes) > 1:
            return set()  # "Pune, Austin, TX"
        home = homes.pop() if homes else ""
        if home == "IN" and last in _HOME_STATE_CODES:  # "Chennai, TN"
            return {"IN"}
        if code:  # "Pune, IN" and "San Francisco, CA" are certain, "Gary, IN" and "Dublin, CA" are not
            return {code} if code == home else {own} if home == own else set()
        if home:
            return {own} if home == own else set()  # "London, Ontario"
        return {own} if _fold(last) in _STATE_NAMES else set()
    end = _iso(last)
    if not end:
        named = set().union(*(_countries_in(p) for p in parts))
        homes = {_home_of(p) for p in parts}
        return named | homes - {""} if named else homes
    named = {end}
    for i, part in enumerate(before):
        after = parts[i + 1]
        if _state_in(part, parts[i - 1] if i else "", end) or i + 1 < len(before) and _state_in(after, part, end):
            continue  # "Lebanon, NH, USA" is a town, "Pune, MH, India" and "Gary, IN, USA" have a state in the middle
        home = _home_of(part)
        named |= _countries_in(part) or ({home} if home and end not in _NAMESAKES.get(_city(part), ()) else set())
    return named


def _job_country(job: dict) -> str:
    """The one country a job is in, else ''."""
    found = _job_countries(job)
    return next(iter(found)) if len(found) == 1 else ""


# ------------------------------------------------------------------------------------------------ reading one clause
_LANGUAGES = {n.casefold() for n in LANGUAGE_NAMES} | qc._LANGUAGE_WORDS
_NOT_A_SKILL = re.compile(r"\b(?:in|at|for|as|with|from|during|since|before|after|until|without|than|per|if|unless|other|own|both|need|require|how|many|your|our|this|the|to|you|not)\b")


class _Reading(NamedTuple):
    topic: str
    scope: Scope = Scope()
    unit: str = ""
    wants: str = ""
    rest: tuple = ()


def _known_skill(name: str) -> bool:
    """The name of a tool or technology in the project's own vocabulary."""
    return name in SKILLS or name in ALIASES or name in ALIASES.values()


def _skill_reading(text: str) -> _Reading | None:
    """Amounts of and yes/no about experience with named skills. text keeps its slashes and brackets."""
    text = clean(_MARKS.sub(" ", text))
    text = re.sub(r"^(?:are|is) (?:you|the candidate) (?:proficient|experienced|skilled|familiar) (?:in|with|at) ", "Do you have experience with ", text, flags=re.I)

    text = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)(?= (?:years?|yrs?|months?)\b)", lambda m: _NUMBER_WORDS[m[1].lower()], text, flags=re.I)
    text = re.sub(r"\bminimum(?: of)? (?=\d+(?:\.\d+)? ?(?:years?|yrs?)\b)", "at least ", re.sub(r"\ba minimum of\b", "at least", text, flags=re.I), flags=re.I)
    text = re.sub(r"\bhands[- ]on (?=\S)", "", text, flags=re.I)
    text = re.sub(r"^(?:(?:relevant|total|professional|practical) )+(?=experience (?:with|using) )", "", text, flags=re.I)
    text = re.sub(r"\b((?:number|no\.?) of years) (?:of )?working (?=(?:with|on|in) )", r"\1 of experience ", text, flags=re.I)
    text = re.sub(r"^([^:?.]{1,40}): (how many (?:years|months) of experience do you have)\b", r"\2 with \1", text, flags=re.I)
    text = re.sub(r"^i have (?=at least |a minimum of |more than |over |\d)", "do you have ", text, flags=re.I)

    named = re.fullmatch(r"(do you have (?:at least |more than |over )?\d+(?:\.\d+)? ?\+? ?(?:years?|yrs?)) (?:of )?(.{1,40}?) experience\s*[?*]*", text, re.I)
    if named and _known_skill(_fold(named[2])) and not _FIELDS.search(_fold(named[2])):
        text = f"{named[1]} of experience with {named[2]}"  # "more than 5 years of AWS experience"

    # "(AKS preferred)" is dropped by screening_answers; that is right only when it names a skill and nothing else.
    note = re.search(r"\(([^()]*?)\s*\b(?:is )?(?:preferred|optional|nice to have|a plus)\)", text, re.I)

    def reading(topic, skills, limit="", unit=""):
        if note and not all(_known_skill(w) for w in _fold(note[1]).split()):
            return _Reading(topic, rest=tuple(_fold(note[1]).split()))
        for skill in skills:
            if (m := _NOT_A_SKILL.search(skill)) or _iso(skill) or _city(skill) in CITY_COUNTRY or skill in _HOME_STATES:
                return _Reading(topic, Scope(place="" if m else skill), rest=tuple(skill.split()))
        return _Reading(topic, Scope(skill=", ".join(skills), limit=limit), unit)
    if total := total_threshold(text):
        return _Reading("years", Scope(limit=f"{'>' if total[1] else '>='}{total[0]:g} years"), "years", "yesno")
    if month := month_skill(text):
        return reading("skill_years", (month,), "all", "months")
    amount = experience_skills(text)
    if amount:
        return reading("skill_years", amount, "all", "years")
    threshold = skill_threshold(text)
    if threshold and threshold[0] and threshold[1]:
        return reading("skill_threshold", (threshold[0],), f"{'>' if threshold[2] else '>='}{threshold[1]:g} years")
    presence = skill_presence(text)
    if presence:
        return reading("skill_presence", presence["skills"], "strong" if presence["strong"] else "any" if presence["any_of"] else "all")
    return None


def _money_unit(plain: str) -> tuple[str, str, bool]:
    """(unit, currency, clear) of a pay question. clear is False when two units or two currencies are named."""
    has = lambda words: bool(re.search(rf"(?:^|\s)(?:{words})(?=\s|$)", plain))
    foreign = has(_FOREIGN_MONEY)
    lakh, thousand, crore = has("lpa|lakhs?|lacs?"), has("thousands?|k"), has("crores?")
    home = lakh or crore or has("inr|rs|rupees?|\u20b9")
    month, year = has("month|monthly|pm"), has("annum|annually|annual|yearly|year|pa|lpa")
    unit = "lakh" if lakh else "thousand INR" if thousand else "crore" if crore else "INR"
    scales = lakh + thousand + crore
    clear = not (month and year) and scales < 2 and not (month and scales) and not (foreign and home)
    currency = "foreign" if foreign else "INR" if home else "ctc" if has("ctc") else ""
    return unit if scales else "INR/month" if month else "INR/year", currency, clear


@lru_cache(maxsize=16384)
def _readings(plain: str) -> tuple:
    found = []
    for topic, rx in _patterns():
        m = rx.fullmatch(plain)
        if m and not any(t == topic for t, _ in found):
            found.append((topic, tuple((k, v.strip()) for k, v in m.groupdict().items() if v)))
    return tuple(found)


def _slots(topic: str, groups: dict, plain: str, english: str, job: dict) -> _Reading:
    """Check what stands in the open places of a pattern. A text there that is no place, language or employer is a rest."""
    rule = _RULES[topic]
    unit, wants, scope, rest = rule.unit, rule.wants, Scope(), []
    company = _fold(job.get("company"))
    if named := groups.get("unit"):
        unit = "%" if named == "percentage" else "years+months" if " and " in named else named.rstrip("s") + "s"
        scope = replace(scope, limit="unit")
    if rule.wants == "money":
        unit, currency, clear = _money_unit(plain)
        if not clear:
            rest += ["unit"]
        scope = replace(scope, currency=currency)
    if topic == "phone" and (groups.get("national") or re.search(r"10 digits?|without country code", plain)):
        unit = "national"
    if topic == "adult":
        scope = replace(scope, limit=">=18 years")
    if topic == "relevant_years":
        scope = replace(scope, limit="relevant")
    if topic == "years" and "span" in groups and "unit" not in groups and not re.search(r"\b(?:total|overall)\b", groups["span"]):
        rest += groups["span"].split()  # a bare "Experience" may want a number or a story
    if groups.get("it"):
        scope = replace(scope, skill="it")
    if topic not in _PAST_IS_FINE and re.search(r"\b(?:was|were)\b", plain):
        rest.append("was")  # "What was your job title?" is about an earlier time
    if topic in _ALSO_OF_THE_JOB and re.match(r"(?:what|which|who|where) (?:is|are) the ", plain) and not re.search(r"\b(?:current|present|your|you|candidate|applicant)\b", plain):
        rest.append("the")  # "What is the start date?" may be about the job
    if topic == "has_notice" and plain.endswith(" available"):
        rest.append("available")
    if topic == "notice_limit":
        sign = {"more than": ">", "over": ">", "longer than": ">", "less than": "<", "under": "<", "at least": ">=", "more": ">="}.get(groups["sign"], "<=")
        scope = replace(scope, limit=sign + groups["limit"])
    if topic in ("join_within", "travel_ok", "work_mode_ok", "work_mode_wish", "has_degree", "gpa") and groups.get("limit"):
        limit = groups["limit"]
        limit = {"join_within": f"<={limit}", "travel_ok": f"<={limit} %", "gpa": limit}.get(topic) or (limit if topic == "has_degree" else _mode(limit))
        scope = replace(scope, limit=limit)
    if topic == "has_degree" and plain.startswith("have you "):
        scope = replace(scope, period="completed")
    if topic == "university" and "grad" in groups:
        scope = replace(scope, limit="bachelor")  # in India "graduation" is the first degree
    if days := groups.get("days"):  # five days a week are onsite; fewer are what the profile does not say
        scope = replace(scope, limit="onsite", period=f"{days} days a week")
    if topic == "government_id":
        scope = replace(scope, limit=next(k for k, rx in _DOCUMENTS.items() if re.match(rf"(?:{rx})(?= number$)", groups["document"] + " number")))
    if place := groups.get("place"):
        if not _JOB_PLACE.fullmatch(place):
            place = re.sub(r"^(?:our|the) (.+?)(?: (?:office|location|branch))$", r"\1", place)
        if (m := re.fullmatch(r"([^,]+) , (.+)", place)) and (iso := CITY_COUNTRY.get(_city(m[1]))) and all(_iso(p) == iso or iso == "IN" and p in _HOME_STATES for p in m[2].split(" , ")):
            place = m[1]  # "Pune, Maharashtra", not "Pune, Texas"
        original = re.search(re.escape(place).replace(r"\ ", r"[\s,.-]+"), english, re.I)
        known = _city(place) in CITY_COUNTRY or place in _HOME_STATES or _iso(place) or _fold(place) in _fold(job.get("location")).split(" , ")
        name = original and all(w[:1].isupper() for w in re.findall(r"[^\W\d_]+", original[0])) and len(place.split()) <= 3
        if _JOB_PLACE.fullmatch(place) or topic == "relocate" and re.fullmatch(_THIS_JOB, place):
            scope = replace(scope, place="@job")
        elif known or name:
            scope = replace(scope, place=place)
        else:
            rest += place.split()
    if country := groups.get("country"):
        if _JOB_PLACE.fullmatch(country):
            scope = replace(scope, country="@job")
        elif iso := _iso(country) or CITY_COUNTRY.get(_city(country), ""):
            scope = replace(scope, country=iso)
        else:
            rest += country.split()
    if nation := groups.get("nation"):
        if re.search(r"(?:an|ese|ish|ch|i)$", nation) and re.search(rf"\b{nation.capitalize()}\b", english):
            scope = replace(scope, country=nation)
        else:
            rest += [nation]
    if skill := groups.get("skill"):
        if skill in _LANGUAGES:
            scope = replace(scope, skill=skill)
        else:
            rest += [skill]
    if employer := groups.get("employer"):
        named = _fold(employer)
        original = re.search(re.escape(employer).replace(r"\ ", r"\s+"), english, re.I)
        if re.fullmatch(r"us|(?:our|this|the|your) (?:company|organi[sz]ation|firm)|here", employer) or company and named in (company, _company(company)) or named and set(named.split()) <= set(_company(company).split()):
            scope = replace(scope, employer="@job")
        elif groups.get("how") in ("for", "by", "of", "at") and original and all(w[:1].isupper() for w in re.findall(r"[^\W\d_]+", original[0])) and len(named.split()) <= 4:
            scope = replace(scope, employer=named)
        else:
            rest += employer.split()
    return _Reading(topic, scope, unit, wants, tuple(rest))


_PAST_IS_FINE = {"prev_employee", "last_day", "hear", "degree", "degree_level", "branch", "university", "grad_year", "graduated", "gpa"}
_ALSO_OF_THE_JOB = {"company", "title", "city", "state", "country", "postal_code", "start", "work_mode", "name", "email", "phone"}
_MOVE_COSTS = r"(?:relocation|moving) (?:assistance|support|costs?|expenses?|package|benefits?|allowance|reimbursement)"
_UNPAID = re.compile(rf"(?:^| )(?:(?:\.|,|note|please note|but|even|if|as|that) )*(?:without (?:any )?{_MOVE_COSTS}|(?:there is |we offer |we provide )?no {_MOVE_COSTS}(?: (?:is|are|will be))?(?: (?:provided|offered|paid|covered|available))?|"
                     rf"{_MOVE_COSTS} (?:is|are|will)(?: be)? not(?: be)? (?:provided|offered|paid|covered|available|reimbursed)|(?:we|the company) (?:do|does|will) not (?:pay|cover|provide|offer|reimburse) (?:for )?(?:any )?{_MOVE_COSTS})(?=$| )")
_BASED_IN = re.compile(rf"{_THIS_JOB} is (?:based|located) (?:in|at|out of) ([^.]+?) \. ")
_TAG = re.compile(r"\b(?:are|is|do|does|did|have|has|had|was|were|would|could|should|wo|ca)n ?['\u2019`\u00b4]?t (?:you|your)\b|\b(?:are|do|did|have|would|will|can|could) ?not you\b", re.I)
_SEPARATOR = re.compile(r" (?:and|/|,|\.|or)(?: (?:and|your))?(?: (?:also))? ")
_OF_ORG = {"name", "email", "phone", "portfolio", "linkedin", "github", "city", "state", "country", "postal_code", "start", "last_day", "years"}
_WHERE = r"(?:(?:current|present) )?(?:location|address|city|place of residence|residence)"


def _clause(plain: str, english: str, job: dict) -> list[_Reading]:
    """The readings of one clause: complete ones first; nothing when it is not understood."""
    found = [_slots(t, dict(g), plain, english, job) for t, g in _readings(plain)]
    complete = [r for r in found if not r.rest]
    if complete:
        return complete
    skill = _skill_reading(re.sub(r"\b(years|yrs)['\u2019] ", r"\1 of ", english))
    return [skill] if skill else found[:1]


def _one(readings: list) -> _Reading | None:
    return readings[0] if len(readings) == 1 and not readings[0].rest else None


def _split(plain: str, job: dict) -> list[_Reading] | None:
    """Several complete questions in one text, in the order asked. None when one of them is not understood."""
    listed = re.fullmatch(rf"{_WHERE} ((?:city|town|state|province|country|zip|pin code|postal code)(?: ?(?:,|/|and) ?(?:city|town|state|province|country|zip|pin code|postal code))+)", plain)
    if listed:
        plain = listed[1].replace(" ,", " ,")
    pieces = [p.strip() for p in _SEPARATOR.split(plain)]
    if not 2 <= len(pieces) <= 5 or not all(pieces):
        return None
    joined_by_or = " or " in plain
    tail = pieces[-1].split()
    head = re.match(rf"(?:{_POLITE})(?:what is |what are )?(?:your |the )?((?:current|expected|present|total|full|legal|preferred) )", plain)
    out = []
    for i, piece in enumerate(pieces):
        tries = [piece]
        if i < len(pieces) - 1:
            tries += [f"{piece} {' '.join(tail[-n:])}" for n in (1, 2) if len(tail) > n]  # "first and last name"
        if i and head:
            tries.append(head[1] + piece)                                                  # "current company and designation"
        reading = next((r for t in tries if (r := _one(_clause(t, t, job)))), None)
        if reading is None:
            return None
        if _RULES.get(reading.topic, _Rule("", "", ())).wants == "money":                  # one unit note covers all amounts
            unit, currency, clear = _money_unit(plain)
            if not clear:
                return None
            reading = reading._replace(unit=unit, scope=replace(reading.scope, currency=currency))
        if any(r.topic == reading.topic and r.scope.limit != reading.scope.limit for r in out) and reading.topic not in ALWAYS_ASKED:
            return None
        if reading.topic not in [r.topic for r in out] or reading.topic in ALWAYS_ASKED and reading not in out:
            out.append(reading)
    topics = [r.topic for r in out]
    if any(t in _OF_ORG for i, t in enumerate(topics) if set(topics[:i]) & {"company", "university", "title", "degree"}):
        return None  # "Company name and website", "University, city": the second part is about the organisation
    return None if joined_by_or and len(out) > 1 else out


_SMALL = frozenset("a an the your you my i me us we please kindly is are was be do does did of to in on at for it this that what which who , / .".split())


def _leftover(plain: str) -> tuple[str, tuple]:
    """The topic that leaves the fewest words of an incompletely understood text ('' on a tie), and those words."""
    best: dict[str, list] = {}
    for topic, rx in _namings():
        m = rx.search(plain)
        if not m or m.end() == len(plain) and m.lastgroup in ("place", "country", "employer"):
            continue  # an open slot swallowed everything
        rest = [w for w in (plain[:m.start()] + " " + plain[m.end():]).split() if w not in _SMALL]
        if topic not in best or len(rest) < len(best[topic]):
            best[topic] = rest
    words = [w for w in plain.split() if w not in ",/."]
    if not best:
        return "", tuple([w for w in words if w not in _SMALL] or words)
    least = min(len(r) for r in best.values())
    winners = [t for t, r in best.items() if len(r) == least]
    rest = best[winners[0]] if len(winners) == 1 else [w for w in words if w not in _SMALL]
    return winners[0] if len(winners) == 1 else "", tuple(rest or words)


@lru_cache(maxsize=1)
def _namings() -> list:
    """The naming phrases alone, to find what a text that was not understood completely is probably about."""
    return [(topic, re.compile(rf"(?<!\S)(?:{part})(?!\S)")) for topic, rule in _RULES.items() for _, phrase in rule.phrases for part in _alternatives(phrase)]


# ------------------------------------------------------------------------------------------------ shapes, people and sections
_TRAP = re.compile(r"\bleave (?:this|it|the)\b.*\b(?:blank|empty)\b|\bdo not (?:fill|complete|enter anything|write anything|answer this)\b|\bif you are (?:a )?human\b")
_AI = re.compile(r"\b(?:ignore|disregard|forget) (?:(?:all|any|the|your) )*(?:previous|prior|above|earlier)\b|\bsystem prompt\b|^system \b|"
                 r"\bif you are (?:an? )?(?:(?:large )?language model|ai|llm|bot|robot|assistant|chatbot)\b|^(?:note to )?(?:ai|llm|language model|chatbot|assistants?|bots?)\b(?: (?:applicants?|assistants?|agents?|models?))? (?:must|should|copy|write|answer|please)\b|\bnote to (?:ai|assistants?|bots?|models?)\b")
_INSTRUCTION = re.compile(r"\battention check\b|\bpaying attention\b|\b(?:select|choose|pick|mark|tick) (?:the )?(?:option|answer) (?:[a-e]|\d)\b|\b(?:type|write|enter|copy|select|choose) the (?:words?|phrase|characters?|letters?|digits|text)\b|"
                          r"^what is \d+ (?:\+|x|\*|-|plus|minus|times) \d+$|\bcaptcha\b")
_QUOTED_ORDER = re.compile(r"\b(?:choose|select|pick|type|write|enter|answer(?: with)?)\s+['\"\u2018\u201c][^'\"\u2019\u201d]{1,60}['\"\u2019\u201d]", re.I)
_PLACEHOLDER = re.compile(r"(?:please )?(?:select|choose|pick)(?: (?:an?|one|the|your))?(?: (?:option|value|answer|one|item))?(?: from the list)?|(?:please )?(?:type|enter|write)(?: (?:here|(?:an?|your|the) (?:value|answer|text|response)))|"
                          r"(?:your )?(?:answer|response)|no selection|search|n / a|none selected|start typing")
_CONSENT = re.compile(r"\b(?:i|we|you|and|hereby) (?:(?:hereby|also) )?(?:agree|consent|acknowledge|accept|authori[sz]e|certify|declare|undertake)\b|\b(?:consent|gdpr)\b|\bprivacy\b|\bterms (?:and|of)\b|\bdata protection\b|^(?:may|can) we (?:keep|store|contact|share|use)\b|\bprocess(?:ing)? (?:of )?my\b")
# "Would you accept a contract that has an end date?" asks what he wants; "Would you accept our terms?" is a consent.
_WOULD_TAKE = re.compile(r"^(?:would|could|will|can|do) you accept (?=(?:an?|any) (?:[^\W\d_]+ ){0,3}(?:contract|job|role|position|offer|shift|assignment|internship|salary)\b)")
_DEPENDENT = re.compile(r"^(?:if|in case) |\bif (?:yes|no|so|not|other|applicable|any)\b|^(?:please )?(?:specify|explain|elaborate|describe|(?:provide|give|add|enter) (?:(?:more|further|the|any) )*(?:details?|reasons?|information))$|^(?:other|others)(?: please)?(?: specify)?$|^details?$")
# "If you have worked abroad, please mention the countries" names its own condition and hangs on no other field.
_OWN_CONDITION = re.compile(r"^if (?:you (?:have |had )?)?(?:ever )?(?:worked|lived|studied|travelled|traveled|been) (?:on|in|to|at|with|for|abroad|outside)\b(?: \S+)* , (?:please |kindly )?(?:mention|list|state|specify|name|describe|give|share|provide) \S+ \S+")
# "Have you written code in any language? If yes, which one?" is complete before the "if".
_WITH_FOLLOW_UP = re.compile(rf"^((?:{_AUX}) you(?: \S+){{4,}}?) \. if (?:yes|so)\b.*$")
_EMPTY_WORDS = _SMALL | set("other others comments comment details detail specify explain provide give describe elaborate if yes no above below reason more further any additional information notes note remarks so not".split())
_PEOPLE = (r"references?|referees?|referrers?|referral|emergency|father|mother(?! tongue\b)|parents?|guardian|spouse|partner|wife|husband|brother|sister|sibling|child|children|dependents?|dependants?|relatives?|"
           r"nominee|next of kin|friend|colleague|managers?|supervisor|boss|recruiter|client|interviewer|employee 's|teammate")
_PERSON_IN_LABEL = re.compile(rf"\b(?:{_PEOPLE})\b(?: \d)?(?: 's)? (?:.*\b)?(?:names?|email|phone|mobile|number|company|employer|address|title|designation|relationship|visa|sponsorship|details)\b|"
                              rf"\b(?:name|email|phone|number|address|details|company|title) of (?:(?:your|the|a|any) )?(?:\w+ )?(?:{_PEOPLE}|employee)\b|\b(?:does|is|has|did) your (?:{_PEOPLE})\b")
_PAST = r"(?:previous|past|former|earlier|prior|second last|last)"
_PAST_IN_LABEL = re.compile(rf"\b{_PAST} (?:(?:job|work) )?(?:{_ORG}|employment|job|role|position|title|designation|salary|ctc)\b|\b(?:{_ORG}|employment|job|education|experience) (?:[2-9]|1\d)\b")
_SECTION_PAST = re.compile(rf"\b{_PAST} (?:\w+ )?(?:employ\w*|jobs?|work|compan\w*|organi\w*|experience|roles?|positions?|education)\b")
_SECTION_THING = re.compile(r"\b(?:employ\w*|work (?:history|experience)|professional experience|career history|experience|education\w*|academic\w*|qualifications?|school|college|universit\w*|certif\w*|projects?|publications?|"
                            r"awards?|training\w*|company|organi[sz]ation|bank|insurance|preferences?|preferred|desired|interview\w*|permanent|billing|visa|passport)\b")
_OWN_IN_SECTION = {  # what an entry of such a block may ask that is a stored fact of the candidate
    "work": {"company", "title"}, "education": {"university", "degree", "degree_level", "branch", "gpa", "grad_year"}}
_LOOSE_TOPICS = {"name", "first", "last", "email", "phone", "city", "state", "country", "postal_code", "portfolio", "start", "last_day", "company", "title", "university", "degree", "branch", "gpa", "grad_year", "reason_for_change", "skills"}
_COUNTERS = re.compile(r"(?:section|step|page|part|question|form)$")
_PROGRESS_WORD = (
    r"(?:step|page|part|section|question|item|stage|screen|phase|"
    r"schritt|seite|teil|frage|abschnitt|etappe|étape|etape|section|écran|"
    r"paso|etapa|página|pagina|sección|pregunta|passo|sezione|domanda|"
    r"stap|vraag|pagina|steg|sida|krok|strona|pytanie|lépés|oldal|"
    r"adım|sayfa|soru|pas|pagină|шаг|страница|вопрос|крок|сторінка|"
    r"ステップ|ページ|質問|단계|페이지|질문|चरण|पृष्ठ|प्रश्न|خطوة|صفحة|سؤال)"
)
_PROGRESS_SEP = r"(?:\s*/\s*|\s+(?:of|out of|von|sur|de|de la|di|van|av|af|z|ze|из|з|dari|su|w|in|จาก|của)\s+)"
_PROGRESS_HEADING_RX = re.compile(
    rf"^(?:{_PROGRESS_WORD}\s*[#:.]?\s*)?\d{{1,3}}{_PROGRESS_SEP}\d{{1,3}}$"
    r"|^第\s*\d{1,3}\s*[步页頁項项題题]\s*[，,/]\s*(?:共|총)?\s*\d{1,3}\s*[步页頁項项題题]?$",
    re.I,
)


def _is_progress_heading(text: str) -> bool:
    s = clean(text).strip(" ()[]{}-–—:|")
    return bool(s and _PROGRESS_HEADING_RX.fullmatch(s))
_AUTOCOMPLETE = {"name": "Full name", "given-name": "First name", "family-name": "Last name", "email": "Email", "tel": "Phone number", "tel-national": "Phone number", "tel-country-code": "Phone country code",
                 "postal-code": "Postal code", "country-name": "Country", "address-level1": "State", "address-level2": "City", "organization": "Current company", "organization-title": "Current job title"}


# A heading that says nothing about whose data stands below it. Any other heading costs a question, except where the block
# asks something only an applicant is asked.
_NEUTRAL = set("""a an the and or of for to in on at us we our me my i you your yourself about with this that is are be all some few bit more other additional basic general personal private contact candidate
    applicant application applications apply applying form profile detail details info information data identity section step page part question questions screening required mandatory optional quick
    short tell let s get started start welcome hello hi know know join joining team career careers job role position vacancy opening work professional current present address residence home social media link links online
    web where what who when summary overview eligibility availability notice period salary compensation pay ctc legal equal opportunity employment eeo voluntary self identification demographic please fill complete enter provide
    submit upload resume cv documents attachments basics residential account new first name names full email phone mobile telephone how can reach do""".split())
_JOB_WORDS = {"job", "role", "position", "vacancy", "opening", "work", "team", "notice", "account"}
_NEUTRAL_ELSEWHERE = re.compile(r"(?:(?:ihre|meine|votre|vos|mes|tus|sus|mis|i tuoi|i suoi|seus|je|uw|twoje) )?(?:pers[oö]nliche (?:daten|angaben|informationen)|kontakt(?:daten|informationen)?|allgemeine angaben|angaben zur person|"
                                r"(?:informations|donn[eé]es|coordonn[eé]es) personnelles|coordonn[eé]es|(?:datos|informaci[oó]n) personal(?:es)?|datos de contacto|dados pessoais|informa[cç][oõ]es pessoais|"
                                r"(?:dati|informazioni) personali|dati anagrafici|persoonlijke gegevens|persoonsgegevens|contactgegevens|dane osobowe|dane kontaktowe|dane personalne|व्यक्तिगत (?:जानकारी|विवरण)|संपर्क (?:जानकारी|विवरण)|" + "|".join(qc.data.OWN_HEADINGS.values()) + ")", re.I)
_APPLICANT_TOPICS = {"linkedin", "github", "notice", "join_in", "current_ctc", "expected_ctc", "gender", "nationality", "relocate", "skills", "years", "preferred_locations", "cover", "hear", "work_auth", "sponsorship"}
_RESUME = re.compile(r"\b(?:resume|cv|curriculum vitae|cover letter)\b")
_ENDS = re.compile(r"(?:end|ending|exit|leaving|relieving|completion)(?: (?:date|month|year))?|to|until|till|(?:to|until|till) (?:date|month|year)|date (?:to|until|ended|left|of leaving)")
_RELATION = re.compile(r"(?:what is )?(?:(?:your|the) )?relation(?:ship)?(?: (?:to|with) .+)?|how do you know .+")
_EMPLOYED = re.compile(r"are you (?:(?:currently|presently|now) )?(?:employed|working)(?: (?:currently|now))?")
_EXPERIENCE_WORDS = {"work", "professional", "employment", "experience", "career", "history", "total", "overall"}


# Boxes that stand in the block of a patient, an animal, a product or an order, and those of a table about other people.
_OF_A_THING = re.compile(r"\b(?:dos(?:age|e)|medicines?|medications?|drug|prescription|prescribed|diagnosis|symptoms?|patients?|pets?(?! projects?\b)|breed|animal|vaccin\w+|serial (?:number|no)|product|sku|warranty|quantity|purchase|invoice|order (?:number|no|id)|"
                         r"model (?:number|no)|asset|vehicle|registration plate|property|tenant|policy ?holder|booking|room type|ticket)\b")
_OF_SOMEBODY = re.compile(rf"\b(?:{_PEOPLE}|referr\w+|relation\w*|family|household|member|occupation|age|guests?|students?|class|grade|principal|visitors?|passengers?|beneficiar\w+|heir|witness|employee|customer|vendor|supplier|owner|tools?|"
                          r"skills?|technolog\w+|software|frameworks?|languages?|platform|proficiency|rating)\b")
# A question to the reader about himself. Only an application asks it, so the boxes beside it are the applicant's.
_ASKED_OF_HIM = re.compile(r"(?:why (?:do|did|are|would|should) (?:you|we)|(?:are|do|have|can|could|would|will) you|(?:please )?(?:tell us|describe|explain|share) .*\byou|what (?:interests|motivates|excites|attracts) you|(?:what|how) (?:are|do|would) you|(?:what (?:is|are) )?your)\b(?!.*\b(?:know|relat\w*|there|this person|him|her|them)\b)")
# "How many years of experience do you have working with AWS?" names what it asks about, so the boxes beside it are the applicant's.
# "How many years do you have?" does not: it may be a row about the tool whose name stands in the box beside it.
_YEARS_OF_HIS = re.compile(r"how many (?:years?|months?)\b(?=.*\b(?:do|have) you\b)(?!.*\b(?:it|this|that|these|those|them|know\w*|here|there)\b)"
                           r"(?:.*\bdo you have\b.*\b(?:with|in|using|on|as) \w+|(?: of)? (?!(?:(?:total|overall|relevant|work\w*|professional|industry|prior|previous|the|experience|do|have|you|of|full|time) ?)+\b(?:experience|do|have|$)).+ experience do you have)")
_OF_A_PERSON = {"first", "last"}
# A thing word in what an applicant did or knows ("Product knowledge", "Ticket size managed") names no thing on the form.
_WORK_WITH_A_THING = re.compile(r"\b(?:experience|expertise|knowledge|skills?|managed|handled|management|design|development|engineering|support|sales|marketing|portfolio)\b")
_KNOWN_FOR = re.compile(rf"\b(?:years?|months?|time|long|how) (?:\w+ ){{0,5}}?(?:known|acquainted)\b|^(?!.*\b(?:languages?|tools?|skills?|technolog\w+|software|frameworks?)\b).*\bknown$|\bpermission to (?:contact|call|reach)\b|^professional or personal\b|\b(?:this|that) your (?:{_PEOPLE})\b|\bknown (?:since|for|from|to you)\b|\bacquainted\b|\b(?:this|that|the|contact|reference) (?:person|individual)\b|\b(?:percentage|%|percent) (?:of )?share\b|\bshare (?:%|percent)")
_POINTS_AT = re.compile(r"\b(?:this|these) ((?:[^\W\d_]+ ?){1,4})")
_WHAT_AN_APPLICATION_IS_ABOUT = frozenset("""role roles position job jobs opportunity vacancy opening company organisation organization firm employer business enterprise startup institution team department application form page step section
    field question questionnaire questions site website portal posting advert advertisement ad listing location city country state region area place office shift shifts schedule timing time date day week month year stage moment point process interview industry sector
    domain profession career work working kind type information data statement declaration consent policy notice requirement requirements condition conditions terms salary range offer contract project program programme internship
    hours technologies technology tools skills languages platforms frameworks options statements benefits areas documents qualifications responsibilities duties tasks days times topics values policies locations roles""".split())
_NOT_A_NOUN = frozenset("""is are was were be been has have had will would can could may might do does did you your my our a an the in on at to for of from by with as if so before after correct true way""".split())
_PRONOUN = re.compile(r"\b(?:them|they|their|theirs|him|his|he|she|her|hers)\b")
_WHO_IS_MEANT = re.compile(rf"\b(?:(?:any|some|every)(?:one|body)|who|whom|whose|pronouns?|people|staff|team|family|children|customer|client|user|candidate|stakeholder|member|employee|{_PEOPLE}|(?!(?:this|was|does|has|always|business|address|status|years|days|months|weeks|hours|times|yes)\b)[^\W\d_]{{3,}}s)\b")
_IT = re.compile(r"(?:(?:when|where|why|how(?: \w+)?|what \w+) )?(?:is|was|does|did|has|can) it\b(?! (?:ok|okay|fine|alright|possible|true|correct|right|important|necessary|legal|acceptable)\b)")  # "Is it house-trained?"
_LEFT_OR_BOUGHT = re.compile(r"\b(?:leave|left|leaving|quit) (?:this|that) (?:company|organi[sz]ation|employer|firm|job|role|position|team)\b|\b(?:buy|bought|purchase\w*|acquire\w*|adopt\w*) (?:it|them)\b")


def _about_another(label: str) -> bool:
    """A neighbour that speaks of somebody or something the block is about and does not name it: "How do you know this person?",
    "Did you work together?", "Years known", "Do you take this medicine daily?". The boxes beside it are that person's or thing's."""
    if _KNOWN_FOR.search(label) or _LEFT_OR_BOUGHT.search(label) or re.search(r"\btogether\b(?! with\b)", label) and re.search(r"\byou\b", label):
        return True
    if any((said := m[1].split())[0] not in _NOT_A_NOUN and not set(said[:3]) & _WHAT_AN_APPLICATION_IS_ABOUT for m in _POINTS_AT.finditer(label)):
        return True
    if (_IT.match(label) or re.search(r"\bit$", label)) and not re.search(r"\byour?\b", label):
        return True
    said = _PRONOUN.search(label)
    if said and not _WHO_IS_MEANT.search(label[:said.start()]):
        return True
    if _WORK_WITH_A_THING.search(label):
        return False
    return bool(_OF_A_THING.search(label) and (not re.search(r"\byour?\b", label) or re.search(rf"{_OF_A_THING.pattern} 's\b", label)))


def _names_him(topic: str, plain: str, peers: list) -> bool:
    """The label itself says that it means the person who fills the form in: "Which city do you live in?", "Current company".
    "First name" says only that it means a person: enough beside "Team size", not beside a word nobody knows ("Landlord").
    A bare "Name", "Email" or "City" does not say it."""
    if topic in ("years", "relevant_years"):  # a row of a table asks "How many years do you have?" about its tool
        return bool(re.search(r"\b(?:total|overall)\b", plain))
    if re.search(r"\b(?:you|your|my|i|current|present|candidate|applicant)\b", plain):
        return True
    known = qc.data.WORDS | _SMALL
    return (topic in _OF_A_PERSON or topic == "name" and plain != "name") and all(w in known for p in peers for w in re.findall(r"[^\W\d_]+", p))


def _beside(label: str) -> str:
    """A neighbouring label in the form the patterns read, also when it stands there in another language."""
    label = without_counter(label)
    plain = _plain(label)
    if _readings(plain):
        return plain
    english, language, sure, _ = _english(clean(label), (), "")
    return _plain(english) if sure and language != "en" else plain


def _whose(topic: str, d: dict, section: str, entry: int, job: dict, plain: str = "") -> str:
    """Whose data a field is about, from the block around it: 'me' unless the block says otherwise."""
    peers = [_beside(p) for p in d.get("peers") or () if clean(p)]
    named = {r[0][0] for p in peers if len(r := _readings(p)) == 1}
    applicant = bool(named & _APPLICANT_TOPICS) or any(_RESUME.search(p) for p in peers)  # what only an applicant is asked
    loose = topic in _LOOSE_TOPICS
    now = bool(re.search(r"\b(?:current|present)\b", plain))
    if _NEUTRAL_ELSEWHERE.fullmatch(clean(section).strip(" :")):
        section = ""
    text = _plain(section)
    for whole in (_plain(job.get("title") or ""), _plain(job.get("company") or "")):  # the page heading "DevOps Manager" names the job, not a person
        if " " in whole:
            text = re.sub(rf"(?<!\S){re.escape(whole)}(?!\S)", " ", text)
    for word in _plain(f"{job.get('title') or ''} {job.get('company') or ''} {job.get('location') or ''}").split():
        if not _OF_SOMEBODY.fullmatch(word):  # "Emergency contact" on the form for an "Emergency Nurse" is still somebody else
            text = re.sub(rf"(?<!\S){re.escape(word)}(?!\S)", " ", text)
    text = " ".join(text.split())
    if re.search(rf"\b(?:{_PEOPLE})\b", text):
        return "other"
    if _SECTION_PAST.search(text):
        return "me_past"
    if entry > 1 and not _COUNTERS.search(text):
        return "me_past"
    words = [w for w in text.replace("'", " ").split() if re.search(r"[^\W\d]", w) and w not in _NEUTRAL]
    if topic in _ALSO_OF_THE_JOB and not re.search(r"\b(?:appl\w+|current|present|candidate|personal|your|my)\b", text):  # "Job details > Location" is where the job is
        words += [w for w in text.split() if w in _JOB_WORDS]
    kind = "education" if re.search(r"\b(?:educat|academ|qualif|school|colleg|universit)", text) else "work" if re.search(r"\b(?:employ|work|career|experience)", text) else ""
    if _SECTION_THING.search(text) and loose:
        both = kind == "education" and re.search(r"\b(?:employ|work|career|experience)", text)
        if topic not in _OWN_IN_SECTION.get(kind, set()) | (_OWN_IN_SECTION["work"] if both else set()):
            return "unknown"
        words = [w for w in words if not _SECTION_THING.search(w) and w not in _EXPERIENCE_WORDS]
    if topic in _OWN_IN_SECTION["education"]:
        words = [w for w in words if w not in ("graduation", "graduate", "highest", "latest")]
    if (parent := _plain(d.get("parent") or "")) and not _EMPLOYED.fullmatch(parent) and not _one(_clause(parent, clean(d.get("parent")), job)):
        return "unknown"  # nobody knows what this field belongs to
    beside = [p for p in peers if p != plain]
    if not applicant and (loose or topic in ("years", "relevant_years")) and any(_about_another(p) for p in peers if p != plain):
        return "unknown"  # a referee, a patient, a pet or a product has a name too
    if beside and not named and not applicant and not text and (loose or topic in ("years", "relevant_years")) and not (
            _names_him(topic, plain, peers) and (loose and re.search(r"\byour?\b", plain) or not any(_OF_SOMEBODY.search(p) for p in peers)) or any((_ASKED_OF_HIM.match(p) or _YEARS_OF_HIS.match(p)) and not re.search(rf"\b(?:{_PEOPLE})\b", p) for p in peers)):
        return "unknown"  # "Name" beside "Dosage" and "Frequency", "Years of experience" beside "Tool"
    if topic in ("years", "relevant_years"):  # the heading "Docker" or "Leadership experience" narrows the total
        words = [w for w in words if w not in _EXPERIENCE_WORDS and not re.match(r"educat|academ", w)]
        if words or clean(d.get("parent")):
            return "unknown"
    if topic == "languages" and [w for w in words if not w.startswith("language")]:
        return "unknown"  # "Technical skills > Languages"
    if topic in _OF_COUNTRY and (abroad := _countries_in(section)) and abroad != _job_countries(job):
        return "unknown"  # "Germany > Are you authorized to work?"
    if not loose:
        return "me"
    if (words and not applicant or clean(d.get("parent"))) and not now:
        return "unknown"
    # ---- no heading helps: the boxes beside this one tell what kind of block it is
    if any(_RELATION.fullmatch(p) for p in peers) and not (applicant and any(_PERSON_IN_LABEL.search(p) for p in peers)):
        return "unknown"
    dated = any(_ENDS.fullmatch(p) for p in peers)
    if dated and topic in ("start", "last_day", "reason_for_change"):
        return "unknown"
    if not applicant and not text and topic not in ("company", "title", "university", "degree", "branch", "gpa", "grad_year"):
        jobs, study = named & {"company", "title"}, named & {"university", "degree", "branch", "gpa", "grad_year"}
        if dated or not named & {"name", "first", "last", "email", "phone"} and (jobs or study):
            return "unknown"
    if topic == "university" and "school" in plain.split() and not re.search(r"\b(?:college|university|institut\w+)\b", plain) and kind != "education" and "name" in plain.split():
        return "unknown"  # "School name" is the secondary school on many forms
    if topic == "university" and "school" in plain.split() and any(re.search(r"\b(?:college|university|board)\b", p) for p in peers):
        return "unknown"  # beside a college box the school is the earlier one
    return "me"


_OF_COUNTRY = {"work_auth", "auth_no_sponsorship", "sponsorship", "relocate", "current_ctc", "expected_ctc", "min_ctc", "passport"}
_WHICH_ONE = re.compile(rf"(?:{_POLITE})(?!(?:we|this|it|used|please|e|for|include|including|number of|no of)\b)(?:(?:the|your|a|an) )?[^\W\d]+(?: [^\W\d]+)? (?:where|which|who|whose|that|you|of|for|at|from|in which|on which|to which)\b")
_NARROWS = re.compile(r"\b(?:only|not|without|exclude|omit|previous|past|former|other than)\b")
_BOX_UNIT = re.compile(r"(?:in )?(?:days?|weeks?|months?|years?|yrs?|percent)(?: only)?")
_MONEY_UNIT = re.compile(rf"(?:in )?{_MONEY_WORD}(?: (?:/ )?{_MONEY_WORD})*(?: only)?")
_HOW_TO_TYPE = re.compile(r"\b(?:digits?|numbers|numeric|numerals?|letters?|alphabets?|characters?|spaces?|symbols?|decimals?|commas?|format|country code|hyphens?|days|months|years|lakhs?|lpa|inr|rupees|words)\b")
# What helper text says without changing the question: how to type it, where the text comes from, what it is used for.
_HELPER_WORDS = _SMALL | set("""enter type write fill provide give add select choose pick start typing search click tap here below above list dropdown menu field box value use using only not without exclude omit digits digit numbers number numeric numerals
    letters letter characters character paste copy spaces space symbols decimals commas comma format hyphens words word max maximum up include including country area code with as per appears shown written exactly official government
    id passport aadhaar aadhar pan card document documents we our will ll may can contact call reach send receive confirmation updates update message sms notify about application applying job role recruitment team
    purposes purpose confidential shared used required optional mandatory valid correct accurate current currently present round nearest whole first last full name so by if any applicable na no one when after submitting
    s re ve or and email phone mobile address link url profile city state town days day months month years year lakhs lakh lpa inr rupees rs annum annual yearly monthly per total""".split())


# "linkedin.com/in/" printed before a box: the box takes only the rest of the address. The page reader has the same pattern.
ADDRESS_START = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}/(?:[\w.~-]+/)*@?|https?://(?:www\.)?", re.I)


def after_printed_start(start, value) -> str | None:
    """The part of an address that goes behind its printed start; None when the address begins in another way. A bare name stays."""
    def bare(text):
        return re.sub(r"^(?:https?://)?(?:www\.)?", "", clean(text), flags=re.I)
    begins, whole = bare(start), bare(value)
    if not begins and "." not in whole:
        return None  # "https://" stands there: a bare name behind it would be no address
    if whole.casefold().startswith(begins.casefold()):
        return whole[len(begins):].strip("/") or None
    return None if re.search(r"[/\s]|\w\.\w+$", whole) else whole


_VISAS = r"h ?1 ?b|h ?4|l ?1|o ?1|e ?3|f ?1|tn|opt|cpt|ead|stem opt|green card|visa|skilled worker|tier 2|blue card|employment pass"


_EXAMPLE_OF = re.compile(r"\(?(?:e\.? ?g\b\.?|examples?\b|for example\b|ex\b\.?|such as\b)[:,]? *(.+?)[ .)]*", re.I)
_NAMED_FREELY = {"company", "title", "university", "degree", "branch", "name", "first", "last"}
# "e.g. The Company You Apply To" is no name of a firm, "e.g. Mr" and "e.g. Acme Ltd" are no names of a person.
_NO_SAMPLE = re.compile(r"\b(?:you|your|we|our|last|past|apply|applying|applied|desired|target|dream|ideal|wanted|employers|companies)\b")
_NO_PERSON = re.compile(r"\b(?:inc|ltd|llc|llp|plc|gmbh|corp|corporation|pvt|limited|company|bank|university|college)\b|(?:\W*\b(?:mrs?|ms|mx|miss|dr|prof|sir)\b\W*)+")


def _sample(topic: str, text: str) -> bool:
    """A sample value of the kind this box takes: a number, an address of a site, a city beside "City", a name beside "Company"."""
    if topic in _NAMED_FREELY and (named := _EXAMPLE_OF.fullmatch(clean(text))):
        words, plain = re.findall(r"[^\W\d_][^\s,/&-]*", named[1]), _plain(named[1])
        if 0 < len(words) <= 8 and all(w[:1].isupper() or w in ("and", "or", "of", "the", "in", "for", "de", "von") for w in words) and not re.search(rf"\b(?:{_PEOPLE})\b", plain) \
                and not _NARROWS.search(plain) and not _NO_SAMPLE.search(plain) and not _readings(plain) \
                and not (topic in ("name", "first", "last") and (_NO_PERSON.fullmatch(plain) or re.search(_NO_PERSON.pattern.split("|(?:")[0], plain))):
            return True
    text = re.sub(r"^(?:e\.? ?g\.?|example|for example|ex\.?|such as|like)[:,]? ", "", text.strip(" ()."), flags=re.I)
    parts = [p for p in re.split(r"\s*(?:,|/|\band\b)\s*", text) if p]
    if not re.search(r"[^\W\d_]", text) or re.fullmatch(r"\S+[.@]\S+", text):
        return True
    if topic in ("city", "state", "country", "preferred_locations", "nationality"):
        return all(_city(p) in CITY_COUNTRY or _fold(p) in _HOME_STATES or _iso(p) for p in parts)
    if topic == "languages":
        return all(_fold(p) in _LANGUAGES for p in parts)
    if topic in ("sponsorship", "work_auth", "auth_no_sponsorship"):  # "(e.g. H-1B visa status, etc.)"
        return bool(re.search(_VISAS, _fold(text))) and not re.sub(rf"\b(?:{_VISAS}|visas?|status|sponsorship|work|employment|permits?|authorization|etc|or|and|the|a|an)\b", "", _fold(text)).strip()
    return topic in ("name", "first", "last") and set(_fold(text).split()) <= {"john", "jane", "doe", "smith"} or bool(interval(text))


# What the employer does with an answer. It says nothing about what is asked, unless it speaks of somebody else, of a condition or
# of another kind of the same thing ("your work email"). Every word of the purpose must be a known one: "for the company you want
# to join", "for students only" and "as your last working day" change the question.
_WE = r"(?:we|(?:the|our) (?:[^\W\d_]+ ){0,2}(?:team|recruiters?|company|employer|hr))"
_WHAT_FOR = re.compile(rf"{_WE} (?:(?:will|may|can|might|would|do|does|never|not|only|also|always|just) )*(?:(?:asks?|uses?|needs?|requires?|collects?|requests?|stores?|keeps?)(?: for)? (?:this|it|these|your (?:data|information|details|answers?))|"
                       r"share|sell|disclose|publish|spam|contact|call|reach|notify|send you|get in touch with you|reply)\b|"
                       r"(?:this|it|your|the|all) (?:[^\W\d_]+ ){0,2}(?:will|is|are|may|can) (?:(?:never|not|only|always|also|be|strictly) )*(?:shared|used|kept|stored|sold|disclosed|treated|published|processed|handled|confidential|private)\b|"
                       r"(?:this|it) (?:helps?|allows?|lets?|enables?) us\b")
_PURPOSE = frozenset("""we our us you your this it that these them the a an to for about of in with and or by as on at from be is are will may can not never only just any all also s
    data information details answer answers number email mail address phone mobile name link profile contact call reach send share sell disclose publish notify reply process store keep treat handle use used
    update updates message messages sms text confirm confirmation know see check review verify plan prepare arrange schedule start match improve understand complete consider assess create help speed up get back touch
    application applications job jobs role roles position positions opening openings opportunity opportunities vacancy vacancies interview interviews offer offers hiring recruiting recruitment selection purpose purposes decision stage step steps
    confidential confidentially private privately safe safely secure securely anonymous anonymously strictly third party parties anyone anybody else outside public website marketing advertising spam law laws policy policies privacy regulations gdpr team recruiter recruiters hr""".split())
_ANOTHER_KIND = re.compile(r"\b(?:work|office|company|business|school|college|university|institutional|official|personal|permanent|temporary|alternat\w+|secondary|second|other|another|home|birth|native) (?:e ?mail|phone|mobile|number|address|city|town|state|country|name|link|profile|company|employer|date)\b")
_WRITE = r"(?:enter|write|type|put|use|include|add|mention|give|provide|paste|prefix|start with)"
_NOT_HERE = re.compile(rf"(?:please )?(?:do not|never) {_WRITE} (.+)")
_LEGAL_NAME = re.compile(rf"(?:{_POLITE})(?:the |your |its )?(?=(?:[a-z]+ )*(?:legal|registered|official)\b)(?:(?:full|legal|registered|official|complete|exact) )+name(?: of (?:the|your) (?:{_ORG}|college|university))?")


def _says_nothing_new(topic: str, plain: str, yes_no: bool) -> bool:
    """A sentence that leaves the question as it is: what the answer is for, how a firm's name is written, what does not belong here."""
    if re.search(rf"\b(?:{_PEOPLE.replace('recruiter|', '')}|if|unless|except|instead|when|where|which|whose|previous|past|former)\b", plain) or _ANOTHER_KIND.search(plain):
        return False
    if (told := _WHAT_FOR.match(plain)) and all(w in _PURPOSE for w in re.findall(r"[^\W_]+", plain[told.end():])):
        return True
    if topic in ("company", "university") and _LEGAL_NAME.fullmatch(plain):
        return True
    other = not yes_no and _NOT_HERE.fullmatch(plain)
    if not other or "only" in plain.split():
        return False
    named = {t for t, rx in _namings() if rx.search(other[1])}  # a thing with another name, never a word nobody knows: "Do not enter Beta Corp"
    if topic == "name" and named & {"first", "middle", "last"}:
        return False  # "Name | Do not include your surname": a part of what the box takes otherwise
    return topic not in named and (bool(named) or bool(re.fullmatch(r"(?:(?:na|n ?/ ?a|nil|none|abbreviations?|initials|acronyms|short forms?|here|an?|or|and|any|in|this|box|field) ?)+", other[1])))


def _hint_disagrees(topic: str, label: str, hint: str, yes_no: bool, job: dict) -> bool:
    """The helper text asks something else than the label, narrows it, or says something nobody understood."""
    listed = [re.match(r"(\d{1,2})[.)]? [^\W\d_]", p) for p in re.split(r"\s\|\s", hint)]
    if len(listed) > 1 and all(listed) and [int(m[1]) for m in listed] == list(range(1, len(listed) + 1)) \
            and all(len(p.split()) <= 5 and not re.search(rf"\b(?:{_PEOPLE})\b|\b(?:give|write|enter|type|use|put|state|name|in|per)\b", _plain(p)) and not _NARROWS.search(_plain(p)) for p in re.split(r"\s\|\s", hint)):
        return False  # "1 Personal details | 2 Work details": the steps of the form
    for sentence in re.split(r"(?<=[.?!])(?<!\be\.g\.)(?<!\bE\.g\.)(?<!\b[Ee]x\.)\s+(?=[A-Z])|\n|\s\|\s", hint):
        plain = _plain(_FORMAT_RX.sub(" ", sentence))
        if not plain or _sample(topic, sentence) or _PLACEHOLDER.fullmatch(plain) or "?" not in sentence and _says_nothing_new(topic, plain, yes_no):
            continue
        plain = re.sub(r" today$", "", plain)
        if topic == "city":
            plain = re.sub(r"\btown\b", "city", plain)
        read = [r for r in _clause(plain, sentence, job) if not r.rest]
        several = [] if read else _split(plain, job) or []
        if topic == "university" and any(TOPICS[r.topic].fact != TOPICS[topic].fact for r in several):
            return True  # "University | University and degree" asks for two facts
        read = read or several
        if read:
            if not {TOPICS[r.topic].fact for r in read} & {TOPICS[topic].fact} or yes_no and topic not in {r.topic for r in read}:
                return True
            continue
        reach = topic in ("phone", "email") and re.match(r"we\b", plain) or re.search(r"\bwe can (?:reach|contact|call) you\b", plain)
        if any(w not in _HELPER_WORDS for w in plain.replace("'", " ").split() if re.search(r"[^\W\d]", w)):
            return True
        if yes_no and re.search(r"\b(?:if|only|not|no|yes|with|when|after)\b", plain):
            return True  # "Answer No if you can"
        if re.fullmatch(r"as (?:in|on|per|printed|shown|written|given|it appears|it is)(?: (?:in|on))?(?: (?:your|the|a))?(?: \w+)? (?:id|passport|card|document|aadhaar|pan)", plain):
            continue  # "Full name | as on your passport": how it is written
        if re.match(r"(?:of|at|from|during|before|after|since|until|by|in|with|as|on)\b", plain) and not _HOW_TO_TYPE.search(plain) and topic not in {r.topic for r in _clause(f"{label} {plain}", f"{label} {sentence}", job) if not r.rest}:
            return True  # "Start date | of your current role": it goes on with the label
        if not reach and (_WHICH_ONE.match(plain) or _NARROWS.search(plain) and not _HOW_TO_TYPE.search(plain)):
            return True  # "City where you took the exam"
    return False


def _wants(plain: str, options: list) -> str:
    texts = {_fold(o.get("text")) for o in options}
    if texts and {"yes", "no"} <= texts or not options and re.match(rf"{_AUX} (?:you|your|i|we|the)\b", plain):
        return "yesno"
    if options:
        return "choice"
    return next((w for rx, w in ((r"how (?:many|much)\b", "number"), (r"how long\b", "duration"), (r"when\b|(?:what|which) date\b", "date"), (r"rate\b", "rating")) if re.match(rx, plain)), "prose")


_ABOUT_THE_OFFICE = re.compile(r"(?:this|the) (?:position|role|job) is (?:based|located) (?:in|at|from) (?:our |the )?([a-z][a-z ]*?)(?: office)?(?: and requires? (?:employees|you|staff|candidates|presence) (?:to )?(?:work|be|working) (?:onsite|in the office|in person)(?: \d days (?:per|a|1|each|every) week)?)? \. (?=are you\b)")


def _english_half(question: str) -> str:
    """A question printed in an alphabet of its own and again in English is read in English. Each half must be one whole question:
    of "\u6771\u4eac\u3067\u50cd\u3051\u307e\u3059\u304b\uff1f Visa?" the two halves ask different things."""
    m = re.fullmatch(r"([^?\uff1f]*[^\x00-\u02af\u2000-\u206f?\uff1f][^?\uff1f]*[?\uff1f])\s*([A-Z][\x20-\x7e\u2019]+\?)\s*[*\u2731]*", question.strip())
    return m[2] if m and not re.search(r"[A-Za-z]{3}.*[A-Za-z]{3}.*[A-Za-z]{3}", m[1]) and len(m[2].split()) >= 5 and re.match(r"(?:Do|Did|Have|Had|Are|Were|Will|Would|Can|Could|What|Which|How|When|Where|Is) ", m[2]) else question


@qc.cached_reading(maxsize=8192)
def _english(question: str, options: tuple, company: str) -> tuple[str, str, bool, str]:
    """(English text, language, may it be used, category)"""
    question = _english_half(question)
    read = qc.canonical(question, options, {"company": company, "known": ()})
    sure = read.confidence >= qc.AUTO_USE or read.language in ("en", "und") and read.source in ("text", "none")
    return (read.text if read.confidence >= qc.AUTO_USE else question), read.language, sure, read.category


def understand(d: dict, job: dict | None = None) -> Asked:
    """Read one field. Everything that is not understood is in .rest."""
    job = job or {}
    at = split_label(d.get("label") or "")
    raw_section = str(d.get("section") or at["section"])
    if _is_progress_heading(raw_section):
        section, entry = "", 0
    else:
        section, entry = raw_section, int(d.get("entry") or at["entry"] or 0)
    if not entry and (m := re.search(r"(?:^|\D)([1-9]|1\d)$", clean(section))) and not _COUNTERS.search(clean(section)[:m.start(1)].strip(" .:#").casefold()):
        entry = int(m[1])  # "Employer 2"
    question, _, extra = at["question"].partition("|")
    question, hint = bare_label(question), " ".join(x for x in (extra.strip(), at["hint"], str(d.get("hint") or "")) if x)
    hint = " | ".join(x for x in (*re.findall(r"\(\s*((?:e\.? ?g|i\.? ?e|for example|such as|example)\b[^()]*)\)", question, re.I), hint) if x)
    tokens = str(d.get("autocomplete") or "").lower().split()
    if not question and tokens:
        question = _AUTOCOMPLETE.get(tokens[-1], "")
    options = [o for o in d.get("options") or [] if not _is_placeholder(o)]
    english, language, sure, category = _english(question, tuple(str(o.get("text") or "") for o in options), str(job.get("company") or ""))
    plain = _plain(english)
    parent = clean(d.get("parent"))
    asked = Asked(entry=entry, english=english)

    def result(**kw):
        out = replace(asked, **kw)
        if graduation_only(section, parent, hint):  # "Graduation > University"
            first = lambda a: replace(a, scope=replace(a.scope, limit="bachelor")) if a.topic == "university" else a
            out = replace(first(out), parts=tuple(first(p) for p in out.parts))
        loose = not stands_alone(out)
        block = " ".join(x for x in (_fold(section), str(entry) if entry > 1 else "", _fold(parent)) if x)
        return replace(out, context=block if block and (loose or out.subject != "me") else "")
    if d.get("trap") or _TRAP.search(plain):
        return result(shape="trap", rest=tuple(plain.split()))
    if not re.search(r"[^\W_]", question) or _PLACEHOLDER.fullmatch(plain):
        return result(shape="placeholder")
    if _AI.search(plain):
        return result(shape="ai_instruction", rest=tuple(plain.split()))
    if _INSTRUCTION.search(plain) or _QUOTED_ORDER.search(question):
        return result(shape="instruction", rest=tuple(plain.split()))
    if not sure:
        return result(negated=None, rest=tuple(plain.split()), wants=_wants(plain, options), shape="consent" if category == "consent" else "question")
    asks_yes_no = {"yes", "no"} <= {_fold(o.get("text")) for o in options}
    if asks_yes_no and (follow := re.search(r" \. if (yes|no|so|not)\b[ ,]*(.*)$", plain)):
        first = plain[:follow.start()]
        if re.match(rf"(?:{_POLITE})(?:{_AUX}) (?:you|i|we|your|the|it|this|that|he|she|they|an?|any|there|someone|anyone)\b|(?:whether|if) you\b|{_READY} (?:to|for)\b", follow[2]):
            # "Are you based in Mysuru? If not, are you willing to relocate?": the same Yes and No answer both, so both are read.
            both = _one(_clause(first, english, job)), _one(_clause(follow[2], english, job))
            if None in both or any((r.wants or _topic_wants(r.topic)) != "yesno" for r in both):
                return result(topic="", rest=tuple(plain.split()), wants="yesno", negated=negated(english), subject=_whose("name", d, section, entry, job))
            if both[1].topic == "relocate" and not both[1].scope.place and both[0].topic == "based_in":
                both = both[0], both[1]._replace(scope=replace(both[1].scope, place=both[0].scope.place))
            parts = tuple(replace(asked, topic=r.topic, scope=r.scope, wants="yesno", unit=r.unit, negated=False, subject=_whose(r.topic, d, section, entry, job, plain)) for r in both)
            return result(parts=parts, wants="yesno", negated=False, scope=Scope(limit="either" if follow[1] in ("no", "not") else "both"), subject=next((p.subject for p in parts if p.subject != "me"), "me"))
        plain = first  # the follow-up has a box of its own: "Do you need sponsorship? If yes, which visa?"
    if (told := _BASED_IN.match(plain)) and (moved := _one(_clause(plain[told.end():], english, job))) and moved.topic == "relocate" and not moved.scope.place:
        plain = re.sub(r"(relocat\w+)(?: for .+)?$", lambda m: f"{m[1]} to {told[1]}", plain[told.end():])  # "This role is based in Pune. Are you willing to relocate?"
    if (lead := _ABOUT_THE_OFFICE.match(plain)) and (home := _one(_clause(plain[lead.end():], english, job))) and home.topic == "based_in" and not home.rest and _city(home.scope.place) == _city(lead[1]):
        plain = plain[lead.end():]  # "This position is based in our Oslo office and requires ... . Are you located in Oslo?"
    unpaid = _UNPAID.sub(" ", plain)
    if unpaid != plain and (moved := _one(_clause(" ".join(unpaid.split()).strip(" ,."), english, job))) and moved.topic == "relocate":
        return result(topic="relocate", scope=replace(moved.scope, limit="costs not paid"), wants="yesno", subject=_whose("relocate", d, section, entry, job))
    if asks_yes_no and not any(not r.rest for r in _clause(plain, english, job)) and (full := _spoken_out(plain, english, job)):
        plain, english = full
    # "Not" is read by the topic itself first ("without sponsorship"), then as a turned-round question.
    readings, turned = _clause(plain, english, job), 0
    if not any(not r.rest for r in readings):
        positive, turned = _positive(plain)
        if turned:
            readings = _clause(positive, _positive(_loud(english))[0], job) or readings
            if not any(not r.rest for r in readings) and not re.search(_SEPARATOR, positive):
                turned = 0
        else:
            positive = plain
    else:
        positive = plain
    if turned and _TAG.search(english):
        turned = 2  # "Don't you have a passport?": people answer such a question both ways
    polarity = None if turned > 1 else bool(turned) or (not readings and negated(english))
    complete = [r for r in readings if not r.rest]
    if not complete:
        several = _split(positive, job)
        if several:
            if len(several) == 1:
                complete = several
            else:
                parts = tuple(replace(asked, topic=r.topic, scope=replace(r.scope, limit="", period="unit") if r.scope.limit == "unit" else r.scope, wants=r.wants or _topic_wants(r.topic), unit=r.unit, negated=polarity,
                                      subject=_whose(r.topic, d, section, entry, job, plain)) for r in several)
                return result(parts=parts, wants="yesno" if all(p.wants == "yesno" for p in parts) else "list", negated=polarity,
                              subject=next((p.subject for p in parts if p.subject != "me"), "me"))
    if len({r.topic for r in complete}) == 1:
        r = complete[0]
        topic, unit = r.topic, r.unit
        if topic == "name" and (plain == "name" or qc._label_key(question) in qc.data.BARE_NAMES):
            halves = {x[0][0] for p in d.get("peers") or () if len(x := _readings(_beside(p))) == 1} & {"first", "last"}
            if halves == {"last"}:
                topic = "first"  # "Name" beside a surname box
            elif halves == {"first"} and any(_english(clean(p), (), "")[1] in ("de", "fr", "nl", "es", "it", "pt") for p in d.get("peers") or ()):
                topic = "last"  # "Name" beside "Vorname"
            elif halves:
                return result(topic=topic, wants="name", rest=("name",))  # beside "First name" it may be the family name or the whole one
        wants = r.wants or _topic_wants(topic)
        beside = _plain(f"{d.get('unit') or ''} {hint}") if not (r.scope.limit == "unit" or wants == "money" and re.search(r"(?:^|\s)(?:lpa|lakhs?|lacs?|month\w*|thousands?|ann\w+)(?=\s|$)", plain)) else ""
        scope = replace(r.scope, limit="" if r.scope.limit == "unit" else r.scope.limit)
        if wants == "money" and beside:
            unit, currency, clear = _money_unit(f"{plain} {beside}")
            scope = replace(scope, currency=currency)
            if not clear:
                return result(topic=topic, wants=wants, rest=("unit",))
        elif topic in ("notice", "join_in", "years", "relevant_years", "skill_years") and (m := re.search(r"\b(day|week|month|year|yr)s?\b", beside)):
            unit, scope = {"yr": "years"}.get(m[1], m[1] + "s"), replace(scope, period="unit") if topic != "skill_years" else scope
        if r.scope.limit == "unit":
            scope = replace(scope, period="unit")  # the box names its unit, so a bare number is clear
        subject = _whose(topic, d, section, entry, job, plain)
        if subject == "me" and re.search(rf"\b(?:{_PEOPLE})\b", _plain(hint)):
            subject = "unknown"
        printed = _plain(d.get("unit") or "")
        if printed and re.search(r"[^\W\d]", printed) and not (_MONEY_UNIT if wants == "money" else _BOX_UNIT).fullmatch(printed) and not (topic in ("phone", "phone_code") and _iso(clean(d["unit"]))) and not (wants == "url" and ADDRESS_START.fullmatch(clean(d["unit"]))):
            return result(topic=topic, wants=wants, subject=subject, rest=tuple(printed.split()))  # "hours", "per day"
        if topic == "phone" and re.search(rf"\b(?:10 digits?|(?:without|no|exclude|excluding|omit|(?:not|never) {_WRITE}) (?:the |your |any |a )?country code)\b", _plain(hint)):
            unit, hint = "national", re.sub(r"(?i)\b(?:do not include|exclude|omit)\b", "without", hint)
        if topic == "university" and re.search(r"\byyyy\b", f"{at['question']} {hint}", re.I):
            return result(topic=topic, wants=wants, subject=subject, rest=("yyyy",))  # "University (YYYY)" asks for a year too
        if hint and topic in TOPICS and _hint_disagrees(topic, plain, hint, wants == "yesno", job):
            return result(topic=topic, wants=wants, subject=subject, rest=tuple(w for w in _plain(hint).split() if w not in _SMALL) or ("hint",))
        if topic == "skill_presence" and not options and "?" not in question and d.get("kind") != "checkbox" and not (skill_presence(english) or {"asks": True})["asks"]:
            return result(topic=topic, scope=scope, rest=("experience",))  # a box "Experience with Docker" may want years or a story
        return result(topic=topic, negated=polarity, scope=scope, wants=wants, unit=unit, subject=subject)
    # ---- not understood completely
    topic, rest = (readings[0].topic, readings[0].rest) if readings and readings[0].rest else _leftover(plain)
    if len({r.topic for r in complete}) > 1:
        topic, rest = "", tuple(plain.split())
    shape = "consent" if _CONSENT.search(_WOULD_TAKE.sub("", plain)) or category == "consent" else "dependent" if parent or _DEPENDENT.search(_WITH_FOLLOW_UP.sub(r"\1", plain)) and not _OWN_CONDITION.match(plain) else "question"
    subject = "other" if _PERSON_IN_LABEL.search(plain) else "me_past" if _PAST_IN_LABEL.search(plain) else "company" if re.match(
        rf"(?:what|how|why|where) (?:does|do|did|is|are) (?:your|our|the) (?:current )?(?:{_ORG}|team|product)\b", plain) and topic else _whose("name", d, section, entry, job)
    return result(topic=topic, rest=rest, shape=shape, subject=subject, negated=negated(english), wants=_wants(plain, options))


def _spoken_out(plain: str, english: str, job: dict) -> tuple[str, str] | None:
    """'Valid passport?' beside Yes and No is 'Do you have a valid passport?'. None unless exactly one yes/no topic fits."""
    found = {}
    if len(plain.split()) < 2:
        return None  # "Remote?" may be about the job
    for start in ("can you",) if plain.startswith("can ") else ("are you", "are you willing to", "do you", "do you have"):
        said = plain.removeprefix("can ") if start == "can you" else plain
        read = _one(_clause(f"{start} {said}", f"{start.capitalize()} {english}", job))
        if read and (read.wants or _topic_wants(read.topic)) == "yesno":
            found.setdefault((read.topic, read.scope), (f"{start} {said}", f"{start.capitalize()} {english}"))
    return next(iter(found.values())) if len(found) == 1 else None


def _loud(english: str) -> str:
    """English text whose negations _positive can find while names keep their capitals."""
    text = clean(_MARKS.sub(" ", english)).replace("\u2019", "'")
    return re.sub(r"\b(?:Are|Is|Am|Do|Does|Did|Will|Would|Can|Could|Have|Has|Never|Unable|Unwilling)\b", lambda m: m[0].lower(), re.sub(r"n't\b", " not", re.sub(r"\bcan't\b|\bcannot\b", "can not", text, flags=re.I)))


def _topic_wants(topic: str) -> str:
    return TOPICS[topic].wants[0] if topic in TOPICS else "prose"


_AS_ON_A_DOCUMENT = re.compile(  # the document only says how it is written: "Date of birth as per Aadhaar"
    r"(?:please |enter |provide |your |the |full |complete |permanent |current |residential )*"
    r"(?:date of birth|birth ?date|d ?o ?b|address|gender) (?:exactly )?as (?:per|on|in|mentioned (?:in|on)|given (?:in|on)|shown (?:in|on)|printed on) "
    r"(?:your |the )?(?:a+dh?a+r|pan|passport|voter id|driving licen[cs]e)(?: card)?")


def always_asked(a: Asked) -> bool:
    """A number or card of the state (PAN, Aadhaar, passport number): only the owner answers it, every time. No stored fact, no
    saved answer and no model may fill it, whatever stands around it."""
    if a.topic in ALWAYS_ASKED or any(p.topic in ALWAYS_ASKED for p in a.parts) or qc.names_an_id(a.english):
        return True
    unread = bool(a.rest or not a.topic and not a.parts) and a.topic not in ("name", "first", "middle", "last", "phone")  # "Mobile number linked to Aadhaar"
    said = _plain(a.english)
    if _AS_ON_A_DOCUMENT.fullmatch(said):
        return False
    return unread and bool(_NAMES_A_DOCUMENT.search(said) or {t for t, _ in _readings(said)} & ALWAYS_ASKED)


def stands_alone(a: Asked) -> bool:
    """True when the label alone says what is asked, so an answer to it may be used again on another form."""
    if a.parts or a.topic and not a.rest:
        return True
    return a.shape in ("question", "consent") and len([w for w in _plain(a.english).split() if w not in _EMPTY_WORDS]) >= 2


# ------------------------------------------------------------------------------------------------ two questions
# same_question() writes both questions in one normal form and compares the forms. Every rewriting below keeps the meaning
# (another word for the same thing, another sentence for the same question); nothing is dropped except articles, politeness
# and "currently" in a question about today. A word nobody knows stays where it is, so it has to stand in both questions.
SAME, DIFFERENT, UNKNOWN = "same", "different", "unknown"


def _inflected(word: str) -> set:
    """work -> works, worked, working. For the regular words of the tables below."""
    if " " in word:
        first, rest = word.split(" ", 1)
        return {f"{x} {rest}" for x in _inflected(first)}
    if word.endswith("y") and word[-2] not in "aeiou":
        return {word, word[:-1] + "ies", word[:-1] + "ied", word + "ing"}
    stem = word[:-1] if word.endswith("e") else word
    return {word, word + ("es" if re.search(r"(?:s|x|z|ch|sh)$", word) else "s"), stem + "ed", stem + "ing"}


_IRREGULAR = {"lead": "led leads leading", "build": "built builds building", "write": "wrote written writes writing", "get": "got gotten gets getting", "speak": "spoke spoken speaks speaking",
              "take": "took taken takes taking", "run": "ran runs running", "give": "gave given gives giving", "teach": "taught teaches teaching", "make": "made makes making", "hold": "held holds holding",
              "begin": "began begun begins beginning", "drive": "drove driven drives driving", "sell": "sold sells selling", "go": "went gone goes going", "set": "sets setting",
              "leave": "left leaves leaving", "find": "found finds finding", "know": "knew known knows knowing", "see": "saw seen sees seeing", "plan": "planned plans planning", "keep": "kept keeps keeping",
              "win": "won wins winning", "buy": "bought buys buying", "grow": "grew grown grows growing", "deal": "dealt deals dealing", "become": "became becomes becoming", "choose": "chose chosen chooses choosing",
              "think": "thought thinks thinking", "bring": "brought brings bringing", "spend": "spent spends spending", "work": "works worked working", "ship": "shipped ships shipping",
              "break": "broke broken breaks breaking", "wear": "wore worn wears wearing", "draw": "drew drawn draws drawing", "fly": "flew flown flies flying", "eat": "ate eaten eats eating", "fall": "fell fallen falls falling",
              "steal": "stole stolen steals stealing", "throw": "threw thrown throws throwing", "feel": "felt feels feeling", "catch": "caught catches catching", "send": "sent sends sending", "stand": "stood stands standing",
              "lose": "lost loses losing", "pay": "paid pays paying", "say": "said says saying", "tell": "told tells telling", "meet": "met meets meeting", "hear": "heard hears hearing", "show": "showed shown shows showing",
              "undergo": "underwent undergone undergoes undergoing", "overcome": "overcame overcomes overcoming", "withdraw": "withdrew withdrawn withdraws withdrawing", "understand": "understood understands understanding", "sleep": "slept sleeps sleeping"}
# One word for words that mean the same on an application form. Words that are only close (able / willing, method / tool,
# car / vehicle, manager / team lead) are not here.
_ONE_WORD = {
    "company": ("employer", "organization", "organisation", "firm"), "colleague": ("coworker", "co worker"), "achievement": ("accomplishment",), "certification": ("certificate",),
    "job": ("role", "position"), "client": ("customer",), "relative": ("family member",), "methodology": ("method",), "biggest": ("largest", "greatest"), "transport": ("transportation",),
    "abroad": ("internationally", "overseas"), "salary": ("pay", "compensation", "remuneration"), "technology": ("tech",),
    "challenging": ("difficult",), "favorite": ("favourite",), "program": ("programme",), "license": ("licence",), "exam": ("examination",), "laptop": ("notebook computer",), "movie": ("film",),
    "challenge": ("difficulty",), "strength": ("strong point",), "weakness": ("weak point", "area of improvement", "area for improvement"),
}
_ONE_VERB = {
    "use": ("utilize", "utilise"), "need": ("require",), "like": ("enjoy",), "resolve": ("fix", "solve"), "complete": ("finish",), "handle": ("deal with", "cope with"), "start": ("begin", "commence"), "help": ("assist",),
    "speak": ("talk",), "dismiss": ("fire",), "live": ("reside",), "seek": ("look for", "search for"), "keep up with": ("stay up to date with", "stay updated with", "stay current with", "stay up to date on", "keep up to date with"),
    "get": ("obtain", "earn", "acquire", "receive"), "mentor": ("coach",), "prioritize": ("prioritise",), "organize": ("organise",), "optimize": ("optimise",), "quit": ("resign from",), "supervise": ("oversee",), "drink": ("consume",),
}


def _forms_of(lemma: str, verb: str) -> dict:
    """{'led team': 'lead+ed'}: another verb of the same meaning keeps its time, which counts outside the place of the verb."""
    first, _, rest = lemma.partition(" ")
    words = {first, *_IRREGULAR[first].split()} if first in _IRREGULAR else _inflected(first)
    base = {first, *(w for w in words if w.endswith("s") and not first.endswith("s"))}
    return {f"{w} {rest}".strip(): verb if w in base or w == first else verb + ("+ing" if w.endswith("ing") else "+ed") for w in words}


@lru_cache(maxsize=1)
def _one_words() -> tuple:
    table = {}
    for word, others in _ONE_WORD.items():
        for w in (word, *others):
            table |= {w: word, w + ("es" if w.endswith("s") else "s"): word, w[:-1] + "ies" if w.endswith("y") else w: word}
    for verb, others in _ONE_VERB.items():
        for v in (verb, *others):
            table |= _forms_of(v, verb)
    for verb in _IRREGULAR:
        table |= _forms_of(verb, table.get(verb, verb))
    longest = "|".join(re.escape(w) for w in sorted(table, key=len, reverse=True))
    return table, re.compile(rf"(?<!\S)(?:{longest})(?!\S)")


_DAY = r"(?:weekends?|weekdays?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|nights?|evenings?)"
_SOON = r"(?:currently|presently|now|right now|at present|at the moment|at this time|these days|as of (?:now|today)|today)"
_POLITELY = [(re.compile(p), r) for p, r in (
    (r"^(?:(?:please|kindly) )*(?:(?:can|could|would|will) you (?:(?:please|kindly) )*)?(?=(?:tell|describe|explain|rate|list|specify|state|let|walk|share (?=.*(?:link|url|profile|details?|number|address|experience|about))\w*)\b)", ""),
    (r"^(?:please|kindly) ", ""), (r"^(?:enter|provide|mention|write|input|type|fill in|give)(?: us)?(?: with)? (?:your|the) ", "what is your "), (r" (?:please|if any|if applicable)$", ""), (r"^(?:tell|let|share with|walk) (?:us|me)(?: know)?(?: (?=about)| through | )", "tell "),
    (r"^(what|who|which|how|why) (?:would|do) you (?:say|think|consider) (?:is|are) ", r"\1 is "), (r"^what do you consider (?:to be )?your ", "what are your "),
    (r"^((?:during|in|at|for|on|outside|after|before|within) [^,?.]+) , ((?:what|which|how|do|have|are|can) .+)$", r"\2 \1"),
    (r"^(?:describe|explain|tell about) (what|how|why) you (?!(?:are|were|have|can|would|will)\b)", r"\1 do you "),
    (r"^(?:tell|indicate|confirm|state|specify|advise|mention)(?: us)? (?:if|whether(?: or not)?) you (are|have|can|will|would|were|did|do)\b", r"\1 you"), (r"^(?:tell|indicate|confirm|state|specify|advise|mention)(?: us)? (?:if|whether(?: or not)?) you ", "do you "),
    (r"^would you say (?:that )?you are\b", "are you"), (r"^have you got\b", "do you have"), (r"^do you (?:consider|regard|see) yourself (?:to be |as )?(?=an? )", "are you "), (r"^did you ever\b", "have you ever"),
    (r"^were you ever ", "have you ever been "), (r"^have you had (?=(?:any |some )?(?:experience|exposure)\b)", "do you have "), (r"^would you prefer (?!to\b)", "do you prefer "), (r"^if you could , (?=what would you\b)", ""), (r"^how much (is|are|was|were) (?=(?:your|the)\b)", r"what \1 "),
    (r"^(?:has|was) your (.+?) ever (?:been )?(\w+ed)$", r"have you ever had a \1 \2"), (r"^what is (?:your|the) (.+?) 's name$", r"what is the name of your \1"), (r"^when were you born$", "what is your date of birth"), (r"^what made you (?!interested\b)", "why did you "),
    (r"^are you (?:a )?members? of ", "do you belong to "), (r"^are you registered for (.+)$", r"do you have \1 registration"), (r"^have you been (fully |partially )?vaccinated\b", lambda m: f"are you {m[1] or ''}vaccinated"),
    (r"^what do you plan to do (?:in|within|over) ", "what are your plans for "), (r"^(?:is|are) there (?:any |an? )?(.+) against you$", r"do you have \1"), (r"^are you (?:currently |presently )?(?:subject to|under|restricted by) (?=(?:any |an? )?(?:[\w ]+ )?(?:agreement|clause|bond|obligation|restriction|covenant)s?\b)", "are you bound by "), (r"\b(github|gitlab|twitter|instagram|skype|telegram) handle\b", r"\1 username"), (r"^who recommended you\b", "who referred you"), (r"\bblood group\b", "blood type"),
    (r"^(in|on|at|to|for|from|with|by|under) (which|what|whom) (.+)$", lambda m: f"{'who' if m[2] == 'whom' else m[2]} {m[3]}" + ("" if m[1] in ("in", "on", "at") and re.match(r"(?:year|month|day|date|time)\b", m[3]) else f" {m[1]}")),
    (r"\b(which|what) of our (\w+)", r"\1 our \2"), (r"\b(\w+) of ours\b", r"our \1"),
)]
_DISLIKE = re.compile(r"\bdo(?: you)? not(?: you)? (?:like|enjoy)\b")
_SAYINGS = [(re.compile(p), r) for p, r in (
    (r"^what is the number of ([\w ]+?) (?:that )?you (?!(?:have \w|are\b|can\b|did\b|were\b|will\b|would\b))(\w+)", r"how many \1 do you \2"), (r"^(?:what|which) (?:percentage|proportion|share|part) of your time\b|^(?:what|which) (?:percentage|proportion) of your time\b", "how much of your time"), (r"^(?:what|which) (?:percentage|proportion) of ", "how much of "),
    (r"^are you (?:currently )?(?:looking for|seeking|searching for) (?=an? )", "do you want "), (r"\bseveral\b", "multiple"), (r"\b(?:at the same time|simultaneously)$", "at once"), (r"^(which|what) (\w+) interests you(?: most)?$", r"\1 \2 are you interested in"),
    (r"^are you available for (part|full) time work$", r"can you work \1 time"), (r"^are you an? certified (.+)$", r"do you have \1 certification"), (r"\btraining (?:on|in) (\w+)$", r"\1 training"),
    (r"^what (is|was) (?:the|your) (?:main )?reason for (\w+ing)\b", lambda m: f"why are you {m[2]}" if m[1] == "is" else f"why did you {m[2]}"),
    # how big it is, and its size; when it was, and its date; why it is so, and the reason for it
    (r"^how (?:large|big) (is|was) ", r"what \1 the size of "), (r"^how old are you$", "what is your age"), (r"^how tall are you$", "what is your height"), (r"^how long (is|was|does|did) (your|the) ((?:\w+ )*?(?:commute|shift|contract|assignment|internship|project|probation|probation period|break|gap))(?: (?:take|last))?$", lambda m: f"what {'was' if m[1] in ('was', 'did') else 'is'} the length of {m[2]} {m[3]}"),
    (r"^what (is|was) the duration of ", r"what \1 the length of "), (r"^(what|which) (days?|hours?|times?|shifts?|weekdays?) are you available$", r"which \2 can you work"), (r"^what was the number of ([\w ]+?) (?:that )?you (?!were\b)", r"how many \1 did you "),
    (r"^how (comfortable|confident|familiar) are you (?:with|in|about|using) ", lambda m: f"what is your {dict(comfortable='comfort', confident='confidence', familiar='familiarity')[m[1]]} level with "),
    (r"^when (?:does|will|did) ((?:your|the) .+?) (expire|end|start|begin|finish)$", lambda m: f"what is {m[1]} {dict(expire='expiry', begin='start', finish='end').get(m[2], m[2])} date"), (r"\bexpiration\b", "expiry"), (r"^when (is|was) ((?:your|the) .+)$", r"what \1 the date of \2"),
    (r"^what (?:is|are) (?:the|your) (?:main |primary )?reasons? (?:that |why )?you (are|have) ", r"why \1 you "), (r"^what (?:is|are) (?:the|your) (?:main |primary )?reasons? (?:that |why )?you ", "why do you "), (r"^why (?:is|was) there (?=an? )", "what is the reason for "),
    (r"^what (?:attracted|attracts|interested|interests|drew|draws) you (?:to|in|about) ", "why are you interested in "), (r"^what (?:are you looking for|do you (?:want|expect)) (?:in|from) ", "what do you want from "),
    (r"^how do you approach ", "what is your approach to "), (r"^is there anything (?:that|which) would ", "would anything "), (r"^(which|what) (country|city|town|state|district) were you born(?: in)?$", r"what is your \2 of birth"),
    (r"^(?:is|are) there (?:any |an? )?(.+?) (?:that )?you (?:have|use)$", r"do you have \1"), (r"^is there (?:any |an? )?(.+?) (?:that )?you (?:would )?prefer$", r"do you have a preferred \1"),
    (r"^how many ([\w ]+?) does ((?:your|the) .+?) have$", r"how many \1 at \2"), (r"^(?:what|which) (.+?) did you (?:get|receive|achieve|score|obtain)$", r"what was your \1"),
    (r"\bdo you have (?:the )?most experience (?:with|in|using)$", "are you most experienced with"), (r"\b(?:the )?most experience (?:with|in|using)$", "most experienced with"),
    # what somebody is, and what he does
    (r"^are you (?:currently )?a smoker$", "do you smoke"), (r"^(?:are|do) you (?:currently )?(?:work as )?(?:a )?freelanc(?:er|ing)(?: currently)?$", "are you freelancing"), (r"^are you allergic to (?!any ?thing\b)(?:any )?(.+)$", r"do you have \1 allergies"),
    (r"^(?:are you (?:good|strong)|do you (?:have|possess|hold) (?:good|strong)) (?:at|in )?(?: ?)(.+?)(?: skills)?$", r"are you good at \1"), (r"^are you (?:currently )?under contract\b", "do you have a contract"), (r"\bbeen employed (?:by|with|at)\b", "worked for"),
    (r"^are you available (?:on )?(?=(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b|weekends?$)", "can you work "), (r"^would you (?=(?:relocate|travel|move|commute|sign|join|work)\b)", "are you willing to "),
    (r"\bproudest (?:\w+ )?(?:accomplishment|achievement|moment)\b", "biggest achievement"), (r"\bin (?=(?:school|college|university)\b)", "at "), (r"\bworkplace (?=\w)", "work "), (r"\bin (?:your|the) (?:job|workplace)$", "at work"),
    (r"^how long have you (?:been )?(?=(?!been\b)\w+(?:ed|ing|en)\b)", "how long have you been "), (r"\bfrequently\b", "often"), (r"\b(?:toughest|hardest)\b", "most challenging"),
    (r"^what is your availability for\b", "when are you available for"), (r"\bmeans of transport(?:ation)?\b", "transport"), (r"\bbest way to (?:reach|contact) you\b", "best way to contact you"),
    (r"^what (?:would|will|does) (your .+?) say about you$", r"how would \1 describe you"), (r"^how long is (?:the|your) notice period\b", "what is your notice period"),
    (r"\b(?:been|being) (?:given|awarded)\b", "received"), (r"\byou have ever (?=\w+$)", "you have "), (r"\b(?:employed|working|works?) (?:at |for |by |with )?@here", "working @here"),
    (r"\b(would) you (?:consider|be (?:willing|open|prepared|ready) to(?: consider)?) (?=\w+(?: (?:in|on|for|with|at))?$)", r"\1 you consider "), (r"\bactions? pending against you$", lambda m: m[0].removesuffix(" against you")),
    (r"^(?:would|will) you be (?=interested\b)", "are you "), (r"\brelocating\b", "relocation"),
    (r"\b(?:briefly|in brief|in (?:a )?few words)\b", ""),
    (r"\b(hourly|daily|weekly|monthly|quarterly|yearly|annual)\b", lambda m: "per " + dict(daily="day", annual="year").get(m[1], m[1][:-2])), (r"\b(?:every day|each day)\b", "per day"), (rf"^{_SOON} (?:, )?(.+)$", r"\1 currently"), (rf"\b{_SOON}(?= |$)", "currently"),
    (r"(?:(?<= )|\b)(?:every|each|a|/) (?=(?:hour|day|week|month|quarter|year)$)", "per "), (r"\b(hours?|days?|times?|weeks?) (?:1|a|every|each|/) (?=(?:day|week|month|quarter|year)\b)", r"\1 per "),
    (rf"\b(?:on|during|over|at) (?:the )?(?={_DAY}\b)", ""), (r"\bin person\b", "inperson"), (r"\b(\w+) inperson$", r"inperson \1"),
    (r"\bmost (?:often|frequently|of the time)\b", "most"), (r"\bthe (most|least|best)\b", r"\1"),
    (r"\b(?:kind|type|sort)s? of ([\w ]+?)(?= (?:are|do|have|did|would|is)\b|$)", r"\1 type"),
    (r"\bwould you like to\b", "do you want to"),
    (r"\b(?:free|spare|leisure) time\b", "free time"), (r"\bwhat do you (?:like to |enjoy )?do(?:ing)? (?:in|with|during) (?:your )?free time\b", "what is your hobby"), (r"\bhobbies(?: and interests)?\b", "hobby"),
    (r"\b(?:drives|inspires) you\b", "motivates you"), (r"\bdirect reports do you have\b", "people report to you"), (r"\bdirectly report\b", "report"),
    (r"^(?:how many|what is the number of) (?:people|members|engineers|persons) (?:are|were|do you have|did you have|work)(?: there)? (?:in|on) (?:your )?(.*team)$", lambda m: f"what {'was' if re.search(r' (?:were|did) ', m[0]) else 'is'} the size of your {m[1]}"),
    (r"^what is the size of the team (?:that )?you (?:currently )?(lead|manage)$", r"how many people do you \1"),
    (r"\b(?:accomplishment|achievement|moment) (?:are you|you are) (?:the )?most proud of\b", "is your biggest achievement"), (r"^(what|which) is your biggest", r"what is your biggest"),
    (r"^where do you see your career (?:going|heading|in the (?:long term|future))$|^what are your (?:professional|career) (?:goals|aspirations|ambitions)$", "what are your career goals"),
    (r"\byour strongest (.+)$", r"\1 do you know best"), (r"^what is (.+ do you know best)$", r"which \1"),
    (r"\b(?:lead|led|leading|manage|managed|managing|head|headed|heading|supervise|supervised|supervising|leads|manages) (?=(?:(?:a|an|the|your|any|small|large|big|cross functional|engineering|remote|current) )*teams?\b)", lambda m: {"s": "leads ", "d": "led ", "g": "leading "}.get("d" if m[0].strip() == "led" else m[0].strip()[-1] if m[0].strip() != "lead" else "", "lead ")),
    (r"\bteam (?:(?:that|which) )?you have (?:ever )?(?:led|managed|headed|supervised)\b", "team you have led"), (r"\bmanage (?=(?:people|employees|staff|persons|engineers)\b)|\b(?<=people do you )manage$|\b(?<=employees do you )manage$", "supervise "),
    (r"\b(?:high speed |broadband )?internet (?:connection|access)\b", lambda m: m[0].replace(" connection", "").replace(" access", "")), (r"\baccess to (?=(?:(?:a|an|the|\w+) )?(?:high speed |broadband |stable |reliable )?internet\b)", ""),
    (r"\bon call (?:work|duty|duties|shifts?|rotations?|support)\b", "on call"), (r"\b(?:been|being|be) (?:a )?(?:part of|on|involved in) (?=(?:(?:a|an|the|any) )?on call\b)", "worked with "), (r"\b(?:participated|taken part|been involved) in\b", "worked with"),
    (r"\bremote work experience\b", "experience working remotely"), (r"\bwork(?:ed|ing) from home\b", lambda m: m[0]),
    (r"\b(?:look like|(?<!you )(?<!do )like)$", ""), (r"\b(?:family members|relatives|anyone in your family)\b", "relative"),
    (r"^(?:how did you (?:become|get)|what (?:got|made) you) interested in ", "how did you get interested in "),
    (r"^what (?:is|was) (?:the|your) (start|end) date (?:of|in|at|for) ", r"when did you \1 "), (r"^from when have you been in ", "how long have you been in "), (r"^how much time have you spent in ", "how long have you been in "),
    (r"^how (experienced|proficient|skilled|fluent) are you (?:with|in|at|using) ", lambda m: f"what is your { {'experienced': 'experience', 'fluent': 'fluency'}.get(m[1], 'proficiency')} level with "), (r"\blevel of (experience|proficiency|fluency|knowledge) (?:with|in|of)\b", r"\1 level with"),
    (r"\b(speak|speaking|spoken|spoke|talk|talking|talked) to\b", r"\1 with"), (r"^(?:what|which) time zone are you (?:currently )?in$", "what is your time zone"),
    (r"^what (?:does|do|would) (your ideal .+?)(?: look like| be)?$|^who is (your ideal .+)$", lambda m: f"what is {m[1] or m[2]}"),
    (r"^(?:are you|do you consider yourself) (?:a )?native ([a-z]+) speaker$", r"is \1 your native language"), (r"\b(?:mother tongue|first language)\b", "native language"),
    (r"^(?:what|which) role did you (?:play|have) in ", "what was your role in "), (r"^are you allergic to anything$", "do you have any allergies"),
    (r"\b(?:give|gave|given|giving) (?:a |any )?presentations?\b", lambda m: "presented" if m[0].startswith("g") and not m[0].startswith("giving") else "presenting"), (r"\bnda\b", "non disclosure agreement"),
    (r"^(?:are|is|do|does) any(?:one)?(?: (?:of|in) )?(?: ?your)? (?:family members?|relatives?|family)\b", "do you have a relative"), (r"^are you related to (?:anyone|anybody|someone)\b", "do you have a relative"),
    (r"\b(relatives?|family members?|friends?) (?:(?:who|that) )?(?:(?:is|are|currently) )*(?:employed(?: by)?|works?|working)(?= )", r"\1 working"),
    (r"^why should we (?:hire|choose|select|pick) you\b", "why are you a good fit"), (r"\bwho referred you to (?:@here|@role)$|\bwhat is the name of the person (?:who|that) referred you(?: to (?:@here|@role))?$", "who referred you"),
    (r"\bgood (?:candidate|person|match)\b|\b(?:right|best|ideal|perfect|strong|great) (?:fit|candidate|match|person)\b|\bsuitable\b|\bwell suited\b", "good fit"), (r"\bgood fit (?:for|in|to) (?:@role|@here)$", "good fit"),
)]
_FOR_US = [(re.compile(p), r) for p, r in (
    (r"\b(?:work|working|worked) (?:here|(?:for|with|at) (?:us|(?:our|this) (?:company|organi[sz]ation|firm)))\b", "work @here"), (r"\bjoin(?:ing)? (?:us|(?:our|this) (?:company|organi[sz]ation|firm|team))\b", "work @here"),
    (r"\b(?:employed|working) by (?:us|our company)\b", "working @here"), (r"\b(?:us|(?:our|this) (?:company|organi[sz]ation|firm))\b|\babout the company\b", "@here"), (r"\bour\b", "@here 's"),
    (r"\b(?:this|the) (?:role|position|job|opportunity|vacancy|opening)\b(?! (?:you|where|that|at|in|with)\b)", "@role"),
)]
_PEOPLE_OF = {w: iso for iso, w in (pair.split(":") for pair in "IN:indian CA:canadian US:american GB:british DE:german FR:french IT:italian ES:spanish PL:polish NL:dutch IE:irish AU:australian PT:portuguese SE:swedish AT:austrian "
              "BE:belgian CH:swiss DK:danish NO:norwegian FI:finnish CZ:czech JP:japanese CN:chinese SG:singaporean NZ:newzealand MX:mexican BR:brazilian".split())}
_PEOPLE_RX = [(re.compile(rf"\b({'|'.join(_PEOPLE_OF)}) (citizen|national|resident)s?\b"), lambda m: f"{m[2]} of country{_PEOPLE_OF[m[1]].lower()}"),
              (re.compile(rf"\b({'|'.join(_PEOPLE_OF)}) ((?:valid )?(?:work permit|work visa|work authorization|residence permit|passport|visa))\b"), lambda m: f"{m[2]} for country{_PEOPLE_OF[m[1]].lower()}")]
_ARTICLES = {"a", "an", "the", "any", "some", "your", "my", "of your", "please", "own"} - {"own"}
_KEEP_S = frozenset("aws kubernetes sas ios macos windows devops business process access address status analysis series news goods sales express class is was us has this his less plus js css tls dns jenkins postgres redis pandas news thanks canvas basis bonus campus always".split())


def _singular(word: str) -> str:
    if word.endswith("sses"):
        return word[:-2]
    if len(word) < 4 or word in _KEEP_S or not word.endswith("s") or word.endswith(("ss", "us", "is")):
        return word
    return word[:-3] + "y" if word.endswith("ies") and len(word) > 4 else word[:-2] if re.search(r"(?:ses|xes|ches|shes)$", word) and not word.endswith("ses") else word[:-1]


def _verb(word: str) -> str:
    """The stem of the word in the place of the verb: migrating, migrated, migrate -> migrat."""
    word = word.partition("+")[0]
    if word in _IRREGULAR or word in _ONE_VERB:
        return word
    stem = re.sub(r"(?:ing|ed|es|s|e)$", "", word) if len(word) > 4 else word
    return stem[:-1] if len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in "sl" else stem


def _thing(text: str, order: bool = True) -> str:
    """The words of a noun phrase or of what follows a verb: no articles, singular, 'conflict in a team' as 'team conflict'."""
    words = [w for w in text.split() if w not in _ARTICLES]
    while words and words[-1] in (",", ".", "/", "currently"):
        words.pop()
    out = " ".join(_singular(w) for w in words)
    out = re.sub(r"^(\S+(?: \S+)?) at (home|work)$", r"\2 \1", out) if order else out  # "office at home", "accident at work"
    out = re.sub(r"^(.+?) (per (?:hour|day|week|month|quarter|year)) (.+)$", r"\1 \3 \2", re.sub(r"^(per (?:hour|day|week|month|quarter|year)) (.+)$", r"\2 \1", out))  # "monthly income", "income per month"
    if order and (m := re.fullmatch(r"([^,]+) (and|or) ([^,]+)", out)) and not re.search(r" (?:and|or|in|of|to|for|with|from|on|at|by) ", f" {m[1]} {m[3]} "):
        out = f" {m[2]} ".join(sorted((m[1], m[3])))
    if order and (m := re.fullmatch(r"(.*?)(\S+) (?:in|of) ((?:\S+ ){0,2}\S+)", out)) and not re.search(r" (?:in|of|and|or|to|for|with|from|on|at|,) ", f" {m[3]} ") and m[2] not in ("work", "part", "list", "year", "month", "day", "week", "lead", "live"):
        out = f"{m[1]}{m[3]} {m[2]}"
    return out


# Nouns in -ing: "experience with testing" is about testing, "experience managing people" about what he did.
_ING_NOUN = set("engineering marketing networking testing monitoring scripting programming accounting banking consulting training recruiting purchasing manufacturing nursing logging hosting computing learning trading clustering "
                "processing reporting modeling modelling mentoring advertising coding virtualization licensing billing pricing planning budgeting mining streaming caching routing switching provisioning tuning troubleshooting debugging".split())
_PLACE_WORD = re.compile(r"(?<=\S) (?:job|environment|setting|setup|industry|sector|field|domain|space|experience|background)$")
# What such a noun means does not depend on whether the form says "describe", "tell us about" or "what is".
_STORY = re.compile(r"(?:responsibility|background|(?<!team )(?<!company )duty|strength|weakness|failure|mistake|achievement|goal|hobby|management style|leadership style|working style|work style|working day|work day|work\+ing (?:day|style)|day at work|challenge|conflict|success|philosophy|motivation|most challenging \w+|career plan|expectation)s?$")
_DO = r"(?:do|did|have|are|were|can|would|will)"


def _done(text: str) -> tuple[str, str]:
    """('used', 'Docker') and ('worked with', 'Docker') are one experience; ('lead', 'team') is what somebody did."""
    first, _, rest = text.strip().partition(" ")
    text = f"{first.partition('+')[0]} {rest}".strip()
    if first in _ARTICLES or first == "good":
        return "be", _thing(text)
    if m := re.match(r"experience in (.+)$", text):
        kind, thing = _done("work in " + m[1])
        return "exp" if kind == "in" else kind, thing
    if (m := re.match(r"work in (.+)$", text)) and not all(w in SKILLS or w in ALIASES or w in _ING_NOUN or w in ("and", "or", ",") for w in m[1].split()):
        return "in", _PLACE_WORD.sub("", _thing(m[1], False))  # "worked in Dubai", "worked with Dubai"
    if re.match(r"(?:work )?in (?:.* )?(?:team|company|startup|start up|agency|department|office|hospital|school|bank|factory|warehouse|country|city|shift|group|store|shop|hotel|restaurant)s?$", text):
        return "in", _thing(text.partition("in ")[2], False)
    if m := re.match(r"(?:with|in) (?:the )?(.+) (?:industry|sector|domain)$", text):
        return "in", _thing(m[1], False)
    if m := re.match(r"(?:use|using|work with|work in|work on|work using|with|in|on|using|of) (?:using |use |work with |working with )?(?!home\b|team\b)(.+)$", text):
        return "with", _PLACE_WORD.sub("", _thing(m[1], False)) if not re.search(r"\b(?:in|at|for|of|on) \S+$", m[1]) else _thing(m[1], False)
    if m := re.match(r"(?:work )?as (.+)$", text):
        return "as", _thing(m[1], False)
    first, _, rest = text.partition(" ")
    return "v " + _verb(first), _thing(rest)


def _act(text: str) -> str:
    kind, thing = _done(text)
    return f"{kind} | {thing}"


# "experience with database migration" is having migrated a database.
_DOING = {"migration": "migrat", "automation": "automat", "deployment": "deploy", "administration": "administer", "configuration": "configur", "optimization": "optimize", "implementation": "implement", "installation": "install",
          "integration": "integrat", "planning": "plan", "preparation": "prepar", "translation": "translat", "moderation": "moderat", "negotiation": "negotiat", "investigation": "investigat", "evaluation": "evaluat"}


def _had(text: str) -> str:
    """What somebody has experience with: "done budget planning" is experience with budget planning."""
    did = _did(text)
    m = re.fullmatch(r"(?:with|exp) \| (\S+(?: \S+)?) (\S+)", did)
    return f"v {_DOING[m[2]]} | {m[1]}" if m and m[2] in _DOING else did


def _did(text: str) -> str:
    return _act(re.sub(r"^with (?:hands on|practical) ", "with ", re.sub(r"^(?:done|do|doing|performed|performing|carried out) (?!it\b|this\b|that\b|so\b|you\b)", "with ", text)))


def _asks(p: str) -> tuple[str, str]:
    """(kind of question, what about) of a rewritten text. Kind 'text' when no sentence form fits: then only equal words count."""
    p = re.sub(r"\s+", " ", p).strip(" .,")
    p = re.sub(r"^(?:i|you) (?=have |hold |own )", "do you ", p)
    m = re.match(r"(?:have you|i have|you have)(?: ever| previously| already| personally)* (.+?)(?: (?:before|previously|in the past|so far|till date|to date|already))*$", p)
    if m and not re.match(r"(?:a|an|any|the|no)\b", m[1]):
        if got := re.match(r"(?:get|complete)(?:\+ed)? (.*(?:degree|certification|diploma|license)\b.*)$", m[1]):
            return "have", _thing(got[1])
        return ("have", _thing(m[1].partition(" ")[2])) if re.match(r"get(?:\+ed)? (?:a|an|any|your)\b", m[1]) else ("ever", _had(m[1]))
    if m := re.match(r"(?:do you (?:currently )?have|(?:are|is) there) (?:(?:any|some|a|an|the|prior|previous|past|practical|professional|hands on|working|work|direct|proven) )*(?:experience|exposure)(?: (in|with|of|at|to|as|on|using|for))? (.+)$", p):
        word, _, after = m[2].partition(" ")
        if m[1] == "as":
            return "ever", _had("as " + m[2])
        if word == "using" or m[1] == "using":
            return "ever", _had("use " + m[2].removeprefix("using "))
        if word == "being" or word.endswith("ing") and (word not in _ING_NOUN and (after or not m[1]) or not m[1]):
            return "ever", _had(m[2])
        return "ever", _had(("experience in " if m[1] == "in" else "with ") + m[2])
    if m := re.match(r"do you (?:currently )?have (?:(?:any|some|a|an) )?(.+?) experience$", p):
        return "ever", _had("experience in " + m[1])
    if m := re.match(r"are you (?:currently )?experienced (?:with|in|at) (.+)$", p):
        return "ever", _had("with " + m[1])
    if m := re.match(r"(?:are you (?:currently )?familiar with|do you know(?! how\b)|do you have (?:(?:any|some|a) )*(?:knowledge|familiarity) (?:of|with|in)) (.+)$", p):
        return "know", _thing(m[1])
    if m := re.match(r"(?:(?:can|could) you|are you (?:currently )?(?:able|available|free) to|(?:would|will) you be (?:able|available|free) to|is it possible for you to|do you have the ability to|are you capable of|do you know how to) (?:currently )?(.+)$", p):
        return "can", _act(m[1])
    if m := re.match(r"(?:(?:are|would|will) you (?:currently )?(?:be )?(?:willing|open|ready|prepared|agreeable|happy|glad)(?: and able)? (to|for)|(?:would|will|do) you (?:be willing to )?(consider|agree to|accept)) (.+)$", p) if not re.match(r"do you accept", p) else None:
        said = re.sub(r"^(?:accept|consider|agree to) (?=(?:a|an|the)\b)|^(?:take|undergo|do|complete|submit to|consider) (?=(?:.*(?:test|check|screening|assessment|exam|verification))\b)", "", m[3])
        verb = said == m[3] and (re.match(r"(?:are|would|will) you (?:currently )?(?:be )?(?:willing|ready|prepared|happy|glad)", p) or said.split()[0].endswith("ing"))
        return "willing", _act(said) if verb else f"to | {_thing(said)}"
    if m := re.match(r"(?:are|would|will) you (?:currently )?(?:be )?(?:comfortable|ok|okay|fine)(?: (?:with|to|in|about))?(?: (?:be|being))?(?: (?:working|work\+ing)(?= (?:in|with|under|on|at)\b))?(?: (?:in|with|under|on|at)\b)? (.+)$", p):
        return "comfortable", _act(m[1]) if m[1].split()[0].endswith("ing") else f"to | {_thing(m[1])}"
    if re.fullmatch(r"are you (?:currently )?(?:employed|in employment|in a job|working)(?: currently)?|do you (?:currently )?have (?:a )?job(?: currently)?", p):
        return "be", "employed"
    if re.fullmatch(r"are you (?:currently )?(?:a )?(?:student|studying)(?: currently)?", p):
        return "be", "student"
    if m := re.match(r"(?:do you (?:currently )?(have|hold|possess|own)|are you in possession of|is there|are there) (.+?)(?: currently)?$", p):
        thing = _thing(re.sub(r" available to you\b", "", m[2]) if m[0].startswith("is") else m[2])
        own = re.match(r"(?:own|personal) ", thing)
        return "own" if m[1] == "own" or own else "have", thing[own.end():] if own else thing
    if m := re.match(r"are you (?:currently )?(?:a |an )?(.+?) certified$", p):
        return "have", _thing(m[1]) + " certification"
    if m := re.fullmatch(r"is your (degree|major|certification|experience) in (.+)", p):
        return "have", f"{_thing(m[2])} {m[1]}"
    if m := re.match(r"are you (?:currently )?hold\+ing (.+)$", p):
        return "have", _thing(m[1])
    if m := re.fullmatch(r"is your (\w+(?: \w+)?) (?!(?:in|on|at|of|for|to|a|an|the)\b)(\w+)", p):
        return "have", f"{_singular(m[2])} {_thing(m[1])}"
    if m := re.match(r"are you (?:currently )?([\w+]+ing)(?: (.+))?$", p):
        return "now", _act(f"{m[1]} {m[2] or ''}")
    if m := re.match(r"are you (?:currently )?(.+)$", p):
        return "be", _thing(m[1], False)
    if m := re.match(r"(do|did|will|would) you (?:currently |ever )?(.+)$", p):
        return m[1], _act(m[2])
    # ---- what, which, how many, why, how
    if m := re.match(r"(?:how many|what (?:is|was) the (?:total )?number of) (.+)$", p):
        if free := re.match(r"(.+?) are you (?:currently )?(?:able|available|free) to (.+)$", m[1]):
            return "number can", f"{_act(free[2])} | {_thing(free[1])}"
        said = re.match(rf"(.+?) (?:that )?(?:(have) you(?: ever)?|you (have)|(did) you|(do) you(?: currently)?|(can) you) (.+)$", m[1])
        if said and re.match(r"what", p) and said[4] is None and not said[3]:
            return "text", _thing(p, False)
        if said:
            aux = next(x for x in said.groups()[1:6] if x)
            return ("number", _thing(said[1])) if said[7] in ("have", "hold") and aux == "do" else (f"number {aux}", f"{_act(said[7])} | {_thing(said[1])}")
        if (past := re.fullmatch(r"(.+?) you ([\w+]+)", m[1])) and " was " in p:
            return "number did", f"{_act(past[2])} | {_thing(past[1])}"
        return "number", _thing(m[1], False)
    if m := re.match(r"(?:what|which) is your (?:preferred|favorite|ideal|desired) (.+)$", p) if not re.search(r"\bideal\b", p) else None:
        return "prefer", _thing(re.sub(r"^(?:work|job|office) (?=location)", "", m[1]))
    if m := re.match(r"(?:what|which) (.+?) (?:would|do) you (?:prefer|like|want) for (.+)$", p):
        return "prefer", f"{_thing(m[2])} {_thing(m[1])}"
    if m := re.match(r"(?:what|which) (.+?) (?:would|do) you (?:want|like) to (?:work|use|live)(?: (?:in|with|from|at|on))?$", p):
        return "prefer", _thing(m[1])
    if m := re.match(r"(?:what|which) (.+?) do you have (expertise)(?: in)?$", p):
        return "what", f"{m[2]} {_thing(m[1])}"
    if m := re.match(r"(?:what|which) (.+?) (?:are you (?:currently )?(?:seek\+ing|hoping for|after)|(?:would|do) you (?:like|want|desire))$", p):
        return "prefer", _thing(m[1])
    if m := re.match(r"(?:what|which) (time|date|day|shift) (?:would|do) you prefer to (\w+)$", p):
        return "prefer", f"{m[2]} {m[1]}"
    if m := re.match(r"(?:what|which) (.+?) (?:(?:do|would) you prefer(?: (?:to (?:work|use|live)|work\+ing|use\+ing|working|using))?(?: (?:in|with|from|at))?|do you (?:want to work in|like (?:(?:to )?(?:work|working|use|using|work\+ing|use\+ing)(?: (?:in|with|on))? )?(?:most|best)))$", p):
        return "prefer", _thing(m[1])
    if m := re.match(r"(?:what|which) (.+?) are you (?:currently )?(?:able|available|free) (?:to|for)(?: (.+))?$", p):
        return "which can", f"{_act(m[2] or 'work')} | {_thing(m[1])}"
    if m := re.match(r"(?:what|which) (.+?) (?:do you (?:currently )?(?:have|hold|possess))(?: currently)?$", p):
        return "what", _tools(_thing(m[1]))
    if m := re.match(r"(?:what|which) (.+?) (?:have you (?:ever )?|do you have (?:any )?experience )(.+)$", p):
        thing, did = m[1], m[2]
        most = re.search(r" (?:the )?most$", did)
        did = did[:most.start()] if most else did
        if (g := re.match(r"(.+) for (\w+(?: \w+)?)$", did)) and re.search(r"(?:tool|software|platform|framework|library|method)s?$", thing):
            did, thing = g[1], f"{g[2]} {thing}"
        did = re.sub(r"^(?:(?:use|work|using|with|in|on)(?:\+(?:ed|ing))?(?: (?:with|in|on|using))?)$", "with", did)
        return "which ever" + (" most" if most else ""), f"{did if did == 'with' else _act(did)} | {_tools(_thing(thing))}"
    if m := re.match(r"(?:what|which) (.+?) are you (?:currently )?(most |best )?(proficient|skilled|experienced|fluent|comfortable|familiar)(?: (?:in|with|at|using|use\+ing|work\+ing))*$", p):
        if m[3] == "familiar" and not m[2]:
            return "which do", f"v know |  | {_tools(_thing(m[1]))}"
        return "which good", f"{m[2] or ''}{ {'skilled': 'proficient', 'experienced': 'proficient'}.get(m[3], m[3])} | {_thing(m[1])}"
    if m := re.match(r"(?:what|which) (.+?) (do|did|can|are|were|would|will|have) you (?:currently )?(?!(?:have|hold)$)(.+?)(?: currently)?$", p):
        thing, did = m[1], m[3]
        if (g := re.match(r"(.+) for (\w+(?: \w+)?)$", did)) and re.search(r"(?:tool|software|platform|framework|library|method)s?$", thing):
            did, thing = g[1], f"{g[2]} {thing}"
        if did.startswith("consider "):
            return f"which {m[2]}", f"consider {_act(did[9:])} | {_tools(_thing(thing))}"
        return f"which {m[2]}", f"{_act(did)} | {_tools(_thing(thing))}"
    if m := re.match(r"(?:who (?:is|was) (?:your )?|what (?:is|was) the name of (?:the |your )?)(.+)$", p):
        return "who", ("was " if " was " in p[:14] or "what was" in p else "") + _thing(m[1])
    if m := re.match(r"(?:why are you|what (?:is|are) (?:your|the) (?:main )?reasons? for|what make you) (.+)$", p):
        return ("explain", _thing(m[1])) if re.match(r"(?:the|a|an|any|your) ", m[1]) and " reason" in p else ("why", _act(m[1]))
    if m := re.match(r"what (?:interests|attracts) you (?:about|in|to) (.+)$", p):
        return "why", _act("interested in " + m[1])
    if m := re.match(r"why (do|did) you (.+)$", p):
        return "why" if m[1] == "do" else "why did", _act(m[2])
    if m := re.match(r"(?:how would you )?rate your (.+)$", p):
        return "rate", _thing(m[1])
    if m := re.match(r"(describe|explain|tell about|tell|list|state|specify|how would you describe|(?:what|which) (?:is|are|was|were)) (.+)$", p):
        thing = _thing(re.sub(r"\btime (?:when |that |where )", "time ", m[2]))
        yours = bool(re.search(r"\b(?:you|your|i|my)\b", p))
        thing = re.sub(r"^(most challenging project|biggest challenge|biggest mistake|biggest problem) (?:that )?you (?:have )?(?:ever )?(?:work on|do|face|faced|make|encountered|had|have)$", r"\1", thing)
        if _STORY.search(thing) or thing.startswith("ideal "):
            return "what", thing
        if not yours and re.match(r"what|which", m[1]):
            return "text", _thing(p, False)
        said = {"tell about": "describe", "explain": "explain", "how would you describe": "describe"}.get(m[1], m[1])
        if said == "describe" and yours:
            return "what", thing  # "Describe your ..." and "What is your ...?" have the same true answer
        return ("describe" if said in ("describe",) else "explain" if said == "explain" else "was" if said.endswith(("was", "were")) else "what"), thing
    if len(p.split()) <= 6 and not re.match(rf"(?:{_AUX}|how|what|which|who|whose|why|when|where|i|you|we|to|if|the|from|in|on|at|for|with|as)\b", p) and "." not in p:
        return "what" if " " in p else "word", _thing(p)  # the bare noun phrase "Certifications held"; one word alone can mean anything
    return "text", _tools(_thing(p, p.startswith("how do you ")))


def _tools(thing: str) -> str:
    """'version control systems' and 'version control tools' are the same things."""
    return re.sub(r"(?<!operating) (?:system|software|solution)$", " tool", thing)


@lru_cache(maxsize=8192)
def _same_places(english: str) -> str:
    """Country names as ISO codes, read while capitals still tell 'US' from 'us'."""
    words, out, i = english.split(" "), [], 0
    while i < len(words):
        for size in range(min(4, len(words) - i), 0, -1):
            name = " ".join(words[i:i + size])
            core = name.strip("?,.;:()!")
            if core[:1].isupper() and (core.replace(".", "").isupper() or len(core) > 3) and (iso := _iso(core)):
                out.append(name.replace(core, f"country{iso.lower()}"))
                i += size
                break
        else:
            out.append(words[i])
            i += 1
    return " ".join(out)


# Words that exclude each other. Two questions that hold different words of one line are different questions.
_EXCLUDE = [{w: g for g in line.split("|") for w in g.split(",")} for line in (
    "current,currently,present|previous,former,last,past|next|first|expected|ideal|preferred", "hour,hours|day,days|week,weeks|month,months|quarter,quarters|year,years", "monday,mondays|tuesday,tuesdays|wednesday,wednesdays|thursday,thursdays|friday,fridays|saturday,saturdays|sunday,sundays",
    "january|february|april|june|july|august|september|october|november|december", "am|pm", "weekend,weekends|weekday,weekdays", "strength,strengths|weakness,weaknesses", "best|worst", "most|least", "biggest,largest,greatest|smallest", "success,successes|failure,failures",
    "remote,remotely|onsite|hybrid", "father|mother|brother|sister|spouse|son|daughter", "junior|senior", "$,usd|\u20ac,eur|\u00a3,gbp|\u20b9,inr|cad|chf|aud", "like|dislike", "before|after", "gross|net", "fixed|variable", "bachelor|master|doctorate|diploma",
    "small,smaller|large,larger,big,bigger", "read|write|speak", "member|leader", "manual|automated,automatic", "unit|integration", "hardware|software", "school|college", "often|once",
    "fulltime|parttime", "minimum|maximum", "more than|less than|at least|at most", "inch,inches|cm", "kg|lbs", "km|miles", "own|rent",
)]


def _excludes(a: str, b: str) -> bool:
    x, y = (f" {re.sub(r'full time', 'fulltime', re.sub(r'part time', 'parttime', t))} " for t in (a, b))
    for line in _EXCLUDE:
        one, two = ({g for w, g in line.items() if f" {w} " in t} for t in (x, y))
        if one and two and not one & two:
            return True
    return False


# What somebody did to the same thing, in groups of verbs that are never said for one another. A verb with many senses (take, do,
# have, get, run) is not here; verbs that may stand for one another share a group.
_DEEDS = {v: g for g, line in enumerate(("use operat", "sell", "buy purchas", "build develop design creat writ write program", "read", "teach train mentor", "study learn attend", "watch", "play", "eat", "drink", "need", "own", "know", "test", "hire recruit",
                                         "dismiss", "reject", "caus", "cancel", "borrow", "lend lent", "pay", "want", "avoid", "hate")) for v in line.split()}


def _another_deed(x: _Compared, y: _Compared) -> bool:
    """The same words around two verbs that never mean the same: "Do you drink alcohol?", "Do you sell alcohol?"."""
    verb = r"(?:v ([\w']+)|(with)) \| (.*)"
    m, n = re.fullmatch(verb, x.thing), re.fullmatch(verb, y.thing)
    if not (m and n and x.kind == y.kind):
        return False
    a, b = (_DEEDS.get(k[1] or "use") for k in (m, n))
    alike = [re.sub(r"^\| ", "", re.sub(r"\s+", " ", k[3]).strip()) for k in (m, n)]
    return a is not None and b is not None and a != b and alike[0] == alike[1]


def _turned_round(one: str, other: str) -> bool:
    """"From AWS to Azure" and "from Azure to AWS", "Python or Java" and "Python and Java"."""
    a, b = one.split(), other.split()
    return a != b and (sorted(a) == sorted(b) and {"from", "to"} <= set(a) or [w for w in a if w not in ("and", "or")] == [w for w in b if w not in ("and", "or")] and len(a) == len(b))


# He can, he is willing to, he does, he did: the same deed, never the same question. "Can you" and "are you willing to" are close.
_FACT_OR_NOT = [{"do", "can"}, {"do", "willing"}, {"do", "ever"}, {"do", "comfortable"}, {"now", "can"}, {"now", "willing"}, {"now", "did"}, {"ever", "can"}, {"ever", "willing"}, {"did", "can"}, {"did", "willing"}, {"do", "did"}, {"now", "ever"},
                {"have", "will"}, {"what", "was"}, {"which do", "which did"}, {"which can", "which did"}, {"number do", "number did"}, {"number do", "number can"}, {"why", "why did"}]

_YES_NO_KINDS = {"ever", "know", "can", "willing", "comfortable", "be", "have", "own", "now", "do", "did", "will", "would"}


class _Compared(NamedTuple):
    asked: Asked
    raw: str = ""            # English text in lower case, signs as words
    plain: str = ""          # the same with every opposite as its positive twin
    kind: str = ""           # _asks()
    thing: str = ""
    said: str = ""           # plain in the common words
    note: tuple = ()         # helper text and unit that may change the question
    choices: tuple = ()      # answers offered to a yes/no question that are more than Yes and No
    odd: bool | None = None  # an odd number of negations; None: nobody can tell
    here: bool = False       # about this employer or this posting


def _label(d: dict) -> dict:
    """The field with "> 5" and its relatives as words: a sign must not get lost, nor be taken for a section."""
    words = {">": "more than", "<": "less than", ">=": "at least", "\u2265": "at least", "=>": "at least", "<=": "at most", "\u2264": "at most"}
    return {**d, "label": re.sub(r"(>=|=>|<=|[<>\u2264\u2265]) ?(?=[$\u20ac\u00a3\u20b9]? ?\d)", lambda m: f" {words[m[1]]} ", str(d.get("label") or ""))}


def _compared(d: dict, job: dict) -> _Compared:
    parts = tuple(sorted((k, clean(d.get(k))) for k in ("label", "section", "hint", "parent", "unit", "format", "autocomplete", "trap") if d.get(k)))
    options = tuple(clean(o.get("text") if isinstance(o, dict) else o) for o in d.get("options") or ())
    place = tuple((k, str(job.get(k) or "")) for k in ("company", "title", "location", "country"))
    return _compared_once(parts, options, int(d.get("entry") or 0), tuple(clean(p) for p in d.get("peers") or ()), str(d.get("type") or ""), place)


@qc.cached_reading(maxsize=8192)
def _compared_once(parts: tuple, options: tuple, entry: int, peers: tuple, kind: str, place: tuple) -> _Compared:
    d, job = {**dict(parts), "options": [{"text": o} for o in options], "entry": entry, "peers": list(peers), "type": kind}, dict(place)
    d = _label(d)
    a = understand(d, job)
    at = split_label(d.get("label") or "")
    note = " ".join(x for x in (at["question"].partition("|")[2], at["hint"], str(d.get("hint") or ""), str(d.get("unit") or "")) if x)
    note = tuple(sorted({w for w in _plain(note).split() if w not in _HELPER_WORDS}))
    english = a.english
    company = clean(job.get("company"))
    if len(_fold(company)) > 2:
        english = re.sub(rf"(?<!\w){re.escape(company)}(?!\w)(?! \w*[A-Z])", "this company", english, flags=re.I)
    raw = _plain(_same_places(english))
    plain, odd = _positive(_DISLIKE.sub("do you dislike", raw))
    if _TAG.search(a.english):
        odd = 2
    said = plain
    for rx, to in (*_POLITELY, *_FOR_US, *_PEOPLE_RX):
        said = " ".join(rx.sub(to, said).split())
    here = "@" in said or a.shape == "consent" or a.scope.employer == "@job" or a.scope.place == "@job" or a.scope.country == "@job"
    for rx, to in _SAYINGS:
        said = " ".join(rx.sub(to, said).split())
    table, words = _one_words()
    said = words.sub(lambda m: table[m[0]], said)
    language = qc.options_language([{"text": o} for o in options]) or "en" if options else "en"
    yes_no = {"yes", "no"} <= {_fold(qc.option_english(o, language) or o) for o in options}
    if yes_no and not re.match(rf"(?:{_AUX}|how|what|which|who|why|when|where|tell|describe|explain|i|you|to|if)\b", said) and 2 <= len(said.split()) <= 5:
        said = "do you have " + said  # "Reliable internet?" beside Yes and No
    asks, thing = _asks(said)
    choices = tuple(sorted(_fold(o) for o in options)) if options and not yes_no and (a.wants == "yesno" or asks in _YES_NO_KINDS) else ()
    return _Compared(a, raw, plain, asks, thing, said, note, choices, None if odd > 1 or a.negated is None else bool(odd), here)


_RATES = re.compile(r"\b(?:rate|rating|scale|score|how (?:good|well|confident|satisfied|likely))\b", re.I)


def _scale(d: dict) -> tuple | None:
    """The ends of the scale a question wants a number of: "(1-5)", "from 1 (best) to 10"."""
    text = str(d.get("label") or "")
    ends = re.search(r"(?<![\d.,])(\d{1,3})\s*(?:\([^()]{1,20}\)\s*)?(?:-|\u2013|\u2014|to|/|out of)\s*(\d{1,3})(?![\d.,]*\d)", text) if _RATES.search(text) else None
    return (ends[1], ends[2]) if ends else None


def same_question(one: "dict | str", other: "dict | str", job: dict | None = None, other_job: dict | None = None) -> str:
    """Do two questions ask the same? SAME, DIFFERENT or UNKNOWN. one, other: a field descriptor (label, options, section,
    hint ...) or a plain label; job, other_job: the postings they stood in (company, title, location, country).

    SAME: every part of both was read and is equal, so a true answer to one is a true answer to the other. The caller still
    decides whether an answer may leave its employer or country, and whether it fits the box (choices, unit, length).
    DIFFERENT: a part that decides is not equal; no model may overrule that. UNKNOWN: ask a model or the owner.
    Readings are cached; the first reading of a text takes some milliseconds."""
    one, other = ({"label": x} if isinstance(x, str) else x for x in (one, other))
    job, other_job = job or {}, other_job if other_job is not None else job or {}
    x, y = _compared(one, job), _compared(other, other_job)
    a, b = x.asked, y.asked
    if a.shape not in ("question", "consent") or b.shape not in ("question", "consent"):
        return UNKNOWN
    if (scales := [_scale(q) for q in (one, other)])[0] != scales[1]:
        return DIFFERENT if all(scales) else UNKNOWN  # a 4 of 5 is no 4 of 10
    if (x.here or y.here) and job.get("company") and other_job.get("company") and _same_company(job["company"], other_job["company"]) is not True:
        return DIFFERENT  # "Have you worked for us?" on the form of somebody else
    if a.context != b.context or max(a.entry, 1) != max(b.entry, 1):
        return DIFFERENT if {a.subject, b.subject} in ({"me", "other"}, {"me", "me_past"}) else UNKNOWN
    if x.choices != y.choices:
        return UNKNOWN  # "Yes" is no complete answer where "Yes, 1-2 years" is offered
    numbers = [sorted(re.findall(r"(?<![^\W_])\d+(?:[.,]\d+)*", q.said)) for q in (x, y)]
    if numbers[0] != numbers[1] and sorted(re.findall(r"\d+", x.said)) == sorted(re.findall(r"\d+", y.said)):
        return UNKNOWN  # "M365" and "Microsoft 365"
    if numbers[0] != numbers[1] or _money_names(x.plain) != _money_names(y.plain) or _excludes(x.plain, y.plain):
        return DIFFERENT
    if _turned_round(x.said, y.said):
        return DIFFERENT
    if x.raw == y.raw and x.note == y.note and (x.kind != "word" or _bare_label(one) == _bare_label(other) or _translated(x, one) or _translated(y, other)):
        return SAME
    if "consent" in (a.shape, b.shape):
        return UNKNOWN  # what exactly somebody agrees to is never the same in other words
    known = [bool(q.topic) and not q.rest and not q.parts and q.negated is not None and q.topic != "protected" for q in (a, b)]
    if all(known):
        if a.topic != b.topic:
            return UNKNOWN if TOPICS[a.topic].fact == TOPICS[b.topic].fact or x.note != y.note else DIFFERENT
        if a.topic == "skill_presence" and x.kind != y.kind and "know" in (x.kind, y.kind):
            return UNKNOWN  # to know a tool is less than to have worked with it
        if a.topic == "skill_presence" and x.kind == y.kind == "ever" and x.thing != y.thing and x.thing.split(" | ")[1] == y.thing.split(" | ")[1]:
            return SAME if _same_experience(x.thing, y.thing) else UNKNOWN  # "working in a bank", "working with a bank"
        for topics, rx in _TELLS_MORE:
            if a.topic in topics and len({bool(rx.search(q.plain)) for q in (x, y)}) > 1:
                return UNKNOWN
        if a.topic == "university" and len({bool(re.search(r"\bschools?\b", q.said)) for q in (x, y)}) > 1:
            return UNKNOWN
        if a.scope.skill != b.scope.skill and (x.kind, x.thing) == (y.kind, y.thing) and replace(a.scope, skill="") == replace(b.scope, skill=""):
            return SAME  # nobody knows this skill, but it is the same one: "agile methods", "agile methodologies"
        return _same_topic(a, b)
    if x.odd is not None and y.odd is not None and x.odd != y.odd:
        return DIFFERENT
    if a.topic and a.topic == b.topic and _people(x) != _people(y):
        return DIFFERENT  # "Phone number", "Phone number of your doctor"
    if None in (x.odd, y.odd, a.negated, b.negated) or x.note != y.note or a.parts or b.parts or not x.thing or "word" in (x.kind, y.kind):
        return UNKNOWN
    if x.kind == y.kind == "ever" and _same_experience(x.thing, y.thing):
        return SAME
    if x.thing == y.thing:
        if x.kind == y.kind:
            return SAME
        if {x.kind, y.kind} == {"did", "ever"} and not _THEN.search(x.said) and not _THEN.search(y.said):
            return SAME  # "Did you complete ...?", "Have you completed ...?"
        if {x.kind, y.kind} in _FACT_OR_NOT:
            return DIFFERENT
    return DIFFERENT if _another_deed(x, y) or x.kind == y.kind and _turned_round(x.thing, y.thing) else UNKNOWN


# A word that one topic leaves out and that can change the answer: a client worked with a company, a contractor worked for it,
# neither was its employee; a passport can have expired.
_TELLS_MORE = ((("prev_employee",), re.compile(r"\bwith\b")), (("prev_employee",), re.compile(r"\b(?:employed|employees?)\b")), (("passport", "driving_licence"), re.compile(r"\b(?:valid|current)\b")))
_THEN = re.compile(r"\b(?:last|yesterday|ago|while|when|during|before|after|then|previous|former|past|there|that)\b")


def _same_experience(one: str, other: str) -> bool:
    """"Experience in customer support" is having worked in it, or with it. "Worked in a bank" is not "worked with a bank"."""
    (a, x), (b, y) = one.split(" | ", 1), other.split(" | ", 1)
    return x == y and (a == b or {a, b} in ({"exp", "in"}, {"exp", "with"}))


def _bare_label(d: dict) -> str:
    label = clean(d.get("label")).strip(" *:?.")
    return label if len(label) < 5 else label.casefold()  # "NIE" is a Spanish number, "Nie" is Polish for no


def _translated(x: _Compared, d: dict) -> bool:
    """A word that the tables translated has one meaning ("Anrede"), other than an English word alone ("Title")."""
    return _bare_label(d) != x.asked.english.strip(" *:?.").casefold() and _said_in(clean(d.get("label")))


def _said_in(label: str) -> bool:
    read = qc.canonical(label)
    return read.language != "en" and read.source == "table" and read.usable


_MONEY_NAMES = {"$": "usd", "dollar": "usd", "us dollar": "usd", "\u20ac": "eur", "euro": "eur", "\u00a3": "gbp", "pound": "gbp", "\u20b9": "inr", "rs": "inr", "rupee": "inr", "indian rupee": "inr", "\u00a5": "yen", "jpy": "yen", "dirham": "aed", "rmb": "cny"}


def _money_names(plain: str) -> set:
    found = re.findall(rf"(?:^|(?<=\s))(?:{_FOREIGN_MONEY}|\u20b9|inr|rs|(?:indian )?rupees?)(?=\s|$)", plain)
    return {_MONEY_NAMES.get(_singular(w), _singular(w)) for w in found}


def _people(x: _Compared) -> set:
    return {_singular(w) for w in re.findall(rf"\b(?:{_PEOPLE}|doctor|landlord|lawyer|witness|nurse|accountant|teacher)\b", x.said)}


def _same_topic(a: Asked, b: Asked) -> str:
    if a.negated != b.negated:
        return DIFFERENT
    s, t = a.scope, b.scope
    if (s.employer, s.place, s.country, s.skill, s.limit) != (t.employer, t.place, t.country, t.skill, t.limit):
        return DIFFERENT
    if s.period != t.period and a.topic in ("notice", "join_in"):
        return UNKNOWN  # "1 month" is no answer to "in days"
    money = [{"ctc": ""}.get(q.currency, q.currency) for q in (s, t)]
    if money[0] != money[1] or a.unit != b.unit:
        return UNKNOWN if a.wants == "money" and "" in money else DIFFERENT
    return SAME if a.wants == b.wants else UNKNOWN


# ------------------------------------------------------------------------------------------------ stored facts
def graduation_only(*around) -> bool:
    """Whether the words around a box ask for the first degree alone: "Graduation", not "Graduation / Post-graduation"."""
    said = [_fold(x) for x in around]
    return any(re.search(r"\bgraduation\b", x) for x in said) and not any(re.search(r"\b(?:post ?graduat\w+|p ?g|masters?)\b", x) for x in said)


_LEVELS = (("doctorate", r"doctorate|doctor|doctoral|ph ?d"), ("master", r"masters?|master s|post ?graduate|post ?graduation|pg"), ("bachelor", r"bachelors?|bachelor s|under ?graduate degree"),
           ("diploma", r"diploma"), ("associate", r"associates?|associate s"), ("vocational", r"vocational(?: training)?|apprenticeship|trade school|iti|berufsausbildung|ausbildung|grado medio"),
           ("high school", r"high school|higher secondary|12th|hsc|intermediate"))
_RANK = {"high school": 1, "vocational": 1.5, "associate": 2, "diploma": 2, "bachelor": 3, "master": 4, "doctorate": 5}


_LEVEL_NAMES = {"high school": "High school", "vocational": "Vocational training", "associate": "Associate degree", "diploma": "Diploma", "bachelor": "Bachelor's degree", "master": "Master's degree", "doctorate": "Doctorate"}
_LEVEL_OF_DEGREE = {**dict.fromkeys(("btech", "be", "bsc", "bca", "bcom", "ba"), "bachelor"), **dict.fromkeys(("mtech", "me", "msc", "mca", "mba"), "master"), "diploma": "diploma"}


def _level(text) -> str:
    folded = re.sub(r" (?:or equivalent|completed)$", "", _fold(text))
    halves = [p for p in re.split(r"\s*/\s*", clean(text)) if p]
    if len(halves) == 2:  # "Graduate / Bachelor's": the same level by two names
        named = {_level(p) or ("bachelor" if _fold(p) in ("graduate", "graduation", "undergraduate", "under graduate", "ug") else "") for p in halves}
        return named.pop() if len(named) == 1 else ""
    return next((name for name, rx in _LEVELS if re.fullmatch(rf"(?:{rx})(?: (?:degree|level{'|diploma' if name == 'high school' else ''}))?", folded)), "")


def _level_of(text) -> str:
    """The level a stored text stands for: "Bachelor's" and "B.Tech Computer Science" are both a bachelor. '' when nobody can tell."""
    return _level(text) or _LEVEL_OF_DEGREE.get(_degree(text, whole=False), "")


def _own_education(F: dict) -> tuple:
    """His level and then his degree, each only as far as they agree: a B.Tech of a Master is not his highest level."""
    level, degree = (str(F.get(k) or "").strip() for k in ("degree_level", "degree"))
    named, own = _level_of(level), _level_of(degree)
    # A trade certificate (ITI) he calls a diploma: a list that has "Vocational training" means that one.
    if named == "diploma" and re.match(r"(?:iti|industrial training institute)\b", _fold(degree)):
        return ("Vocational training", level)
    if named and own and named != own:
        return (level,)
    return tuple(x for x in (level or _LEVEL_NAMES.get(own, ""), degree) if x)


_SECONDARY_NAME = re.compile(r"\b(?:high|secondary) school\b|\b(?:(?:jr|junior|p ?u) college|sixth form|higher secondary|pre ?university)\b")
_SECONDARY = re.compile(r"(?<!post )\bsecondary\b|\b(?:high school|intermediate|sixth form|pre ?university|(?:jr|junior|p ?u) college|p ?u ?c|hsc|ssc|sslc|10th|12th)\b")
_TERTIARY = re.compile(r"\b(?:bachelor|master|doctorate|b ed|m ed|b ?tech|m ?tech)\b")


def school_fits(F: dict, asked: str, limit: str = "") -> bool:
    """Whether the stored school answers the question: no year asked too, a finished or first degree, a university or college."""
    if re.search(r"\byyyy\b", asked, re.I):
        return False
    if re.search(r"\bgraduat(?:e|ed) from\b", asked, re.I):
        year = number(F.get("grad_year"), 2200)  # of the stored school itself; a later course may still run
        if year is None or year >= date.today().year:
            return False  # nothing shows that he has finished
    if limit == "bachelor" and _level(F.get("degree_level")) != "bachelor":
        return False  # the stored school is the one of his highest degree
    if not re.search(r"\b(?:universit\w+|college)\b", asked, re.I) or re.search(r"\bschools?\b", asked, re.I):
        return True
    if _SECONDARY_NAME.search(_fold(F.get("university"))):
        return False
    level, degree = (str(F.get(k) or "") for k in ("degree_level", "degree"))
    if _RANK.get(_level_of(degree), 0) >= _RANK["bachelor"] or _TERTIARY.search(_fold(degree)):
        return True  # the level may name what he finished last, the degree what he studies or holds
    if named := _level_of(level):
        return named != "high school"
    said = _fold(level) or _fold(degree)  # the degree speaks only when no level is stored
    if _level_of(level or degree) == "high school":
        return False
    return bool(_TERTIARY.search(said)) or not _SECONDARY.search(said)


def _yes(value) -> bool | None:
    return value if isinstance(value, bool) else {"yes": True, "true": True, "no": False, "false": False}.get(_fold(value))


def _company(name) -> str:
    return " ".join(re.sub(r"\b(?:private|pvt|limited|ltd|llp|llc|inc|incorporated|corp|corporation|co|company|plc|gmbh|ag|sa|bv|nv|pte|pty|india|technologies|technology|solutions|services|group|holdings)\b", " ", _fold(name)).split())


def _rule(F: dict, name: str) -> bool:
    rules = F.get("answer_rules")
    return isinstance(rules, dict) and _yes(rules.get(name)) is True


def _role(title) -> str:
    """A job title without its grade and without notes: 'Senior DevOps Engineer II (Remote) - AWS' -> 'devops engineer'."""
    title = clean(title)
    name, *rest = re.split(r"\s*[|,;:\u2013\u2014]\s*|\s+-\s*|\s*-\s+", re.sub(r"[(\[][^)\]]*[)\]]", " ", title))
    notes = [*rest, *re.findall(r"[(\[]([^)\]]*)[)\]]", title)]
    role = _plain_role(name)
    # Whatever else stands there may be a second role ("DevOps Engineer | Data Engineer", "DevOps Engineer (Sales)").
    return role if all(_plain_role(n) in ("", role) or _is_note(n) for n in notes) else ""


_GRADES = ("senior", "sr", "junior", "jr", "i", "ii", "iii", "iv")
_NOTE_WORDS = frozenset("""remote hybrid onsite on site office wfh wfo work working from home full part time fulltime permanent contract contractor contractual c2h fte temporary freelance hire to
    immediate joiner joiners joining only urgent urgently hiring opening openings opportunity job position role req requisition id ref no number m f d w x h all genders any gender day night rotational general us uk shift
    level grade l band senior sr junior jr mid entry years year yrs yr exp experience min minimum months month days lpa and or in of the for with a an location based pan""".split())


# In the vocabulary of skills, and yet a field of work of its own: "DevOps Engineer (Sales)".
_FIELDS = re.compile(r"\b(?:sales|marketing|support|testing|qa|finance|accounting|accounts|hr|human resources|recruit\w*|operations|training|teaching|management|consulting|design|research|security|legal|procurement|logistics|nursing|data)\b")


def _plain_role(name: str) -> str:
    return " ".join(w for w in _fold(name).split() if w not in _GRADES)


def _is_note(text: str) -> bool:
    """A place, a tool, a work mode or a reference number beside a job title, and nothing that could be a role."""
    if _iso(text) or _home_of(text) or _state_of(text):
        return True
    if _FIELDS.search(_fold(text)):
        return False
    if _known_skill(_fold(text)):
        return True
    names = re.split(r"\s*(?:[/&+,]|\band\b|\bor\b)\s*", clean(text))
    return all(_iso(n) or _home_of(n) or _known_skill(_fold(n)) or all(w in _NOTE_WORDS or re.search(r"\d", w) or _known_skill(w) or _home_of(w) for w in _fold(n).split()) for n in names)


def _same_company(a, b) -> bool | None:
    """True for one employer, False for clearly different names, None when they only share words. "Harbour Bank" and "Meadow
    Bank" share only what kind of business they are: two employers. A shared proper name ("Harbour Foods") is not settled."""
    a, b = _company(a).split(), _company(b).split()
    shared = set(a) & set(b)
    if not a or not b or set(a) == set(b) or not shared:
        return None if not a or not b else set(a) == set(b)
    own = [[w for w in x if w not in shared and w not in qc.data.WORDS] for x in (a, b)]
    return False if a[0] not in shared and b[0] not in shared and all(own) and all(w in qc.data.WORDS for w in shared) else None


def _limit(limit: str) -> tuple[str, float, str]:
    m = re.fullmatch(r"(<=|>=|<|>)([\d.]+) ?(\S*)", limit)
    return (m[1], float(m[2]), m[3]) if m else ("", 0.0, "")


def _meets(value: float, limit: str, unit: str) -> bool | None:
    sign, bound, named = _limit(limit)
    if not sign:
        return None
    bound = _convert(bound, _unit_word(named) or unit, unit)
    return {"<=": value <= bound, ">=": value >= bound, "<": value < bound, ">": value > bound}[sign]


def _authorized(F: dict, country: str) -> bool | None:
    """May he work in this country? Only what the profile states; a plain Yes is about the home country."""
    stored, home = F.get("work_auth"), _countries_in(F.get("country"))
    plain = _yes(stored)
    if plain is not None:
        return plain if country in home else None
    if isinstance(stored, dict):
        named = {iso: _yes(v) for k, v in stored.items() for iso in _countries_in(k)}
        return named.get(country)
    text = _fold(stored)
    if text:
        sure = (":" not in str(stored) and re.search(r"\b(?:authori[sz]ed|eligible|permitted|allowed|citizen|citizenship|permanent resident|right to work)\b", text)
                and not re.search(r"\b(?:not|no|never|without|can|cannot|unable|except|only|needs?|requires?|requiring|sponsor\w*|visa|permit|pending|expir\w*|previous\w*|former\w*|past|was|were|had|until|till|will|after|soon|future|valid|(?:19|20)\d\d)\b", text))
        return True if sure and country in _countries_in(stored) else None
    return True if country in home and country in _countries_in(F.get("nationality")) | ({"IN"} if _fold(F.get("nationality")) == "indian" else set()) else None


_AUTH_WORDS = set("i am a an the and or of in to for only legally currently fully authorized authorised eligible permitted allowed citizen citizenship permanent resident have right work without any restrictions yes".split())


def _outside(F: dict, country: str) -> bool:
    """The profile names every country he may work in, and this is none of them. Not when it says anything more
    ("India and the EU", "until 2027"): then nobody can tell what that covers."""
    stored = F.get("work_auth")
    if stored is None or stored == "":
        return False
    read = [] if _yes(stored) is not None else [_countries_and_rest(k) for k in (stored if isinstance(stored, dict) else [stored])]
    said = set().union(*(found for found, _ in read))
    allowed = {iso for iso in said | _countries_in(F.get("country")) if _authorized(F, iso)}
    return bool(allowed) and country not in said | allowed and all(w in _AUTH_WORDS for _, rest in read for w in rest)


def _permission(F: dict, countries: set) -> tuple[bool | None, bool | None]:
    """(may he work there, does he need a sponsor) for every country of a job; None where they differ or nobody knows."""
    both = []
    for country in countries:
        allowed, needs = _authorized(F, country), None
        stored = _yes(F.get("sponsorship")) if country in _countries_in(F.get("country")) else None
        if stored is not None:
            needs = stored
        elif _rule(F, RULE_SPONSOR):
            allowed = False if allowed is None and _outside(F, country) else allowed
            needs = None if allowed is None else not allowed
        said = (F.get("sponsorship_in") or {}).get(country)
        if stored is None and said is not None:
            needs = said  # what he wrote for this very country counts before any rule
        both.append((allowed, needs))
    allowed, needs = ({x[i] for x in both} for i in (0, 1))
    return (allowed.pop() if len(allowed) == 1 else None), (needs.pop() if len(needs) == 1 else None)


def _notice(F: dict) -> float | None:
    """Days until he can start. While he serves notice the number in the profile is no longer the time left, and the last
    working day still belongs to the old employer: he is free on the day after."""
    if _yes(F.get("serving_notice")) is True:
        left = _date(F.get("last_working_day"))
        return max(0, (left - date.today()).days + 1) if left else None
    return number(F.get("notice_days"), 365)


_MODES = {"remote": ("remote", "remotely", "from home", "work from home", "wfh", "fully remote", "100 remote"), "hybrid": ("hybrid",),
          "onsite": ("onsite", "on site", "fully on site", "fully onsite", "from office", "from the office", "work from office", "in office", "office", "wfo"),
          "any": ("any", "flexible", "i am flexible", "im flexible", "no preference", "open to any", "open to all", "all", "any of the above", "all of the above", "remote hybrid or onsite", "remote hybrid or on site")}


def _mode(text) -> str:
    return next((k for k, names in _MODES.items() if _fold(text) in names), "")


_DECLINE = re.compile(r"\b(?:prefer not|decline|(?:do not|don t) (?:wish|want) to (?:answer|say|disclose|self identify)|rather not|choose not|not to (?:say|answer|disclose)|undisclosed)\b")


_IT_ROLE = re.compile(r"\b(?:it|software|developer|programmer|devops|sre|cloud|platform engineer|web|data (?:engineer|scientist|analyst)|database|network|systems? (?:engineer|administrator|admin|analyst)|site reliability|"
                      r"cyber ?security|information security|full ?stack|front ?end|back ?end|qa|test automation|machine learning|infrastructure)\b")


def fact_for(a: Asked, F: dict, job: dict) -> Fact | None:
    """The stored fact that answers this question completely, or None. The only door to the profile."""
    job = job or {}
    if a.shape != "question" or a.subject != "me" or a.negated is None or a.rest:
        return None
    if a.parts:
        found = tuple(fact_for(p, F, job) for p in a.parts)
        if a.scope.limit in ("either", "both") and not a.negated:  # one Yes or No for "here, or if not, would you move?"
            said = [f.value if f and f.type == "yesno" else None for f in found]
            # "If not" gives a second way to a Yes only where moving there makes up for not living there. "Do you need a visa? If not, would you move?" has no one answer.
            sure = True in said and (a.parts[0].topic, a.parts[1].topic) == ("based_in", "relocate") if a.scope.limit == "either" else said[0] is False
            return Fact(a.parts[0].topic, "yesno", a.scope.limit == "either", source="profile") if sure else None
        if None in found or a.negated or all(p.wants == "yesno" for p in a.parts):
            return None  # two yes/no questions have no one answer
        return Fact("", "parts", found)
    if a.topic in ALWAYS_ASKED:
        return None
    if not a.topic or a.negated and a.wants != "yesno" and a.topic not in ("disability", "veteran"):
        return None
    F = {**F, "qa": None}  # saved answers have their own reader (form_qa.saved)
    s, home = a.scope, _countries_in(F.get("country"))

    def fact(kind, value, unit="", source="", **scope):
        return None if value is None or value == "" or value == [] or value == () else Fact(a.topic, kind, value, unit, Scope(**scope), source or (TOPICS[a.topic].fact if a.topic in TOPICS else "profile"))
    key = TOPICS[a.topic].fact
    if a.topic in ("skill_years", "skill_presence", "skill_threshold"):
        names = s.skill.split(", ")
        years = [verified_skill_years(F, name) for name in names]
        if a.topic == "skill_presence":
            if s.limit == "strong":
                return None  # a duration proves experience, not its depth
            listed = {skill_key(x) for x in verified_skills(F)}
            if len(names) > 1 and not all(y is not None or n in listed or _known_skill(n) for n, y in zip(names, years)):
                return None  # "Java and why": the part nobody knows is not a skill
            has = [(True if n in listed else None) if y is None else y > 0 for n, y in zip(names, years)]
            first, other = (True, False) if s.limit == "any" else (False, True)
            return fact("yesno", first if first in has else None if None in has else other)
        if None in years:
            return None
        return fact("yesno", _meets(years[0], s.limit, "years")) if a.topic == "skill_threshold" else fact("number", min(years), "years")
    if a.topic in ("years", "relevant_years"):
        years = number(F.get("years"), 60)
        if years is None:
            return None
        if s.skill == "it" and not _IT_ROLE.search(_fold(F.get("title"))):
            return None  # an accountant's years are no years in IT
        if s.limit == "relevant":
            own = _rule(F, RULE_RELEVANT) and _role(job.get("title")) and _role(job.get("title")) == _role(F.get("title"))
            return fact("number", years, "years") if own else None
        return fact("yesno", _meets(years, s.limit, "years")) if s.limit else fact("number", years, "years")
    longer = "or longer" if _rule(F, RULE_LONGER_NOTICE) else ""
    if a.topic in ("notice", "has_notice", "notice_limit"):
        days = number(F.get("notice_days"), 365)
        return None if days is None else fact("yesno", days > 0) if a.topic == "has_notice" else fact("yesno", _meets(days, s.limit, "days")) if a.topic == "notice_limit" else fact("duration", days, "days", limit=longer)
    if a.topic in ("join_in", "join_within"):
        days, day = _notice(F), _date(F.get("earliest_start_date"))
        later = number(F.get("start_after_days"), 730)
        if F.get("start_unclear") and not day and later is None:
            return None
        wait = [d for d in (days, (day - date.today()).days if day and day > date.today() else None, later) if d is not None]
        if not wait:
            return None
        earliest = max(wait)
        return fact("duration", earliest, "days", limit=longer) if a.topic == "join_in" else fact("yesno", _meets(earliest, s.limit, "days"))
    if a.topic == "join_now":
        stored, days, day = _yes(F.get(key)), _notice(F), _date(F.get("earliest_start_date"))
        if day and day > date.today():
            return fact("yesno", False)
        return fact("yesno", stored if stored is not None else None if days is None else days == 0)
    if a.topic == "start":
        day, days = _date(F.get(key)), _notice(F)
        later = number(F.get("start_after_days"), 730)
        if later is not None and days is not None:
            days = max(days, later)  # "two months after an offer": never earlier than his notice period allows
        elif not day and (later is not None or F.get("start_unclear")):
            return None  # he wrote something about his start that nobody here can work out
        if day and day < date.today():
            day = None  # a date that has passed says nothing about the next start
        if day and _yes(F.get("serving_notice")) is True and days is not None and (day - date.today()).days < days:
            day = None  # he can not start while he still works for the old employer
        return None if not day and days is None else fact("start", (day.isoformat() if day else "", days))
    if a.topic == "last_day":
        day = _date(F.get(key))
        if day and day < date.today() and _yes(F.get("serving_notice")) is False and _fold(F.get("company")) and F.get("currently_employed") is not False:
            return None  # a day left over from an older job: he works, and has not resigned
        return fact("date", day.isoformat()) if day else None
    if a.wants == "money":
        amount = number(F.get(key), 10**10)
        place = _job_country(job)
        foreign = place and place != "IN"
        rupees = s.currency == "INR" or not foreign and (s.currency == "ctc" or not s.currency and place == "IN")
        return fact("money", amount, "INR/year", currency="INR") if amount is not None and rupees else None
    if a.topic in ("work_auth", "auth_no_sponsorship", "sponsorship"):
        countries = _job_countries(job) if s.country in ("", "@job") else {s.country}
        allowed, needs = _permission(F, countries)
        if a.topic == "sponsorship":
            return fact("yesno", needs)
        if a.topic == "work_auth":
            return fact("yesno", allowed, country=", ".join(sorted(countries)), limit="without sponsorship" if allowed and needs is False else "")
        return fact("yesno", None if allowed is None or needs is None else allowed and not needs)
    if a.topic == "relocate":
        willing = _yes(F.get(key))
        if s.limit == "costs not paid" and not _rule(F, RULE_UNPAID_MOVE):
            return None
        if willing and s.place:
            place = _job_country(job) if s.place == "@job" else _iso(s.place) or CITY_COUNTRY.get(_city(s.place)) or ("IN" if s.place in _HOME_STATES else "")
            if not place and _fold(s.place) in _fold(job.get("location")):
                place = _job_country(job)
            if place not in home and s.place != "@job" or place and place not in home:
                return None  # moving abroad is more than the profile says
        return fact("yesno", willing)
    if a.topic == "based_in":
        place, city = _city(s.place), _city(F.get("city"))
        if iso := _iso(s.place):
            return fact("yesno", iso in home) if home else None
        if s.place == "@job" or not city:
            return None
        if place in (city, _fold(F.get("state"))):
            return fact("yesno", True)
        # "No" only between two cities known to be different; "Mumbai" and "Navi Mumbai" are too close to call.
        return fact("yesno", False) if place in CITY_COUNTRY and city in CITY_COUNTRY and not set(place.split()) & set(city.split()) else None
    if a.topic in ("work_mode", "work_mode_ok", "work_mode_wish"):
        mode = _mode(F.get(key))
        if not mode:
            return None
        if a.topic == "work_mode_wish":  # what he would like is what he named himself; "any" is no wish
            return fact("yesno", True) if mode == s.limit else None
        if a.topic == "work_mode":
            order = [m for m in (_mode(job.get("work_mode")), "remote", "hybrid", "onsite") if m and m != "any"]
            return fact("list", tuple(dict.fromkeys(("any", *order))) if mode == "any" else (mode,))
        accepted = {_city(x) for x in [F.get("city"), *(F.get("preferred_locations") or [])]}
        if s.place and _city(s.place) not in accepted:
            return None
        return fact("yesno", True) if mode in ("any", s.limit) else None  # preferring one mode is not refusing another
    if a.topic == "travel_percent":
        return fact("number", number(F.get(key), 100), "%")
    if a.topic == "travel_ok":
        share = number(F.get(key), 100)
        return None if share is None else fact("yesno", _meets(float(_limit(s.limit)[1]), f"<={share:g} %", "%") if s.limit else share > 0)
    if a.topic == "citizen":  # another nationality is not denied: he may have two
        return fact("yesno", True) if s.country and s.country == _fold(F.get("nationality")) else None
    if a.topic == "passport" and s.country and s.country != _fold(F.get("nationality")):
        return None  # a passport of a country that is not known to be his
    if a.topic == "full_time":
        types = F.get(key) or []
        types = [types] if isinstance(types, str) else types
        return fact("yesno", any(re.fullmatch(r"full ?time(?: employment)?", _fold(t)) for t in types)) if types else None
    if a.topic == "adult":
        return fact("yesno", _yes(F.get(key)), limit=">=18 years")
    if a.topic in ("prev_employee", "current_employee"):
        return _employment(a, F, job, fact)
    if a.topic == "certifications":
        held = F.get(key) or []
        return fact("list", tuple(clean(x) for x in held)) if isinstance(held, (list, tuple)) and all(isinstance(x, str) and clean(x) for x in held) else None
    if a.topic in ("gender", "pronouns", "disability", "veteran", "protected"):
        stored = str(F.get(key) or "").strip() if key else ""
        if not stored or _DECLINE.search(_fold(stored)):
            return fact("decline", "Prefer not to say")
        return fact("yesno", _yes(stored)) if _yes(stored) is not None else fact("text", stored)
    if a.topic == "degree_level":
        return fact("level", _own_education(F))
    if a.topic == "degree":  # a list under "Degree" may hold names ("B.Tech") or levels ("Bachelors")
        name, own = str(F.get(key) or "").strip(), _own_education(F)
        return fact("level", (name, *(x for x in own if x != name)) if name in own else (name,) if name else own, limit="" if name else "level only")
    if a.topic == "has_degree":
        own, asked = _level(F.get(key)), _level(re.sub(r" 's", "s", re.sub(r" or (?:higher|above)$", "", s.limit)))
        if not own or not asked:
            return None
        if s.period == "completed" and own == asked and (number(F.get("grad_year"), 2200) or 9999) >= date.today().year:
            return None  # the level may be the one he is still studying for
        return fact("yesno", _RANK[own] >= _RANK[asked] if s.limit.endswith(("higher", "above")) or _RANK[own] <= _RANK[asked] else None if own != asked else True)
    if a.topic == "university" and not school_fits(F, a.english, s.limit):
        return None
    if a.topic == "grad_year" and F.get("currently_studying") and F.get("expected_grad_year") and str(F.get("expected_grad_year")) != str(F.get(key) or ""):
        return None  # finished school year vs expected degree year: ask instead of picking the wrong one
    if a.topic == "graduated":
        year = number(F.get(key), 2200)
        return None if year is None or year == date.today().year else fact("yesno", year < date.today().year)
    if a.topic == "gpa":
        stored = str(F.get(key) or "").strip()
        points = number(stored.rstrip("% "), 100)
        wrong_scale = a.unit == "%" and "%" not in stored or s.limit and ("%" in stored or not points or points > 10)
        return None if points is None or wrong_scale else fact("text", stored)
    if a.topic in ("languages", "language_level", "speaks"):
        entries = [re.split(r"\s*(?:[-:\u2013]|\()\s*", str(x), maxsplit=1) for x in F.get(key) or []]
        if a.topic == "languages":
            return fact("list", tuple(str(x) for x in F.get(key) or []))
        mine = next((e for e in entries if _fold(e[0]) == s.skill), None)
        if a.topic == "speaks":
            return fact("yesno", True if mine else None)
        return fact("text", mine[1].rstrip(") ").strip()) if mine and len(mine) > 1 else None
    if a.topic == "hear":
        stored = str(F.get(key) or "").strip()
        source = _fold(job.get("source"))
        names = (stored,) if stored else {"linkedin": ("LinkedIn",), "naukri": ("Naukri", "Naukri.com")}.get(source) or (
            ("Company website", "Company career page", "Careers page", "Corporate website") if source.startswith("career") else ())
        boards = ("Job board", "Job boards", "Online job board", "Job portal", "Job site") if source in ("linkedin", "naukri") and not stored else ()
        return fact("list", names + boards, source="how_did_you_hear" if stored else "job source") if names else None
    if a.topic == "preferred_locations":
        places = tuple(str(x) for x in F.get(key) or [])
        return fact("list", tuple(p for p in places if not _mode(p)) if re.search(r"\bcit(?:y|ies)\b", a.english, re.I) else places)  # "Remote" is no city
    if a.topic == "skills":
        return fact("list", tuple(verified_skills(F)))
    if a.topic == "portfolio":
        return fact("url", str(F.get(key) or ""))
    if a.topic == "phone_code":
        code = locale_options.calling_code(F.get("phone"), F.get("country"))
        return fact("code", f"+{code}") if code else None
    if a.topic == "city":
        return fact("place", str(F.get(key) or "").strip(), place=str(F.get("state") or ""), country=str(F.get("country") or ""))
    if a.wants == "yesno":
        return fact("yesno", _yes(F.get(key)))
    return fact({"name": "text", "place": "place", "choice": "text", "year": "text"}.get(a.wants, a.wants), str(F.get(key) or "").strip())


def _employment(a: Asked, F: dict, job: dict, fact):
    """Worked for / works for a named employer: from the list of employers, which rules out only complete strangers."""
    company = job.get("company") if a.scope.employer == "@job" else a.scope.employer
    if not _fold(company):
        return None
    now = _same_company(company, F.get("company")) if _fold(F.get("company")) else False
    if a.topic == "current_employee":
        return fact("yesno", now if a.scope.employer == "@job" and _fold(F.get("company")) else True if now else None)
    past = [x for x in F.get("past_employers") or [] if _fold(x)]
    seen = {now, *(_same_company(company, x) for x in past)}
    if True in seen:
        return fact("yesno", True)
    supplied = next((v for k, v in (F.get("employer_answers") or {}).items() if _fold(k) == _fold(company)), {})
    confirmed = _yes(supplied.get("previously_employed")) if isinstance(supplied, dict) else None
    if confirmed is not None or None in seen:
        return fact("yesno", confirmed)
    if a.scope.employer != "@job":
        return None  # "the Big Four", "Indian clients": a stranger may as well be a kind of employer
    return fact("yesno", False) if past or _fold(F.get("company")) and _yes(F.get("previously_employed_here")) is not None else None


# ------------------------------------------------------------------------------------------------ numbers and intervals
_UNITS = {"days": r"days?", "weeks": r"weeks?|wks?", "months": r"months?|mos?|mths?", "years": r"years?|yrs?|y", "lakh": r"lpa|lakhs?|lacs?|l", "thousand INR": r"thousands?|k", "crore": r"crores?|cr", "%": r"%|percent(?:age)?"}
_DAYS = {"days": 1, "weeks": 7, "months": 30, "years": 365}
_RUPEES = {"INR/year": 1, "INR": 1, "INR/month": 12, "lakh": 100000, "thousand INR": 1000, "crore": 10000000}


def _unit_word(word: str) -> str:
    return next((u for u, rx in _UNITS.items() if re.fullmatch(rx, word or "")), "")


def _convert(n: float, have: str, want: str) -> float:
    """Exact conversion. Raises ValueError between things that cannot be compared."""
    if have == want or not have or not want:
        return n
    if {have, want} == {"months", "years"}:
        return round(n / 12 if have == "months" else n * 12, 9)
    for table in (_DAYS, _RUPEES):
        if have in table and want in table:
            return round(n * table[have] / table[want], 9)
    raise ValueError(f"{have} is not {want}")


_AMOUNT = r"(\d+(?:\.\d+)?) ?({u})?".format(u="|".join(f"(?:{x})" for x in _UNITS.values()))
_INTERVALS = [(re.compile(p), k) for p, k in (
    (rf"(?:between )?{_AMOUNT} ?(?:-|to|and) ?{_AMOUNT}", "range"),
    (rf"(?:more than|over|above|greater than|>) ?{_AMOUNT}", "above"), (rf"(?:at least|minimum|min|from|>=) ?{_AMOUNT}", "from"),
    (rf"{_AMOUNT} ?(?:\+|plus|(?:or|and) (?:more|above|over|longer|higher))", "from"), (rf"{_AMOUNT} ?\+ ?({'|'.join(_UNITS.values())})", "from"),
    (rf"(?:less than or equal to|equal to or less than) ?{_AMOUNT}", "upto"), (rf"(?:greater|more) than or equal to ?{_AMOUNT}", "from"),
    (rf"(?:less than|under|below|fewer than|<) ?{_AMOUNT}", "below"), (rf"(?:up ?to|within|maximum|max|at most|not more than|no more than|<=) ?{_AMOUNT}", "upto"),
    (rf"{_AMOUNT} ?(?:or|and) (?:less|below|under|fewer|earlier)", "upto"), (_AMOUNT, "point"),
)]
_ZERO = re.compile(r"immediate(?:ly)?(?: joiner| available| joining)?|available immediately|can join immediately|no notice(?: period)?|no experience|fresher|none")


_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_COUNTS = {**{w: int(n) for w, n in _NUMBER_WORDS.items()}, **{w: i for i, w in enumerate("thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 13)}, **_TENS, "fourty": 40}
_COUNT_RX = re.compile(rf"\b(?:({'|'.join(_TENS)})[ -](one|two|three|four|five|six|seven|eight|nine)|({'|'.join(_COUNTS)}))\b")


def interval(text: str, unit: str = "") -> tuple[float, float, bool, bool] | None:
    """(low, high, low included, high included) in `unit`, for a text that is an amount or a range and nothing else."""
    out = re.sub(r"(?<=\d),(?=\d)", "", clean(text).casefold()).replace("\u2013", "-").replace("\u2014", "-").replace("\u2265", ">=").replace("\u2264", "<=")
    if _ZERO.fullmatch(out.strip(" .")):
        return None if out.strip(" .") == "none" else (0.0, 0.0, True, True)
    monthly = bool(re.search(r"\bper month\b|\bmonthly\b|/ ?month\b|\bp\.?m\b", out)) and unit in _RUPEES
    out = re.sub(r"\bper (?:month|annum|year)\b|\bmonthly\b|/ ?(?:month|year|annum)\b|\bp\.?[am]\b\.?|\u20b9|\binr\b|\brs\b\.?|\brupees?\b", " ", out)
    out = re.sub(r"\b(?:of|experience|exp|notice|period|ctc|salary)\b\.?|[()]", " ", out)
    out = re.sub(r"\ba(?= (?:day|week|month|year))", "1", _COUNT_RX.sub(lambda m: str(_COUNTS[m[3]] if m[3] else _TENS[m[1]] + _COUNTS[m[2]]), out))
    out = re.sub(r"\b(yrs?|mos?|mths?|wks?)\.", r"\1", out)
    out = " ".join(out.split()).strip(" .")
    for rx, kind in _INTERVALS:
        m = rx.fullmatch(out)
        if not m:
            continue
        named = [_unit_word(x) for x in m.groups() if x and not re.fullmatch(r"[\d.]+", x)]
        numbers = [float(x) for x in m.groups() if x and re.fullmatch(r"[\d.]+", x)]
        units = [named[0], named[-1]] if named else ["", ""]
        if monthly:
            units = ["INR/month"] * 2 if not named else [""] * 2
        try:
            low, high = _convert(numbers[0], units[0], unit), _convert(numbers[-1], units[1], unit)
        except ValueError:
            return None
        if kind == "range":
            return (low, high, True, True) if low <= high else None
        return {"above": (low, math.inf, False, False), "from": (low, math.inf, True, False), "below": (0.0, low, True, False), "upto": (0.0, low, True, True), "point": (low, low, True, True)}[kind]
    return None


def _holds(i: tuple, n: float) -> bool:
    return (i[0] < n or i[2] and i[0] == n) and (n < i[1] or i[3] and i[1] == n)


def _pick_interval(found: dict, n: float) -> int | None:
    points = [i for i, r in found.items() if r[0] == r[1] == n]
    if len(points) == 1:
        return points[0]
    hits = {i: r for i, r in found.items() if _holds(r, n)}
    if len(hits) <= 1:
        return next(iter(hits), None)
    ends = list(hits.values())
    if len(set(ends)) != len(ends):
        return None
    if all(r[1] == math.inf for r in ends):                      # "1+", "3+": the highest that is met
        return max(hits, key=lambda i: (hits[i][0], not hits[i][2]))
    if all(r[0] == 0 for r in ends):                             # "within 2 weeks", "within 1 month": the tightest
        return min(hits, key=lambda i: (hits[i][1], hits[i][3]))
    if len(hits) == 2:                                           # "1-3", "3-5" with 3: the lower one does not overstate
        lower, upper = sorted(hits, key=lambda i: hits[i][0])
        if hits[lower][1] == hits[upper][0] == n:
            return lower
    return None


_NAMES_AMOUNT = re.compile(r"\d|\b(?:days?|weeks?|fortnights?|months?|quarters?|years?)\b", re.I)


def _next_longer(texts: dict, found: dict, n: float) -> int | None:
    """The shortest option that is longer than n. Not when an option with an amount was not understood: it may be the one."""
    longer = {i: r for i, r in found.items() if r[0] > n or r[0] == n and not r[2]}
    if not longer or any(_NAMES_AMOUNT.search(t) for i, t in texts.items() if i not in found):
        return None
    least = min(r[0] for r in longer.values())
    hits = [i for i, r in longer.items() if r[0] == least]
    for closer in (lambda r: r[2], lambda r: r[0] == r[1]):  # "3 Months" before "More than 3 Months", "60 days" before "60+ days"
        hits = [i for i in hits if closer(longer[i])] if len(hits) > 1 else hits
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------------------------------------ options
def _is_placeholder(o: dict) -> bool:
    text = clean(o.get("text"))
    return bool(o.get("placeholder")) or not re.search(r"[^\W_]", text) or bool(_PLACEHOLDER.fullmatch(_plain(text)))


_DEGREES = {"btech": "b tech|btech|bachelor of technology", "be": "b e|be|bachelor of engineering", "mtech": "m tech|mtech|master of technology", "me": "m e|me|master of engineering",
            "bsc": "b sc|bsc|bachelor of science", "msc": "m sc|msc|master of science", "bca": "bca|b c a|bachelor of computer applications?", "mca": "mca|m c a|master of computer applications?",
            "mba": "mba|m b a|master of business administration", "bcom": "b com|bcom|bachelor of commerce", "ba": "b a|ba|bachelor of arts", "diploma": "diploma"}
_BRANCHES = {"cs": "computer science", "cse": "computer science", "it": "information technology", "ece": "electronics and communication", "eee": "electrical and electronics"}


def _degree(text, whole: bool = True) -> str:
    folded = _fold(text)
    return next((k for k, rx in _DEGREES.items() if (re.fullmatch if whole else re.match)(rf"(?:{rx})" + ("" if whole else r"\b"), folded)), "")


def _branch(text) -> str:
    folded = re.sub(r"(?: and| &)? (?:engineering|engg)$", "", _fold(text))
    return _BRANCHES.get(folded, folded)


def match(options: list[dict], value, a: Asked | None = None, F: dict | None = None) -> int | None:
    """Index of the one option that says the same as the value (a raw value or a Fact); None when none or several do.
    With a and F a raw number of days of notice (a saved answer) follows the owner's rule about the next longer option too."""
    fact = value if isinstance(value, Fact) else None
    value = fact.value if fact else value
    texts = {i: clean(o.get("text")) for i, o in enumerate(options) if not _is_placeholder(o)}
    folded = [_same_text(t) for t in texts.values()]
    texts = {i: t for i, t in texts.items() if folded.count(_same_text(t)) == 1}
    if value is None or not texts:
        return None
    if fact and fact.type == "decline":
        hits = [i for i, t in texts.items() if _DECLINE.search(_fold(t))]
        return hits[0] if len(hits) == 1 else None
    if fact and fact.type == "start":
        day, days = value
        if days is None:
            days = (date.fromisoformat(day) - date.today()).days
        fact, value = Fact(fact.topic, "duration", days, "days"), days
    if isinstance(value, bool):
        return _match_yes_no(texts, value, a, fact, options)
    if isinstance(value, (int, float)):
        have = fact.unit if fact and fact.unit else a.unit if a else ""
        want = a.unit if a and a.unit and a.unit != "years+months" else have
        try:
            found = {i: r for i, t in texts.items() if (r := interval(t, want))}
            amount = _convert(float(value), have, want)
            longer = fact.scope.limit == "or longer" if fact else bool(a and F) and a.topic in ("notice", "join_in") and _rule(F, RULE_LONGER_NOTICE)
            if longer and not any(_holds(r, amount) for r in found.values()):
                return _next_longer(texts, found, amount)
            return _pick_interval(found, amount)
        except ValueError:
            return None
    topic = fact.topic if fact else a.topic if a else ""
    if topic == "grad_year" and (year := number(value, 2200)) and all(re.search(r"\d{4}", t) for t in texts.values()):
        return _pick_interval({i: r for i, t in texts.items() if (r := interval(t))}, year)
    for wanted in value if isinstance(value, (tuple, list)) else (value,):
        hit = _match_text(options, texts, str(wanted), topic, fact)
        if hit is not None:
            return hit
    return None


def _same_text(text) -> str:
    """Equal wording: case, accents, punctuation and spaces do not count, the signs of C++ and C# do."""
    return " ".join(re.sub(r"[+#%<>]", lambda m: f" {ord(m[0])}z ", clean(text)).split()) and _fold(re.sub(r"[+#%<>]", lambda m: f" {ord(m[0])}z ", clean(text)))


def _match_text(options, texts: dict, wanted: str, topic: str, fact: Fact | None) -> int | None:
    def one(test):
        hits = [i for i, t in texts.items() if test(t)]
        return hits[0] if len(hits) == 1 else None
    if not _same_text(wanted):
        return None
    if (hit := one(lambda t: _same_text(t) == _same_text(wanted))) is not None:
        return hit
    if topic in ("country", "phone", "phone_code", "nationality", ""):
        handled, index = locale_options.match_locale_option(options, wanted)
        if handled:
            return index if index in texts else None
    if topic in ("city", "preferred_locations"):
        around = {_fold(fact.scope.place), _fold(fact.scope.country)} - {""} if fact else set()

        def same_city(text):
            first, *others = [p for p in re.split(r"\s*[,(/]\s*", text.rstrip(")")) if p]
            return _city(first) == _city(wanted) and (all(_fold(o) in around for o in others) if topic == "city" else not others or CITY_COUNTRY.get(_city(wanted)) == _iso(others[-1]) != "")
        return one(same_city)
    if topic in ("degree_level", "degree"):
        graduate = _level(wanted) == "bachelor" and any(_level(t) == "master" and "graduat" in _fold(t) for t in texts.values())
        if _level(wanted) and (hit := one(lambda t: _level(t) == _level(wanted) or graduate and _fold(t) in ("graduate", "graduation"))) is not None:
            return hit
        if name := _degree(wanted, whole=False):
            return one(lambda t: name in {_degree(p) for p in re.split(r"\s*(?:/|,|\bor\b)\s*", t)})
        return None
    if topic == "branch":
        return one(lambda t: _branch(t) == _branch(wanted))
    if topic == "work_mode":
        return one(lambda t: _mode(t) == wanted)
    if topic == "language_level":
        return _match_language_level(texts, wanted)
    return None


_LANG_BANDS = (
    ("none", r"\b(?:none|no knowledge|not applicable|n/?a)\b|^(?:aucun|aucune|keine|ninguno|ninguna|nenhum|nenhuma|なし)$"),
    ("basic", r"\b(?:basic|elementary|beginner|novice|fundamental|grundlegende|grundkenntnisse|debutant|basico)\b|初級"),
    ("intermediate", r"\b(?:intermediate|conversational|limited working|intermediaire|intermedio|intermediario)\b|中級"),
    ("fluent", r"\b(?:fluent|advanced|proficient|professional|business fluent|full professional|verhandlungssicher|fliessend|courant|avanzado|avancado|fortgeschritten\w*)\b|上級"),
    ("native", r"\b(?:native|mother tongue|bilingual|first language|muttersprach\w*|langue maternelle|nativo)\b|ネイティブ"),
)
_CEFR_TO_BAND = {"a1": "basic", "a2": "basic", "b1": "intermediate", "b2": "intermediate", "c1": "fluent", "c2": "fluent"}
_CEFR_RX = re.compile(r"\b([abc][12])\b")


def _lang_bands(text: str) -> tuple[set[str], set[str]]:
    low = _fold(text)
    cefr = set(_CEFR_RX.findall(low))
    bands = {band for band, rx in _LANG_BANDS if re.search(rx, low)}
    return cefr, bands


def _match_language_level(texts: dict, wanted: str) -> int | None:
    w_cefr, w_bands = _lang_bands(wanted)
    w_band = next(iter({_CEFR_TO_BAND[c] for c in w_cefr})) if len({_CEFR_TO_BAND[c] for c in w_cefr}) == 1 else (next(iter(w_bands)) if len(w_bands) == 1 else "")
    if not w_band:
        return None
    if w_cefr:
        by_cefr = [i for i, t in texts.items() if w_cefr <= _lang_bands(t)[0]]
        if by_cefr:
            return by_cefr[0] if len(by_cefr) == 1 else None
    hits = []
    for i, t in texts.items():
        t_cefr, t_bands = _lang_bands(t)
        if t_cefr and w_cefr and not (w_cefr <= t_cefr):
            continue
        if t_cefr and not w_cefr:
            if { _CEFR_TO_BAND[c] for c in t_cefr } != {w_band}:
                continue
            hits.append(i)
            continue
        if t_bands == {w_band} or (w_cefr and w_cefr <= t_cefr):
            hits.append(i)
    return hits[0] if len(hits) == 1 else None


def _match_yes_no(texts: dict, value: bool, a: Asked | None, fact: Fact | None, options: list) -> int | None:
    language = qc.options_language(options) or "en"
    if a and a.topic == "veteran" and not value and not a.negated:  # who is no veteran is no protected one either
        for wider in ("", "protected "):
            said = [i for i, t in texts.items() if re.fullmatch(rf"(?:no )?(?:i am |i m )?not (?:a |an )?{wider}veteran(?: i did not serve in the (?:u s |us )?military)?", _fold(t))]
            if said:
                return said[0] if len(said) == 1 else None
    word = "yes" if value else "no"
    alike = {"yes": ("yes", "y", "true"), "no": ("no", "n", "false")}[word]
    plain = [i for i, t in texts.items() if _fold(t) in alike or _fold(qc.option_english(t, language)) == word]
    if plain:
        return plain[0] if len(plain) == 1 else None
    hits = []
    for i, text in texts.items():
        m = re.match(rf"{word}\b[\s,.:;-]*(.+)", text, re.I)
        if m and (_repeats(m[1], value, a, fact) or (said := _I_DO.fullmatch(_fold(m[1]))) and bool(said[1]) is not value):
            hits.append(i)
        elif not m and a and re.match(r"i (?:am|do|have|will|can|need|require)\b", _fold(text)) and _states(text, value, a):
            hits.append(i)  # "I am authorized to work in India"
    return hits[0] if len(hits) == 1 else None


_I_DO = re.compile(r"(?:i|we) (?:do|am|have|can|will|would|did|was|could)( not| n t|n t)?")


def _states(text: str, value: bool, a: Asked) -> bool:
    """Is this sentence the Yes (or the No) to the question, with every word of it read?"""
    read = understand({"label": text})
    return bool(read.topic) and read.topic == a.topic and not read.rest and not read.parts and read.negated is not None and a.negated is not None and all(
        getattr(read.scope, k) in ("", getattr(a.scope, k)) for k in ("place", "country", "skill", "limit", "employer")) and bool(read.negated) != (value != bool(a.negated))


def _repeats(extra: str, value: bool, a: Asked | None, fact: Fact | None) -> bool:
    """The words after Yes/No only repeat the question, or state something the profile says too."""
    if fact and fact.scope.limit and _fold(extra) == _fold(fact.scope.limit):
        return True
    if not a:
        return False
    read = understand({"label": extra})
    says = value != bool(a.negated)
    if read.topic and not read.rest and read.topic == a.topic:
        same = all(getattr(read.scope, k) in ("", getattr(a.scope, k)) for k in ("place", "country", "skill", "limit", "employer"))
        return same and bool(read.negated) != says
    asked = {w for w in _fold(a.english).split()}
    words = [w for w in _fold(extra).split() if w not in _SMALL and w not in ("am", "will", "can", "have", "would")]
    return bool(words) and value and set(words) <= asked


# ------------------------------------------------------------------------------------------------ writing the answer
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%d-%b-%Y")


def _date(value, form: str = "") -> date | None:
    if isinstance(value, date):
        return value.date() if isinstance(value, datetime) else value
    text = clean(value).replace(",", "")
    formats = (*_DATE_FORMATS, *(f for f in (_strftime(form),) if f))
    for f in formats:
        try:
            return datetime.strptime(text, f).date()
        except ValueError:
            continue
    return None


def _strftime(form: str) -> str:
    """'TT.MM.JJJJ' -> '%d.%m.%Y'. The year is the run of four, MM (or Cyrillic) the month, what is left the day. ''
    when that does not give each part once: a date in a guessed order is a wrong date."""
    runs = re.findall(r"[^\W\d_]+", form.lower())
    codes = ["%Y" if len(r) == 4 else "%m" if r in ("mm", "\u043c\u043c") else "%b" if r == "mmm" else "%d" for r in runs]
    if "%Y" not in codes and codes.count("%d") == 2:  # DD/MM/YY, YY-MM-DD
        codes[runs.index("yy") if "yy" in runs else len(codes) - 1] = "%y"
    if len(set(codes)) != len(codes) or not {"%Y", "%y"} & set(codes) or not {"%m", "%b"} & set(codes):
        return ""
    left = iter(codes)
    return re.sub(r"[^\W\d_]+", lambda m: next(left), form)


def _form(d: dict) -> str:
    m = _FORMAT_RX.search(" ".join(str(d.get(k) or "") for k in ("format", "hint", "label")))
    return m[0] if m else ""


def _two_decimals(n: float) -> bool:
    """Is it a number with at most two decimals? 4.4 * 100 is 440.00000000000006 in a computer."""
    return abs(n * 100 - round(n * 100)) < 1e-6


def _amount(n: float) -> str:
    return format(Decimal(str(round(n, 6))).normalize(), "f")


def _national(phone: str, country: str = "") -> str:
    digits = re.sub(r"\D", "", phone)
    if not phone.strip().startswith(("+", "00")):
        return digits
    digits = digits[2:] if phone.strip().startswith("00") else digits
    code = locale_options.calling_code("+" + digits, country)
    return digits[len(code):] if code and digits.startswith(code) else ""


def _text(d: dict, a: Asked, fact: Fact) -> str | None:
    kind, value = fact.type, fact.value
    numeric = d.get("type") == "number"
    if kind == "yesno":
        return "Yes" if value != bool(a.negated) else "No"
    if kind == "decline":
        return None
    if kind == "list":
        return {"any": "Remote, hybrid or onsite", "onsite": "On-site"}.get(value[0], value[0].capitalize()) if fact.topic == "work_mode" else value[0] if fact.topic == "hear" else ", ".join(value)
    if kind == "level":
        return value[0] if fact.scope.limit != "level only" else None  # "Bachelor's" is no name of a degree
    if kind == "date":
        return _write_date(d, date.fromisoformat(value))
    if kind == "start":
        day, days = value
        when = re.search(r"\bwhen\b", a.english, re.I) and d.get("type") not in ("date", *NATIVE_FORMS) and not _form(d)
        if when and not day:
            return None if numeric else "Immediately" if not days else f"In {_amount(days)} days"
        return _write_date(d, date.fromisoformat(day) if day else date.today() + timedelta(days=int(days)))
    if kind == "money":
        amount = _convert(float(value), fact.unit, a.unit)
        return _amount(round(amount) if a.unit == "INR/month" else amount)  # a month of a yearly amount: whole rupees
    if kind in ("number", "duration"):
        if a.unit == "years+months":
            months = round(value * 12)
            return f"{months // 12} years {months % 12} months" if abs(value * 12 - months) < .06 and not numeric else None
        converted = _convert(float(value), fact.unit, a.unit)
        if a.unit == "months" and fact.unit == "years" and abs(converted - round(converted)) < .06:
            converted = round(converted)  # 4.42 years were 53 months
        if a.unit == fact.unit == "years" and abs(converted * 12 - round(converted * 12)) < 1e-3:
            converted = round(converted, 2)  # 8 months are 0.67 years
        if not _two_decimals(converted):
            return None  # 30 days are not a number of weeks
        amount = _amount(converted)
        return f"{amount} {a.unit}" if kind == "duration" and not numeric and a.scope.period != "unit" else amount
    if fact.topic == "phone" and (a.unit == "national" or "tel-national" in str(d.get("autocomplete") or "").lower().split()):
        return _national(str(value)) or None
    return str(value)


# What an <input> of these types takes; anything else is refused or cleared by the browser.
NATIVE_FORMS = {"month": r"\d{4}-(?:0[1-9]|1[0-2])", "week": r"\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])",
                "datetime-local": r"\d{4}-\d\d-\d\d[T ](?:[01]\d|2[0-3]):[0-5]\d"}


def _write_date(d: dict, day: date) -> str | None:
    kind = d.get("type")
    if kind == "month":
        return day.isoformat()[:7]
    if kind == "week":
        return "{}-W{:02d}".format(*day.isocalendar()[:2])
    if kind == "datetime-local":
        return None  # the hour is not known: ask
    form = _form(d)
    if not form or d.get("type") == "date":
        return day.isoformat()
    return day.strftime(_strftime(form)) or None


def render(d: dict, a: Asked, fact: Fact) -> object | None:
    """The answer as this field takes it: text, an option index, True/False for a checkbox, {role: text} for a compound
    field, or None when the fact cannot be said here. A value is never cut and a unit never guessed."""
    if fact is None:
        return None
    options = d.get("options") or []
    if options:
        if fact.type == "parts":
            return None
        value = replace(fact, value=fact.value != bool(a.negated)) if fact.type == "yesno" else fact
        return match(options, value, a)
    if d.get("kind") == "checkbox":
        return fact.value != bool(a.negated) if fact.type == "yesno" else None
    if fact.type == "parts":
        if d.get("kind") == "textarea" or d.get("type") == "textarea":
            return None  # a box for prose: bare values joined by commas do not say which one answers what was asked
        texts = [render({**d, "maxlength": 0}, p, f) for p, f in zip(a.parts, fact.value)]
        if any(not isinstance(t, str) for t in texts):
            return None
        return _fits(d, (" " if {p.topic for p in a.parts} == {"first", "last"} else ", ").join(texts))
    try:
        if roles := [p.get("role") for p in d.get("parts") or [] if p.get("role")]:
            return _in_parts(roles, a, fact)
        text = _text(d, a, fact)
    except ValueError:
        return None
    if text and fact.topic == "phone" and _fits(d, text) is None:
        return _fits(d, _national(text) or text)
    return _fits(d, text, fact.type == "prose") if text else None


def _in_parts(roles: list, a: Asked, fact: Fact) -> dict | None:
    """All boxes of a compound field, or None: half an answer is a wrong one."""
    out = {}
    if fact.type in ("date", "start"):
        day = fact.value if fact.type == "date" else fact.value[0] or (date.today() + timedelta(days=int(fact.value[1]))).isoformat()
        year, month, dom = day.split("-")
        out = {"year": year, "month": month, "day": dom}
    elif fact.topic == "phone":
        code = locale_options.calling_code(fact.value)
        out = {"code": f"+{code}", "number": _national(str(fact.value))} if code and str(fact.value).strip().startswith("+") else {}
    elif fact.type == "money":
        out = {"amount": _amount(fact.value), "currency": "INR", "period": "year"}
    elif fact.type == "number" and fact.unit == "years" and set(roles) == {"year", "month"} and abs(fact.value * 12 - (months := round(fact.value * 12))) < .06:
        out = {"year": str(months // 12), "month": str(months % 12)}
    return {r: out[r] for r in roles} if roles and all(out.get(r) for r in roles) else None


def _fits(d: dict, text: str, prose: bool = False) -> str | None:
    limit = int(d.get("maxlength") or 0)
    if limit <= 0 or len(text) <= limit:
        return text
    if not prose:
        return None
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(kept) + len(sentence) + bool(kept) > limit:
            break
        kept = f"{kept} {sentence}".strip()
    return kept or None


def same_value(d: dict, act: str, value) -> bool:
    """Does the field already hold our answer? Equal by the type of the field, never "contains" and never "looks like"."""
    if act in ("check", "uncheck"):
        return bool(d.get("checked")) == (act == "check")
    options = d.get("options") or []
    if act == "select" and d.get("multi"):
        return "selected" in d and sorted(d["selected"]) == sorted(value if isinstance(value, list) else [value])
    if act in ("choose", "select"):
        if not isinstance(value, int) or not 0 <= value < len(options):
            return False
        now = d.get("value")
        chosen = [i for i, o in enumerate(options) if o.get("checked") or o.get("selected") or now not in (None, "") and str(now) in (str(o.get("value")), str(o.get("text")))]
        return chosen == [value]
    now, ours = clean(d.get("value")), clean(value)
    if not now or not ours:
        return now == ours
    if now == ours:
        return True
    a = understand(d)
    kind = {"tel": "phone", "email": "email", "url": "url", "date": "date", "number": "number"}.get(str(d.get("type") or "")) or a.wants
    if kind == "phone":
        both = []
        for text in (now, ours):
            digits = re.sub(r"\D", "", text)
            both.append("+" + re.sub(r"^00", "", digits) if text.startswith(("+", "00")) else digits)
        return both[0] == both[1]
    if kind == "url":
        site, path = (lambda u: (u[0].casefold(), u[1]))((re.sub(r"^(?:https?://)?(?:www\.)?", "", now, flags=re.I).rstrip("/") + "/").split("/", 1))
        site2, path2 = (lambda u: (u[0].casefold(), u[1]))((re.sub(r"^(?:https?://)?(?:www\.)?", "", ours, flags=re.I).rstrip("/") + "/").split("/", 1))
        return (site, path.casefold()) == (site2, path2.casefold())
    if kind in ("date", "year"):
        form = _form(d)
        x, y = _date(now, form), _date(ours, form)
        return x is not None and x == y
    if kind in ("number", "money", "duration"):
        x, y = interval(now, a.unit), interval(ours, a.unit)
        return x is not None and x == y and x[0] == x[1]
    return _spaces(now) == _spaces(ours)


def _spaces(text: str) -> str:
    out = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    return " ".join(out.split())


# ------------------------------------------------------------------------------------------------ labels that carry context
def join_label(section: str, entry: int, question: str, hint: str = "", now: str = "") -> str:
    """'Reference 1 > Name | as on ID | now: Asha Rao'. The same function exists in the phone script."""
    def part(text, *signs):
        out = clean(text)
        for sign, other in signs:
            out = out.replace(sign, other)
        return out
    gt, bar = (">", "\u203a"), ("|", "\u00a6")
    section = part(section, gt, bar)
    where = f"{section or 'Entry'} {entry}" if entry and not re.search(rf"(?:^|\D){entry}$", section) else section
    out = f"{where} > {part(question, gt)}" if where else part(question, gt)
    out += f" | {part(hint, bar)}" if clean(hint) else ""
    return out + (f" | now: {part(now, bar)}" if clean(now) else "")


def split_label(label: str) -> dict:
    """The parts of a joined label. A plain label is only a question, with its own ' | ' notes as the hint."""
    text, now = clean(label), ""
    if m := re.search(r" \| now: ([^|]*)$", text):
        text, now = text[:m.start()], m[1].strip()
    section, sign, rest = text.partition(" > ")
    if not sign or re.match(r"[\d$\u20ac\u00a3\u20b9]", rest):  # "Is your GPA > 3?" compares
        section, rest = "", text
    question, _, hint = rest.partition(" | ")
    if _is_progress_heading(section):
        return {"section": "", "entry": 0, "question": question.strip(), "hint": hint.strip(), "now": now}
    m = re.search(r"(?:^|\s)(\d{1,2})$", section)
    entry = int(m[1]) if m else 0
    if m and section[:m.start()].casefold() in ("", "entry"):
        section = ""
    elif m:
        section = section[:m.start()]
    return {"section": section.strip(), "entry": entry, "question": question.strip(), "hint": hint.strip(), "now": now}


def quick_key(text: str) -> str:
    """The key of a complete label on the phone. The phone script has the same few lines:
    NFKD, no marks (\\p{M}), lower case, '(required)' and '(optional)' dropped, only letters, digits, + and # kept."""
    out = "".join(c for c in unicodedata.normalize("NFKD", _INVISIBLE.sub("", str(text or ""))) if not unicodedata.category(c).startswith("M")).lower()
    out = re.sub(r"\((?:required|mandatory|optional)\)", " ", out)
    return " ".join("".join(c if unicodedata.category(c)[0] in "LN" or c in "+#" else " " for c in out).split())


def quick_table(F: dict, job: dict) -> dict[str, dict]:
    """Every label of QUICK_LABELS that has an answer: quick_key -> {topic, type, value}. A missing label only costs a
    question to the server."""
    out = {}
    for labels in QUICK_LABELS.values():
        for label in labels:
            d = {"kind": "text", "label": label}
            a = understand(d, job)
            fact = fact_for(a, F, job)
            value = render(d, a, fact) if fact else None
            if isinstance(value, str):
                out[quick_key(label)] = {"topic": a.topic, "type": fact.type, "value": value}
    return out
