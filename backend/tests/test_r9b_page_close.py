"""Closing a tab must never wait forever, and normally the tab is gone when apply_one returns.

Chromium can lose a close that arrives while the tab is switching documents (a redirect, or its own error page after a
network error); Playwright's plain page.close() then waits forever (microsoft/playwright#42366). CI hung on
test_navigation_failure_retry_is_bounded on 16 and 17 Dec 2026. Tabs are closed with run_before_unload=True (no endless
wait inside Playwright), the close event is awaited for at most CLOSE_WAIT_MS, and a "leave this page?" prompt is accepted.
"""
import contextlib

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
    def __init__(self, fail=False, lost=False, closed=False):
        self.closes = []
        self.waits = []
        self.handlers = {}
        self.fail, self.lost, self.closed = fail, lost, closed

    def on(self, event, handler):
        self.handlers[event] = handler

    def is_closed(self):
        return self.closed

    @contextlib.contextmanager
    def expect_event(self, event, timeout=None):
        self.waits.append((event, timeout))
        yield
        if self.lost:  # Chromium acknowledged the close but never closed the tab
            raise TimeoutError(f"Timeout {timeout}ms exceeded while waiting for event \"{event}\"")

    def close(self, **kw):
        self.closes.append(kw)
        if self.fail:
            raise RuntimeError("Target page, context or browser has been closed")


def test_close_page_waits_for_the_close_with_a_bound_and_leaves_on_a_prompt():
    page = _FakePage()
    cb._close_page(page)
    assert page.closes == [{"run_before_unload": True}]
    assert page.waits == [("close", cb.CLOSE_WAIT_MS)] and 0 < cb.CLOSE_WAIT_MS <= 10000
    leave, other = _Dialog("beforeunload"), _Dialog("confirm")
    page.handlers["dialog"](leave)
    page.handlers["dialog"](other)
    assert leave.done == "accept" and other.done == "dismiss"


def test_a_lost_close_only_waits_for_the_bound():
    page = _FakePage(lost=True)
    cb._close_page(page)  # returns after the bounded wait instead of hanging
    assert page.closes == [{"run_before_unload": True}]


def test_close_page_never_raises_and_skips_a_closed_tab():
    cb._close_page(_FakePage(fail=True))  # a tab closed meanwhile is fine
    done = _FakePage(closed=True)
    cb._close_page(done)
    assert done.closes == []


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


def test_apply_one_closes_its_tab_before_it_returns(browser, F, tmp_path, monkeypatch):
    # A normal page (no document switch at close time): the tab must be gone when apply_one returns, as callers and
    # tests count ctx.pages right after it.
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    ctx = browser.new_context()
    url = "http://127.0.0.1:9/job.html"
    ctx.route(url, lambda r: r.fulfill(status=200, content_type="text/html", body="<h1>DevOps Engineer</h1><p>Closed.</p>"))
    try:
        cb.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                     shot_dir=tmp_path / "shots", step_pause_ms=20)
        left = len(ctx.pages)
    finally:
        ctx.close()
    assert left == 0
