"""Closing a tab must never wait forever, must really close it, and must not let the browser's error page reload itself.

Measured with Chromium 156 (17 Dec 2026, r9\\work\\navtrace\\close_probe*.py):
- A close that lands while the tab is still committing the browser's error page after a failed load is lost: a plain
  page.close() then waits forever (the CI hang in test_navigation_failure_retry_is_bounded; microsoft/playwright#42366
  shows the same for a redirect), and a close with run_before_unload=True does nothing.
- An error page left open reloads the posting by itself within about 6 s: an extra request to the site.
- Once the error page has loaded (about 0.1 s), a close with run_before_unload=True ends the tab in about 0.02 s.
So after a failed load the bot waits (bounded) for the error page to load, and tabs close with run_before_unload=True
plus a bounded wait for the close event: nothing can wait forever.

Measured again with Chromium 156 and Playwright 1.64.1 after CI failed on ERR_CONNECTION_RESET (17 Dec 2026):
- The error page reloads the posting 1 s after it commits and again 5 s later (Chromium's NetErrorAutoReloader);
  after a move to about:blank it does not.
- page.goto reports a failed load about 15 ms before its error page commits. On the retry the tab still showed the
  first error page, so the wait for a chrome-error URL returned at once and the close could reach Chromium before the
  retry's error page committed: Page.close then fails ("Not attached to an active page"), Playwright ignores that, and
  the tab stays open (5 of 30 runs with this PC's CPU fully busy; 18 of 18 when the retry's error page is made to
  commit late, as in the late_error_page test below).
So the bot moves a failed load's error page to about:blank before it pauses, retries or closes the tab.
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
        if url == "about:blank":
            self.calls.append(("blank", wait_until, timeout))
            self.url = url
            return None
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
    # after each failed load: wait for its error page, then leave it for about:blank before a pause, retry or return
    steps = ["goto", "settle", "blank", "pause"] * (gotos - 1) + ["goto", "settle", "blank"]
    assert [c[0] for c in page.calls] == steps
    for c in page.calls:
        if c[0] == "settle":
            assert "chrome-error" in c[1] and c[2] == "load" and 0 < c[3] <= 5000
        if c[0] == "blank":
            assert 0 < c[2] <= 5000
    assert res["network_error"] == error


class _LateErrorPage:
    """A tab whose loads fail the way Chromium 156 with Playwright 1.64 reports them (measured 17 Dec 2026): page.goto
    raises before the error page commits; until it commits, the tab keeps the previous URL, so a wait for an URL that
    already matches returns at once; and a close sent before that commit is dropped (Page.close answers "Not attached
    to an active page", which Playwright ignores)."""

    def __init__(self):
        self.url = "about:blank"
        self.committing = self.closed = False
        self.requests = 0
        self.main_frame = object()
        self.frames = [self.main_frame]

    def _commit(self):
        if self.committing:
            self.committing, self.url = False, "chrome-error://chromewebdata/"

    def goto(self, url, wait_until=None, timeout=None):
        self._commit()
        if url == "about:blank":
            self.url = url
            return None
        self.requests += 1
        self.committing = True
        raise RuntimeError(f"Page.goto: net::ERR_CONNECTION_RESET at {url}")

    def wait_for_url(self, url, wait_until=None, timeout=None):
        if not url.search(self.url):  # an URL that already matches: Playwright only waits for that page's load state
            self._commit()

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, *a):
        return {"challenge": False, "denied": False, "password": False, "body": ""}

    def on(self, event, handler):
        pass

    def is_closed(self):
        return self.closed

    def close(self, **kw):
        self.closed = not self.committing

    def wait_for_event(self, event, timeout=None):
        self._commit()  # the error page commits meanwhile; the dropped close is not redone
        raise TimeoutError(f'Timeout {timeout}ms exceeded while waiting for event "{event}"')


def test_a_retried_load_closes_its_tab_although_its_error_page_commits_after_the_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    page = _LateErrorPage()
    res = {}
    assert cb._navigate_initial(page, "https://jobs.example.test/apply/1", res) is False
    cb._close_page(page)
    assert res["navigation_attempts"] == page.requests == 2 and page.closed


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    profile = {"applicant": {"name": "Test Candidate", "email": "candidate@example.invalid", "phone": "+919876543210",
                             "resume_path": str(pdf), "location": {"city": "Pune", "country": "India"}},
               "compensation": {"notice_period_days": 30}}
    return ca.facts(profile, "")


@pytest.fixture
def browser(monkeypatch):
    _orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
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


BUSY_JS = "ms => { setTimeout(() => { const end = performance.now() + ms; while (performance.now() < end); }, 0) }"


@pytest.mark.parametrize("host", ["late_error_page", "slow_retry_pause"])
def test_a_retried_posting_is_requested_only_by_the_bot_and_its_tab_closes(browser, F, tmp_path, monkeypatch, host):
    """The CI failures of 17 Dec 2026, forced on a fast PC, with the network error that is retried once.
    late_error_page: the retry's error page commits late (the tab's renderer is busy for 0.6 s as the retry starts, as
      on a slow host) and the bot's check of the error page answers without a page round trip. Chromium answers
      page.goto's failed load when the error page starts to commit, so the next close lands inside that commit and is
      dropped (Page.close: "Not attached to an active page").
    slow_retry_pause: the retry comes more than 1 s after the first error page committed (a busy host); Chromium
      reloads an error page by itself 1 s after its commit."""
    from playwright.sync_api import Page
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    pause = Page.wait_for_timeout
    if host == "late_error_page":
        def pause_then_busy(self, ms):
            pause(self, ms)
            if ms == 500:  # the retry pause
                self.evaluate(BUSY_JS, 600)
        monkeypatch.setattr(Page, "wait_for_timeout", pause_then_busy)
        monkeypatch.setattr(cb, "_blocked", lambda page, res: False)  # a browser error page is never a block
    else:
        monkeypatch.setattr(Page, "wait_for_timeout", lambda self, ms: pause(self, 2500 if ms == 500 else ms))
    ctx = browser.new_context()
    url = "http://127.0.0.1:9/job.html"
    seen = []

    def route(r):
        seen.append(r.request.url)
        r.abort("connectionreset")

    ctx.route(url, route)
    try:
        res = cb.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer"}, F, True,
                           shot_dir=tmp_path / "shots", step_pause_ms=20)
        left = len(ctx.pages)
    finally:
        ctx.close()
    assert res["network_error"] == "ERR_CONNECTION_RESET" and res["navigation_attempts"] == 2, res
    assert (left, len(seen)) == (0, 2)
