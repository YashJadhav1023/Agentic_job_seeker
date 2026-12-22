"""TDD tests for R16 PDF bugs (separate branch from Codex naukri-recovery):
1. Postal code filled directly from Candidate Profile (server_apply zip_code + career_apply_decide).
2. F2F / face-to-face / in-person interview questions always ask the user with the job's location (never auto-reused).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HUB_DIR = Path(__file__).resolve().parents[1] / "hub"
if str(HUB_DIR) not in sys.path:
    sys.path.insert(0, str(HUB_DIR))

import career_apply_decide
import career_apply_fields
import form_qa
import server_apply


@pytest.mark.parametrize(
    "label",
    [
        "Postal Code / Zip Code / Pin Code / EIR Code",
        "Postal code",
        "ZIP Code",
        "ZIP",
        "Eircode",
        "Pincode",
        "Pin Code",
        "Postcode",
    ],
)
def test_postal_code_filled_from_candidate_profile_first(label):
    field = {"kind": "text", "label": label, "required": True}
    facts = {
        "postal_code": "411001",
        "qa": {form_qa.answer_key(label): "999999"},  # profile must win over vault
    }
    action, value, _note = career_apply_decide.decide(field, facts, {"location": "Pune, India"})
    assert action == "fill"
    assert value == "411001"


def test_server_apply_location_includes_postal_code():
    profile = {
        "applicant": {
            "name": "Test User",
            "location": {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411001"},
        }
    }
    loc = server_apply._location(profile)
    assert loc["postal_code"] == "411001"


@pytest.mark.parametrize(
    "label",
    [
        "Are you available for F2F interview on 19th Dec'26?",
        "Are you willing to attend a face-to-face interview?",
        "Can you join an in-person interview at our office?",
    ],
)
def test_f2f_interview_always_asks_with_job_location_and_ignores_vault(label):
    field = {
        "kind": "select",
        "label": label,
        "required": True,
        "options": [{"text": "Yes", "value": "yes"}, {"text": "No", "value": "no"}],
    }
    facts = {
        "qa": {form_qa.answer_key(label): "Yes"},  # must NOT reuse old F2F answer
    }
    action, _val, note = career_apply_decide.decide(field, facts, {"location": "Pune, Maharashtra"})
    assert action == "unresolved"
    assert "Pune, Maharashtra" in note
    assert form_qa.is_sensitive(label) is True
    assert career_apply_fields.intent(field) == "f2f_interview"


@pytest.mark.parametrize("kind,attrs", [
    ("checkbox", {"checked": True}), ("checkbox", {}), ("select", {"value": "yes"}),
    ("radio", {"checked": True}), ("text", {"value": "Yes"}), ("text", {"required": False}),
])
def test_interview_prompts_even_if_optional_or_prefilled(kind, attrs):
    label = "Can you attend an in-person interview?"
    field = {"kind": kind, "label": label, "required": True, **attrs}
    facts = {"qa": {form_qa.answer_key(label): "Yes"}}
    action, value, note = career_apply_decide.decide(field, facts, {"location": "Mumbai"})
    assert (action, value) == ("unresolved", None)
    assert "Mumbai" in note


def test_postal_does_not_confuse_security_pin_with_address():
    for label in ("Enter security PIN", "Verification PIN code", "One-time PIN code"):
        assert career_apply_fields.intent({"kind": "text", "label": label}) != "postal_code"
