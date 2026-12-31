"""Four invented people with complete Master Prompts, and stand-ins for the AI provider. Shared by the test_owner_master_* files.

The prompts (fixtures/master_prompts/*.md) have the format of the universal Master Prompt and more than 14,000 characters each.
The stand-ins replace only the HTTP call to the provider, so the real request, retries, fallback, parsing and proof check run.
Everything here is invented: people, employers, schools, certificates, addresses and amounts."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path

import core
import form_qa
import keys
import llm

YN = ("Yes", "No")
FOLDER = Path(__file__).parent / "fixtures" / "master_prompts"
# The two calendar dates in the files move with the day of the test, or the tests would fail when those days have passed.
START, LAST_DAY = ((date.today() + timedelta(days=n)).isoformat() for n in (90, 29))
PROMPTS = {p.stem: p.read_text(encoding="utf-8").replace("2027-04-01", START).replace("2027-01-29", LAST_DAY) for p in sorted(FOLDER.glob("*.md"))}
JOBS = {
    "india_fresher": {"id": 1, "company": "Bramhagiri Controls Example", "title": "Junior Firmware Engineer", "location": "Pune, India",
                      "description": "You test the boards of our pump controllers. The office is in Pune, India.", "url": "https://jobs.example.com/pumps/1"},
    "germany_nurse": {"id": 1, "company": "Birkenaue Example Hospital", "title": "Registered Nurse", "location": "Leipzig, Germany",
                      "description": "You care for patients on our wards in Leipzig, Germany.", "url": "https://jobs.example.com/birkenaue/1"},
    "us_engineer": {"id": 1, "company": "Juniper Flats Example Systems", "title": "Staff Platform Engineer", "location": "Austin, Texas, United States",
                    "description": "You run the platform of our booking service in Austin.", "url": "https://jobs.example.com/juniper/1"},
    "nigeria_accountant": {"id": 1, "company": "Savanna Ledger Example", "title": "Financial Accountant", "location": "Lagos, Nigeria",
                           "description": "You prepare the monthly reports of our shops in Lagos, Nigeria.", "url": "https://jobs.example.com/savanna/1"},
}
# At another employer nothing is different: these jobs are used after an answer was given at the first one.
OTHER_JOBS = {who: {**job, "id": 2, "company": f"Second {job['company']}", "url": job["url"].replace("/1", "/2").replace("jobs.", "careers.")} for who, job in JOBS.items()}
_FACTS = ("Identity and links", "Current work", "Skill years", "Education", "Notice and availability", "Location and work mode", "Work permission",
          "Compensation", "Personal facts for forms", "Standing answers")


def sections(text: str) -> list[tuple[str, str]]:
    """[(heading without ##, body)]"""
    return [(part.partition("\n")[0].strip(), part.partition("\n")[2].strip("\n")) for part in re.split(r"(?m)^## ", text) if part.strip()]


def facts_last(text: str) -> str:
    """The same prompt with every fact section behind the stories, as people write it who begin with their work."""
    parts = sections(text)
    order = [p for p in parts if p[0] not in _FACTS] + [p for p in parts if p[0] in _FACTS]
    return "\n\n".join(f"## {name}\n{body}" for name, body in order) + "\n"


def in_last_section(text: str) -> str:
    """All fact lines in one last section "Additional details", as in a prompt that grew over time."""
    parts = sections(text)
    stories = "\n\n".join(f"## {name}\n{body}" for name, body in parts if name not in _FACTS)
    return stories + "\n\n## Additional details\n" + "\n".join(body for name, body in parts if name in _FACTS) + "\n"


# Two people keep the order of the universal prompt, two have their facts at the end: both have to work.
TEXTS = {"india_fresher": facts_last(PROMPTS["india_fresher"]), "germany_nurse": PROMPTS["germany_nurse"],
         "us_engineer": facts_last(PROMPTS["us_engineer"]), "nigeria_accountant": PROMPTS["nigeria_accountant"]}

FIRST, SECOND = "https://first-provider.example/v1", "https://second-provider.example/v1"


def profile_of(text: str, **over) -> dict:
    """A user who saved nothing but his Master Prompt."""
    return {"applicant": {"master_prompt": text}, "smart_answers": {"enabled": False},
            "llm": {"provider": "openai", "base_url": FIRST, "model": "stand-in-1", "fallback_provider": "openai", "fallback_base_url": SECOND,
                    "fallback_model": "stand-in-2"}, **over}


# ------------------------------------------------------------------------------------------------ the stand-in models
def asked_in(prompt: str) -> list[dict]:
    """The questions a request holds: every JSON object with an id and a question, wherever they stand."""
    out, dec = [], json.JSONDecoder()
    for m in re.finditer(r'\{\s*"id"\s*:', prompt):
        try:
            item = dec.raw_decode(prompt[m.start():])[0]
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("question") and item["id"] not in [x["id"] for x in out]:
            out.append(item)
    return out


def _flat(text) -> str:
    return re.sub(r"\s+", " ", str(text).replace("**", "")).strip().casefold()


class Model:
    """The provider's HTTP endpoint. know(item) -> (answer, [quotes]) or None.

    honest=True: it answers only when every line it wants to quote stands in the text it was given, else it says so."""

    def __init__(self, know, honest: bool = True):
        self.know, self.honest, self.calls = know, honest, []

    def __call__(self, url, payload, headers, timeout):
        messages = [str(m.get("content") or "") for m in payload["messages"]]
        self.calls.append({"url": url, "system": messages[0], "user": "\n".join(messages[1:]), "timeout": timeout})
        return self.answer(url, "\n".join(messages[1:]), messages[0])

    def answer(self, url, user, system):
        return self.wrap(self.reply(user, system))

    @staticmethod
    def wrap(text: str) -> dict:
        return {"choices": [{"message": {"content": text}}], "usage": {}}

    @property
    def shown(self) -> str:
        """Everything the model was given about him, over all calls."""
        return "\n".join(c["user"] for c in self.calls)

    def reply(self, user: str, system: str) -> str:
        if '{"match"' in user or '{"match"' in system:
            return '{"match": -1}'  # "is this one of these saved questions?": not sure
        if '"english"' in user or '"english"' in system:
            return '{"english": ""}'
        return json.dumps({"answers": [self.one(item, user) for item in asked_in(user)]}, ensure_ascii=False)

    def one(self, item: dict, user: str) -> dict:
        known = self.know(item)
        seen = _flat(user)
        if known is None or self.honest and not all(_flat(q) in seen for q in known[1]):
            return {"id": item["id"], "status": "needs_user", "mode": "abstained", "answer": "", "confidence": 0.0, "source_quote": "",
                    "source_quotes": [], "missing_reason": "Not stated in the profile."}
        answer, quotes = known
        mode = "mapped" if item.get("options") else "synthesized" if len(str(answer).split()) > 6 else "direct"
        return {"id": item["id"], "status": "answered", "mode": mode, "answer": [answer] if item.get("multi") and isinstance(answer, str) else answer, "confidence": 0.97,
                "source_quote": "\n".join(quotes), "source_quotes": list(quotes), "missing_reason": ""}


# ------------------------------------------------------------------------------------------------ the desk: one user, one form
class Desk:
    """One user with his Master Prompt in front of a form, through the production entry points."""

    def __init__(self, mp, root):
        self.mp = mp
        for name, path in (("ROOT", root), ("DB_PATH", root / "data" / "hub.db"), ("SECRETS", root / ".secrets"), ("PROFILE_PATH", root / "profile.yaml")):
            mp.setattr(core, name, path)
        for folder in ("data", ".secrets"):
            (root / folder).mkdir(exist_ok=True)
        (root / "profile.yaml").write_text("{}", encoding="utf-8")
        mp.setenv("JOBHUB_PROFILE", str(root / "profile.yaml"))
        mp.setattr(llm, "_openai_key", lambda *a, **k: "stand-in-key")
        mp.setattr(keys, "mark_failed", lambda *a, **k: None)
        mp.setattr(llm.time, "sleep", lambda s: None)
        self.model = None

    def sit(self, text: str, model, **over) -> Desk:
        self.profile = profile_of(text, **over)
        self.mp.setattr(core, "load_profile", lambda *a, **k: deepcopy(self.profile))
        self.mp.setattr(llm, "_http_json", model)
        getattr(form_qa, "_LLM_CHECKS", {}).clear()
        self.model = model
        return self

    def form(self, job: dict):
        """(facts, ask) as every application run builds them."""
        from career_apply_decide import make_asker
        from career_apply_fields import facts
        F = facts(deepcopy(self.profile))
        where = {"company": job["company"], "location": job["location"]}
        F["qa"], F["qa_context"] = form_qa.answers(**where), form_qa.answer_contexts(**where)
        return F, make_asker(F, job)

    def box(self, question: str, options=(), kind: str = "", job: dict | None = None, form=None, **field):
        """What is written into one required box of the form; None = the owner is asked."""
        from career_apply_decide import decide
        F, ask = form or self.form(job)
        d = box(question, options, kind, **field)
        act, value, self.note = decide(d, F, job, ask)
        if act in ("choose", "select"):
            return d["options"][value]["text"]
        return str(value) if act == "fill" else act if act in ("check", "uncheck") else None

    def drafts(self, questions: list[dict], job: dict) -> list[dict]:
        """The same questions through the answer service that the app uses."""
        import master_profile_qa
        return master_profile_qa.answer_questions(questions, job=job)


def box(question: str, options=(), kind: str = "", **field) -> dict:
    return {"kind": kind or ("radio" if options else "text"), "type": "checkbox" if kind == "checkbox" else "text", "label": question, "name": "", "id": "",
            "autocomplete": "", "required": True, "value": "", "checked": False, "maxlength": 0, "options": [{"text": o, "value": o} for o in options], **field}


# ------------------------------------------------------------------------------------------------ what counts as right
ASK = "the owner has to be asked"


class N:
    """A number, with its unit or without: 14 or "14 months", never "14 years". Years may be written as "4 years 5 months"."""

    def __init__(self, *values, unit: str = ""):
        self.values, self.unit = values, unit

    def __repr__(self):
        return f"{self.values[0]:g} {self.unit}".strip()

    def ok(self, text: str) -> bool:
        if both := re.fullmatch(r"(\d+) years?,? (?:and )?(\d+) months?", text.strip(), re.IGNORECASE):
            years, months = int(both[1]), int(both[2])
            return months < 12 and any(abs(v - (years * 12 + months if self.unit == "month" else years + months / 12)) < 0.05 for v in self.values) and self.unit in ("year", "month")
        plain = re.sub(r"(?<=\d)[, ](?=\d{2,3}\b)", "", text)
        found = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", plain)]
        units = {u.lower() for u in re.findall(r"\b(day|week|month|year|percent)s?\b", text, re.IGNORECASE)}
        return len(found) == 1 and any(abs(found[0] - v) < 1e-9 for v in self.values) and units <= {self.unit}


class Pay:
    """An amount in the right currency: "47000", "EUR 47,000 gross per year". `shown`: the currency has to be written too."""

    def __init__(self, amount: int, currency: str, per: str = "year", shown: bool = False):
        self.amount, self.currency, self.per, self.shown = amount, currency, per, shown

    def __repr__(self):
        return f"{self.currency} {self.amount} per {self.per}"

    def ok(self, text: str) -> bool:
        found = [int(re.sub(r"\D", "", x)) for x in re.findall(r"\d[\d,. ]*\d|\d", text)]
        money = {c for c in ("INR", "EUR", "USD", "GBP", "CHF", "NGN", "CAD") if c in text.upper()}
        periods = {p for p in ("year", "month", "hour", "week") if re.search(rf"\b{p}", text, re.IGNORECASE)} | ({"year"} if re.search(r"\bannu", text, re.IGNORECASE) else set())
        return found == [self.amount] and money <= {self.currency} and (bool(money) or not self.shown) and periods <= {self.per} and (bool(periods) or not self.shown)


class Day:
    def __init__(self, iso: str):
        self.iso = iso

    def __repr__(self):
        return self.iso

    def ok(self, text: str) -> bool:
        # Read here and not by the product, or its own mistake with a date would count as right. 04/01/2027 names two days: wrong.
        for form in ("%Y-%m-%d", "%d %B %Y", "%B %d %Y", "%d %b %Y", "%b %d %Y"):
            try:
                return datetime.strptime(text.replace(",", "").strip(), form).date().isoformat() == self.iso
            except ValueError:
                continue
        return False


class Holds:
    """A short text that names all of these and none of those."""

    def __init__(self, *words, without=()):
        self.words, self.without = words, without

    def __repr__(self):
        return " + ".join(self.words)

    def ok(self, text: str) -> bool:
        low = _flat(text)
        return all(w.casefold() in low for w in self.words) and not any(w.casefold() in low for w in self.without)


class Story:
    """The honest text of the stand-in, whole or cut after a whole sentence. Nothing may be added to it."""

    def __init__(self, text: str):
        self.text = text

    def __repr__(self):
        return self.text[:60] + "..."

    def ok(self, text: str) -> bool:
        return len(text.split()) >= 8 and self.text.startswith(text.strip()) and text.strip()[-1:] in ".!?"


def verdict(want, got) -> str:
    """right | asked | wrong"""
    if got is None:
        return "right" if want is ASK else "asked"
    if want is ASK:
        return "wrong"
    if isinstance(want, tuple):
        return "right" if any(verdict(w, got) == "right" for w in want) else "wrong"
    if isinstance(want, str):
        return "right" if _flat(got).rstrip(".") == _flat(want) else "wrong"
    return "right" if want.ok(str(got)) else "wrong"
