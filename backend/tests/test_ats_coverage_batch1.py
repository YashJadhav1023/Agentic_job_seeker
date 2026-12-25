"""ATS apply coverage, batch 1: post-click render polling, Lever heavy-asterisk / sibling labels, dropzone upload checks.

Local fixture pages only (no network). Browser tests need a Chromium, like test_career_apply.py."""
import functools
import http.server
import threading
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
from test_career_apply import F, browser, isolated_form_environment, run  # noqa: F401  (fixtures reused)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fx_site(monkeypatch):
    _orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _descs(browser, url):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    page = ctx.new_page()
    page.goto(url)
    scope, descs = ca._find_form(page)
    return ctx, page, scope, descs


# ---------------------------------------------------------------- X1 post-click render polling
def test_apply_click_spa_route_waits_for_delayed_form(browser, fx_site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 12000)  # form renders 8s after the click, past _open_apply's own wait
    r = run(browser, F, tmp_path, fx_site + "/fx_spa_apply_route.html", dry=True)
    assert r["status"] != "no_form" and r["status"] != "unconfirmed", r
    assert r["filled"] >= 3, r


def test_workday_delayed_signin_reports_login_not_no_form(browser, fx_site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 12000)
    r = run(browser, F, tmp_path, fx_site + "/fx_workday_signin_delayed.html")
    # A generic (non-ATS) Apply click counts as a possible submission, so the final status is capped at "unconfirmed";\n    # the reason must still be the sign-in wall rather than "no form" / "application action was already taken".\n    assert r["reason"] == "needs an account / login" and r["status"] in ("login", "unconfirmed"), r


# ---------------------------------------------------------------- X2 / X3 Lever DOM
def test_lever_heavy_asterisk_marks_radio_required_and_blocks_submit(browser, fx_site, F, tmp_path):
    ctx, page, scope, descs = _descs(browser, fx_site + "/fx_lever_cards.html")
    try:
        radio = next(d for d in descs if d["kind"] == "radio")
        assert "\u2731" in radio["label"] and radio["required"] is True, radio
    finally:
        ctx.close()
    r = run(browser, F, tmp_path, fx_site + "/fx_lever_cards.html")
    assert r["status"] != "applied", r


def test_lever_card_text_field_gets_sibling_label(browser, fx_site):
    ctx, page, scope, descs = _descs(browser, fx_site + "/fx_lever_cards.html")
    try:
        card = next(d for d in descs if d["name"].startswith("cards[1a8df330"))
        assert "Where did you learn about Bounteous" in card["label"], card
        assert card["required"] is True, card
    finally:
        ctx.close()


def test_lever_sibling_label_does_not_borrow_neighbor_in_multi_field_row(browser, fx_site):
    ctx, page, scope, descs = _descs(browser, fx_site + "/fx_lever_cards.html")
    try:
        mystery = next(d for d in descs if d["name"] == "mystery")
        assert mystery["label"] == "", mystery
        assert next(d for d in descs if d["name"] == "org")["label"] == "Company"
    finally:
        ctx.close()


# ---------------------------------------------------------------- X5 dropzone upload verification
def _upload(browser, url, tmp_path, name, show_name=True):
    ctx, page, scope, descs = _descs(browser, url)
    try:
        if not show_name:
            page.evaluate("window.showName = false")
        d = next(x for x in descs if x["kind"] == "file" and x["name"] == "resume")
        pdf = tmp_path / name
        pdf.write_bytes(b"%PDF-1.4 test")
        return cb._apply_action(scope, d, "upload", str(pdf))
    finally:
        ctx.close()


def test_dropzone_upload_verified_by_filename_text(browser, fx_site, tmp_path):
    assert _upload(browser, fx_site + "/fx_dropzone_clears_input.html", tmp_path, "cv_asha.pdf") is True


def test_dropzone_does_not_match_other_file_slot_filename(browser, fx_site, tmp_path):
    # slot 1 clears its input and shows nothing; slot 2 already shows other.pdf, which must not count as slot 1's proof.
    assert _upload(browser, fx_site + "/fx_dropzone_clears_input.html", tmp_path, "other.pdf", show_name=False) is False
