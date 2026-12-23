"""ATS apply coverage, batch 2: Ashby CSS-asterisk required, intl-tel-input phone, start-date fact, city combobox.

Local fixture pages only (no network). Browser tests need a Chromium, like test_career_apply.py."""
import functools
import http.server
import threading
from pathlib import Path

import pytest

import career_apply_browser as cb
from ats import kit, onepage, workday
from test_career_apply import F, browser, isolated_form_environment  # noqa: F401  (fixtures reused)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
YESNO = "Are you legally authorized to work full-time in the country where this job is based?"


@pytest.fixture
def fx_site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def opened(browser, fx_site):
    ctxs = []

    def go(path):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.set_default_timeout(8000)
        ctxs.append(ctx)
        page = ctx.new_page()
        page.goto(fx_site + path)
        return page

    yield go
    for c in ctxs:
        c.close()


# ---------------------------------------------------------------- Ashby CSS asterisk
def test_ashby_css_asterisk_yesno_is_required(opened):
    page = opened("/fx_ashby_yesno_css_asterisk.html")
    assert page.locator("form").count() == 0
    assert "*" not in page.locator("label").first.inner_text()
    groups = page.evaluate(onepage.ASHBY_YESNO_JS)
    assert len(groups) == 1 and groups[0]["label"] == YESNO and groups[0]["required"] is True, groups
    by_id = {w["id"]: w for w in kit.widgets(page, "input")}
    assert by_id["why"]["required"] is True, by_id
    scope, descs = page, cb._collect(page)
    assert next(d for d in descs if d["id"] == "why")["required"] is True, descs


def test_ashby_optional_field_without_css_asterisk_not_required(opened):
    page = opened("/fx_ashby_yesno_css_asterisk.html")
    by_id = {w["id"]: w for w in kit.widgets(page, "input")}
    assert by_id["nick"]["required"] is False, by_id
    scope, descs = page, cb._collect(page)
    assert next(d for d in descs if d["id"] == "nick")["required"] is False, descs


# ---------------------------------------------------------------- intl-tel-input phone
def _phone(opened, query=""):
    page = opened("/fx_workable_iti_phone.html" + query)
    scope, descs = page, cb._collect(page)
    return scope, next(d for d in descs if d["id"] == "input_phone")


def test_iti_phone_national_digits_accepted(opened):
    scope, d = _phone(opened)
    assert cb._apply_action(scope, d, "fill", "+919876543210") is True
    assert scope.locator("#input_phone").input_value() == "9876543210"


def test_iti_phone_wrong_dial_code_rejected(opened):
    scope, d = _phone(opened, "?dial=%2B1")
    assert cb._apply_action(scope, d, "fill", "+919876543210") is False


# ---------------------------------------------------------------- earliest start date fact
@pytest.mark.parametrize("fact,expect", [
    ("2027-02-03", ("2027", "02", "03")),
    (None, None), ("", None), ("ASAP", None), ("next month", None), ("2027-13-40", None), ("2027-2-3", None),
])
def test_iso_date_parts(fact, expect):
    assert kit.iso_date_parts(fact) == expect


def test_start_date_uses_profile_fact_only(opened):
    for part, want in (("Month", "02"), ("Day", "03"), ("Year", "2027")):
        w = {"id": f"startDate-dateSection{part}-input", "label": "Start Date"}
        assert workday._date_value(w, {"earliest_start_date": "2027-02-03"}) == want
        assert workday._date_value(w, {}) == ""
        assert workday._date_value(w, {"earliest_start_date": "ASAP"}) == ""
    birth = {"id": "birthDate-dateSectionYear-input", "label": "Date of Birth"}
    assert workday._date_value(birth, {"earliest_start_date": "2027-02-03"}) == ""

    page = opened("/fx_ashby_yesno_css_asterisk.html")
    assert onepage._ashby_dates({"earliest_start_date": "ASAP"}, page) == ["Earliest start date"]
    assert page.locator("#start").input_value() == ""
    page = opened("/fx_ashby_yesno_css_asterisk.html")
    assert onepage._ashby_dates({}, page) == ["Earliest start date"]
    assert page.locator("#start").input_value() == ""
    page = opened("/fx_ashby_yesno_css_asterisk.html")
    assert onepage._ashby_dates({"earliest_start_date": "2027-02-03"}, page) == []
    assert page.locator("#start").input_value() == "2027-02-03"


# ---------------------------------------------------------------- city combobox
def _city(opened, query=""):
    page = opened("/fx_city_combobox.html" + query)
    scope, descs = page, cb._collect(page)
    return scope, next(d for d in descs if d["id"] == "city")


def test_city_combobox_picks_unique_city_region_option(opened):
    scope, d = _city(opened)
    assert d.get("role") == "combobox"
    assert cb._apply_action(scope, d, "fill", "Pune", {"city": "Pune", "state": "Maharashtra"}) is True
    assert scope.locator("#city").input_value() == "Pune, Maharashtra, India"


def test_city_combobox_ambiguous_options_rejected(opened):
    scope, d = _city(opened, "?ambig=1")
    assert cb._apply_action(scope, d, "fill", "Pune", {"city": "Pune"}) is False


