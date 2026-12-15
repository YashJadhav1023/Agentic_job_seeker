"""Findings from the OpenQodex review of the round 7 branch (15 Dec 2026)."""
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


def test_negated_free_text_authorization_is_not_a_yes():
    # Review 3: a country named in negated prose ("not authorized", "need visa sponsorship") is not authorized.
    q = "Are you legally authorized to work in the UK?"
    for prose in ("Not authorized to work in the UK", "Indian citizen; need visa sponsorship for UK",
                  "Authorized to work in India but not in the UK"):
        assert decide_question(q, ["Yes", "No"], india_facts(work_authorization=prose)) == "No", prose
        no_home = facts({"applicant": {"work_authorization": prose, "requires_sponsorship": "No"}})
        assert decide_question(q, ["Yes", "No"], no_home) == "No", prose
    assert decide_question("Are you authorized to work in India?", ["Yes", "No"],
                           india_facts(work_authorization="Authorized to work in India but not in the UK")) == "Yes"


def test_positive_free_text_authorization_keeps_its_countries():
    # Review 4: "no", "visa" or "permit" in a positive statement must not drop the countries it grants.
    for prose, asked in (("Authorized to work in the US and UK, no sponsorship needed", ("UK", "US")),
                         ("UK work permit holder", ("UK",)),
                         ("Authorized to work in India and the UK", ("UK",))):
        for country in asked:
            q = f"Are you legally authorized to work in the {country}?"
            assert decide_question(q, ["Yes", "No"], india_facts(work_authorization=prose)) == "Yes", (prose, country)
    # "do not need" / "not requiring" sponsorship is a positive statement too.
    for prose, country in (("I do not need sponsorship to work in the UK", "UK"),
                           ("Not requiring sponsorship for US", "US"),
                           ("No need for a visa to work in the UK", "UK")):
        q = f"Are you legally authorized to work in the {country}?"
        assert decide_question(q, ["Yes", "No"], india_facts(work_authorization=prose)) == "Yes", prose


def test_bare_us_in_the_profile_still_means_the_united_states():
    # Re-review finding: the pronoun guard is for question wording, not for the profile's own values.
    q = "Are you legally authorized to work in the US?"
    assert decide_question(q, ["Yes", "No"], india_facts(work_authorization="US citizen")) == "Yes"
    assert decide_question(q, ["Yes", "No"], india_facts(work_authorization={"US": "Yes"})) == "Yes"
    us_home = facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No",
                                   "location": {"country": "US"}}})
    assert decide_question(q, ["Yes", "No"], us_home) == "Yes"
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], us_home) == "No"
