"""The facts forms ask for that a new user has not given yet, as short questions the app can show one by one.

questions() lists what neither the profile nor the Master Prompt says. preview() turns his answers into the changes of both and shows
them; nothing is stored. save() stores exactly what was shown: the review code of the preview has to come back with the same answers,
and an answer or a profile that changed in between is shown again first."""
from __future__ import annotations

import copy
import hashlib
import json
import re

import core
from master_profile_facts import STANDING, _CURRENCIES, _empty, _amount, answer_rules

MAX_SKILLS = 10
YES_NO = (("yes", "Yes"), ("no", "No"))
# (key in facts(), heading and label in the Master Prompt, place in the profile, type, question, more)
_ASKED = (
    ("name", "Identity and links", "Full name", "applicant.name", "text", "What is your full name?", {"required": True}),
    ("email", "Identity and links", "Email", "applicant.email", "email", "Which email address should employers use?", {"required": True}),
    ("phone", "Identity and links", "Phone", "applicant.phone", "phone", "What is your phone number, with the country code?", {"required": True}),
    ("city", "Identity and links", "Current city", "applicant.location.city", "text", "In which city do you live?", {"required": True}),
    ("state", "Identity and links", "State", "applicant.location.state", "text", "In which state or region do you live?", {}),
    ("country", "Identity and links", "Country", "applicant.location.country", "text", "In which country do you live?", {"required": True}),
    ("postal_code", "Identity and links", "Postal code", "applicant.location.postal_code", "text", "What is your postal code?", {}),
    ("linkedin", "Identity and links", "LinkedIn", "applicant.linkedin", "url", "What is the link to your LinkedIn profile?", {}),
    ("currently_employed", "Current work", "Currently employed", "", "yes_no", "Do you have a job now?", {"unless": "company"}),
    ("title", "Current work", "Current role", "experience.current_title", "text", "What is your job title now?", {"employed": True}),
    ("company", "Current work", "Current company", "experience.current_company", "text", "Which company do you work for now?", {"employed": True}),
    ("years", "Current work", "Total experience", "applicant.experience_years", "number", "How many years have you worked in total?", {"unit": "years", "max": 50, "required": True}),
    ("degree_level", "Education", "Highest qualification", "", "choice", "What is your highest qualification?",
     {"options": tuple((x, x) for x in ("High school", "Vocational training", "Diploma", "Associate degree", "Bachelor's degree", "Master's degree", "Doctorate"))}),
    ("degree", "Education", "Degree", "", "text", "What is your degree called, for example BSc Computer Science?", {}),
    ("university", "Education", "University", "", "text", "Which school or university did you attend?", {}),
    ("grad_year", "Education", "Graduation year", "", "number", "In which year did you finish it?", {"min": 1950, "max": 2050, "whole": True}),
    ("notice_days", "Notice and availability", "Notice period", "compensation.notice_period_days", "number", "How many days is your notice period? 0 when you can start at once.",
     {"unit": "days", "max": 180, "whole": True, "required": True}),
    ("work_mode", "Location and work mode", "Work mode", "screening.work_mode", "choice", "Where do you want to work?",
     {"options": (("any", "Anywhere"), ("remote", "At home"), ("hybrid", "Partly in the office"), ("onsite", "In the office"))}),
    ("relocate", "Location and work mode", "Willing to relocate", "applicant.willing_to_relocate", "yes_no", "Would you move to another city for a job?", {}),
    ("willing_to_travel_percent", "Location and work mode", "Willing to travel", "screening.willing_to_travel_percent", "number", "How much of your work time may be travel?", {"unit": "%", "max": 100, "whole": True}),
    ("work_auth", "Work permission", "Authorized to work in {country}", "applicant.work_authorization", "yes_no", "Are you legally allowed to work in {country}?", {"needs": "country", "required": True}),
    ("sponsorship", "Work permission", "Needs visa sponsorship in {country}", "applicant.requires_sponsorship", "yes_no", "Do you need a visa sponsor to work in {country}?", {"needs": "country", "required": True}),
    ("expected_ctc", "Compensation", "Expected salary", "compensation.expected_ctc_inr", "money", "Which salary do you expect?", {"pay": "expected", "required": True}),
    ("current_ctc", "Compensation", "Current salary", "compensation.current_ctc_inr", "money", "What is your salary now?", {"pay": "current", "employed": True}),
    ("adult", "Personal facts for forms", "At least 18 years old", "applicant.at_least_18", "yes_no", "Are you at least 18 years old?", {"required": True}),
    ("has_valid_passport", "Personal facts for forms", "Valid passport", "screening.has_valid_passport", "yes_no", "Do you have a valid passport?", {}),
    ("driving_licence", "Personal facts for forms", "Driving licence", "screening.driving_licence", "yes_no", "Do you have a driving licence?", {}),
    ("languages", "Personal facts for forms", "Languages", "screening.languages", "list", "Which languages do you speak, and how well? For example: English - fluent", {}),
)
_RULES = (
    ("relatives_at_company", "Relatives at the employer", "Do relatives of yours work at the companies you apply to?"),
    ("worked_at_company_before", "Worked for the employer before", "Have you worked before for companies you apply to, other than those in your work history?"),
    ("office_days_in_my_cities", "Office days in my preferred locations", "Will you come to the office on the days a company in your own cities asks for?"),
    ("interview_on_working_days", "Interviews on working days", "Can you take interviews on working days?"),
    ("other_paid_work", "Other paid work or directorships", "Do you have other paid work, a business or a seat on a board?"),
    ("fixed_term_contract", "Fixed-term contracts", "Do you accept contracts for a limited time?"),
    ("night_or_overseas_shift", "Night or overseas shifts", "Do you accept night shifts or the working hours of another country?"),
    ("other_job_offers", "Holding other job offers", "Do you have other job offers now?"),
    ("restrictive_agreement", "Non-compete or similar agreement", "Does an agreement with an employer limit where you may work next?"),
)
_PERIODS = ("year", "month", "week", "day", "hour")
_LIMITS = {"text": 200, "email": 200, "phone": 40, "url": 300}


class NotReviewed(ValueError):
    """The answers or the profile are not those that were shown."""


def _specs(profile: dict) -> list[dict]:
    """Every question that can be asked about this person, with whether its answer is there already."""
    from career_apply_fields import facts
    from screening_answers import skill_key
    import resume
    F = facts(resume.without_placeholders(profile))  # what only the old sample file says is still to be asked
    country, employed = str(F.get("country") or "").strip(), F.get("currently_employed")
    out = []
    for key, heading, label, path, kind, question, more in _ASKED:
        if more.get("needs") and not country or more.get("employed") and employed is False:
            continue
        there = not _empty(F.get(key)) or bool(more.get("unless") and F.get(more["unless"])) or bool(more.get("pay") and more["pay"] in (F.get("pay") or {}))
        if key == "sponsorship" and F.get("sponsorship") in (None, ""):
            there = False
        out.append({"key": key, "heading": heading, "label": label.format(country=country), "path": path, "type": kind, "question": question.format(country=country),
                    "options": more.get("options") or (YES_NO if kind == "yes_no" else ()), "unit": more.get("unit", ""), "min": more.get("min", 0), "max": more.get("max"),
                    "whole": bool(more.get("whole")), "required": bool(more.get("required")), "there": there})
    names = dict.fromkeys(s.strip() for s in str(F.get("skills") or "").split(",") if s.strip())
    known = F.get("skill_years") or {}
    for name in [n for n in names if known.get(skill_key(n)) is None][:MAX_SKILLS]:
        out.append({"key": f"skill_years.{skill_key(name)}", "heading": "Skill years", "label": name, "path": f"screening.skill_years.{skill_key(name)}", "type": "number", "question": f"How many years have you worked with {name}?",
                    "options": (), "unit": "years", "min": 0, "max": 50, "whole": False, "required": False, "there": False})
    from master_profile_facts import effective_stored_rules
    stored = effective_stored_rules(profile)
    decided = answer_rules(profile)
    asked_for = _asks_for(str((profile.get("applicant") or {}).get("master_prompt") or ""))
    for name, label, question in _RULES:
        out.append({"key": f"answer_rules.{name}", "heading": "Standing answers", "label": label, "path": f"answer_rules.{name}", "type": "yes_no_ask", "question": question,
                    "options": (*YES_NO, ("ask", "Ask me each time")), "unit": "", "min": 0, "max": None, "whole": False, "required": False,
                    "there": name in decided or name in stored or name in asked_for})
    return out


def _asks_for(prompt: str) -> set:
    """The standing answers his Master Prompt says "ask me" for: decided, not missing."""
    from master_profile_facts import _lines
    pairs = (line.partition(":") for line in _lines(prompt))
    return {STANDING[k] for a, _, b in pairs if (k := re.sub(r"[-\s]+", " ", a.strip().lower())) in STANDING and b.strip().lower() == "ask me"}


def questions(profile: dict) -> dict:
    """{"questions": [{"key", "group", "type", "question", "options": [{"value", "label"}], "unit", "min", "max", "whole", "required"}], "done"}"""
    out = [{"key": s["key"], "group": s["heading"], "type": s["type"], "question": s["question"], "options": [{"value": v, "label": t} for v, t in s["options"]],
            "unit": s["unit"], "min": s["min"] if s["type"] == "number" else None, "max": s["max"], "whole": s["whole"], "required": s["required"]}
           for s in _specs(profile) if not s["there"]]
    return {"questions": out, "done": not any(q["required"] for q in out)}


def _read(spec: dict, value) -> tuple[object, str]:
    """(the value for the profile, the text for the Master Prompt). ValueError with a sentence he can read when it does not fit."""
    kind, said = spec["type"], f'"{spec["question"]}"'
    if kind in ("yes_no", "yes_no_ask"):
        word = {True: "yes", False: "no"}.get(value, value) if isinstance(value, bool) else str(value or "").strip().lower()
        if word not in [v for v, _ in spec["options"]]:
            raise ValueError(f"Choose one of the answers for {said}")
        return {"yes": True, "no": False, "ask": None}[word], {"yes": "Yes", "no": "No", "ask": "ask me"}[word]
    if kind == "choice":
        if value not in [v for v, _ in spec["options"]]:
            raise ValueError(f"Choose one of the answers for {said}")
        return value, "on-site" if value == "onsite" else value
    if kind == "number":
        if isinstance(value, bool) or not re.fullmatch(r"\d{1,4}(?:\.\d{1,2})?", str(value).strip()):
            raise ValueError(f"Enter a number for {said}")
        n = float(str(value).strip())
        if not spec["min"] <= n <= spec["max"] or spec["whole"] and not n.is_integer():
            raise ValueError(f"Enter a {'whole ' if spec['whole'] else ''}number from {spec['min']} to {spec['max']} for {said}")
        n = int(n) if n.is_integer() else n
        return n, f"{n}%" if spec["unit"] == "%" else f"{n} {spec['unit']}".strip()
    if kind == "money":
        value = value if isinstance(value, dict) else {}
        currency, period, basis = str(value.get("currency") or "").upper(), str(value.get("period") or ""), str(value.get("basis") or "")
        if currency not in _CURRENCIES.values() or period not in _PERIODS or basis not in ("", "gross", "net"):
            raise ValueError(f"Choose a currency and a period for {said}")
        amount = str(value.get("amount") or "").replace(",", "").strip()
        if not re.fullmatch(r"\d{1,10}(?:\.\d{1,2})?", amount) or not float(amount):
            raise ValueError(f"Enter an amount for {said}")
        text = " ".join(x for x in (currency, amount, basis, "per", period) if x)
        return _amount(text), text
    items = value if kind == "list" else [value]
    if not isinstance(items, list) or not 0 < len(items) <= 20:
        raise ValueError(f"Enter an answer for {said}")
    texts = [re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else "" for x in items]
    if any(not x or len(x) > (100 if kind == "list" else _LIMITS[kind]) or re.search(r"[|{}<>\x00-\x1f]", x) or kind == "list" and re.search(r"[,;]", x) for x in texts):
        raise ValueError(f"Enter a short text for {said}")
    form = {"email": r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", "phone": r"\+?[\d ()-]{7,25}", "url": r"(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?"}.get(kind)
    if form and not re.fullmatch(form, texts[0]):
        raise ValueError(f"This does not look right for {said}")
    return (texts, ", ".join(texts)) if kind == "list" else (texts[0], texts[0])


def _put(profile: dict, path: str, value) -> None:
    *way, last = path.split(".", 2) if path.startswith("screening.skill_years.") else path.split(".")
    for step in way:
        if not isinstance(profile.get(step), dict):
            profile[step] = {}
        profile = profile[step]
    profile[last] = value


def _with_line(prompt: str, heading: str, label: str, text: str) -> str:
    """The Master Prompt with this line: in the place of an older one with the same label, else at the end of its section."""
    line, lines = f"{label}: {text}", prompt.splitlines()
    plain = re.sub(r"[-\s]+", " ", label.casefold())
    from master_profile_facts import whose_lines
    others = {i for i, (other, _) in enumerate(whose_lines(prompt)) if other}  # the email of a reference stays the reference's
    same = [i for i, x in enumerate(lines) if ":" in x and i not in others and re.sub(r"[-\s]+", " ", re.sub(r"^\s*[-*\u2022]?\s*", "", x.split(":")[0]).replace("*", "").casefold()).strip() == plain]
    if same:
        lines[same[0]] = re.match(r"\s*(?:[-*\u2022]\s+)?", lines[same[0]])[0] + line
        return "\n".join(x for i, x in enumerate(lines) if i not in same[1:])
    at = next((i for i, x in enumerate(lines) if x.strip().lstrip("#").strip().casefold() == heading.casefold() and x.lstrip().startswith("#")), None)
    if at is None:
        return "\n".join([*lines, *([""] if lines else []), f"## {heading}", line])
    end = next((i for i in range(at + 1, len(lines)) if lines[i].lstrip().startswith("#")), len(lines))
    while end > at + 1 and not lines[end - 1].strip():
        end -= 1
    return "\n".join([*lines[:end], line, *lines[end:]])


def _changed(profile: dict, answers: dict) -> tuple[dict, list[dict]]:
    """(the profile with the answers in it and in its Master Prompt, what he is shown)."""
    import screening_answers
    from master_profile_qa import MAX_MASTER_PROMPT_CHARS
    if not isinstance(answers, dict) or not answers:
        raise ValueError("There is no answer to save.")
    import resume
    # Saving removes the old sample values, so none turns into a fact once the value beside it is replaced.
    out, shown = resume.without_placeholders(profile), []
    left = dict(answers)
    while left:  # the country has to be there before the questions about it exist
        specs = {s["key"]: s for s in _specs(out)}
        now = [k for k in specs if k in left]  # the order of the list, never the order of the keys he sent
        if not now:
            raise ValueError(f"This is not a question of the list: {sorted(map(str, left))[0][:60]}")
        for key in now[:1]:
            spec = specs[key]
            value, text = _read(spec, left.pop(key))
            if spec["type"] == "money":
                in_profile = value["currency"] == "INR" and value["period"] == "year" and value["basis"] in ("", "gross")
                value = value["amount"] if in_profile else None
                if not in_profile:
                    spec = {**spec, "path": ""}
            if spec["path"]:
                _put(out, spec["path"], value)
            applicant = out.get("applicant") if isinstance(out.get("applicant"), dict) else {}
            out["applicant"] = applicant
            applicant["master_prompt"] = _with_line(str(applicant.get("master_prompt") or ""), spec["heading"], spec["label"], text)
            shown.append({"key": key, "question": spec["question"], "answer": text, "line": f"{spec['label']}: {text}"})
    if len(out["applicant"]["master_prompt"]) > MAX_MASTER_PROMPT_CHARS:
        raise ValueError("Your Master Prompt is full. Shorten it first.")
    if error := screening_answers.validate(out):
        raise ValueError(error)
    return out, shown


def _code(profile: dict, changes: list[dict]) -> str:
    """The review code: of the profile and of the changes as they were shown, in their fixed order."""
    import profile_settings
    profile = profile_settings.effective(profile)  # the same for the file and for the profile that core.load_profile() made of it
    return hashlib.sha256(json.dumps([profile, changes], sort_keys=True, default=str).encode()).hexdigest()[:32]


def preview(profile: dict, answers: dict) -> dict:
    """{"changes": [{"key", "question", "answer", "line"}], "master_prompt": the whole new text, "review": code for save(), "saved": False}"""
    out, shown = _changed(profile, answers)
    return {"changes": shown, "master_prompt": out["applicant"]["master_prompt"], "review": _code(profile, shown), "saved": False}


def save(answers: dict, review: str) -> dict:
    """Store what preview() showed, in the profile and its Master Prompt. -> the questions that are left."""
    import profile_promote
    path = profile_promote._owner_profile_path()
    if path is None:
        raise FileNotFoundError("Save your profile first.")
    with profile_promote._LOCK, core.profile_lock(path):
        profile = profile_promote._read_profile(path)
        if not isinstance(profile, dict):
            raise ValueError("The profile can not be read.")
        try:
            out, shown = _changed(profile, answers)
        except ValueError:  # no longer a question of the list: what was shown does not hold any more
            out, shown = None, None
        if out is None or not isinstance(review, str) or review != _code(profile, shown):
            raise NotReviewed("Your profile or answers changed. Look at the changes again before saving.")
        profile_promote._write_profile(path, out)
    return {"saved": True, **questions(out)}


def routes(app, auth) -> None:
    """GET /api/v1/profile/guided-questions, POST .../preview {"answers"}, POST .../save {"answers", "review"}"""
    from fastapi import Body, HTTPException
    from fastapi.concurrency import run_in_threadpool

    @app.get("/api/v1/profile/guided-questions", dependencies=auth)
    def get_guided_questions():
        return questions(core.load_profile())

    @app.post("/api/v1/profile/guided-questions/preview", dependencies=auth)
    async def preview_guided_answers(body: dict = Body(...)):
        try:
            return await run_in_threadpool(lambda: preview(core.load_profile(), body.get("answers")))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/profile/guided-questions/save", dependencies=auth)
    async def save_guided_answers(body: dict = Body(...)):
        try:
            return await run_in_threadpool(save, body.get("answers"), body.get("review"))
        except (NotReviewed, FileNotFoundError) as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
