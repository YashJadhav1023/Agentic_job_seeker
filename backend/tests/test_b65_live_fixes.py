"""Regression tests for Build 65 live failures:
- Lyzr AI Ashby Yes/No question hidden by data-ajs-skip after unanswered pass
- Magna wd3.myworkdaysite.com /recruiting/<tenant>/<site>/job/... %2C manual link
- HPE Phenom numeric /job/1218688/ matching ?jobSeqNo=HPE1US1218688EXTERNALENUS
- Koch Avature /ApplicationMethods keeping login handoff open
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab
from ats import onepage


def test_myworkdaysite_manual_link_with_encoded_comma():
    src = "https://wd3.myworkdaysite.com/recruiting/magna/Magna/job/Bengaluru-IN/Cloud-Engineer_R00264286"
    dst = "https://wd3.myworkdaysite.com/en-US/recruiting/magna/Magna/job/Bengaluru%2C-IN/Cloud-Engineer_R00264286/apply/applyManually"
    bad_tenant = "https://wd3.myworkdaysite.com/en-US/recruiting/other/Magna/job/Bengaluru%2C-IN/Cloud-Engineer_R00264286/apply/applyManually"
    bad_req = "https://wd3.myworkdaysite.com/en-US/recruiting/magna/Magna/job/Bengaluru%2C-IN/Cloud-Engineer_R00999999/apply/applyManually"
    assert cab._workday_manual_link(src, dst)
    assert not cab._workday_manual_link(src, bad_tenant)
    assert not cab._workday_manual_link(src, bad_req)


def test_phenom_numeric_job_id_matches_embedded_job_seq_no():
    url = "https://careers.hpe.com/us/en/job/1218688/Cloud-Developer"
    cands = [
        {"i": "b1", "tag": "a", "text": "Apply Now", "href": "https://careers.hpe.com/us/en/apply?jobSeqNo=HPE1US1218688EXTERNALENUS"},
        {"i": "b2", "tag": "a", "text": "Apply now", "href": "https://careers.hpe.com/us/en/apply?jobSeqNo=HPE1US1218688EXTERNALENUS"},
        {"i": "b3", "tag": "a", "text": "Apply Now", "href": "https://careers.hpe.com/us/en/apply?jobSeqNo=HPE1US1219161EXTERNALENUS"},
        {"i": "b4", "tag": "a", "text": "Apply Now", "href": "https://careers.hpe.com/us/en/apply?jobSeqNo=HPE1US12186880EXTERNALENUS"},
    ]
    filtered = cab._match_posting_seq_links(url, cands)
    assert [c["i"] for c in filtered] == ["b1", "b2"]
    assert cab._unique_apply(filtered) is not None


def test_ashby_yesno_not_skipped_before_answered_and_verifies_on_retry():
    from conftest import launch_chromium
    import form_qa

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        page.set_content("""
        <html><body>
          <div class="ashby-application-form-field-entry">
            <label for="q1">Based&nbsp; out of Bangalore&nbsp;*</label>
            <div role="group" class="ashby-application-form-input-yesno">
              <button type="button" aria-pressed="false" id="yes-btn">Yes</button>
              <button type="button" aria-pressed="false" id="no-btn">No</button>
            </div>
          </div>
          <script>
            const y = document.getElementById('yes-btn');
            const n = document.getElementById('no-btn');
            y.addEventListener('click', () => { y.setAttribute('aria-pressed', 'true'); y.classList.add('active'); n.setAttribute('aria-pressed', 'false'); });
            n.addEventListener('click', () => { n.setAttribute('aria-pressed', 'true'); n.classList.add('active'); y.setAttribute('aria-pressed', 'false'); });
          </script>
        </body></html>
        """)
        job = {"title": "DevOps Engineer", "company": "Lyzr AI"}
        # Pass 1: unanswered -> must report missing AND NOT tag data-ajs-skip.
        missing1 = onepage._ashby_yes_no(page, {}, job, ask=lambda *a, **kw: None)
        assert missing1 == ["Based out of Bangalore *"]
        assert page.locator('[data-ajs-skip]').count() == 0

        # Pass 2: owner answered "Yes" -> must find it again, click, verify, AND mark data-ajs-skip.
        missing2 = onepage._ashby_yes_no(
            page,
            {"qa": {form_qa.answer_key("Based out of Bangalore *"): "Yes"}},  # the owner's saved answer, never the model's
            job,
            ask=lambda *a, **kw: "No",
        )
        assert missing2 == []
        assert page.locator("#yes-btn").get_attribute("aria-pressed") == "true"
        assert page.locator("[data-ajs-skip]").count() == 1
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_make_human_login_stays_open_on_avature_application_methods(monkeypatch):
    import attention
    import remote_view
    import selected_apply

    monkeypatch.setattr(attention, "available", lambda profile: True)
    monkeypatch.setattr(remote_view, "session", lambda rid, page: None)
    from contextlib import nullcontext
    monkeypatch.setattr(selected_apply, "owner_wait", nullcontext)
    monkeypatch.setattr(cab, "_blockers", lambda page: {"challenge": False, "denied": False, "password": False, "body": "Choose how to apply"})
    monkeypatch.setattr(cab, "_login_required", lambda page, b: False)
    import account_step
    monkeypatch.setattr(account_step, "_email_only_scope", lambda page: (None, None))

    captured = {}

    def fake_ask(kind, site, url, reason, cleared, **kw):
        captured["cleared"] = cleared()
        return False

    monkeypatch.setattr(attention, "ask_and_wait", fake_ask)

    fake_page = SimpleNamespace(
        url="https://koch.avature.net/en_US/careers/ApplicationMethods?jobId=195957",
        bring_to_front=lambda: None,
        wait_for_timeout=lambda ms: None,
    )
    human = cab.make_human({}, {"title": "Cloud Engineer", "company": "Koch"})
    human(fake_page, "login", "needs an account / login")
    assert captured["cleared"] is False
