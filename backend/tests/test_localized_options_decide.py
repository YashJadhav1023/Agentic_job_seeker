"""Localized select options (LinkedIn Easy Apply in French): accents, dial codes, country names, mojibake."""
import form_qa
import pytest

from career_apply_decide import decide, match_option


def opts(*texts):
    return [{"text": "Sélectionnez une option", "value": "", "placeholder": True}] + [{"text": t, "value": t} for t in texts]


FR_CODES = opts("États-Unis d’Amérique (+1)", "Canada (+1)", "Algérie (+213)", "Inde (+91)", "Royaume-Uni (+44)")
FR_COUNTRIES = opts("États-Unis d’Amérique", "Canada", "Algérie", "Inde", "Allemagne", "Royaume-Uni", "France")


@pytest.mark.parametrize("answer, want", [
    ("+91", "Inde (+91)"), ("91", "Inde (+91)"), ("India", "Inde (+91)"), ("+213", "Algérie (+213)"),
    ("inde", "Inde (+91)"), ("ALGERIE", "Algérie (+213)"), ("United Kingdom", "Royaume-Uni (+44)"),
])
def test_phone_country_code_options(answer, want):
    i = match_option(FR_CODES, answer)
    assert i is not None and FR_CODES[i]["text"] == want


@pytest.mark.parametrize("answer, want", [
    ("India", "Inde"), ("United States", "États-Unis d’Amérique"), ("USA", "États-Unis d’Amérique"),
    ("Germany", "Allemagne"), ("United Kingdom", "Royaume-Uni"), ("France", "France"), ("Canada", "Canada"),
    ("Algérie", "Algérie"), ("algerie!", "Algérie"),
])
def test_country_options(answer, want):
    i = match_option(FR_COUNTRIES, answer)
    assert i is not None and FR_COUNTRIES[i]["text"] == want


def test_spanish_and_german_names():
    es = opts("Estados Unidos (+1)", "India (+91)")
    de = opts("Deutschland", "Indien", "Vereinigte Staaten")
    assert es[match_option(es, "United States")]["text"] == "Estados Unidos (+1)"
    assert de[match_option(de, "India")]["text"] == "Indien"
    assert de[match_option(de, "Germany")]["text"] == "Deutschland"


def test_mojibake_option_text_is_repaired():
    broken = opts("Ã‰tats-Unis d'AmÃ©rique (+1)", "AlgÃ©rie (+213)", "Inde (+91)")
    assert broken[match_option(broken, "Algérie")]["text"] == "AlgÃ©rie (+213)"
    assert broken[match_option(broken, "United States")]["text"].endswith("(+1)")


@pytest.mark.parametrize("answer", ["+1", "1", "Brazil", "+999", "", "Ind"])
def test_no_confident_match_picks_nothing(answer):
    # +1 is both the US and Canada: ambiguous, so never guess
    assert match_option(FR_CODES, answer) is None


def test_live_neosoft_form_uses_saved_answers():
    F = {"phone": "+91 9876543210", "country": "", "qa": {form_qa.key("Phone country code*"): "+91",
                                                           form_qa.key("Country*"): "India"}}
    code = {"kind": "select", "label": "Phone country code*", "required": True, "options": FR_CODES, "value": ""}
    country = {"kind": "select", "label": "Country*", "required": True, "options": FR_COUNTRIES, "value": ""}
    a, i, _ = decide(code, F, {"company": "Neosoft"})
    assert a == "select" and FR_CODES[i]["text"] == "Inde (+91)"
    a, i, _ = decide(country, F, {"company": "Neosoft"})
    assert a == "select" and FR_COUNTRIES[i]["text"] == "Inde"


def test_profile_values_match_localized_options():
    F = {"phone": "+91 9876543210", "country": "India"}
    code = {"kind": "select", "label": "Phone country code*", "required": True, "options": FR_CODES, "value": ""}
    country = {"kind": "select", "label": "Country*", "required": True, "options": FR_COUNTRIES, "value": ""}
    a, i, _ = decide(code, F, {})
    assert a == "select" and FR_CODES[i]["text"] == "Inde (+91)"
    a, i, _ = decide(country, F, {})
    assert a == "select" and FR_COUNTRIES[i]["text"] == "Inde"


def test_unmatched_still_reports_no_matching_option():
    F = {"country": "Brazil"}
    country = {"kind": "select", "label": "Country*", "required": True, "options": FR_COUNTRIES, "value": ""}
    assert decide(country, F, {}) == ("unresolved", None, "no matching option")
