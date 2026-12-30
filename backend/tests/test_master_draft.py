"""Exercise generator output through the real runtime parser and profile API."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hub"))
import core
import master_profile_qa as qa
from master_profile_draft import reconcile
from master_profile_facts import parse_master_facts


def test_generator_preserves_omitted_facts_and_corrects_runtime_fields(monkeypatch):
    profile = {
        "applicant": {"name": "Sam", "experience_years": 2, "location": {"city": "Pune"}},
        "experience": {"current_title": "Cloud Engineer"},
        "compensation": {"notice_period_days": 0, "expected_ctc_inr": 850000},
        "screening": {"skill_years": {"GCP": 0.5, "Java": 0}, "notice_negotiable": False},
    }
    before = copy.deepcopy(profile)
    def chat(text, *args, **kw):
        assert "PrivateEmployer" not in text
        return {"master_prompt": "My previous role was in support.\nCurrent job title: Support Analyst\n"
                "Total experience: 5 years\nCurrent city: Mumbai\nGCP: 2 years\nAWS: 4 years\n"
                "Notice period: 60 days\nExpected CTC: 12 LPA",
                "missing_items": ["Notice period", "Current CTC?", "Current CTC"]}
    monkeypatch.setattr(qa.llm, "available", lambda cfg: (True, ""))
    monkeypatch.setattr(qa.llm, "chat_json", chat)
    monkeypatch.setattr(qa.form_qa, "verified_additions", lambda **kw: [
        {"scope": "", "question": "How many years of experience with Docker?", "answer": "1"},
        {"scope": "company", "question": "Years of experience with SQL", "answer": "4", "company": "PrivateEmployer"},
        {"scope": "company", "question": "Have you worked at PrivateEmployer?", "answer": "No"},
    ])
    out = qa.generate_master_prompt(profile, brief="Terraform: 3 months",
                                    resume_text="Kubernetes: 1 year\nUsed AWS on a project.", cfg={"model": "test"})
    fields, years = parse_master_facts(out["master_prompt"])
    assert fields["title"] == "Cloud Engineer" and fields["years"] == 2 and fields["city"] == "Pune"
    assert fields["notice_days"] == 0 and fields["notice_negotiable"] is False
    assert fields["expected_ctc"] == 850000
    assert years == {"gcp": .5, "java": 0, "docker": 1, "terraform": .25, "kubernetes": 1}
    assert "My previous role was in support." in out["master_prompt"]
    assert "AWS: 4" not in out["master_prompt"]
    assert out["missing_items"] == ["Confirm experience with aws in years or months.", "Current CTC?"]
    assert out["saved"] is False and before == profile


def test_conflicts_stay_out_of_generated_durations():
    p = {"screening": {"skill_years": {"Google Cloud": .5}}}
    out = reconcile({"master_prompt": "Google Cloud Platform: 2 years\nDeveloper", "missing_items": []},
                    p, "GCP: 1 year", "", "", [])
    assert "gcp" not in parse_master_facts(out["master_prompt"])[1]
    assert any("Conflicting durations for gcp" in x for x in out["missing_items"])


def test_manual_edits_win_over_a_stale_generated_snapshot():
    p = {"applicant": {"location": {"city": "Hyderabad"},
                       "master_prompt": "## Verified profile facts\n- Current city: Pune\n- Total experience: 2 years\n"
                                        "## Verified skill durations\n- GCP: 6 months\n- Python: 0 years\n"
                                        "## Additional facts\nCurrent job title: SRE"},
         "experience": {"current_title": "Cloud Engineer"},
         "screening": {"skill_years": {"Google Cloud": 1}}}
    facts = qa.facts(p)
    assert facts["city"] == "Hyderabad" and facts["title"] == "SRE"
    assert facts["years"] == 2 and facts["skill_years"] == {"gcp": 1, "python": 0}


def test_unsupported_salary_availability_and_phone_type_are_not_inferred():
    out = reconcile({"master_prompt": "Analyst\nCurrent CTC: INR 450000\nCan join immediately: Yes\n"
                     "Willing to relocate: Yes\nPhone device type: Mobile\n[MISSING: passport]", "missing_items": []},
                    {}, "", "", "", [])
    assert "current_ctc" not in parse_master_facts(out["master_prompt"])[0]
    assert "relocate" not in parse_master_facts(out["master_prompt"])[0]
    assert "Mobile" not in out["master_prompt"]
    assert "passport" not in out["master_prompt"]


@pytest.mark.parametrize("method", ["put", "patch"])
def test_profile_coalesces_equal_aliases_but_rejects_conflicts(tmp_path, monkeypatch, method):
    import api
    from fastapi.testclient import TestClient

    target = tmp_path / "profile.yaml"
    monkeypatch.setenv("JOBHUB_PROFILE", str(target))
    monkeypatch.setattr(core, "PROFILE_PATH", target)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    client = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})
    p = {k: {} for k in api.PROFILE_REQUIRED}
    p["screening"] = {"skill_years": {"Google Cloud": 0.5, "GCP": "0.5"}}
    target.write_text(json.dumps(p))
    p["applicant"]["master_prompt"] = "GCP: 6 months"
    send = getattr(client, method)
    resp = send("/api/v1/profile", json=p)
    assert resp.status_code == 200, resp.text
    assert core.load_profile()["screening"]["skill_years"] == {"Google Cloud": .5}
    assert core.load_profile()["applicant"]["master_prompt"] == "GCP: 6 months"
    p["screening"]["skill_years"]["GCP"] = 1
    assert send("/api/v1/profile", json=p).status_code == 422
    assert core.load_profile()["screening"]["skill_years"] == {"Google Cloud": .5}
