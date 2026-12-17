"""Offline regressions for profile salary answers and employer location checks."""
import pytest

import career_apply_decide as cad
import career_apply_fields as caf
import career_resolve as cr
import form_qa
from test_r9_money_apply import PROFILE, field


INDIA = {"country": "India"}


@pytest.mark.parametrize("label,job", [
    ("Expected salary", {"location": "Austin, TX, US"}),
    ("Current CTC", {}),
    ("Minimum CTC", INDIA),
    ("Expected salary (USD)", INDIA),
    ("Expected weekly pay", INDIA),
])
def test_salary_refusal_skips_saved_and_model_answers_and_asks_in_app(label, job, monkeypatch):
    # An amount saved as a global fact (before this change) or for another employer never reaches this employer's form.
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *args: None)
    form_qa.remember(label, "900000", "Other Co")
    with form_qa._db() as c:
        c.execute("INSERT INTO form_qa(qkey,question,answer,company,seen,asked_at,answered_at,scope) "
                  "VALUES(?,?,'900000','',1,'2026-12-16T00:00:00','2026-12-16T00:00:00','')",
                  (form_qa.answer_key(label), label))
    job = dict(job, company="Acme")
    facts = dict(caf.facts(PROFILE), min_ctc=None, qa=form_qa.answers("Acme"))
    asked = []

    def model(*args):
        pytest.fail("salary must never ask the model")

    d = field(label)
    assert cad.decide(d, facts, job, model)[:2] == ("unresolved", None)
    cad._ask_missing([d], facts, job, lambda q, opts: asked.append(q), {"left": 1}, model)
    assert asked == [label]


@pytest.mark.parametrize("zero", [0, "0"])
def test_zero_current_ctc_needs_valid_units_and_currency(zero):
    facts = {"current_ctc": zero}
    assert cad.decide(field("Current CTC"), facts, INDIA)[:2] == ("fill", "0")
    assert cad.decide(field("Current salary (USD)"), facts, INDIA)[0] == "unresolved"
    assert cad.decide(field("Current CTC"), facts, {})[0] == "unresolved"


def test_owner_salary_reply_fills_only_this_employers_question(monkeypatch):
    # The owner's own answer in the app to this employer's exact question is used; it is never a global fact.
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *args: None)
    d = field("Expected salary")
    facts = caf.facts(PROFILE)
    job = {"country": "US", "company": "Acme"}
    assert cad._ask_missing([d], facts, job, lambda *args: "90000", {"left": 3}) == 1
    assert cad.decide(d, facts, job)[:2] == ("fill", "90000")
    other = dict(caf.facts(PROFILE), qa=form_qa.answers("Beta"))
    assert cad.decide(d, other, {"country": "US", "company": "Beta"})[0] == "unresolved"


@pytest.mark.parametrize("kind,action", [("select", "select"), ("radio", "choose")])
def test_owner_salary_choice_fills_only_this_employers_question(monkeypatch, kind, action):
    # A reply that matched one of the options is used again on the next plan, so the owner is not asked twice.
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *args: None)
    opts = [{"text": "Select", "placeholder": True}, {"text": "50,000 - 70,000"}, {"text": "70,000 - 90,000"}]
    d = field("Expected salary", kind=kind, options=opts)
    facts = caf.facts(PROFILE)
    job = {"country": "US", "company": "Acme"}
    assert cad.decide(d, facts, job)[0] == "unresolved"
    assert cad._ask_missing([d], facts, job, lambda *args: "70,000 - 90,000", {"left": 3}) == 1
    assert cad.decide(d, facts, job)[:2] == (action, 2)
    other = dict(caf.facts(PROFILE), qa=form_qa.answers("Beta"))
    assert cad.decide(d, other, {"country": "US", "company": "Beta"})[0] == "unresolved"


def test_prior_salary_does_not_hide_another_employers_pending_question(monkeypatch):
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *args: None)
    monkeypatch.setattr("notify.telegram", lambda *args: False)
    monkeypatch.setattr("core.load_profile", lambda: PROFILE)
    form_qa.remember("Expected salary", "800000", "Acme")
    form_qa.record_unanswered("Expected salary", [], "Beta")
    assert [q["company"] for q in form_qa.pending()] == ["Beta"]


def test_saved_salary_answers_are_reused_only_for_their_employer(monkeypatch):
    monkeypatch.setattr(form_qa, "_promote_answer", lambda *args: None)
    form_qa.remember("Expected salary", "800000", "Acme")
    form_qa.remember("Minimum CTC", "650000", "Acme")
    form_qa.remember("Notice period", "30", "Acme")
    with form_qa._db() as c:  # a salary row saved as a global fact before this change
        c.execute("INSERT INTO form_qa(qkey,question,answer,company,seen,asked_at,answered_at,scope) "
                  "VALUES('current ctc','Current CTC','450000','',1,'2026-12-16T00:00:00','2026-12-16T00:00:00','')")
    assert form_qa.answers("Acme") == {"notice period": "30", form_qa.answer_key("Expected salary"): "800000",
                                       form_qa.answer_key("Minimum CTC"): "650000"}
    assert form_qa.answers("Beta") == {"notice period": "30"}


@pytest.mark.parametrize("label", [
    "Expected hourly salary", "Expected weekly pay", "Current daily salary (INR)",
    "Expected salary per hour", "Minimum salary INR/hr", "Current CTC per day",
    "Expected salary / week", "Expected fortnightly compensation", "Expected quarterly pay",
    "Expected salary in thousands", "Expected salary (INR in 000s)", "Expected salary in K",
    "Expected annual salary in millions", "Expected CTC in crores", "Expected salary per shift",
    "Expected monthly salary in thousands", "Expected salary (LPA or monthly)",
    "Expected salary (INR/h)", "Expected salary p.w.", "Expected salary (1000s)", "Expected CTC in 10k",
])
def test_unsupported_salary_unit_is_never_an_annual_answer(label):
    assert caf.money(800000, label, INDIA) is None


@pytest.mark.parametrize("label,expected", [
    ("Lowest salary", "650000"),
    ("What is your lowest expected salary?", "650000"),
    ("Lowest monthly pay", "54166"),
    ("Lowest annual CTC (lakhs)", "6.5"),
])
def test_lowest_salary_uses_the_profile_minimum(label, expected):
    assert caf.intent(field(label)) == "min_ctc"
    assert cad.decide(field(label), caf.facts(PROFILE), INDIA)[:2] == ("fill", expected)


@pytest.mark.parametrize("a,b", [
    ("Cambridge, MA, US", "Cambridge, UK"),
    ("Hyderabad, IN", "Hyderabad, Pakistan"),
    ("Springfield, Illinois, USA", "Springfield, Missouri, USA"),
    ("Springfield, Illinois", "Springfield, Missouri"),
    ("Springfield, IL, US", "Springfield, Missouri, USA"),
    ("Portland, OR", "Portland, ME"),
    ("東京", "大阪"),
    ("मुंबई", "Pune"),
])
def test_conflicting_places_do_not_match(a, b):
    assert not cr._locations_match(a, b)
    assert not cr._locations_match(b, a)


@pytest.mark.parametrize("a,b", [
    ("US", "Cambridge, MA, USA"),
    ("UK", "Cambridge, United Kingdom"),
    ("IN", "Pune, Maharashtra, India"),
    ("Canada", "Toronto, Ontario, CA"),
    ("Illinois, USA", "Springfield, IL, US"),
])
def test_country_and_state_aliases_match_wider_area(a, b):
    assert cr._locations_match(a, b)
    assert cr._locations_match(b, a)
