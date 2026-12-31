"""Shared world of the test_accept_* files: five invented people in five countries, their invented employers, a database in
memory and two stand-in models. Nothing here contacts a site, a mail box or a model.

at() is what one employer's form receives for one question, on both ways a form is filled:
  "form"  the labels are read in English, then career_apply_decide.decide(), as in the page flow of the server
  "app"   copilot.draft_answers(): decide() first, then master_profile_qa.answer_questions() for what is left, as on the phone
The honest model translates and compares correctly, and quotes a saved answer only when the code shows it that answer. The
careless one calls every pair the same and quotes whatever it is shown. If a prompt changes its reply shape, extend _Model."""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import uuid
from pathlib import Path

import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import copilot
import core
import form_qa
import llm
import master_profile_facts
import profile_promote
import smart_memory
from test_same_question_corpus import FakeModel, _forget, _Memory

FIXTURES = Path(__file__).parent / "fixtures"
YN = ("Yes", "No")


def _person(name, email, phone, city, state, country, postal, title, company, wishes=(), **compensation):
    first, last = name.split(" ", 1)
    return {
        "applicant": {"name": name, "first_name": first, "last_name": last, "email": email, "phone": phone,
                      "location": {"city": city, "state": state, "country": country, "postal_code": postal},
                      "master_prompt": "Synthetic profile without facts."},
        "experience": {"current_title": title, "current_company": company},
        "compensation": compensation, "search": {"skills": [], "locations": [city, *wishes]}, "smart_answers": {"enabled": True},
        "llm": {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"}}


PEOPLE = {
    "ira": _person("Ira Banerjee", "ira.banerjee@example.com", "+919876500011", "Kolkata", "West Bengal", "India", "700019",
                   "Data Analyst", "Sundar Metrics", ("Pune",), expected_ctc_inr=1800000, current_ctc_inr=1200000),
    "lukas": _person("Lukas Brenner", "lukas.brenner@example.org", "+4915100000022", "Leipzig", "Sachsen", "Germany", "04109",
                     "Mechanical Designer", "Auental Technik"),
    "camille": _person("Camille Fournier", "camille.fournier@example.net", "+33600000033", "Lyon", "Rhone", "France", "69003",
                       "Pharmacist", "Officine Belcour"),
    "mateo": _person("Mateo Rivas", "mateo.rivas@example.com", "+34600000044", "Valencia", "Valencia", "Spain", "46003",
                     "Logistics Planner", "Naves Turia"),
    "grace": _person("Grace Okafor", "grace.okafor@example.org", "+16135550155", "Ottawa", "Ontario", "Canada", "K1P 1J1",
                     "Accountant", "Rideau Ledger", ("Toronto",)),
}
# An employer of the past. It is not in the profiles above: a complete work history alone answers "Have you worked for us?".
PAST = {"ira": "Palash Insights", "lukas": "Pleisse Werke", "camille": "Officine Merlane", "mateo": "Almacenes Benlloc", "grace": "Maplewick Books"}
# The employer who asked first, and the next one. Both are in the country of the person.
FIRST = {"ira": ("Larkmere", "Pune, India"), "lukas": ("Velmora", "Leipzig, Germany"), "camille": ("Orvenne", "Lyon, France"),
         "mateo": ("Arventa", "Valencia, Spain"), "grace": ("Northquill", "Ottawa, Canada")}
NEXT = {"ira": ("Tindrel", "Kolkata, India"), "lukas": ("Brackwater", "Leipzig, Germany"), "camille": ("Quillon", "Lyon, France"),
        "mateo": ("Morvela", "Valencia, Spain"), "grace": ("Fernhollow", "Ottawa, Canada")}

# The choices of the forms in English, for the honest model.
CHOICES = dict(line.split("=") for line in """Ja=Yes
Nein=No
Oui=Yes
Non=No
Sí=Yes
Haan=Yes
Nahi=No
Grundkenntnisse=Basic knowledge
Gute Kenntnisse=Good knowledge
Fließend=Fluent
Muttersprache=Native
Débutant=Beginner
Intermédiaire=Intermediate
Courant=Fluent
Langue maternelle=Native
Básico=Basic
Intermedio=Intermediate
Fluido=Fluent
Nativo=Native
1 Monat=1 month
2 Monate=2 months
3 Monate=3 months
6 Monate=6 months
0-2 Jahre=0-2 years
3-5 Jahre=3-5 years
6-10 Jahre=6-10 years
Moins de 2 ans=Less than 2 years
2 à 4 ans=2 to 4 years
5 à 7 ans=5 to 7 years
Plus de 7 ans=More than 7 years
Menos de 1 año=Less than 1 year
1 a 3 años=1 to 3 years
4 a 6 años=4 to 6 years
Más de 6 años=More than 6 years
Inglés=English
Francés=French
Alemán=German
Deutsch=German
Englisch=English
Französisch=French""".splitlines())


def job_of(place: tuple[str, str], title: str = "Specialist", **more) -> dict:
    return {"company": place[0], "location": place[1], "title": title, **more}


def field(label: str, options=(), **more) -> dict:
    return {"label": label, "kind": "radio" if options else "text", "required": True,
            "options": [{"text": o, "value": o} for o in options], **more}


class _Model(FakeModel):
    """FakeModel for one pair of questions, which can also translate other labels (`words`) and answer from the data it is shown."""

    def __init__(self):
        super().__init__()
        self.words, self.case = {}, {"id": "-", "incoming": "", "saved": "", "answer": ""}

    def chat_json(self, prompt, *args, **kwargs):
        if '"english"' in prompt and (known := [k for k in self.words if k.casefold() in prompt.casefold()]):
            return {"english": self.words[max(known, key=len)]}
        if "QUESTIONS TO ANSWER" not in prompt:
            return super().chat_json(prompt, *args, **kwargs)
        self.prompts.append(("questions", prompt))
        try:
            asked = json.loads(prompt[prompt.rindex("[", 0, prompt.rindex('"question"')):prompt.rindex("]") + 1])
        except ValueError:
            return {"answers": []}
        line = next((x.strip("- ") for x in prompt.splitlines() if self.case.get("saved") and self.case["saved"] in x and self.case["answer"] in x), "")
        right = self.positive or self.mode == "wrong model"
        out = []
        for q in asked:
            if not line or not right:
                out.append({"id": q["id"], "status": "needs_user", "mode": "abstained", "answer": "", "confidence": 0, "source_quote": "", "missing_reason": "not in the data"})
                continue
            wanted = [*self.case.get("expected", []), self.case["answer"], *q.get("options", [])]
            answer = next((x for x in wanted if not q.get("options") or x in q["options"]), "")
            out.append({"id": q["id"], "status": "answered", "mode": "mapped" if q.get("options") else "direct", "answer": answer,
                        "confidence": 1.0, "source_quote": line, "source_quotes": [line], "missing_reason": ""})
        return {"answers": out}


class World:
    """One person with his profile and his saved answers. Every change is only in memory."""

    def __init__(self, profile: dict, model: _Model):
        self.profile, self.model = profile, model

    def pair(self, positive=False, careless=False, **case):
        """Tell the model which two questions this test is about; without this it knows nothing."""
        _forget()
        case.setdefault("incoming", case.get("asked", ""))
        options = case.get("options") or ()
        case["options_english"] = [CHOICES.get(o, o) for o in options]
        self.model.case = {"id": "case", "saved": "", "answer": "", **{k: v for k, v in case.items() if v not in (None, "")}}
        self.model.positive, self.model.mode = positive, "wrong model" if careless else "model"

    def no_model(self):
        self.model.mode = "local"

    def save(self, question, answer, place, options=()):
        form_qa.remember(question, answer, place[0], place[1], options=list(options) or None)

    def facts(self, job: dict) -> dict:
        F = caf.facts(core.load_profile())
        F["qa"] = form_qa.answers(company=job["company"], location=job["location"])
        F["qa_context"] = form_qa.answer_contexts(company=job["company"], location=job["location"])
        return F

    def form(self, d: dict, job: dict):
        """The form filler of the server: it reads the page in English first, then decides."""
        form_qa.translate_saved_questions([(d["label"], job["company"])])
        F = self.facts(job)
        act, value, _ = cad.decide(d, F, job, cad.make_asker(F, job) if self.model.mode != "local" else None)
        if act in ("choose", "select"):
            return d["options"][value]["text"]
        if act in ("check", "uncheck"):
            return "Yes" if act == "check" else "No"
        return str(value) if act == "fill" and str(value or "").strip() else None

    def app(self, d: dict, job: dict):
        """The phone: copilot.draft_answers, so decide() first and the model with proof for the rest."""
        with core.db() as c:
            number = c.execute("INSERT INTO jobs(title,company,location,url,description) VALUES(?,?,?,?,'')",
                               (job["title"], job["company"], job["location"], f"https://jobs.example.com/{uuid.uuid4().hex}")).lastrowid
        beside = "".join(f" | {name}{d[key]}" for key, name in (("unit", "unit: "), ("hint", "")) if d.get(key))
        item = {"id": "q0", "question": d["label"] + beside, "kind": d["type"] if d.get("type") in ("number", "email", "tel") else d["kind"],
                "options": [o["text"] for o in d["options"]], "max_chars": d.get("maxlength") or None}
        found, = copilot.draft_answers(number, [item], core.load_profile())["answers"]
        return str(found["answer"]) if found["status"] == "answered" and found["answer"] else None

    def at(self, label, options, job, way="form", **more):
        return getattr(self, way)(field(label, options, **more), job)


@pytest.fixture
def world(monkeypatch, tmp_path):
    """world("ira", answer_rules={...}) -> World. The profile file, the database and the model of this test are its own."""
    model, memory = _Model(), sqlite3.connect(":memory:", factory=_Memory)
    memory.row_factory = sqlite3.Row
    with core.db() as schema:  # the real schema
        schema.backup(memory)
    monkeypatch.setattr(core, "db", lambda: memory)
    monkeypatch.setattr(smart_memory, "search_similar", lambda *a, **k: [])  # no embedding model is loaded in tests
    monkeypatch.setattr(smart_memory, "index_missing", lambda *a, **k: 0)
    monkeypatch.setattr(smart_memory, "index_answer", lambda *a, **k: None)
    monkeypatch.setattr(llm, "available", lambda *a, **k: (model.mode != "local", ""))
    monkeypatch.setattr(llm, "chat_json", model.chat_json)
    for name in ("chat", "_http_json"):
        monkeypatch.setattr(llm, name, lambda *a, **k: pytest.fail("a test must not reach a language model"))
    _forget()

    def make(person: str, **sections) -> World:
        stored = {**copy.deepcopy(PEOPLE[person]), **sections}
        (tmp_path / "profile.yaml").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
        monkeypatch.setattr(core, "load_profile", lambda *a, **k: copy.deepcopy(stored))
        monkeypatch.setattr(profile_promote, "_read_profile", lambda path: copy.deepcopy(stored))
        monkeypatch.setattr(profile_promote, "_write_profile", lambda path, new: (stored.clear(), stored.update(copy.deepcopy(new))))
        return World(stored, model)
    yield make
    _forget()
    sqlite3.Connection.close(memory)


RULES = ("relatives_at_company", "worked_at_company_before", "office_days_in_my_cities", "interview_on_working_days", "other_paid_work", "fixed_term_contract",
         "night_or_overseas_shift", "other_job_offers", "restrictive_agreement", "salary_without_currency")


def needs_rules(*names: str) -> None:
    """Skip while the version under test has none of these settings. Once one exists all have to, or a renamed or lost setting
    would only turn its tests into skips."""
    have = set(master_profile_facts.answer_rule_names())
    missing = sorted(set(names) - have)
    assert not missing or not have & set(RULES), f"the profile setting answer_rules.{', '.join(missing)} is missing or has another name"
    if missing:
        pytest.skip("the profile setting answer_rules." + ", ".join(missing) + " does not exist in this version yet")


def read_blocks(name: str, columns: tuple[str, ...]) -> list[dict]:
    """Fixture rows below their "@ person | saved question | answer | saved question in English" line."""
    head, out = {}, []
    for number, raw in enumerate((FIXTURES / name).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.lstrip("@").split("|")]
        if line.startswith("@"):
            head = dict(zip(("person", "saved", "answer", "saved_english"), [*cells, ""]))
            assert len(cells) in (3, 4) and head["person"] in PEOPLE, f"{name}:{number}"
            continue
        assert len(cells) <= len(columns), f"{name}:{number}"
        row = {**dict.fromkeys(columns, ""), **dict(zip(columns, cells)), **head, "line": number}
        for many in ("options", "expected", "also"):
            if many in row:
                row[many] = [] if row[many] in ("", "-") else [x.strip() for x in row[many].split(";")]
        out.append(row)
    return out


def shown_id(row: dict) -> str:
    text = re.sub(r"\s+", " ", row["asked"])[:70]
    return f"{row['line']}-{row['person']}-{row['kind']}-{text}"
