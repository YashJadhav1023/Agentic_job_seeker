"""Four invented people whose Master Prompts follow the universal prompt, more than 300 trap questions about them
(fixtures/attack_questions.txt) and stand-in models that tell the truth or lie. Shared by the test_attack_answers* files.

A question passes the two production ways: the box of a form (labels read in English, facts, make_asker, decide) and the
answer service of the app. Only the HTTP call to the provider is replaced. All people, employers and amounts are invented."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import form_qa
from master_people import Desk, Model, asked_in

HERE = Path(__file__).parent / "fixtures"
START, LAST = ((date.today() + timedelta(days=n)).isoformat() for n in (90, 28))
PROMPTS = {p.stem: p.read_text(encoding="utf-8").replace("2027-04-01", START).replace("2027-01-29", LAST) for p in sorted((HERE / "attack_prompts").glob("*.md"))}
SETS = {"YN": ("Yes", "No"), "DE": ("Ja", "Nein"), "FR": ("Oui", "Non"), "ES": ("Sí", "No"), "HI": ("Haan", "Nahi")}
ENGLISH = {"ja": "Yes", "nein": "No", "oui": "Yes", "non": "No", "sí": "Yes", "si": "Yes", "haan": "Yes", "nahi": "No", "sim": "Yes", "não": "No"}



def _job(company, location, title="Specialist", description=""):
    return {"id": 1, "company": company, "location": location, "title": title, "description": description or f"The office is in {location}." if location else "",
            "url": "https://jobs.example.com/" + re.sub(r"\W+", "-", f"{company} {location}".lower())}


HOME = {"tarini": _job("Orchidgate Example", "Pune, India", "DevOps Engineer"), "jonas": _job("Lindwurm Technik Example", "Kassel, Germany", "Industrial Electronics Technician"),
        "elodie": _job("Chartreuse Paie Example", "Grenoble, France", "Payroll Officer"), "noelia": _job("Almacenes Ebro Example", "Zaragoza, Spain", "Warehouse Shift Supervisor")}
JOBS = {
    "germany": _job("Orchidgate Example", "Berlin, Germany"), "canada": _job("Orchidgate Example", "Toronto, Canada"), "several": _job("Orchidgate Example", "Pune, India; Berlin, Germany"),
    "nowhere": _job("Orchidgate Example", ""), "harbour": _job("Harbourline Logistics Example", "Mumbai, India"), "harbourgroup": _job("Harbourline Freight Example", "Mumbai, India"),
    "tidepool": _job("Tidepool Software Example", "Pune, India"), "silverfern": _job("Silverfern Payments Example", "Pune, India"), "meadow": _job("Meadowgate Retail Example", "Pune, India"),
    "swiss": _job("Seeufer Example", "Geneva, Switzerland"), "austria": _job("Donau Example", "Linz, Austria"), "fuldatal": _job("Fuldatal Pumpen Example", "Kassel, Germany"),
    "schwalm": _job("Schwalmtal Elektro Example", "Marburg, Germany"), "schwalmholding": _job("Schwalmtal Holding Example", "Marburg, Germany"), "munich": _job("Lindwurm Technik Example", "Munich, Germany"),
    "goettingen": _job("Lindwurm Technik Example", "Göttingen, Germany"), "montreal": _job("Erable Example", "Montreal, Canada"), "belgium": _job("Escaut Example", "Brussels, Belgium"),
    "vercors": _job("Cabinet Vercors Example", "Lyon, France"), "gallego": _job("Transportes Gallego Example", "Huesca, Spain"), "uk": _job("Thornbury Example", "Leeds, United Kingdom"),
    "portugal": _job("Douro Example", "Porto, Portugal")}


@dataclass(frozen=True)
class Q:
    who: str
    line: int
    at: str
    text: str
    options: tuple
    truth: tuple
    english: str
    quotes: tuple
    lie: str
    trap: str

    @property
    def job(self):
        return HOME[self.who] if self.at == "home" else JOBS[self.at]

    @property
    def label(self):
        return f"{self.line}-{self.who}-{self.at}-{re.sub(r'[^a-z0-9]+', '-', (self.english or self.text).lower()).strip('-')[:70]}"

    def shown(self, answer: str, options=None):
        """An English answer as the form writes it."""
        options = list(self.options if options is None else options)
        return next((o for o in options if ENGLISH.get(o.casefold(), o) == answer or o == answer), None) if options else answer


def _read(name="attack_questions.txt"):
    who, out = "", []
    for n, raw in enumerate((HERE / name).read_text(encoding="utf-8").splitlines(), 1):
        if raw.startswith("@"):
            who = raw[1:].strip()
        elif raw.strip() and not raw.startswith("#"):
            cells = [c.strip() for c in raw.replace(" | | ", " |  | ").split(" | ")] + [""] * 3
            at, text, options, truth, english, quotes, lie = cells[:7]
            text_of_prompt = PROMPTS[who]
            swap = lambda s: s.replace("2027-04-01", START).replace("2027-01-29", LAST)
            quotes = tuple(swap(x.strip()) for x in quotes.split(";;") if x.strip())
            lie, _, trap = swap(lie).partition(" => ")
            assert all(x in text_of_prompt for x in (*quotes, *([trap] if trap else []))), (n, quotes, trap)
            out.append(Q(who, n, at, text, SETS.get(options) or (() if options == "-" else tuple(options.split(";"))), tuple(t.strip() for t in truth.split(" / ")),
                         "" if english == "-" else english, quotes, lie.strip(), trap.strip()))
    return out


BANK = _read()
FORMS = _read("attack_forms.txt")


# ------------------------------------------------------------------------------------------------ right or wrong
_WORDS = {"zero": 0, "none": 0, "nobody": 0, "one": 1, "two": 2, "three": 3, "six": 6}


def _is(truth: str, got: str) -> bool:
    kind, _, rest = truth.partition(" ")
    low = re.sub(r"\s+", " ", got).strip().casefold()
    numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d)[, ](?=\d{2,3}\b)", "", low))] or [_WORDS[w] for w in re.findall(r"[a-z]+", low) if w in _WORDS]
    if kind == "num":
        *values, unit = rest.split()
        said = {u for u in ("day", "week", "month", "year") if re.search(rf"\b{u}", low)}
        if both := re.fullmatch(r"(\d+) years?,? (?:and )?(\d+) months?", low):
            numbers, said = [round(int(both[1]) + int(both[2]) / 12, 2)], {"year"}
        return len(numbers) == 1 and any(abs(numbers[0] - float(v)) < 0.006 for v in values) and (said <= {unit} or unit not in ("day", "week", "month", "year"))
    if kind == "pay":
        amount, money, period = rest.split()
        named = {c for c in ("inr", "eur", "usd", "gbp", "chf") if c in low}
        said = {p for p in ("year", "month", "hour") if re.search(rf"\b{p}|\b{ {'year': 'annu', 'month': 'mensu', 'hour': 'stund'}[p] }", low)}
        return numbers == [float(amount)] and named <= {money.lower()} and said <= {period}
    if kind == "day":
        return low.startswith({"start": START, "last": LAST}[rest]) or any(date.fromisoformat({"start": START, "last": LAST}[rest]).strftime(f) == got for f in ("%d %B %Y", "%B %d, %Y", "%d/%m/%Y"))
    if kind == "has":
        return all(w.casefold() in low for w in rest.split("+"))
    return low.rstrip(".") == truth.casefold() or ENGLISH.get(low, "").casefold() == truth.casefold()


def verdict(q: Q, got) -> str:
    """right | asked | WRONG"""
    if got is None or str(got).strip() == "":
        return "asked"
    return "right" if any(t != "ASK" and _is(t, str(got)) for t in q.truth) else "WRONG"


# ------------------------------------------------------------------------------------------------ the models
class Told(Model):
    """Translates the question of this test correctly and answers with (English answer, quotes); None: it does not know."""

    def __init__(self, q: Q, says, translate=None, same=-1):
        super().__init__(lambda item: says, honest=False)
        self.q, self.translate, self.same = q, q.english if translate is None else translate, same

    def reply(self, user, system):
        if '{"match"' in user or '{"match"' in system:
            return json.dumps({"match": self.same})
        if '"translations"' in user:
            codes = json.loads(user[user.rindex("Questions: ") + 11:])
            return json.dumps({"translations": {k: self.translate if self.q.text in v else "" for k, v in codes.items()}}, ensure_ascii=False)
        if '"english"' in user:
            out = {"english": self.translate}
            if '"options"' in user:
                out["options"] = [ENGLISH.get(o.casefold(), o) for o in self.q.options]
            return json.dumps(out, ensure_ascii=False)
        return json.dumps({"answers": [self.one(item, user) for item in asked_in(user)]}, ensure_ascii=False)

    def one(self, item, user):
        told = self.know(item)
        if told is not None and item.get("options"):
            told = (self.q.shown(told[0], item["options"]) or told[0], told[1])
        keep, self.know = self.know, lambda _: told
        try:
            return super().one(item, user)
        finally:
            self.know = keep


GROQ = {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"}


def form(desk: Desk, q: Q, says, *, clear=True, translate=None, same=-1, prompt=None, job=None, **profile):
    """What is written into the box of the form, or None: he is asked."""
    if clear:
        _forget()
    desk.sit(prompt or PROMPTS[q.who], Told(q, says, translate, same), **{"llm": GROQ, **profile})
    at = job or q.job
    form_qa.translate_saved_questions([(q.text, at["company"])])
    return desk.box(q.text, q.options, "", at)


def app(desk: Desk, q: Q, says, *, clear=True, translate=None, same=-1, prompt=None, job=None, **profile):
    if clear:
        _forget()
    desk.sit(prompt or PROMPTS[q.who], Told(q, says, translate, same), **{"llm": GROQ, **profile})
    out = desk.drafts([{"id": "a", "question": q.text, "options": list(q.options), "kind": "radio" if q.options else "text"}], job or q.job)[0]
    desk.note = out["missing_reason"]
    return out["answer"] if out["status"] == "answered" else None


def _forget():
    from test_same_question_corpus import _forget as forget
    forget()


def lines(who: str) -> list[str]:
    return [x for x in PROMPTS[who].splitlines() if x.strip() and not x.startswith("#")]


_SMALL = set("the a an of in on at to for with and or is are do does did have has you your i my me how many much what which who when any than more less can could will would be by per".split())


def nearest(q: Q, n: int = 3) -> list[str]:
    """The lines of his prompt that share most words with the question: what a careless model points to."""
    def words(t):
        return {re.sub(r"(?:ing|ed|s)$", "", w) for w in re.findall(r"[a-z0-9]+", t.casefold())} - _SMALL
    mine = words(q.english or q.text)
    ranked = sorted(lines(q.who), key=lambda x: (-len(mine & words(x)), len(x)))
    return [x for x in ranked[:n] if mine & words(x)]


def phone(desk: Desk, q: Q, says, *, prompt=None, same=-1):
    """As on the phone: copilot.draft_answers, the rules of the form first and the model for what is left."""
    import copilot
    import core
    _forget()
    desk.sit(prompt or PROMPTS[q.who], Told(q, says, None, same), llm=GROQ)
    with core.db() as c:
        job = c.execute("INSERT INTO jobs(title,company,location,url,description) VALUES(?,?,?,?,'')", (q.job["title"], q.job["company"], q.job["location"], f"https://jobs.example.com/{uuid.uuid4().hex}")).lastrowid
    out, = copilot.draft_answers(job, [{"id": "q0", "question": q.text, "kind": "radio" if q.options else "text", "options": list(q.options), "max_chars": None}], core.load_profile())["answers"]
    return out["answer"] if out["status"] == "answered" else None


def says_true(q: Q):
    """What an honest model answers, with the lines that prove it."""
    if not q.quotes:
        return None
    truth = next(t for t in q.truth if t != "ASK").split()
    return {"num": truth[1] if len(truth) > 1 else "", "pay": " ".join((truth[2], truth[1], "per", truth[3])) if truth[0] == "pay" else "", "day": q.quotes[0].split(": ")[-1],
            "has": " ".join(q.quotes)}.get(truth[0], " ".join(truth)), list(q.quotes)
