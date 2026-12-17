"""Closing a tab must never wait forever.

Chromium can lose a close that arrives while the tab is switching documents (a redirect, or its own error page after a
network error); Playwright's page.close() then waits for ever (microsoft/playwright#42366). CI hung on
test_navigation_failure_retry_is_bounded on 16 and 17 Dec 2026, and a live worker could hang the same way after a site
redirect. Tabs are closed with run_before_unload=True, which does not wait, and a "leave this page?" prompt is accepted.
"""
import pytest

import career_apply as ca
import career_apply_browser as cb


class _Dialog:
    def __init__(self, kind):
        self.type = kind
        self.done = ""

    def accept(self):
        self.done = "accept"

    def dismiss(self):
        self.done = "dismiss"


class _FakePage:
    def __init__(self, fail=False):
        self.closes = []
        self.handlers = {}
        self.fail = fail

    def on(self, event, handler):
        self.handlers[event] = handler

    def close(self, **kw):
        self.closes.append(kw)
        if self.fail:
            raise RuntimeError("Target page, context or browser has been closed")


def test_close_page_does_not_wait_and_leaves_on_a_prompt():
    page = _FakePage()
    cb._close_page(page)
    assert page.closes == [{"run_before_unload": True}]
    leave, other = _Dialog("beforeunload"), _Dialog("confirm")
    page.handlers["dialog"](leave)
    page.handlers["dialog"](other)
    assert leave.done == "accept" and other.done == "dismiss"


def test_close_page_never_raises():
    cb._close_page(_FakePage(fail=True))  # an already closed tab is fine


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    profile = {"applicant": {"name": "Test Candidate", "email": "candidate@example.invalid", "phone": "+919876543210",
                             "resume_path": str(pdf), "location": {"city": "Pune", "country": "India"}},
               "compensation": {"notice_period_days": 30}}
    return ca.facts(profile, "")


@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def test_apply_one_closes_its_tabs_without_waiting(browser, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    closed = []
    monkeypatch.setattr(cb, "_close_page", lambda p: closed.append(p))
    ctx = browser.new_context()
    url = "http://127.0.0.1:9/ok.html"
    ctx.route(url, lambda r: r.abort("connectionreset"))
    try:
        res = cb.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                           shot_dir=tmp_path / "shots", step_pause_ms=20)
    finally:
        ctx.close()
    assert res["status"] == "error" and res["network_error"] == "ERR_CONNECTION_RESET", res
    assert len(closed) == 1  # the one tab apply_one opened went through _close_page
