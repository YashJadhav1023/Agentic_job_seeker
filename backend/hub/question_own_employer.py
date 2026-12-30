"""Closed forms of questions whose answer belongs to one employer: work authorization, sponsorship, relocation, shifts,
salary and the like. Two wordings with the same form ask for exactly the same thing.

A form is only given when a pattern covers the COMPLETE question; one word more ("without sponsorship", "your spouse",
"rotational") and there is none, so the owner is asked. form_qa uses these forms between questions of the same employer
only. Consent, privacy and legal declarations have no form on purpose: they need an answer to their own text.
Pure functions: text in, tuple or None out."""
from __future__ import annotations

import re
from functools import lru_cache

_COUNTRY = r"(?P<country>[a-z][a-z .]{1,30})"
_NIGHT = r"(?:night shifts?|the night shift|a night shift)"
_WILL = (r"(?:are you|would you be|will you be|i am) (?:willing|open|ready|prepared|happy|comfortable|okay|ok|fine)"
         r"(?: to| with| for| about)?")
_NON_COMPETE = r"(?:(?:a|an|any) )?(?:existing |active )?non ?compete(?: (?:agreement|clause|restriction|obligation)s?)?"
_CHECK = r"(?:background|pre ?employment background|employment background) (?:check|verification|screening)s?"
_VISA = r"(?:(?:employment |work )?visa sponsorship|sponsorship for (?:an? )?(?:employment|work) visa(?: status)?)"
_NEED = r"(?:require|need)"

_FORMS = tuple((name, re.compile(rx)) for name, rx in (
    ("work_authorized", rf"(?:are you|i am) (?:currently |legally |currently legally )?(?:authorized|authorised|eligible|entitled|permitted|allowed)(?: legally)? to work in (?:the )?{_COUNTRY}"),
    ("work_authorized", rf"(?:do you have|i have) (?:the |a )?(?:legal |valid )?(?:right|authorization|authorisation|eligibility) to work in (?:the )?{_COUNTRY}"),
    ("sponsorship_now_or_future", rf"(?:will|do|would) you (?:now or in the future|now or at any time in the future|currently or in the future|now or later) {_NEED} {_VISA}(?: to work in (?:the )?{_COUNTRY})?"),
    ("sponsorship_now_or_future", rf"(?:will|do|would) you {_NEED} {_VISA}(?: to work in (?:the )?{_COUNTRY})? (?:now or in the future|now or at any time in the future|currently or in the future)"),
    ("sponsorship_now_or_future", rf"do you {_NEED} {_VISA} now or will you {_NEED} (?:it|one|sponsorship) in the future"),
    ("sponsorship_now", rf"do you (?:currently|now|presently) {_NEED} {_VISA}(?: to work in (?:the )?{_COUNTRY})?"),
    ("relocate", rf"{_WILL} (?:relocate|relocating|move|moving) to (?P<place>[a-z][a-z .]{{1,30}}?)(?: for (?:this|the) (?:role|position|job|opportunity))?"),
    ("night_shifts", rf"{_WILL} (?:work|working) (?:in |on |during )?{_NIGHT}"),
    ("night_shifts", rf"{_WILL} {_NIGHT}"),
    ("hybrid", rf"{_WILL} (?:(?:work|working) )?(?:in |on )?(?:a |the )?hybrid (?:position|role|job|(?:work|working)?(?: ?(?:arrangement|model|setup|mode|environment|schedule|pattern))?)"),
    ("office_days", rf"{_WILL} (?:work|working|come|coming) (?:from|in|at|to) (?:the |our )?office (?P<days>[1-7]) days? (?:a|per|each|every) week"),
    ("travel_for_work", rf"{_WILL} (?:travel|traveling|travelling) (?:for|on) (?:work|business)"),
    ("travel_for_work", rf"{_WILL} (?:(?:undertake|do) )?(?:work|business) (?:related )?travel(?:ing)?"),
    ("non_compete", rf"(?:are you|i am) (?:currently |presently )?(?:bound by|subject to|under|party to|a party to) {_NON_COMPETE}"),
    ("background_check", rf"{_WILL} (?:(?:undergo|undergoing|complete|completing|submit to|go through|take) )?(?:a |an |the |any )?{_CHECK}(?: being (?:completed|done|conducted|carried out|performed))?"),
    ("gender", r"(?:what is |please (?:select|specify|enter|state) |select |specify )?(?:your )?gender"),
    ("employee_of", r"(?:have you|were you) (?:ever|previously|ever previously) (?:been )?(?:an )?employee (?:of|at) (?P<company>[a-z0-9][a-z0-9 .&-]{1,60})"),
))
_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7"}

# Salary: every word must be known. What is left out of the tuple would change the amount.
_PAY_WORDS = {
    "": "what is are your the in a please enter provide mention specify state indicate as of for do you have amount figure",
    "current": "current currently present", "expected": "expected expecting expect desired",
    "ctc": "ctc", "salary": "salary", "compensation": "compensation remuneration",
    "year": "annual annually yearly year annum pa", "month": "monthly month", "hour": "hourly hour",
    "gross": "gross", "net": "net", "lpa": "lpa", "lakh": "lakh lakhs lacs", "thousand": "thousand thousands",
    "INR": "inr rs rupees", "USD": "usd dollars", "EUR": "eur euro euros", "GBP": "gbp pounds", "PLN": "pln", "CHF": "chf", "CAD": "cad", "AUD": "aud", "SGD": "sgd", "AED": "aed",
}
_PAY = {word: name for name, words in _PAY_WORDS.items() for word in words.split()}
_CURRENCY_SIGNS = {"€": " eur ", "£": " gbp ", "₹": " inr ", "$": " dollar_sign "}


def _pay_form(text: str) -> tuple | None:
    low = text.casefold()
    for sign, word in _CURRENCY_SIGNS.items():
        low = low.replace(sign, word)
    low = re.sub(r"\bp\.?\s?a\b\.?", " pa ", low)
    words = re.findall(r"[a-z_]+|\d+|[^\W\d_]+", low)
    found = []
    for i, word in enumerate(words):
        if word == "per" and i + 1 < len(words) and _PAY.get(words[i + 1]) in ("year", "month", "hour"):
            continue
        if word not in _PAY:
            return None
        if _PAY[word]:
            found.append(_PAY[word])
    named = set(found)
    when, noun = named & {"current", "expected"}, named & {"ctc", "salary", "compensation"}
    period, basis = named & {"year", "month", "hour"}, named & {"gross", "net"}
    if "lpa" in named:  # lakhs of rupees per annum
        named = (named - {"lpa"}) | {"lakh", "INR", "year"}
        period = named & {"year", "month", "hour"}
    if "lakh" in named and not re.search(r"\b(?:usd|eur|gbp|pln|chf|cad|aud|sgd|aed)\b|dollar_sign", low):
        named |= {"INR"}  # only rupees are counted in lakhs
    unit = named - when - noun - period - basis
    if len(when) != 1 or len(noun) != 1 or len(period) > 1 or len(basis) > 1 or not unit:
        return None  # an amount without a currency or unit can mean anything
    return ("salary", *when, *noun, "/".join(sorted(unit)), "".join(period), "".join(basis))


@lru_cache(maxsize=8192)
def form(question: str) -> tuple | None:
    """('work_authorized', 'canada'), ('salary', 'expected', 'ctc', 'INR/lakh', 'year', ''), ... or None."""
    import form_qa
    from question_canonical import negated
    text = str(question or "").split("|")[0].strip(" *:?.\t\r\n")
    if not text or len(text) > 200 or negated(re.sub(r"\bnon[- ]?compete\b", "", text, flags=re.I)):
        return None
    pay = _pay_form(text)
    if pay:
        return pay
    plain = form_qa._plain_question(text)
    plain = " ".join(_NUMBER_WORDS.get(w, w) for w in plain.split())
    for name, rx in _FORMS:
        m = rx.fullmatch(plain)
        if not m:
            continue
        slots = {k: v for k, v in m.groupdict().items() if v}
        if name in ("work_authorized", "sponsorship_now_or_future", "sponsorship_now") and "country" in slots:
            country = slots["country"].strip()
            known = form_qa._explicit_countries(country)
            # The slot must be one country and nothing else: "india or germany" and "germany without a visa" are not.
            if len(known) != 1 or len(country.split()) > 3 or re.search(r"\b(?:or|and|without|with|for|as|on|if)\b", country):
                return None
            return name, next(iter(known))
        if "place" in slots:
            place = slots["place"].strip()
            if len(place.split()) > 3 or re.search(r"\b(?:or|and|if|for|at|with|within|our|the|another|other|any|this|your|office|location|city|country|own)\b", place):
                return None
            return name, form_qa._CITY_NAMES.get(place, place)
        return (name, *slots.values())
    return None


def same(new: tuple, saved: tuple, answer: str) -> bool:
    """Does an answer to `saved` answer `new`?"""
    if new == saved:
        return True
    # Somebody who never worked for a company was never its employee. A Yes can come from a contractor.
    pair = {new[0], saved[0]}
    if pair == {"employee_of", "worked_at"} and new[1:] == saved[1:] and new[0] == "employee_of":
        from career_apply_decide import explicit_bool
        return explicit_bool(answer) is False
    return False
