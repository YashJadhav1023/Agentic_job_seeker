"""Tests for b50-exp: experience parsing, owner years, scoring penalty, and job payloads."""
from __future__ import annotations

import composer
import pytest


@pytest.mark.parametrize("posting, expected", [
    ("<ul><li><strong>6&ndash;10</strong>&nbsp;years’ experience as an integration engineer</li></ul>", 6),
    ("<p>Preferred: AWS.</p><li>5 or more\n    years of experience in platform engineering.</li>", 5),
    ("<li>1&ndash;3 years in operations</li><li>5 years of Terraform experience preferred</li>", 1),
    ("<p>We have been in business for 10 years.</p><script>Minimum 9 years of experience</script>", None),
    ("2&ndash;4 years of experience", 2),
    ("Bachelor's degree and 6+ years of experience.", 6),
    ("Bachelor's degree, 5 years of relevant work experience required.", 5),
    ("4 years of experience and a degree in computer science.", 4),
    ("Bachelor's degree and 6 years of Python experience.", 6),
    ("5+ years in DevOps. 1+ year of Terraform experience preferred.", 5),
    ("Preferred: 1 year of Python experience. Minimum 4 years in DevOps.", 4),
    ("5+ years in DevOps, 1 year of Python experience preferred.", 5),
    ("Experience: 3 years required, 6 years preferred.", 3),
    ("Experience: 2 years preferred, 5 years required.", 5),
    ("2 years preferred but 5 years required.", 5),
    ("6 years of Python experience preferred.", None),
    ("Preferred: 4 years of Kubernetes experience.", None),
    ("5 years of engineering experience required and AWS certification preferred.", 5),
    ("3 years of experience with signing bonus.", 3),
    ("We offer a 4 year degree program.", None),
    ("Notice period of 2 months.", None),
    ("We have been in business for 12 years.", None),
])
def test_experience_distinguishes_job_requirements_from_nearby_text(posting, expected):
    assert composer.parse_experience(posting)["min_years"] == expected


# ---------------------------------------------------------------- 1. JD experience parsing
def test_parse_jd_extracts_year_range():
    parsed = composer.parse_jd("DevOps Engineer", "Acme", "We need 2-4 years of Kubernetes experience.")
    assert parsed["min_years"] == 2
    assert parsed["max_years"] == 4
    assert parsed["experience_label"] == "2-4 years"


def test_parse_jd_extracts_to_range_and_dash_variants():
    for text in ("Experience: 2 to 4 yrs.", "Requires 2–4 years in cloud.", "2 - 4 years experience"):
        parsed = composer.parse_jd("Engineer", "Acme", text)
        assert (parsed["min_years"], parsed["max_years"]) == (2, 4), text
        assert parsed["experience_label"] == "2-4 years", text


def test_parse_jd_extracts_minimum_and_at_least_and_plus():
    for text in (
        "Minimum 3 years of Python experience.",
        "At least 3 years in DevOps.",
        "Looking for 3+ yrs with Terraform.",
        "3+ years of cloud automation.",
    ):
        parsed = composer.parse_jd("Engineer", "Acme", text)
        assert parsed["min_years"] == 3, text
        assert parsed["max_years"] is None, text
        assert parsed["experience_label"] == "3+ years", text


def test_parse_jd_extracts_fresher_and_zero_range():
    p1 = composer.parse_jd("Graduate Engineer", "Acme", "Fresher welcome to apply.")
    assert p1["min_years"] == 0
    assert p1["max_years"] == 0
    assert p1["experience_label"] == "Fresher"

    p2 = composer.parse_jd("Junior DevOps", "Acme", "Open to fresher / 0-1 years experience.")
    assert p2["min_years"] == 0
    assert p2["max_years"] == 1
    assert p2["experience_label"] == "0-1 years"


def test_parse_jd_converts_months_to_years():
    p1 = composer.parse_jd("Junior Engineer", "Acme", "Minimum 18 months of hands-on Linux experience.")
    assert p1["min_years"] == 1.5
    assert p1["max_years"] is None
    assert p1["experience_label"] == "1.5+ years"

    p2 = composer.parse_jd("Intern", "Acme", "6-18 months experience in Python.")
    assert p2["min_years"] == 0.5
    assert p2["max_years"] == 1.5
    assert p2["experience_label"] == "0.5-1.5 years"


def test_parse_jd_prefers_experience_sentence_over_company_history():
    jd = (
        "Acme is 10 years strong and growing rapidly across Europe. "
        "We serve clients for over 12 years. "
        "Requirements: 2-4 years of experience with Docker and Kubernetes."
    )
    parsed = composer.parse_jd("DevOps Engineer", "Acme", jd)
    assert parsed["min_years"] == 2
    assert parsed["max_years"] == 4
    assert parsed["experience_label"] == "2-4 years"


def test_parse_jd_keeps_artifact_and_company_history_rules():
    jd_history = "Celebrating 10 years in business with 57 years of unbroken profitability. Build great software."
    parsed = composer.parse_jd("Engineer", "Acme", jd_history)
    assert parsed["min_years"] is None
    assert parsed["max_years"] is None
    assert parsed["experience_label"] == ""

    jd_artifact = "Salary 36 years typo artifact and 25 years experience placeholder."
    parsed2 = composer.parse_jd("Engineer", "Acme", jd_artifact)
    assert parsed2["min_years"] is None
    assert parsed2["max_years"] is None
    assert parsed2["experience_label"] == ""


def test_parse_jd_ignores_notice_and_degree_durations():
    jd = "4-year bachelor's degree required. 3 months notice period preferred. Build cloud services with AWS."
    parsed = composer.parse_jd("Engineer", "Acme", jd)
    assert parsed["min_years"] is None
    assert parsed["experience_label"] == ""


# ---------------------------------------------------------------- 2. Owner years & resume date-range estimate
def test_candidate_years_prefers_profile_and_never_mutates():
    profile = {"applicant": {"experience_years": 1}}
    resume = "EXPERIENCE\nDevOps Engineer, Acme | Jan 2020 - Dec 2025\n"
    assert composer.candidate_experience_years(profile, resume) == 1
    assert profile["applicant"]["experience_years"] == 1

    profile_zero = {"applicant": {"experience_years": 0}}
    assert composer.candidate_experience_years(profile_zero, resume) == 0


def test_candidate_years_estimates_from_resume_only_when_empty():
    from datetime import date

    resume = (
        "SUMMARY\nCloud engineer\n"
        "EDUCATION\nB.Tech Computer Science | Aug 2018 - May 2022\n"
        "EXPERIENCE\n"
        "Cloud Engineer, Acme | Jan 2024 - Jan 2025\n"
        "DevOps Engineer, Beta | Jul 2024 - Jan 2026\n"
    )
    # Overlapping roles: Jan 2024 - Jan 2026 = 24 months = 2 years; Education ignored.
    est = composer.estimate_resume_years(resume, today=date(2026, 12, 1))
    assert est == 2

    profile = {"applicant": {"experience_years": ""}}
    assert composer.candidate_experience_years(profile, resume, today=date(2026, 12, 1)) == 2
    assert profile["applicant"]["experience_years"] == ""


def test_candidate_years_keeps_ambiguous_profile_range_as_none():
    profile = {"applicant": {"experience_years": "1-3"}}
    resume = "EXPERIENCE\nEngineer, Acme | Jan 2022 - Jan 2025\n"
    assert composer.candidate_experience_years(profile, resume) is None


def test_estimate_resume_years_handles_present_and_numeric_dates():
    from datetime import date

    resume = (
        "WORK EXPERIENCE\n"
        "Site Reliability Engineer | 06/2025 - Present\n"
        "Intern | Jan 2024 - Jun 2024\n"
    )
    # 5 months (Jan-Jun 2024) + 18 months (Jun 2025 - Dec 2026) = 23 months = 1.9 years
    est = composer.estimate_resume_years(resume, today=date(2026, 12, 1))
    assert est == 1.9


def test_experience_summary_formats_clean_line():
    assert composer.experience_summary({"min_years": 3, "max_years": None, "label": "3+ years"}, 1) == "Asks 3+ years - you have 1"
    assert composer.experience_summary({"min_years": 2, "max_years": 4, "label": "2-4 years"}, None) == "Asks 2-4 years"
    assert composer.experience_summary({"min_years": None, "max_years": None, "label": ""}, 1) == ""


# ---------------------------------------------------------------- 3. Scoring penalty within filter cap
def _base_profile(owner_years=1, exp_filter="0-3"):
    return {
        "applicant": {"experience_years": owner_years, "location": {"country": "India", "city": "Pune"}},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune"],
            "title_include": "devops",
            "title_exclude": r"senior|\blead\b",
            "experience_years_filter": exp_filter,
            "skills": ["Kubernetes", "Terraform", "Docker"],
        },
        "autopilot": {"max_years_tolerance": 1, "min_score": 40, "company_blocklist": []},
    }


def _rp(text=""):
    return {"text": text, "skills": {"Kubernetes", "Terraform", "Docker"}, "bullets": []}


def _jd(exp_line):
    return (
        f"{exp_line} "
        "Work with Kubernetes, Terraform, and Docker in production clusters. "
        "You will automate deployments, monitor reliability, improve cloud security, "
        "and collaborate with platform engineering teams across Pune and global offices."
    )


def test_score_job_keeps_filter_cap_and_penalizes_extra_years():
    import autopilot

    p = _base_profile(owner_years=1, exp_filter="0-3")
    c = autopilot.cfg(p)
    rp = _rp()

    s_fit, _, r_fit = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("0-1 years experience.")})
    s_2, _, r_2 = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("2-4 years experience.")})
    s_3, _, r_3 = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("3+ years experience.")})
    s_4, _, r_4 = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("4+ years experience.")})
    s_5, _, r_5 = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("5+ years experience.")})

    assert r_fit == "" and r_2 == "" and r_3 == "" and r_4 == ""
    assert r_5 == "needs 5+ years" and s_5 == 0
    assert s_fit - s_2 == 8.0
    assert s_fit - s_3 == 16.0
    assert s_fit - s_4 == 24.0
    assert s_fit > s_2 > s_3 > s_4


def test_score_job_caps_experience_penalty_at_25():
    import autopilot

    p = _base_profile(owner_years=0, exp_filter="0-3")
    c = autopilot.cfg(p)
    rp = _rp()

    s_0, _, _ = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("Fresher welcome.")})
    s_4, _, r_4 = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("4+ years experience.")})
    assert r_4 == ""
    assert s_0 - s_4 == 25.0


def test_score_job_uses_resume_dates_only_when_profile_years_empty():
    import autopilot

    p = _base_profile(owner_years="", exp_filter="0-3")
    c = autopilot.cfg(p)
    rp_empty = _rp("EXPERIENCE\nEngineer, Acme | Jan 2025 - Jan 2026\n")  # 1 year
    s_1, _, _ = autopilot.score_job(p, c, rp_empty, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("1 year experience.")})
    s_3, _, _ = autopilot.score_job(p, c, rp_empty, {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("3+ years experience.")})
    assert s_1 - s_3 == 16.0
    assert p["applicant"]["experience_years"] == ""


def test_career_page_finder_uses_same_experience_penalty():
    import autopilot
    import career_page_finder

    p = _base_profile(owner_years=1, exp_filter="0-3")
    c = autopilot.cfg(p)
    rp = _rp()
    j_fit = {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("1+ years experience.")}
    j_hard = {"title": "DevOps Engineer", "company": "Acme", "location": "Pune", "description": _jd("3+ years experience.")}
    s1, _, ok1, _ = career_page_finder._evaluate_match(p, c, rp, j_fit, [], [])
    s2, _, ok2, _ = career_page_finder._evaluate_match(p, c, rp, j_hard, [], [])
    assert ok1 and ok2
    assert s1 - s2 == 16.0

    # Role override weak-skill fallback applies the same penalty too.
    j_ov_fit = {"title": "Platform Engineer", "company": "Acme", "location": "Pune", "description": "1 year experience building internal tools."}
    j_ov_hard = {"title": "Platform Engineer", "company": "Acme", "location": "Pune", "description": "3+ years experience building internal tools."}
    o1, _, _, _ = career_page_finder._evaluate_match(p, c, rp, j_ov_fit, ["Platform Engineer"], ["Pune"])
    o2, _, _, _ = career_page_finder._evaluate_match(p, c, rp, j_ov_hard, ["Platform Engineer"], ["Pune"])
    assert o1 - o2 == 16.0


def test_match_insights_includes_label_and_resume_fallback():
    import match_insights

    p = {"applicant": {"experience_years": ""}, "search": {"skills": []}}
    rp = {"text": "EXPERIENCE\nDevOps | Jan 2025 - Jan 2026\nPython", "skills": {"Python"}, "bullets": []}
    out = match_insights.assess(p, {"id": 1, "title": "DevOps Engineer", "description": "3+ years with Python."}, rp)
    assert out["experience"]["minimum_years"] == 3
    assert out["experience"]["label"] == "3+ years"
    assert out["experience"]["profile_years"] == 1
    assert out["experience"]["text"] == "Asks 3+ years - you have 1"
    assert out["experience"]["status"] == "below_stated_minimum"


# ---------------------------------------------------------------- 4. Job payload includes experience requirement
def test_decorate_and_jobs_api_attach_experience_without_leaking_description(monkeypatch):
    import core
    import selected_apply
    import server_apply

    monkeypatch.setattr(core, "load_profile", lambda: _base_profile(owner_years=1))
    with core.db() as db:
        db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,score,matched,status,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("linkedin", "https://example.com/j1", "DevOps Engineer", "Acme", "Pune",
             "3+ years of Kubernetes experience.", 74.0, '["Kubernetes"]', "scored", core.now_iso(), core.now_iso()),
        )
        db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,score,matched,status,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("linkedin", "https://example.com/j2", "Cloud Engineer", "Beta", "Pune",
             "Build cloud infrastructure with Terraform and Docker.", 82.0, '["Terraform"]', "scored", core.now_iso(), core.now_iso()),
        )
    res = server_apply.list_jobs({"status": "scored"})
    by_company = {j["company"]: j for j in res["jobs"]}
    assert "description" not in by_company["Acme"]
    assert by_company["Acme"]["experience"] == {
        "min_years": 3,
        "max_years": None,
        "label": "3+ years",
        "owner_years": 1,
        "text": "Asks 3+ years - you have 1",
    }
    assert by_company["Beta"]["experience"] == {
        "min_years": None,
        "max_years": None,
        "label": "",
        "owner_years": 1,
        "text": "",
    }

    # Direct decorate() call on a job dict that carries description inline.
    out = selected_apply.decorate([{
        "id": 99999, "title": "SRE", "company": "Gamma", "url": "https://example.com/j3",
        "status": "scored", "description": "2-4 years experience with AWS.",
    }])[0]
    assert out["experience"]["text"] == "Asks 2-4 years - you have 1"


def test_review_inbox_attaches_experience_without_leaking_description(monkeypatch):
    import core
    import review_inbox

    monkeypatch.setattr(core, "load_profile", lambda: _base_profile(owner_years=1))
    now = core.now_iso()
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,score,matched,status,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("career", "https://acme.com/jobs/1", "DevOps Engineer", "Acme", "Pune",
             "Minimum 2 years of Python experience.", 70.0, '["Python"]', "scored", now, now),
        )
        jid = cur.lastrowid
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("b1", jid, "career", "https://acme.com/jobs/1", 1, "requires_input", "scored", now, now, "{}"),
        )
    items = review_inbox.items()
    assert len(items) == 1
    assert "description" not in items[0]
    assert items[0]["experience"]["text"] == "Asks 2+ years - you have 1"

@pytest.mark.parametrize("posting,expected", [
    ("5+ years of experience (Kubernetes is a plus).", 5),
    ("Experience: 4 years (AWS a plus).", 4),
    ("Experience: (5+ years preferred).", None),
    ("Bachelor's degree and 6+ years of CI/CD experience.", 6),
    ("Bachelor's degree and 4+ years of C++ / Python experience.", 4),
    ("Bachelor's degree and 3+ years of 24x7 experience.", 3),
    ("4 year degree program.", None),
    ("Notice period of 2 months.", None),
    ("2 years of Python experience and 5 years of DevOps experience preferred.", None),
    ("2 years preferred but 5 years required.", 5),
    ("Experience: 3 years required, 6 years preferred.", 3),
    ("5 years of engineering experience required and AWS certification preferred.", 5),
    ("2 years of Python experience (AWS is a plus) and 5 years of DevOps experience preferred.", None),
    ("Experience: (5+ years of Python, AWS preferred).", None),
])
def test_b51_experience_review_regressions(posting, expected):
    assert composer.parse_experience(posting)["min_years"] == expected
