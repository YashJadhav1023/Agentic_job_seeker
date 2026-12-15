"""Regression coverage for localized country and calling-code choices."""
import pytest

from career_apply_decide import decide, match_option
from career_apply_fields import intent


def opts(*names):
    return [{"text": "Choose", "value": "", "placeholder": True}] + [
        {"text": name, "value": name} for name in names]


@pytest.mark.parametrize("answer, target", [
    ("India", "インド"), ("India", "印度"), ("India", "Índia"),
    ("Germany", "Duitsland"), ("IN", "Inde"), ("IND", "Indien"),
    ("Japan", "日本"), ("Brazil", "Brasilien"), ("Switzerland", "Suisse"),
    ("South Korea", "韓国"), ("Netherlands", "Países Bajos"),
    ("Côte d’Ivoire", "Costa d'Avorio"), ("日本", "JP"),
])
def test_country_aliases(answer, target):
    assert match_option(opts("Canada", target), answer) == 2


@pytest.mark.parametrize("answer, target", [
    ("IN (+91)", "Inde (+91)"), ("India", "IN (+91)"),
    ("India", "印度 (+91)"), ("+91", "91"),
    ("+91 0000000000", "91"), ("+910000000000", "India (+91)"),
    ("91", "インド (+91)"), ("US (+1)", "États-Unis (+1)"),
])
def test_calling_codes(answer, target):
    assert match_option(opts("Canada (+1)", target), answer) == 2


@pytest.mark.parametrize("answer, names", [
    ("+1", ("USA (+1)", "Canada (+1)")),
    ("India", ("India", "Inde")),
    ("India (+92)", ("India (+91)", "Pakistan (+92)")),
    ("India", ("British Indian Ocean Territory", "Canada")),
    ("+910000000000", ("Canada (+1)", "United States (+1)")),
])
def test_ambiguous_or_contradictory_choices_are_not_guessed(answer, names):
    assert match_option(opts(*names), answer) is None


@pytest.mark.parametrize("label", ["国*", "Pays*", "Land*", "País*", "Paese*", "国家*", "Country*"])
def test_country_field_from_profile(label):
    d = {"kind": "select", "label": label, "required": True,
         "options": opts("Canada", "インド")}
    assert intent(d) == "country"
    assert decide(d, {"country": "India"}, {})[:2] == ("select", 2)


@pytest.mark.parametrize("label", ["Phone country code*", "Indicatif*", "Ländervorwahl*", "国番号*", "Código de país*"])
def test_phone_country_code_from_profile(label):
    d = {"kind": "select", "label": label, "required": True,
         "options": opts("Canada (+1)", "Inde (+91)")}
    assert decide(d, {"phone": "+910000000000", "country": "Canada"}, {})[:2] == ("select", 2)


@pytest.mark.parametrize("label, phone, country, field_attrs, expected", [
    ("Dial code*", "+91 98765 43210", "", {}, ("fill", "+91")),
    ("Enter your dial code", "+91 98765 43210", "", {}, ("fill", "+91")),
    ("Country calling code", "9876543210", "India", {}, ("fill", "+91")),
    ("国番号", "+81 90 1234 5678", "", {}, ("fill", "+81")),
    ("Mobile phone country code", "+44 20 7946 0000", "India", {}, ("fill", "+44")),
    ("Dial code", "9876543210", "", {}, ("unresolved", None)),
    ("Dial code", "+91 98765 43210", "", {"maxlength": 2}, ("fill", "91")),
    # A note in brackets describes the code field itself; it does not make it a phone number field.
    ("Dial code (no spaces)", "+91 98765 43210", "", {}, ("fill", "+91")),
    ("Código de país (con +)", "+34 600 000 000", "", {}, ("fill", "+34")),
])
def test_phone_country_code_text_field(label, phone, country, field_attrs, expected):
    d = {"kind": "text", "label": label, "required": True, **field_attrs}
    assert decide(d, {"phone": phone, "country": country}, {})[:2] == expected


@pytest.mark.parametrize("label", [
    "Mobile number (including dialling code)",
    "Phone (with dialling code)",
    "電話番号（国番号を含む）",
    # The code named inside brackets is part of the number the field asks for.
    "Phone (dial code first)",
    "Teléfono con código de país",
])
def test_phone_number_with_calling_code_in_label(label):
    d = {"kind": "text", "label": label, "required": True}
    assert decide(d, {"phone": "+91 98765 43210"}, {})[:2] == ("fill", "+91 98765 43210")


def test_full_option_list_is_used_beyond_question_display_limit():
    options = opts(*["Other country %s" % i for i in range(40)], "印度")
    d = {"kind": "radio", "label": "国*", "required": True, "options": options}
    assert decide(d, {"country": "India"}, {})[:2] == ("choose", 41)


def test_searchable_country_combobox_filters_in_the_page_language():
    from career_apply_browser import _apply_action

    class Combo:
        def __init__(self):
            self.page = self
            self.typed = ""
            self.queries = []

        def fill(self, value, **kwargs):
            self.typed = value
            self.queries.append(value)

        def wait_for_timeout(self, ms):
            pass

        def get_attribute(self, name):
            return None

        def input_value(self):
            return self.typed

    class Option:
        def __init__(self, combo):
            self.combo = combo

        def is_visible(self):
            return True

        def inner_text(self):
            return "インド"

        def click(self, **kwargs):
            self.combo.typed = self.inner_text()

    class Scope:
        def __init__(self):
            self.combo = Combo()

        def locator(self, selector):
            if selector.startswith("[data-ajs="):
                return type("Locator", (), {"first": self.combo})()
            return self

        def all(self):
            return [Option(self.combo)] if self.combo.typed == "インド" else []

    scope = Scope()
    d = {"kind": "text", "role": "combobox", "label": "国*", "i": "e1"}
    assert _apply_action(scope, d, "fill", "India")
    assert scope.combo.input_value() == "インド"
    assert scope.combo.queries[0] == "India"
