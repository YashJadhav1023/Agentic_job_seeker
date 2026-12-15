"""Findings from the OpenQodex review of the round 7 branch (15 Dec 2026)."""
import pytest

from career_apply_decide import decide_question
from career_apply_fields import facts


def india_facts(**applicant):
    return facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No",
                                "location": {"country": "India"}, **applicant}})


def test_pronoun_us_is_not_the_united_states():
    # Finding 1: "us" as a pronoun must not turn an India question into a United States one.
    f = india_facts()
    assert decide_question("Please let us know: are you legally authorized to work in India?", ["Yes", "No"], f) == "Yes"
    assert decide_question("Tell us: are you authorized to work in India?", [], f) == "Yes"
    # The country, written the usual ways, still counts.
    for wording in ("in the US", "in the U.S.", "in the USA", "in the United States", "in US"):
        assert decide_question(f"Are you authorized to work {wording}?", ["Yes", "No"], f) == "No", wording


def test_unknown_home_country_asks_instead_of_saying_no():
    # Possible issue 2: with no country in the profile the bot cannot know; it must not claim "No".
    f = facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No"}})
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], f) is None
    assert decide_question("Are you authorized to work?", [], f) == "Yes"


def test_past_employer_matches_without_legal_suffixes():
    # Possible issue 3: "Google India Pvt Ltd" in the work history is the same employer as "Google".
    f = facts({"experience": {"current_company": "Example Alpha",
                              "history": [{"company": "Google India Pvt Ltd"}, {"company": "Sony Music"},
                                          {"company": "Mahindra & Mahindra"}, {"company": "Larsen & Toubro"}]}})
    q = "Have you previously worked for us?"
    assert decide_question(q, [], f, {"company": "Google"}) == "Yes"
    assert decide_question(q, [], f, {"company": "Google LLC"}) == "Yes"
    assert decide_question(q, [], f, {"company": "Gamma Corp"}) == "No"
    # Re-review: a name that only shares words is a different employer; ask instead of guessing.
    for company in ("Sony Interactive Entertainment", "Tech Mahindra", "Larsen & Toubro Infotech"):
        assert decide_question(q, [], f, {"company": company}) is None, company


MIXED_PROSE = (  # reviews 3-5: wordings a regex cannot read safely; the bot must never guess Yes or No from them
    ("Not authorized to work in the UK", "UK"),
    ("Indian citizen; need visa sponsorship for UK", "UK"),
    ("Authorized to work in India but not in the UK", "UK"),
    ("Not authorized to work in the US, UK or Canada", "UK"),
    ("Authorized to work in India but not in the US, UK", "UK"),
    ("Authorized in India and not in the US", "US"),
    ("US citizen and not authorized to work in the UK", "US"),
    ("Need no sponsorship for UK", "UK"),
    ("India: yes, UK: no", "UK"),
    ("Authorized to work in the US and UK, no sponsorship needed", "UK"),
    ("UK work permit holder", "UK"),
    ("I do not need sponsorship to work in the UK", "UK"),
)


def test_mixed_free_text_authorization_asks_instead_of_guessing():
    for prose, country in MIXED_PROSE:
        q = f"Are you legally authorized to work in the {country}?"
        assert decide_question(q, ["Yes", "No"], india_facts(work_authorization=prose)) is None, prose
        no_home = facts({"applicant": {"work_authorization": prose, "requires_sponsorship": "No"}})
        assert decide_question(q, ["Yes", "No"], no_home) is None, prose


def test_free_text_authorization_still_answers_what_it_can():
    # Unclear text establishes no grant, so questions about either country need an answer from the applicant.
    f = india_facts(work_authorization="Authorized to work in India but not in the UK")
    assert decide_question("Are you authorized to work in India?", ["Yes", "No"], f) is None
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], f) is None
    uk_home = facts({"applicant": {"work_authorization": "Not authorized to work in the US, UK or Canada",
                                   "location": {"country": "UK"}}})
    assert decide_question("Are you legally authorized to work in the UK?", ["Yes", "No"], uk_home) is None
    # Review 6: past or future authorization is not a current right to work.
    for prose in ("Previously authorized to work in the UK", "Will be authorized to work in the UK after March"):
        assert decide_question("Are you legally authorized to work in the UK?", ["Yes", "No"],
                               india_facts(work_authorization=prose)) is None, prose
    assert decide_question("Are you legally authorized to work in the US?", ["Yes", "No"],
                           india_facts(work_authorization="US citizen")) == "Yes"


@pytest.mark.parametrize("residence, authorization, answers", [
    ("Canada", "Authorized to work in the UK", {"Canada": None, "UK": "Yes", "Japan": "No"}),
    ("Canada", {"UK": "Yes"}, {"Canada": None, "UK": "Yes", "Japan": "No"}),
    ("Canada", {"Canada": "No", "UK": "Yes"}, {"Canada": "No"}),
    ("Canada", None, {"Canada": None}),
    ("Canada", "Yes", {"Canada": "Yes", "Japan": "No"}),
    ("India", {"India": "Yes"}, {"India": "Yes"}),
    ("India", "Authorized to work in India and the UK", {"UK": "Yes", "Japan": "No"}),
    ("India", "Authorized to work in India but not in the UK", {"India": None, "UK": None, "Japan": None}),
])
def test_residence_is_not_authorization(residence, authorization, answers):
    applicant = {"location": {"country": residence}}
    if authorization is not None:
        applicant["work_authorization"] = authorization
    f = facts({"applicant": applicant})
    for country, expected in answers.items():
        assert decide_question(f"Are you authorized to work in {country}?", ["Yes", "No"], f) == expected, country


def test_dated_authorization_is_not_current():
    # Review 7 finding 1: a statement with an end date does not prove a current right to work.
    for prose in ("Authorized to work in the UK through December 2024", "Authorized to work in the UK until 2027",
                  "UK citizen, valid to 2030"):
        assert decide_question("Are you legally authorized to work in the UK?", ["Yes", "No"],
                               india_facts(work_authorization=prose)) is None, prose


def test_no_language_list_asks_instead_of_none():
    # Review 7 finding 2: with no languages recorded at all, an unknown language is asked, not "None".
    assert decide_question("Language skill (Japanese)", ["None", "Basic", "Fluent"], facts({})) is None
    assert decide_question("Language skill (Japanese)", [], facts({})) is None


def test_company_or_subsidiaries_question():
    # Review 7 finding 4: "our company or any of its subsidiaries" means the hiring company (and affiliates).
    q = "Have you ever been employed by our company or any of its subsidiaries?"
    worked = facts({"experience": {"history": [{"company": "Google India Pvt Ltd"}]}})
    assert decide_question(q, ["Yes", "No"], worked, {"company": "Google"}) == "Yes"
    other = facts({"experience": {"history": [{"company": "Gamma Corp"}]}})
    assert decide_question(q, ["Yes", "No"], other, {"company": "Google"}) is None  # affiliates unknown: ask


def test_unrecorded_language_never_claims_a_level():
    # A language missing from the profile needs an answer from the applicant.
    f = facts({"screening": {"languages": ["English - Fluent"]}})
    assert decide_question("Language skill (Japanese)", ["Basic", "Fluent", "Native"], f) is None
    assert decide_question("Language skill (Japanese)", ["None", "Basic", "Fluent"], f) is None
    plain = india_facts(work_authorization="Authorized to work in India and the UK")
    assert decide_question("Are you legally authorized to work in the UK?", ["Yes", "No"], plain) == "Yes"
    assert decide_question("Are you legally authorized to work in Japan?", ["Yes", "No"], plain) == "No"


def test_explicit_language_level_is_used():
    f = facts({"screening": {"languages": ["English - Fluent", "Japanese - None"]}})
    assert decide_question("Language skill (Japanese)", ["None", "Basic", "Fluent"], f) == "None"
    assert decide_question("Language skill (Japanese)", [], f) == "None"


def test_bare_us_in_the_profile_still_means_the_united_states():
    # Re-review finding: the pronoun guard is for question wording, not for the profile's own values.
    q = "Are you legally authorized to work in the US?"
    assert decide_question(q, ["Yes", "No"], india_facts(work_authorization="US citizen")) == "Yes"
    assert decide_question(q, ["Yes", "No"], india_facts(work_authorization={"US": "Yes"})) == "Yes"
    us_home = facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No",
                                   "location": {"country": "US"}}})
    assert decide_question(q, ["Yes", "No"], us_home) == "Yes"
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], us_home) == "No"
