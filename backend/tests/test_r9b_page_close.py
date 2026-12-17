"""Closing a tab must never wait forever, must really close it, and must not let the browser's error page reload itself.

Measured with Chromium 156 (17 Dec 2026, r9\\work\\navtrace\\close_probe*.py):
- A close that lands while the tab is still committing the browser's error page after a failed load is lost: a plain
  page.close() then waits forever (the CI hang in test_navigation_failure_retry_is_bounded; microsoft/playwright#42366
  shows the same for a redirect), and a close with run_before_unload=True does nothing.
- An error page left open reloads the posting by itself within about 6 s: an extra request to the site.
- Once the error page has loaded (about 0.1 s), a close with run_before_unload=True ends the tab in about 0.02 s.
So after a failed load the bot waits (bounded) for the error page to load, and tabs close with run_before_unload=True
plus a bounded wait for the close event: nothing can wait forever.
"""
from unittest.mock import Mock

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
        self.calls = []
        self.handlers = {}
        self.fail, self.lost, self.closed = fail, lost, closed

    def on(self, event, handler):
        self.handlers[event] = handler

    def is_closed(self):
        return self.closed

    def wait_for_event(self, event, timeout=None):
        self.calls.append(("wait", event, timeout))
        if self.lost:  # the close was acknowledged but the tab did not go
            raise TimeoutError(f"Timeout {timeout}ms exceeded while waiting for event \"{event}\"")
        self.closed = True

    def close(self, **kw):
        self.calls.append(("close", kw))
        if self.fail:
            raise RuntimeError("Target page, context or browser has been closed")


def test_close_page_uses_the_unload_close_and_a_bounded_wait():
    page = _FakePage()
    cb._close_page(page)
    assert page.calls == [("close", {"run_before_unload": True}), ("wait", "close", cb.CLOSE_WAIT_MS)]
    assert 0 < cb.CLOSE_WAIT_MS <= 10000
    leave, other = _Dialog("beforeunload"), _Dialog("confirm")
    page.handlers["dialog"](leave)
    page.handlers["dialog"](other)
    assert leave.done == "accept" and other.done == "dismiss"


def test_a_lost_close_only_waits_for_the_bound():
    page = _FakePage(lost=True)
    cb._close_page(page)  # returns after the bounded wait; no plain close, which could wait forever
    assert page.calls == [("close", {"run_before_unload": True}), ("wait", "close", cb.CLOSE_WAIT_MS)]


def test_close_page_closes_a_mock_page():
    page = Mock()  # some tests hand in a plain Mock page: is_closed() is truthy but not True
    cb._close_page(page)
    page.close.assert_called_once_with(run_before_unload=True)


def test_close_page_never_raises_and_skips_a_closed_tab():
    cb._close_page(_FakePage(fail=True))
    done = _FakePage(closed=True)
    cb._close_page(done)
    assert done.calls == []


class _FailingLoadPage:
    """Every load fails with a network error; records what the bot does after each failure."""

    def __init__(self, error):
        self.url = "about:blank"
        self.error = error
        self.calls = []
        self.main_frame = object()
        self.frames = [self.main_frame]

    def goto(self, url, wait_until=None, timeout=None):
        self.calls.append(("goto",))
        raise RuntimeError(f"Page.goto: net::{self.error} at {url}")

    def wait_for_url(self, url, wait_until=None, timeout=None):
        self.calls.append(("settle", getattr(url, "pattern", url), wait_until, timeout))
        self.url = "chrome-error://chromewebdata/"

    def wait_for_timeout(self, ms):
        self.calls.append(("pause", ms))

    def evaluate(self, *a):
        return {"challenge": False, "denied": False, "password": False, "body": ""}


@pytest.mark.parametrize("error,gotos", [("ERR_NAME_NOT_RESOLVED", 1), ("ERR_CONNECTION_RESET", 2)])
def test_a_failed_load_waits_for_the_error_page_after_each_attempt(monkeypatch, tmp_path, error, gotos):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    page = _FailingLoadPage(error)
    res = {}
    assert cb._navigate_initial(page, "https://jobs.example.test/apply/1", res) is False
    assert [c[0] for c in page.calls].count("goto") == gotos
    for i, c in enumerate(page.calls):
        if c[0] == "goto":
            settle = page.calls[i + 1]
            assert settle[0] == "settle" and "chrome-error" in settle[1] and settle[2] == "load" and 0 < settle[3] <= 5000
    assert res["network_error"] == error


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


@pytest.mark.parametrize("error,code", [("namenotresolved", "ERR_NAME_NOT_RESOLVED"), ("connectionreset", "ERR_CONNECTION_RESET")])
def test_a_failed_posting_is_not_requested_again_and_its_error_tab_closes(browser, F, tmp_path, monkeypatch, error, code):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    ctx = browser.new_context()
    url = "http://127.0.0.1:9/job.html"
    seen = []

    def route(r):
        seen.append(r.request.url)
        r.abort(error)

    ctx.route(url, route)
    try:
        res = cb.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                           shot_dir=tmp_path / "shots", step_pause_ms=20)
        left = len(ctx.pages)
        ctx.new_page().wait_for_timeout(7000)  # an error tab left open would reload the posting by itself in this time
    finally:
        ctx.close()
    assert res["network_error"] == code, res
    assert left == 0 and len(seen) == res["navigation_attempts"]
