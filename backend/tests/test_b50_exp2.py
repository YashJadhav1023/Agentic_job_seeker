"""Tests for b50-exp2: smart resume experience estimation, user-controlled job year bounds,
experience matching across all entry points, and profile-save recheck.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import composer


# ---------------------------------------------------------------- 1. Smart resume experience estimation
def test_resume_exp_separates_and_names_internships():
    resume_txt = (
        "JANE DOE\n"
        "EDUCATION\n"
        "B.Tech Computer Science | Aug 2018 - May 2022\n"
        "EXPERIENCE\n"
        "DevOps Engineer, Acme | Jan 2024 - Jan 2025\n"
        "Cloud Engineer, Beta | Jul 2024 - Present\n"
        "DevOps Intern, Gamma | Jun 2023 - Dec 2023\n"
    )
    info = composer.estimate_resume_experience(resume_txt, today=date(2026, 1, 1))
    # Full-time overlap: Jan 2024 - Jan 2026 = 24 months = 2 years (education ignored).
    assert info["work_years"] == 2
    assert info["internship_years"] == 0.5
    assert info["total_years"] == 2.5
    assert info["estimated_years"] == 2
    assert info["source"] == "dates"
    assert len(info["internships"]) == 1
    assert "DevOps Intern" in info["internships"][0]["name"]
    assert info["internships"][0]["months"] == 6
    assert "DevOps Intern" in info["summary"]


def test_resume_exp_internship_under_own_heading_and_multiline_title():
    resume_txt = (
        "WORK EXPERIENCE\n"
        "Backend Engineer\n"
        "01/2025 - Present\n"
        "INTERNSHIPS\n"
        "Software Engineering Intern, Delta Labs\n"
        "Jun 2024 - Dec 2024\n"
    )
    info = composer.estimate_resume_experience(resume_txt, today=date(2026, 1, 1))
    assert info["work_years"] == 1
    assert info["internship_years"] == 0.5
    assert len(info["internships"]) == 1
    assert "Software Engineering Intern" in info["internships"][0]["name"]


def test_resume_exp_internship_only():
    resume_txt = (
        "EXPERIENCE\n"
        "Cloud Intern, StarterCorp | Jan 2026 - Jul 2026\n"
    )
    info = composer.estimate_resume_experience(resume_txt, today=date(2026, 12, 1))
    assert info["work_years"] == 0
    assert info["internship_years"] == 0.5
    assert info["estimated_years"] == 0.5
    assert info["source"] == "internships"
    assert "Cloud Intern" in info["internships"][0]["name"]


def test_resume_exp_reads_stated_years_line():
    resume_txt = (
        "SUMMARY\n"
        "DevOps Engineer with 3.5 years of experience in AWS and Kubernetes.\n"
        "SKILLS\nAWS, Kubernetes, Terraform\n"
    )
    info = composer.estimate_resume_experience(resume_txt, today=date(2026, 12, 1))
    assert info["stated_years"] == 3.5
    assert info["work_years"] is None
    assert info["estimated_years"] == 3.5
    assert info["source"] == "stated"

    noisy = (
        "OBJECTIVE\n"
        "Seeking a role requiring 5+ years of experience in cloud.\n"
        "Company founded 15 years ago.\n"
        "B.Tech 4 years program.\n"
    )
    noisy_info = composer.estimate_resume_experience(noisy, today=date(2026, 12, 1))
    assert noisy_info["stated_years"] is None
    assert noisy_info["estimated_years"] is None


def test_resume_exp_prefers_dates_over_stated_and_keeps_legacy_estimate():
    resume_txt = (
        "SUMMARY\n"
        "Total Experience: 3 years\n"
        "WORK EXPERIENCE\n"
        "Engineer, Acme | Jan 2024 - Jan 2026\n"
    )
    info = composer.estimate_resume_experience(resume_txt, today=date(2026, 12, 1))
    assert info["stated_years"] == 3
    assert info["work_years"] == 2
    assert info["estimated_years"] == 2
    assert info["source"] == "dates"
    assert composer.estimate_resume_years(resume_txt, today=date(2026, 12, 1)) == 2


def test_resume_info_and_suggest_profile_expose_experience(monkeypatch, tmp_path):
    import core
    import resume

    pdf_path = tmp_path / "data" / "resume.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4\nfake")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(
        composer,
        "resume_text",
        lambda _p: (
            "EXPERIENCE\n"
            "DevOps Engineer, Acme | Jan 2024 - Jan 2026\n"
            "Platform Intern, Beta | Jun 2023 - Dec 2023\n"
        ),
    )
    profile = {"applicant": {"experience_years": "", "resume_path": str(pdf_path)}, "search": {}}
    info = resume.info(profile)
    assert info["experience"]["work_years"] == 2
    assert info["experience"]["internship_years"] == 0.5
    assert "Platform Intern" in info["experience"]["internships"][0]["name"]

    sugg = resume.suggest_profile(profile, use_llm=False)
    assert sugg["applicant"]["experience_years"] == "2"
    assert sugg["resume_experience"]["work_years"] == 2
    assert profile["applicant"]["experience_years"] == ""


# ---------------------------------------------------------------- 2. User-controlled experience bounds & matching
def _exp_profile(owner_years=1, *, exp_filter="0-2", tolerance=1, search_extra=None):
    search = {
        "keywords": ["DevOps Engineer"],
        "locations": ["Pune"],
        "title_include": "devops",
        "title_exclude": r"senior|\blead\b",
        "experience_years_filter": exp_filter,
        "skills": ["Kubernetes", "Terraform", "Docker"],
    }
    if search_extra:
        search.update(search_extra)
    return {
        "applicant": {"experience_years": owner_years, "location": {"country": "India", "city": "Pune"}},
        "search": search,
        "autopilot": {"max_years_tolerance": tolerance, "min_score": 40, "company_blocklist": []},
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


def test_experience_bounds_legacy_auto_and_exact_range():
    import autopilot

    # Absent keys -> keep legacy behaviour (filter + tolerance).
    p_leg = _exp_profile(owner_years=1, exp_filter="0-2", tolerance=1)
    assert autopilot.experience_bounds(p_leg, autopilot.cfg(p_leg)) == (None, 3)

    # Auto explicitly picked -> up to owner years + 2 (works for any user/years).
    for yrs, expected_max in ((0, 2), (1, 3), (5, 7), (10, 12)):
        p_auto = _exp_profile(owner_years=yrs, exp_filter="0-1", tolerance=0,
                              search_extra={"min_job_years": None, "max_job_years": None})
        assert autopilot.experience_bounds(p_auto, autopilot.cfg(p_auto)) == (None, expected_max)

    # Auto uses resume estimate when profile years are empty.
    p_auto_empty = _exp_profile(owner_years="", search_extra={"min_job_years": None, "max_job_years": None})
    assert autopilot.experience_bounds(
        p_auto_empty, autopilot.cfg(p_auto_empty), "EXPERIENCE\nEngineer | Jan 2023 - Jan 2026\n"
    ) == (None, 5)

    # Exact picked range -> no extra tolerance added.
    p_range = _exp_profile(owner_years=1, exp_filter="0-2", tolerance=3,
                           search_extra={"min_job_years": 2, "max_job_years": 5})
    assert autopilot.experience_bounds(p_range, autopilot.cfg(p_range)) == (2, 5)


def test_score_job_exact_range_skips_over_max_and_below_min_and_keeps_unstated():
    import autopilot

    p = _exp_profile(owner_years=3, tolerance=3, search_extra={"min_job_years": 2, "max_job_years": 5})
    c = autopilot.cfg(p)
    rp = _rp()

    _, _, r_over = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "A", "location": "Pune", "description": _jd("6+ years experience.")})
    _, _, r_at_max = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "B", "location": "Pune", "description": _jd("5+ years experience.")})
    _, _, r_below = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "C", "location": "Pune", "description": _jd("0-1 years experience.")})
    _, _, r_fresher = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "D", "location": "Pune", "description": _jd("Fresher welcome.")})
    _, _, r_overlap = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "E", "location": "Pune", "description": _jd("1-3 years experience.")})
    _, _, r_fit = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "F", "location": "Pune", "description": _jd("2-4 years experience.")})
    _, _, r_none = autopilot.score_job(p, c, rp, {"title": "DevOps Engineer", "company": "G", "location": "Pune", "description": _jd("")})

    assert r_over == "needs 6+ years"
    assert r_at_max == ""
    assert r_below == "asks 0-1 years (below 2 years)"
    assert r_fresher == "asks Fresher (below 2 years)"
    assert r_overlap == ""
    assert r_fit == ""
    assert r_none == ""


def test_career_page_finder_and_post_analyzer_respect_user_bounds():
    import autopilot
    import career_page_finder
    import post_analyzer

    p = _exp_profile(owner_years=3, tolerance=2, search_extra={"min_job_years": 2, "max_job_years": 5})
    c = autopilot.cfg(p)
    rp = _rp()

    _, _, ok_over, r_over = career_page_finder._evaluate_match(
        p, c, rp, {"title": "DevOps Engineer", "company": "A", "location": "Pune", "description": _jd("6+ years experience.")}, [], []
    )
    _, _, ok_below, r_below = career_page_finder._evaluate_match(
        p, c, rp, {"title": "DevOps Engineer", "company": "B", "location": "Pune", "description": _jd("0-1 years experience.")}, [], []
    )
    _, _, ok_fit, r_fit = career_page_finder._evaluate_match(
        p, c, rp, {"title": "DevOps Engineer", "company": "C", "location": "Pune", "description": _jd("2-5 years experience.")}, [], []
    )
    assert not ok_over and r_over == "needs 6+ years"
    assert not ok_below and r_below == "asks 0-1 years (below 2 years)"
    assert ok_fit and r_fit == ""

    assert post_analyzer.max_years_allowed(p) == 5
    p_auto = _exp_profile(owner_years=4, exp_filter="0-1", tolerance=0,
                          search_extra={"min_job_years": None, "max_job_years": None})
    assert post_analyzer.max_years_allowed(p_auto) == 6
    assert post_analyzer.rules_verdict(p, "Hiring DevOps Engineer, 6+ years required.")[0] is False
    assert post_analyzer.rules_verdict(p, "Hiring DevOps Engineer, 0-1 years only.")[0] is False
    assert post_analyzer.rules_verdict(p, "Hiring DevOps Engineer, 3-5 years.")[0] is True


def test_discover_naukri_uses_resume_estimate_when_profile_years_empty(monkeypatch, tmp_path):
    import json
    import subprocess
    import autopilot
    import composer

    pdf_path = tmp_path / "resume.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    captured = {}

    def fake_run(cmd, input=None, **kwargs):
        captured["params"] = json.loads(input)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(autopilot, "platform_blocked", lambda _n: "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(composer, "resume_text", lambda _p: "EXPERIENCE\nEngineer | Jan 2023 - Jan 2026\n")

    p = _exp_profile(owner_years="")
    p["applicant"]["resume_path"] = str(pdf_path)
    autopilot.discover_naukri(p, autopilot.cfg(p), 5)
    assert captured["params"]["experience"] == 3


# ---------------------------------------------------------------- 3. Profile validation & experience recheck
def _insert_job(db, url, title, company, description, status="scored", reason="", score=75.0):
    import core

    now = core.now_iso()
    cur = db.execute(
        "INSERT INTO jobs(source,url,title,company,location,description,score,matched,status,reason,found_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        ("linkedin", url, title, company, "Pune", description, score, '["Kubernetes","Terraform"]', status, reason, now, now),
    )
    return cur.lastrowid


def test_recheck_experience_restores_and_skips_without_touching_applied_or_owner_skips(monkeypatch):
    import autopilot
    import composer
    import core

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    with core.db() as db:
        j1 = _insert_job(db, "https://ex.com/1", "DevOps Engineer", "A", _jd("4+ years experience."), "skip", "needs 4+ years", 0)
        j2 = _insert_job(db, "https://ex.com/2", "DevOps Engineer", "B", _jd("0-1 years experience."), "skip", "asks 0-1 years (below 2 years)", 0)
        j3 = _insert_job(db, "https://ex.com/3", "DevOps Engineer", "C", _jd("5+ years experience."), "scored", "", 72)
        j4 = _insert_job(db, "https://ex.com/4", "DevOps Engineer", "D", _jd("0-1 years experience."), "scored", "", 88)
        j5 = _insert_job(db, "https://ex.com/5", "DevOps Engineer", "E", _jd("3+ years experience."), "scored", "", 80)
        j6 = _insert_job(db, "https://ex.com/6", "DevOps Engineer", "F", _jd("10+ years experience."), "applied", "", 85)
        j7 = _insert_job(db, "https://ex.com/7", "DevOps Engineer", "G", _jd("2+ years experience."), "skip", "Skipped by owner in review inbox", 0)
        j8 = _insert_job(db, "https://ex.com/8", "DevOps Engineer", "H", _jd("8+ years experience."), "skip", "needs 8+ years", 0)

    p = _exp_profile(owner_years=2, search_extra={"min_job_years": 2, "max_job_years": 4})
    res = autopilot.recheck_experience(p)
    assert res["restored"] == 1
    assert res["skipped"] == 2

    def row(jid):
        with core.db() as db:
            return dict(db.execute("SELECT status, reason FROM jobs WHERE id=?", (jid,)).fetchone())

    assert row(j1)["status"] == "scored" and row(j1)["reason"] == ""
    assert row(j2)["status"] == "skip"
    assert row(j3) == {"status": "skip", "reason": "needs 5+ years"}
    assert row(j4) == {"status": "skip", "reason": "asks 0-1 years (below 2 years)"}
    assert row(j5)["status"] == "scored"
    assert row(j6)["status"] == "applied"
    assert row(j7) == {"status": "skip", "reason": "Skipped by owner in review inbox"}
    assert row(j8) == {"status": "skip", "reason": "needs 8+ years"}

    p_wide = _exp_profile(owner_years=2, search_extra={"min_job_years": 0, "max_job_years": 6})
    res2 = autopilot.recheck_experience(p_wide)
    assert res2["restored"] == 3
    assert res2["skipped"] == 0
    assert row(j2)["status"] == "scored"
    assert row(j3)["status"] == "scored"
    assert row(j4)["status"] == "scored"
    assert row(j6)["status"] == "applied"
    assert row(j7) == {"status": "skip", "reason": "Skipped by owner in review inbox"}


def _api_client(tmp_path, monkeypatch, profile_dict):
    import api
    import core
    import yaml
    from fastapi.testclient import TestClient

    p = tmp_path / "profile.yaml"
    p.write_text(yaml.safe_dump(profile_dict, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    return TestClient(api.create_app()), {"Authorization": "Bearer " + "t" * 40}


def _full_profile(owner_years=2, search_extra=None):
    base = _exp_profile(owner_years=owner_years, search_extra=search_extra)
    base["applicant"]["resume_path"] = ""
    base["compensation"] = {"current_ctc_inr": None, "expected_ctc_inr": None, "min_ctc_inr": None, "notice_period_days": None}
    base["limits"] = {"max_applies_per_run_per_platform": 5, "max_applies_per_day_total": 10, "delay_between_jobs_sec": 5, "delay_between_searches_sec": 5}
    base["hr_outreach"] = {"gmail_user": ""}
    base["safety"] = {"confirmed_by_user": False, "dry_run_default": True}
    return base


def test_api_validates_job_years_bounds(tmp_path, monkeypatch):
    client, headers = _api_client(tmp_path, monkeypatch, _full_profile())
    for bad in (
        {"min_job_years": -1},
        {"max_job_years": 31},
        {"min_job_years": 5, "max_job_years": 2},
        {"max_job_years": True},
        {"min_job_years": "abc"},
    ):
        r = client.patch("/api/v1/profile", headers=headers, json={"search": bad})
        assert r.status_code == 422, bad

    assert client.patch("/api/v1/profile", headers=headers, json={"search": {"min_job_years": 0, "max_job_years": 30}}).status_code == 200
    assert client.patch("/api/v1/profile", headers=headers, json={"search": {"min_job_years": None, "max_job_years": None}}).status_code == 200


def test_api_patch_and_put_profile_trigger_experience_recheck(tmp_path, monkeypatch):
    import composer
    import core

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    prof = _full_profile(owner_years=2, search_extra={"experience_years_filter": "0-2"})
    client, headers = _api_client(tmp_path, monkeypatch, prof)
    with core.db() as db:
        j_over = _insert_job(db, "https://ex.com/a1", "DevOps Engineer", "A", _jd("5+ years experience."), "skip", "needs 5+ years", 0)
        j_low = _insert_job(db, "https://ex.com/a2", "DevOps Engineer", "B", _jd("0-1 years experience."), "scored", "", 80)

    r1 = client.patch("/api/v1/profile", headers=headers, json={"search": {"min_job_years": 2, "max_job_years": 6}})
    assert r1.status_code == 200
    assert r1.json()["experience_recheck"]["restored"] == 1
    assert r1.json()["experience_recheck"]["skipped"] == 1

    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (j_over,)).fetchone()[0] == "scored"
        assert dict(db.execute("SELECT status, reason FROM jobs WHERE id=?", (j_low,)).fetchone()) == {
            "status": "skip",
            "reason": "asks 0-1 years (below 2 years)",
        }

    # PUT back to 0..3 reverses both.
    updated = core.load_profile()
    updated["search"]["min_job_years"] = 0
    updated["search"]["max_job_years"] = 3
    r2 = client.put("/api/v1/profile", headers=headers, json=updated)
    assert r2.status_code == 200
    assert r2.json()["experience_recheck"]["restored"] == 1
    assert r2.json()["experience_recheck"]["skipped"] == 1
    with core.db() as db:
        assert dict(db.execute("SELECT status, reason FROM jobs WHERE id=?", (j_over,)).fetchone()) == {
            "status": "skip",
            "reason": "needs 5+ years",
        }
        assert db.execute("SELECT status FROM jobs WHERE id=?", (j_low,)).fetchone()[0] == "scored"




# ---------------------------------------------------------------- B50 review B2 / M1
def test_recheck_sends_restored_jobs_through_scoring_so_a_duplicate_stays_held(monkeypatch):
    import autopilot
    import composer
    import core

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    alerts = []
    import notify
    monkeypatch.setattr(notify, "push", lambda *a, **k: alerts.append(a) or True)
    with core.db() as db:
        a = _insert_job(db, "https://www.linkedin.com/jobs/view/111", "DevOps Engineer", "Acme",
                        _jd("4+ years experience."), "skip", "needs 4+ years", 0)
        b = _insert_job(db, "https://www.linkedin.com/jobs/view/111/", "DevOps Engineer", "Acme",
                        _jd("4+ years experience."), "skip", "needs 4+ years", 0)

    p = _exp_profile(owner_years=2, search_extra={"min_job_years": 0, "max_job_years": 6})
    c = dict(autopilot.cfg(p), alert_score=1)  # every match counts as strong: any alert would show up
    res = autopilot.recheck_experience(p, c)
    with core.db() as db:
        rows = {r["id"]: dict(r) for r in db.execute("SELECT id, status, reason FROM jobs WHERE id IN (?,?)", (a, b))}
    statuses = sorted(r["status"] for r in rows.values())
    assert statuses == ["scored", "skip"], rows
    held = next(r for r in rows.values() if r["status"] == "skip")
    assert held["reason"].startswith("duplicate of job #"), held
    assert res["restored"] == 1  # the app says '1 brought back': only the job that is Ready again
    assert alerts == []  # a recheck never sends strong-match alerts for old postings


def test_recheck_leaves_a_ready_job_waiting_in_review_alone(monkeypatch):
    import autopilot
    import composer
    import core
    import selected_apply

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    ids = {}
    with core.db() as db:
        for n, state in enumerate(selected_apply.REVIEW_STATES):
            ids[state] = _insert_job(db, f"https://ex.com/r{n}", "DevOps Engineer", f"R{n}", _jd("0-1 years experience."), "scored", "", 80)
            now = core.now_iso()
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (f"b{n}", ids[state], "r", "career", f"https://ex.com/apply/r{n}", 0, state, "scored", now, now, "{}"))
        free = _insert_job(db, "https://ex.com/free", "DevOps Engineer", "Free", _jd("0-1 years experience."), "scored", "", 80)

    res = autopilot.recheck_experience(_exp_profile(owner_years=2, search_extra={"min_job_years": 2, "max_job_years": 4}))
    with core.db() as db:
        status = {r["id"]: r["status"] for r in db.execute("SELECT id, status FROM jobs")}
    assert {s: status[j] for s, j in ids.items()} == {s: "scored" for s in ids}
    assert status[free] == "skip"
    assert res["skipped"] == 1


def test_recheck_does_not_restore_a_protected_task_or_score_unrelated_jobs(monkeypatch):
    import autopilot
    import composer
    import core
    import selected_apply

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    monkeypatch.setattr(autopilot, "high_match_alert", lambda *args: None)
    with core.db() as db:
        protected = []
        for i, state in enumerate((*selected_apply.REVIEW_STATES, "queued", "running", "applied", "emailed")):
            jid = _insert_job(db, f"https://example.org/p{i}", "DevOps Engineer", f"Test{i}",
                              _jd("4+ years experience."), "skip", "needs 4+ years", 0)
            protected.append(jid)
            now = core.now_iso()
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (f"b{i}", jid, "r", "career", f"https://example.org/p{i}", 0, state, "scored", now, now, "{}"))
        fresh = _insert_job(db, "https://example.org/new", "DevOps Engineer", "New", _jd("2 years."), "new")
        eligible = _insert_job(db, "https://example.org/old", "DevOps Engineer", "Old",
                               _jd("4+ years experience."), "skip", "needs 4+ years", 0)
    profile = _exp_profile(search_extra={"max_job_years": 6})
    result = autopilot.recheck_experience(profile)
    with core.db() as db:
        status = dict(db.execute("SELECT id, status FROM jobs"))
    assert status[eligible] == "scored"
    assert all(status[jid] == "skip" for jid in protected)
    assert status[fresh] == "new"
    assert result["restored"] == 1


def test_recheck_cannot_overwrite_owner_action_during_scoring(monkeypatch):
    import autopilot
    import composer
    import core

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    with core.db() as db:
        jid = _insert_job(db, "https://example.org/open", "DevOps Engineer", "Acme", _jd("6+ years experience."))
    parse = composer.parse_jd

    def racing_parse(*args, **kwargs):
        autopilot.set_job(jid, status="applied", reason="Confirmed by owner")
        return parse(*args, **kwargs)

    monkeypatch.setattr(composer, "parse_jd", racing_parse)
    result = autopilot.recheck_experience(_exp_profile(search_extra={"max_job_years": 3}))
    with core.db() as db:
        assert tuple(db.execute("SELECT status, reason FROM jobs WHERE id=?", (jid,)).fetchone()) == (
            "applied", "Confirmed by owner")
    assert result["skipped"] == 0


def test_recheck_guards_a_task_that_started_during_scoring(monkeypatch):
    import autopilot
    import composer
    import core

    monkeypatch.setattr(composer, "resume_profile", lambda _p: _rp())
    with core.db() as db:
        jid = _insert_job(db, "https://example.org/job", "DevOps Engineer", "Acme",
                          _jd("4+ years experience."), "skip", "needs 4+ years", 0)
    score = autopilot.score_job

    def start_task(*args, **kwargs):
        result = score(*args, **kwargs)
        now = core.now_iso()
        with core.db() as db:
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       ("batch", jid, "r", "career", "https://example.org/job", 0, "running", "skip", now, now, "{}"))
        return result

    monkeypatch.setattr(autopilot, "score_job", start_task)
    result = autopilot.recheck_experience(_exp_profile(search_extra={"max_job_years": 6}))
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "skip"
        assert db.execute("SELECT COUNT(*) FROM application_tasks WHERE job_id=?", (jid,)).fetchone()[0] == 1
    assert result["restored"] == 0
