"""Tests for unitless INR salary/CTC handling in career_apply_fields."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import career_apply_fields as caf


PROFILE = {
    "applicant": {
        "name": "Test Candidate",
        "email": "candidate@example.invalid",
        "location": {"city": "Pune", "state": "Maharashtra", "country": "India"},
    },
    "compensation": {
        "current_ctc_inr": 450000,
        "expected_ctc_inr": 800000,
        "min_ctc_inr": 650000,
        "notice_period_days": 30,
    },
}


def test_unitless_ctc_with_india_posting_returns_profile_inr():
    india_job = {"location": "Bengaluru, Karnataka, India"}
    assert caf.money(450000, "* What is your current CTC?", india_job) == "450000"
    assert caf.money(450000, "* What is your current CTC?", {"country": "India"}) == "450000"
    assert caf.money(450000, "* What is your current CTC?", location="Pune, India") == "450000"
    assert caf.money(450000, "* What is your current CTC?", country="India") == "450000"
    assert caf.money(450000, "* What is your current CTC?", page_text="Compensation in INR per annum") == "450000"
    assert caf.money(450000, "* What is your current CTC?", page_text="Salary: Rs. 6,00,000") == "450000"
    assert caf.money(450000, "* What is your current CTC?", page_text="Package up to 10 LPA") == "450000"
    assert caf.money(450000, "* What is your current CTC?", page_text="Budget ₹ 8,00,000") == "450000"
    assert caf.money(0, "* What is your current CTC?", india_job) == "0"


def test_unitless_ctc_without_india_signal_or_with_us_posting_returns_none():
    assert caf.money(450000, "* What is your current CTC?") is None
    assert caf.money(450000, "* What is your current CTC?", {}) is None
    assert caf.money(450000, "* What is your current CTC?", {"location": "Austin, TX, United States"}) is None
    assert caf.money(450000, "* What is your current CTC?", {"country": "US"}) is None
    assert caf.money(450000, "* What is your current CTC?", {"location": "Indiana, United States"}) is None
    assert caf.money(800000, "What is your expected CTC?", {"location": "San Francisco, CA"}) is None
    assert caf.money(650000, "Minimum salary", {"country": "United Kingdom"}) is None


@pytest.mark.parametrize("label", [
    "Current CTC ($)",
    "Expected salary (USD)",
    "What is your expected salary in USD?",
    "Current salary $/year",
    "Minimum CTC (EUR)",
    "Expected salary (GBP)",
])
def test_foreign_currency_in_label_returns_none_even_for_india_posting(label):
    assert caf.money(800000, label, {"location": "Bengaluru, India", "country": "India"}, page_text="INR") is None


def test_foreign_currency_on_page_fails_closed():
    assert caf.money(450000, "* What is your current CTC?", page_text="Base salary $120,000 USD") is None
    assert caf.money(450000, "* What is your current CTC?", {"location": "Bengaluru, India"}, page_text="Budget USD 50000") is None


def test_explicit_lpa_or_rupee_sign_keeps_existing_behavior():
    assert caf.money(600000, "Expected CTC (LPA)") == "6"
    assert caf.money(650000, "Current CTC in LPA") == "6.5"
    assert caf.money(600000, "Expected CTC (₹)") == "600000"
    assert caf.money(600000, "Current salary ₹") == "600000"
    assert caf.money(600000, "Expected CTC (INR per annum)") == "600000"
    assert caf.money(600000, "Expected monthly salary (INR)") == "50000"
    assert caf.money(0, "Current CTC in LPA") == "0"


def test_expected_and_minimum_variants_and_facts():
    F = caf.facts(PROFILE)
    india = {"location": "Hyderabad, India"}
    us = {"location": "New York, NY, US"}

    assert F["current_ctc"] == 450000
    assert F["expected_ctc"] == 800000
    assert F["min_ctc"] == 650000

    assert caf.intent({"kind": "text", "label": "* What is your current CTC?"}) == "current_ctc"
    assert caf.intent({"kind": "text", "label": "What is your expected CTC?"}) == "expected_ctc"
    assert caf.intent({"kind": "text", "label": "What is your minimum CTC?"}) == "min_ctc"
    assert caf.intent({"kind": "text", "label": "Minimum salary required"}) == "min_ctc"

    assert caf.money(F["expected_ctc"], "What is your expected CTC?", india) == "800000"
    assert caf.money(F["expected_ctc"], "Desired salary", india) == "800000"
    assert caf.money(F["min_ctc"], "What is your minimum CTC?", india) == "650000"
    assert caf.money(F["min_ctc"], "Minimum salary", india) == "650000"

    assert caf.money(F["expected_ctc"], "What is your expected CTC?", us) is None
    assert caf.money(F["min_ctc"], "What is your minimum CTC?", us) is None


def test_missing_profile_value_returns_none():
    F = caf.facts({"applicant": {"name": "Test Candidate"}, "compensation": {}})
    india = {"location": "Pune, India"}
    assert F["current_ctc"] is None
    assert F["expected_ctc"] is None
    assert F["min_ctc"] is None
    assert caf.money(F["current_ctc"], "* What is your current CTC?", india) is None
    assert caf.money(F["expected_ctc"], "Expected CTC", india) is None
    assert caf.money(F["min_ctc"], "Minimum CTC", india) is None
    assert caf.money("", "* What is your current CTC?", india) is None
    assert caf.money(None, "Expected CTC (LPA)", india) is None
