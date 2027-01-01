"""One English form for a form question, whatever its spelling, wording style or language.

canonical() never answers anything and never decides that two questions are the same: it returns the question in clean
English, so the existing equivalence rules (form_qa.canonical_question, guards_pass) can compare it with saved
questions. The original text stays the stored one. When the meaning is not certain the confidence is below AUTO_USE and
the caller must ask, as it does today.

Order: repair the encoding, English spelling, local phrase tables for nine languages, then the translation that
question_english already uses. A translation is kept permanently in SQLite; a failure is only a reason to retry later."""
from __future__ import annotations

import hashlib
import html
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache, wraps

import core
import question_canonical_data as data
from screening_answers import ALIASES, NEGATION_RX

AUTO_USE = 0.85  # at or above: the text may be used to find a saved answer; below: ask the owner

_log = logging.getLogger(__name__)
_GAP = r"[\s,;:()\[\]?!.¿¡'’\"“”„«»*_।–—/-]"
_LATIN_EXTRA = str.maketrans({"ł": "l", "ß": "ss", "ø": "o", "đ": "d", "ð": "d", "æ": "ae", "œ": "oe", "ı": "i", "ँ": "ं", "’": "'",
                              "‘": "'", "`": "'", "´": "'"})


@dataclass(frozen=True)
class Canonical:
    text: str                       # the English question; the cleaned original when it could not be translated
    original: str
    language: str                   # 'en', 'de', ..., 'hi-Latn' (Hinglish), 'und' when unknown
    corrections: tuple = ()         # ((what was written, what was read), ...)
    confidence: float = 1.0
    source: str = "text"            # text | table | bilingual | translation | none
    category: str = ""              # consent | legal | protected | ''
    options: tuple = ()             # English meaning of each option, '' when unknown
    reasons: tuple = ()             # why the confidence was lowered

    @property
    def usable(self) -> bool:
        return self.confidence >= AUTO_USE


# ------------------------------------------------------------------------------------------------ text repair
_CP1252 = {bytes([b]).decode("cp1252", "ignore") or chr(b): b for b in range(0x80, 0x100)}
_CP1252.update({chr(b): b for b in range(0x80, 0x100)})
_MOJIBAKE_RX = re.compile("[\xc2-\xf4][" + re.escape("".join(k for k, b in _CP1252.items() if b < 0xC0)) + "]")


def _repair_encoding(text: str) -> str:
    """UTF-8 that was read as cp1252 or Latin-1 ('ImiÄ™', 'donâ€™t', 'à¤¨à¤¾à¤®'), also when it happened twice."""
    for _ in range(2):
        if not _MOJIBAKE_RX.search(text):
            break

        def fix(m):
            try:
                return bytes(_CP1252[c] for c in m[0]).decode("utf-8")
            except UnicodeDecodeError:
                return m[0]
        fixed = re.sub("[" + re.escape("".join(_CP1252)) + "]+", fix, text)
        if fixed == text:
            break
        text = fixed
    return text


_REQUIRED_RX = re.compile(r"\((?:required|mandatory|optional|erforderlich|pflichtfeld|optional|obligatoire|facultatif|obligatorio|opcional|"
                          r"obrigat[oó]rio|obbligatorio|facoltativo|verplicht|optioneel|wymagane|pole wymagane|opcjonalne|opcjonalnie|अनिवार्य|आवश्यक|वैकल्पिक|필수|필수 ?입력|필수 ?항목|선택|선택 ?입력|선택 ?사항|必填|必填项|必填項|选填|選填|可选|必須|必須項目|任意|"
                          r"مطلوب|إلزامي|الزامي|اختياري|חובה|שדה חובה|רשות|אופציונלי|обязательно|обязательное поле|необязательно|zorunlu|zorunlu alan|isteğe bağlı)\)", re.I)
# "(TT.MM.JJJJ)" says how to write a date, not what is asked: the words are read without it and it is put back in English.
_DATE_FORMAT_RX = re.compile(r"\s*\(?\b(dd|tt|gg|jj|mm)([./-])(mm|dd)\2(yyyy|jjjj|aaaa|rrrr|yy|jj|aa|rr)\b\)?", re.I)
_PLACEHOLDER_RX = re.compile(r"(?:type here|no selection|select(?: an option| one|\.\.\.)?|please select|choose(?: an option)?|enter (?:your )?(?:answer|text)|"
                             r"add new \w+|your answer|n/?a)[ .…]*", re.I)


# "E-MailPflichtfeld", "Prénom (obligatoire)", "Código postal Campo obligatorio": the mark of a box, no part of its question.
_MARK_FIELD = r"pflichtfeld|pflichtangabe|champ (?:obligatoire|requis)|campo (?:ob[lr]igat[oó]ri[oa]|requerido|obbligatorio|richiesto)|verplicht veld|pole (?:wymagane|obowi[aą]zkowe)"
_MARK_WORD = r"erforderlich|obligatorisch|freiwillig|obligatoire|requis|facultatif|ob[lr]igat[oó]ri[oa]|requerido|opcional|obbligatorio|facoltativo|verplicht|optioneel|wymagane|opcjonalne"
_MARK_AFTER_RX = re.compile(rf"(?P<rest>.*?[^\W\d_?.!)]\)?[?]?)(?P<gap>[\s\-\u2013:]*)(?P<open>[(\[]?)(?P<mark>{_MARK_FIELD}|{_MARK_WORD})[)\]]?[\s.:]*", re.I)


def _without_mark(text: str) -> str:
    """The label without the word for "required" in the language of the form. The adjective alone can be what is asked ("Visum
    erforderlich"), so beside it the label must be one the tables know, or the word must be glued on or stand in brackets."""
    m = _MARK_AFTER_RX.fullmatch(text)
    if not m:
        return text
    sure = re.fullmatch(_MARK_FIELD, m["mark"], re.I) or m["open"] or not m["gap"] and m["mark"][0].isupper()
    return m["rest"].rstrip() if sure or local_english(m["rest"]) and detect_language(m["rest"]) != "en" else text


def _clean(text) -> str:
    text = html.unescape(str(text or ""))
    text = unicodedata.normalize("NFKC", _repair_encoding(text))
    text = re.sub(r"[​-‏⁠﻿­]", "", text)
    text = _REQUIRED_RX.sub(" ", text)
    text = re.sub(r"([!?.,;:])\1{1,}", r"\1", text.replace("…", " "))
    text = re.sub(r"[*✱•]+", " ", text)
    text = re.sub(r"([?!;:)])(?=[^\W\d_])", r"\1 ", text)
    return _without_mark(re.sub(r"\s+", " ", re.sub(r"\s+([?!,;:])", r"\1", text)).strip(" :,;-–"))


@lru_cache(maxsize=8192)
def _fold(text: str) -> str:
    """Lower case without Latin accents; other scripts keep their marks ('Vollständiger' -> 'vollstandiger')."""
    out, latin = [], False
    for c in unicodedata.normalize("NFKD", text.casefold().translate(_LATIN_EXTRA)):
        if unicodedata.combining(c) or unicodedata.category(c) == "Mn":
            if latin or c == "\u093c":
                continue
        else:
            latin = c < "\u0250" or "LATIN" in unicodedata.name(c, "")
        out.append(c)
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", "".join(out)).replace("ँ", "ं")).strip()


def _words(text: str) -> list[str]:
    return [w for w in re.split(rf"{_GAP}+", text) if w]


# ------------------------------------------------------------------------------------------------ English spelling
_SKILL_WORDS = {w for s in (*data.SKILLS, *ALIASES, *ALIASES.values()) for w in re.split(r"[\s/]+", s)}
_COUNTRY_WORDS: set[str] = set()
_COUNTRY_ISO: dict[str, str] = {}


def _load_countries():
    from locale_options import _ALIASES, _NAMES
    if _COUNTRY_ISO:
        return
    for name, isos in _ALIASES.items():
        if len(isos) == 1 and len(name) > 2:
            _COUNTRY_ISO[_fold(name)] = _NAMES[next(iter(isos))][0]
    for english, forms in data.COUNTRY_FORMS.items():
        for form in forms.split():
            _COUNTRY_ISO[form.replace("_", " ")] = english
    for names in _NAMES.values():
        _COUNTRY_WORDS.update(w for w in _fold(names[0]).split() if len(w) > 3)
    _COUNTRY_WORDS.update({"american", "indian", "british", "german", "french", "canadian", "australian", "austrian", "chinese",
                           "japanese", "dutch", "polish", "spanish", "italian", "portuguese", "swiss", "swedish", "russian", "european"})


_LANGUAGE_WORDS = {n.casefold() for n in data.LANGUAGE_NAMES} | set(
    "tamil telugu kannada malayalam bengali punjabi urdu gujarati arabic chinese mandarin japanese korean russian turkish assamese odia nepali sinhala persian farsi hebrew "
    "yoruba igbo hausa swahili amharic zulu afrikaans somali tagalog filipino cebuano indonesian malay vietnamese thai burmese khmer cantonese greek czech slovak hungarian "
    "romanian bulgarian croatian serbian bosnian slovenian ukrainian belarusian lithuanian latvian estonian finnish swedish norwegian danish icelandic irish welsh catalan basque albanian macedonian georgian armenian".split())
_PLACE_WORDS = set("bangalore bengaluru mumbai pune delhi hyderabad chennai kolkata noida gurgaon gurugram ahmedabad kochi london "
                   "berlin paris dublin amsterdam dubai singapore toronto".split())
_KEYS = {c: set(n) for c, n in {
    "q": "wa", "w": "qeas", "e": "wrsd", "r": "etdf", "t": "ryfg", "y": "tugh", "u": "yihj", "i": "uojk", "o": "ipkl", "p": "ol",
    "a": "qwsz", "s": "awedxz", "d": "serfcx", "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "j": "huikmn", "k": "jiolm", "l": "kop",
    "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb", "b": "vghn", "n": "bhjm", "m": "njk"}.items()}
_SOUNDS = {frozenset(p) for p in ("ck", "cs", "sz", "iy", "vw", "td", "gj", "kq", "pb")}


def _swap_ok(a: str, b: str) -> bool:
    return b in _KEYS.get(a, ()) or (a in "aeiou" and b in "aeiou") or frozenset((a, b)) in _SOUNDS


def _slips(token: str, word: str, limit: int) -> int | None:
    """Number of ordinary typing slips that turn `word` into `token`, or None. Not every edit is a slip: 'rolex' is not 'roles'."""
    @lru_cache(maxsize=None)
    def walk(i, j, left):
        if i == len(token) and j == len(word):
            return 0
        if i < len(token) and j < len(word) and token[i] == word[j]:
            best = walk(i + 1, j + 1, left)
            if best == 0:
                return 0
        else:
            best = None
        if not left:
            return best
        steps = []
        if i + 1 < len(token) and j + 1 < len(word) and token[i] == word[j + 1] and token[i + 1] == word[j] and token[i] != token[i + 1]:
            steps.append((i + 2, j + 2))                                               # letters swapped
        if j < len(word):
            steps.append((i, j + 1))                                                   # letter left out
        if i < len(token) and i and (token[i] == token[i - 1] or token[i] in _KEYS.get(token[i - 1], ()) or
                                     (len(token) >= 8 and token[i] in "aeiou")):
            steps.append((i + 1, j))                                                   # letter doubled or a neighbour hit too
        if i < len(token) and j < len(word) and i and len(token) >= 6 and token[i] != word[j] and _swap_ok(token[i], word[j]):
            steps.append((i + 1, j + 1))                                               # neighbouring key, vowel or sound
        for a, b in steps:
            rest = walk(a, b, left - 1)
            if rest is not None and (best is None or rest + 1 < best):
                best = rest + 1
        return best
    return walk(0, 0, limit)


def _distance(a: str, b: str) -> int:
    """Plain edit distance with swapped neighbours, for finding words that are too close to call."""
    if abs(len(a) - len(b)) > 2:
        return 3
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


_ENDING = re.compile(r"(.{3,}?)(?:ies|ied|ying|ing|ed|ers?|es|s|or|ors|ly|al|able)$")


def _other_ending(a: str, b: str) -> bool:
    """'certifies' and 'certified', 'linker' and 'linked': two words of one stem, not a slip."""
    x, y = _ENDING.fullmatch(a), _ENDING.fullmatch(b)
    return bool(x and y and x[1] == y[1] and a != b)


def _inflection(a: str, b: str) -> bool:
    """'clouds'/'cloud', 'employe'/'employee': one letter at the end changes the word, so it is not taken for a slip."""
    short, long = sorted((a, b), key=len)
    return (len(long) == len(short) + 1 and long.startswith(short) and long[-1] != short[-1]
            and not (short == a and len(b) >= 8 and long[-1] in "etn")) or (long.startswith(short) and long[len(short):] in ("er", "ed", "es", "al", "ly"))


@dataclass(frozen=True)
class _Vocabulary:
    known: frozenset     # never corrected
    targets: frozenset   # may be the corrected word
    named: frozenset     # skills, countries, languages, places: a near miss between two of them is never resolved


@lru_cache(maxsize=32)
def _by_letter(words: frozenset) -> dict:
    """{first letter: [(word, its letters)]} of the words that may be the result of a repair."""
    out: dict[str, list] = {}
    for word in words:
        if len(word) >= 5 and word.isalpha():
            out.setdefault(word[0], []).append((word, frozenset(word)))
    return out


@lru_cache(maxsize=16)
def _vocabulary(words: frozenset = frozenset(), skills: frozenset = frozenset()) -> _Vocabulary:
    _load_countries()
    skill_words = _SKILL_WORDS | {w for s in skills for w in re.split(r"[\s/,()]+", s.casefold()) if w}
    named = frozenset(w for w in skill_words if w not in data.WORDS) | _COUNTRY_WORDS | _LANGUAGE_WORDS | _PLACE_WORDS
    targets = data.WORDS | named
    # Words of saved questions are known. One that is itself a slip of a form word is not (a saved typo teaches nothing).
    base = _Vocabulary(frozenset(targets | data.NEGATIONS | data.REAL_WORDS), frozenset(targets), named)
    learned = {w for w in words if w not in base.known and not _nearest(w, base)[0]}
    return replace(base, known=base.known | learned)


@lru_cache(maxsize=8192)
def _nearest(token: str, vocabulary: _Vocabulary) -> tuple[str, int, bool]:
    """-> (the one word this was meant to be or '', slips, doubt). Doubt: it may be a negation or one of several words."""
    n = len(token)
    if any(_distance(token, w) <= 1 for w in data.NEGATIONS if len(w) >= 3 and (len(w) > 3 or n <= 4)) or re.match(r"(?:not|un|non|in|dis|ir|il)(.+)$", token) and (
            re.match(r"(?:not|un|non|in|dis|ir|il)(.+)$", token)[1] in data.WORDS and n >= 7):
        return "", 0, True
    if n < 5:
        return "", 0, False
    limit = 2 if n >= 9 else 1
    found: dict[int, list[str]] = {}
    letters, index = frozenset(token), _by_letter(vocabulary.targets)
    for word, its in index.get(token[0], []) + (index.get(token[1], []) if token[1] != token[0] else []):
        if abs(len(word) - n) > limit or len(letters ^ its) > 2 * limit:
            continue
        if word[0] != token[0] and word[:2] != token[1::-1]:
            continue
        if word not in vocabulary.named and _other_ending(token, word) or _inflection(token, word) and not (word == token + "s" and n >= 6 and word in _SKILL_WORDS and word not in data.WORDS):
            continue  # 'Jenkin' is no word of its own, so it can only be the product
        slips = _slips(token, word, limit)
        if slips and n < 7 and len(word) == n and word in _SKILL_WORDS and sorted(word) != sorted(token):
            continue  # a changed letter in a short product name: 'picker' is not 'packer'
        if slips:
            found.setdefault(slips, []).append(word)
    if not found:
        return "", 0, False
    slips = min(found)
    best = found[slips]
    if len(best) > 1:
        return "", slips, True
    word = best[0]
    if word in vocabulary.named and any(w != word and len(w) >= 4 and _distance(token, w) <= min(2, slips + 1)
                                        for w in vocabulary.named if w[0] == token[0]):
        return "", slips, True
    return word, slips, False


@lru_cache(maxsize=4096)
def _split_joined(token: str) -> str:
    """'noticeperiod' -> 'notice period'; only one possible reading made of common label words, else ''."""
    found = []

    def walk(rest, parts):
        if len(found) > 1 or len(parts) > 6:
            return
        if not rest:
            found.append(parts)
            return
        for size in range(1, len(rest) + 1):
            if rest[:size] in data.JOINABLE and (size > 1):
                walk(rest[size:], (*parts, rest[:size]))
    if len(token) >= 7:
        walk(token, ())
    return " ".join(found[0]) if len(found) == 1 and len(found[0]) > 1 and max(map(len, found[0])) >= 4 else ""


_ABBREVIATIONS = [(re.compile(p, re.I), r) for p, r in (
    # "No." is "number" only where a number is meant; anywhere else it stays a negation.
    (r"^(?:total )?no\.?\s+of\b(?= (?:years?|yrs?|months?|days?|hours?|people|employees|companies|dependents|exp))", lambda m: "Total number of" if m[0][0] in "tT" else "Number of"),
    (r"\b(?:enter|mention|specify|provide|the|total) no\.?\s+of\b(?= (?:years?|yrs?|months?|days?|hours?|people|employees|companies|exp))", lambda m: re.sub(r"no\.?\s+of", "number of", m[0], flags=re.I)),
    (r"\b(mobile|phone|contact|telephone|whatsapp|cell|ph|mob|tel)\.? no\b\.?", lambda m: {"ph": "phone", "mob": "mobile", "tel": "telephone"}.get(m[1].lower(), m[1]) + " number"),
    (r"\bw/o\b", "without"), (r"(?<![\w/])w/ ?(?=[a-z])", "with "), (r"\bb/w\b", "between"),
    (r"\by\.?o\.?e\b\.?", "years of experience"), (r"\bd\.?o\.?b\b\.?", "date of birth"),
    (r"\b(?:e[ -]?ctc|exp(?:ected)?\.? c\.?t\.?c)\b\.?", "expected CTC"), (r"\b(?:c[ -]?ctc|curr?(?:ent)?\.? c\.?t\.?c)\b\.?", "current CTC"),
    (r"\bexp\.? (?=(?:salary|sal|compensation|package|pay)\b)", "expected "), (r"\bexp(?:ected|\.)?(?= date of joining\b)", "expected"),
    (r"\b(?:curr|cur)\.? (?=(?:salary|sal|company|employer|location|loc|role|title|designation|org)\b)", "current "),
    (r"(?<=\bcurrent )sal\b\.?", "salary"), (r"(?<=\bexpected )sal\b\.?", "salary"), (r"(?<=\bcurrent )loc\b\.?", "location"),
    (r"\bexp\b\.?(?! (?:date|dt|on|dates)\b)", "experience"), (r"\byrs\b\.?", "years"), (r"\byr\b\.?", "year"),
    (r"\b(?:mths|mnths|mos)\b\.?", "months"), (r"\bhrs\b\.?", "hours"),
    (r"^l\.?w\.?d\b\.?", "last working day"), (r"^n\.?p\b\.?(?= *(?:$|\(|in days))", "notice period"),
    (r"\b(?:pls|plz|plse)\b", "please"), (r"\br u\b", "are you"), (r"\bur\b", "your"), (r"\bu\b(?=\.? (?:have|are|willing|ok|currently|know|can|be|join|work))", "you"),
    (r"\b(?:do|does|did|are|have|can|could|would|will|when|how soon can) u\b", lambda m: m[0][:-1] + "you"), (r"\bk8s\b", "Kubernetes"), (r"\bb'?lore\b|\bblr\b", "Bangalore"),
    (r"\btot\.?(?= (?:work |relevant )?(?:exp\w*|years?|yrs?)\b)", "total"), (r"\bd\.?o\.?j\b\.?", "date of joining"), (r"^y\.?o\.?p\b\.?$", "Graduation year"),
    (r"\bmob\.? no\b\.?", "mobile number"), (r"\bw\.?f\.?o\b\.?", "working from the office"), (r"\bw\.?f\.?h\b\.?", "working from home"),
    (r"\bqual\b\.?", "qualification"), (r"\bdesig\b\.?", "designation"), (r"\buniv\b\.?(?= name\b)", "university"), (r"\bnotice p(?:rd|er)\b\.?", "notice period"), (r"\bexpctd\b\.?", "expected"), (r"\batleast\b", "at least"), (r"\bcost to company \(ctc\)", "CTC"), (r"\bhand on (?=experience|exp)", "hands-on "), (r"\belastic (?:search|serach)\b", "Elasticsearch"),
    (r"\bjava script\b", "JavaScript"), (r"\btype script\b", "TypeScript"), (r"\bpower shell\b", "PowerShell"), (r"\bdev ops\b", "DevOps"),
    (r"\b(?:current|present) (?:organi[sz]ation|org)\b\.?", "current company"), (r"\bpresent (?=(?:company|employer|salary|ctc|location|address)\b)", "current "),
    (r"^(?:what is your )?(?:(?:year|yr) of (?:passing|passout|pass out|graduation|completion)|(?:passing|pass ?out|passed out|graduation) year)[ ?.]*$", "Graduation year"),
    (r"\bc\.t\.c\b\.?", "CTC"),
)]
_ABOUT_SKILLS_RX = re.compile(r"\b(?:with|in|using|experien\w*|skills?|tools?|technolog\w*|knowledge|years?|proficien\w*|certifi\w*)\b", re.I)
_TOKEN_RX = re.compile(r"\.?[^\W_]+(?:['’./&-][^\W_]+)*[+#]*")


def _spelled_acronym(label: str) -> str:
    """'Valid DL? (driving licence)' -> 'Valid driving licence': the brackets only spell out the letters before them."""
    m = re.fullmatch(r"(.*?)\b([A-Z]{2,5})\b\??\s*\(([^()]+)\)(.*)", label)
    words = _words(m[3]) if m else []
    return f"{m[1]}{m[3]}{m[4]}" if m and len(words) > 1 and "".join(w[0] for w in words).upper() == m[2] and m[2].casefold() not in data.SKILLS and m[2].casefold() not in ALIASES else label


def _short_form_dropped(label: str) -> str:
    """'a chartered professional accountant (CPA)' -> without the letters in brackets, which only repeat the words before them."""
    m = re.fullmatch(r"(.*\w)\s*\(([A-Z]{2,6})\)(\W*)", label)
    words = _words(m[1])[-len(m[2]):] if m else []
    return m[1] + m[3] if m and len(words) == len(m[2]) and "".join(w[0] for w in words).upper() == m[2] else label


def _case_like(word: str, source: str) -> str:
    if len(source) > 1 and source.isupper() and word.isalpha():
        return word.upper()
    return word[:1].upper() + word[1:] if source[:1].isupper() else word


def _english(text: str, vocabulary: _Vocabulary, protected: frozenset) -> tuple[str, list, float, list]:
    """Repair English spelling -> (text, corrections, confidence, reasons)."""
    corrections, reasons, confidence = [], [], 1.0

    def note(old, new, level):
        nonlocal confidence
        if old != new:
            corrections.append((old, new))
            confidence = min(confidence, level)
        return new
    text = re.sub(r"(\d\+?)(years?|yrs?|months?|days?|weeks?|hours?|hrs?|lakhs?|lpa)\b", lambda m: note(m[0], f"{m[1]} {m[2]}", 0.98), text, flags=re.I)
    if "_" in text and all(w in data.WORDS for w in text.casefold().replace("_", " ").split()):
        text = note(text, text.replace("_", " "), 0.97)
    for rx, new in _ABBREVIATIONS:
        text = rx.sub(lambda m, new=new: note(m[0], new(m) if callable(new) else (_case_like(new, m[0]) if m.start() == 0 else new), 0.97), text)
    alphabetic = [w for w in re.findall(r"[^\W\d_]{2,}", text)]
    about_skills = _ABOUT_SKILLS_RX.search(text)
    titled = len(alphabetic) < 3 or sum(w[0].isupper() for w in alphabetic) >= .6 * len(alphabetic)
    shouting = text.isupper() and len(alphabetic) > 1
    named_party = {m.start(1) for m in re.finditer(r"\b(?:worked|employed|employee|join|joining) (?:for|at|by|of) ((?:\S+ ?){1,3})", text, re.I)}

    def word(token, start):
        low = token.casefold()
        if low in vocabulary.known or low in data.SKILLS or low in ALIASES or low in protected or not low.isascii():
            if low in data.BRITISH:
                return note(token, _case_like(data.BRITISH[low], token), 0.99)
            return token
        if low in data.BRITISH:
            return note(token, _case_like(data.BRITISH[low], token), 0.99)
        if low in data.MISSPELLED:
            return note(token, _case_like(data.MISSPELLED[low], token), 0.96)
        if not low.isalpha():
            return token
        camel = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", token)
        if camel != token and all(w in data.JOINABLE for w in camel.casefold().split()):
            return note(token, camel[0] + camel[1:].casefold(), 0.96)
        if any(start >= p and start - p < 30 for p in named_party):
            return token  # the name of an employer
        inner = token[1:]
        if not shouting and ((inner.isupper() and len(token) < 7) or (inner != inner.lower() and not inner.isupper())):
            return token  # an abbreviation or a product name
        if re.search(r"(.)\1\1", low):
            for keep in (r"\1", r"\1\1"):
                squeezed = re.sub(r"(.)\1\1+", keep, low)
                if squeezed in vocabulary.targets:
                    return note(token, _case_like(squeezed, token), 0.95)
        single = {low[:i] + low[i + 1:] for i in range(1, len(low)) if low[i] == low[i - 1]} & vocabulary.targets
        if len(single) == 1 and len(low) > 5:
            return note(token, _case_like(single.pop(), token), 0.95)
        joined = _split_joined(low)
        if joined:
            return note(token, _case_like(joined, token) if not token.isupper() else joined.upper(), 0.94)
        near, slips, doubt = _nearest(low, vocabulary)
        if near in _SKILL_WORDS and near not in data.WORDS and len(alphabetic) > 1 and not about_skills:
            near = ""  # a product name is only expected where the question is about skills
        name_like = token[0].isupper() and not titled and start > 0 and not shouting
        if doubt and (slips or not name_like):  # slips: one of several words, for instance two countries
            reasons.append(f"unclear word: {token}")
        if len(low) >= 8 and slips == 1 and len(alphabetic) < 6:
            name_like = False  # 'Total Exprience in years': a short label, and a long word one slip away from a form word
        if near and not (name_like and near not in vocabulary.named):
            return note(token, _case_like(near, token), 0.95 if slips == 1 else 0.91)
        return token

    def compound(m):
        token = m[0]
        if token.casefold() in vocabulary.known or token.casefold() in data.SKILLS or not re.search(r"['’./&-]", token):
            return word(token, m.start())
        return re.sub(r"[^\W\d_]+", lambda p: word(p[0], m.start() + p.start()), token)
    text = _TOKEN_RX.sub(compound, text)
    if reasons:
        confidence = min(confidence, 0.6)
    typos = sum(1 for a, b in corrections if b.casefold() not in data.BRITISH.values())
    if typos > 1:
        confidence = min(confidence, 0.95 - .01 * typos)
    if typos > 3 and typos > .5 * max(1, len(alphabetic)):
        confidence = min(confidence, 0.8)
        reasons.append("many words had to be repaired")
    return re.sub(r"\s+", " ", text).strip(), corrections, confidence, reasons


# ------------------------------------------------------------------------------------------------ meaning that must survive
_EN_UNIT_RX = re.compile(r"\b(year|month|week|day|hour)s?\b", re.I)
_LETTERS = r"[^\s,.;:()?!/]*"
_CJK_NEGATION = {"ja": r"ない|ません|無い|なし|ずに", "zh": r"不|没|沒|無|无|非|未|否"}


@lru_cache(maxsize=2048)
def _marker(pattern: str) -> re.Pattern:
    return re.compile(rf"(?:^|(?<={_GAP}))(?:{pattern.replace(chr(92) + 'w*', _LETTERS)})(?=$|{_GAP})")


def _or_not(text: str) -> str:
    """The text without a closing "or not?", which is part of the question and no negation."""
    said = _fold(text)
    cut = re.search(rf"[\s,]+(?:{data.OR_NOT})[\s?!.।]*$", said)
    return text if not cut else " ".join(text.split()[:len(said[:cut.start()].split())])


AUX = r"(?:are|is|am|do|does|did|will|would|can|could|have|has|had|was|were|should|may)"
# Every opposite here is read as its positive twin plus one negation. An opposite that is not listed stays in the text, so
# the question is asked, never turned round.
_NEGATORS = [(re.compile(p), r) for p, r in (
    (rf"\b({AUX}) (you|i|we|your notice period) not\b", r"\1 \2"), (rf"\b({AUX}) not\b", r"\1"), (r"\bnever\b", "ever"),
    (r"\bunwilling\b", "willing"), (r"\bunable\b", "able"), (r"\buncomfortable\b", "comfortable"), (r"\bunavailable\b", "available"),
    (r"\bunauthori[sz]ed\b", "authorized"), (r"\bineligible\b", "eligible"), (r"\bnon (?=negotiable\b)", ""),
    (r"\bdo you (?:refuse|decline) to\b", "are you willing to"), (r"\bi (?:refuse|decline) to\b", "i am willing to"),
    (r"\bdo you lack (?:the )?", "do you have "), (r"\bi lack (?:the )?", "i have "),
    (r"\b(is (?:it|this|that)) (?:incorrect|false|untrue|wrong)\b", r"\1 correct"),
    (r"\b(?:under|below|less than|younger than) (?:the age of )?18\b(?: years?)?(?: old| of age)?", "at least 18"),
)]


def positive(plain: str) -> tuple[str, int]:
    """Lower-case English text with every opposite read as its positive twin, and how many there were."""
    count = 0
    for rx, to in _NEGATORS:
        plain, n = rx.subn(to, plain)
        count += n
    return plain, count


def negated(text: str, language: str = "en") -> bool | None:
    """Does the text contain a negation? None when nobody can tell: two negatives, or a language without a table."""
    text = _or_not(text)
    if language == "en":
        text = re.sub(r"\bat least\b|\bno\.? ?of\b|\byes ?(?:/|or|,) ?no\b|\blast but not least\b", " ", text, flags=re.I)
        plain = re.sub(r"\bcan't\b|\bcannot\b", "can not", re.sub(r"\bwon't\b", "will not", text.casefold().replace("\u2019", "'")))
        count = positive(" ".join(re.sub(r"n't\b", " not", plain).replace("-", " ").split()))[1]
        return None if count > 1 else bool(count) or bool(NEGATION_RX.search(text))
    if language in _CJK_NEGATION:
        return bool(re.search(_CJK_NEGATION[language], text))
    if language not in data.NEGATION:
        return None
    folded = _fold(text)
    yes = "|".join(re.escape(_fold(k)) for k, v in data.OPTIONS[language].items() if v == "Yes")
    no = "|".join(re.escape(_fold(k)) for k, v in data.OPTIONS[language].items() if v == "No")
    folded = re.sub(rf"(?:^|(?<={_GAP}))(?:{yes})\s*(?:/|,|\boder\b|\bou\b|\bo\b|\bof\b|\blub\b|या|\bya\b)\s*(?:{no})(?=$|{_GAP})", " ", folded)
    return bool(set(_words(folded)) & set(data.NEGATION[language].split()))


def _polarity_kept(source: str, english: str, language: str) -> bool | None:
    """Do both sides say the same about yes and no? "Fehlt Ihnen ...?" denies without a negation, so "Do you have ...?"
    is no translation of it, but "Do you not have ...?" is. None when this language has no table."""
    english_rx, foreign = re.compile(data.DENIAL[0], re.I), data.DENIAL[1]
    if language not in foreign:
        said = negated(source, language)
        return None if said is None else said == negated(english)
    rx, folded = _marker(foreign[language]), _fold(source)
    if language in data.NON_NOUN:
        folded = _marker(data.NON_NOUN[language]).sub(" ", folded)
    there = bool(negated(rx.sub(" ", folded), language)), bool(rx.search(folded))
    turned = negated(english_rx.sub(" ", english))
    if turned is None:
        return False  # a translation that denies twice says nothing certain
    here = turned, bool(english_rx.search(english))
    return there == here or sum(there) == sum(here) == 1


def _lost_name(source: str, english: str, language: str) -> str:
    """'Swarm' when "Docker Swarm" became "Docker": the word that makes another product of a known one."""
    words, kept = _words(source), set(_words(_fold(english)))
    known = _phrase_words(language) | set(data.FUNCTION_WORDS.get(language, "").split()) if language in data.LANGUAGES else set()
    for skill, word in zip(words, words[1:]):
        low = _fold(word)
        if low in kept or low in known or not low.isascii() or len(low) < 3 or not _named_skills(skill, language):
            continue
        if low in _SKILL_WORDS or language != "de" and word[:1].isupper():  # every German noun has a capital letter
            return word
    return ""


def _city(text: str) -> tuple[str, set]:
    """The text without foreign city names, and those cities in English ('a Monaco di Baviera' names no country)."""
    folded, found = _fold(text), set()
    for name in sorted(data.CITY_FORMS, key=len, reverse=True):
        rx = _marker(re.escape(name))
        if rx.search(folded):
            found.add(data.CITY_FORMS[name])
            folded = rx.sub(" ", folded)
            if " " in name:
                text = re.sub(re.escape(name), " ", text, flags=re.I)
    return text, found


def _countries(text: str) -> set:
    _load_countries()
    text = re.sub(r"\b([A-Z])\.([A-Z])\.?(?![A-Za-z])", r"\1\2", text)  # "U.S.", "U.K."
    original = _words(text)
    folded = [_fold(w) for w in original]
    found = set()
    for i in range(len(folded)):
        for size in range(min(5, len(folded) - i), 0, -1):
            name = " ".join(folded[i:i + size])
            if name in _COUNTRY_ISO and (len(name) > 3 or original[i].isupper()):
                found.add(_COUNTRY_ISO[name])
                break
    return found


# Skill names that are also ordinary words somewhere: not used as evidence.
_COMMON_SKILLS = set("r c go rest safe express shell less flux lambda glue sales marketing accounting excel unity spring chef puppet vault consul "
                     "nomad apex cloud networking qa soc ai exchange api apis hive helm packer bamboo jest landscape windows sas scala perl julia dart "
                     "loki mocha soap swift rust ruby rails keras agile nexus cucumber athena oracle flask spark".split())


# Case endings and particles that a language puts straight onto a product name: "z Dockerem", "Dockerの".
_CASE_ENDINGS = {"pl": ("em", "iem", "a", "u", "ie", "owi", "om", "ami", "ach"), "cs": ("em", "u", "a", "ech"), "tr": ("de", "da", "te", "ta", "i", "in", "ile")}


def _uninflected(word: str, language: str) -> str:
    """'dockerem' -> 'docker'; the word itself when it is not a known skill with an ending of this language."""
    if word in data.SKILLS or word in ALIASES or "'" in word[:-1] and (word := word.split("'")[0]) in data.SKILLS:
        return word
    stems = {word[:-len(e)] for e in _CASE_ENDINGS.get(language, ()) if word.endswith(e) and len(word) - len(e) >= 4}
    known = {s for s in stems if (s in data.SKILLS or s in ALIASES) and s not in _COMMON_SKILLS and s not in data.WORDS}
    return known.pop() if len(known) == 1 and word not in data.WORDS else word


def _apart(text: str) -> str:
    """'Dockerの実務' -> 'Docker の実務': a Latin name ends where another script starts."""
    return re.sub(r"(?<=[A-Za-z0-9+#])(?=[\u0900-\u097f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])|(?<=[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])(?=[A-Za-z0-9])", " ", text)


def _named_skills(text: str, language: str = "en") -> set:
    if language != "en":
        small = data.FUNCTION_WORDS.get(language, "").split()  # Hinglish "paas" is "with" and no kind of cloud
        words = [_uninflected(w.strip(".'\""), language) for w in re.split(r"[\s,;:()?!/]+", _fold(_apart(text))) if w not in small]
        return _named_skills(" ".join(words))
    return {ALIASES.get(w, w) for w in re.split(r"[\s,;:()?!/]+", _fold(text)) for w in [w.strip(".'\"")] if w in data.SKILLS and w not in _COMMON_SKILLS and w not in data.WORDS}


def _numbers(text: str) -> list:
    return sorted(re.sub(r"\D", "", n) for n in re.findall(r"\d+(?:[.,]\d{3})*", text))


def conflicts(source: str, english: str, language: str, company: str = "") -> list[str]:
    """What the translation changed or cannot be shown to have kept. An empty list means every check agrees."""
    out = []
    source, english = _or_not(source), _or_not(english)
    kept = _polarity_kept(source, english, language)
    if kept is None:
        out.append(f"cannot check a translation from {language}")
    elif not kept:
        out.append("negation differs")
    if len(_words(source)) > 3 * len(_words(english)):
        out.append("most of the question is missing")  # "Yes" is an answer and no translation
    if lost := _lost_name(source, english, language):
        out.append(f"name lost: {lost}")
    if _numbers(source) != _numbers(english):
        out.append("numbers differ")
    without_cities, cities = _city(source)
    if cities != _city(english)[1]:
        out.append("cities differ")
    if _countries(without_cities) != _countries(english):
        out.append("countries differ")
    if _named_skills(source, language) != _named_skills(english):
        out.append("skills differ")
    if re.findall(r"[€$£₹]", source) != re.findall(r"[€$£₹]", english):
        out.append("currency differs")
    folded, low = _fold(source), english.casefold()
    if language in data.UNITS:
        def without(table, said):  # a hyphen joins the words of one expression too: "accepteriez-vous"
            return _marker(table[language].replace(" ", "[ -]")).sub(" ", said) if language in table else said
        weekday = r"\b(?:week|working|business) ?days?\b"
        timed, english_timed = (without(data.WEEKDAY, folded), re.sub(weekday, " ", low)) if re.search(weekday, low) else (folded, low)
        units = {data.UNITS[language][w] for w in _words(timed) if w in data.UNITS[language]}
        if units != {m[1].lower() for m in _EN_UNIT_RX.finditer(english_timed)}:
            out.append("time units differ")
        plain = without(data.FIXED, folded)
        for name, (en, foreign) in data.FACTS.items():
            said = folded if name == "notice" else plain  # FIXED holds "aviso previo"
            if name == "past" and re.search(r"\bhave you\b", low) and not re.search(en, low):
                said = without(data.ALREADY, said)
            if name == "at most" and re.search(r"\bhighest\b", low):  # "hochster Abschluss" is a degree and no limit
                said = re.sub(r"\b(?:hochst|maxim|massim|najwyz)\w*", " ", said)
            if name == "expected" and re.search(r"\bwant to\b", low):
                said = without(data.WANTING, said)
            if name == "consent":
                low = re.sub(r"\bnon-?compete (?:agreement|clause)\b", "non-compete", low)
                if re.search(taking := r"\b((?:would|could|do|will) you) accept (?=an? (?:[\w-]+ ){0,3}(?:contract|position|job|role|shift|salary)\b)", low):
                    low, said = re.sub(taking, r"\1 take ", low), without(data.ACCEPTING, without(data.WILLING, said))
                if re.search(willing := r"\b((?:willing|open|ready|prepared|able) to) accept\b", low):
                    low, said = re.sub(willing, r"\1", low), without(data.ACCEPTING, said)
                if re.search(r"\bauthori[sz](?:ed|ation)\b", low):
                    said = without(data.AUTHORIZED, said)
                if re.search(r"\b(?:willing|open|ready|prepared) to\b", low):
                    said = without(data.WILLING, said)
            if bool(re.search(en, low)) != bool(_marker(foreign[language]).search(said)):
                out.append(f"'{name}' differs")
        if _marker(data.SENSITIVE[language]).search(folded) and not category(english):
            out.append("a sensitive meaning was lost")
        if re.search(data.HAVING[0], low) and not _marker(data.HAVING[1][language]).search(folded):
            out.append("not a question about having something")
        out += [f"'{name}' was lost" for name, (en, foreign) in data.KEPT.items()
                if _marker(foreign[language]).search(folded) and not re.search(en, low)]
        for foreign_word, wrong in data.FALSE_FRIENDS[language].items():
            if re.search(rf"(?:{wrong})\b" if wrong[0] == "^" else rf"\b(?:{wrong})\b", low) and _marker(foreign_word).search(folded):
                out.append(f"false friend: {foreign_word}")
    party = {w for w in _words(_fold(company)) if len(w) > 2}
    apart = (party & set(_words(folded))) ^ (party & set(_words(_fold(english))))
    # "en paie" asked by "Chartreuse Paie": an ordinary word written small, whose meaning the translation shows.
    there = {_root(w) for w in re.findall(r"[a-z]+", low)}
    small = {_fold(t) for t in re.findall(r"[^\W\d_]+", source) if t[:1].islower()}
    apart -= {w for w in apart & small if language in data.LANGUAGES and (_glosses(language).get(w) or set()) & there}
    if apart:
        out.append("company differs")
    known = _vocabulary().known
    for w in re.findall(r"(?<=[a-z,] )[A-Z][\w-]+", english):  # a name that is not in the source was invented
        if w.casefold() not in known and _fold(w) not in _fold(source) and w not in cities:
            out.append(f"name not in the original: {w}")
    return out


_CATEGORIES = (
    ("consent", re.compile(r"\b(?:(?<!compete )(?<!solicitation )(?<!disclosure )(?<!confidentiality )(?<!employment )agree\w*|consent\w*|acknowledg\w*|privacy|gdpr|data protection|terms (?:and conditions|of (?:use|service))|newsletter|talent (?:pool|community)|"
                           r"marketing (?:e-?mails?|communications?|messages?|purposes?)|(?:i|we) (?:hereby )?(?:accept|confirm|declare|certify|authori[sz]e|understand)|"
                           r"do you (?:accept|authori[sz]e)|process(?:ing)? (?:of )?my (?:personal )?data)\b", re.I)),
    ("legal", re.compile(r"\b(?:authori[sz]ed to work|(?:right|eligible|permitted|allowed) to work|work(?:ing)? (?:permit|visa|authori[sz]ation)|visas?|sponsor\w*|citizen\w*|"
                         r"security clearance|export (?:control|rule))\b", re.I)),
    ("agreement", re.compile(r"\bnon-?compete\b", re.I)),  # his own decision; the translation is checked word by word like every other
    ("protected", re.compile(r"\b(?:gender|sex|sexual|race|ethnic\w*|religio\w*|caste|marital|disab\w*|veteran|pronouns?|date of birth|birth ?date|how old|nationality|pregnan\w*|"
                             r"health|medical|criminal|convict\w*|trade union)\b", re.I)),
)


_SMALL_ENGLISH = frozenset("a an the of in on at to for from by with and or is are am was were be been do does did have has had you your i my we us our it its this that these those what which who "
                           "how many much when where please name number yes no not".split())


def _root(word: str) -> str:
    """'locations' and 'location', 'willing' and 'will' compare as one word."""
    return re.sub(r"(?:ations?|ions?|ing|ies|ied|ed|es|s|y|e)$", "", word) if len(word) > 4 else word.rstrip("s") if len(word) > 3 else word


@lru_cache(maxsize=16)
def _glosses(language: str) -> dict:
    """{foreign word: what it can mean in English}: from every phrase of the tables that holds the word, and data.GLOSS."""
    out: dict = {}
    for phrase in _phrases()[language]:
        meaning = {_root(w) for w in re.findall(r"[a-z]+", re.sub(r"\{[^}]*\}", " ", phrase.english.casefold())) if w not in _SMALL_ENGLISH or w in ("name", "number")}
        for w in phrase.words:
            out.setdefault(w, set()).update(meaning)
    for line in data.GLOSS.get(language, "").split(";"):
        words, _, meaning = line.partition("=")
        for w in words.split():
            out.setdefault(_fold(w), set()).update(_root(m) for m in meaning.split())
    return out


def _gloss(word: str, language: str) -> set | None:
    """What a foreign word can mean; also for another ending of a known word. None: nobody here knows this word."""
    known = _glosses(language)
    if word in known:
        return known[word]
    other = [_glosses(x)[word] for x in data.LANGUAGES if x != language and word in _glosses(x)]
    if other:  # "È disposto/a a trasferirsi" passes for Portuguese
        return set().union(*other)
    if word.isascii() and len(word) > 4:
        near = [k for k in known if len(k) > 4 and abs(len(k) - len(word)) <= 3 and k[:max(4, len(word) - 3)] == word[:max(4, len(word) - 3)]]
        if near:
            return set().union(*(known[k] for k in near))
    return None


def _cognate(word: str, english: str) -> bool:
    """'monitoringiem' and 'monitoring', 'conferencias' and 'conferences'. Words that only look alike are in data.FALSE_FRIENDS."""
    same = next((i for i, (a, b) in enumerate(zip(word, english)) if a != b), min(len(word), len(english)))
    return same >= 5 and same * 10 >= 6 * max(len(word), len(english))


@lru_cache(maxsize=4)
def _pieces(language: str) -> dict:
    """data.GLOSS of a language that writes no spaces between words."""
    out = {}
    for line in data.GLOSS.get(language, "").split(";"):
        words, _, meaning = line.partition("=")
        for w in words.split():
            out[w] = {_root(m) for m in meaning.split()}
    return out


def unproven(source: str, english: str, language: str, company: str = "") -> list[str]:
    """The words of the original whose meaning is not in the translation, as far as the tables know them. conflicts() finds
    what the two texts say differently; this finds what the model left out or read as something else ("Telefoonnummer van een
    referentie" -> "Phone number"). A stored fact needs an empty list."""
    source = _DATE_FORMAT_RX.sub(" ", source)
    low = english.casefold()
    there = {_root(w) for w in re.findall(r"[a-z]+", low)}
    if language in _CJK_NEGATION:
        rest, out = _apart(unicodedata.normalize("NFKC", source)), []
        for piece, meaning in sorted(_pieces(language).items(), key=lambda item: -len(item[0])):
            if piece in rest:
                rest = rest.replace(piece, " ")
                out += [] if meaning & there else [piece]
        kana = r"[\u3040-\u309f]" if language == "ja" else r"[您你的在有吗是请填写什么哪个和与了]"
        return out + [w for w in re.sub(kana, " ", rest).split() if w.casefold() not in low.split() and not _named_skills(w) and any(ch.isalpha() for ch in w)]
    if language not in data.LANGUAGES:
        return [w for w in _words(_fold(source)) if len(w) > 1]
    folded = _fold(_apart(source))
    for table in (data.FIXED, data.ALREADY):
        if language in table:
            folded = _marker(table[language].replace(" ", "[ -]")).sub(" ", folded)
    for foreign in [*(f for _, f in data.FACTS.values()), *(f for _, f in data.KEPT.values()), data.DENIAL[1]]:
        if language in foreign:
            folded = _marker(foreign[language]).sub(" ", folded)  # conflicts() has compared these with the English side
    folded = _city(folded)[0]
    small = set(data.FUNCTION_WORDS.get(language, "").split()) | set(data.NEGATION.get(language, "").split()) | set(data.UNITS.get(language, {}))
    small |= {_fold(w) for w in data.SMALL.get(language, "").split()} | set(_words(_fold(company)))
    having = _marker(data.HAVING[1][language])
    out, same = [], set(_words(_fold(english)))
    for w in _words(folded):
        w = w.strip("'")
        if len(w) < 2 and w.isascii() or w[:1].isdigit() or w in small or having.search(w) or _named_skills(w, language) or _countries(w) or w in same:
            continue
        meaning = _gloss(w, language)
        if not (meaning & there if meaning else any(_cognate(w, x) for x in same)):
            out.append(w)
    return list(dict.fromkeys(out))


# A bare label for a number of the state that names no country's document: "ID number", "Document no.", "Enter PAN as per Income
# tax records". "Employee ID" and "Name as per PAN" ask for something else.
_ID_AROUND_RX = re.compile(r"\([^)]*\)|\bas (?:per|on|in|shown|printed|mentioned|given)\b.*|\b(?:please|kindly|enter|provide|share|mention|specify|type|give|write|fill in|your|the|a|an|valid|"
                           r"of (?:the )?(?:candidate|applicant)|(?:candidate|applicant)(?:'s|s'?)|own|mandatory|required|here|details?|of|on|for|income tax|(?:background )?verification)\b", re.I)
_ID_NUMBER_RX = re.compile(
    r"(?:number |no )?(?:(?:photo|govt|government|national|state|official|legal|issued|personal) )*(?:id|uid|identity|identification|(?:id|identity) (?:proof|card|document)|proof identity|"
    r"document|citizenship|(?:birth|citizenship) certificate|dl|passport|pan|pan card|cedula|numero de documento)(?: (?:number|numbers|no|num|nr|id))?")
_ID_CAPITALS_RX = re.compile(r"\s*(?:SIN|NIE|RUT|DL|UID|PAN|A-?Number|A#)\s*(?:#|(?:no|number)\b\.?)?[\s:*]*")
_NO_ID_NUMBER = frozenset({"document", "citizenship", "birth certificate", "citizenship certificate", "identity", "identification", "national", "dl", "uid", "pan"})


def names_an_id(text: str) -> bool:
    """Does this label ask for the number of a government document? Only a complete bare label counts."""
    text = str(text or "").strip()
    if _ID_CAPITALS_RX.fullmatch(re.sub(r"^(?:enter|your|please|provide)\s+(?=[A-Z])", "", text, flags=re.I)):
        return True
    said = " ".join(re.sub(r"[^\w ]+", " ", _fold(_ID_AROUND_RX.sub(" ", text.replace("#", " number ")))).split())
    if said in ("pan", "pan card"):  # "PAN" the card, not "pan India"
        return bool(re.search(r"\bPAN\b", text))
    return bool(_ID_NUMBER_RX.fullmatch(said)) and said not in _NO_ID_NUMBER


def category(english: str) -> str:
    return next((name for name, rx in _CATEGORIES if rx.search(english)), "")


# ------------------------------------------------------------------------------------------------ local phrase tables
def _macro(language: str, name: str) -> str:
    text = data.MACROS[language][name]
    if name in ("in", "exp"):  # the longest wording first, so that nothing of it is left over for the slot
        text = "(" + "|".join(sorted(text.strip("()").split("|"), key=len, reverse=True)) + ")"
    return text


class _Phrase:
    """One pattern of question_canonical_data (syntax described there). Compiled on first use: most are never needed."""
    __slots__ = ("language", "english", "source", "words", "slots", "need", "_rx")

    def __init__(self, language: str, english: str, source: str):
        for _ in range(3):  # a macro may use another macro
            source = re.sub(r"@(\w+)", lambda m: "(" + _macro(language, m[1]) + ")", source)
        # "autorizado[s|a]": endings attached to a word, not separate words.
        source = re.sub(r"([^\s()\[\]|{}]+)\[([^\]]+)\]", lambda m: "(" + "|".join([m[1], *(m[1] + e.strip() for e in m[2].split("|"))]) + ")", source)
        self.language, self.english, self.source, self._rx = language, english, source, None
        literals = re.findall(r"[^\s()\[\]|{}]+", re.sub(r"\{[^}]*\}", " ", source))
        self.words = frozenset(_fold(w) for w in literals) | (frozenset(_fold(re.sub("([äöü])", r"\1e", w)) for w in literals) if language == "de" else frozenset())
        self.slots = "{" in source
        # How many of its own words a question must contain at the very least; saves compiling patterns that cannot match.
        short = source
        for _ in range(6):
            short = re.sub(r"\[[^\[\]()]*\]", " ", short)
            short = re.sub(r"\(([^\[\]()]*)\)", lambda m: " " + min(m[1].split("|"), key=lambda a: len(a.split())) + " ", short)
        self.need = max(1, len({w for w in re.sub(r"\{[^}]*\}", " ", short).split()}) - 1)

    def match(self, spaced: str, words: frozenset):
        if len(words & self.words) < self.need or not (self.slots or words <= self.words):
            return None
        if self._rx is None:
            self._rx = self._compile()
        return self._rx.fullmatch(spaced)

    def _compile(self) -> re.Pattern:
        out = []
        for part in re.findall(r"[()\[\]|]|\{[^}]+\}|[^\s()\[\]|{}]+", self.source):
            if part in "()[]|":
                out.append({"(": "(?:", "[": "(?:", "|": "|", ")": ")", "]": ")?"}[part])
            elif part.startswith("{"):
                out.append(rf" +(?P<{part[1:-1]}>\S.*?)")
            elif self.language == "de":
                out.append(" +" + "".join({"ä": "ae?", "ö": "oe?", "ü": "ue?"}.get(c, re.escape(_fold(c))) for c in part))
            else:
                out.append(" +" + re.escape(_fold(part)))
        return re.compile(f"(?:{''.join(out)}) *")


@lru_cache(maxsize=1)
def _phrases() -> dict:
    """{language: [phrases in table order]}"""
    out, english = {language: [] for language in data.LANGUAGES}, ""
    for line in data.PHRASES.strip().splitlines():
        if line.startswith("= "):
            english = line[2:].strip()
            continue
        language, _, patterns = line.partition(": ")
        out[language] += [_Phrase(language, english, p.strip()) for p in patterns.split(";") if p.strip()]
    return out


@lru_cache(maxsize=16)
def _phrase_words(language: str) -> frozenset:
    """Every literal word of one language's tables, for recognising and repairing foreign words."""
    words = {w for phrase in _phrases()[language] for w in phrase.words}
    for source in data.OPTIONS[language]:
        words.update(_fold(source).split())
    return frozenset(w for w in words if len(w) > 1)


def _slot_text(value: str, original: str) -> str:
    """The slot in its original letters (folding changed case and accents)."""
    by_fold = {_fold(w): w for w in _words(original)}
    return " ".join(by_fold.get(w, w) for w in value.split())


def _skill_slot(value: str, language: str, vocabulary: _Vocabulary) -> str | None:
    """'docker und kubernetes' -> 'docker and kubernetes'. None unless every part is a known skill."""
    ands, ors = (set(w.split()) for w in data.AND_OR[language])
    value = re.sub(r"\([^)]*\)$", "", value).strip()
    joiners, parts = set(), []
    masked = value
    for name in ("ci/cd", "tcp/ip", "pl/sql", "qemu/kvm", "pub/sub"):
        masked = masked.replace(name, name.replace("/", "\0"))
    translated = data.FOREIGN_SKILLS[language]
    for chunk in re.split(r"\s*[,;/&]\s*", masked):
        words, current = chunk.replace("\0", "/").split(), []
        for w in [*words, None]:
            if w is not None and w not in ands and w not in ors:
                current.append(w)
                continue
            if w in ands:
                joiners.add("and")
            elif w in ors:
                joiners.add("or")
            if current:
                parts.append(" ".join(current))
                current = []
    if not parts or len(joiners) > 1:
        return None
    out = []
    for part in parts:
        part = part.strip(" .")
        name = translated.get(part)
        if not name and (part in data.SKILLS or part in ALIASES or part in vocabulary.named and part in _SKILL_WORDS):
            name = part
        if not name and (stem := _uninflected(part, language)) != part:
            name = stem
        if not name and part.isalpha():
            near, _, doubt = _nearest(part, vocabulary)
            name = near if near in _SKILL_WORDS and not doubt else None
        if not name:
            return None
        out.append(name)
    joiner = joiners.pop() if joiners else "and"
    return out[0] if len(out) == 1 else f"{', '.join(out[:-1])} {joiner} {out[-1]}"


def _pay_slot(value: str) -> list | None:
    words, out = [w for w in re.split(r"[\s,;/()]+", value.strip(" .")) if w], []
    while words:
        for size in range(min(3, len(words)), 0, -1):
            meaning = data.PAY.get(" ".join(words[:size]))
            if meaning:
                out += [m for m in meaning.split(", ") if m not in out]
                words = words[size:]
                break
        else:
            if words[0] not in ("in", "en", "em", "und", "et", "y", "e", "w", "me", "mein"):
                return None
            words = words[1:]
    return out


def _fill(english: str, slots: dict, language: str, original: str, vocabulary: _Vocabulary) -> str | None:
    """Put the recognised slot values into the English question; None when a value is not recognised."""
    base = re.search(r"\{pay:? ?([^}]*)\}", english)
    if base:
        known = _pay_slot(slots.get("pay") or "")
        if known is None:
            return None
        wanted = [q for q in dict.fromkeys([base[1], *known]) if q]
        units = [q for q in wanted if q.startswith("per ")]
        if len(units) > 1 or {"gross", "net"} <= set(wanted):
            return None
        order = {"gross": 0, "net": 0}
        wanted.sort(key=lambda q: (order.get(q, 1), q))
        english = english.replace(base[0], f" ({', '.join(wanted)})" if wanted else "")
    for name, value in slots.items():
        if name == "pay":
            continue
        value = re.sub(r"\s+", " ", (value or "").strip(" .,'\"")).strip()
        if name == "skills":
            result = _skill_slot(value, language, vocabulary)
            shown = {_fold(w).strip("?.!"): w.strip("?.!") for w in re.split(r"[\s,;&()]+", original)}
            result = result and re.sub(r"[^\s,]+", lambda m: shown.get(m[0], m[0]) if m[0] not in ("and", "or") else m[0], result)
        elif name == "country":
            _load_countries()
            result = _COUNTRY_ISO.get(re.sub(r"^(?:der|die|den|dem|la|le|les|los|las|el|lo|gli|de|het|the|o|a|os|as) ", "", value))
        elif name == "language":
            result = next((en for en, names in data.LANGUAGE_NAMES.items() if value in names.split()), None)
        elif name == "city":
            shown = _slot_text(value, original)
            plain = len(value.split()) <= 3 and value.replace(" ", "").replace("-", "").isalpha()
            if not plain or set(value.split()) & (_phrase_words(language) | set(data.FUNCTION_WORDS.get(language, "").split())) - set(data.CITY_FORMS):
                return None  # "Pune or Mumbai", "our office": not one city
            result = data.CITY_FORMS.get(value) or (None if value in _COUNTRY_ISO else shown)
        elif name == "company":
            if value in ("uns", "nous", "nosotros", "noi", "ons", "nas", "conosco", "hamari company", "notre entreprise", "unserem unternehmen", "nuestra empresa", "nossa empresa"):
                result = "us"
            else:
                shown = _slot_text(value, original)
                result = shown if len(shown.split()) <= 5 and shown[:1].isupper() else None
        else:
            result = None
        if not result:
            return None
        english = english.replace("{" + name + "}", result)
    return english


def _lookup(text: str, vocabulary: _Vocabulary, languages=data.LANGUAGES) -> dict:
    """{language: English} for every table that knows this complete question."""
    if len(text) > 400:
        return {}
    text = _or_not(text)
    text = re.sub(r"(?<=[^\W\d_])(?:\((?:e|a|s|es|in|as|er|r|n)\)|[·*](?:e|in|s)\b)+", "", text)  # both genders: 'autorisé(e)'
    text = re.sub(r"\b([^\W\d_]+?)(kenntnisse|sprachkenntnisse|sprachniveau|niveau)\b",
                  lambda m: f"{m[1]} {m[2]}" if any(_fold(m[1]) in names.split() for names in data.LANGUAGE_NAMES.values()) else m[0], text, flags=re.I)
    folded, found = " " + _fold(text), {}
    spaced = re.sub(_GAP, " ", folded)  # same length, so a slot is read from the text with its punctuation
    words = frozenset(spaced.split())
    for language in languages:
        for phrase in _phrases()[language]:
            m = phrase.match(spaced, words)
            slots = {name: folded[slice(*m.span(name))] for name, value in m.groupdict().items() if value} if m else {}
            filled = _fill(phrase.english, slots, language, text, vocabulary) if m else None
            if filled:
                found[language] = filled
                break
    return found


def _lookup_misspelled(text: str, language: str, vocabulary: _Vocabulary) -> tuple[str, list]:
    """The same table after repairing foreign words. The complete question must fit a pattern, so a wrong repair fails."""
    words = _phrase_words(language)
    negations = set(data.NEGATION[language].split())
    fixed, corrections = _fold(text), []
    for token in dict.fromkeys(_words(fixed)):
        if token in words or token in negations or token in data.SKILLS or token in _SKILL_WORDS:
            continue
        if "\ufffd" in token:
            rx = re.compile(re.escape(token).replace("\ufffd", ".{1,2}?"))
            hits = [w for w in words if rx.fullmatch(w)]
        elif len(token) >= 5 and token.isalpha():
            limit = 2 if len(token) >= 9 else 1
            scored = [(s, w) for w in words if len(w) >= 5 and abs(len(w) - len(token)) <= limit and w[0] == token[0]
                      for s in [_slips(token, w, limit)] if s]
            low = min((s for s, _ in scored), default=0)
            hits = [w for s, w in scored if s == low]
        else:
            continue
        if len(hits) == 1:
            fixed = re.sub(rf"(?:^|(?<={_GAP})){re.escape(token)}(?=$|{_GAP})", hits[0], fixed)
            corrections.append((token, hits[0]))
    if not corrections:
        return "", []
    return _lookup(fixed, vocabulary, (language,)).get(language, ""), corrections


def _label_key(text: str) -> str:
    """A label in the writing of data.IDENTITY_LABELS: letters and digits, one spelling of alef, no vowel signs of Arabic and
    Hebrew, no spaces where a script does without them."""
    text = re.sub("[\u060c\u061b\u061f\u3001]", " ", str(text or ""))
    out = re.sub("[\u0591-\u05c7\u064b-\u065f\u0670\u0640\"'\u05f3\u05f4]", "", re.sub("[\u0622\u0623\u0625\u0671]", "\u0627", unicodedata.normalize("NFC", _fold(_clean(text)))))
    out = " ".join(_words(out.replace("-", " ")))
    return re.sub(r" ?([\u1100-\u11ff\u3040-\u30ff\u3130-\u318f\u3400-\u9fff\uac00-\ud7af]) ?", r"\1", out)


@lru_cache(maxsize=1)
def _identity_table() -> dict:
    """{label: (language, English)} of data.IDENTITY_LABELS."""
    return {_label_key(label): (language, english) for english, rows in data.IDENTITY_LABELS.items() for language, labels in rows.items() for label in labels.split("|")}


@lru_cache(maxsize=1)
def _identity_around() -> list:
    return [(language, re.compile(rf"(?:{before})?(.+?)(?:{after})?")) for language, (before, after) in data.IDENTITY_AROUND.items()]


# "(예: 홍길동)", "(例: name@example.com)": an example of what to type. Only a specimen name, a number or an address is dropped; any
# other text there may say whose it is.
_EXAMPLE_RX = re.compile(rf"\(\s*(?:{data.EXAMPLE_WORDS})\s*[:：.]?\s*(?:{data.SPECIMEN_NAMES}|[^()]*@[^()\s]*|[\d\s+().-]+)\s*\)", re.I)


def _identity_label(label: str) -> str:
    """English of a complete label for the applicant's own name, email or phone in another script; '' for anything else.
    A label in two languages ('\uc774\ub984 (First name)') counts when both name the same thing; the English one is the narrower."""
    table = _identity_table()
    label = _EXAMPLE_RX.sub(" ", label).strip()

    def read(text) -> tuple:
        key = _label_key(text)
        if key in table:
            return table[key]
        for language, rx in _identity_around():
            if (m := rx.fullmatch(key)) and (hit := table.get(m[1].strip())) and (hit[0] == language or hit[0] in ("zh", "ja") and language in ("zh", "ja")):
                return hit
        return "", ""
    language, english = read(label)
    if english:
        return english if language != "en" else ""
    halves = [p.strip() for p in re.split(r"\s*[()|/]\s*", label) if p.strip()]
    if len(halves) != 2:
        return ""
    (one, a), (other, b) = map(read, halves)
    if not a or not b or (one == "en") == (other == "en"):
        return ""
    foreign, own = (a, b) if other == "en" else (b, a)
    return own if foreign == own or foreign == "Full name" and own == "First name" and _label_key(halves[0] if other == "en" else halves[1]) in data.BARE_NAMES else ""


# ------------------------------------------------------------------------------------------------ language
_SCRIPTS = (("HIRAGANA", "ja"), ("KATAKANA", "ja"), ("HANGUL", "ko"), ("CJK", "zh"), ("DEVANAGARI", "hi"), ("ARABIC", "ar"), ("CYRILLIC", "ru"),
            ("GREEK", "el"), ("HEBREW", "he"), ("THAI", "th"), ("TAMIL", "ta"), ("TELUGU", "te"), ("BENGALI", "bn"), ("GUJARATI", "gu"),
            ("KANNADA", "kn"), ("MALAYALAM", "ml"), ("GURMUKHI", "pa"))


def _script(text: str) -> str:
    """Language of the first non-Latin script in the text, else ''."""
    names = {unicodedata.name(c, "").split()[0] for c in text if c > "\u024f" and c.isalpha()}
    language = next((code for script, code in _SCRIPTS if script in names), "")
    if language == "hi" and re.search(r"आहे|तुमच|तुम्ह|काय\b|आपल्य", text):
        return "mr"
    if language == "ru" and re.search(r"[іїєґ]", text.casefold()):
        return "uk"
    return language


def _english_share(text: str, vocabulary: _Vocabulary) -> float:
    words = [w for w in _words(text) if not w.isdigit()]
    if not words:
        return 1.0
    return sum(_fold(w) in vocabulary.known or _fold(w) in data.BRITISH or w.casefold() in data.SKILLS for w in words) / len(words)


def detect_language(text: str) -> str:
    """'en', one of the table languages, another code, or 'und'."""
    text = _clean(text)
    script = _script(text)
    if script:
        return script
    vocabulary = _vocabulary()
    folded = [_fold(w) for w in _words(text) if not w.isdigit()]
    if not folded:
        return "und"
    if re.search(r"\w-(?:vous|tu|t-(?:il|elle|on))\b", text, re.I):  # "Maîtrisez-vous Excel ?": only French turns verb and person around so
        return "fr"
    share = _english_share(text, vocabulary)
    scores = {}
    for language, words in data.FUNCTION_WORDS.items():
        function = {_fold(w) for w in words.split()}
        more = _phrase_words(language) - data.WORDS if language in data.LANGUAGES else frozenset()
        hits = sum(1.0 if w in function else .8 if w in more else 0 for w in folded)
        scores[language] = hits / len(folded)
    best = max(scores, key=scores.get)
    if scores[best] > share or (scores[best] >= .35 and share < .6):
        rivals = [k for k, v in scores.items() if v == scores[best]]
        return best if len(rivals) == 1 else "und"
    return "en" if share >= .5 or len(folded) < 3 and share > 0 else "und"


# ------------------------------------------------------------------------------------------------ options
_ONE = set("ein eine einem einen un une uno una um uma een jeden jedna एक ek".split())


def option_english(text: str, language: str) -> str:
    """English meaning of one option in a known language ('Tak' -> 'Yes', 'mehr als 5 Jahre' -> 'more than 5 years'), else ''."""
    label = _clean(text)
    if language == "en" or not re.search(r"[^\W\d_]", label):
        return label
    folded = " ".join(_words(_fold(label)))
    if language in data.YES_NO:
        pair = [_fold(w) for w in data.YES_NO[language]]
        return ("Yes", "No")[pair.index(folded)] if folded in pair else ""
    if language not in data.OPTIONS:
        return ""
    meaning = _option_table(language).get(folded) or data.SHARED_OPTIONS.get(folded)
    if meaning:
        return meaning
    before, after = data.MORE[language]
    rest, prefix, suffix = _fold(label).strip(" ."), "", ""
    for words, english in sorted(before.items(), key=lambda x: -len(x[0])):
        if rest.startswith(_fold(words) + " "):
            rest, prefix = rest[len(_fold(words)):].strip(), english + " "
            break
    rest = re.sub(r"^(?:de|da|von|van|od|from) (?=\d+(?:[.,]\d+)? ?(?:-|–|bis|a|do|tot) ?\d)", "", rest)  # "De 3 a 6"
    for words, english in sorted(after.items(), key=lambda x: -len(x[0])):
        if f" {_fold(words)}" in rest:
            rest, suffix = rest.replace(_fold(words), " ").strip(), " " + english
            break
    amount = re.fullmatch(r"(\d+(?:[.,]\d+)?|[^\W\d_]+)(?:\s*(?:-|–|bis|a|à|ate|do|tot|to|se|से)\s*(\d+(?:[.,]\d+)?))?\s*(\+?)\s*([^\d+]*)", rest)
    if amount:
        low = "1" if amount[1] in _ONE else amount[1]
        unit = data.UNITS[language].get(amount[4].strip(" ."), "")
        if low[0].isdigit() and (unit or not amount[4].strip()):
            unit = f" {unit}s" if unit and not (low == "1" and not amount[2]) else f" {unit}" if unit else ""
            return f"{prefix}{low}{'-' + amount[2] if amount[2] else ''}{amount[3]}{unit}{suffix}"
    _load_countries()
    if folded in _COUNTRY_ISO:
        return _COUNTRY_ISO[folded]
    return next((en for en, names in data.LANGUAGE_NAMES.items() if folded in names.split()), "")


@lru_cache(maxsize=16)
def _option_table(language: str) -> dict:
    return {" ".join(_words(_fold(k))): v for k, v in data.OPTIONS[language].items()}


def _option_texts(options) -> list[str]:
    return [str(o.get("text") or "") if isinstance(o, dict) else str(o) for o in options or ()]


@lru_cache(maxsize=4096)
def _options_language(texts: tuple) -> str:
    """The one language in which every option is known; '' when none or when two languages read them differently."""
    shown = [t for t in texts if _clean(t) and not _PLACEHOLDER_RX.fullmatch(_clean(t))]
    if not shown or len(shown) > 60 or all(not re.search(r"[^\W\d_]", t) for t in shown):
        return ""
    if all(_fold(_clean(t)) in data.WORDS | data.NEGATIONS | {"no", "mx"} for t in shown):
        return "en"
    readings = {}
    for language in data.LANGUAGES:
        meaning = tuple(option_english(t, language) for t in shown)
        if all(meaning):
            readings[language] = meaning
    if not readings:
        for language, pair in data.YES_NO.items():
            if {_fold(_clean(t)) for t in shown} == {_fold(w) for w in pair}:
                readings[language] = tuple(option_english(t, language) for t in shown)
    return next(iter(readings)) if readings and len(set(readings.values())) == 1 else ""


def options_language(options) -> str:
    return _options_language(tuple(_option_texts(options)))


def pick_option(options, english: str, language: str = "") -> int | None:
    """Index of the one option that means `english` ('Yes' -> 'Tak'). None when no option or more than one does."""
    texts = _option_texts(options)
    language = language if language and language != "und" else _options_language(tuple(texts))
    want = " ".join(_words(_fold(str(english or ""))))
    hits = []
    for i, text in enumerate(texts):
        meanings = {" ".join(_words(_fold(m))) for m in option_english(text, language or "en").split("|")}
        if want and want in meanings:
            hits.append(i)
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------------------------------------ permanent translations
_TRANSLATIONS = """CREATE TABLE IF NOT EXISTS question_translation(
  source_hash TEXT NOT NULL, model TEXT NOT NULL, english TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(source_hash, model))"""
_FAILURES = """CREATE TABLE IF NOT EXISTS question_translation_retry(
  source_hash TEXT PRIMARY KEY, model TEXT NOT NULL, tries INTEGER NOT NULL, retry_at REAL NOT NULL)"""
RETRY_SEC, RETRY_MAX_SEC = 600, 86400
_READY: set[str] = set()


TRANSLATED = [0]  # how many translations this process has added: a reading made before may be better now


def cached_reading(maxsize: int):
    """lru_cache for a function that reads questions: what was read before a new translation came is not used after it."""
    def around(read):
        held = lru_cache(maxsize=maxsize)(lambda _translated, *a, **k: read(*a, **k))

        @wraps(read)
        def reader(*a, **k):
            return held(TRANSLATED[0], *a, **k)
        reader.cache_clear, reader.cache_info = held.cache_clear, held.cache_info
        return reader
    return around


def _store():
    c = core.db()
    if str(core.DB_PATH) not in _READY:
        c.execute(_TRANSLATIONS)
        c.execute(_FAILURES)
        c.commit()
        _READY.add(str(core.DB_PATH))
    return c


def source_hash(text: str) -> str:
    return hashlib.sha256(_clean(text).encode("utf-8")).hexdigest()


def cached_translation(text: str) -> str:
    try:
        with _store() as c:
            row = c.execute("SELECT english FROM question_translation WHERE source_hash=? ORDER BY created DESC LIMIT 1", (source_hash(text),)).fetchone()
        return row[0] if row else _UNCONFIRMED.get((str(core.DB_PATH), source_hash(text)), "")
    except Exception:  # a cache that cannot be read only means asking or translating again
        _log.warning("Could not read saved question translations")
        return ""


def _may_send(text: str) -> bool:
    import question_english
    return bool(text) and len(text) <= 1200 and not question_english._PRIVATE.search(text)


_UNCONFIRMED: dict[tuple, str] = {}  # {(database, source hash): a translation nobody could check}: for this process, and never for an answer


def _confirmed(text: str, english: str) -> bool:
    """Do the local tables find every part of the question in the translation?"""
    language = _segment(text, "", "", _vocabulary()).language
    return not conflicts(text, english, language) and not unproven(text, english, language)


def _keep(c, key: str, model: str, english: str, now: float, text: str = "") -> None:
    """Keep a translation for all employers. One that the local tables cannot confirm is not kept: it is asked for again
    another day, and the owner answers the question meanwhile."""
    if english and text and not _confirmed(text, english):
        if len(_UNCONFIRMED) > 2000:
            _UNCONFIRMED.clear()
        _UNCONFIRMED[str(core.DB_PATH), key], english = english, ""
        TRANSLATED[0] += 1
    if english:
        TRANSLATED[0] += 1
        c.execute("INSERT OR REPLACE INTO question_translation VALUES(?,?,?,?)", (key, model, english, now))
        c.execute("DELETE FROM question_translation_retry WHERE source_hash=?", (key,))
    else:
        c.execute("INSERT INTO question_translation_retry VALUES(?,?,1,?) ON CONFLICT(source_hash) DO UPDATE SET "
                  "model=excluded.model, tries=tries+1, retry_at=?+MIN(?, ?*(1<<MIN(tries,10)))",
                  (key, model, now + RETRY_SEC, now, RETRY_MAX_SEC, RETRY_SEC))


BATCH, BATCH_CHARS = 20, 5000


def _no_time() -> bool:
    """This job's own clock runs on during a translation: near its end the rest is needed for the form itself."""
    try:
        from selected_apply import job_time_left
        left = job_time_left()
    except Exception:  # noqa: BLE001 - outside a job there is no limit
        return False
    return left is not None and left < JOB_RESERVE_SEC


JOB_RESERVE_SEC = 45  # one request takes up to 15 seconds


def translate_missing(questions, seconds: float = 20) -> int:
    """Translate the questions [(text, company)] that no local rule and no saved translation can read, those of one
    employer in one request: a translation is kept for all employers, so the text of one must not influence another's.
    Stops at `seconds`; a failure is retried after RETRY_SEC, so a slow or paused provider is asked once and not once per
    question. -> how many translations were added."""
    now, wanted, vocabulary = time.monotonic(), {}, _learned({})
    for text, company in dict.fromkeys((str(q or ""), str(c or "")) for q, c in questions):
        for part in (_clean(p) for p in text.split("|")):
            if len(part) > (2 if part.isascii() else 1) and _may_send(part) and not _PLACEHOLDER_RX.fullmatch(part):
                result = _segment(part, "", company, vocabulary)
                if result.source == "none" and result.language != "en":
                    wanted.setdefault(source_hash(part), (part, company))
    if not wanted:
        return 0
    added = 0
    try:
        import llm
        import question_english
        cfg = llm.cfg()
        if not question_english._approved(cfg):
            return 0
        with _store() as c:
            known = {r[0] for r in c.execute("SELECT source_hash FROM question_translation UNION SELECT source_hash FROM "
                                             "question_translation_retry WHERE retry_at>?", (time.time(),))}
        todo = [item for key, item in wanted.items() if key not in known]
        while todo and time.monotonic() - now < seconds and not _no_time():
            same = [part for part, company in todo if company == todo[0][1]]
            size = 1
            while size < min(BATCH, len(same)) and sum(map(len, same[:size + 1])) <= BATCH_CHARS:
                size += 1
            batch = same[:size]
            todo = [item for item in todo if item[0] not in batch]
            try:
                found, failed = question_english._translate_batch(batch) if len(batch) > 1 else None, False
                if found is None:  # one question, or a reply whose numbers can not be trusted: each on its own
                    for part in batch:
                        if time.monotonic() - now >= seconds or _no_time():
                            break
                        english, failed = _ask_model(part)
                        added += bool(english)
                        if failed:
                            break
                    if failed:
                        _pause([part for part, _ in todo] + batch, str(cfg["model"]))
                        break
                    continue
            except Exception as exc:  # noqa: BLE001
                _log.info("Question translation failed: %s", type(exc).__name__)
                found, failed = [""] * len(batch), True
            found = [en if en and _english_share(en, _vocabulary()) >= .5 else "" for en in found]
            with _store() as c:
                for part, english in zip(batch, found):
                    _keep(c, source_hash(part), str(cfg["model"]), english, time.time(), part)
            added += sum(map(bool, found))
            if failed:  # the provider is down: not one more request for the other questions either
                _pause([part for part, _ in todo], str(cfg["model"]))
                break
    except Exception as exc:  # translation is optional and must never stop a form
        _log.warning("Question translation unavailable: %s", type(exc).__name__)
    return added


@lru_cache(maxsize=16384)
def local_english(text: str) -> str:
    """The first part of a label in English by the local rules alone, '' when they cannot read it. The same text always
    gives the same result: no saved question, translation or profile changes it."""
    read = _segment(str(text or "").split("|")[0].strip(), "", "", _vocabulary())
    return read.text if read.confidence >= AUTO_USE and read.source != "none" or read.language == "en" else ""


def mostly_english(text: str) -> bool:
    """Plain Latin letters and mostly English words, though the language is not certain ("Fav IaC tool?")."""
    return str(text).isascii() and _english_share(str(text), _vocabulary()) >= .5


def is_foreign(question: str, options=(), company: str = "") -> bool:
    """Written in a language other than English, also when nobody can say which one."""
    read = canonical(question, options, {"company": company})
    if read.language == "en" or read.source == "bilingual":
        return False
    return read.language != "und" or any(ch.isalpha() and not ch.isascii() for ch in read.original)


def _pause(parts: list, model: str) -> None:
    """These questions wait RETRY_SEC as well, without counting as a failure of their own."""
    until = time.time() + RETRY_SEC
    with _store() as c:
        c.executemany("INSERT INTO question_translation_retry VALUES(?,?,0,?) ON CONFLICT(source_hash) DO UPDATE SET "
                      "retry_at=MAX(retry_at,excluded.retry_at)", [(source_hash(p), model, until) for p in parts])


def _translate(text: str) -> str:
    return _ask_model(text)[0]


def _ask_model(text: str) -> tuple[str, bool]:
    """(English, did the provider fail?) from the model question_english already uses and approves. Only the question
    text is sent."""
    import question_english
    if not _may_send(text) or _no_time():
        return "", False
    key = source_hash(text)
    try:
        import llm
        cfg = llm.cfg()
        if not question_english._approved(cfg):
            return "", False
        model, now = str(cfg["model"]), time.time()
        with _store() as c:
            row = c.execute("SELECT retry_at FROM question_translation_retry WHERE source_hash=?", (key,)).fetchone()
        if row and row[0] > now:
            return "", False
        # The undecorated call: its in-process cache would also keep an empty (failed) result.
        call = getattr(question_english._translate, "__wrapped__", question_english._translate)
        failed = False
        try:
            english = call(text, str(cfg["base_url"]).rstrip("/"), model)
        except Exception as exc:
            _log.info("Question translation failed: %s", type(exc).__name__)
            english, failed = "", True
        if english and _english_share(english, _vocabulary()) < .5:
            english = ""  # not English: a failed translation
        with _store() as c:
            _keep(c, key, model, english, now, text)
        return english, failed
    except Exception as exc:  # translation is optional and must never stop a form
        _log.warning("Question translation unavailable: %s", type(exc).__name__)
        return "", True


# ------------------------------------------------------------------------------------------------ learned vocabulary
_LEARNED: dict[str, tuple[float, frozenset, frozenset]] = {}
LEARN_SEC = 60


def _learned(context: dict) -> _Vocabulary:
    """Words of saved questions (known, so left alone) and skills of saved answers and the profile."""
    if "known" in context or "skills" in context:
        questions, skills = context.get("known") or (), context.get("skills") or ()
        return _vocabulary(_question_words(questions), frozenset(str(s).casefold() for s in skills))
    path = str(core.DB_PATH)
    held = _LEARNED.get(path)
    if held is None or time.monotonic() - held[0] > LEARN_SEC:
        questions, skills = [], set()
        try:
            with core.db() as c:
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_qa'").fetchone():
                    questions = [r[0] or "" for r in c.execute("SELECT question FROM form_qa ORDER BY id DESC LIMIT 3000")]
            profile = core.load_profile() or {}
            skills |= {str(s).casefold() for s in ((profile.get("screening") or {}).get("skill_years") or {})}
        except Exception:  # only the extra vocabulary is lost
            _log.debug("No learned vocabulary", exc_info=True)
        skills |= {q.split(":", 1)[1].strip().casefold() for q in questions if q.casefold().startswith("skill experience years:")}
        held = _LEARNED[path] = (time.monotonic(), _question_words(questions), frozenset(skills))
    return _vocabulary(held[1], held[2])


def _question_words(questions) -> frozenset:
    return frozenset(w for q in questions for w in re.findall(r"[a-z]{4,}", str(q).casefold()))


# ------------------------------------------------------------------------------------------------ the entry point
def canonical(question: str, options=(), context: dict | None = None) -> Canonical:
    """English canonical text of a form question, with language, corrections and confidence.

    context (all optional): company; language (a hint); allow_model (default False: only local rules and saved
    translations); known / skills (vocabulary instead of the saved questions and the profile)."""
    context = context or {}
    original = str(question or "")
    texts = tuple(_option_texts(options))
    hint = str(context.get("language") or "") or _options_language(texts)
    company = str(context.get("company") or "")
    vocabulary = _learned(context)
    parts = [p.strip() for p in original.split("|")]
    segments = [parts[0], *(p for p in parts[1:] if p and not _PLACEHOLDER_RX.fullmatch(_clean(p)))]
    formats = [_DATE_FORMAT_RX.search(p) for p in segments]
    results = [_segment(_DATE_FORMAT_RX.sub(" ", p) if m else p, hint, company, vocabulary) for p, m in zip(segments, formats)]
    for i, (segment, result) in enumerate(zip(segments, results)):
        if result.source == "none" and result.language != "en" and len(_clean(segment)) > (2 if _clean(segment).isascii() else 1):
            results[i] = _from_translation(result, _clean(segment), company, bool(context.get("allow_model")))
    for i, m in enumerate(formats):
        if m and results[i].source != "translation" and not _DATE_FORMAT_RX.search(results[i].text):
            month_first = m[1].lower() == "mm"
            shown = m[2].join(("MM", "DD") if month_first else ("DD", "MM")) + m[2] + ("YYYY" if len(m[4]) == 4 else "YY")
            results[i] = replace(results[i], text=f"{results[i].text} ({shown})".strip())
    first = results[0]
    kind = category(" ".join(r.text for r in results))
    confidence = min(r.confidence for r in results)
    reasons = [x for r in results for x in r.reasons]
    corrections = tuple(x for r in results for x in r.corrections)
    respelled = any(r.confidence < .97 for r in results)
    if kind == "consent" and (first.language != "en" or respelled) and confidence >= AUTO_USE:
        confidence = 0.5  # consent is given to a text; another text, also a translation of it, needs its own answer
        reasons.append("consent is never carried over from a different text")
    if kind and kind != "agreement" and any(r.source == "translation" for r in results) and confidence >= AUTO_USE:
        confidence = 0.6
        reasons.append(f"a machine translation of a {kind} question is not used for an answer")
    language = first.language
    meanings = tuple(option_english(t, hint or (language if language != "und" else "en")) for t in texts)
    return Canonical(" | ".join(r.text for r in results), original, language, corrections, round(confidence, 3), first.source, kind, meanings, tuple(dict.fromkeys(reasons)))


@lru_cache(maxsize=8192)
def _segment(text: str, hint: str, company: str, vocabulary: _Vocabulary) -> Canonical:
    """One label or question from local rules only."""
    label = _short_form_dropped(_spelled_acronym(_clean(text)))
    base = Canonical(label, text, "en")
    if not re.search(r"[^\W\d_]", label):
        return base
    script = _script(label)
    share = _english_share(label, vocabulary)
    foreign_hint = hint in data.LANGUAGES
    # 'Name' and 'Position' are English; 'Code postal' is made of English words too, but is a complete French label.
    if not script and share == 1 and not foreign_hint and not 1 < len(_words(label)) <= 3:
        return _as_english(base, label, company, vocabulary)
    english = None if script else _as_english(base, label, company, vocabulary)
    if len(label) < 60 and (known := _identity_label(label)):
        return replace(base, text=known, language=script or _identity_table().get(_label_key(label), ("und",))[0], source="table", confidence=0.95)  # a complete label, so nothing in it can deny or limit
    # An all-English label is not Hinglish: 'Full name' only happens to fit a Hinglish pattern too.
    found = _lookup(label, vocabulary, data.LANGUAGES if script or share < 1 or hint == "hi-Latn" else data.LANGUAGES[:-1])
    if found:
        if foreign_hint and hint in found:
            found = {hint: found[hint]}
        if len(set(found.values())) == 1:
            language = next(iter(found)) if len(found) == 1 else (hint if hint in found else _likelier(label, found))
            return _checked(base, label, found[language], language, "table", 0.95, (), company)
        likely = detect_language(label)
        if likely in found:
            return _checked(base, label, found[likely], likely, "table", 0.9, (), company)
        return replace(base, language="und", confidence=0.4, source="none", reasons=("the words mean different things in different languages",))
    if english:  # a word that an abbreviation rule read ("Mob. no.") is no evidence of another language
        repaired = {w for a, _ in english.corrections for w in _words(_fold(a))}
        if _english_share(english.text, vocabulary) == 1 and not (set(_words(_fold(label))) - repaired) & _foreign_words():
            return english
    if script and len(label) < 30:
        import question_english
        if known := question_english.english(label):
            return _checked(base, label, known, script, "table", 0.9, (), company)
    two = _bilingual(base, label, script, hint, company, vocabulary)
    if two:
        return two
    language = script or detect_language(label)
    if language == "und" and foreign_hint:
        language = hint
    if language == "en" and len(_words(label)) < 5 and any(len(w) > 3 and w in _foreign_words() for w in _words(_fold(label))):
        return replace(base, language="und", confidence=0.4, source="none", reasons=("two languages that could not be compared",))
    if language == "en" or language == "und" and not script:
        now = _english_share(english.text, vocabulary)
        if language == "en" or now >= .6 and english.corrections and not set(_words(_fold(label))) & _foreign_words():
            return english
    for candidate in ([language] if language in data.LANGUAGES else data.LANGUAGES if language == "und" else []):
        fixed, corrections = _lookup_misspelled(label, candidate, vocabulary)
        if fixed:
            return _checked(base, label, fixed, candidate, "table", 0.9, tuple(corrections), company)
    if language == "und" and len(_words(label)) < 3:
        return replace(base, language="und", confidence=0.6, source="none", reasons=("unknown words",))
    return replace(base, language=language, confidence=0.4, source="none", reasons=("not translated",))


@lru_cache(maxsize=1)
def _foreign_words() -> frozenset:
    return frozenset().union(*(_phrase_words(x) for x in data.LANGUAGES)) - data.WORDS


def _likelier(label: str, found: dict) -> str:
    language = detect_language(label)
    return language if language in found else next(iter(found))


def _as_english(base: Canonical, label: str, company: str, vocabulary: _Vocabulary) -> Canonical:
    text, corrections, confidence, reasons = _english(label, vocabulary, frozenset(_words(company.casefold())))
    if negated(re.sub(r"\bno\b\.?(?= of | ?$)|(?<=\bmobile )no\b|(?<=\bphone )no\b|(?<=\bcontact )no\b|(?<=\bph )no\b|(?<=\bmob )no\b|\bph\. no\b|\bw/o\b", " ", label, flags=re.I)) != negated(
            re.sub(r"\bwithout\b", " ", text) if re.search(r"\bw/o\b", label, re.I) else text):
        confidence, reasons = min(confidence, 0.4), [*reasons, "negation differs"]
    if "\ufffd" in text:
        confidence, reasons = min(confidence, 0.4), [*reasons, "unreadable letters"]
    return replace(base, text=text, corrections=tuple(corrections), confidence=confidence, reasons=tuple(reasons))


def _checked(base, label, english, language, source, confidence, corrections, company) -> Canonical:
    """A table entry still has to agree with the source about negation and numbers."""
    reasons = []
    if negated(label, language) != negated(english):
        reasons.append("negation differs")
    if _numbers(label) != _numbers(english):
        reasons.append("numbers differ")
    if any("\ufffd" in a for a, _ in corrections):
        confidence = min(confidence, 0.88)
    return replace(base, text=english, language=language, source=source, corrections=corrections,
                   confidence=min(confidence, 0.4) if reasons else confidence, reasons=tuple(reasons))


def _bilingual(base, label, script, hint, company, vocabulary) -> Canonical | None:
    """'日本での就労資格はありますか？ Are you authorized to work in Japan?', 'Nombre completo / Full name'."""
    if script:
        m = re.match(r"(?P<foreign>[^A-Za-z]+?)[\s(]*(?P<english>[A-Z][\x00-\x7f’–]*)$", label)
        english = m["english"].strip(" )(") if m else ""
        if english.count("(") > english.count(")"):
            english += ")"
        words = [w for w in _words(english) if w.casefold() in data.WORDS]
        if not m or len(words) < 2 or _english_share(english, vocabulary) < .7 or not re.search(r"[^\W\d_]{2,}", m["foreign"]):
            return None
        result = _as_english(base, english, company, vocabulary)
        polarity = negated(m["foreign"], script)
        numbers = _numbers(m["foreign"])
        if polarity is not None and polarity != negated(english) or numbers and numbers != _numbers(english):
            return replace(result, language=script, source="bilingual", confidence=0.4, reasons=("the two languages differ",))
        return replace(result, language=script, source="bilingual", confidence=min(result.confidence, 0.9 if polarity is not None else 0.88))
    parts = re.split(r"\s+[/–-]\s+", label)
    if len(parts) == 1 and (m := re.fullmatch(r"(.+?)\s*\(([^()]+)\)", label)):
        parts = [m[1], m[2]]
    if len(parts) != 2:
        return None
    read = [_segment(p, "", company, vocabulary) for p in parts]
    if {r.language == "en" for r in read} != {True, False} or min(r.confidence for r in read) < AUTO_USE:
        return None
    if _fold(read[0].text).strip(" ?.") != _fold(read[1].text).strip(" ?."):
        return None
    english, foreign = sorted(read, key=lambda r: r.language != "en")
    return replace(english, original=label, language=foreign.language, source="bilingual", confidence=min(r.confidence for r in read))


def _from_translation(result: Canonical, label: str, company: str, allow_model: bool) -> Canonical:
    english = cached_translation(label) or (_translate(label) if allow_model else "")
    if not english:
        return result
    differences = conflicts(label, english, result.language, company)
    unknown = any(d.startswith("cannot check") for d in differences)
    confidence = 0.88 if not differences else 0.7 if unknown and len(differences) == 1 else 0.4
    if not differences and (words := unproven(label, english, result.language, company)):
        confidence, differences = 0.8, [f"not found in the translation: {', '.join(words[:5])}"]  # the owner is asked
    return replace(result, text=english, source="translation", confidence=confidence, reasons=tuple(differences))
