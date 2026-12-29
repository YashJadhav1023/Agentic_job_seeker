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


def test_master_provider_error_stays_private_and_no_fallback(tmp_path, monkeypatch):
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
    assert calls == [True, True]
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
        {"id": "q1", "question": "Select notice bracket", "kind": "select", "options": ["Immediate", "15-30 days", "60+ days"]},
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
                "answer": "15-30 DAYS", "confidence": 0.95,
                "source_quote": "Notice period: 30 days negotiable", "missing_reason": "",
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
    assert out["q1"]["status"] == "answered" and out["q1"]["answer"] == "15-30 days"  # canonical option case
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
    assert out["missing_items"] == ["Expected CTC unit"]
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
