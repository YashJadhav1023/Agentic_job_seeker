"""Unit & regression tests for Master Profile Prompt generation and autonomous QA."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_decide as decide_mod  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import llm  # noqa: E402
import master_profile_qa as mpq  # noqa: E402


def _tmp_env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "data" / "hub.db")
    monkeypatch.setattr(core, "SECRETS", tmp_path / ".secrets")
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    monkeypatch.setenv("JOBHUB_PROFILE", str(tmp_path / "profile.yaml"))  # api._save_profile writes here, not to the shared example
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".secrets").mkdir(parents=True, exist_ok=True)


def _base_profile(master_prompt: str = "") -> dict:
    return {
        "applicant": {
            "name": "Asha Rao",
            "email": "asha@example.com",
            "phone": "9999999999",
            "headline": "AWS DevOps Engineer",
            "experience_years": 3,
            "current_location": "Pune",
            "willing_to_relocate": "yes",
            "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
            "education": {"degree": "B.Tech CS", "university": "SPPU", "graduation_year": 2022},
            "master_prompt": master_prompt,
        },
        "compensation": {"notice_period_days": 30},
        "experience": {"current_company": "CloudCo", "current_title": "DevOps Engineer"},
        "search": {"skills": ["AWS", "Terraform", "Kubernetes"], "locations": ["Pune", "Remote"]},
        "limits": {"max_applies_per_day_total": 10},
        "hr_outreach": {"max_emails_per_day": 10},
        "safety": {"confirmed_by_user": False, "dry_run_default": True},
        "llm": {
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4.1-mini",
        },
    }


@pytest.mark.parametrize("provider", ["openai", "gemini", "grok", "groq"])
def test_byok_only_uses_selected_providers_key_on_its_own_endpoint(monkeypatch, provider):
    import keys
    preset = mpq.PROVIDER_PRESETS[provider]
    config = dict(provider="openai", byok_provider=provider, base_url=preset["base_url"], model="local-test")
    monkeypatch.setattr(keys, "_own", lambda name: "old" if name == "llm" else "")
    assert not llm._openai_key(config)
    monkeypatch.setattr(keys, "_own", lambda name: "synthetic-" + name)
    assert llm._openai_key(config) == "synthetic-" + provider
    assert not llm._openai_key(dict(config, base_url="https://other.invalid/v1"))


def test_master_provider_error_stays_private_and_only_answers_use_the_fallback(tmp_path, monkeypatch):
    import api
    from fastapi.testclient import TestClient
    _tmp_env(tmp_path, monkeypatch)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "load_profile", lambda: _base_profile("Some experience with Kubernetes"))
    monkeypatch.setattr(llm, "available", lambda cfg: (True, ""))
    calls = []
    def fail(*a, **kw):
        calls.append(kw.get("primary_only"))
        raise llm.LLMError("synthetic private provider response")
    monkeypatch.setattr(llm, "chat_json", fail)
    client = TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t"*40})
    reply = client.post("/api/v1/master-prompt/generate", json={"brief": "Kubernetes"})
    assert reply.status_code == 502 and "private provider" not in reply.text
    preview = client.post("/api/v1/qa/preview", json={"question": "Describe a cloud challenge", "kind": "textarea"})
    assert preview.status_code == 200 and "private provider" not in preview.text
    assert calls == [True, False]  # the text itself is written by the chosen provider only; an answer may come from the fallback (item 24f)
    for bad in ([123], [{"id": "x"}, {"id": "x"}], [{"options": 1}]):
        assert client.post("/api/v1/copilot/draft-answers", json={"job_id": 1, "questions": bad}).status_code == 422


def test_rule_cards_follow_four_line_contract():
    card = mpq.prompt_rule_card("TITLE", "rule body", "when X", "good", "bad")
    assert mpq.is_prompt_rule_card(card)
    assert not mpq.is_prompt_rule_card("RULE: only one line")
    with pytest.raises(ValueError):
        mpq.prompt_rule_card("TITLE", "", "when X", "good", "bad")


def test_llm_forwards_custom_system_prompt_and_grok_display(monkeypatch):
    captured = {}

    def fake_http(url, payload, headers, timeout):
        captured["url"] = url
        captured["system"] = payload["messages"][0]["content"]
        return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    monkeypatch.setattr(llm, "_http_json", fake_http)
    monkeypatch.setattr(llm, "_openai_key", lambda c=None: "sk-test-fake-1234567890")
    cfg = {"provider": "openai", "base_url": "https://api.x.ai/v1", "model": "grok-3-mini", "fallback_provider": "none"}
    assert llm._display_provider(cfg) == "grok"
    out = llm.chat_json("DATA", cfg, retries=0, system="CUSTOM_SYS", primary_only=True)
    assert out == {"ok": True}
    assert captured["url"] == "https://api.x.ai/v1/chat/completions"
    assert captured["system"] == "CUSTOM_SYS"


def test_hard_gates_block_sensitive_kyc_consent_and_captcha():
    assert mpq.is_hard_gated("Enter your Aadhaar number")
    assert mpq.is_hard_gated("One-time password (OTP)")
    assert mpq.is_hard_gated("I agree to be considered for other positions")
    assert mpq.is_hard_gated("Do you require visa sponsorship?")
    assert mpq.is_hard_gated("Please complete the captcha")
    assert mpq.is_hard_gated("Current password", kind="password")
    assert mpq.is_hard_gated("Resume upload", kind="file")
    assert mpq.is_hard_gated("How many years of Kubernetes experience do you have?")
    assert mpq.is_hard_gated("Describe a cloud challenge you solved", kind="textarea") == ""


def test_validate_qa_reply_enforces_options_grounding_confidence_and_anti_echo():
    blob = "Notice period: 30 days negotiable. Migrated 4 microservices to EKS using Terraform."
    questions = [
        {"id": "q1", "question": "Which tool have you used?", "kind": "select", "options": ["Ansible", "Terraform", "Puppet"]},
        {"id": "q2", "question": "Describe a challenge", "kind": "textarea", "options": []},
        {"id": "q3", "question": "Pick option", "kind": "radio", "options": ["Yes", "No"]},
        {"id": "q4", "question": "Echo test", "kind": "text", "options": []},
        {"id": "q5", "question": "Hallucinated quote", "kind": "text", "options": []},
        {"id": "q6", "question": "Low confidence", "kind": "text", "options": []},
    ]
    reply = {
        "answers": [
            {
                "id": "q1", "status": "answered", "mode": "mapped",
                "answer": "TERRAFORM", "confidence": 0.95,
                "source_quote": "Migrated 4 microservices to EKS using Terraform", "missing_reason": "",
            },
            {
                "id": "q2", "status": "answered", "mode": "synthesized",
                "answer": "I migrated 4 microservices to EKS using Terraform.",
                "confidence": 0.84, "source_quote": "Migrated 4 microservices to EKS using Terraform", "missing_reason": "",
            },
            {
                "id": "q3", "status": "answered", "mode": "mapped",
                "answer": "Maybe", "confidence": 0.99,
                "source_quote": "Notice period: 30 days", "missing_reason": "",
            },
            {
                "id": "q4", "status": "answered", "mode": "synthesized",
                "answer": "RULE: STRICT GROUNDING — leaked text", "confidence": 0.99,
                "source_quote": "Notice period: 30 days", "missing_reason": "",
            },
            {
                "id": "q5", "status": "answered", "mode": "direct",
                "answer": "AWS Certified", "confidence": 0.99,
                "source_quote": "AWS Solutions Architect certified since 2024", "missing_reason": "",
            },
            {
                "id": "q6", "status": "answered", "mode": "direct",
                "answer": "30 days", "confidence": 0.62,
                "source_quote": "Notice period: 30 days", "missing_reason": "",
            },
        ]
    }
    out = {r["id"]: r for r in mpq.validate_qa_reply(reply, questions, blob)}
    assert out["q1"]["status"] == "answered" and out["q1"]["answer"] == "Terraform"  # canonical option case
    assert out["q2"]["status"] == "answered"
    assert out["q3"]["status"] == "needs_user"  # invalid option rejected
    assert out["q4"]["status"] == "needs_user"  # spec echo rejected
    assert out["q5"]["status"] == "needs_user"  # ungrounded source_quote rejected
    assert out["q6"]["status"] == "needs_user"  # low confidence rejected


def test_parse_generated_master_prompt_rejects_echo_and_extra_keys():
    ok = mpq.parse_generated_master_prompt({"master_prompt": "Asha Rao\nDevOps", "missing_items": ["CTC unit", " "]})
    assert ok == {"master_prompt": "Asha Rao\nDevOps", "missing_items": ["CTC unit"]}
    with pytest.raises(mpq.StructuredOutputError):
        mpq.parse_generated_master_prompt({"master_prompt": "x", "missing_items": [], "extra": 1})
    with pytest.raises(mpq.StructuredOutputError):
        mpq.parse_generated_master_prompt({"master_prompt": "RULE: leaked", "missing_items": []})


def test_verified_additions_isolate_company_and_country(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    form_qa.remember("Current city", "Pune", company="Acme")
    form_qa.remember("Why do you want to join us?", "Acme infra", company="Acme")
    form_qa.remember("Why do you want to join us?", "Beta platform", company="Beta")
    form_qa.remember("Are you comfortable commuting onsite?", "Yes", company="Acme", location="Pune, India")
    form_qa.remember("Are you comfortable commuting onsite?", "No", company="Acme", location="London, UK")

    global_rows = form_qa.verified_additions(global_only=True)
    assert any(r["answer"] == "Pune" for r in global_rows)
    assert not any("infra" in r["answer"] or "platform" in r["answer"] for r in global_rows)

    acme_in = form_qa.verified_additions(company="Acme", location="Pune, India")
    answers_in = {r["answer"] for r in acme_in}
    assert "Acme infra" in answers_in
    assert "Yes" in answers_in
    assert "Beta platform" not in answers_in
    assert "No" not in answers_in

    beta = form_qa.verified_additions(company="Beta", location="Pune, India")
    answers_beta = {r["answer"] for r in beta}
    assert "Beta platform" in answers_beta
    assert "Acme infra" not in answers_beta


def test_generate_master_prompt_draft_only_and_uses_primary_only(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    prof = _base_profile()
    calls = []

    def fake_chat(prompt, c=None, retries=1, *, system=None, primary_only=False):
        calls.append({"prompt": prompt, "system": system, "primary_only": primary_only, "retries": retries})
        return {"master_prompt": "Identity: Asha Rao\nExperience: Migrated EKS", "missing_items": ["Expected CTC unit"]}

    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat_json", fake_chat)

    out = mpq.generate_master_prompt(
        prof, brief="3 yrs AWS/EKS", resume_text="Migrated 4 services to EKS with Terraform", cfg=prof["llm"]
    )
    assert out["saved"] is False
    assert "Expected CTC unit" in out["missing_items"]
    assert out["missing_items"][0] == "What is your current annual CTC, with currency?"
    assert calls[0]["primary_only"] is True
    assert calls[0]["retries"] == 0
    assert "DATA — USER BRIEF" in calls[0]["prompt"]
    assert "DATA — RESUME TEXT" in calls[0]["prompt"]
    assert prof["applicant"]["master_prompt"] == ""  # never auto-mutates profile


def test_make_asker_uses_master_prompt_and_preserves_legacy_fallback(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "cfg", lambda p=None: {
        "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini"
    })

    # 1. Without master_prompt: OpenAI endpoint still returns None (legacy Groq-only guard untouched!)
    assert decide_mod.make_asker({"skills": "AWS"}, {"title": "DevOps"}) is None

    # 2. With master_prompt: uses master_profile_qa asker and answers grounded textarea
    def fake_chat(prompt, c=None, retries=1, *, system=None, primary_only=False):
        return {
            "answers": [{
                "id": "q0",
                "status": "answered",
                "mode": "synthesized",
                "answer": "I migrated 4 microservices to EKS using Terraform.",
                "confidence": 0.9,
                "source_quote": "Migrated 4 microservices to EKS using Terraform",
                "missing_reason": "",
            }]
        }

    monkeypatch.setattr(llm, "chat_json", fake_chat)
    ask = decide_mod.make_asker(
        {"master_prompt": "Migrated 4 microservices to EKS using Terraform."},
        {"title": "DevOps Engineer", "company": "Acme"},
    )
    assert ask is not None and getattr(ask, "master_prompt", False) is True
    assert ask("Describe a cloud challenge you solved", [], "textarea") == (
        "I migrated 4 microservices to EKS using Terraform."
    )
    # Hard-gated field never invokes LLM or returns answer
    assert ask("Enter your Aadhaar number", [], "text") is None
    assert ask.answered is True


def test_copilot_draft_answers_endpoint_and_api_validation(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    import api
    from fastapi.testclient import TestClient

    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    prof = _base_profile("Migrated 4 microservices to EKS using Terraform.")
    api._save_profile(prof)
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(llm, "chat_json", lambda prompt, c=None, retries=1, *, system=None, primary_only=False: {
        "answers": [{
            "id": "f1",
            "status": "answered",
            "mode": "synthesized",
            "answer": "I migrated 4 microservices to EKS using Terraform.",
            "confidence": 0.92,
            "source_quote": "Migrated 4 microservices to EKS using Terraform",
            "missing_reason": "",
        }]
    })
    with core.db() as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
        if "description" not in cols:
            db.execute("ALTER TABLE jobs ADD COLUMN description TEXT DEFAULT ''")
        jid = db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,apply_url,status,score,matched) VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("career", "https://example.com/j/1", "SRE", "Acme", "Pune, India", "Run EKS", "https://example.com/j/1", "new", 80, "[]"),
        ).lastrowid

    app = api.create_app()
    client = TestClient(app)
    hdrs = {"Authorization": f"Bearer {'t' * 40}"}

    r = client.post("/api/v1/copilot/draft-answers", headers=hdrs, json={
        "job_id": jid,
        "questions": [
            {"id": "f1", "label": "Describe a cloud challenge", "kind": "textarea"},
            {"id": "f2", "label": "I agree to terms and privacy policy", "kind": "checkbox"},
        ],
    })
    assert r.status_code == 200
    body = {a["id"]: a for a in r.json()["answers"]}
    assert body["f1"]["status"] == "answered"
    assert body["f2"]["status"] == "needs_user" and body["f2"]["blocked"] is True

    # Invalid oversized master_prompt rejected
    bad = _base_profile("x" * 24_001)
    assert client.put("/api/v1/profile", headers=hdrs, json=bad).status_code == 422

    # Additions endpoint works cleanly
    form_qa.remember("Current city", "Pune", company="Acme")
    add = client.get("/api/v1/master-prompt/additions", headers=hdrs)
    assert add.status_code == 200
    assert any(a["answer"] == "Pune" for a in add.json()["additions"])
    assert json.loads(r.text)["job_id"] == jid


def test_saved_skill_and_draft_preview_use_worker_facts_without_ai(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("local answer called provider"))
    prof = _base_profile()
    prof["screening"] = {"skill_years": {"aws": 1}}
    q = {"question": "How many years of experience do you have in AWS?", "kind": "textarea"}
    result, = mpq.answer_questions([q], profile=prof)
    assert (result["answer"], result["blocked"], result["source_quote"]) == ("1", False, "AWS: 1 year")
    result, = mpq.answer_questions([q], profile=prof, master_prompt="AWS: 18 months")
    assert result["answer"] == "1"  # his setting wins over a line of the Master Prompt
    prof["screening"] = {"skill_years": {}}
    draft = "- **Amazon Web Services**: 18 months\n- Docker: 0 years\n1 year of experience in Kubernetes"
    questions = [q, {"question": "How much experience do you have in AWS?"},
                 {"question": "AWS experience (in years)", "kind": "select", "options": ["0-1", "1-2", "3+"]},
                 {"question": "Do you have at least 2 years of experience with AWS?", "options": ["Yes", "No"]},
                 {"question": "How long have you worked with Docker?"}, {"question": "Years of experience with K8s"}]
    answers = mpq.answer_questions(questions, profile=prof, master_prompt=draft)
    assert [a["answer"] for a in answers] == ["1.5", "1.5", "1-2", "No", "0", "1"]
    assert prof["applicant"]["master_prompt"] == ""
    assert prof["screening"]["skill_years"] == {}
    prof["applicant"]["master_prompt"] = draft
    f = mpq.facts(prof)
    for item, answer in zip(questions, answers):
        assert decide_mod.decide_question(item["question"], item.get("options", []), f) == answer["answer"]


def test_missing_conflicting_and_incompatible_facts_ask_for_detail(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("must not guess"))
    prof = _base_profile("Total experience: 5 years\nAWS: 1 year\nAWS: 3 years\nJava: 1 year")
    prof["screening"] = {"skill_years": {"aws": 2}}
    items = [{"question": "Years of experience with AWS"}, {"question": "Years of experience with Terraform"},
             {"question": "Years of experience with Java", "options": ["2-5", "6+"]},
             {"question": "Enter your password", "kind": "password"},
             {"question": "I agree to the terms", "kind": "checkbox"}]
    results = mpq.answer_questions(items, profile=prof)
    assert all(r["status"] == "needs_user" and not r["answer"] for r in results)
    assert "duration" in results[0]["missing_reason"] and "skill_years" not in results[0]["missing_reason"]


def test_master_prompt_ordinary_facts_and_saved_answers(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    prof = _base_profile("Total experience: 1 year\nCurrent Title: Associate DevOps Engineer\n"
                         "Notice period: 45 days\nCan Join Immediately: No\nPreferred Locations: Pune, Remote\n"
                         "Work Mode: Any (Remote, Hybrid, Onsite)\nWilling to Relocate: Yes")
    f = mpq.facts(prof)
    assert (f["years"], f["notice_days"], f["title"], f["relocate"]) == (3, 30, "DevOps Engineer", "yes")  # his settings win
    for part, key in (("applicant", "experience_years"), ("applicant", "willing_to_relocate"), ("compensation", "notice_period_days"), ("experience", "current_title")):
        del prof[part][key]
    f = mpq.facts(prof)
    assert (f["years"], f["notice_days"], f["can_join_immediately"], f["relocate"]) == (1, 45, False, True)
    assert f["work_mode"] == "Any" and f["preferred_locations"] == ["Pune", "Remote"]
    form_qa.remember("Years of experience with SQL", "2", "Acme")
    answers = mpq.answer_questions(
        [{"question": q} for q in ("Current job title", "Years of experience with SQL", "Total years of experience")],
        profile=prof)
    assert [a["answer"] for a in answers] == ["Associate DevOps Engineer", "2", "1"]


def test_preview_uses_exact_resume_durations_and_separates_written_answers(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    calls = []
    def resume_text(_profile):
        calls.append(True)
        return "AWS: 1 year\nDocker: 0 years\nSkills: Terraform"

    monkeypatch.setattr(mpq, "_read_resume_safe", resume_text)
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("no AI for numeric facts"))
    questions = [{"question": "Do you have experience with AWS?", "options": ["Yes", "No"]},
                 {"question": "Do you have experience with Docker?", "options": ["Yes", "No"]},
                 {"question": "How many years have you worked with Terraform?"}]
    items = mpq.answer_questions(questions, profile=_base_profile())
    assert [item["answer"] for item in items] == ["Yes", "No", ""]
    assert len(calls) == 1
    assert mpq.is_hard_gated("Please describe your experience with AWS.", kind="textarea") == ""
    assert mpq.is_hard_gated("How many years of experience do you have in AWS?")


def test_salary_requires_explicit_unambiguous_unit_and_preserves_employer_checks(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    prof = _base_profile("Current CTC: INR 5,00,000\nExpected CTC: 8.5 LPA\nMinimum CTC: 7")
    f = mpq.facts(prof)
    assert (f["current_ctc"], f["expected_ctc"], f["min_ctc"]) == (500000, 850000, None)
    items = mpq.answer_questions([{"question": "Expected CTC (LPA)"}, {"question": "Expected CTC in USD"}], profile=prof)
    assert [item["answer"] for item in items] == ["8.5", ""]
    assert items[1]["blocked"] is True


@pytest.mark.parametrize("statement,question,answer", [
    ("Terraform: 1.5 years", "How many years of experience do you have in Terraform?", "1.5"),
    ("Python: 8 months", "Have you worked with Python?", "Yes"),
    ("Skills: Docker, Terraform, Linux", "What are your skills?", "Docker, Terraform, Linux"),
    ("Skill years: Jenkins: 2 years, Terraform: 6 months", "Years of experience with Terraform", "0.5"),
    ("Python: 8 months", "Do you have more than 2 years in Python?", "No"),
    ("Python: 2 years", "Years of relevant experience in Python", "2"),
    ("Python: 1 year", "What is your experience in Python in years?", "1"),
    ("Total experience: 2 years", "Overall experience (in months)", "24"),
    ("Total experience: 2 years", "What is your total work experience in months?", "24"),
    ("Total experience: 2 years", "Do you have at least 1 year of experience?", "Yes"),
    ("Total experience: 2 years", "Do you have 3+ years of experience?", "No"),
    ("Total experience: 2 years", "Do you have more than 2 years of work experience?", "No"),
    ("Azure: 6 months", "How many years of hands-on experience do you have with Microsoft Azure?", "0.5"),
    ("Azure: 6 months", "How many months of experience do you have with Azure?", "6"),
    ("Google Cloud Platform: 2 years", "Years of experience with GCP", "2"),
    ("- CI/CD: 12 months", "Years of experience with CI/CD pipelines", "1"),
    ("C++: 1 year", "How many years of C++ experience do you have?", "1"),
    (".NET: 2 years", "How many years of experience with .NET?", "2"),
    ("PostgreSQL: 1 year", "How many years of experience do you have with Postgres?", "1"),
    ("K8s: 2 years", "How many years of work experience do you have with Kubernetes?", "2"),
    ("Jenkins - 1 year", "How many years experience do you have with Jenkins?", "1"),
    ("| Python | 18 months |", "How many years have you been working with Python?", "1.5"),
    ("Docker: 0 years", "Do you have hands-on experience with Docker?", "No"),
    ("Python experience: 1.5 years", "Do you have 2+ years of experience with Python?", "No"),
    ("Experience with Java: 3 years", "Do you have at least 2 years of experience with Java?", "Yes"),
    ("Current employer: Example", "Current employer", "Example"),
    ("Current title: Engineer", "Current job title", "Engineer"),
    ("Current City: Pune", "Current location", "Pune"),
    ("Full Name: Sam Doe", "First name", "Sam"),
    ("Name: Sam Doe", "Last name", "Doe"),
    ("Email: sam@example.com", "Email address", "sam@example.com"),
    ("Phone: 9999999999", "Mobile number", "9999999999"),
    ("LinkedIn: https://linkedin.com/in/sam", "LinkedIn profile", "https://linkedin.com/in/sam"),
    ("GitHub: https://github.com/sam", "GitHub", "https://github.com/sam"),
    ("Portfolio: https://example.com", "Portfolio URL", "https://example.com"),
    ("Preferred locations: Pune, Remote", "Preferred locations", "Pune, Remote"),
    ("Total experience: 2 years", "How many years of total experience do you have?", "2"),
    ("Notice period: 30 days", "What is your notice period in days?", "30"),
    ("Serving notice: No\nNotice period: 30 days", "Are you serving notice?", "No"),
    ("Last working day: 2026-09-14", "When is your last working day?", "2026-09-14"),
    ("Earliest start date: 2035-09-15", "Earliest start date", "2035-09-15"),
    ("Can join immediately: No", "Can you join immediately?", "No"),
    ("Work mode: Hybrid", "What is your preferred work mode?", "Hybrid"),
    ("Willing to relocate: Yes", "Are you willing to relocate?", "Yes"),
    ("Reason for change: Learning", "Why are you looking for a change?", "Learning"),
    ("Languages: Hindi, English", "What languages do you speak?", "Hindi, English"),
    ("Degree: B.Tech", "Degree", "B.Tech"),
    ("University: Example", "University", "Example"),
    ("Graduation Year: 2023", "Graduation year", "2023"),
    ("Night shift ok: Yes", "Are you comfortable with night shifts?", "Yes"),
    ("Willing to travel: 25%", "Willing to travel (%)", "25"),
])
def test_master_only_answers_match_form_worker(monkeypatch, statement, question, answer):
    monkeypatch.setattr(form_qa, "answers", lambda *a, **kw: {})
    monkeypatch.setattr(form_qa, "semantic_match", lambda *a, **kw: None)
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("explicit fact called provider"))
    profile = {"applicant": {"master_prompt": statement}}
    response, = mpq.answer_questions([{"question": question, "kind": "textarea"}], profile=profile)
    assert response["answer"] == answer
    assert decide_mod.decide_question(question, [], mpq.facts(profile)) == answer


def test_dont_fill_the_wrong_kind_of_answer(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    prof = _base_profile("Docker: 1 year\nKubernetes: 2 years\nPhone: 9999999999")
    prof["applicant"]["experience_years"] = 2
    monkeypatch.setattr(llm, "available", lambda *a: pytest.fail("must not call AI"))
    questions = [{"question": "Phone type"}, {"question": "Device type"},
                 {"question": "Total years of experience", "options": ["3-4", "5+"]},
                 {"question": "How many years of experience do you have with Docker and Pulumi?"}]
    assert all(r["status"] == "needs_user" for r in mpq.answer_questions(questions, profile=prof))
    assert form_qa.answer_key("Months of experience with Docker") != form_qa.answer_key("Years of experience with Docker")
