"""Tests for Build 77: OneTrust backdrop dismissal in _open_combobox and Keka named-party data consent."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab
import career_apply_decide as cad


CLARANET_KEKA_CONSENT = (
    "By applying, you hereby accept the data processing terms under the "
    "Privacy policy of CLARANET INDIA PRIVATE LIMITED and the Privacy policy of Keka , "
    "and give consent to the processing of your data as part of this job application."
)


def _checkbox(label: str, required: bool = False) -> dict:
    return {
        "kind": "checkbox",
        "type": "checkbox",
        "tag": "input",
        "label": label,
        "name": "consent",
        "id": "c",
        "required": required,
        "value": "1",
        "checked": False,
        "maxlength": 0,
        "role": "",
        "autocomplete": "",
        "options": [],
        "i": "e1",
    }


def test_keka_named_employer_and_keka_data_consent_is_ticked():
    act, _, note = cad.decide(_checkbox(CLARANET_KEKA_CONSENT), {"qa": {}}, {"company": "CLARANET INDIA"}, None)
    assert act == "check" and note == "consent for this application"


def test_keka_consent_refuses_other_company_or_extra_clauses():
    other = CLARANET_KEKA_CONSENT.replace("CLARANET INDIA PRIVATE LIMITED", "EVILCORP")
    assert cad.decide(_checkbox(other), {"qa": {}}, {"company": "CLARANET INDIA"}, None)[0] != "check"

    extra = CLARANET_KEKA_CONSENT + " and agree to a background check"
    assert cad.decide(_checkbox(extra), {"qa": {}}, {"company": "CLARANET INDIA"}, None)[0] != "check"

    # Broad unmarked T&C stays unticked without explicit user confirmation.
    tc = "Yes, I have read and consent to the terms and conditions."
    assert cad.decide(_checkbox(tc, required=False), {"qa": {}}, {"company": "CLARANET INDIA"}, None)[0] != "check"


def test_open_combobox_dismisses_cookie_overlay_and_retries(monkeypatch):
    events = []
    monkeypatch.setattr(cab, "_dismiss_cookies", lambda page: events.append("dismiss"))

    class _FakePage:
        def wait_for_timeout(self, ms):
            events.append(f"wait:{ms}")

    class _FakeLoc:
        def __init__(self):
            self.page = _FakePage()
            self.clicks = 0
            self.expanded = "false"

        def get_attribute(self, name, timeout=None):
            return self.expanded if name == "aria-expanded" else None

        def click(self, timeout=None):
            self.clicks += 1
            events.append(f"click:{self.clicks}")
            if self.clicks == 1:
                raise TimeoutError("onetrust-pc-dark-filter intercepts pointer events")

        def press(self, key, timeout=None):
            events.append(f"press:{key}")
            self.expanded = "true"

    class _FakeScope:
        def locator(self, sel):
            return SimpleNamespace(all=lambda: [])

    loc = _FakeLoc()
    cab._open_combobox(_FakeScope(), loc)
    assert events == ["click:1", "dismiss", "wait:400", "click:2", "wait:200", "press:ArrowDown", "wait:200"]
