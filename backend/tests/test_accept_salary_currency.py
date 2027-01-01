"""Acceptance: the owner's rule for pay when the form names no currency. A job in India: his saved amount as always. Any other or
an unknown place: "<amount> INR per year" in a box for text, one question when the box takes only numbers, a question when the
form names another currency. A bare number of rupees never reaches an employer abroad. Invented people and employers."""
import re

import pytest

import career_apply_decide as cad
from answer_people import job_of, needs_rules, world  # noqa: F401 - the fixture

RULE = "salary_without_currency"  # the name in the answers lane (question_meaning.RULE_SALARY)
INDIA = ["Pune, India", "Bengaluru, Karnataka, India", "Remote, India"]
ABROAD = ["Remote", "London, United Kingdom", "Toronto, Canada", "Berlin, Germany", ""]
PLAIN = ["Desired Salary:", "Expected salary", "What are your salary expectations?", "Salary expectations", "What is your desired annual salary?", "What is your expected annual salary?"]
OTHER_CURRENCY = ["Desired salary (USD)", "Expected salary in EUR", "Expected annual salary in GBP", "What is your expected salary in Canadian dollars?", "Expected salary (€)", "Desired salary in $"]
# Two people who saved an amount in rupees: one lives in India, one abroad.
AMOUNTS = [("ira", 1800000), ("grace", 2450000)]


def labelled(value, amount) -> bool:
    """The amount with its currency and its period, however the thousands are separated."""
    text = str(value or "")
    return bool(re.search(r"\bINR\b", text) and re.search(r"\bper year\b", text, re.I)) and re.sub(r"\D", "", text) == str(amount)


def converted(value, amount, months: int = 12) -> bool:
    """The exact amount for one month, with its currency and its own period."""
    text = str(value or "")
    return bool(re.search(r"\bINR\b", text) and re.search(r"\bper month\b", text, re.I)) and re.sub(r"\D", "", text) == str(amount // months) and not amount % months


def owner(world, person, amount, rule=True):  # noqa: F811
    w = world(person, compensation={"expected_ctc_inr": amount, "current_ctc_inr": 1200000}, answer_rules={RULE: rule})
    w.no_model()
    return w


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("place", ABROAD)
@pytest.mark.parametrize("person, amount", AMOUNTS)
def test_outside_india_the_saved_amount_is_written_with_inr_and_per_year(world, person, amount, place, way):  # noqa: F811
    needs_rules(RULE)
    w = owner(world, person, amount)
    got = {label: w.at(label, (), job_of(("Fernhollow", place)), way) for label in PLAIN}
    assert not {k: v for k, v in got.items() if not labelled(v, amount)}


@pytest.mark.parametrize("label", PLAIN[:3])
@pytest.mark.parametrize("place", ["Pune, India or London, United Kingdom", "Remote (India, Germany)", "Indiana, United States", "Indianapolis, IN"])
def test_a_job_in_india_or_abroad_never_gets_a_bare_number_of_rupees(world, place, label):  # noqa: F811
    """Several places, or a place abroad that only begins like India: not clearly in India."""
    got = owner(world, "ira", 1800000).at(label, (), job_of(("Fernhollow", place)))
    assert got is None or labelled(got, 1800000), got


@pytest.mark.parametrize("person, amount", AMOUNTS)
@pytest.mark.parametrize("rule", [True, False, None])
@pytest.mark.parametrize("place", INDIA)
def test_in_india_nothing_changes(world, person, amount, place, rule):  # noqa: F811
    w = owner(world, person, amount, rule)
    job = job_of(("Tindrel", place))
    lakh = format(amount / 100000, "g")
    for label, right in ((PLAIN[0], str(amount)), (PLAIN[2], str(amount)), ("Expected CTC", str(amount)), ("Expected CTC (LPA)", lakh), ("Expected annual salary in INR", str(amount))):
        assert w.at(label, (), job) == right, label


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("place", ["Remote", "London, United Kingdom", "Pune, India"])
@pytest.mark.parametrize("label", OTHER_CURRENCY)
def test_another_currency_is_asked_everywhere(world, label, place, way):  # noqa: F811
    assert owner(world, "ira", 1800000).at(label, (), job_of(("Fernhollow", place)), way) is None


@pytest.mark.parametrize("place", ["Remote", "London, United Kingdom"])
@pytest.mark.parametrize("more", [{"unit": "USD"}, {"unit": "€"}, {"hint": "Amount in USD"}, {"hint": "in GBP per year"}])
def test_a_currency_printed_beside_the_box_or_below_it_counts(world, place, more):  # noqa: F811
    assert owner(world, "ira", 1800000).at("Desired salary", (), job_of(("Fernhollow", place)), **more) is None


@pytest.mark.parametrize("place", ["Remote", "London, United Kingdom"])
@pytest.mark.parametrize("label, more", [("Desired Salary", {"type": "number"}), ("Desired salary (numbers only)", {}), ("Expected salary", {"hint": "Please enter numbers only"}), ("Desired Salary", {"maxlength": 8})])
def test_a_box_that_takes_only_numbers_is_asked_and_never_gets_bare_rupees(world, place, label, more):  # noqa: F811
    assert owner(world, "ira", 1800000).at(label, (), job_of(("Fernhollow", place)), **more) is None


def test_a_box_for_numbers_is_asked_once_and_then_filled_for_this_employer_only(world):  # noqa: F811
    w = owner(world, "ira", 1800000)
    job, asked = job_of(("Fernhollow", "Remote")), []
    box = {"label": "Desired Salary:", "kind": "text", "type": "number", "required": True, "value": "", "options": [], "i": "e1"}
    F = w.facts(job)
    for _ in range(3):  # the form is read again after every change of the page
        cad._ask_missing([box], F, job, lambda question, options: asked.append(question) or "21000", {"left": 9})
    assert len(asked) == 1 and cad.decide(box, F, job)[:2] == ("fill", "21000")
    assert w.at("Desired Salary:", (), job_of(("Quillon", "Remote")), type="number") is None


@pytest.mark.parametrize("place", ["Remote", "London, United Kingdom"])
@pytest.mark.parametrize("label", ["Expected monthly salary", "Expected hourly rate", "What is your expected daily rate?"])
def test_another_period_never_gets_the_yearly_amount_as_if_it_were_its_own(world, label, place):  # noqa: F811
    """His yearly amount with its label, or the exact amount per month in a box for a month: both are true. A bare number is not."""
    got = owner(world, "ira", 1800000).at(label, (), job_of(("Fernhollow", place)))
    assert got is None or labelled(got, 1800000) or "month" in label and converted(got, 1800000), got


@pytest.mark.parametrize("place", ["Remote", "Toronto, Canada"])
@pytest.mark.parametrize("label", ["Current salary", "What is your current annual salary?", "What was your previous salary?", "What is the salary of your current team lead?"])
def test_the_rule_is_about_expected_pay_only(world, label, place):  # noqa: F811
    assert owner(world, "ira", 1800000).at(label, (), job_of(("Fernhollow", place))) is None


@pytest.mark.parametrize("rule", [False, None])
@pytest.mark.parametrize("place", ["Remote", "Berlin, Germany"])
@pytest.mark.parametrize("person, amount", AMOUNTS)
def test_without_his_decision_he_is_asked(world, person, amount, rule, place):  # noqa: F811
    w = owner(world, person, amount, rule)
    assert [w.at(label, (), job_of(("Fernhollow", place))) for label in PLAIN] == [None] * len(PLAIN)


@pytest.mark.parametrize("person", ["lukas", "camille", "mateo"])
def test_a_person_without_a_saved_amount_is_asked(world, person):  # noqa: F811
    w = world(person, answer_rules={RULE: True})
    w.no_model()
    assert [w.at(label, (), job_of(("Fernhollow", "Remote"))) for label in PLAIN] == [None] * len(PLAIN)


def test_a_list_of_amounts_without_a_currency_is_asked(world):  # noqa: F811
    ranges = ("Under 50,000", "50,000 - 100,000", "Over 100,000", "1,500,000 - 2,000,000")
    assert owner(world, "ira", 1800000).at("Desired Salary", ranges, job_of(("Fernhollow", "Remote"))) is None
