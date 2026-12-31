import pytest
import yaml

import core
import form_qa
import smart_memory
from career_apply_decide import decide, decide_question
from naukri_questions import _decide as naukri_decide


def field(question, options=(), kind=None):
    return {"label": question, "kind": kind or ("radio" if options else "text"), "required": True,
            "options": [{"text": x, "value": x} for x in options]}


@pytest.fixture
def memory(tmp_path, monkeypatch):
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump({"smart_answers": {"enabled": True}}), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    indexed = {}
    searches = []

    def index(qkey, question, answer, scope, profile=None):
        indexed[qkey] = {"score": .97, "metadata": dict(qkey=qkey, question=question, answer=answer, scope=scope)}

    def search(question, company_scope="", min_score=.86, limit=5, profile=None):
        searches.append(question)
        return list(indexed.values())

    monkeypatch.setattr(smart_memory, "index_answer", index)
    monkeypatch.setattr(smart_memory, "search_similar", search)
    return indexed, searches


@pytest.mark.parametrize("question", [
    "Are you legally authorized to work in Japan?", "Do you need a visa?",
    "Will you require sponsorship?", "Do you consent to background checks?",
    "What is your current salary?", "Minimum compensation required",
    "Have you previously worked for us?", "Gender", "Race", "Disability", "Veteran status",
    "Are you at least 18 years old?", "Do you acknowledge this policy?",
])
def test_semantic_blocks_sensitive_categories(memory, question, monkeypatch):
    _, searches = memory
    assert not form_qa.is_semantic_eligible(question)
    monkeypatch.setattr(form_qa, "semantic_match", lambda *a, **kw: pytest.fail("sensitive field searched"))
    assert decide(field(question, ("Yes", "No")), {}, {}, ask=lambda *a: None)[0] == "unresolved"
    assert searches == []


def test_sensitive_work_authorization_callback_runs_once_without_semantic_match(memory, monkeypatch):
    # This legal wording is caught by the semantic guard but has no deterministic intent.
    question = "Do you have authorization to accept employment in Japan?"
    assert not form_qa.is_semantic_eligible(question)
    monkeypatch.setattr(form_qa, "semantic_match", lambda *a, **kw: pytest.fail("sensitive field searched"))
    calls = []

    def ask(*args):
        calls.append(args)
        return "Yes"

    assert decide(field(question, ("Yes", "No")), {}, {}, ask=ask) == ("choose", 0, "llm")
    assert calls == [(question, ["Yes", "No"], "radio")]
    assert memory[1] == []


def test_unresolved_work_authorization_asks_owner_once_without_semantic_match(memory, monkeypatch):
    from career_apply_decide import _ask_missing

    question = "Are you legally authorized to work in Japan?"
    d = field(question, ("Yes", "No"))
    f, job, calls = {}, {"company": "Example"}, []
    monkeypatch.setattr(form_qa, "semantic_match", lambda *a, **kw: pytest.fail("sensitive field searched"))
    assert decide(d, f, job)[0] == "unresolved"

    def ask_user(*args):
        calls.append(args)
        return "Yes"

    assert _ask_missing([d], f, job, ask_user, {"left": 1}) == 1
    assert calls == [(question, ["Yes", "No"])]
    assert decide(d, f, job) == ("choose", 0, "saved answer")
    assert memory[1] == []


@pytest.mark.parametrize("query,candidate,qs,cs", [
    ("3 years Python", "5 years Python", "", ""),
    ("3 years Python", "3 years Java", "", ""),
    ("Years of experience with Python", "Years of experience with Java", "", ""),
    ("Japanese proficiency level", "French proficiency level", "", ""),
    ("Experience in Japan", "Experience in Canada", "", ""),
    ("Highest degree", "Highest education qualification", "acme", "beta"),
])
def test_semantic_blocks_country_language_skill_number_company_mismatches(query, candidate, qs, cs):
    assert not form_qa.guards_pass(query, candidate, qs, cs)


def test_semantic_reuses_eligible_paraphrase_with_attribution(memory):
    previous = "Highest education qualification"
    question = "What is your highest degree?"
    form_qa.remember(previous, "Bachelor's", "Acme")
    options = ("Diploma", "Bachelor's", "Master's")
    assert decide(field(question, options), {}, {"company": "Beta"}) == (
        "choose", 1, f"saved answer (from: {previous})")
    assert naukri_decide(field(question, options), {}, {"company": "Beta"}, None) == (
        "choose", 1, f"saved answer (from: {previous})")
    assert decide(field(question, ("Diploma", "Master's")), {}, {})[0] == "unresolved"


def test_exact_and_profile_facts_have_priority(memory):
    question = "What is your highest degree?"
    form_qa.remember("Highest education qualification", "Bachelor's")
    assert decide(field(question), {"qa": {form_qa.answer_key(question): "Diploma"}}, {}) == (
        "fill", "Diploma", "saved answer")
    assert decide(field(question), {"degree_level": "Master's"}, {})[:2] == ("fill", "Master's")
    assert memory[1] == []


def test_index_updates_on_edit_and_stale_hits_cannot_supply_answers(memory):
    indexed, _ = memory
    form_qa.remember("Highest education qualification", "Bachelor's")
    row = form_qa.all_questions()[0]
    old = indexed[row["qkey"]]
    assert form_qa.save_answer(row["id"], "Master's")
    assert indexed[row["qkey"]]["metadata"]["answer"] == "Master's"
    indexed[row["qkey"]] = old
    assert decide(field("What is your highest degree?"), {}, {})[:2] == ("fill", "Master's")
    with core.db() as c:
        c.execute("DELETE FROM form_qa WHERE id=?", (row["id"],))
    assert decide(field("What is your highest degree?"), {}, {})[0] == "unresolved"


def test_partial_authorization_map_keeps_legacy_country_rule(memory):
    f = {"work_auth": {"Japan": "Yes", "Canada": "No"}}
    # changed on purpose (contract 10.3): "No" for a country the profile does not name needs the owner's rule
    assert decide_question("Authorized to work in Germany?", ["Yes", "No"], f) is None
    f["answer_rules"] = {"sponsorship_needed_outside_authorized_countries": True}
    assert decide_question("Authorized to work in Canada?", ["Yes", "No"], f) == "No"
    assert decide_question("Authorized to work in Japan?", ["Yes", "No"], f) == "Yes"
    assert decide_question("Authorized to work in Germany?", ["Yes", "No"], f) == "No"
    assert decide_question("Authorized to work in Japan and Germany?", ["Yes", "No"], f) == "No"
    assert memory[1] == []


def test_semantic_config_switch_and_failure_fall_back(memory, monkeypatch):
    # Only the index can link these two; "highest degree" wordings are one known form and need no index.
    form_qa.remember("Preferred code editor", "Vim")
    monkeypatch.setattr(core, "load_profile", lambda: {"smart_answers": {"enabled": False}})
    assert decide(field("Which code editor do you use at work?"), {}, {})[0] == "unresolved"
    assert memory[1] == []
    monkeypatch.setattr(core, "load_profile", lambda: {"smart_answers": {"enabled": True}})
    def unavailable(*args, **kwargs):
        raise RuntimeError("index unavailable")
    monkeypatch.setattr(smart_memory, "search_similar", unavailable)
    assert decide(field("Which code editor do you use at work?"), {}, {})[0] == "unresolved"


def test_sensitive_exact_answer_is_still_reused(memory):
    question = "Will you require visa sponsorship?"
    assert decide(field(question, ("Yes", "No")), {"qa": {form_qa.answer_key(question): "No"}}, {})[:2] == ("choose", 1)
    assert memory[1] == []


def test_promoted_language_level_resolves_common_question_without_memory(memory):
    from career_apply_fields import facts
    form_qa.remember("Japanese proficiency level", "Fluent", "Acme")
    f = facts(core.load_profile())
    assert decide(field("What is your Japanese proficiency level?", ("Basic", "Fluent", "Native")), f,
                  {"company": "Beta"}) == ("choose", 1, "language_skill")
    assert memory[1] == []


def test_a_visa_he_holds_is_not_read_from_his_sponsorship_answer(memory):
    # changed on purpose: "needs no sponsorship" says nothing about a visa he may hold; the old "No" was a guess
    assert decide(field("Do you currently hold a valid visa?", ("Yes", "No")), {"sponsorship": "No"}, {},
                  ask=lambda *a: None)[0] == "unresolved"


@pytest.mark.parametrize("asked,saved", [
    ("What English proficiency level do your team members have?", "What is your English proficiency level?"), ("English test score", "What is your English proficiency level?"),
    ("Does any member of your household hold a valid driving licence?", "Do you have a valid driving licence?"), ("What was your graduation CGPA?", "What was your graduation percentage?"),
    ("What was your post graduation percentage?", "What was your graduation percentage?"), ("Graduation rank", "What was your graduation percentage?"),
    ("Can you stand for long hours?", "Can you sit for long hours?"), ("Do you have access to a car?", "Do you own a car?")])
def test_a_model_that_says_same_is_not_believed_when_a_word_is_left_over(monkeypatch, asked, saved):
    monkeypatch.setattr(form_qa, "_model_picks", lambda q, rows, *a, **k: 0 if rows else None)
    form_qa.remember(saved, "Yes", "Acme Sample", "Pune, India")
    assert form_qa.semantic_match(asked, "Acme Sample", [], "text", "", "Pune, India", allow_model=True) is None
    assert form_qa._model_may_not(form_qa._plain_question(asked), form_qa._plain_question(saved), asked, saved)


@pytest.mark.parametrize("asked,saved", [("Is Ansible a tool you have worked with?", "Do you have experience with Ansible?"), ("Do you smoke cigarettes?", "Do you smoke?"),
                                         ("Which blood group do you belong to?", "What is your blood group?"), ("Percentage scored in graduation", "What was your graduation percentage?")])
def test_a_model_may_still_confirm_other_words_for_the_same_thing(asked, saved):
    assert not form_qa._model_may_not(form_qa._plain_question(asked), form_qa._plain_question(saved), asked, saved)


@pytest.mark.parametrize("question,everywhere", [("Are you willing to work night shifts?", True), ("Who is your current employer?", True), ("Reason for job change", True), ("What are your hobbies?", True),
                                                 ("Are you willing to work night shifts for this role?", False), ("May we contact your current employer?", False), ("Why do you want to work for us?", False),
                                                 ("Are you willing to travel for work to our US office?", False), ("Would you like to lead a team here?", False)])
def test_a_question_about_him_is_reused_and_one_about_the_employer_is_not(question, everywhere):
    assert form_qa.is_portable(question) is everywhere
