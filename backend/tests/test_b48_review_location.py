"""B48 review H1 (office / hybrid wording abroad follows the place rule) and L4 (country searches first)."""
from __future__ import annotations

import pytest

import autopilot
from test_b46_sends import li_bot  # noqa: F401 - pytest fixture

PROF = {"applicant": {"location": {"country": "India", "city": "Pune"}}, "search": {"locations": ["Pune", "Remote"]}}


# ---------------------------------------------------------------- H1
@pytest.mark.parametrize("location", [
    "Hybrid remote in London, UK",
    "London, UK (Hybrid, 2 days remote)",
    "On-site - Berlin, remote possible",
    "New York (Hybrid / Remote)",
    "Berlin, Germany - not fully remote",
    "Office-based in Paris, France, remote Fridays",
    "Partially remote - Toronto, Canada",
])
def test_office_or_hybrid_wording_abroad_follows_the_place_rule(location):
    assert autopilot.location_mismatch(PROF, {"location": location}) == "location outside search preferences"


@pytest.mark.parametrize("location", [
    "London (Hybrid); Remote - US",
    "Remote - US",
    "Remote - Anywhere",
    "Argentina - Remote",
    "Remote (US, APAC)",
    "Pune, India (Hybrid, 2 days remote)",
])
def test_plain_or_separate_remote_option_stays_eligible(location):
    assert autopilot.location_mismatch(PROF, {"location": location}) == ""


@pytest.mark.parametrize("location", ["Hybrid remote in London, UK", "New York (Hybrid / Remote)"])
def test_linkedin_card_with_hybrid_wording_abroad_is_skipped(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: PROF)
    assert li_bot.location_skip(location)


def test_linkedin_card_with_separate_remote_option_is_applied(li_bot, monkeypatch):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: PROF)
    assert li_bot.location_skip("London (Hybrid); Remote - US") == ""


# ---------------------------------------------------------------- L4
def test_linkedin_runs_all_country_searches_before_worldwide_remote(li_bot, monkeypatch):
    monkeypatch.setitem(li_bot.config.SEARCH, "keywords", ["DevOps", "SRE"])
    assert li_bot.search_plan() == [("DevOps", False), ("SRE", False), ("DevOps", True), ("SRE", True)]
