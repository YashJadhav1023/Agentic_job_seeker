"""Isolated Chromium tests for Build 70 Workday / career-site login surface detection.

Verifies that a genuine visible candidate form (resume upload + recognizable candidate fields)
is treated as fillable despite header Sign In controls or soft login copy, while genuine login,
password, OTP/verification, captcha, access-denied, login-URL, and modal-overlay walls still block.
"""
from __future__ import annotations

import contextlib
import sys
import types
from unittest.mock import patch

import pytest
from conftest import launch_chromium

import career_apply_browser as cab

WORKDAY_APPLY_URL = (
    "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Remote/Software-Engineer_R12345/apply/applyManually"
)
WORKDAY_METHODS_URL = (
    "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Remote/Software-Engineer_R12345/apply/applicationMethods"
)
GENERIC_APPLY_URL = "https://careers.example.com/jobs/12345/apply"

CANDIDATE_FIELDS_HTML = """
  <form id="app-form">
    <div>
      <label for="resume">Resume *</label>
      <input id="resume" name="resume" type="file" accept=".pdf,.doc,.docx">
    </div>
    <div><label for="first">First Name *</label><input id="first" name="firstName" type="text"></div>
    <div><label for="last">Last Name *</label><input id="last" name="lastName" type="text"></div>
    <div><label for="email">Email *</label><input id="email" name="email" type="email"></div>
    <div><label for="phone">Phone *</label><input id="phone" name="phone" type="tel"></div>
    <button type="submit">Submit Application</button>
  </form>
"""


def _page_html(body: str, *, title: str = "Software Engineer - Apply") -> str:
    return f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title></head><body>{body}</body></html>"


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


def _open_fixture(browser, url: str, html: str, extra_routes: dict[str, str] | None = None):
    served = {url: html, **(extra_routes or {})}
    ctx = browser.new_context()

    def _route(route):
        body = served.get(route.request.url)
        if body is not None:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
        else:
            route.abort()

    ctx.route("**/*", _route)
    page = ctx.new_page()
    page.goto(url, wait_until="domcontentloaded")
    return ctx, page


def test_workday_candidate_form_with_header_signin_and_soft_copy_is_fillable(browser):
    html = _page_html(
        """
        <header>
          <button type="button" data-automation-id="utilityButtonSignIn">Sign In</button>
        </header>
        <main>
          <h1>Software Engineer</h1>
          <p>Already have an account? Sign in to apply faster.</p>
          """ + CANDIDATE_FIELDS_HTML + """
        </main>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is False
        res = {"application_method": "career", "ats": "workday", "submission_attempted": False}
        assert cab._blocked(page, res) is False
        assert cab._set_sign_in_only(page, "career", res) is False
        scope, descs = cab._find_form(page)
        assert scope is not None
        assert cab._strong_candidate_form(descs) is True
    finally:
        ctx.close()


def test_generic_candidate_form_with_dropzone_resume_and_soft_account_copy_is_fillable(browser):
    html = _page_html(
        """
        <header><a href="#signin">Sign In</a></header>
        <main>
          <h1>Backend Engineer</h1>
          <p>Create an account or sign in to continue.</p>
          <form id="application-form">
            <div class="upload-box">
              <label for="resume-upload">Upload Resume</label>
              <input id="resume-upload" name="resume_file" type="file"
                     style="position:absolute;width:1px;height:1px;opacity:0">
            </div>
            <div><label for="name">Full Name</label><input id="name" name="name" type="text"></div>
            <div><label for="email">Email</label><input id="email" name="email" type="email"></div>
            <button type="submit">Submit Application</button>
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, GENERIC_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is False
        assert cab._set_sign_in_only(page, "career", {"submission_attempted": False}) is False
        scope, descs = cab._find_form(page)
        assert scope is not None
        assert cab._strong_candidate_form(descs) is True
    finally:
        ctx.close()


def test_password_login_form_still_blocks(browser):
    html = _page_html(
        """
        <main>
          <h1>Sign In</h1>
          <form>
            <label for="email">Email</label><input id="email" type="email">
            <label for="pw">Password</label><input id="pw" type="password">
            <button type="submit">Sign In</button>
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert blockers["password"] is True
        assert cab._login_required(page, blockers) is True
        res = {"submission_attempted": False}
        assert cab._blocked(page, res) is True
        assert res["status"] == "login"
    finally:
        ctx.close()


def test_create_account_with_password_and_resume_still_blocks(browser):
    html = _page_html(
        """
        <main>
          <p>Create an account to apply.</p>
          <form>
            <label for="resume">Resume</label><input id="resume" type="file">
            <label for="first">First Name</label><input id="first" type="text">
            <label for="last">Last Name</label><input id="last" type="text">
            <label for="email">Email</label><input id="email" type="email">
            <label for="pw">Create Password</label><input id="pw" type="password">
            <button type="submit">Create Account</button>
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


def test_new_account_form_without_resume_still_blocks(browser):
    html = _page_html(
        """
        <main>
          <p>Create an account to apply.</p>
          <form>
            <label for="first">First Name</label><input id="first" type="text">
            <label for="last">Last Name</label><input id="last" type="text">
            <label for="email">Email</label><input id="email" type="email">
            <button type="submit">Create Account</button>
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, GENERIC_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


def test_resume_with_single_identity_field_is_insufficient(browser):
    html = _page_html(
        """
        <main>
          <p>Sign in to continue.</p>
          <form>
            <label for="resume">Resume</label><input id="resume" type="file">
            <label for="email">Email</label><input id="email" type="email">
            <button type="submit">Continue</button>
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, GENERIC_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


@pytest.mark.parametrize(
    "wall_text",
    [
        "You must be logged in to apply.",
        "You need to be signed in before submitting.",
        "Enter your email to sign in.",
        "Enter your email to get a code.",
        "Enter your email to continue.",
        "Verify your email before applying.",
        "Enter the OTP sent to your phone.",
        "Sign in with your email using a one-time code.",
        "Sign in to continue. We will email you a magic link.",
    ],
)
def test_hard_login_otp_and_verification_copy_still_block_even_with_form(browser, wall_text):
    html = _page_html(f"<main><p>{wall_text}</p>{CANDIDATE_FIELDS_HTML}</main>")
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


def test_verification_code_field_or_captcha_field_prevents_override(browser):
    assert not cab._strong_candidate_form([
        {"kind": "file", "label": "Resume"},
        {"kind": "text", "label": "First Name"},
        {"kind": "text", "label": "Last Name"},
        {"kind": "text", "label": "Code", "autocomplete": "one-time-code"},
    ])
    otp_html = _page_html(
        """
        <main>
          <p>Sign in to continue.</p>
          <form>
            <label for="resume">Resume</label><input id="resume" type="file">
            <label for="first">First Name</label><input id="first" type="text">
            <label for="last">Last Name</label><input id="last" type="text">
            <label for="email">Email</label><input id="email" type="email">
            <label for="vcode">Verification code</label><input id="vcode" name="verification_code" type="text">
          </form>
        </main>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, otp_html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
        assert cab._strong_candidate_form(cab._collect(page)) is False
    finally:
        ctx.close()

    cap_html = _page_html(
        """
        <main>
          <p>Sign in to continue.</p>
          <form>
            <label for="resume">Resume</label><input id="resume" type="file">
            <label for="first">First Name</label><input id="first" type="text">
            <label for="last">Last Name</label><input id="last" type="text">
            <label for="email">Email</label><input id="email" type="email">
            <label for="cap">Captcha</label><input id="cap" name="captcha" type="text">
          </form>
        </main>
        """
    )
    ctx2, page2 = _open_fixture(browser, WORKDAY_APPLY_URL, cap_html)
    try:
        blockers = cab._blockers(page2)
        assert cab._login_required(page2, blockers) is True
        assert cab._strong_candidate_form(cab._collect(page2)) is False
    finally:
        ctx2.close()


@pytest.mark.parametrize(
    "blocked_url",
    [
        "https://acme.wd5.myworkdayjobs.com/en-US/Careers/signin",
        "https://careers.example.com/login",
        "https://careers.example.com/authwall",
        "https://login.naukri.com/nLogin/Login.php",
    ],
)
def test_login_urls_still_block_even_with_candidate_fields(browser, blocked_url):
    html = _page_html(f"<main><p>Sign in to apply.</p>{CANDIDATE_FIELDS_HTML}</main>")
    ctx, page = _open_fixture(browser, blocked_url, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


def test_access_denied_and_challenge_still_block_even_with_candidate_fields(browser):
    denied_html = _page_html(
        f"<main><h1>Access Denied</h1><p>Sign in to apply.</p>{CANDIDATE_FIELDS_HTML}</main>",
        title="Access Denied",
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, denied_html)
    try:
        blockers = cab._blockers(page)
        assert blockers["denied"] is True
        assert cab._login_required(page, blockers) is True
        res = {"submission_attempted": False}
        assert cab._blocked(page, res) is True
        assert res["reason_code"] == "access_denied"
    finally:
        ctx.close()

    challenge_html = _page_html(
        f"<main><p>Verify you are human</p><p>Sign in to apply.</p>{CANDIDATE_FIELDS_HTML}</main>",
        title="Human Verification",
    )
    ctx2, page2 = _open_fixture(browser, WORKDAY_APPLY_URL, challenge_html)
    try:
        blockers = cab._blockers(page2)
        assert blockers["challenge"] is True
        assert cab._login_required(page2, blockers) is True
        res = {"submission_attempted": False}
        assert cab._blocked(page2, res) is True
        assert res["reason_code"] == "human_verification"
    finally:
        ctx2.close()


def test_modal_login_dialog_over_background_candidate_form_still_blocks(browser):
    html = _page_html(
        """
        <main>""" + CANDIDATE_FIELDS_HTML + """</main>
        <div role="dialog" aria-modal="true" style="position:fixed;inset:40px;background:#fff;z-index:99;">
          <h2>Sign in to continue</h2>
          <label for="modal-email">Email</label>
          <input id="modal-email" type="email">
          <button type="button">Continue</button>
        </div>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        blockers = cab._blockers(page)
        assert cab._login_required(page, blockers) is True
    finally:
        ctx.close()


def test_workday_sign_in_only_page_without_form_still_reports_account_required(browser):
    html = _page_html(
        """
        <header>
          <button type="button" data-automation-id="utilityButtonSignIn">Sign In</button>
        </header>
        <main><h1>Software Engineer</h1><p>Please sign in to view your application status.</p></main>
        """
    )
    ctx, page = _open_fixture(browser, WORKDAY_APPLY_URL, html)
    try:
        res = {"ats": "workday", "submission_attempted": False}
        assert cab._set_sign_in_only(page, "career", res) is True
        assert res["status"] == "no_form"
        assert res["reason_code"] == "account_required"
    finally:
        ctx.close()


def test_make_human_cleared_returns_bot_to_candidate_form_and_keeps_real_blockers(browser):
    methods_html = _page_html("<main><p>Choose an application method. Sign in to apply.</p></main>")
    password_html = _page_html(
        "<main><form><label for='e'>Email</label><input id='e' type='email'>"
        "<label for='p'>Password</label><input id='p' type='password'><button>Sign In</button></form></main>"
    )
    otp_html = _page_html(
        f"<main><p>Verify your email. Enter the code sent to your inbox.</p>{CANDIDATE_FIELDS_HTML}</main>"
    )
    candidate_html = _page_html(
        """
        <header><button type="button" data-automation-id="utilityButtonSignIn">Sign In</button></header>
        <main>
          <h1>Software Engineer</h1>
          <p>Already have an account? Sign in to continue.</p>
          """ + CANDIDATE_FIELDS_HTML + """
        </main>
        """
    )
    ctx, page = _open_fixture(
        browser,
        WORKDAY_METHODS_URL,
        methods_html,
        extra_routes={WORKDAY_APPLY_URL: candidate_html},
    )
    captured = {}

    fake_attention = types.SimpleNamespace(
        available=lambda profile: True,
        ask_and_wait=lambda kind, site, url, reason, cleared, **kwargs: (
            captured.setdefault("cleared", cleared),
            True,
        )[1],
    )
    fake_remote_view = types.SimpleNamespace(session=lambda *a, **k: contextlib.nullcontext())
    fake_selected_apply = types.SimpleNamespace(owner_wait=lambda: contextlib.nullcontext())

    try:
        with patch.dict(
            sys.modules,
            {
                "attention": fake_attention,
                "remote_view": fake_remote_view,
                "selected_apply": fake_selected_apply,
            },
        ):
            human = cab.make_human({}, {"title": "Software Engineer", "company": "Acme"})
            assert human is not None
            assert human(page, "login", "needs an account / login") is True
            cleared = captured["cleared"]

            # Still on /applicationMethods -> must NOT clear
            assert cleared() is False

            # Real password login wall -> must NOT clear
            ctx.unroute("**/*")
            ctx.route(
                "**/*",
                lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=password_html)
                if r.request.url == WORKDAY_APPLY_URL
                else r.abort(),
            )
            page.goto(WORKDAY_APPLY_URL, wait_until="domcontentloaded")
            assert cleared() is False

            # Workday keeps the posting URL when the owner chooses Forgot Password.
            page.set_content("""<main><h2>Forgot Password</h2>
                <form><label>Email Address<input type=email required></label>
                <button type=submit>Reset Password</button></form>
                <a href="/login">Sign In</a></main>""")
            assert not cleared()
            result = {}
            assert cab._blocked(page, result) and result["status"] == "login"
            for waiting in ("Check your email for a password reset link", "Your password has been reset",
                            "Please wait", "Create Account/Sign In", ""):
                page.set_content("<main>" + waiting + "</main>")
                assert not cleared(), waiting
            page.set_content("""<main><h2>My Information</h2><form>
                <label>First name<input required></label><label>Email<input type=email required></label>
                <label>Phone<input type=tel required></label>
                <button>Save and Continue</button></form></main>""")
            assert cleared()

            # OTP / verification wall -> must NOT clear
            ctx.unroute("**/*")
            ctx.route(
                "**/*",
                lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=otp_html)
                if r.request.url == WORKDAY_APPLY_URL
                else r.abort(),
            )
            page.goto(WORKDAY_APPLY_URL, wait_until="domcontentloaded")
            assert cleared() is False

            # Genuine candidate form with header Sign In + soft login copy -> MUST clear and return to fill
            ctx.unroute("**/*")
            ctx.route(
                "**/*",
                lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=candidate_html)
                if r.request.url == WORKDAY_APPLY_URL
                else r.abort(),
            )
            page.goto(WORKDAY_APPLY_URL, wait_until="domcontentloaded")
            assert cleared() is True
            captured.clear()
            assert human(page, "login", "stale login status") is True
            assert not captured, "a visible application should not trigger another login notification"

            res = {"application_method": "career", "ats": "workday", "submission_attempted": False}
            job = {"title": "Software Engineer", "company": "Acme", "url": WORKDAY_APPLY_URL}
            _, scope, descs = cab._reach_form(ctx, page, job, res, check_title=False)
            assert scope is not None
            assert descs
            assert res.get("status") != "login"
    finally:
        ctx.close()
