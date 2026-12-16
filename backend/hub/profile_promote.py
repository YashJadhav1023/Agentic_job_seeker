"""Promote only unambiguous, explicitly supplied screening facts."""
from __future__ import annotations

from copy import deepcopy
import os
import re
import tempfile
from threading import RLock

import core
import screening_answers
from career_apply_decide import _authorization_countries, _AUTH_COUNTRY_RX, explicit_bool, fold


_LOCK = RLock()
_LANGUAGES = (
    "English", "Japanese", "French", "German", "Spanish", "Hindi", "Marathi", "Gujarati",
    "Tamil", "Telugu", "Kannada", "Malayalam", "Bengali", "Punjabi", "Urdu", "Arabic",
    "Chinese", "Mandarin", "Cantonese", "Korean", "Portuguese", "Italian", "Russian",
    "Dutch", "Swedish", "Norwegian", "Danish", "Finnish", "Polish", "Turkish", "Thai",
    "Vietnamese", "Indonesian", "Malay", "Tagalog", "Filipino", "Greek", "Hebrew",
    "Persian", "Ukrainian", "Romanian", "Czech", "Hungarian", "Swahili",
)
_LANGUAGE_RX = re.compile(r"\b(?:" + "|".join(_LANGUAGES) + r")\b", re.I)
_LEVELS = {level.casefold(): level for level in
           ("None", "Beginner", "Basic", "Elementary", "Intermediate", "Advanced", "Fluent",
            "Native", "Professional", "Conversational", "Business", "Bilingual")}


def language_names(question: str) -> set[str]:
    return {m.group().casefold() for m in _LANGUAGE_RX.finditer(str(question or ""))}


def _parse_work_auth(question: str, answer: str) -> tuple[str, str] | None:
    yes = explicit_bool(answer)
    countries = _authorization_countries(question)
    # Do not turn a conditional, negative or multi-country question into a general legal fact.
    match = re.fullmatch(r"(?:are you |do you have (?:the )?)?(?:(?:legally|currently) )?"
                         r"(?:authori[sz]ed|eligible|permitted|allowed|right) to work in (?:the )?(.+)", fold(question))
    if yes is None or len(countries) != 1 or not match:
        return None
    if not (_AUTH_COUNTRY_RX.fullmatch(match[1]) or match[1] in {"us", "u s", "u s a"}):
        return None
    return next(iter(countries)).title(), "Yes" if yes else "No"


def language_name(question: str) -> str | None:
    q = fold(question)
    names = language_names(q)
    if len(names) != 1:
        return None
    name = next(iter(names))
    lang = re.escape(name)
    if not re.fullmatch(rf"(?:what is )?(?:your )?(?:{lang} (?:language )?(?:proficiency(?: level)?|fluency|skills?(?: level)?|level)|"
                        rf"(?:language (?:skills?|proficiency|level)|(?:proficiency|fluency|skill level) (?:in|of)) {lang})", q):
        return None
    return name


def _parse_language_level(question: str, answer: str) -> str | None:
    name = language_name(question)
    if name is None:
        return None
    level = _LEVELS.get(fold(answer))
    if name == "japanese" and fold(answer) == "n2":
        level = "Fluent"
    return f"{name.title()} ({level})" if level else None


def _parse_notice_days(question: str, answer: str) -> int | None:
    if not re.fullmatch(r"(?:(?:what is |please enter |please provide )?(?:your |current )?)?"
                        r"notice period(?: (?:in )?days?)?", fold(question)):
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:days?)?", str(answer).strip(), re.I)
    days = screening_answers.number(match[1], 180) if match else None
    return int(days) if days is not None and days.is_integer() else None


def _parse_relocate(question: str, answer: str) -> bool | None:
    # A refusal to move to a particular city is not a general refusal to relocate.
    if re.fullmatch(r"(?:(?:are you |would you be )?(?:willing|open|ready) to|can you|would you) relocate"
                    r"|willingness to relocate", fold(question)):
        return explicit_bool(answer)
    return None


def _parse_skill_years(question: str, answer: str) -> tuple[str, float] | None:
    skill = screening_answers.skill_question(question)
    years = screening_answers.number(answer, 50)
    return (skill, years) if skill and years is not None else None


def _section(profile: dict, name: str) -> dict:
    if profile.get(name) is None:
        profile[name] = {}
    section = profile[name]
    if not isinstance(section, dict):
        raise ValueError("profile section must be an object")
    return section


def promote_to_profile(question: str, answer: str, profile: dict | None = None) -> dict | None:
    """Validate a copied profile before writing; leave unclear answers solely in form_qa."""
    auth = _parse_work_auth(question, answer)
    language = _parse_language_level(question, answer)
    notice = _parse_notice_days(question, answer)
    relocate = _parse_relocate(question, answer)
    skill = _parse_skill_years(question, answer)
    if all(value is None for value in (auth, language, notice, relocate, skill)):
        return None

    with _LOCK:
        path = _owner_profile_path()
        if path is None:
            return None
        with core.profile_lock(path):
            try:
                source = _read_profile(path) if profile is None else profile
            except (OSError, ValueError):
                return None
            if not isinstance(source, dict):
                return None
            p = deepcopy(source)
            try:
                applicant = _section(p, "applicant")
                compensation = _section(p, "compensation")
                screening = _section(p, "screening")
                if auth:
                    country, value = auth
                    old = applicant.get("work_authorization")
                    # Legacy prose/booleans may contain rights not represented by this one answer.
                    if old not in (None, "") and not isinstance(old, dict):
                        return None
                    auth_map = dict(old or {})
                    for name in list(auth_map):
                        if _authorization_countries(name, profile=True) == {country.casefold()}:
                            del auth_map[name]
                    auth_map[country] = value
                    applicant["work_authorization"] = auth_map
                    changes = {"applicant.work_authorization": auth_map}
                elif language:
                    old = screening.get("languages")
                    if old is not None and not isinstance(old, list):
                        return None
                    languages = list(old or [])
                    name = language.split(" (", 1)[0].casefold()
                    for i, entry in enumerate(languages):
                        if re.split(r"\s*(?:[-:–]|\()\s*", str(entry), maxsplit=1)[0].casefold() == name:
                            languages[i] = language
                            break
                    else:
                        languages.append(language)
                    screening["languages"] = languages
                    changes = {"screening.languages": languages}
                elif notice is not None:
                    compensation["notice_period_days"] = screening["notice_period_days"] = notice
                    changes = {"compensation.notice_period_days": notice, "screening.notice_period_days": notice}
                elif relocate is not None:
                    screening["willing_to_relocate"] = relocate
                    changes = {"screening.willing_to_relocate": relocate}
                    if "willing_to_relocate" in applicant:
                        applicant["willing_to_relocate"] = relocate
                        changes["applicant.willing_to_relocate"] = relocate
                else:
                    name, years = skill
                    skills = _section(screening, "skill_years")
                    for key in list(skills):
                        if screening_answers.skill_key(key) == name:
                            del skills[key]
                    skills[name] = years
                    changes = {"screening.skill_years": dict(skills)}
                if screening_answers.validate(p):
                    return None
            except (ValueError, TypeError):
                return None
            if p != source:
                _write_profile(path, p)
            return changes


def _owner_profile_path():
    """The owner's own profile file, or None. Promotion never creates a profile from the template."""
    path = core.PROFILE_PATH
    if path.name == "profile.example.yaml" or not path.is_file():
        return None
    return path


def _read_profile(path) -> dict:
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _write_profile(path, profile: dict) -> None:
    """Atomic write back to the same file; core.PROFILE_PATH is left as it is."""
    import yaml
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix=path.name + ".", suffix=".tmp", dir=path.parent, delete=False
        ) as out:
            tmp_path = out.name
            out.write(yaml.safe_dump(profile, sort_keys=False, allow_unicode=True))
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
