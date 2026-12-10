import match_insights


def test_match_evidence_distinguishes_gaps_from_claims():
    profile = {"applicant": {"experience_years": "2"}, "search": {"skills": []}}
    job = {"id": 7, "title": "DevOps Engineer", "description": "Python and Terraform. 3 years experience."}
    resume = {"text": "Python", "skills": {"Python"}, "bullets": [{"text": "Built Python automation for a deployment pipeline.", "skills": ["Python"]}]}
    out = match_insights.assess(profile, job, resume)
    assert out["matched_skills"] == ["Python"]
    assert out["skills_not_found_in_resume"] == ["Terraform"]
    assert out["skill_coverage_pct"] == 40
    assert out["experience"]["status"] == "below_stated_minimum"
    assert out["evidence"][0]["text"] == resume["bullets"][0]["text"]


def test_unreadable_resume_is_not_a_zero_score():
    out = match_insights.assess({"applicant": {}, "search": {}},
                                {"description": "Python", "title": "Engineer"},
                                {"text": "", "skills": set(), "bullets": []})
    assert out["skill_coverage_pct"] is None
    assert out["skills_not_found_in_resume"] == []
    assert out["experience"]["status"] == "unknown"


def test_missing_description_and_ambiguous_experience_are_unknown():
    out = match_insights.assess({"applicant": {"experience_years": "1-3"}, "search": {}},
                                {"description": "", "title": "Python Engineer"},
                                {"text": "Python", "skills": {"Python"}, "bullets": []})
    assert out["description_available"] is False
    assert out["skill_coverage_pct"] is None
    assert out["experience"]["profile_years"] is None
