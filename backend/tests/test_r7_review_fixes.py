"""Findings from the OpenQodex review of the round 7 branch (15 Dec 2026)."""
import pytest

from career_apply_decide import decide, decide_question
from career_apply_fields import facts


# The owner's rule (contract section 10, decision 3): outside the countries the profile names he may not work without a
# sponsor. Without the rule nobody knows, and the question is asked.
OUTSIDE = {"sponsorship_needed_outside_authorized_countries": True}


def with_rule(f, expected="No"):
    return dict(f, answer_rules=OUTSIDE) if expected == "No" else f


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
        assert decide_question(f"Are you authorized to work {wording}?", ["Yes", "No"], with_rule(f)) == "No", wording


def test_unknown_home_country_asks_instead_of_saying_no():
    # Possible issue 2: with no country in the profile the bot cannot know; it must not claim "No".
    f = facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No"}})
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], f) is None
    # No country in the question, the posting or the profile: asked (contract section 10, decision 3), with one it is answered.
    assert decide_question("Are you authorized to work?", [], f) is None
    assert decide_question("Are you authorized to work?", [], india_facts(), {"location": "Pune, India"}) == "Yes"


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
        assert decide_question(f"Are you authorized to work in {country}?", ["Yes", "No"], with_rule(f, expected)) == expected, country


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
    assert decide_question("Are you legally authorized to work in Japan?", ["Yes", "No"], with_rule(plain)) == "No"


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
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], with_rule(us_home)) == "No"
    assert decide_question("Are you authorized to work in Japan?", ["Yes", "No"], us_home) is None


@pytest.mark.parametrize("label, attrs, expected", [
    pytest.param("Phone Number Country Code", {}, "+91", id="phone-number-code"),
    pytest.param("Mobile number country code", {}, "+91", id="mobile-number-code"),
    pytest.param("Country code", {"autocomplete": "tel-country-code"}, "+91", id="autocomplete"),
    pytest.param("Phone number", {"autocomplete": " TEL-COUNTRY-CODE "}, "+91", id="autocomplete-overrides-label"),
    pytest.param("Phone number", {}, "+91 98765 43210", id="plain-phone"),
    pytest.param("Phone number country code included with the number", {}, "+91 98765 43210",
                 id="inclusion-outside-brackets"),
    pytest.param("Mobile number (phone number country code)", {}, "+91 98765 43210", id="code-inside-brackets"),
])
def test_review_phone_calling_code(label, attrs, expected):
    field = {"kind": "text", "label": label, "required": True, **attrs}
    assert decide(field, {"phone": "+91 98765 43210"}, {})[:2] == ("fill", expected)


@pytest.mark.parametrize("question, current_company, job_company, expected", [
    pytest.param("Are you currently an employee of Acme?", "Beta Corp", "Acme", "No", id="different-current"),
    pytest.param("Are you currently an employee of Acme?", "Acme India Pvt Ltd", "Acme", "Yes", id="same-current"),
    pytest.param("Are you currently an employee of Acme?", "Acme Studios", "Acme", None, id="related-current"),
    pytest.param("Are you currently an employee of Acme?", None, "Acme", None, id="missing-current"),
    pytest.param("Are you currently employed by Acme?", "Beta Corp", "Acme", "No", id="currently-employed"),
    pytest.param("Are you currently working at Acme?", "Beta Corp", "Acme", "No", id="currently-working"),
    # Only a question about the hiring company is answered; any other name, or none at all, is asked.
    pytest.param("Are you currently an employee of Acme?", "Acme", "Beta Corp", None, id="named-other-company"),
    pytest.param("Are you currently employed?", "Beta Corp", "Acme", None, id="employed-at-all"),
    pytest.param("Are you currently working?", "Beta Corp", "Acme", None, id="working-at-all"),
    pytest.param("Are you currently employed at this time?", "Beta Corp", "Acme", None, id="not-a-company"),
    pytest.param("Are you a current employee?", "Beta Corp", "Acme", "No", id="current-employee-here"),
    pytest.param("Have you previously worked for Acme?", "Beta Corp", "Acme", "Yes", id="previous-employer"),
])
def test_review_employment_timeframe(question, current_company, job_company, expected):
    # A company name alone never says the job is still held (see the next test for what does).
    experience = {"history": [{"company": "Acme"}]}
    if current_company is not None:
        experience["current_company"] = current_company
    profile_facts = facts({"experience": experience})
    job = {"company": job_company}
    assert decide_question(question, ["Yes", "No"], profile_facts, job) == expected
    if expected is None:
        field = {"kind": "text", "label": question, "required": True}
        assert decide(field, profile_facts, job)[0] == "unresolved"


@pytest.mark.parametrize("master_prompt, expected", [
    ("Job 1 employer: Brindlemoor Example\nJob 1 start: 2022\nJob 1 end: present", "Yes"),
    ("Currently employed: Yes", "Yes"),
    ("Currently employed: No", "No"),
    ("Job 1 employer: Brindlemoor Example\nJob 1 start: 2020\nJob 1 end: 2022", None),
])
def test_employment_is_answered_only_when_the_profile_states_it(master_prompt, expected):
    profile_facts = facts({"applicant": {"master_prompt": master_prompt}})
    assert decide_question("Are you currently employed?", ["Yes", "No"], profile_facts) == expected


@pytest.mark.parametrize("label, action", [
    pytest.param("I agree that you may process my personal data and sell it to third parties",
                 "unresolved", id="sale-to-third-parties"),
    pytest.param("I consent to the processing of my personal data and its transfer to partners",
                 "unresolved", id="transfer-to-partners"),
    pytest.param("I agree to the processing of my personal data for this application", "check", id="application-only"),
])
def test_review_data_consent_scope(label, action):
    field = {"kind": "checkbox", "label": label, "required": True}
    assert decide(field, {}, {})[0] == action


@pytest.mark.parametrize("question, job, expected", [
    ("Are you legally authorized to work in the country where this position is based?", {"location": "Tokyo, Japan"}, "No"),
    ("Are you legally authorized to work in the country where this position is based?", {"location": "Pune, India"}, "Yes"),
    # Nobody knows the country of the position: asked (contract section 10, decision 3).
    ("Are you legally authorized to work in the country where this position is based?", {}, None),
    ("Are you authorized to work in Luxembourg?", {}, None),
    ("Are you authorized to work in Malta?", {}, None),
    ("Are you authorized to work in Iceland?", {}, None),
    ("Are you authorized to work in India?", {}, "Yes"),
    # A job in a country outside the built-in list is asked too, not answered from the residence Yes.
    ("Are you legally authorized to work in the country where this position is based?",
     {"location": "Luxembourg City, Luxembourg"}, None),
    ("Are you legally authorized to work?", {"location": "Valletta, Malta"}, None),
    ("Are you legally authorized to work?", {"location": "Atlanta, Georgia, United States"}, "No"),
])
def test_r7_job_country_authorization(question, job, expected):
    f = with_rule(india_facts(), expected)
    assert decide_question(question, ["Yes", "No"], f, job) == expected
    if expected is None:
        assert decide({"kind": "text", "label": question, "required": True}, f, job)[0] == "unresolved"


def test_r7_sponsorship_with_full_time_preamble():
    f = dict(india_facts(), job_types=["Full Time"])
    q = "This is a full-time employment contract (not B2B). Do you require sponsorship?"
    assert decide_question(q, ["Yes", "No"], f, {"location": "Pune, India"}) == "No"
    assert decide_question(q, ["Yes", "No"], f) is None  # for which country? (contract section 10, decision 3)


def test_r7_authorization_with_full_time_preamble():
    f = dict(india_facts(), job_types=["Full Time"])
    q = "This is a full-time employment contract (not B2B). Are you eligible to work in Japan?"
    assert decide_question(q, ["Yes", "No"], with_rule(f)) == "No"


@pytest.mark.parametrize("autocomplete", ["section-contact tel-country-code", "shipping tel-country-code"])
def test_r7_sectioned_calling_code(autocomplete):
    field = {"kind": "text", "label": "Phone number", "required": True, "autocomplete": autocomplete}
    assert decide(field, {"phone": "+91 98765 43210"}, {})[:2] == ("fill", "+91")


@pytest.mark.parametrize("current, expected", [("Beta Corp", None), ("Acme India Pvt Ltd", "Yes")])
def test_r7_current_subsidiary_employment(current, expected):
    f = facts({"experience": {"current_company": current}})
    q = "Are you currently employed by Acme or any of its subsidiaries?"
    assert decide_question(q, ["Yes", "No"], f, {"company": "Acme"}) == expected
    if expected is None:
        assert decide({"kind": "text", "label": q, "required": True}, f, {"company": "Acme"})[0] == "unresolved"


@pytest.mark.parametrize("label, expected", [
    ("I agree to the privacy policy and consent to you contacting my current employer", "unresolved"),
    ("I agree to the privacy policy and the processing of my personal data for this application", "check"),
    ("I consent to the processing of my personal data", "check"),
    ("I consent to the storage of my personal data for recruitment purposes", "check"),
    ("I acknowledge the GDPR", "check"),
    ("I agree that you may process my personal data and sell it to third parties", "unresolved"),
    # Common harmless wording around the privacy policy still passes.
    ("I consent to the processing of my personal data in accordance with the Privacy Policy", "check"),
    ("I agree to the processing of my personal data as described in the privacy notice", "check"),
    ("I agree that you may use my personal data for marketing", "unresolved"),
])
def test_r7_consent_allowlist(label, expected):
    assert decide({"kind": "checkbox", "label": label, "required": True}, {}, {})[0] == expected


@pytest.mark.parametrize("residence_wording", [
    "your country of residence", "the country where you live", "your home country", "your current country",
])
def test_r7_residence_authorization_takes_precedence(residence_wording):
    f = india_facts(location={"country": "Canada"})
    question = f"Are you authorized to work in {residence_wording}?"
    job = {"location": "Austin, Texas, United States"}
    assert decide_question(question, ["Yes", "No"], f, job) == "Yes"


def test_r7_neutral_authorization_uses_final_location_part():
    question = "Are you authorized to work?"
    # A profile authorized only in the US exposes a spurious match on the state name.
    us_facts = india_facts(location={"country": "United States"})
    job = {"location": "Albuquerque, New Mexico, United States"}
    assert decide_question(question, ["Yes", "No"], us_facts, job) == "Yes"
    f = india_facts()
    for location, expected in (
        ("Albuquerque, New Mexico, United States", "No"),
        ("Atlanta, Georgia, United States", "No"),
        ("Tokyo, Japan", "No"),
        ("Valletta, Malta", None),
        ("Pune", "Yes"),
    ):
        job = {"location": location}
        assert decide_question(question, ["Yes", "No"], with_rule(f, expected), job) == expected, location
        if expected is None:
            assert decide({"kind": "text", "label": question, "required": True}, f, job)[0] == "unresolved"


@pytest.mark.parametrize("job_types, expected", [(["part-time"], "No"), (["Full Time"], "Yes")])
def test_r7_full_time_interest_after_authorization_preamble(job_types, expected):
    question = "You must be authorized to work in the United States. Are you interested in a full-time position?"
    f = facts({"search": {"job_types": job_types}})
    assert decide_question(question, ["Yes", "No"], f) == expected


@pytest.mark.parametrize("question", [
    "Are you currently employed by us as full-time staff?",
    "Have you ever worked for Acme as full-time staff?",
])
def test_r7_type_specific_employment_requires_type_specific_facts(question):
    f = facts({"experience": {"current_company": "Acme", "history": [{"company": "Acme"}]}})
    f["employer_answers"] = {"Acme": {"previously_employed": "Yes"}}
    job = {"company": "Acme"}
    assert decide_question(question, ["Yes", "No"], f, job) is None
    assert decide({"kind": "text", "label": question, "required": True}, f, job)[0] == "unresolved"
    assert decide_question("Have you previously worked for Acme?", ["Yes", "No"], f, job) == "Yes"


@pytest.mark.parametrize("country", ["Jordan", "Georgia"])
def test_r7_named_unsupported_country_requires_an_answer(country):
    question = f"Are you authorized to work in {country}?"
    f = india_facts()
    assert decide_question(question, ["Yes", "No"], f) is None
    assert decide({"kind": "text", "label": question, "required": True}, f, {})[0] == "unresolved"
    assert decide_question("Are you authorized to work in India?", ["Yes", "No"], f) == "Yes"


@pytest.mark.parametrize("location, expected", [
    ("Toronto, Canada (Remote, US only)", None),
    ("Toronto, Canada [Remote, Malta only]", None),
    ("Toronto, Canada, Hybrid", "No"),
    ("Toronto, Canada (Hybrid)", "No"),
    ("Bengaluru, India (Remote)", "Yes"),
    ("Remote - Japan", "No"),
    ("Pune", "Yes"),
])
def test_r7_work_mode_in_job_location(location, expected):
    question = "Are you authorized to work?"
    f = with_rule(india_facts(), expected)
    job = {"location": location}
    assert decide_question(question, ["Yes", "No"], f, job) == expected
    if expected is None:
        assert decide({"kind": "text", "label": question, "required": True}, f, job)[0] == "unresolved"


def test_r7_full_time_interest_at_visa():
    question = "Are you interested in a full-time position at Visa?"
    f = india_facts()
    assert decide_question(question, ["Yes", "No"], dict(f, job_types=["Full Time"])) == "Yes"
    assert decide_question(question, ["Yes", "No"], f) is None
    assert decide({"kind": "text", "label": question, "required": True}, f, {})[0] == "unresolved"


@pytest.mark.parametrize("wording, expected", [
    ("outside", None),
    ("other than", None),
    ("except", None),
    ("besides", None),
    ("apart from", None),
    ("beyond", None),
    ("in", "Yes"),
])
def test_r7_residence_authorization_exclusion(wording, expected):
    question = f"Are you authorized to work {wording} your country of residence?"
    f = india_facts()
    job = {"location": "Toronto, Canada"}
    assert decide_question(question, ["Yes", "No"], f, job) == expected
    if expected is None:
        assert decide({"kind": "text", "label": question, "required": True}, f, job)[0] == "unresolved"


@pytest.mark.parametrize("asking_clause", [
    "will you require visa sponsorship?",
    "do you have a work permit for Japan?",
])
def test_r7_full_time_lead_in_to_work_eligibility(asking_clause):
    question = f"If you are interested in a full-time position, {asking_clause}"
    f = with_rule(dict(india_facts(requires_sponsorship="No"), job_types=["Full Time"]))
    assert decide_question(question, ["Yes", "No"], f, {"location": "Pune, India"}) == "No"
