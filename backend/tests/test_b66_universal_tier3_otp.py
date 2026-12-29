"""Tests for Build 66:
- Tier 2: recursive open Shadow DOM input discovery + fill, contenteditable/role=textbox, generic Yes/No button pairs
- Tier 3: layout_fallback PII scrubbing, strict action guardrails, single-match Chromium lookup
- Auto-account: SMS/phone OTP fast-path skipping Gmail IMAP wait, site_accounts.status_list() redaction
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import account_step
import career_apply_browser as cab
import layout_fallback
import site_accounts


def test_layout_fallback_scrubs_and_blocks_unsafe_actions():
    raw = """
- heading "Cloud Engineer" [level=1]
- link "Contact hr@example.com" /url: https://evil.example/apply?tok=123456
- button "Call 9876543210 to Apply"
- button "Submit Application"
- button "Apply Now"
"""
    scrubbed = layout_fallback.scrub_aria(raw)
    assert "hr@example.com" not in scrubbed and "<email>" in scrubbed
    assert "9876543210" not in scrubbed and "<num>" in scrubbed
    assert "tok=123456" not in scrubbed and "<redacted>" in scrubbed

    for bad in [
        {"action": "click_apply", "role": "button", "name": "Submit Application"},
        {"action": "click_apply", "role": "button", "name": "Sign in"},
        {"action": "click_apply", "role": "button", "name": "Create Account"},
        {"action": "click_apply", "role": "button", "name": "Accept Cookies"},
        {"action": "click_apply", "role": "button", "name": "Share Job"},
        {"action": "click_apply", "role": "textbox", "name": "Apply Now"},
        {"action": "submit", "role": "button", "name": "Apply Now"},
        {"action": "none"},
    ]:
        assert layout_fallback._validate_proposal(bad) is None

    assert layout_fallback._validate_proposal({"action": "click_apply", "role": "button", "name": "Apply Now"}) == (
        "button",
        "Apply Now",
    )


def test_tier2_shadow_input_contenteditable_yesno_and_tier3_chromium():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        page.set_content("""
        <html><body>
          <form>
            <x-field id="xf"></x-field>
            <div>
              <label for="bio">Short summary *</label>
              <div id="bio" contenteditable="true" role="textbox" style="width:240px;height:40px;border:1px solid #ccc"></div>
            </div>
            <div class="q-block" role="group" aria-label="Willing to relocate? *">
              <button type="button" id="yn-yes" aria-pressed="false" style="width:60px;height:30px">Yes</button>
              <button type="button" id="yn-no" aria-pressed="false" style="width:60px;height:30px">No</button>
            </div>
          </form>
          <script>
            const host = document.getElementById('xf');
            const sh = host.attachShadow({mode: 'open'});
            sh.innerHTML = '<label for="s-first">First Name *</label><input id="s-first" type="text" required style="width:180px;height:28px;display:block">';
            const y = document.getElementById('yn-yes');
            const n = document.getElementById('yn-no');
            y.addEventListener('click', () => { y.setAttribute('aria-pressed', 'true'); n.setAttribute('aria-pressed', 'false'); });
            n.addEventListener('click', () => { n.setAttribute('aria-pressed', 'true'); y.setAttribute('aria-pressed', 'false'); });
          </script>
        </body></html>
        """)
        descs = cab._collect(page)
        by_label = {d["label"]: d for d in descs}
        shadow_d = next(d for d in descs if "First Name" in d["label"])
        bio_d = next(d for d in descs if d.get("widget") == "contenteditable")
        yn_d = next(d for d in descs if d.get("widget") == "yesno_buttons")

        assert cab._apply_action(page, shadow_d, "fill", "Alex")
        assert page.locator("#s-first").input_value() == "Alex"

        assert cab._apply_action(page, bio_d, "fill", "Cloud Engineer")
        assert "Cloud Engineer" in page.locator("#bio").inner_text()

        assert cab._apply_action(page, yn_d, "choose", 0)
        assert page.locator("#yn-yes").get_attribute("aria-pressed") == "true"

        # Tier 3: unambiguous custom Apply button resolves cleanly, duplicate is refused.
        page.set_content('<html><body><div role="button" style="width:120px;height:40px">Start Application</div></body></html>')
        prop = layout_fallback.propose_apply_control(
            page, llm_fn=lambda p: {"action": "click_apply", "role": "button", "name": "Start Application"}
        )
        assert prop is not None and prop["name"] == "Start Application" and prop["aria_fallback"] is True

        page.set_content(
            '<html><body><div role="button">Start Application</div><div role="button">Start Application</div></body></html>'
        )
        assert layout_fallback.propose_apply_control(
            page, llm_fn=lambda p: {"action": "click_apply", "role": "button", "name": "Start Application"}
        ) is None
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_sms_otp_skips_gmail_wait_and_asks_app_immediately(monkeypatch):
    mail_called = []
    asked = []
    filled = []
    submitted = []

    fake_scope = SimpleNamespace(url="https://example.com/verify")
    fake_fields = [{"i": "a1", "type": "text", "name": "otp", "id": "otp", "ac": "one-time-code", "label": "SMS Code"}]
    monkeypatch.setattr(account_step, "_scope", lambda page, want="password": (fake_scope, fake_fields))
    monkeypatch.setattr(account_step, "_blockers", lambda page: {"body": "Enter the 6-digit code sent via SMS to your mobile number"})
    monkeypatch.setattr(account_step, "_stopped", lambda: False)
    monkeypatch.setattr(account_step, "_fill", lambda sc, f, v: filled.append(v))
    monkeypatch.setattr(account_step, "_submit", lambda sc, rx, field_id: submitted.append((sc, field_id)) or True)
    monkeypatch.setattr(account_step, "_settle", lambda page: None)

    page = SimpleNamespace(url="https://example.com/verify")
    res = account_step._verify(
        page,
        "example.com",
        0.0,
        ask_value=lambda kind, host, url, reason: asked.append((kind, host, reason)) or "482910",
        wait_mail=lambda host, since: mail_called.append(host) or {},
    )
    assert res == "ok"
    assert mail_called == []
    assert asked and asked[0][0] == "otp" and "SMS" in asked[0][2]
    assert filled == ["482910"] and submitted == [(fake_scope, "a1")]


def test_site_accounts_status_list_redacts_secrets(monkeypatch):
    monkeypatch.setattr(
        site_accounts,
        "_load",
        lambda: {
            "a.myworkdayjobs.com": {"email": "secret@example.com", "password": "pw1", "created": "2026-12-28T10:00:00Z", "pending": True, "owner": "lane1"},
            "b.example.com": {"email": "secret2@example.com", "password": "pw2", "created": "2026-12-27T10:00:00Z"},
        },
    )
    out = site_accounts.status_list()
    blob = json.dumps(out)
    assert "secret@example.com" not in blob and "pw1" not in blob and "pw2" not in blob and "lane1" not in blob
    assert out == [
        {"host": "a.myworkdayjobs.com", "status": "pending", "created": "2026-12-28T10:00:00Z"},
        {"host": "b.example.com", "status": "confirmed", "created": "2026-12-27T10:00:00Z"},
    ]
