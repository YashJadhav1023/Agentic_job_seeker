"""Guided questions for a new user: what is missing, a preview of the changes, and saving after his review. Invented people only."""
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core
import guided_questions as guided
from career_apply_fields import facts

ANSWERS = {
    "name": "Sam Moor", "email": "sam.moor@example.org", "phone": "+49 151 0000000", "city": "Leipzig", "state": "Saxony", "country": "Germany", "postal_code": "04109",
    "linkedin": "https://www.linkedin.com/in/sam-moor-example", "currently_employed": "yes", "title": "Baker", "company": "Crumb Example Bakery", "years": 4.5, "degree_level": "Diploma",
    "degree": "Diploma in Baking", "university": "Example Trade School", "grad_year": 2019, "notice_days": 30, "work_mode": "onsite", "relocate": "no", "willing_to_travel_percent": 10,
    "work_auth": "yes", "sponsorship": "no", "expected_ctc": {"amount": "42,000", "currency": "EUR", "period": "year", "basis": "gross"},
    "current_ctc": {"amount": 3200, "currency": "EUR", "period": "month", "basis": "gross"}, "adult": "yes", "has_valid_passport": "yes", "driving_licence": "no",
    "languages": ["German - native", "English - B2"], "answer_rules.relatives_at_company": "no", "answer_rules.fixed_term_contract": "ask", "answer_rules.interview_on_working_days": "yes",
}


@pytest.fixture
def profile_file(tmp_path, monkeypatch):
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump({"applicant": {"master_prompt": "## About me\nI bake sourdough bread.\nNotice period: ask me later"}, "search": {"skills": ["Baking", "Excel"]}}), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    return path


def keys(listed):
    return [q["key"] for q in listed["questions"]]


def test_a_new_user_is_asked_short_questions_with_a_type():
    listed = guided.questions({})
    assert not listed["done"] and {"name", "years", "notice_days", "expected_ctc", "answer_rules.relatives_at_company"} <= set(keys(listed))
    assert "work_auth" not in keys(listed)  # the country is asked first
    for q in listed["questions"]:
        assert len(q["question"]) <= 120 and q["question"].rstrip().endswith(("?", ".", "fluent")) and q["type"] in ("text", "email", "phone", "url", "number", "yes_no", "yes_no_ask", "choice", "money", "list")
        assert bool(q["options"]) == (q["type"] in ("yes_no", "yes_no_ask", "choice"))


def test_only_missing_facts_are_asked():
    from ai_proof_people import MASTER
    listed = keys(guided.questions({"applicant": {"master_prompt": MASTER + "\nRelatives at the employer: No\nOther job offers: ask me"}}))
    assert not {"name", "email", "city", "country", "relocate", "work_mode", "languages", "answer_rules.relatives_at_company", "answer_rules.other_job_offers"} & set(listed)
    assert {"work_auth", "sponsorship", "notice_days", "skill_years.prometheus"} <= set(listed)


def test_every_answer_is_read_back_from_the_profile_and_from_the_master_prompt_alone(profile_file):
    before = profile_file.read_text(encoding="utf-8")
    shown = guided.preview(core.load_profile(), {**ANSWERS, "skill_years.excel": 2})
    assert profile_file.read_text(encoding="utf-8") == before and shown["saved"] is False  # nothing is stored by looking
    assert len(shown["changes"]) == len(ANSWERS) + 1 and "I bake sourdough bread." in shown["master_prompt"] and "ask me later" not in shown["master_prompt"]
    left = guided.save({**ANSWERS, "skill_years.excel": 2}, shown["review"])
    assert left["saved"] and left["done"] and not set(keys(left)) & set(ANSWERS)
    stored = core.load_profile()
    assert stored["applicant"]["master_prompt"] == shown["master_prompt"]
    for F in (facts(stored), facts({"applicant": {"master_prompt": shown["master_prompt"]}})):
        assert (F["name"], F["city"], F["country"], F["title"], F["company"], F["degree_level"], F["work_mode"].replace("-", "")) == ("Sam Moor", "Leipzig", "Germany", "Baker", "Crumb Example Bakery", "Diploma", "onsite")
        assert (float(F["years"]), int(F["notice_days"]), int(F["willing_to_travel_percent"]), int(F["grad_year"])) == (4.5, 30, 10, 2019)
        assert str(F["relocate"]) == "False" and F["sponsorship"] is False and F["adult"] is True and F["driving_licence"] is False and F["currently_employed"] is True
        assert F["work_auth"] in (True, {"germany": True}) and F["languages"] == ANSWERS["languages"] and F["skill_years"] == {"excel": 2}
        assert F["pay"]["expected"]["text"] == "EUR 42000 gross per year" and F["pay"]["current"]["period"] == "month" and not F["expected_ctc"]
        assert F["answer_rules"] == {"relatives_at_company": False, "interview_on_working_days": True}


def test_rupees_a_year_go_into_the_profile(profile_file):
    answers = {"expected_ctc": {"amount": 900000, "currency": "INR", "period": "year"}}
    guided.save(answers, guided.preview(core.load_profile(), answers)["review"])
    assert core.load_profile()["compensation"]["expected_ctc_inr"] == 900000


def test_nothing_is_saved_that_was_not_shown(profile_file):
    answers = {"notice_days": 30}
    code = guided.preview(core.load_profile(), answers)["review"]
    for other in ({"notice_days": 60}, {**answers, "years": 3}):
        with pytest.raises(guided.NotReviewed):
            guided.save(other, code)
    profile = core.load_profile()
    profile["applicant"]["name"] = "Somebody New"
    profile_file.write_text(yaml.safe_dump(profile), encoding="utf-8")
    with pytest.raises(guided.NotReviewed):
        guided.save(answers, code)
    assert "compensation" not in core.load_profile()


@pytest.mark.parametrize("key, value", [
    ("years", "many"), ("years", 60), ("years", True), ("notice_days", 1.5), ("notice_days", 200), ("work_mode", "moon"), ("relocate", "maybe"), ("email", "sam at example"), ("phone", "none"),
    ("name", ""), ("name", "Sam\n## New section"[:3] + "|x"), ("languages", "German"), ("languages", ["German, English"]), ("expected_ctc", 5), ("expected_ctc", {"amount": 5, "currency": "EUR"}),
    ("expected_ctc", {"amount": 5, "currency": "XYZ", "period": "year"}), ("expected_ctc", {"amount": "-5", "currency": "EUR", "period": "year"}), ("work_auth", "yes"), ("not_a_question", "x"), ("answer_rules.relatives_at_company", None)])
def test_an_answer_that_does_not_fit_is_refused(key, value):
    with pytest.raises(ValueError):
        guided.preview({}, {key: value})


def test_a_line_break_can_not_smuggle_a_second_line_in():
    shown = guided.preview({}, {"name": "Sam\nExpected salary: EUR 1 per year"})
    assert shown["changes"][0]["line"] == "Full name: Sam Expected salary: EUR 1 per year" and "pay" not in facts({"applicant": {"master_prompt": shown["master_prompt"]}})


def test_the_routes(profile_file):
    app = FastAPI()
    guided.routes(app, [])
    client, url = TestClient(app), "/api/v1/profile/guided-questions"
    assert "years" in keys(client.get(url).json())
    assert client.post(url + "/preview", json={"answers": {"years": "x"}}).status_code == 422 and client.post(url + "/preview", json={}).status_code == 422
    shown = client.post(url + "/preview", json={"answers": {"years": 3}}).json()
    assert client.post(url + "/save", json={"answers": {"years": 3}, "review": "old"}).status_code == 409
    assert client.post(url + "/save", json={"answers": {"years": 3}, "review": shown["review"]}).json()["saved"] is True
    assert core.load_profile()["applicant"]["experience_years"] == 3
