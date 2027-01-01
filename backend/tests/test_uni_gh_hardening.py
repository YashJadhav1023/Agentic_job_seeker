"""University questions the stored school does not answer, and two Greenhouse page traps. Invented people and schools."""
from datetime import date

import pytest

import question_clear
import question_meaning as qm
from ats import greenhouse
from conftest import launch_chromium

JOB = {"company": "Fabrikam", "location": "Pune, India", "title": "Platform Engineer"}
F = {"name": "Tova Lindqvist", "degree_level": "Bachelor's", "degree": "B.Tech Computer Science", "university": "Orvale Institute of Technology", "grad_year": "2019"}
MASTER = {**F, "degree_level": "Master's", "degree": "M.Tech Computer Science"}


def answer(label, F=F, **extra):
    d = {"kind": "text", "type": "text", "label": label, "options": [], "value": "", **extra}
    a = qm.understand(d, JOB)
    return qm.render(d, a, qm.fact_for(a, F, JOB))


# ---------------------------------------------------------------- a secondary school is no university
@pytest.mark.parametrize("level,degree,school", [
    ("High school", "", "Orvale Institute"), ("Secondary", "", "Orvale College"), ("Higher Secondary", "", "Orvale Institute"),
    ("", "Higher Secondary Certificate", "Orvale Institute"), ("", "12th", "Orvale College"), ("", "P.U.C", "Orvale College"), ("", "Pre-University", "Orvale College"),
    ("", "", "Tessaly Jr. College"), ("", "", "Tessaly Junior College"), ("", "", "Tessaly P.U. College"), ("", "", "Tessaly PU College"), ("", "", "Tessaly Pre-University Institute")])
@pytest.mark.parametrize("label", ["University", "Name of your college", "Which university did you attend?"])
def test_a_secondary_school_answers_no_tertiary_question(level, degree, school, label):
    assert answer(label, {**F, "degree_level": level, "degree": degree, "university": school}) is None


@pytest.mark.parametrize("level,degree", [("Bachelor's", "B.Tech Computer Science"), ("", "B.Tech Computer Science"), ("Diploma", "Diploma in Civil Engineering"),
                                          ("Post Secondary Diploma", ""), ("", "Bachelor of Secondary Education")])
def test_a_tertiary_education_keeps_its_school(level, degree):
    assert answer("University", {**F, "degree_level": level, "degree": degree}) == F["university"]


# ---------------------------------------------------------------- "graduation" is the first degree wherever the form says it
GRADUATION = [("University for graduation please", {}), ("Graduation > University", {}), ("University", {"section": "Graduation"}), ("University (graduation)", {}),
              ("College of graduation", {})]


@pytest.mark.parametrize("label,extra", GRADUATION)
def test_the_school_of_a_higher_degree_is_not_the_graduation_school(label, extra):
    assert answer(label, MASTER, **extra) is None


@pytest.mark.parametrize("label,extra", GRADUATION)
def test_a_bachelor_answers_the_graduation_school(label, extra):
    assert answer(label, **extra) == F["university"]


# ---------------------------------------------------------------- "graduated from" needs a finished degree
GRADUATED = ["University you graduated from", "Which university did you graduate from?", "College that you graduated from"]


@pytest.mark.parametrize("label", GRADUATED)
@pytest.mark.parametrize("change", [{"grad_year": str(date.today().year + 2)}, {"grad_year": str(date.today().year)}, {"grad_year": ""}])
def test_an_unfinished_degree_was_not_graduated_from(label, change):
    assert answer(label, {**F, **change}) is None


@pytest.mark.parametrize("label", GRADUATED)
def test_a_finished_degree_was_graduated_from(label):
    assert answer(label) == F["university"]


def test_a_school_attended_needs_no_finished_degree():
    assert answer("Which university did you attend?", {**F, "grad_year": str(date.today().year + 2)}) == F["university"]


@pytest.mark.parametrize("label", GRADUATED)
def test_a_later_course_does_not_undo_a_finished_degree(label):
    assert answer(label, {**F, "currently_studying": True}) == F["university"]


# ---------------------------------------------------------------- "graduation or post-graduation" is not the first degree alone
@pytest.mark.parametrize("around", ["Graduation / Post-graduation", "post graduation and graduation", "Graduation or PG", "Graduation / Masters"])
@pytest.mark.parametrize("key", ["section", "hint", "parent"])
def test_post_graduation_words_force_no_bachelor_limit(around, key):
    assert qm.understand({"kind": "text", "label": "University", key: around}, JOB).scope.limit != "bachelor"

# ---------------------------------------------------------------- the degree itself shows a tertiary school
@pytest.mark.parametrize("degree", ["B.Tech Computer Science", "B.Sc", "Bachelor", "M.Tech", "MBA"])
def test_a_tertiary_degree_outweighs_a_high_school_level(degree):
    assert answer("University", {**F, "degree_level": "High school", "degree": degree}) == F["university"]
    assert answer("University", {**F, "degree_level": "High school", "degree": degree, "university": "Tessaly P.U. College"}) is None


# ---------------------------------------------------------------- the clear rules read "Graduation" around the box too
@pytest.mark.parametrize("facts,expected", [(F, F["university"]), (MASTER, None)])
def test_the_last_school_of_a_graduation_section_is_the_bachelor_school(facts, expected):
    d = {"kind": "text", "type": "text", "label": "Graduation > Last university attended", "options": [], "value": ""}
    fact = question_clear.answer(d, qm.understand(d, JOB), facts, JOB)
    assert (fact and fact.value) == expected


# ---------------------------------------------------------------- a year or a second fact is more than the name
@pytest.mark.parametrize("label", ["University (YYYY)", "University (MM/YYYY)", "University | YYYY", "University | University and degree",
                                   "University | University and graduation year"])
def test_a_box_that_asks_more_than_the_school_is_left_open(label):
    assert answer(label) is None


def test_the_plain_boxes_are_still_answered():
    assert answer("University") == F["university"]
    assert answer("University | University name") == F["university"]
    assert answer("Graduation year (YYYY)") == "2019"


def test_the_clear_rules_share_the_school_guards():
    assert not qm.school_fits(F, "University (YYYY)")
    assert not qm.school_fits(MASTER, "University", "bachelor")
    assert not qm.school_fits({**F, "grad_year": ""}, "University you graduated from")
    assert qm.school_fits(F, "Last university attended")


# ---------------------------------------------------------------- Greenhouse
@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    ctx = browser.new_context()
    pg = ctx.new_page()
    yield pg
    ctx.close()


def test_the_submit_block_expires_when_the_cleanup_fails(page):
    page.set_content("<form><input id=s></form><script>window.sent = 0; document.addEventListener('submit', e => { window.sent++; e.preventDefault(); });</script>")

    class CleanupFails:
        def evaluate(self, js):
            if js.startswith("() => { if (window.__ajsEnterGuard)"):
                raise RuntimeError("cleanup timed out")
            return page.evaluate(js)

    native = "() => HTMLFormElement.prototype.submit.toString().includes('[native code]')"
    greenhouse._press_combo_enter(CleanupFails(), page.locator("#s"))
    assert page.evaluate("window.sent") == 0
    page.wait_for_function(native, timeout=5000)
    assert page.evaluate("() => !window.__ajsEnterGuard")


@pytest.mark.parametrize("box", ["id=codice_fiscale", "id=codice name=cap", "id=a aria-label='Codice postale'", "id=plz_code", "id=postleitzahl_code",
                                 "id=a aria-label='Code postal'", "id=a aria-label='Codigo postal'", "id=a aria-label='Código postal'"])
def test_a_postal_or_tax_box_is_no_code_box(page, box):
    page.set_content(f"<p>Security code</p><input {box} maxlength=5><input id=security_code maxlength=8>")
    assert page.evaluate(greenhouse.CODE_INPUTS_JS) == [8]
