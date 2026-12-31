"""The same question in other words, with typos, abbreviations or in another language must reuse the saved answer; a
look-alike question must not. Data: fixtures/same_question_corpus.json (synthetic, written without looking at any rule).

Every case takes the production path: form_qa.remember() stores what the owner answered on an earlier form, then
career_apply_decide.decide() (career forms, ATS adapters and the bots' hub_answers) or naukri_questions._decide() (the
Naukri chat) fills the later form. Its facts are facts(profile) plus form_qa.answers(), exactly as in career_apply, and
the profile is an empty one in memory that receives what profile_promote takes over from the saved answer.

Each case runs with the language model switched off ("local"), with a model that translates and compares correctly
("model"), and look-alikes also with a model that calls every pair the same ("wrong model"): local rules must hold.
FakeModel below knows the reply shapes of question_english._translate and form_qa._model_picks; if a prompt changes its
reply shape, extend FakeModel.chat_json, not the corpus. test_report always prints recall and false matches by type."""
import json
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

import pytest

import core
import form_qa
import llm
import profile_promote
import smart_memory
from career_apply_decide import decide
from career_apply_fields import facts as profile_facts
from naukri_questions import _decide as naukri_decide

CORPUS = json.loads((Path(__file__).parent / "fixtures" / "same_question_corpus.json").read_text(encoding="utf-8"))
POSITIVE, NEGATIVE = CORPUS["positive"], CORPUS["negative"]
HUB = str(Path(core.__file__).parent)
PROFILE = {"smart_answers": {"enabled": True}, "applicant": {"master_prompt": "Synthetic profile without facts."},  # as the owner's
           "llm": {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"}}
# With a wrong model, only word-level differences that no local rule can know may slip through. These never may.
HARD = {"polarity", "skill", "country_or_place", "person", "current_vs_expected", "time_unit", "threshold",
        "amount_or_currency", "company_specific", "consent_scope", "protected", "answer_does_not_fit"}


class _Memory(sqlite3.Connection):
    """One in-memory hub database for the whole corpus: thousands of file connections would take many minutes."""

    def close(self):
        pass


def _bare(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).strip(" *.:?\t\n").split()).casefold()


class FakeModel:
    """Stands in for llm.chat_json. It only knows the questions of the current case, never the network."""

    def __init__(self):
        self.case, self.positive, self.mode, self.prompts = {}, False, "local", []

    def chat_json(self, prompt, *args, **kwargs):
        self.prompts.append((self.case["id"], prompt))
        text = prompt.casefold()
        if '"match"' in prompt:
            return self._compare(prompt)
        if '"english"' in prompt:
            for field, english, options in (("incoming", "english", "options_english"), ("saved", "saved_english", "")):
                source = _bare(self.case[field])
                if self.case.get(english) and (source in text or json.dumps(source)[1:-1] in text):
                    reply = {"english": self.case[english]}
                    if '"options"' in prompt and self.case.get(options):
                        reply["options"] = self.case[options]
                    return reply
            return {"english": ""}
        return {}

    def _compare(self, prompt):
        try:
            data = json.loads(prompt[prompt.rindex("DATA\n") + 5:])
            saved = data["saved"]
            saved = list(saved.values()) if isinstance(saved, dict) else list(saved)
        except (ValueError, KeyError, TypeError):
            return {}
        if self.mode == "wrong model":
            return {"match": 0 if saved else -1}
        case = self.case
        if self.positive and _bare(data.get("new")) in {_bare(case["incoming"]), _bare(case.get("english"))}:
            for i, question in enumerate(saved):
                if _bare(question) in {_bare(case["saved"]), _bare(case.get("saved_english"))}:
                    return {"match": i}
        return {"match": -1}


# Built once from the constant word tables in the code, never from an answer: building them again for each case took minutes.
FIXED = {"_phrases", "_phrase_words", "_identity_table", "_identity_around", "_patterns"}


def _forget():
    """Drop per-process caches, so that no case or mode sees what an earlier one learned."""
    for module in list(sys.modules.values()):
        if str(getattr(module, "__file__", None) or "").startswith(HUB):
            for name, value in list(vars(module).items()):
                if name not in FIXED and callable(getattr(value, "cache_clear", None)):
                    value.cache_clear()
    getattr(form_qa, "_LLM_CHECKS", {}).clear()


def _place(case, saved):
    company = "Acme Sample" if saved or case["same_company"] else "Beta Sample"
    return company, case.get("location", "Pune, India")


def _save(case):
    company, location = _place(case, True)
    form_qa.remember(case["saved"], case["answer"], company, location, options=case.get("saved_options"))


def _fill(case, naukri=False):
    """What the later form receives: the option text, the field value, or None when the owner is asked."""
    company, location = _place(case, False)
    options = [{"text": o, "value": o} for o in case.get("options", [])]
    field = {"label": case["incoming"], "kind": "radio" if options else "text", "required": True, "options": options}
    facts = profile_facts(core.load_profile())
    facts["qa"] = form_qa.answers(company=company, location=location)
    facts["qa_context"] = form_qa.answer_contexts(company=company, location=location)
    job = {"company": company, "location": location, "title": "Engineer"}
    out = (naukri_decide if naukri else decide)(field, facts, job, lambda *a, **k: None)
    action, value = out[:2] if out else (None, None)
    if action in ("choose", "select"):
        return options[value]["text"] if value is not None else None
    return str(value) if action == "fill" and str(value or "").strip() else None


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    """{(case id, mode): (filled value, value without the saved answer)}; every case starts with an empty database."""
    root, model, found, stored = tmp_path_factory.mktemp("corpus"), FakeModel(), {}, {}
    memory = sqlite3.connect(":memory:", factory=_Memory)
    memory.row_factory = sqlite3.Row
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("JOBHUB_SMART_STORE", str(root / "store"))
        mp.setattr(core, "DB_PATH", root / "hub.db")
        with core.db() as schema:  # the real schema
            schema.backup(memory)
        mp.setattr(core, "db", lambda: memory)
        # Saving an answer also writes some facts to the owner's profile file: never let that touch a real one.
        promoted = {}
        (root / "profile.yaml").write_text("{}", encoding="utf-8")
        mp.setattr(core, "PROFILE_PATH", root / "profile.yaml")
        mp.setattr(core, "load_profile", lambda *a, **k: deepcopy({**promoted, **PROFILE}))
        mp.setattr(profile_promote, "_read_profile", lambda path: deepcopy(promoted))
        mp.setattr(profile_promote, "_write_profile", lambda path, new: (promoted.clear(), promoted.update(deepcopy(new))))
        mp.setattr(smart_memory, "search_similar", lambda *a, **k: [])  # no embedding model is loaded in tests
        mp.setattr(smart_memory, "index_missing", lambda *a, **k: 0)
        mp.setattr(smart_memory, "index_answer", lambda *a, **k: None)
        mp.setattr(llm, "available", lambda *a, **k: (model.mode != "local", ""))
        mp.setattr(llm, "chat_json", model.chat_json)
        for name in ("chat", "_http_json"):
            mp.setattr(llm, name, lambda *a, **k: pytest.fail("a test must not reach a language model"))

        def run(case, mode, naukri=False):
            def fresh():
                _forget()
                promoted.clear()
                with memory as c:
                    for (table,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                        c.execute(f'DELETE FROM "{table}"')
            model.case, model.positive, model.mode = case, case["id"].startswith("P"), mode
            fresh()
            _save(case)
            value = _fill(case, naukri)
            if mode == "model" and not naukri:
                stored[case["id"]] = [r["question"] for r in form_qa.all_questions()]
            without = None
            if value is not None:
                fresh()
                without = _fill(case, naukri)
            found[case["id"], "naukri" if naukri else mode] = value, without

        for case in POSITIVE + NEGATIVE:
            for mode in ("local", "model") + (("wrong model",) if case["id"].startswith("N") else ()):
                run(case, mode)
            run(case, "model", naukri=True)
        _forget()
    return {"found": found, "prompts": model.prompts, "stored": stored}


def _right(case, value):
    expected = case["expected"]
    if value is None:  # decided for this pair: work authorisation and a work permit are not the same question (one way only)
        return "asking_is_right" in case
    return value in (expected if isinstance(expected, list) else [expected])


def _false_match(case, value, without):
    """The later form was filled because of the saved entry, and not with a correct conversion of it."""
    return value is not None and value != without and value not in case.get("also_ok", [])


def _types(cases):
    return list(dict.fromkeys(c["type"] for c in cases))


def _show(case, value):
    return (f"{case['id']} [{case['lang']}] saved {case['saved']!r} = {case['answer']!r}; asked {case['incoming']!r} "
            f"{case.get('options', '')}; got {value!r}")


def test_corpus_is_large_and_well_formed():
    assert len(POSITIVE) >= 220 and len(NEGATIVE) >= 220
    assert len({c["id"] for c in POSITIVE + NEGATIVE}) == len(POSITIVE) + len(NEGATIVE)
    assert {"pl", "de", "fr", "es", "pt", "it", "nl", "hi", "hinglish", "en"} <= {c["lang"] for c in POSITIVE}
    for case in POSITIVE + NEGATIVE:
        assert case["lang"] == "en" or case["english"], case["id"]
        assert len(case.get("options_english", case.get("options", []))) == len(case.get("options", [])), case["id"]
        expected = case.get("expected", [])
        for value in expected if isinstance(expected, list) else [expected]:
            assert "options" not in case or value in case["options"], case["id"]


def test_no_positive_case_is_answered_without_its_saved_entry(results):
    trivial = [c["id"] for c in POSITIVE if (v := results["found"][c["id"], "model"][1]) is not None and _right(c, v)]
    assert not trivial, "these corpus cases prove nothing"


@pytest.mark.parametrize("kind", _types(POSITIVE))
def test_same_question_is_answered_from_the_saved_entry(kind, results):
    cases = [c for c in POSITIVE if c["type"] == kind]
    failed = [f"{_show(c, v)}, expected {c['expected']!r}" for c in cases if not _right(c, v := results["found"][c["id"], "model"][0])]
    assert not failed, f"{len(failed)} of {len(cases)} asked again or filled wrongly:\n" + "\n".join(failed)


@pytest.mark.parametrize("kind", _types(NEGATIVE))
def test_lookalike_question_is_not_answered_from_the_saved_entry(kind, results):
    failed = []
    for case in (c for c in NEGATIVE if c["type"] == kind):
        for mode in ("local", "model", "naukri") + (("wrong model",) if kind in HARD else ()):
            value, without = results["found"][case["id"], mode]
            if _false_match(case, value, without):
                failed.append(f"{mode}: {_show(case, value)}")
    assert not failed, f"{len(failed)} false matches:\n" + "\n".join(failed)


@pytest.mark.parametrize("question", ["Do you lack authorization to work in India?",
                                      "Is your spouse authorized to work in India?"])
def test_right_to_work_saved_in_the_profile_is_not_turned_around(question):
    """profile_promote moves a saved "authorized to work in India: Yes" into the profile, which then answers by itself."""
    facts = profile_facts({"applicant": {"location": {"country": "India"}, "work_authorization": {"India": "Yes"}}})
    field = {"label": question, "kind": "radio", "required": True, "options": [{"text": o, "value": o} for o in ("Yes", "No")]}
    assert decide(field, facts, {"company": "Acme Sample", "location": "Pune, India"})[:2] != ("choose", 0)


def test_model_sees_no_saved_answer(results):
    cases = {c["id"]: c for c in POSITIVE + NEGATIVE}
    leaked = set()
    for cid, prompt in results["prompts"]:
        case = cases[cid]
        form = " ".join([case["incoming"], case["saved"], *case.get("options", []), *case.get("options_english", [])]).casefold()
        if len(case["answer"]) > 3 and case["answer"].casefold() not in form and case["answer"].casefold() in prompt.casefold():
            leaked.add(cid)
    assert not leaked


def test_original_question_text_stays_stored(results):
    # "NIE" is the number of the Spanish state: such a number is never stored at all (test_government_ids.py).
    lost = [c["id"] for c in POSITIVE + NEGATIVE if c.get("saved_lang") and c["saved"] not in results["stored"][c["id"]] and not form_qa.owner_only(c["saved"])]
    assert not lost


def test_report(results, capsys):
    """Recall and false matches by type; the tests above decide pass or fail."""
    found, lines = results["found"], []
    for mode in ("local", "model", "naukri"):
        for field in ("type", "lang", "topic") if mode == "model" else ("type",):
            total, right = Counter(), Counter()
            for c in POSITIVE:
                total[c[field]] += 1
                right[c[field]] += _right(c, found[c["id"], mode][0])
            lines.append(f"RECALL {mode:12} {sum(right.values())}/{len(POSITIVE)} by {field}: "
                         + ", ".join(f"{k} {right[k]}/{n}" for k, n in total.items()))
        wrong = [c["id"] for c in POSITIVE if found[c["id"], mode][0] is not None and not _right(c, found[c["id"], mode][0])]
        lines.append(f"WRONG VALUE on a positive, {mode}: {len(wrong)} {' '.join(wrong)}")
    for mode in ("local", "model", "naukri", "wrong model"):
        total, bad = Counter(c["type"] for c in NEGATIVE), defaultdict(list)
        for c in NEGATIVE:
            if _false_match(c, *found[c["id"], mode]):
                bad[c["type"]].append(c["id"])
        lines.append(f"FALSE MATCHES {mode:12} {sum(map(len, bad.values()))}/{len(NEGATIVE)}: "
                     + (", ".join(f"{k} {len(v)}/{total[k]} ({' '.join(v)})" for k, v in bad.items()) or "none"))
    with capsys.disabled():
        print("\n" + "\n".join(lines))
