"""Acceptance: a mark or a help text that sticks to a label ("EmailRequired", "City Begin typing ...") does not hide a known
fact, and a word that belongs to the question ("Is sponsorship required?") is not thrown away. Invented people and employers."""
import re

import pytest

from answer_people import FIRST, NEXT, PEOPLE, YN, job_of, world  # noqa: F401 - the fixture

# What page readers hand over: the mark is glued, spaced, starred, in brackets, before or after the label, or in another language.
MARKS = ["{}Required", "{} Required", "{}*Required", "{} * Required", "{} (required)", "{} (Required) *", "{}: Required", "{} - required", "{} REQUIRED",
         "{}*", "* {}", "{} \u2731", "{} This field is required", "{}Required field", "{}\nRequired"]
HELP = ["{}Begin typing to search", "{} Begin typing to see suggestions", "{} Start typing...", "{}RequiredBegin typing to search", "{} Required Start typing and choose from the list"]
FACTS = {"Email": "email", "Email Address": "email", "Phone": "phone", "Phone Number": "phone", "First Name": "first_name", "Legal First Name": "first_name",
         "Last Name": "last_name", "Legal Last Name": "last_name", "Full Name": "name", "City": "city", "Country": "country", "ZIP Code": "postal_code", "Postal Code": "postal_code"}
OWN_WORDS = {  # label with its mark -> the plain label
    "lukas": [("E-MailPflichtfeld", "email"), ("E-Mail-Adresse Pflichtfeld", "email"), ("Vorname (Pflichtfeld)", "first_name"), ("NachnameErforderlich", "last_name"), ("Postleitzahl erforderlich", "postal_code")],
    "camille": [("E-mailObligatoire", "email"), ("Prénom obligatoire", "first_name"), ("Nom de famille (obligatoire)", "last_name"), ("Code postal Champ obligatoire", "postal_code")],
    "mateo": [("Correo electrónicoObligatorio", "email"), ("Nombre de pila obligatorio", "first_name"), ("Apellidos (obligatorio)", "last_name"), ("Código postal Campo obligatorio", "postal_code")],
}
ENGLISH = {"E-Mail": "Email", "E-Mail-Adresse": "Email address", "Vorname": "First name", "Nachname": "Last name", "Postleitzahl": "Postal code", "E-mail": "Email", "Prénom": "First name",
           "Nom de famille": "Last name", "Code postal": "Postal code", "Correo electrónico": "Email", "Nombre de pila": "First name", "Apellidos": "Last name", "Código postal": "Postal code"}


def fact(person: str, name: str) -> str:
    applicant = PEOPLE[person]["applicant"]
    return str(applicant.get(name) or applicant["location"].get(name))


def is_right(name: str, got, person: str) -> bool:
    want = fact(person, name)
    if name == "phone":  # with or without the country code
        digits = re.sub(r"\D", "", str(got or ""))
        return len(digits) >= 9 and re.sub(r"\D", "", want).endswith(digits)
    return got == want


@pytest.mark.parametrize("way", ["form", "app"])
@pytest.mark.parametrize("person", PEOPLE)
def test_the_plain_labels_are_answered_from_the_profile(world, person, way):  # noqa: F811
    w = world(person)
    w.no_model()
    got = {label: w.at(label, (), job_of(FIRST[person]), way) for label in FACTS}
    assert not {label: v for label, v in got.items() if not is_right(FACTS[label], v, person)}


@pytest.mark.parametrize("person", ["ira", "lukas", "grace", "mateo"])
@pytest.mark.parametrize("mark", [*MARKS, *HELP], ids=lambda m: m.replace("\n", "\\n").format("Email"))
def test_a_known_fact_is_filled_whatever_mark_sticks_to_its_label(world, person, mark):  # noqa: F811
    w = world(person)
    w.no_model()
    got = {(label, way): w.at(mark.format(label), (), job_of(FIRST[person]), way) for label in FACTS for way in ("form", "app")}
    assert not {k: v for k, v in got.items() if not is_right(FACTS[k[0]], v, person)}


@pytest.mark.parametrize("person, label, name", [(p, *row) for p, rows in OWN_WORDS.items() for row in rows])
def test_the_mark_in_the_language_of_the_form_is_no_part_of_the_question(world, person, label, name):  # noqa: F811
    plain = re.sub(r"\s*\(?(?:Champ |Campo )?(?:Pflichtfeld|erforderlich|obligatoire|obligatorio)\)?$", "", label, flags=re.I)
    w = world(person)
    w.pair(positive=True)
    w.model.words = {plain: ENGLISH[plain], label: f"{ENGLISH[plain]} (required field)"}
    assert w.at(plain, (), job_of(FIRST[person])) == fact(person, name), "the label without the mark"
    assert w.at(label, (), job_of(FIRST[person])) == fact(person, name)


@pytest.mark.parametrize("person", ["ira", "lukas", "camille", "grace"])
@pytest.mark.parametrize("saved, asked", [
    ("Do you have your own laptop?Required", "Do you have your own laptop?"), ("Do you have your own laptop?", "Do you have your own laptop?Required"),
    ("Do you have your own laptop? *", "Do you have your own laptop? Required"), ("Do you have your own laptop?*Required", "Do you own a laptop? (required)")])
def test_the_mark_does_not_separate_a_question_from_its_saved_answer(world, person, saved, asked):  # noqa: F811
    w = world(person)
    w.no_model()
    w.save(saved, "Yes", FIRST[person], YN)
    for place in (FIRST, NEXT):
        assert w.at(asked, YN, job_of(place[person])) == "Yes", place[person]


@pytest.mark.parametrize("person", ["ira", "lukas", "grace", "mateo"])
@pytest.mark.parametrize("label", [
    "Emergency contact phoneRequired", "Manager's emailRequired", "Reference email Required", "Spouse first nameRequired", "Mother's maiden nameRequired", "Company phone numberRequired",
    "Birth cityRequired", "Work emailRequired", "Email of your refereeRequired", "Emergency contact cityBegin typing to search"])
def test_the_mark_removed_does_not_make_it_a_question_about_himself(world, person, label):  # noqa: F811
    w = world(person)
    w.no_model()
    assert [w.at(label, (), job_of(FIRST[person]), way) for way in ("form", "app")] == [None, None]


@pytest.mark.parametrize("person", ["ira", "lukas", "grace", "mateo"])
@pytest.mark.parametrize("label", [
    "Do you have the required licence?", "Are you able to meet the required travel?", "Do you have the certificates required?", "Is any special equipment required?", "What salary is required?",
    "Do you have the experience required?", "Is a notice period required?", "Are accommodations required?"])
def test_required_inside_a_question_keeps_its_meaning_and_is_asked(world, person, label):  # noqa: F811
    w = world(person)
    w.no_model()
    assert [w.at(label, YN, job_of(FIRST[person]), way) for way in ("form", "app")] == [None, None]
