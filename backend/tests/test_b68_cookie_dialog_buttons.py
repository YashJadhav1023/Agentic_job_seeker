"""Regression tests for Build 68: cookie/privacy dialogs and their buttons must not hide
full-page forms, steal navigation, expose cookie toggles as required fields, or mask real
application dialogs and blockers."""
from __future__ import annotations

from contextlib import contextmanager
import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab


@contextmanager
def _open_page():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    try:
        yield page
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


_PRIVACY_TOAST_HTML = """
<div id="privacy-toast" role="dialog" style="position:fixed;bottom:0;left:0;width:588px;height:120px;display:block">
  <p>We use browser storage for site features.</p>
  <input type="hidden" name="toast_state" value="1">
  <a id="privacy-link" href="#privacy" style="display:inline-block">Privacy Statement</a>
  <button id="privacy-close" type="button" style="display:inline-block">Close</button>
</div>
"""

_CONSENT_TOGGLE_DIALOG_HTML = """
<div id="consent-dialog" role="dialog" style="position:fixed;top:0;right:0;width:360px;height:160px;display:block">
  <p>Manage your cookie preferences before browsing.</p>
  <input type="hidden" name="consent_v" value="2">
  <label style="display:block"><input id="analytics-toggle" type="checkbox" required> Analytics cookies</label>
  <button id="consent-save" type="button" style="display:inline-block">Save choices</button>
  <button id="consent-continue" type="button" data-easy-apply-next-button style="display:inline-block">Continue</button>
</div>
"""

_COOKIE_BANNER_HTML = """
<div id="cookie-banner" class="cookie-banner" style="position:fixed;top:170px;right:0;width:320px;height:80px;display:block">
  <p>Essential cookies active.</p>
  <button id="banner-continue" type="button" style="display:inline-block">Continue</button>
</div>
"""

_FULL_PAGE_FORM_HTML = """
<form id="app-form">
  <input type="hidden" name="csrf" value="tok">
  <input id="cntryFields.firstName" type="text" aria-label="Legal Given Name(s)" required style="width:200px;height:32px;display:block">
  <input id="cntryFields.lastName" type="text" aria-label="Legal Family Name" required style="width:200px;height:32px;display:block">
  <input id="email" type="email" aria-label="Email Address" required style="width:200px;height:32px;display:block">
  <button id="form-continue" type="button" style="display:inline-block">Continue</button>
</form>
"""


def test_full_page_form_ignores_privacy_toast_and_cookie_continue_buttons():
    with _open_page() as page:
        page.set_content(f"""
        <html><body>
          {_PRIVACY_TOAST_HTML}
          {_CONSENT_TOGGLE_DIALOG_HTML}
          {_COOKIE_BANNER_HTML}
          {_FULL_PAGE_FORM_HTML}
        </body></html>
        """)

        descs = cab._collect(page)
        assert len(descs) == 3
        assert cab._looks_like_application(descs) is True
        assert all(d["required"] is True for d in descs)
        assert {d["id"] for d in descs} == {"cntryFields.firstName", "cntryFields.lastName", "email"}
        assert not any(d["kind"] == "checkbox" or d["type"] == "hidden" for d in descs)
        assert not any("cookie" in d["label"].lower() or "analytics" in d["label"].lower() for d in descs)

        btns = cab._buttons(page)
        by_id = {b["id"]: b for b in btns}
        assert by_id["form-continue"]["cookie"] is False
        assert cab._nav_kind(by_id["form-continue"]) == "next"
        for cid in ("privacy-link", "privacy-close", "consent-save", "consent-continue", "banner-continue"):
            assert by_id[cid]["cookie"] is True
            assert cab._button_match(by_id[cid], cab.NEXT_RX) is False
            assert cab._nav_kind(by_id[cid]) is None
        assert [b["id"] for b in btns if cab._nav_kind(b)] == ["form-continue"]

        errs = cab._field_errors(page)
        assert len(errs) == 3
        joined = " | ".join(errs)
        assert "Legal Given Name(s)" in joined
        assert "Legal Family Name" in joined
        assert "Email Address" in joined
        assert "analytics" not in joined.lower()
        assert "cookie" not in joined.lower()

        blockers = cab._blockers(page)
        assert blockers["password"] is False
        assert blockers["challenge"] is False
        assert blockers["denied"] is False


def test_phenom_chat_cannot_capture_fields_or_navigation():
    with _open_page() as page:
        page.set_content(_FULL_PAGE_FORM_HTML + """
          <div id="PhenomChatbotWidgetWindow" role="dialog">
            <button>Apply now</button>
            <input required placeholder="Type your first name">
            <button>Submit</button>
          </div>""")
        assert len(cab._collect(page)) == 3
        assert len(cab._field_errors(page)) == 3
        assert [b["id"] for b in cab._buttons(page) if cab._nav_kind(b)] == ["form-continue"]
        assert not cab._apply_candidates(page)


def test_blockers_still_detect_password_and_challenge_with_cookie_dialog():
    with _open_page() as page:
        page.set_content(f"""
        <html><body>
          {_PRIVACY_TOAST_HTML}
          {_COOKIE_BANNER_HTML}
          {_FULL_PAGE_FORM_HTML}
          <input id="pw" type="password" aria-label="Password" style="width:200px;height:32px;display:block">
        </body></html>
        """)
        pw_blockers = cab._blockers(page)
        assert pw_blockers["password"] is True

        page.set_content(f"""
        <html><body>
          {_PRIVACY_TOAST_HTML}
          {_COOKIE_BANNER_HTML}
          {_FULL_PAGE_FORM_HTML}
          <div class="g-recaptcha" style="width:304px;height:78px;display:block"></div>
        </body></html>
        """)
        ch_blockers = cab._blockers(page)
        assert ch_blockers["challenge"] is True


def test_sole_input_free_apply_chooser_above_background_search_form():
    with _open_page() as page:
        page.set_content(f"""
        <html><body>
          {_COOKIE_BANNER_HTML}
          <form id="search-form">
            <input id="search-q" type="text" aria-label="Search jobs" required style="width:240px;height:32px;display:block">
            <button id="bg-search" type="button" style="display:inline-block">Next</button>
          </form>
          <div id="apply-chooser" role="dialog" style="position:fixed;top:120px;left:240px;width:420px;height:180px;display:block">
            <h2>How would you like to apply?</h2>
            <button id="chooser-easy" type="button" style="display:inline-block">Easy Apply</button>
            <button id="chooser-manual" type="button" style="display:inline-block">Apply manually</button>
          </div>
        </body></html>
        """)

        assert cab._collect(page) == []
        assert cab._field_errors(page) == []

        btns = cab._buttons(page)
        by_id = {b["id"]: b for b in btns}
        assert "bg-search" not in by_id
        for cid in ("chooser-easy", "chooser-manual"):
            assert by_id[cid]["cookie"] is False
            assert cab._button_match(by_id[cid], cab.APPLY_RX) is True
        assert by_id["banner-continue"]["cookie"] is True
        assert cab._nav_kind(by_id["banner-continue"]) is None


def test_real_dialog_owns_navigation_over_background_form_and_cookie_toggle():
    with _open_page() as page:
        page.set_content(f"""
        <html><body>
          {_CONSENT_TOGGLE_DIALOG_HTML}
          <form id="bg-form">
            <input id="bg-first" type="text" aria-label="Legal Given Name(s)" required style="width:200px;height:32px;display:block">
            <input id="bg-last" type="text" aria-label="Legal Family Name" required style="width:200px;height:32px;display:block">
            <input id="bg-email" type="email" aria-label="Email Address" required style="width:200px;height:32px;display:block">
            <button id="bg-next" type="button" style="display:inline-block">Next</button>
          </form>
          <div id="real-app-dialog" role="dialog" aria-modal="true" aria-label="Job Application"
               style="position:fixed;top:40px;left:180px;width:560px;height:320px;display:block">
            <h2>Job Application</h2>
            <input id="dlg-phone" type="tel" aria-label="Phone Number" required style="width:200px;height:32px;display:block">
            <button id="dlg-continue" type="button" style="display:inline-block">Continue</button>
          </div>
        </body></html>
        """)

        descs = cab._collect(page)
        assert [d["id"] for d in descs] == ["dlg-phone"]
        assert descs[0]["required"] is True

        btns = cab._buttons(page)
        by_id = {b["id"]: b for b in btns}
        assert "bg-next" not in by_id
        assert by_id["dlg-continue"]["cookie"] is False
        assert cab._nav_kind(by_id["dlg-continue"]) == "next"
        assert by_id["consent-continue"]["cookie"] is True
        assert cab._nav_kind(by_id["consent-continue"]) is None
        assert by_id["consent-save"]["cookie"] is True
        assert cab._nav_kind(by_id["consent-save"]) is None
        assert [b["id"] for b in btns if cab._nav_kind(b)] == ["dlg-continue"]

        errs = cab._field_errors(page)
        assert len(errs) == 1
        assert "Phone Number" in errs[0]


def test_easy_apply_review_dialog_submit_over_background_form():
    with _open_page() as page:
        page.set_content(f"""
        <html><body>
          {_CONSENT_TOGGLE_DIALOG_HTML}
          <form id="bg-form">
            <input id="bg-first" type="text" aria-label="Legal Given Name(s)" required style="width:200px;height:32px;display:block">
            <input id="bg-last" type="text" aria-label="Legal Family Name" required style="width:200px;height:32px;display:block">
            <input id="bg-email" type="email" aria-label="Email Address" required style="width:200px;height:32px;display:block">
            <button id="bg-submit" type="submit" style="display:inline-block">Submit application</button>
          </form>
          <div id="easy-apply-review" role="dialog" aria-modal="true" class="jobs-easy-apply-modal"
               style="position:fixed;top:40px;left:200px;width:600px;height:400px;display:block">
            <h2>Review your application</h2>
            <p>Confirm your details before submitting.</p>
            <button id="review-submit" type="button" data-easy-apply-submit-button style="display:inline-block">Submit application</button>
          </div>
        </body></html>
        """)

        assert cab._collect(page) == []
        assert cab._field_errors(page) == []

        btns = cab._buttons(page)
        by_id = {b["id"]: b for b in btns}
        assert "bg-submit" not in by_id
        assert by_id["review-submit"]["cookie"] is False
        assert by_id["review-submit"]["li"] == "submit"
        assert cab._nav_kind(by_id["review-submit"]) == "submit"
        assert cab._nav_kind(by_id["review-submit"], "linkedin") == "submit"
        assert by_id["consent-continue"]["cookie"] is True
        assert cab._nav_kind(by_id["consent-continue"]) is None
        assert cab._nav_kind(by_id["consent-continue"], "linkedin") is None
        assert [b["id"] for b in btns if cab._nav_kind(b, "linkedin")] == ["review-submit"]
