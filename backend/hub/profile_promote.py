"""Promote only unambiguous, explicitly supplied screening facts."""
from __future__ import annotations

from copy import deepcopy
import os
import re
import tempfile
from threading import RLock
import uuid

import core
import screening_answers
from career_apply_decide import _authorization_countries, _AUTH_COUNTRY_RX, explicit_bool, fold


_LOCK = RLock()
_KV_PREFIX = "profile_promotion:"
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


def _question_key(question: str) -> str:
    import form_qa
    return form_qa.answer_key(question)


def _kv_delete(key: str) -> None:
    with core.db() as c:
        c.execute("DELETE FROM kv WHERE key=?", (key,))


def _values_equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a is b
    return a == b


def _language_entry_name(entry) -> str:
    return re.split(r"\s*(?:[-:–]|\()\s*", str(entry), maxsplit=1)[0].casefold()


def _read_layers(kv_key: str) -> list[dict]:
    raw = core.kv_get(kv_key)
    if isinstance(raw, dict):
        return [dict(raw)]
    if isinstance(raw, list):
        return [dict(layer) for layer in raw if isinstance(layer, dict)]
    return []


def _write_layers(kv_key: str, layers: list[dict]) -> None:
    if layers:
        core.kv_set(kv_key, layers)
    else:
        _kv_delete(kv_key)


def _owns(layer: dict, keys: tuple[str, ...]) -> bool:
    # keys = (scoped stored key, unscoped key); layers saved before scoping carry only the unscoped key.
    return layer.get("qkey") in keys


def _buried_index(layers: list[dict], keys: tuple[str, ...]) -> int | None:
    for i in range(len(layers) - 1):
        if _owns(layers[i], keys):
            return i
    return None


def _is_buried(field_path: str, keys: tuple[str, ...]) -> bool:
    return _buried_index(_read_layers(_KV_PREFIX + field_path), keys) is not None


def _is_chained(above: dict, below: dict) -> bool:
    """True when the layer above took its previous value from the layer below, by the link stored at creation."""
    if "after" in above:
        return above["after"] is not None and above["after"] == below.get("id")
    # shortcut: layers saved before links existed have only their values to go on; new layers always carry "after".
    return (not above.get("absent")
            and "prev_key" not in above
            and _values_equal(above.get("prev"), below.get("new")))


def _new_layer(rec: dict, below: dict | None) -> dict:
    layer = dict(rec, id=uuid.uuid4().hex)
    # Linked only when the replaced value was still the lower layer's own promoted value at this moment.
    layer["after"] = (below["id"] if below is not None and not rec["absent"] and "prev_key" not in rec
                      and _values_equal(rec["prev"], below.get("new")) else None)
    return layer


def _support(field_path: str, value, keys: tuple[str, ...], qkey: str) -> tuple[str, dict] | None:
    """A layer for another saved answer that confirms the value already promoted by a different answer."""
    layers = _read_layers(_KV_PREFIX + field_path)
    if layers and not _owns(layers[-1], keys) and _values_equal(layers[-1].get("new"), value):
        return field_path, {"absent": False, "prev": value, "new": value, "qkey": qkey}
    return None


def _record_promotions(records: list[tuple[str, dict]], keys: tuple[str, ...]) -> None:
    for field_path, rec in records:
        kv_key = _KV_PREFIX + field_path
        layers = _read_layers(kv_key)
        for layer in layers:
            layer.setdefault("id", uuid.uuid4().hex)
        # Keep the original pre-promotion value when the same question updates its own unedited top layer.
        if (not rec["absent"] and layers
                and _owns(layers[-1], keys)
                and _values_equal(rec["prev"], layers[-1].get("new"))):
            top = layers[-1]
            updated = dict(rec, absent=bool(top.get("absent")), prev=top.get("prev"), id=top["id"])
            if "prev_key" in top:
                updated["prev_key"] = top["prev_key"]
            else:
                updated.pop("prev_key", None)
            if "after" in top:
                updated["after"] = top["after"]
            layers[-1] = updated
        elif layers and _owns(layers[-1], keys):
            layers[-1] = _new_layer(rec, layers[-2] if len(layers) > 1 else None)
        else:
            layers.append(_new_layer(rec, layers[-1] if layers else None))
        _write_layers(kv_key, layers)


def _rebase_promotions(rebases: list[tuple[str, object]], keys: tuple[str, ...]) -> None:
    for field_path, new_value in rebases:
        kv_key = _KV_PREFIX + field_path
        layers = _read_layers(kv_key)
        idx = _buried_index(layers, keys)
        if idx is None:
            continue
        above = layers[idx + 1]
        chained = _is_chained(above, layers[idx])
        layers[idx]["new"] = new_value
        if chained:
            above["absent"] = False
            above["prev"] = new_value
            above.pop("prev_key", None)
        _write_layers(kv_key, layers)


def _revert_field(p: dict, field_path: str, rec: dict) -> tuple[str, object] | None:
    if field_path.startswith("applicant.work_authorization."):
        country = field_path.split(".", 2)[2]
        auth_map = (p.get("applicant") or {}).get("work_authorization")
        if isinstance(auth_map, dict) and country in auth_map and _values_equal(auth_map[country], rec.get("new")):
            if rec.get("absent"):
                del auth_map[country]
            else:
                prev_key = rec.get("prev_key")
                if prev_key and prev_key != country:
                    del auth_map[country]
                    auth_map[prev_key] = rec.get("prev")
                else:
                    auth_map[country] = rec.get("prev")
            return "applicant.work_authorization", auth_map
        return None
    if field_path.startswith("screening.languages."):
        languages = (p.get("screening") or {}).get("languages")
        if isinstance(languages, list) and rec.get("new") in languages:
            if rec.get("absent"):
                p["screening"]["languages"] = [e for e in languages if e != rec.get("new")]
            else:
                idx = languages.index(rec.get("new"))
                languages[idx] = rec.get("prev")
            return "screening.languages", p["screening"]["languages"]
        return None
    if field_path.startswith("screening.skill_years."):
        skill_name = field_path.split(".", 2)[2]
        skills = (p.get("screening") or {}).get("skill_years")
        if isinstance(skills, dict) and skill_name in skills and _values_equal(skills[skill_name], rec.get("new")):
            if rec.get("absent"):
                del skills[skill_name]
            else:
                prev_key = rec.get("prev_key")
                if prev_key and prev_key != skill_name:
                    del skills[skill_name]
                    skills[prev_key] = rec.get("prev")
                else:
                    skills[skill_name] = rec.get("prev")
            return "screening.skill_years", dict(skills)
        return None
    sec_name, key_name = field_path.split(".", 1)
    sec = p.get(sec_name)
    if isinstance(sec, dict) and key_name in sec and _values_equal(sec[key_name], rec.get("new")):
        if rec.get("absent"):
            del sec[key_name]
            return field_path, None
        sec[key_name] = rec.get("prev")
        return field_path, rec.get("prev")
    return None


def _demote_candidates(question: str, answer: str) -> list[str]:
    auth = _parse_work_auth(question, answer)
    language = _parse_language_level(question, answer)
    notice = _parse_notice_days(question, answer)
    relocate = _parse_relocate(question, answer)
    skill = _parse_skill_years(question, answer)
    if auth:
        return [f"applicant.work_authorization.{auth[0]}"]
    if language:
        return [f"screening.languages.{_language_entry_name(language)}"]
    if notice is not None:
        return ["compensation.notice_period_days", "screening.notice_period_days"]
    if relocate is not None:
        return ["screening.willing_to_relocate", "applicant.willing_to_relocate"]
    if skill:
        return [f"screening.skill_years.{skill[0]}"]
    return []


def promote_to_profile(question: str, answer: str, profile: dict | None = None,
                       qkey: str | None = None) -> dict | None:
    """Validate a copied profile before writing; leave unclear answers solely in form_qa.
    qkey is the saved answer's stored key (employer scope included); it defaults to the unscoped question key."""
    auth = _parse_work_auth(question, answer)
    language = _parse_language_level(question, answer)
    notice = _parse_notice_days(question, answer)
    relocate = _parse_relocate(question, answer)
    skill = _parse_skill_years(question, answer)
    if all(value is None for value in (auth, language, notice, relocate, skill)):
        return None
    legacy = _question_key(question)
    qkey = qkey or legacy
    keys = (qkey, legacy)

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
            records: list[tuple[str, dict]] = []
            rebases: list[tuple[str, object]] = []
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
                    old_map = dict(old or {})
                    fp = f"applicant.work_authorization.{country}"
                    if _is_buried(fp, keys):
                        changes = {"applicant.work_authorization": old_map}
                        rebases.append((fp, value))
                    else:
                        auth_map = dict(old_map)
                        removed_keys = []
                        for name in list(auth_map):
                            if _authorization_countries(name, profile=True) == {country.casefold()}:
                                removed_keys.append(name)
                                del auth_map[name]
                        auth_map[country] = value
                        applicant["work_authorization"] = auth_map
                        changes = {"applicant.work_authorization": auth_map}
                        if auth_map != old_map:
                            if country in old_map:
                                records.append((fp, {"absent": False, "prev": old_map[country], "new": value, "qkey": qkey}))
                            elif removed_keys:
                                records.append((fp, {"absent": False, "prev": old_map[removed_keys[0]],
                                                     "prev_key": removed_keys[0], "new": value, "qkey": qkey}))
                            else:
                                records.append((fp, {"absent": True, "prev": None, "new": value, "qkey": qkey}))
                        elif support := _support(fp, value, keys, qkey):
                            records.append(support)
                elif language:
                    old = screening.get("languages")
                    if old is not None and not isinstance(old, list):
                        return None
                    languages = list(old or [])
                    name = _language_entry_name(language)
                    fp = f"screening.languages.{name}"
                    if _is_buried(fp, keys):
                        changes = {"screening.languages": languages}
                        rebases.append((fp, language))
                    else:
                        old_entry = None
                        for i, entry in enumerate(languages):
                            if _language_entry_name(entry) == name:
                                old_entry = entry
                                languages[i] = language
                                break
                        else:
                            languages.append(language)
                        screening["languages"] = languages
                        changes = {"screening.languages": languages}
                        if old_entry is None:
                            records.append((fp, {"absent": True, "prev": None, "new": language, "qkey": qkey}))
                        elif old_entry != language:
                            records.append((fp, {"absent": False, "prev": old_entry, "new": language, "qkey": qkey}))
                        elif support := _support(fp, language, keys, qkey):
                            records.append(support)
                elif notice is not None:
                    old_comp = source.get("compensation") if isinstance(source.get("compensation"), dict) else {}
                    old_scr = source.get("screening") if isinstance(source.get("screening"), dict) else {}
                    changes = {}
                    for sec_name, sec, old_sec in (("compensation", compensation, old_comp),
                                                   ("screening", screening, old_scr)):
                        fp = f"{sec_name}.notice_period_days"
                        if _is_buried(fp, keys):
                            changes[fp] = old_sec.get("notice_period_days")
                            rebases.append((fp, notice))
                        else:
                            sec["notice_period_days"] = notice
                            changes[fp] = notice
                            if "notice_period_days" not in old_sec:
                                records.append((fp, {"absent": True, "prev": None, "new": notice, "qkey": qkey}))
                            elif not _values_equal(old_sec["notice_period_days"], notice):
                                records.append((fp, {"absent": False, "prev": old_sec["notice_period_days"],
                                                     "new": notice, "qkey": qkey}))
                            elif support := _support(fp, notice, keys, qkey):
                                records.append(support)
                elif relocate is not None:
                    old_scr = source.get("screening") if isinstance(source.get("screening"), dict) else {}
                    old_app = source.get("applicant") if isinstance(source.get("applicant"), dict) else {}
                    changes = {}
                    if _is_buried("screening.willing_to_relocate", keys):
                        changes["screening.willing_to_relocate"] = old_scr.get("willing_to_relocate")
                        rebases.append(("screening.willing_to_relocate", relocate))
                    else:
                        screening["willing_to_relocate"] = relocate
                        changes["screening.willing_to_relocate"] = relocate
                        if "willing_to_relocate" not in old_scr:
                            records.append(("screening.willing_to_relocate",
                                            {"absent": True, "prev": None, "new": relocate, "qkey": qkey}))
                        elif not _values_equal(old_scr["willing_to_relocate"], relocate):
                            records.append(("screening.willing_to_relocate",
                                            {"absent": False, "prev": old_scr["willing_to_relocate"],
                                             "new": relocate, "qkey": qkey}))
                        elif support := _support("screening.willing_to_relocate", relocate, keys, qkey):
                            records.append(support)
                    if "willing_to_relocate" in applicant:
                        if _is_buried("applicant.willing_to_relocate", keys):
                            changes["applicant.willing_to_relocate"] = old_app.get("willing_to_relocate")
                            rebases.append(("applicant.willing_to_relocate", relocate))
                        else:
                            applicant["willing_to_relocate"] = relocate
                            changes["applicant.willing_to_relocate"] = relocate
                            if not _values_equal(old_app.get("willing_to_relocate"), relocate):
                                records.append(("applicant.willing_to_relocate",
                                                {"absent": False, "prev": old_app.get("willing_to_relocate"),
                                                 "new": relocate, "qkey": qkey}))
                            elif support := _support("applicant.willing_to_relocate", relocate, keys, qkey):
                                records.append(support)
                else:
                    name, years = skill
                    skills = _section(screening, "skill_years")
                    old_skills = dict(skills)
                    fp = f"screening.skill_years.{name}"
                    if _is_buried(fp, keys):
                        changes = {"screening.skill_years": old_skills}
                        rebases.append((fp, years))
                    else:
                        removed_keys = []
                        for key in list(skills):
                            if screening_answers.skill_key(key) == name:
                                removed_keys.append(key)
                                del skills[key]
                        skills[name] = years
                        changes = {"screening.skill_years": dict(skills)}
                        if name in old_skills and removed_keys == [name]:
                            if not _values_equal(old_skills[name], years):
                                records.append((fp, {"absent": False, "prev": old_skills[name], "new": years, "qkey": qkey}))
                            elif support := _support(fp, years, keys, qkey):
                                records.append(support)
                        elif removed_keys:
                            records.append((fp, {"absent": False, "prev": old_skills[removed_keys[0]],
                                                 "prev_key": removed_keys[0], "new": years, "qkey": qkey}))
                        else:
                            records.append((fp, {"absent": True, "prev": None, "new": years, "qkey": qkey}))
                if screening_answers.validate(p):
                    return None
            except (ValueError, TypeError):
                return None
            if p != source:
                _write_profile(path, p)
            if records:  # a supporting answer is recorded even when the file content stays the same
                _record_promotions(records, keys)
            if rebases:
                _rebase_promotions(rebases, keys)
            return changes


def demote(question: str, answer: str, qkey: str | None = None) -> dict | None:
    """Undo a recorded promote_to_profile for this question key, only while the profile still holds
    the recorded new value. Owner-set values or values edited by hand since promotion are never touched."""
    candidates = _demote_candidates(question, answer)
    if not candidates:
        return None
    legacy = _question_key(question)
    keys = (qkey or legacy, legacy)

    with _LOCK:
        path = _owner_profile_path()
        if path is None:
            return None
        with core.profile_lock(path):
            top_matched: list[tuple[str, dict, list[dict]]] = []
            buried_updates: list[tuple[str, list[dict]]] = []
            for fp in candidates:
                layers = _read_layers(_KV_PREFIX + fp)
                idx = next((i for i in range(len(layers) - 1, -1, -1) if _owns(layers[i], keys)), None)
                if idx is None:
                    continue
                if idx == len(layers) - 1:
                    top_layer = layers.pop()
                    top_matched.append((fp, top_layer, layers))
                else:
                    removed = layers.pop(idx)
                    above = layers[idx]
                    if _is_chained(above, removed):
                        above["absent"] = bool(removed.get("absent"))
                        above["prev"] = removed.get("prev")
                        if "prev_key" in removed:
                            above["prev_key"] = removed["prev_key"]
                        else:
                            above.pop("prev_key", None)
                        if "after" in removed:  # the layer above now replaces what the removed one replaced
                            above["after"] = removed["after"]
                        else:
                            above.pop("after", None)
                    buried_updates.append((fp, layers))
            if not top_matched and not buried_updates:
                return None
            changes = {}
            if top_matched:
                try:
                    source = _read_profile(path)
                except (OSError, ValueError):
                    return None
                if not isinstance(source, dict):
                    return None
                p = deepcopy(source)
                for fp, rec, _ in top_matched:
                    reverted = _revert_field(p, fp, rec)
                    if reverted is not None:
                        changes[reverted[0]] = reverted[1]
                if changes and screening_answers.validate(p):
                    return None
                if changes:
                    _write_profile(path, p)
            for fp, _, layers in top_matched:
                _write_layers(_KV_PREFIX + fp, layers)
            for fp, layers in buried_updates:
                _write_layers(_KV_PREFIX + fp, layers)
            return changes or None


def _owner_profile_path():
    """The owner's own profile file, or None. Promotion never creates a profile from the template."""
    path = core.PROFILE_PATH
    if path.name == "profile.example.yaml" or not path.is_file():
        return None
    return path


def save_answer_rules(rules: dict[str, bool | None], *, only_missing: bool = False) -> dict[str, bool]:
    """Store how the owner wants to be answered in his profile (`answer_rules`); None takes a rule back, so he is asked again.
    only_missing keeps what he already decided. -> the rules now in force. The app can read and change the same section
    through GET and PATCH /api/v1/profile."""
    from master_profile_facts import answer_rule_names, answer_rules
    unknown = [name for name, value in rules.items() if name not in answer_rule_names() or value is not None and type(value) is not bool]
    if unknown:
        raise ValueError("not an answer rule with true, false or none: " + ", ".join(sorted(map(str, unknown))))
    path = _owner_profile_path()
    if path is None:
        raise FileNotFoundError("the owner has no profile yet")
    with _LOCK, core.profile_lock(path):
        profile = _read_profile(path)
        if not isinstance(profile, dict):
            raise ValueError("the profile must be an object")
        section, decided = _section(profile, "answer_rules"), answer_rules(profile)
        new = {name: value for name, value in rules.items() if not (only_missing and name in decided) and section.get(name, "") is not value}
        if new:
            section.update(new)
            _write_profile(path, profile)
        return answer_rules(profile)


def save_owner_decisions() -> dict[str, bool]:
    """Write the five decisions the owner of this installation gave: total years count as relevant
    in his own role, he relocates without paid costs, he needs a sponsor outside the countries he may work in, the next
    longer notice option is taken, and an older resume on an employer's site is replaced. Run once by hand on his server:
    no other code calls it, so nobody else ever gets these answers. A decision he changed since then is kept."""
    from question_meaning import ANSWER_RULES
    return save_answer_rules(dict.fromkeys((*ANSWER_RULES, "replace_old_resume"), True), only_missing=True)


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
