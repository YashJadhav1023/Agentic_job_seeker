from career_apply_decide import decide, decide_question
from career_apply_fields import facts


def test_country_authorization():
    f = facts({"applicant": {"work_authorization": "Yes", "requires_sponsorship": "No",
                             "location": {"country": "Canada"}}})
    # Outside the country the profile names only the owner's rule says "No"; without it the question is asked (contract section 10).
    outside = dict(f, answer_rules={"sponsorship_needed_outside_authorized_countries": True})
    job = {"location": "Toronto, Canada"}
    for country in ("Japan", "United States", "UK", "Germany", "Australia", "Singapore", "UAE"):
        assert decide_question(f"Are you authorized to work in {country}?", ["Yes", "No"], outside) == "No"
        assert decide_question(f"Are you authorized to work in {country}?", ["Yes", "No"], f) is None
    assert decide_question("Are you authorized to work in Canada?", [], f) == "Yes"
    assert decide_question("Are you authorized to work?", [], f, job) == "Yes"
    assert decide_question("Will you require visa sponsorship?", [], f, job) == "No"
    assert decide_question("Will you require visa sponsorship?", [], f) is None  # nobody knows for which country


def test_previous_employer():
    f = facts({"experience": {"current_company": "Example Alpha",
                              "history": [{"company": "Example Beta"}]},
               "screening": {"previously_employed_here": True}})
    q = "Have you previously worked for us?"
    assert decide_question(q, [], f, {"company": "Gamma Corp"}) == "No"
    assert decide_question(q, [], f, {"company": "Example Alpha"}) == "Yes"
    assert decide_question(q, [], f, {"company": "Example Beta"}) == "Yes"
    assert decide_question("Have you ever worked for an Example Beta company previously as a full-time employee?",
                           [], f, {"company": "Gamma Corp"}) is None
    assert decide_question(q, [], {"previously_employed_here": True}, {"company": "Gamma Corp"}) != "Yes"


def test_general_previous_employer_answer_does_not_prove_employment_type():
    f = facts({"experience": {"history": [{"company": "Example Beta"}]}})
    q = "Have you ever worked for us as a part-time employee?"
    job = {"company": "Example Beta"}
    assert decide_question(q, ["Yes", "No"], f, job) is None
    for answer in ("Yes", "No"):
        explicit = dict(f, employer_answers={"Example Beta": {"previously_employed": answer}})
        assert decide_question(q, ["Yes", "No"], explicit, job) is None


def test_any_work_mode():
    f = facts({"screening": {"work_mode": "any"}})
    q = "What is your preferred work mode?"
    options = ["Remote", "Hybrid", "On-site"]
    assert decide_question(q, options, f, {"work_mode": "hybrid"}) == "Hybrid"
    assert decide_question(q, options, f, {"work_mode": "onsite"}) == "On-site"
    assert decide_question(q, options, f) == "Remote"
    assert decide_question(q, options, dict(f, work_mode="remote"), {"work_mode": "hybrid"}) == "Remote"


def test_data_processing_consent():
    for wording in ("store and process my data", "process my personal data", "processing of my data"):
        d = {"kind": "checkbox", "required": True, "label": "I agree to " + wording}
        assert decide(d, {}, {})[0] == "check"
        assert decide(dict(d, required=False), {}, {})[0] == "skip"
        for suffix in (" and certify accuracy", " and authorize background checks", " and declare accuracy"):
            assert decide(dict(d, label=d["label"] + suffix), {}, {})[0] == "unresolved"


def test_full_time_interest():
    q = "This position is for a full-time employment contract (not B2B). Are you interested in full-time employment?"
    assert decide_question(q, ["Yes", "No"], facts({"search": {"job_types": []}})) is None
    for types in (["Full Time"], ["part-time", "full-time"]):
        assert decide_question(q, ["Yes", "No"], facts({"search": {"job_types": types}})) == "Yes"
    for types in (["contract"], ["B2B"], ["part-time"]):
        assert decide_question(q, ["Yes", "No"], facts({"search": {"job_types": types}})) == "No"


def test_language_skill():
    f = facts({"screening": {"languages": ["English - Fluent", "French"]}})
    options = ["None", "Basic", "Fluent", "Native"]
    assert decide_question("英語スキル Language skill (English) *", options, f) == "Fluent"
    assert decide_question("日本語スキル Language Skill（Japanese) *", options, f) is None
    assert decide_question("Language skill (Hindi)", [], f) is None
    assert decide_question("Language skill (French)", options, f) is None
    assert decide_question("Language skill (English)", [], f) == "Fluent"
