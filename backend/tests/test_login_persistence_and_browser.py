"""Tests for Xvfb/noVNC reliability flags, cross-lane career cookie persistence, and account-creation fields."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import account_step
import browser_runtime
import career_sessions
import core


def test_entrypoint_disables_xdamage_and_xrecord_for_x11vnc():
    script = (Path(__file__).resolve().parent.parent / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "-noxdamage" in script
    assert "-noxrecord" in script
    assert "-wait 20" in script


def test_visible_launch_args_fit_xvfb_screen():
    args = browser_runtime.launch_args(visible=True)
    assert "--window-position=0,0" in args
    assert "--window-size=1280,870" in args
    if os.name != "nt":
        assert "--disable-dev-shm-usage" in args
    # Naukri still keeps --disable-http2.
    assert "--disable-http2" in browser_runtime.launch_args("naukri", visible=True)
    # Headless does not force window-size/position flags.
    assert "--window-size=1280,870" not in browser_runtime.launch_args()


def test_career_sessions_shares_only_non_board_persistent_cookies(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SECRETS", tmp_path)
    future = time.time() + 3600
    past = time.time() - 10

    class _FakeCtx:
        def __init__(self, initial=None):
            self.saved = list(initial or [])
            self.added = []

        def cookies(self):
            return list(self.saved)

        def add_cookies(self, items):
            self.added.extend(items)

    ctx1 = _FakeCtx([
        {"name": "session", "value": "ok", "domain": ".acme.myworkdayjobs.com", "path": "/", "expires": future},
        {"name": "old", "value": "x", "domain": ".acme.myworkdayjobs.com", "path": "/", "expires": past},
        {"name": "temp", "value": "x", "domain": ".acme.myworkdayjobs.com", "path": "/", "expires": -1},
        {"name": "li_at", "value": "nope", "domain": ".linkedin.com", "path": "/", "expires": future},
        {"name": "SID", "value": "nope", "domain": ".google.com", "path": "/", "expires": future},
        {"name": "other", "value": "nope", "domain": ".unrelated.example", "path": "/", "expires": future},
    ])
    assert career_sessions.save_from(ctx1, "https://acme.myworkdayjobs.com/en-US/jobs/123") == 1

    # Merging a second company must keep the first company's cookie intact.
    ctx2 = _FakeCtx([
        {"name": "sid", "value": "q1", "domain": "quadrasystems.net", "path": "/", "expires": future},
    ])
    assert career_sessions.save_from(ctx2, "https://www.quadrasystems.net/careers") == 1

    ctx3 = _FakeCtx()
    assert career_sessions.load_into(ctx3) == 2
    domains = {c["domain"] for c in ctx3.added}
    assert domains == {".acme.myworkdayjobs.com", "quadrasystems.net"}

    # Fail closed on empty target_url and reject multi-tenant parent/sibling leaks and regional boards.
    assert career_sessions.save_from(ctx1, "") == 0
    bad_ctx = _FakeCtx([
        {"name": "p", "value": "x", "domain": ".myworkdayjobs.com", "path": "/", "expires": future},
        {"name": "s", "value": "x", "domain": "other.myworkdayjobs.com", "path": "/", "expires": future},
        {"name": "r1", "value": "x", "domain": ".indeed.co.in", "path": "/", "expires": future},
        {"name": "r2", "value": "x", "domain": ".google.co.in", "path": "/", "expires": future},
        {"name": "r3", "value": "x", "domain": ".lnkd.in", "path": "/", "expires": future},
    ])
    assert career_sessions.save_from(bad_ctx, "https://acme.myworkdayjobs.com/en-US/jobs/1") == 0
    assert career_sessions.save_from(bad_ctx, "https://www.myworkdayjobs.com/") == 0


def test_account_step_roles_and_select_fill():
    assert account_step._role({"name": "country", "id": "", "ac": "", "label": "Country", "type": "select-one", "tag": "select"}) == "country"
    assert account_step._role({"name": "city", "id": "", "ac": "", "label": "City", "type": "text", "tag": "input"}) == "city"
    assert account_step._role({"name": "state", "id": "", "ac": "", "label": "State / Province", "type": "text", "tag": "input"}) == "state"
    assert account_step._role({"name": "zip", "id": "", "ac": "", "label": "Postal Code", "type": "text", "tag": "input"}) == "postal_code"
    assert account_step._role({"name": "pin", "id": "", "ac": "", "label": "PIN Code", "type": "text", "tag": "input"}) == "postal_code"
    assert account_step._role({"name": "linkedin_url", "id": "", "ac": "", "label": "LinkedIn", "type": "text", "tag": "input"}) == "linkedin"
    # Security code must still map to code, not postal_code.
    assert account_step._role({"name": "otp", "id": "", "ac": "", "label": "Verification code", "type": "text", "tag": "input"}) == "code"
    # Radio buttons, textareas, country phone code, and preferred/company city must not misclassify.
    assert account_step._role({"name": "source", "id": "", "ac": "", "label": "LinkedIn", "type": "radio", "tag": "input"}) == "other"
    assert account_step._role({"name": "reason", "id": "", "ac": "", "label": "Please state your reason", "type": "textarea", "tag": "textarea"}) == "other"
    assert account_step._role({"name": "cc", "id": "", "ac": "", "label": "Country code", "type": "text", "tag": "input"}) == "other"
    assert account_step._role({"name": "pref", "id": "", "ac": "", "label": "Preferred city", "type": "text", "tag": "input"}) == "other"

    selected = []

    class _FakeLoc:
        def evaluate(self, _js):
            return [{"v": "DE", "l": "Germany"}, {"v": "IN", "l": "India"}]

        def select_option(self, val, timeout=0):
            selected.append((val, timeout))

        def fill(self, *_a, **_kw):
            pytest.fail("select element must use select_option, not fill")

    class _FakeScope:
        def locator(self, _sel):
            return type("_L", (), {"first": _FakeLoc()})()

    account_step._fill(_FakeScope(), {"i": "a1", "tag": "select"}, "india")
    assert selected == [("IN", 6000)]
