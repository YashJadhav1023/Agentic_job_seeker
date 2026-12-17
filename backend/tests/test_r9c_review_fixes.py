"""Fixes for the OpenQodex review of the send-rate branch (17 Dec 2026).

1. The INR words (lpa, lakh, lac, inr, rupee) count only as whole words: "workplace" or "placement" is not a rupee sign.
2. After a verified redirect to a supported ATS, the ATS adapter runs on the ATS form (res["ats"] is set).
3. The interactive fallback for a salary question sees the same page text as decide().
"""
import pytest

import career_apply_browser as cb
import career_apply_fields as caf
from test_r9_redirect import F, _form, _redirect_html, _run, browser, isolated  # noqa: F401 - pytest fixtures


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

    def fake_ask_missing(missing, F_, job, ask_user, budget, ask=None):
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
