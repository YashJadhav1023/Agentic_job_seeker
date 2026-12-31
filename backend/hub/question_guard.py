"""Never ask the owner the same thing twice.

Every place that creates an owner question goes through this module first:
  * form_qa.record_unanswered (the pending list): the same question waiting in other words is ONE pending row;
  * attention.ask_value (the live prompt): a job whose question was answered meanwhile goes on without asking, and a
    question another job just asked without getting an answer is not shown again;
  * a saved answer that probably, but not certainly, fits is offered as a confirmation: "You answered ... Use it here?".
    Yes makes this wording an alias of the saved question, No is remembered too.

SAME may be used without the owner, LIKELY only ever produces a confirmation, DIFFERENT is asked normally. Which of the
three it is, is decided by one replaceable function (use_matcher). Employer scope and sensitive questions are checked
here, outside of it, so no matcher can carry an answer across employers or answer a consent.
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import time
import unicodedata
from collections import namedtuple
from datetime import datetime, timedelta
from functools import lru_cache

import core
from question_meaning import _PEOPLE

SAME, LIKELY, DIFFERENT = "same", "likely", "different"
# text: the wording on the form. english: the same question in clean English (the text itself when it is not known).
Question = namedtuple("Question", "text company location answer english", defaults=("", "", "", ""))
Reading = namedtuple("Reading", "english confidence sensitive language", defaults=("",))

REPEAT_MINUTES = 60  # human_help.repeat_question_minutes: how long an unanswered live question is not shown again
JUST_ANSWERED_SEC = 15 * 60
MIN_SHOWN_SEC = 60  # a prompt that was withdrawn sooner than this was never really asked

_TABLES = (
    # `alias` is the normalized wording, `scope` '' (a fact about the candidate) or the employer it holds for. source:
    # 'owner' = confirmed or refused by the owner; 'match' = two wordings that shared one pending question.
    """CREATE TABLE IF NOT EXISTS question_alias(
      id INTEGER PRIMARY KEY, alias TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '', target TEXT NOT NULL,
      target_qkey TEXT NOT NULL DEFAULT '', verdict TEXT NOT NULL,
      source TEXT NOT NULL DEFAULT 'owner', question TEXT NOT NULL DEFAULT '', created_at TEXT,
      UNIQUE(alias, scope, target))""",
    # Saved rows whose answer is the answer of another row (`target_qkey`): they follow it when it changes.
    "CREATE TABLE IF NOT EXISTS question_copy(qkey TEXT PRIMARY KEY, target_qkey TEXT NOT NULL)",
    # Employers whose job waits for a pending question that was first asked by another employer.
    "CREATE TABLE IF NOT EXISTS question_waiter(qkey TEXT NOT NULL, company TEXT NOT NULL, PRIMARY KEY(qkey, company))",
    # Which job asks for a missing skill right now (form_qa.claim_skill_question lets only one do it).
    "CREATE TABLE IF NOT EXISTS question_claim(qkey TEXT PRIMARY KEY, url TEXT NOT NULL, at REAL NOT NULL)",
)


def ensure(c) -> None:
    for ddl in _TABLES:
        c.execute(ddl)


# A new question is compared with every saved one, and parallel lanes wait while that happens inside a transaction.
# These answers depend on the text alone, so each is worked out once per process.
@lru_cache(maxsize=16384)
def _portable(question: str, company: str = "", answer: str = "") -> bool:
    import form_qa
    return form_qa.is_portable(question, company, answer)


@lru_cache(maxsize=16384)
def _scope(question: str, company: str, location: str) -> str:
    import form_qa
    return form_qa.scope_for(question, company, location)


@lru_cache(maxsize=16384)
def _open_fact(text: str) -> bool:
    """Not a consent, authorization, salary, protected fact or country-bound question."""
    import form_qa
    return form_qa.is_semantic_eligible(text) and not form_qa.is_location_dependent(text)


@lru_cache(maxsize=16384)
def norm(question: str) -> str:
    """Comparable text in any alphabet: 'Kündigungsfrist *' -> 'kundigungsfrist'."""
    import form_qa
    text = unicodedata.normalize("NFKD", form_qa._signs_as_words(form_qa._asked_part(question))).casefold()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w+#]+", " ", text).split())[:300]


# ---------------------------------------------------------------- the replaceable matcher
_EXPERIENCE_RX = re.compile(r"\b(?:experience\w*|skills?|knowledge|proficien\w*|hands on|expertise|competenc\w*|tools?|technolog\w*)\b")
# Words that change what is asked. A question that has one of a group never matches one that has another, or none.
# "current" is not listed: it is what a question means without a word for time, and expected / previous are listed.
_DECISIVE = [re.compile(rf"\b(?:{words})\b") for words in (
    r"expected|expect|desired|preferred|future|target",
    r"previous|previously|last|past|former|formerly|prior|earlier",
    r"days?|daily", r"weeks?|weekly", r"months?|monthly", r"years?|yearly|annual|annually", r"hours?|hourly",
    *_PEOPLE.split("|"), r"contact (?:person|name)|person to contact|beneficiary|representative",  # whose data it is
    r"employer|company|organi[sz]ation", r"employees?", r"recruiter|agency",
    r"home", r"work|office|business", r"permanent", r"temporary", r"alternat\w*|secondary|second|other", r"primary|main",
    r"minimum|min|at least", r"maximum|max|at most", r"first|given", r"middle", r"family|surname",
    r"start|starting|from", r"end|ending|until|till|to date", r"with", r"name", r"date", r"(?:dd|tt|jj|gg|mm) (?:mm|dd) (?:yy|yyyy|jjjj|aaaa|rrrr)", r"number", r"code", r"address", r"url|link")]


_QUESTION_WORDS = {"how", "long", "official", "standard", "exact", "total"}


@lru_cache(maxsize=16384)
def _light_words(question: str) -> tuple:
    import form_qa
    return tuple(w for w in form_qa._text_form(question, near=True)[1] if w not in _QUESTION_WORDS)


@lru_cache(maxsize=16384)
def _decisive(text: str) -> tuple:
    return tuple(bool(rx.search(text)) for rx in _DECISIVE)


def _join_typos(left: tuple, right: tuple) -> tuple[set, set]:
    """Both word sets, with a misspelt word replaced by the word it clearly means on the other side."""
    a, b = set(left), set(right)
    for word in sorted(a - b):
        if len(word) >= 5:
            near = [w for w in b - a if len(w) >= 5 and difflib.SequenceMatcher(None, word, w).ratio() >= .88]
            if len(near) == 1:
                a = (a - {word}) | {near[0]}
    return a, b


def default_matcher(new: Question, saved: Question) -> str:
    """Equal canonical forms are the same question; one wording inside the other is likely the same."""
    import form_qa
    a_text, b_text = new.english or new.text, saved.english or saved.text
    if norm(a_text) == norm(b_text):
        return SAME
    parts = form_qa._same(a_text, b_text)
    if parts in (SAME, DIFFERENT):
        return parts
    canon = form_qa.canonical_question(a_text)
    if canon is not None and canon == form_qa.canonical_question(b_text):
        return SAME
    pair = a_text, b_text
    a_text, b_text = norm(a_text), norm(b_text)
    if _decisive(a_text) != _decisive(b_text):
        return DIFFERENT
    a, b = _join_typos(*map(_light_words, pair))
    extra = a ^ b
    if not a or not b or "you" in extra or (extra and (len(a & b) < 2 or len(extra) > 2)):
        return DIFFERENT
    if extra and (not (a <= b or b <= a) or _EXPERIENCE_RX.search(a_text) or _EXPERIENCE_RX.search(b_text)):
        return DIFFERENT  # each side names something the other does not, or an additional skill
    return LIKELY if form_qa.guards_pass(*pair, "", "") else DIFFERENT


_matcher = default_matcher


def use_matcher(matcher=None) -> None:
    """Replace the comparison. matcher(new: Question, saved: Question) -> SAME | LIKELY | DIFFERENT; None: the default.
    A SAME that rests on an uncertain translation or spelling is lowered to LIKELY by compare()."""
    global _matcher
    _matcher = matcher or default_matcher


_READINGS: dict[tuple, Reading] = {}
# A reading that is not certain is looked at again: a translation can arrive later. key -> (until, with the model, reading)
_UNSURE: dict[tuple, tuple] = {}
_READ_AT: dict[tuple, int] = {}  # the translations known at that time; a new one may be the missing one
_UNSURE_SEC, _UNTRANSLATED_SEC = 60, 600
_SAVED_TRANSLATIONS = 2  # saved questions in another language that one new question may have translated
_TRUSTED, _READABLE = .85, .7  # below _TRUSTED the owner confirms, below _READABLE only the original wording counts


def read(question: str, company: str = "", *, allow_model: bool = False) -> Reading:
    """The question in clean English through question_canonical (spelling, language), or question_english without it."""
    key = (str(question or ""), company)
    if key in _READINGS:
        return _READINGS[key]
    until, with_model, held = _UNSURE.get(key, (0.0, False, None))
    try:
        from question_canonical import TRANSLATED
        added = TRANSLATED[0]
    except Exception:  # noqa: BLE001 - optional
        added = 0
    if held and _READ_AT.get(key) == added and time.monotonic() < until and (with_model or not allow_model):
        return held
    try:
        from question_canonical import canonical
        found = canonical(key[0], (), {"company": company, "allow_model": allow_model})
        out, final = Reading(found.text or key[0], float(found.confidence), bool(found.category), str(found.language)), True
    except Exception:  # noqa: BLE001 - optional: the original wording is compared
        out, final = _plain_reading(key[0], allow_model), allow_model
    if out.confidence < _READABLE:
        out = out._replace(english=key[0])
    final = final and out.confidence >= _TRUSTED
    store, value = (_READINGS, out) if final else (
        _UNSURE, (time.monotonic() + (_UNTRANSLATED_SEC if allow_model else _UNSURE_SEC), allow_model, out))
    if len(store) >= 4096:
        store.clear()
        _READ_AT.clear()
    store[key] = value
    if store is _UNSURE:
        _READ_AT[key] = added
    return out


def _translate_saved(rows: list) -> None:
    """Saved questions in another language that were never translated: a few at a time, each kept permanently."""
    left = _SAVED_TRANSLATIONS
    for r in rows:
        text, company = str(r["question"] or ""), r["company"] or ""
        if left and read(text, company).confidence < _READABLE:
            import form_qa
            if form_qa.is_semantic_eligible(text) and not _UNSURE.get((text, company), (0, False))[1]:
                read(text, company, allow_model=True)
                left -= 1


def _plain_reading(question: str, allow_model: bool) -> Reading:
    try:
        import question_english
        english = question_english.english(question, allow_model=allow_model)
    except Exception:  # noqa: BLE001
        english = ""
    return Reading(english, _READABLE, False) if english and norm(english) != norm(question) else Reading(question, 1.0, False)


def _named(question: str) -> str:
    """The kind of a question form_qa has a dedicated safe form for (adult, skill_years, ...), else ''."""
    import form_qa
    canon = form_qa.canonical_question(question)
    return canon[0] if canon and canon[0] != "text" else ""


def _comparable(text: str, reading: Reading) -> bool:
    """An open fact in either wording."""
    return not reading.sensitive and _open_fact(text) and _open_fact(reading.english)


def compare(new: Question, saved: Question) -> str:
    """The matcher's verdict inside the limits no matcher may cross."""
    import form_qa
    places = [form_qa.place(q.text) for q in (new, saved)]
    if places[0][1] or places[1][1]:  # a label that only has a meaning in its section, or on its own form
        return SAME if places[0][1] != form_qa._ONCE and form_qa._storage_key(new.text, new.company, new.location) == form_qa._storage_key(
            saved.text, saved.company, saved.location) else DIFFERENT
    new, saved = new._replace(text=places[0][0]), saved._replace(text=places[1][0])
    new_scope = _scope(new.text, new.company, new.location)
    saved_scope = _scope(saved.text, saved.company, saved.location)
    known = "__unknown_" not in new_scope
    if known and new_scope == saved_scope and norm(new.text) and norm(new.text) == norm(saved.text):
        return SAME
    if "@" in new_scope or "@" in saved_scope:
        return DIFFERENT  # visa, relocation, office attendance: one employer, one country, one wording
    same_employer = not form_qa._hidden_employer(new.company) and form_qa.key(new.company) == form_qa.key(saved.company)
    a, b = read(new.text, new.company), read(saved.text, saved.company)
    trusted = min(a.confidence, b.confidence) >= _TRUSTED
    parts = form_qa._same(new.text, saved.text, company=new.company, saved_company=saved.company, location=new.location, saved_location=saved.location)
    if parts == DIFFERENT:
        return DIFFERENT  # a part that decides is not equal
    if parts == SAME and (known and same_employer or _portable(new.text, new.company) and _portable(saved.text, saved.company, saved.answer)):
        return SAME if trusted else LIKELY
    named = _named(a.english)
    if named:
        # The form filler already treats equal dedicated forms as one question; nothing else is comparable to them.
        equal = form_qa.canonical_question(a.english) == form_qa.canonical_question(b.english)
        plain = a.english == new.text and b.english == saved.text
        if not equal or (named == "worked_at" and not same_employer) or (not plain and (a.sensitive or b.sensitive)):
            return DIFFERENT
        return SAME if trusted else LIKELY
    if not _comparable(new.text, a) or not _comparable(saved.text, b):
        return DIFFERENT  # only the exact question above
    about_me = (_portable(new.text, new.company) and _portable(a.english, new.company)
                and _portable(saved.text, saved.company, saved.answer) and _portable(b.english, saved.company))
    if not about_me and not (known and same_employer):
        return DIFFERENT
    try:
        verdict = _matcher(new._replace(english=a.english), saved._replace(english=b.english))
    except Exception:  # noqa: BLE001 - without a comparison the owner is asked
        logging.getLogger(__name__).warning("Could not compare two form questions")
        return DIFFERENT
    if verdict == SAME and not trusted:
        return LIKELY
    return verdict if verdict in (SAME, LIKELY) else DIFFERENT


# ---------------------------------------------------------------- aliases
def _alias_scope(question: str, company: str) -> str | None:
    """Where an alias of this wording holds: '' everywhere, an employer key, or None (never stored)."""
    import form_qa
    if form_qa._reads_portable(question, company, _READABLE):  # the owner confirms what an uncertain reading says
        return ""
    scope = form_qa.scope_for(question, company)
    return None if "@" in scope or scope == "__unknown_company__" else scope


def _set_alias(c, question: str, company: str, target_row, verdict: str, source: str = "owner", copy_qkey: str = "") -> bool:
    if copy_qkey and copy_qkey != target_row["qkey"]:
        c.execute("DELETE FROM question_copy WHERE qkey=?", (copy_qkey,))
        if verdict == SAME:
            c.execute("INSERT INTO question_copy(qkey,target_qkey) VALUES(?,?)", (copy_qkey, target_row["qkey"]))
    scope = _alias_scope(question, company)
    alias, target = norm(question), norm(target_row["question"])
    if scope is None or not alias or not target or alias == target:
        return False
    if source == "match" and c.execute("SELECT 1 FROM question_alias WHERE alias=? AND scope=? AND target=? AND source='owner'",
                                       (alias, scope, target)).fetchone():
        return False  # the owner's own yes or no is never replaced by a guess
    if verdict == SAME:  # one wording points to one saved question
        c.execute("DELETE FROM question_alias WHERE alias=? AND scope=? AND verdict=? AND target<>?", (alias, scope, SAME, target))
    c.execute("INSERT INTO question_alias(alias,scope,target,target_qkey,verdict,source,question,created_at) "
              "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(alias,scope,target) DO UPDATE SET target_qkey=excluded.target_qkey,"
              "verdict=excluded.verdict,source=excluded.source,created_at=excluded.created_at",
              (alias, scope, target, target_row["qkey"], verdict, source, str(question)[:300], core.now_iso()))
    return True


def rejected(question: str, saved_question: str, company: str = "") -> bool:
    """The owner said that the answer to `saved_question` does not belong to `question`."""
    import form_qa
    try:
        with form_qa._db() as c:
            return _rejected(c, question, saved_question, company)
    except Exception:  # noqa: BLE001
        return True  # unreadable memory: ask rather than reuse


def _rejected(c, question: str, saved_question: str, company: str) -> bool:
    import form_qa
    return bool(c.execute("SELECT 1 FROM question_alias WHERE alias=? AND target=? AND verdict=? AND scope IN ('',?)",
                          (norm(question), norm(saved_question), DIFFERENT, form_qa.key(company))).fetchone())


def aliased(question: str, company: str = "", options: list | None = None, kind: str = "text") -> tuple[str, str] | None:
    """(answer, saved question) through a stored alias of this exact wording: the target's CURRENT answer, if this form
    can take it. Used by form_qa.equivalent_answer."""
    import form_qa
    if form_qa.is_location_dependent(question) or form_qa.place(question)[1]:
        return None
    with form_qa._db() as c:
        rows = c.execute("SELECT a.scope AS alias_scope,q.* FROM question_alias a JOIN form_qa q ON q.qkey=a.target_qkey "
                         "WHERE a.alias=? AND a.verdict=? AND a.scope IN ('',?) AND q.answer IS NOT NULL AND TRIM(q.answer)<>'' "
                         "ORDER BY a.scope DESC", (norm(question), SAME, form_qa.key(company))).fetchall()
    for row in rows:
        if not row["alias_scope"] and not (form_qa._reads_portable(question, company, _READABLE, unread=True) and (
                not row["scope"] or form_qa.is_portable(row["question"], row["company"], row["answer"]))):
            continue
        canon = form_qa.canonical_question(question) or ("text",)
        answer = form_qa._fits_question(canon, row["answer"], [], kind)
        shown = None
        if answer is not None and not (options and str(row["answer"]).startswith("[")):
            shown = (_as_option(options, answer) if kind == "checkbox" else
                     _written(answer, row["question"], row["company"] or "", question, company, options))
        if shown:
            return shown, row["question"]
    return None


def _dicts(options) -> list[dict]:
    return [o if isinstance(o, dict) else {"text": str(o)} for o in options or []]


def _as_option(options, answer: str) -> str | None:
    """`answer` as this form writes it: the option it means, or the text itself without options."""
    from career_apply_decide import _signs_differ, match_option
    opts = _dicts(options)
    if not opts:
        return answer
    i = match_option(opts, answer)
    if i is None:
        i = _option_meaning(opts, answer)
    return None if i is None or _signs_differ(str(answer or ""), str(opts[i].get("text") or "")) else str(opts[i].get("text") or "")


def _option_meaning(opts: list[dict], answer: str) -> int | None:
    """The one option that means `answer` in the language of the form ('Yes' -> 'Tak')."""
    try:
        from question_canonical import pick_option
        return pick_option([str(o.get("text") or "") for o in opts], answer)
    except Exception:  # noqa: BLE001 - optional: then only equal texts match
        return None


def _language(question: str, company: str) -> str:
    """The language a form speaks, '?' when it is only known not to be English. Hindi in Latin letters takes English."""
    reading = read(question, company)
    if reading.language in ("", "und"):
        return "en" if str(question).isascii() and norm(reading.english) == norm(question) else "?"
    return "en" if reading.language == "hi-Latn" else reading.language


def _language_named(text: str) -> str:
    """'French' for "Français", "Französisch" or "French", else ''."""
    from question_canonical_data import LANGUAGE_NAMES
    folded = norm("".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)))
    return next((en for en, names in LANGUAGE_NAMES.items() if folded in names.split()), "")


def _yes_or_no(answer: str, language: str) -> str:
    from career_apply_decide import explicit_bool
    said = explicit_bool(answer)
    if said is not None:
        return "Yes" if said else "No"
    try:
        from question_canonical import option_english
        meaning = option_english(answer, language) if language not in ("en", "?") else ""
    except Exception:  # noqa: BLE001 - optional
        meaning = ""
    return meaning if meaning in ("Yes", "No") else ""


def _written(answer: str, saved_question: str, saved_company: str, question: str, company: str, options=None) -> str | None:
    """The saved `answer` as the form that asks `question` needs it, or None when only the owner can write it: one of its
    options, Yes / No in its language, or the text itself. Prose in another language is never put into a form."""
    answer = str(answer or "").strip()
    if named := _language_named(answer):  # his mother tongue "Français" is "French" on the next form
        if options:
            hits = [str(o) for o in options if _language_named(str(o)) == named]
            if len(hits) == 1:
                return hits[0]
        elif _language(question, company) == "en":
            return named
    if options or norm(question) == norm(saved_question):
        fits = _as_option(options, answer)
        said = _yes_or_no(answer, _language(saved_question, saved_company)) if fits is None else ""
        return _as_option(options, said) if said else fits  # "Sí" on a form that offers Yes and No
    here, there = _language(question, company), _language(saved_question, saved_company)
    if here == there != "?":
        return answer
    said = _yes_or_no(answer, there)
    if said:
        from career_apply_decide import _yes_no_word
        return said if here == "en" else _yes_no_word(said, here) or None
    return None if len(answer.split()) > 4 or re.search(r"\w{2}[.!?。।]$", answer) else answer


def after_save(c, qkey: str, question: str, answer: str) -> list[tuple]:
    """Keep confirmed copies in step inside the caller's transaction. -> [(question, old, new, qkey)] that changed.

    The saved question changed: every wording linked to it follows. A linked wording was given its own answer instead: it
    stops following. Other pending rows that ask the same thing are answered with it."""
    source = c.execute("SELECT q.* FROM question_copy k JOIN form_qa q ON q.qkey=k.target_qkey WHERE k.qkey=?", (qkey,)).fetchone()
    if source:
        own = c.execute("SELECT options,company FROM form_qa WHERE qkey=?", (qkey,)).fetchone()
        if not own or not _same_text(_written(source["answer"], source["question"], source["company"] or "", question,
                                              own["company"] or "", _options(own)), answer):
            c.execute("DELETE FROM question_copy WHERE qkey=?", (qkey,))
            c.execute("UPDATE question_alias SET verdict=? WHERE alias=? AND target_qkey=? AND source='owner'",
                      (DIFFERENT, norm(question), source["qkey"]))
    changed, mine = [], c.execute("SELECT company FROM form_qa WHERE qkey=?", (qkey,)).fetchone()
    row_company = (mine["company"] or "") if mine else ""
    for a in c.execute("SELECT q.* FROM question_copy k JOIN form_qa q ON q.qkey=k.qkey WHERE k.target_qkey=?", (qkey,)).fetchall():
        if not a["answer"]:
            continue
        new = _written(answer, question, row_company, a["question"], a["company"] or "", _options(a))
        if new is None:  # this form cannot say the new answer: it is asked again when it is needed
            c.execute("DELETE FROM form_qa WHERE id=?", (a["id"],))
            c.execute("DELETE FROM question_copy WHERE qkey=?", (a["qkey"],))
        elif new != a["answer"]:
            c.execute("UPDATE form_qa SET answer=?,answered_at=? WHERE id=?", (new, core.now_iso(), a["id"]))
        else:
            continue
        changed.append((a["question"], a["answer"], new, a["qkey"], a["scope"]))
    return changed + _settle_twins(c, qkey, answer)


def _settle_twins(c, qkey: str, answer: str) -> list[tuple]:
    """Rows recorded before the questions were recognised as one (or by an older version) get this answer too."""
    row = c.execute("SELECT * FROM form_qa WHERE qkey=?", (qkey,)).fetchone()
    if not row or row["context"] or row["multi"] or str(answer).startswith("["):
        return []
    saved, settled = Question(row["question"], row["company"] or "", row["location"] or "", answer), []
    for twin in c.execute("SELECT * FROM form_qa WHERE (answer IS NULL OR answer='') AND qkey<>? AND context='' AND multi=0",
                          (qkey,)).fetchall():
        company = twin["company"] or ""
        new = _written(answer, row["question"], row["company"] or "", twin["question"], company, _options(twin))
        if (not new or compare(Question(twin["question"], company, twin["location"] or ""), saved) != SAME
                or _rejected(c, twin["question"], row["question"], company)):
            continue
        c.execute("UPDATE form_qa SET answer=?,answered_at=?,suggest='' WHERE id=?", (new, core.now_iso(), twin["id"]))
        _set_alias(c, twin["question"], company, row, SAME, "match", twin["qkey"])
        c.execute("UPDATE OR IGNORE question_waiter SET qkey=? WHERE qkey=?", (qkey, twin["qkey"]))
        add_waiter(c, row, company)
        settled.append((twin["question"], None, new, twin["qkey"], twin["scope"]))
    return settled


def _same_text(a, b) -> bool:
    """Equal answers apart from case and spaces, in any alphabet; an empty text equals nothing."""
    a, b = (" ".join(str(x or "").casefold().split()) for x in (a, b))
    return bool(a) and a == b


def _options(row) -> list:
    try:
        return json.loads(row["options"] or "[]") if row else []
    except (ValueError, TypeError):
        return []


def follow_key(c, old: str, new: str, promoted: bool = True) -> None:
    """A saved question is stored under another key now: links, copies and waiting employers follow, and so does the profile
    value it gave (promoted), unless that value belongs to an answer that is no longer in force."""
    c.execute("UPDATE question_alias SET target_qkey=? WHERE target_qkey=?", (new, old))
    for table, column in (("question_copy", "qkey"), ("question_copy", "target_qkey"), ("question_waiter", "qkey"), ("question_claim", "qkey")):
        c.execute(f"UPDATE OR IGNORE {table} SET {column}=? WHERE {column}=?", (new, old))
        c.execute(f"DELETE FROM {table} WHERE {column}=?", (old,))
    c.execute("DELETE FROM question_copy WHERE qkey=target_qkey")
    for row in c.execute("SELECT key,value FROM kv WHERE key LIKE 'profile_promotion:%'").fetchall() if promoted else ():
        layers = json.loads(row["value"])
        mine = [x for x in (layers if isinstance(layers, list) else [layers]) if isinstance(x, dict) and x.get("qkey") == old]
        if mine:
            for layer in mine:
                layer["qkey"] = new
            c.execute("UPDATE kv SET value=? WHERE key=?", (json.dumps(layers), row["key"]))


def after_delete(c, qkey: str, question: str) -> list[tuple]:
    """A saved question was deleted: its aliases go, and so do the copies of its answer."""
    gone = [(a["question"], a["answer"], None, a["qkey"], a["scope"]) for a in c.execute(
        "SELECT q.* FROM question_copy k JOIN form_qa q ON q.qkey=k.qkey WHERE k.target_qkey=? AND q.answer IS NOT NULL",
        (qkey,)).fetchall()]
    for _, _, _, copy_key, _ in gone:
        c.execute("DELETE FROM form_qa WHERE qkey=?", (copy_key,))
    c.execute("DELETE FROM question_alias WHERE target_qkey=?", (qkey,))
    mine = c.execute("SELECT target_qkey FROM question_copy WHERE qkey=?", (qkey,)).fetchone()
    if mine:  # the owner removed a wording: it no longer stands for the saved question either
        c.execute("DELETE FROM question_alias WHERE target_qkey=? AND verdict=? AND alias=?",
                  (mine[0], SAME, norm(question)))
    c.execute("DELETE FROM question_copy WHERE qkey=? OR target_qkey=?", (qkey, qkey))
    c.execute("DELETE FROM question_waiter WHERE qkey=?", (qkey,))
    return gone


# ---------------------------------------------------------------- one pending question for several jobs
def _yes_no(options: list) -> bool:
    from career_apply_decide import _yes_no_choices
    opts = _dicts(options)
    return len(opts) == 2 and (_yes_no_choices(opts) or {_as_option(opts, "Yes"), _as_option(opts, "No")} == {str(o.get("text") or "") for o in opts})


def _same_choices(mine: list, theirs: list) -> bool:
    """An answer to one of these two fields can be written into the other."""
    if not mine or not theirs:
        listed = [str(o) for o in mine or theirs]
        # A list given to a text question must be short enough to be complete and readable in another form's language.
        return len(listed) < 30 and all(o.isascii() for o in listed) and not (listed and _yes_no(listed))
    if {norm(o) for o in mine} == {norm(o) for o in theirs}:
        return True
    return _yes_no(mine) and _yes_no(theirs)


def prepare(question: str, company: str) -> None:
    """Read the new and the waiting questions before a write transaction starts: reading may create its own tables, which
    would wait for that transaction."""
    import form_qa
    try:
        with form_qa._db() as c:
            rows = c.execute("SELECT question,company,location FROM form_qa WHERE answer IS NULL OR answer=''").fetchall()
        for text, employer, place in [(question, company, ""), *((r["question"], r["company"] or "", r["location"] or "") for r in rows)]:
            english = read(text, employer).english
            _scope(text, employer, place)
            for wording in {text, english}:  # the slow part of compare(), remembered for the transaction
                _portable(wording, employer), _open_fact(wording), form_qa.canonical_question(wording)
    except Exception:  # noqa: BLE001 - only a warm-up
        pass


def pending_twin(c, question: str, options: list, company: str, location: str, group: str, multi: bool, qkey: str):
    """The row that already waits for the same answer in other words (run inside the caller's write transaction)."""
    if group or multi:
        return None  # options of a group are only comparable within it
    new = Question(question, company, location)
    for row in c.execute("SELECT * FROM form_qa WHERE (answer IS NULL OR answer='') AND qkey<>? AND context='' AND multi=0 "
                         "ORDER BY id", (qkey,)).fetchall():
        if (_same_choices(list(options or []), _options(row)) and not _rejected(c, question, row["question"], company)
                and compare(new, Question(row["question"], row["company"] or "", row["location"] or "")) == SAME):
            return row
    return None


def join_pending(c, question: str, options: list, company: str, row) -> None:
    """This job waits for `row` as well: count it, link the wording, and offer its choices when the row has none."""
    import form_qa
    c.execute("UPDATE form_qa SET seen=seen+1 WHERE id=?", (row["id"],))
    if options and not _options(row):
        c.execute("UPDATE form_qa SET options=? WHERE id=?", (json.dumps([str(o)[:120] for o in options][:30]), row["id"]))
    _set_alias(c, question, company, row, SAME, "match")
    add_waiter(c, row, company)


def add_waiter(c, row, company: str) -> None:
    import form_qa
    waiting = form_qa.key(company)
    if waiting and waiting != form_qa.key(row["company"]):
        c.execute("INSERT OR IGNORE INTO question_waiter(qkey,company) VALUES(?,?)", (row["qkey"], waiting))


def waiters(c) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for row in c.execute("SELECT qkey,company FROM question_waiter ORDER BY company"):
        out.setdefault(row["qkey"], []).append(row["company"])
    return out


def release_waiting(qid: int = 0, qkey: str = "") -> int:
    """The owner answered: end the holds of every other employer whose job waited for the same question."""
    import form_qa
    import selected_apply
    with form_qa._db() as c:
        row = c.execute("SELECT qkey,answer FROM form_qa WHERE id=? OR qkey=?", (qid, qkey)).fetchone()
        if not row or not row["answer"]:
            return 0
        companies = [r[0] for r in c.execute("SELECT company FROM question_waiter WHERE qkey=?", (row["qkey"],))]
        c.execute("DELETE FROM question_waiter WHERE qkey=?", (row["qkey"],))
    return sum(selected_apply.release_qa_holds(company=name, scope=name) for name in companies)


def release_answered(question: str, company: str = "", location: str = "", url: str = "") -> None:
    """release_waiting for an answer that was just saved with form_qa.remember. Never fails: the answer is saved, and
    the holds end by themselves in the next run."""
    import form_qa
    from screening_answers import skill_question
    try:
        skill = skill_question(question)
        key = (form_qa._storage_key(f"Skill experience years: {skill}")[0] if skill else
               form_qa.stored_key(question, form_qa.canonical_company(company, url), location, url))
        release_waiting(qkey=key)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("Could not release the jobs that waited for an answer")


def just_answered(question: str, options: list, company: str, location: str) -> bool:
    """Answered while this job was giving up on it. The job is reopened by requeue_answered_jobs, not asked again."""
    import form_qa
    since = (datetime.fromisoformat(core.now_iso()) - timedelta(seconds=JUST_ANSWERED_SEC)).isoformat(timespec="seconds")
    new = Question(question, company, location)
    for row in form_qa._saved_rows():
        if str(row["answered_at"] or "") < since:
            continue
        if row["context"] or str(row["answer"]).startswith("[") or _written(
                row["answer"], row["question"], row["company"] or "", question, company, options) is None:
            continue
        # A location scope is only known from the stored key, so those rows never count here.
        if "@" not in (row["scope"] or "") and compare(new, Question(row["question"], row["company"] or "", "", row["answer"])) == SAME:
            return not rejected(question, row["question"], company)
    return False


def link_answered(question: str, options: list | None = None, company: str = "", location: str = "", *, kind: str = "text",
                  group: str = "", multi: bool = False) -> bool:
    """A saved answer to certainly the same question (other spelling or language) becomes this wording's answer without
    asking. -> True when a new link was stored, so the form's own rules can look again. Never on a mere likeness, never
    when employers were given different answers."""
    import form_qa
    if kind == "file" or group or multi or not norm(question) or not form_qa.is_semantic_eligible(question) or form_qa.place(question)[1]:
        return False
    try:
        # Translated even when nothing is saved yet: the answer to this question must be found from other languages later.
        read(question, company, allow_model=True)
        rows = [r for r in form_qa._saved_rows() if not r["context"] and "@" not in (r["scope"] or "")
                and not str(r["answer"]).startswith("[") and not _DATE_RX.search(str(r["answer"])) and norm(r["question"]) != norm(question)]
        if not rows:
            return False
        _translate_saved(rows)
        new = Question(question, company, location)
        same = [r for r in rows if compare(new, Question(r["question"], r["company"] or "", "", r["answer"])) == SAME
                and not rejected(question, r["question"], company)]
        if not same or any(not _same_text(r["answer"], same[0]["answer"]) for r in same) or _written(
                same[0]["answer"], same[0]["question"], same[0]["company"] or "", question, company, options) is None:
            return False
        with form_qa._db() as c:
            if not c.in_transaction:
                c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM question_alias WHERE alias=? AND verdict=? AND scope IN ('',?)",
                         (norm(question), SAME, form_qa.key(company))).fetchone():
                return False
            linked = _set_alias(c, question, company, same[0], SAME, "match")
            # This wording may already wait in the list from an earlier job: it is answered there as well.
            settled = _settle_twins(c, same[0]["qkey"], same[0]["answer"]) if linked else []
        form_qa._follow_copies(settled)
        return linked
    except Exception:  # noqa: BLE001 - optional: the owner is asked instead
        logging.getLogger(__name__).warning("Could not link a form question to a saved answer")
        return False


# ---------------------------------------------------------------- "You answered ... Use it here?"
_DATE_RX = re.compile(r"\b\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\b|\b20\d\d\b")


def suggest(question: str, options: list | None = None, company: str = "", location: str = "", *, kind: str = "text",
            group: str = "", multi: bool = False) -> dict | None:
    """A saved answer the owner probably wants here: {"question", "answer", "qkey", "asked"}, else None.

    Never for a yes/no question (answering it takes the same one tap), a checkbox, or anything sensitive; never from
    another employer unless both questions are about the candidate alone."""
    import form_qa
    from career_apply_decide import explicit_bool
    options = [str(o) for o in options or []]
    if kind in ("checkbox", "file") or group or multi or not norm(question) or form_qa.place(question)[1] or (options and _yes_no(options)):
        return None
    try:
        rows = [r for r in form_qa._saved_rows() if not r["context"] and "@" not in (r["scope"] or "")
                and not str(r["answer"]).startswith("[") and explicit_bool(r["answer"]) is None
                and (not _DATE_RX.search(str(r["answer"])) or _named(r["question"]) == "grad_year") and len(str(r["question"])) < 295]
        if not rows or not form_qa.is_semantic_eligible(question):
            return None  # nothing to offer; a question that is sensitive as written is not even translated for this
        reading = read(question, company, allow_model=True)
        if not _comparable(question, reading) or form_qa.skill_question(question) or any(
                form_qa._POLAR_RX.match(form_qa._plain_question(t)) for t in (question, reading.english)):
            return None
        _translate_saved(rows)
        named = bool(_named(reading.english))
        new = Question(question, company, location)
        verdicts = [compare(new, Question(r["question"], r["company"] or "", "", r["answer"])) for r in rows]
        # The form's own rules already used, or refused, a dedicated question that is certainly the same.
        for wanted in (LIKELY,) if named else (SAME, LIKELY):
            for row, verdict in zip(rows, verdicts):  # newest answer first
                if verdict != wanted or rejected(question, row["question"], company):
                    continue
                shown = _written(row["answer"], row["question"], row["company"] or "", question, company, options)
                if shown:
                    return {"question": str(row["question"]), "answer": shown, "qkey": row["qkey"], "asked": str(question)[:300]}
    except Exception:  # noqa: BLE001 - a suggestion is optional; the question is asked without it
        logging.getLogger(__name__).warning("Could not look for a similar answered question")
    return None


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def prompt(asked: str, suggestion: dict, options: list | None = None) -> str:
    """The question with the saved answer. With choices of its own the owner taps one of them instead of Yes."""
    text = (f'{_short(asked, 130)} — You answered "{_short(suggestion["answer"], 70)}" for '
            f'"{_short(suggestion["question"].strip(" *:"), 60)}".')
    return text if options else text + " Use it here?"


def reply_to(c, suggestion: dict, question: str, company: str, reply: str, options: list | None = None,
             copy_qkey: str = "") -> tuple[str, str]:
    """Record what the owner said to a suggestion. -> ("answer", text) or ("refused", ""). Caller holds the transaction.

    Yes (or tapping the same choice) stores the alias and gives the saved question's current answer; No, or another
    answer, is remembered as "not the same question"."""
    from career_apply_decide import explicit_bool
    reply = str(reply or "").strip()
    row = c.execute("SELECT * FROM form_qa WHERE qkey=? AND answer IS NOT NULL AND answer<>''", (suggestion.get("qkey") or "",)).fetchone()
    current = _written(row["answer"], row["question"], row["company"] or "", question, company, options) if row else None
    said = None if options else explicit_bool(reply)
    agreed = said is True or _same_text(reply, current)
    if agreed and _same_text(current, suggestion.get("answer")):
        _set_alias(c, question, company, row, SAME, "owner", copy_qkey)
        return "answer", current
    if row and not agreed:
        _set_alias(c, question, company, row, DIFFERENT, "owner", copy_qkey)
    # The saved answer changed or was deleted after it was shown: a bare yes confirms nothing any more.
    return ("refused", "") if said is not None else ("answer", reply)


def for_display(rows: list) -> list:
    """Pending questions with their confirmation, as older app versions can show it: text, and Yes / No choices."""
    import form_qa
    for row in rows:
        suggestion = row.get("suggestion")
        if not suggestion or str(row.get("answer") or "").strip():
            row.pop("suggestion", None)
            continue
        options = row.get("options") or []
        with form_qa._db() as c:
            saved = c.execute("SELECT answer,question,company FROM form_qa WHERE qkey=?", (suggestion.get("qkey") or "",)).fetchone()
        shown = _written(saved["answer"], saved["question"], saved["company"] or "",
                         row.get("original_question") or row.get("question") or "", row.get("company") or "", options) if saved else None
        if not _same_text(shown, suggestion.get("answer")):
            row.pop("suggestion", None)
            continue
        row.setdefault("original_question", row.get("question") or "")
        row["question"] = (f'{row.get("question") or ""}\nYou answered "{_short(shown, 200)}" for '
                           f'"{_short(suggestion["question"].strip(" *:"), 120)}".' + ("" if options else " Use it here?"))
        if not options:
            row["options"] = ["Yes", "No"]
    return rows


# ---------------------------------------------------------------- the live prompt
def _changes() -> tuple:
    import form_qa
    with form_qa._db() as c:
        return tuple(c.execute("SELECT COUNT(*),MAX(answered_at),TOTAL(LENGTH(answer)) FROM form_qa WHERE answer<>''").fetchone()) + tuple(
            c.execute("SELECT COUNT(*),MAX(id) FROM question_alias").fetchone())


def watcher(resolved, link=None):
    """covered(force=False) -> bool for attention: does a saved answer fill this field now? `resolved` (the form's own
    rules) runs only when saved answers changed since the last look, so a waiting job can check every poll. link():
    link_answered for this field, tried when the rules alone do not recognise the new answer."""
    seen: list = [None]

    def covered(force: bool = False) -> bool:
        now = _changes()
        if not force and now == seen[0]:
            return False
        seen[0] = now
        return bool(resolved() or (link and link() and resolved()))
    return covered


def ask(ask_user, shown: str, options: list, *, meta: dict, job: dict, resolved=None, label: str = "",
        kind: str = "text", group: str = ""):
    """Ask through ask_user once. -> the reply, None, or attention.RELEASED when a saved answer already fills the field.

    meta: the attention.question_meta arguments. resolved(): True when the form can be filled from saved answers now."""
    return ask_many(ask_user, [{"shown": shown, "options": options, "meta": meta, "resolved": resolved, "label": label,
                                "kind": kind, "group": group}], job=job)[0]


def ask_many(ask_user, questions: list[dict], *, job: dict, on_reply=None) -> list:
    """Every open question of one form, asked together when the channel can (ask_user.many), else one after another.
    questions: the arguments of ask(). on_reply(index, result) is called as soon as a result is known, before the next
    question is shown. -> one result per question, as ask() gives it."""
    import attention
    tell = on_reply or (lambda i, raw: None)
    prepared = [_prepare(job=job, **q) for q in questions]
    out = [p if p is attention.RELEASED else None for p in prepared]
    open_ = [i for i, p in enumerate(prepared) if p is not attention.RELEASED]
    for i, p in enumerate(prepared):
        if p is attention.RELEASED:
            tell(i, p)
    many = getattr(ask_user, "many", None)
    together = bool(callable(many) and len(open_) > 1)

    def put(items):  # items: (index, shown, options, meta)
        if together and len(items) > 1:
            return many([{"shown": shown, "options": options, "meta": meta} for _, shown, options, meta in items])
        raws = []
        for _, shown, options, meta in items:
            with attention.question_meta(**meta):
                raws.append(ask_user(shown, options))
        return raws

    if not together:  # one after another: an answer to the first may already settle the next one
        for i in open_:
            p = prepared[i]
            if len(open_) > 1 and p["covered"] and attention._is_covered(p["covered"], True):
                out[i] = attention.RELEASED
                tell(i, out[i])
                continue
            raw = put([(i, p["first"], p["first_options"], p["first_meta"])])[0]
            out[i], again = _received(p, raw, job)
            if again:
                out[i] = put([(i, p["shown"], p["options"], p["meta"])])[0]
            tell(i, out[i])
        return out
    # The same question in two wordings on one page: only the first is shown, its answer fills the other.
    twins: dict[int, int] = {}
    for n, i in enumerate(open_):
        first = next((j for j in open_[:n] if j not in twins and _one_question(prepared[j], prepared[i], job)), None)
        if first is not None:
            twins[i] = first
    open_ = [i for i in open_ if i not in twins]
    raws = put([(i, prepared[i]["first"], prepared[i]["first_options"], prepared[i]["first_meta"]) for i in open_])
    refused = []
    for i, raw in zip(open_, raws):
        out[i], again = _received(prepared[i], raw, job)
        if again:
            refused.append(i)
        else:
            tell(i, out[i])
    if refused:
        for i, raw in zip(refused, put([(i, prepared[i]["shown"], prepared[i]["options"], prepared[i]["meta"]) for i in refused])):
            out[i] = raw
            tell(i, raw)
    for i, first in twins.items():
        p = prepared[i]
        if p["covered"] and attention._is_covered(p["covered"], True):
            out[i] = attention.RELEASED
        elif str(out[first] or "").strip():  # answered, but this field cannot take that answer
            out[i], again = _received(p, put([(i, p["first"], p["first_options"], p["first_meta"])])[0], job)
            if again:
                out[i] = put([(i, p["shown"], p["options"], p["meta"])])[0]
        tell(i, out[i])
    return out


def _one_question(a: dict, b: dict, job: dict) -> bool:
    if any(p["meta"].get("group") or p["meta"].get("multi") for p in (a, b)) or not _same_choices(a["own"], b["own"]):
        return False
    here = {"company": a["company"], "location": job.get("location") or ""}
    return compare(Question(b["label"], **here), Question(a["label"], **here)) == SAME


def _received(p: dict, raw, job: dict) -> tuple:
    """-> (result, ask the question itself now). A refused suggestion is not an answer yet."""
    import attention
    import form_qa
    if not p["hint"] or raw is attention.RELEASED or not str(raw or "").strip():
        return raw, False
    prepare(p["label"], p["company"])
    with form_qa._db() as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        said, reply = reply_to(c, p["hint"], p["label"], p["company"], str(raw), p["own"],
                               form_qa._storage_key(p["label"], p["company"], job.get("location", ""))[0])
    return (reply, False) if said == "answer" else (None, True)


def _prepare(*, shown: str, options: list, meta: dict, job: dict, resolved=None, label: str = "", kind: str = "text", group: str = ""):
    """What is shown for one question (a saved answer to confirm comes first), or RELEASED when it is settled already."""
    import attention
    import form_qa
    label = label or meta.get("key") or shown
    company = form_qa.canonical_company(job.get("company", ""), job.get("url", ""))
    where = {"company": job.get("company", ""), "location": job.get("location", ""), "url": job.get("url", "")}
    own = [] if kind == "checkbox" else list(options or [])
    choices = list(meta.get("choices") or [])

    def link():
        return link_answered(label, own, company, job.get("location", ""), kind=kind, group=group, multi=bool(meta.get("multi")))
    covered = watcher(resolved, link) if resolved else None
    if resolved and link() and resolved():
        return attention.RELEASED
    extra = {"covered": covered, "group": group, "where": where}
    hint = suggest(label, own, company, job.get("location", ""), kind=kind, group=group, multi=bool(meta.get("multi")))
    plain = {**meta, **extra}
    first = {**plain, "choices": choices or ["Yes", "No"], "suggest": hint} if hint else plain
    return {"shown": shown, "options": options, "meta": plain, "first": prompt(shown, hint, own) if hint else shown,
            "first_options": (own or ["Yes", "No"]) if hint else options, "first_meta": first, "covered": covered,
            "hint": hint, "label": label, "company": company, "own": own}


def claimed(question: str, job: dict) -> None:
    """This job is the one that asks for the skill in `question`."""
    import form_qa
    with form_qa._db() as c:
        c.execute("DELETE FROM question_claim WHERE at<?", (time.time() - 86400,))
        c.execute("INSERT OR REPLACE INTO question_claim(qkey,url,at) VALUES(?,?,?)",
                  (form_qa._storage_key(question)[0], str(job.get("url") or ""), time.time()))


def being_asked(question: str, job: dict) -> bool:
    """Another job is asking for this skill at this moment: wait for that answer instead of giving up."""
    import attention
    import form_qa
    qkey = form_qa._storage_key(question)[0]
    with form_qa._db() as c:
        row = c.execute("SELECT k.url,k.at FROM question_claim k JOIN form_qa q ON q.qkey=k.qkey WHERE k.qkey=? "
                        "AND (q.answer IS NULL OR q.answer='')", (qkey,)).fetchone()
    return bool(row and row["url"] != str(job.get("url") or "") and time.time() - row["at"] < attention.QUESTION_QUEUE_SEC)


def asked_unanswered(key: str, where: dict, minutes: float = REPEAT_MINUTES, since: float | None = None) -> bool:
    """Another job showed this same question a moment ago and the owner did not answer: it is in the pending list, so
    showing it again only nags. The same posting may always ask again (the owner tapped Retry)."""
    import attention
    import form_qa
    if not str(key or "").strip() or minutes <= 0:
        return False
    now = time.time()
    mine = Question(key, where.get("company") or "", where.get("location") or "")
    with attention._db() as c:
        rows = c.execute("SELECT * FROM attention WHERE kind='question' AND qkey<>'' AND qtype<>'captcha' AND url<>? AND created>=? "
                         "AND COALESCE(late_answered,0)=0 AND (status='skipped' OR status='expired') ORDER BY id DESC LIMIT 60",
                         (str(where.get("url") or "")[:500], now - minutes * 60)).fetchall()
    for r in rows:
        if r["status"] == "expired" and _shown_seconds(r, now) < MIN_SHOWN_SEC:
            continue
        company = attention.row_company(r)
        if compare(mine, Question(r["qkey"], company, r["location"] or "")) != SAME:
            continue
        with form_qa._db() as c:
            stored = form_qa._storage_key(r["qkey"], company, r["location"] or "")[0]
            row = c.execute("SELECT answer FROM form_qa WHERE qkey=?", (stored,)).fetchone()
        if not (row and row["answer"]):  # answered later, but not in a form this field takes: then it must be asked
            return True
    return False


def _shown_seconds(row, now: float) -> float:
    end = min(now, float(row["expires"] or now))
    try:
        end = min(end, datetime.fromisoformat(row["resolved_at"]).timestamp())
    except (TypeError, ValueError):
        pass
    return end - float(row["created"] or 0)
