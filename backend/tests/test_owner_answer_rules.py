"""How the owner wants to be answered where a fact alone does not decide: stored in the profile, changed through the
profile API, missing means ask. Synthetic people only."""
import copy

import pytest
import yaml
from fastapi.testclient import TestClient

import api
import core
import master_profile_facts as facts
import profile_promote
import question_meaning as qm

RULES = facts.answer_rule_names()
ASHA = {"title": "DevOps Engineer", "years": 3, "relocate": True, "country": "India", "work_auth": "Authorized to work in India", "notice_days": 45}
JONAS = {"title": "Nurse", "years": 6, "relocate": True, "country": "Germany", "work_auth": {"Germany": "Yes"}, "notice_days": 45}
YN = ("Yes", "No")


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "profile.yaml"
    data = yaml.safe_load(core.ROOT.joinpath("profile.example.yaml").read_text(encoding="utf-8"))
    data.pop("answer_rules", None)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setenv("JOBHUB_PROFILE", str(path))
    return lambda: yaml.safe_load(path.read_text(encoding="utf-8"))


def answer(label, person, rules, options=(), **job):
    asked = qm.understand({"label": label, "options": [{"text": o} for o in options]}, job)
    fact = qm.fact_for(asked, {**person, "answer_rules": facts.answer_rules({"answer_rules": rules})}, job)
    if fact is None:
        return None
    said = qm.render({"label": label, "kind": "radio" if options else "text", "options": [{"text": o} for o in options]}, asked, fact)
    return options[said] if options and said is not None else said


def test_a_profile_without_the_setting_means_ask(profile):
    assert facts.answer_rules(profile()) == facts.answer_rules({}) == facts.answer_rules({"answer_rules": "yes"}) == {}
    assert facts.answer_rules({"answer_rules": {RULES[0]: None, RULES[1]: "perhaps", RULES[2]: "", RULES[3]: "yes", "replace_old_resume": False, "other": True}}) == {
        RULES[3]: True, "replace_old_resume": False}


@pytest.mark.parametrize("person, role, abroad", [(ASHA, "DevOps Engineer", "Germany"), (JONAS, "Nurse", "India")])
def test_each_decision_and_its_opposite(person, role, abroad):
    longer = ("15 days", "30 days", "60 days", "90 days")
    cases = [(RULES[0], "How many years of relevant experience do you have?", (), {"title": role}, "3" if person is ASHA else "6"),
             (RULES[1], "Are you willing to relocate if relocation costs are not paid?", YN, {}, "Yes"),
             (RULES[2], f"Will you require visa sponsorship to work in {abroad}?", YN, {}, "Yes"),
             (RULES[3], "What is your notice period?", longer, {}, "60 days")]
    for rule, label, options, job, expected in cases:
        assert answer(label, person, {rule: True}, options, **job) == expected, label
        assert answer(label, person, {rule: False}, options, **job) is None, label
        assert answer(label, person, {}, options, **job) is None, label


def test_the_profile_api_reads_and_changes_them(profile, monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "synthetic-" * 5)
    client = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "synthetic-" * 5})
    assert client.patch("/api/v1/profile", json={"answer_rules": {RULES[0]: True, "replace_old_resume": True}}).status_code == 200
    assert client.patch("/api/v1/profile", json={"answer_rules": {RULES[0]: False}}).status_code == 200
    seen = client.get("/api/v1/profile").json()["profile"]
    assert facts.answer_rules(seen) == facts.answer_rules(profile()) == {RULES[0]: False, "replace_old_resume": True}
    client.patch("/api/v1/profile", json={"answer_rules": {"replace_old_resume": None}})
    assert facts.answer_rules(profile()) == {RULES[0]: False}


def test_the_owner_decisions_are_written_once_and_never_over_a_later_change(profile):
    before = copy.deepcopy(profile())
    profile_promote.save_answer_rules({RULES[1]: False})
    assert profile_promote.save_owner_decisions() == {**dict.fromkeys(RULES[:5], True), RULES[1]: False}
    after = profile()
    assert after.pop("answer_rules") and after == before  # nothing else in the profile changed
    assert profile_promote.save_answer_rules({RULES[0]: None}) == {**dict.fromkeys(RULES[2:5], True), RULES[1]: False}


def test_only_known_rules_with_a_clear_value_are_stored(profile):
    for wrong in ({"answer_everything_yes": True}, {RULES[0]: "yes"}, {RULES[0]: 1}):
        with pytest.raises(ValueError):
            profile_promote.save_answer_rules(wrong)
    assert "answer_rules" not in profile()


def test_no_program_writes_the_owner_decisions_by_itself():
    users = [p.name for p in core.ROOT.joinpath("hub").rglob("*.py") if "save_owner_decisions" in p.read_text(encoding="utf-8")]
    assert users == ["profile_promote.py"]


@pytest.mark.parametrize("line, fact, value", [
    ("Driving licence: Yes", "driving_licence", True), ("Valid driver's license: No", "driving_licence", False), ("- Drivers license: yes", "driving_licence", True),
    ("Nationality: Indian", "nationality", "Indian"), ("Specialization: Information Technology", "branch", "Information Technology")])
def test_a_profile_line_becomes_a_usable_fact(line, fact, value):
    assert facts.parse_master_facts(line)[0] == {fact: value}


@pytest.mark.parametrize("line", ["Forklift licence: Yes", "Two wheeler licence: Yes", "Driving licence: expired", "Driving licence number: AB12", "Driving licence"])
def test_another_licence_is_no_driving_licence(line):
    assert "driving_licence" not in facts.parse_master_facts(line)[0]


def test_two_lines_that_disagree_give_no_fact():
    assert facts.parse_master_facts("Driving licence: Yes\nValid driving license: No")[0]["driving_licence"] is None


def test_the_app_drafts_follow_the_stored_rules_and_facts(profile, monkeypatch):
    import llm
    import master_profile_qa
    monkeypatch.setattr(llm, "available", lambda *a: (False, "off"))
    data = {"applicant": {"name": "Asha Rao", "experience_years": 3, "master_prompt": "Driving licence: Yes"}, "experience": {"current_title": "DevOps Engineer"}}
    job = {"company": "Acme", "title": "DevOps Engineer", "location": "Pune, India"}

    def said(question, options=(), **more):
        found, = master_profile_qa.answer_questions([{"question": question, "kind": "radio" if options else "text", "options": list(options)}], profile={**data, **more}, job=job)
        return found["answer"]
    relevant = "How many years of relevant work experience do you have?"
    assert not said(relevant) and not said(relevant, answer_rules={RULES[0]: False}) and said(relevant, answer_rules={RULES[0]: True}) == "3"
    assert said("Do you have a driving licence?", YN) == "Yes" and not said("Driving licence number")
