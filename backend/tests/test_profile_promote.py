import pytest
import yaml

import core
import form_qa
import notify


@pytest.fixture
def saved_profile(tmp_path, monkeypatch):
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump({"applicant": {}, "compensation": {}, "screening": {},
                                    "smart_answers": {"enabled": False}}), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    monkeypatch.setattr(notify, "telegram", lambda *a, **kw: None)
    return path


def promote(question, answer, profile=None):
    from profile_promote import promote_to_profile
    return promote_to_profile(question, answer, profile)


def test_promote_work_auth_per_country_dict(saved_profile):
    assert promote("Authorized to work in Japan?", "No")
    assert promote("Are you legally authorized to work in Canada?", "Yes")
    assert core.load_profile()["applicant"]["work_authorization"] == {"Japan": "No", "Canada": "Yes"}
    profile = core.load_profile()
    profile["applicant"]["work_authorization"] = "Authorized to work in India, not in Japan"
    saved_profile.write_text(yaml.safe_dump(profile), encoding="utf-8")
    before = saved_profile.read_bytes()
    assert promote("Authorized to work in Japan?", "Yes") is None
    assert saved_profile.read_bytes() == before


def test_promote_language_with_level(saved_profile):
    assert promote("Japanese proficiency level", "N2")
    assert promote("Proficiency in French", "Basic")
    assert promote("Language skill (Japanese)", "Fluent")
    assert core.load_profile()["screening"]["languages"] == ["Japanese (Fluent)", "French (Basic)"]


def test_promote_notice_relocate_and_skill_years(saved_profile):
    assert promote("Notice period (days)", "30")
    assert promote("Are you willing to relocate?", "No")
    assert promote("Years of experience with Python", "2.5")
    profile = core.load_profile()
    assert profile["compensation"]["notice_period_days"] == profile["screening"]["notice_period_days"] == 30
    assert profile["screening"]["willing_to_relocate"] is False
    assert profile["screening"]["skill_years"] == {"python": 2.5}


@pytest.mark.parametrize("question,answer", [
    ("Notice period", "999"),
    ("Notice period (months)", "2"),
    ("Notice period (days)", "2.5"),
    ("Authorized to work in Japan and Canada?", "No"),
    ("Are you not authorized to work in Japan?", "Yes"),
    ("Authorized to work in Japan without sponsorship?", "Yes"),
    ("Are you willing to relocate to Japan?", "No"),
    ("Japanese and French proficiency", "Fluent"),
    ("Years of experience with Python", "51"),
])
def test_rejects_ambiguous_or_invalid_values(saved_profile, question, answer):
    before = saved_profile.read_bytes()
    assert promote(question, answer) is None
    assert saved_profile.read_bytes() == before


def test_promotion_never_creates_a_profile_from_the_template(tmp_path, monkeypatch):
    # A stubbed profile must not be written next to the template, and the profile path must not move.
    template = tmp_path / "profile.example.yaml"
    template.write_text(yaml.safe_dump({"applicant": {}, "compensation": {}, "screening": {}}), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", template)
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Stub"}})
    form_qa.remember("Notice period (days)", "30", "Example")
    assert not (tmp_path / "profile.yaml").exists()
    assert core.PROFILE_PATH == template


def test_promotion_updates_the_profile_file_it_read(saved_profile, monkeypatch):
    # The owner's file is the only source: a stubbed or cached profile never leaks into it.
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Stub"}})
    assert promote("Notice period (days)", "30")
    saved = yaml.safe_load(saved_profile.read_text(encoding="utf-8"))
    assert "name" not in saved["applicant"]
    assert saved["compensation"]["notice_period_days"] == 30
    assert core.PROFILE_PATH == saved_profile


def test_remember_and_save_answer_promote_after_persisting(saved_profile):
    form_qa.remember("Years of experience with Python", "3", "Example")
    assert core.load_profile()["screening"]["skill_years"] == {"python": 3}
    form_qa.record_unanswered("Notice period (days)", [], "Example")
    qid = form_qa.pending()[0]["id"]
    assert form_qa.save_answer(qid, "45")
    assert core.load_profile()["compensation"]["notice_period_days"] == 45
    assert form_qa.save_answer(qid, "60")
    assert core.load_profile()["screening"]["notice_period_days"] == 60
    assert form_qa.answers()["notice period days"] == "60"


def test_validation_failure_does_not_write_or_mutate_input(saved_profile):
    profile = {"screening": {"work_mode": "invalid"}}
    before = saved_profile.read_bytes()
    assert promote("Notice period (days)", "30", profile) is None
    assert saved_profile.read_bytes() == before
    assert profile == {"screening": {"work_mode": "invalid"}}
