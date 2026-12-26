"""Local, explainable resume evidence for a selected job.

No browser, AI service, or external API is needed. Keep these measurements
separate from the discovery ranking: missing evidence is not proof that the
candidate lacks a skill, and coverage is not an employer's ATS score.
"""
from __future__ import annotations

import re

import composer


def assess(profile: dict, job: dict, resume: dict | None = None) -> dict:
    resume = composer.resume_profile(profile) if resume is None else resume
    description = (job.get("description") or "").strip()
    parsed = composer.parse_jd(job.get("title", ""), job.get("company", ""), description, profile)
    required = parsed["skills"]
    known = set(resume.get("skills") or [])
    readable = bool((resume.get("text") or "").strip())
    matched = [skill for skill in required if skill in known] if readable else []
    missing = [skill for skill in required if skill not in known] if readable else []
    evidence = []
    for bullet in resume.get("bullets") or []:
        skills = [skill for skill in matched if skill in (bullet.get("skills") or [])]
        if skills:
            evidence.append({"text": bullet["text"][:500], "skills": skills})
    evidence.sort(key=lambda item: -len(item["skills"]))
    years = composer.candidate_experience_years(profile, resume.get("text") or "")
    minimum = parsed["min_years"]
    maximum = parsed.get("max_years")
    label = parsed.get("experience_label", "")
    exp_dict = {"min_years": minimum, "max_years": maximum, "label": label}
    experience = "unknown" if minimum is None or years is None else (
        "meets_stated_minimum" if years >= minimum else "below_stated_minimum")
    total = sum(composer.SKILL_WEIGHT.get(skill, 1) for skill in required)
    covered = sum(composer.SKILL_WEIGHT.get(skill, 1) for skill in matched)
    return {
        "job_id": job.get("id"),
        "resume_readable": readable,
        "description_available": bool(description),
        "skill_coverage_pct": round(100 * covered / total) if readable and total else None,
        "mentioned_skills": required,
        "matched_skills": matched,
        "skills_not_found_in_resume": missing,
        "evidence": evidence[:5] if readable else [],
        "experience": {
            "minimum_years": minimum,
            "max_years": maximum,
            "label": label,
            "profile_years": years,
            "status": experience,
            "text": composer.experience_summary(exp_dict, years),
        },
        "note": "Coverage measures recognized skills in the job description against resume text. It is not an ATS score or an eligibility guarantee.",
    }
