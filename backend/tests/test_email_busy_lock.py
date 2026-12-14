"""A busy email lock means "nothing was sent, try later", not a failed send (OpenQodex finding, core.py:873).

Before: the 90 s lock timeout raised a bare TimeoutError, so callers marked the job/contact `error` or a reply
`send_uncertain`. Now it raises EmailBusy (an EmailRejected), which every caller already treats as a deferral.
"""
from contextlib import contextmanager

import pytest

import core
import email_scanner
from test_reviewed_actions import pending_reply, reply_state, reviewed_profile  # noqa: F401 (fixture)


@pytest.fixture
def busy(monkeypatch):
    @contextmanager
    def guard(timeout=None, email=False):
        raise TimeoutError("Email dispatch is busy; retry shortly.")
        yield  # pragma: no cover

    monkeypatch.setattr(core, "_dispatcher_guard", guard)


def test_busy_lock_raises_email_busy_a_rejection(busy):
    with pytest.raises(core.EmailBusy) as info:
        with core.email_dispatch_guard():
            pytest.fail("body must not run while the lock is busy")
    assert isinstance(info.value, core.EmailRejected)


def test_timeout_inside_the_send_is_not_reported_as_busy():
    with pytest.raises(TimeoutError) as info:
        with core.email_dispatch_guard():
            raise TimeoutError("smtp timed out")
    assert not isinstance(info.value, core.EmailRejected)


def test_busy_lock_returns_reply_to_review_not_uncertain(busy, reviewed_profile):  # noqa: F811
    profile, calls = reviewed_profile
    rid = pending_reply()
    result = email_scanner.send_approved_reply(rid, profile)
    assert not result["ok"] and calls == []
    assert reply_state(rid) == "pending_review"
