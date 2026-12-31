"""Fixes for the OpenQodex reviews of the send-rate branch (17 Dec 2026).

1. The INR words (lpa, lakh, lac, inr, rupee) count only as whole words: "workplace" or "placement" is not a rupee sign.
2. After a verified redirect to a supported ATS, the ATS adapter runs on the ATS form (res["ats"] is set).
3. The interactive fallback for a salary question sees the same page text as decide().
Re-review: 4. a country-only job location ("India") still matches a published city in that country.
5. A preview never accepts a move to another site after its Apply click, because a live run cannot (the click may
   have submitted), so the preview does not promise what the live run will not do.
"""
import pytest

import career_apply_browser as cb
import career_apply_fields as caf
import career_resolve as cr
from test_r9_redirect import F, _form, _redirect_html, _run, browser, isolated  # noqa: F401 - pytest fixtures
from test_r9_routes import Response


# ---------------------------------------------------------------- 1: whole-word INR signals
@pytest.mark.parametrize("page", ["A great workplace culture.", "Our placement team will contact you.",
                                  "We do not lack ambition.", "An inrush of applications."])
def test_ordinary_words_are_not_an_india_signal(page):
    assert caf.money(450000, "* What is your current CTC?", {"location": "Remote"}, page_text=page) is None


def test_a_label_word_containing_lac_is_not_a_lakh_unit():
    assert caf.money(600000, "Expected CTC for placement", {"location": "Remote"}) is None
    assert caf.money(600000, "Expected CTC for placement", {"location": "Pune, India"}) == "600000"


@pytest.mark.parametrize("page", ["Salary 12 LPA", "Up to 12LPA", "CTC 8 lakhs", "Up to 10 lacs", "INR 9,00,000",
                                  "Rs. 6,00,000", "Budget in rupees", "₹ 8,00,000"])
def test_real_india_signals_still_count(page):
    assert caf.money(450000, "* What is your current CTC?", {"location": "Remote"}, page_text=page) == "450000"


def test_lakh_units_in_the_label_still_format_as_lakhs():
    assert caf.money(650000, "Current CTC (in lakhs)") == "6.5"
    assert caf.money(600000, "Expected CTC in LPA") == "6"
    assert caf.money(800000, "Expected CTC (Lacs)") == "8"


# ---------------------------------------------------------------- 2: ATS kind after a verified redirect
def test_verified_redirect_sets_the_ats_kind(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, events = _run(browser, F, tmp_path, start, {start: _redirect_html(target), target: _form()}, dry=True)
    assert res["status"] == "dry_filled", res
    assert res.get("ats") == "greenhouse", res
    assert events == [] and res["submission_attempted"] is False


def test_verified_redirect_runs_the_ats_adapter(browser, F, tmp_path, monkeypatch):
    import ats
    calls = []
    real = ats.prepare

    def spy(kind, scope, F_, job, ask=None):
        calls.append(kind)
        return real(kind, scope, F_, job, ask)

    monkeypatch.setattr(ats, "prepare", spy)
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, _ = _run(browser, F, tmp_path, start, {start: _redirect_html(target), target: _form()}, dry=True)
    assert res["status"] == "dry_filled", res
    assert calls and set(calls) == {"greenhouse"}, calls


# ---------------------------------------------------------------- 3: the app fallback sees the page text
def test_interactive_fallback_gets_the_page_text(browser, F, tmp_path, monkeypatch):
    from test_r9_money_apply import JOB, SALARY_FORM, URL
    seen = {}

    def fake_ask_missing(missing, F_, job, ask_user, budget, ask=None, all_descs=None):
        seen["page_text"] = job.get("page_text") or ""
        return 0

    monkeypatch.setattr(cb, "_ask_missing", fake_ask_missing)
    body = SALARY_FORM.format(posting="<p>Salary band: $90,000 - $120,000 USD per year.</p>")
    ctx = browser.new_context()
    ctx.set_default_timeout(8000)
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
              if r.request.url.split("?")[0] == URL else r.abort())
    try:
        res = cb.apply_one(ctx, dict(JOB), F, True, ask_user=lambda *a, **k: None, shot_dir=tmp_path / "shots",
                           step_pause_ms=20)
    finally:
        ctx.close()
    assert res["status"] == "unresolved", res
    assert "USD" in seen.get("page_text", ""), seen  # the fallback saw the same page text as decide()


# ---------------------------------------------------------------- 4: a country-only location is not a conflicting city
@pytest.mark.parametrize(("job_loc", "pub_loc", "accepted"), [
    ("India", "Bengaluru, Karnataka, India", True),  # LinkedIn shows a country-wide posting as "India"
    ("India", "Remote, India", True),
    ("Karnataka, India", "Bengaluru, Karnataka, India", True),
    ("Bengaluru, Karnataka, India", "India", True),  # the ATS names no city
    ("Pune, Maharashtra, India", "Bengaluru, Karnataka, India", False),  # two named cities still conflict
    ("United States", "Bengaluru, Karnataka, India", False),
    # third review: a city is not another city that contains its name, nor a state of the same name
    ("New York, NY", "York, United Kingdom", False),
    ("York, United Kingdom", "New York, NY, USA", False),
    ("Washington, DC", "Seattle, Washington, United States", False),
    # several places in one published location, a dash or a note in brackets
    ("Pune, Maharashtra, India", "Bengaluru / Pune", True),
    ("Pune, Maharashtra, India", "Bengaluru or Hyderabad", False),
    ("India", "Remote - India", True),
    ("Dallas, TX", "Dallas, TX (Hybrid)", True),
    # fourth review: one city name in two countries is two places; Greater Noida is not Noida
    ("Cambridge, MA, USA", "Cambridge, UK", False),
    ("Hyderabad, Sindh, Pakistan", "Hyderabad, Telangana, India", False),
    ("Pune, MH", "Pune, Maharashtra, India", True),  # a state abbreviation is not a country
    ("Bengaluru, Karnataka", "Bengaluru, India", True),
    ("Greater Noida, Uttar Pradesh, India", "Noida, Uttar Pradesh, India", False),
    ("Greater Bengaluru Area, Karnataka, India", "Bengaluru, India", True),
    # fifth review: the US state Georgia is not the country Georgia
    ("Atlanta, Georgia", "Atlanta, GA, USA", True),
    ("Atlanta, Georgia", "Atlanta, USA", True),
])
def test_country_only_location_still_matches_a_city_in_it(job_loc, pub_loc, accepted):
    job = {"company": "Acme", "title": "DevOps Engineer", "location": job_loc}
    url = "https://boards.greenhouse.io/acme/jobs/2"
    body = {"id": 2, "title": "DevOps Engineer", "location": {"name": pub_loc}}
    assert cr.verify_explicit_route(job, url, http=lambda *a, **k: Response(200, body)) == (url if accepted else "")


# ---------------------------------------------------------------- 5: preview and live agree after an Apply click
JOB_PAGE = """<!doctype html><html><head><title>DevOps Engineer - Acme Corp</title></head><body>
<h1>DevOps Engineer</h1><p>Acme Corp is hiring a DevOps Engineer in Pune.</p>
<button type="button" onclick="window.location.href='{target}'">Apply now</button></body></html>"""


@pytest.mark.parametrize("dry", [True, False])
def test_a_move_to_the_own_ats_after_a_clean_apply_click_goes_on_in_preview_and_live_alike(browser, F, tmp_path, dry):
    """Changed on purpose (item 1), both used to stop: the click of an unknown visitor only opened a page, and that page is
    the company's own portal with the exact title. Tenant, title and the duplicate check are the same as for a redirect."""
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, _ = _run(browser, F, tmp_path, start, {start: JOB_PAGE.format(target=target), target: _form()}, dry=dry)
    assert res["verified_url"] == target and res["filled"] > 0 and res.get("reason_code") != "unverified_redirect", res


@pytest.mark.parametrize("dry", [True, False])
@pytest.mark.parametrize("extra,tenant", [("", "othercorp"), ("fetch('/api/apply?job=1');", "acme")], ids=["another_tenant", "it_asked_to_apply"])
def test_a_move_after_an_apply_click_that_is_not_proven_stops_in_preview_and_live_alike(browser, F, tmp_path, dry, extra, tenant):
    start = "https://careers.acme.example/jobs/devops"
    target = f"https://job-boards.greenhouse.io/{tenant}/jobs/123"
    page = JOB_PAGE.format(target=target).replace('onclick="', f'onclick="{extra}')
    res, events = _run(browser, F, tmp_path, start, {start: page, target: _form()}, dry=dry)
    assert res.get("reason_code") == "unverified_redirect" and res["filled"] == 0, res
    assert res["status"] == ("unconfirmed" if extra and not dry else "no_form"), res


STEP_ONE = """<!doctype html><html><head><title>DevOps Engineer - Acme Corp</title></head><body>
<h1>DevOps Engineer</h1><p>Acme Corp</p>
<form id="f" onsubmit="event.preventDefault()">
  <label for="fn">First name *</label><input id="fn" name="first_name" required>
  <label for="ln">Last name *</label><input id="ln" name="last_name" required>
  <label for="em">Email *</label><input id="em" type="email" name="email" required>
  <label for="ph">Phone *</label><input id="ph" type="tel" name="phone" required>
  <button type="button" onclick="window.location.href='{target}'">Next</button>
</form></body></html>"""


@pytest.mark.parametrize("dry", [True, False])
def test_a_move_to_an_ats_after_a_next_click_stops_in_preview_and_live_alike(browser, F, tmp_path, dry):
    start = "https://careers.acme.example/jobs/devops/apply"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    res, events = _run(browser, F, tmp_path, start, {start: STEP_ONE.format(target=target), target: _form()}, dry=dry)
    assert res.get("reason_code") == "unverified_redirect", res
    assert res["status"] == ("no_form" if dry else "unconfirmed"), res
    assert events == []


# ---------------------------------------------------------------- 6: the profile state settles a city that exists twice
def test_greenhouse_city_with_two_same_name_options_is_settled_by_the_profile_state():
    import ats.greenhouse as gh
    opts = ["Hyderabad, Sindh, Pakistan", "Hyderabad, Telangana, India"]
    assert gh.pick_combobox_option(opts, "Hyderabad", is_city=True, region="Telangana") == 1
    assert gh.pick_combobox_option(opts, "Hyderabad", is_city=True) is None  # no state: still a tie
    assert gh.pick_combobox_option(opts, "Hyderabad", is_city=True, region="Punjab") is None
    assert gh._match_profile_option("city", opts, {"city": "Hyderabad", "state": "Telangana"}) == 1


# ---------------------------------------------------------------- 7: "minimum expected salary" asks for the floor
@pytest.mark.parametrize(("label", "expected"), [
    ("What is your minimum expected salary?", "min_ctc"),
    ("Minimum expected CTC", "min_ctc"),
    ("Expected minimum salary (INR)", "min_ctc"),
    ("What is your expected CTC?", "expected_ctc"),
    ("What is your current CTC?", "current_ctc"),
    ("Admin Assistant expected salary", "expected_ctc"),  # "admin" is not "min"
    ("Sysadmin current CTC", "current_ctc"),
])
def test_minimum_expected_salary_is_the_minimum(label, expected):
    d = {"kind": "text", "type": "text", "label": label, "name": "", "id": "", "autocomplete": "", "required": True,
         "value": "", "checked": False, "options": [], "maxlength": 0, "role": "", "i": "e1"}
    assert caf.intent(d) == expected
