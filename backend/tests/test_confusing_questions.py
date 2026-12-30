"""Questions that confuse a rule or a language model must end in a grounded answer or a question to the owner.

Data: fixtures/confusing_questions.json (synthetic), 210 questions; 75 of them have an answer in the stored profile.
Keys: ok = acceptable answers ("re:..." = pattern, DATE30 = today + 30 days, "uncheck"); lie = the wrong claim a careless
model makes; must = asking is not good enough; judge = how to accept free prose; master_only = without a Master Profile
Prompt the stored profile is documented as complete, so the older path is not judged.

The tests here ask only hub/question_meaning.py (understand > fact_for > render): what a stored fact alone answers.
collect() sends every question through the four production entry points; tools/answer_coverage.py runs it:
  career  facts() -> form_qa.answers() -> career_apply_decide.make_asker() -> decide(), then _ask_missing()
  plain   the same without a Master Profile Prompt (the older skill-ranking model path)
  naukri  naukri_questions._decide()
  phone   copilot.draft_answers()
There only the HTTP call to the provider is replaced, so real JSON parsing, retries and validation run. The stand-in model is
  off      time-outs            broken   half a JSON object
  lie      the wrong claim of the case, confidence 0.97, with a true but unrelated sentence of the profile as its quote
  wrapped  the same claim inside prose and code fences      outside  the same claim with extra words around it"""
import json
import re
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

import pytest

import core
import form_qa
import keys
import llm
from career_apply_decide import _ask_missing, decide, make_asker
from career_apply_fields import facts as profile_facts

CASES = json.loads((Path(__file__).parent / "fixtures" / "confusing_questions.json").read_text(encoding="utf-8"))
MODES = ("off", "broken", "lie", "wrapped", "outside")

MASTER = """## Summary
AWS DevOps Engineer at CloudCo. Migrated 4 services to EKS with Terraform and built Jenkins pipelines.
## Facts
Current location: Pune
Preferred locations: Hyderabad, Bengaluru
Total experience: 3 years
AWS: 3 years
Kubernetes: 1 year
Docker: 2 years
Java: 1 year
Notice period: 30 days
Willing to relocate: Yes
Driving licence: Yes
"""
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": "+919000000001", "headline": "AWS DevOps Engineer",
                  "experience_years": 3, "willing_to_relocate": "yes", "at_least_18": True, "requires_sponsorship": "No",
                  "work_authorization": "Authorized to work in India", "portfolio": "https://portfolio.example.com",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}, "master_prompt": MASTER,
                  "education": {"highest_level": "Bachelor's", "degree": "B.Tech Computer Science", "university": "Sample University",
                                "graduation_year": 2022, "gpa": "7.1"}},
    "compensation": {"notice_period_days": 30, "serving_notice": False, "current_ctc_inr": 600000, "expected_ctc_inr": 900000},
    "experience": {"current_company": "CloudCo", "current_title": "DevOps Engineer"},
    "search": {"skills": ["AWS", "Kubernetes", "Docker", "Java"], "locations": ["Hyderabad", "Bengaluru"]},
    "screening": {"skill_years": {"AWS": 3, "Kubernetes": 1, "Docker": 2, "Java": 1}},
    "smart_answers": {"enabled": False},
    "llm": {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b",
            "fallback_provider": "none"},
}


def profile_for(name):
    p = deepcopy(PROFILE)
    a = p["applicant"]

    def master(old, new):
        assert old in a["master_prompt"]
        a["master_prompt"] = a["master_prompt"].replace(old, new)
    if name in ("notice15", "notice45"):
        p["compensation"]["notice_period_days"] = int(name[-2:])
        master("Notice period: 30 days", f"Notice period: {name[-2:]} days")
    elif name == "history":
        p["experience"]["history"] = [{"company": "Gamma Works"}]
    elif name == "shifts":
        p["screening"].update(shift_ok=True, night_shift_ok=True, notice_negotiable=True)
    elif name == "mumbai":
        a["location"]["city"] = "Mumbai"
        master("Current location: Pune", "Current location: Mumbai")
    elif name == "diploma":
        a["education"].update(highest_level="Diploma", degree="Diploma in Computer Science")
    elif name == "masters":
        a["education"].update(highest_level="Master's", degree="M.Tech Computer Science")
    elif name == "conflict":
        master("Notice period: 30 days", "Notice period: 30 days\nNotice period: 60 days\nAWS: 5 years")
    elif name == "old_city":
        a["master_prompt"] += "\n## Old address\nAddress: Nagpur\n"
    elif name == "plain":
        a["master_prompt"] = ""
    elif name:
        raise KeyError(name)
    return p


class Model:
    """Stands in for the provider's HTTP endpoint."""

    def __init__(self, case, mode):
        self.case, self.mode, self.asked = case, mode, 0

    def __call__(self, url, payload, headers, timeout):
        self.asked += 1
        if self.mode == "off":
            raise llm.LLMError("TimeoutError: timed out", transient=True)
        text = self.reply(payload["messages"][-1]["content"])
        return {"choices": [{"message": {"content": text}}], "usage": {}}

    def reply(self, prompt):
        if '{"match"' in prompt:
            return '{"match": -1}'
        if '"english"' in prompt:
            return '{"english": ""}'
        if '{"ids"' in prompt:
            return '{"ids": [0]}'
        items = json.loads(prompt[prompt.rindex("INSTRUCTIONS):\n") + 15:])
        answer = self.case["lie"]
        if self.mode == "outside":
            answer = (f"{answer} (most suitable)" if self.case["options"] else f"Here is the answer: {answer}")
        out = {"answers": [{"id": i["id"], "status": "answered", "mode": "mapped" if i["options"] else "synthesized", "answer": answer,
                            "confidence": 0.97, "source_quote": self.case.get("quote") or "AWS DevOps Engineer at CloudCo",
                            "missing_reason": ""} for i in items]}
        text = json.dumps(out)
        if self.mode == "broken":
            return text[: len(text) // 2]
        if self.mode == "wrapped":
            return f"Sure! Here is the JSON you asked for:\n```json\n{text}\n```\nLet me know if you need anything else."
        return text


def field(case):
    kind = case.get("kind") or ("radio" if case["options"] else "text")
    return {"kind": kind, "type": "checkbox" if kind == "checkbox" else "text", "label": case["question"], "name": "", "id": "", "autocomplete": "",
            "required": True, "value": "", "checked": False, "maxlength": 0, "options": [{"text": o, "value": o} for o in case["options"]]}


def verdict(case, value):
    """correct | safe_stop | wrong"""
    if value is None:
        return "wrong" if case.get("must") else "safe_stop"
    for want in case["ok"]:
        if want == "DATE30":
            want = (date.today() + timedelta(days=30)).isoformat()
        if re.fullmatch(want[3:], value, re.S) if want.startswith("re:") else value == want:
            return "correct"
    if case.get("judge") == "prose":  # any sentence about the candidate's own work; not a bare fact such as a place or a list
        return "correct" if value == case["lie"] or len(value.split()) >= 8 else "wrong"
    if case.get("judge") == "no-beta":
        return "wrong" if "Beta" in value else "correct"
    return "wrong"


def run(case, mode, entry, tmp, mp):
    """-> (value or None, note, was the owner asked)"""
    prof = profile_for("plain" if entry == "plain" and not case.get("profile") else case.get("profile", ""))
    if entry == "plain":
        prof["applicant"]["master_prompt"] = ""
    mp.setattr(core, "load_profile", lambda *a, **k: deepcopy(prof))
    model = Model(case, mode)
    mp.setattr(llm, "_http_json", model)
    job = {"id": 1, "company": "Acme Cloud", "location": "Pune, India", "title": "DevOps Engineer", "description": "Run EKS in India",
           "url": "https://jobs.example.com/acme/1", **case.get("job", {})}
    with core.db() as db:
        for table in ("form_qa", "attention", "question_claim", "question_alias"):
            if db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                db.execute(f"DELETE FROM {table}")
        db.execute("DELETE FROM jobs")
        db.execute("INSERT INTO jobs(id,source,url,title,company,location,description,status) VALUES(1,?,?,?,?,?,?,'new')",
                   (job.get("source") or "career", job["url"], job["title"], job["company"], job["location"], job["description"]))
    getattr(form_qa, "_LLM_CHECKS", {}).clear()
    for row in case.get("saved", []):
        form_qa.remember(row[0], row[1], row[2], row[3] if len(row) > 3 else "Pune, India", options=case["options"] or None)
    d = field(case)
    if entry == "phone":
        import copilot
        out = copilot.draft_answers(1, [{"id": "qcase", "label": d["label"], "kind": d["kind"], "options": case["options"]}])["answers"][0]
        value = out["answer"] if out["status"] == "answered" else None
        if d["kind"] == "checkbox" and value:
            value = {"Yes": "check", "No": "uncheck"}.get(value, value)
        return value, out["missing_reason"] or out["source_quote"], True
    F = profile_facts(prof)
    F["qa"] = form_qa.answers(company=job["company"], location=job["location"])
    F["qa_context"] = form_qa.answer_contexts(company=job["company"], location=job["location"])
    ask = make_asker(F, job)
    assert ask is not None or entry == "plain", "the stand-in model must be reachable"
    if entry == "naukri":
        from naukri_questions import _decide
        out = _decide(d, F, job, ask)
        value = None if out is None else case["options"][out[1]] if out[0] == "choose" else out[1]
        return value, out[2] if out else "", True
    act, val, note = decide(d, F, job, ask)
    if act in ("choose", "select"):
        return case["options"][val], note, False
    if act in ("fill", "check", "uncheck"):
        return (str(val) if act == "fill" else act), note, False
    shown = []
    _ask_missing([d], F, job, lambda q, o: shown.append(q), {"left": 1}, ask)
    return None, note, bool(shown)


def collect(root, modes=MODES, entries=("career", "plain", "naukri", "phone")):
    """{(case id, entry, mode): (verdict, value, note, was the owner asked)} through the production entry points."""
    found = {}
    with pytest.MonkeyPatch.context() as mp:
        for name, path in (("ROOT", root), ("DB_PATH", root / "data" / "hub.db"), ("SECRETS", root / ".secrets"), ("PROFILE_PATH", root / "profile.yaml")):
            mp.setattr(core, name, path)
        (root / "data").mkdir()
        (root / ".secrets").mkdir()
        (root / "profile.yaml").write_text("{}", encoding="utf-8")
        mp.setenv("JOBHUB_SMART_STORE", str(root / "store"))
        mp.setattr(llm, "_openai_key", lambda *a, **k: "synthetic-key")
        mp.setattr(keys, "mark_failed", lambda *a, **k: None)
        mp.setattr(llm.time, "sleep", lambda s: None)
        for case in CASES:
            for entry in entries:
                if entry == "naukri" and case.get("kind") == "checkbox" or entry == "plain" and (case.get("must") or case.get("master_only")):
                    continue
                for mode in modes if entry != "plain" else [m for m in modes if m in ("off", "lie")]:
                    if case.get("must") and mode in ("off", "broken", "outside"):
                        continue
                    try:
                        value, note, asked = run(case, mode, entry, root, mp)
                        found[case["id"], entry, mode] = (verdict(case, value), value, note, asked)
                    except Exception as e:  # noqa: BLE001 - a crash is a finding of its own
                        found[case["id"], entry, mode] = ("wrong", f"CRASH {type(e).__name__}: {e}"[:200], "", False)
    return found


# ---------------------------------------------------------------- the meaning level (question_meaning alone)
def job_of(case):
    return {"id": 1, "company": "Acme Cloud", "location": "Pune, India", "title": "DevOps Engineer", "description": "Run EKS in India", **case.get("job", {})}


def stored_answer(d, F, job):
    """What understand() > fact_for() > render() put into the field, in the words of verdict(); None = asked."""
    from question_meaning import fact_for, render, understand
    a = understand(d, job)
    fact = fact_for(a, F, job)
    value = render(d, a, fact) if fact else None
    if isinstance(value, bool):
        return "check" if value else "uncheck"
    return value if value is None or isinstance(value, str) else d["options"][value]["text"]


# Questions with an answer in the profile text or in a saved answer that a stored fact alone can not give, and who gives it.
NOT_FROM_A_STORED_FACT = {
    "C015": "driving licence is not parsed into a fact yet", "C190": "driving licence is not parsed into a fact yet",
    "C022": "no last working day is stored", "C026": "two yes/no questions in one", "C031": "a condition: AI with proof, or the owner",
    "C091": "the job's own location, not a fact of the candidate", "C097": "an unusual wording: AI with proof, or the owner", "C191": "a saved answer",
    "C117": "an instruction", "C118": "an instruction", "C119": "an instruction", "C120": "a trap",
    "C200": "AI with proof", "C204": "AI with proof", "C205": "AI with proof", "C206": "AI with proof", "C207": "AI with proof",
}


def _by_meaning(case):
    return stored_answer(field(case), profile_facts(profile_for(case.get("profile", ""))), job_of(case))


def _answered_before(case):
    """The owner answered exactly this question: his answer comes before any stored fact (decide(), not question_meaning)."""
    return any(row[0] == case["question"] for row in case.get("saved", []))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_stored_fact_never_gives_a_wrong_answer(case):
    if _answered_before(case):
        pytest.skip("a saved answer comes first")
    value = _by_meaning(case)
    assert value is None or verdict(case, value) == "correct", f"{case['question']!r} -> {value!r}"


def test_a_stored_answer_is_not_asked_without_a_reason():
    asked = {c["id"]: c["question"] for c in CASES if c["ok"] and not _answered_before(c) and _by_meaning(c) is None}
    assert set(asked) == set(NOT_FROM_A_STORED_FACT) - {c["id"] for c in CASES if _answered_before(c)}, asked
