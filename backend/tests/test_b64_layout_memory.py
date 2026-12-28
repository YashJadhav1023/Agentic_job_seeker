"""Tests for Build 64: form_layouts memory, Workday %2C manual link, UKG Shadow DOM button,
Phenom ?jobSeqNo= collapsing, and aria_snapshot() fallback hints."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import core
import form_layouts
import career_apply_browser as cab
from ats import portals


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "hub.db"
    monkeypatch.setattr(core, "DB_PATH", db_file)
    core._INITIALIZED_DBS.discard(str(db_file))
    yield db_file
    core._INITIALIZED_DBS.discard(str(db_file))


def test_form_layouts_sanitizes_pii_and_unknown_keys():
    dirty_entry = {
        "hops": 2,
        "tag": "ukg-button",
        "selector_hint": "data-automation=apply-now-button",
        "shadow": True,
        "manual_link": True,
        "seq_param": "jobSeqNo",
        "password": "secret-password",
        "email": "user@example.com",
        "value": "sensitive",
    }
    clean = form_layouts.sanitize_entry_recipe(dirty_entry)
    assert clean == {
        "hops": 2,
        "tag": "ukg-button",
        "selector_hint": "data-automation=apply-now-button",
        "shadow": True,
        "manual_link": True,
        "seq_param": "jobseqno",
    }
    assert "password" not in clean and "email" not in clean and "value" not in clean

    dirty_form = {
        "field_count": 3,
        "widgets": [
            {
                "key": "skills",
                "kind": "text",
                "widget": "chip_list",
                "act": "fill",
                "verified": True,
                "verify_mode": "sibling_count",
                "answer": "AWS, Docker",
            }
        ],
        "nav": {"tag": "button", "kind": "submit", "label": "submit", "text": "raw"},
    }
    clean_f = form_layouts.sanitize_form_recipe(dirty_form)
    assert "answer" not in json.dumps(clean_f)
    assert "AWS" not in json.dumps(clean_f)
    assert clean_f["widgets"][0]["verify_mode"] == "sibling_count"
    assert "text" not in clean_f["nav"]


def test_form_layouts_cross_company_reuse_and_auto_demote(tmp_db):
    descs = [
        {"kind": "text", "label": "First Name *", "required": True},
        {"kind": "text", "label": "Skills", "widget": "chip_list", "required": False},
        {"kind": "file", "label": "Resume *", "required": True},
    ]
    h_keka = form_layouts.form_fingerprint("keka", "company-a.keka.com", descs)
    h_keka_b = form_layouts.form_fingerprint("keka", "company-b.keka.com", descs)
    assert h_keka == h_keka_b  # ATS-scoped structural hash ignores company subdomain

    recipe = form_layouts.build_form_recipe(
        descs,
        [{"desc": descs[1], "act": "fill", "verified": True, "verify_mode": "sibling_count"}],
        nav_button={"tag": "button"},
        nav_kind="submit",
    )
    form_layouts.record_step("keka", "company-a.keka.com", h_keka, recipe, status="applied")

    # Different employer on same ATS reuses proven recipe immediately.
    hit = form_layouts.lookup("keka", "company-b.keka.com", h_keka_b, step_kind="form")
    assert hit is not None
    assert hit["success_count"] == 1
    assert hit["recipe"]["widgets"][0]["verify_mode"] == "sibling_count"

    # Two failures auto-demote the stale recipe on company-a.
    form_layouts.record_failure("keka", "company-a.keka.com", h_keka, "form")
    form_layouts.record_failure("keka", "company-a.keka.com", h_keka, "form")
    assert form_layouts.lookup("keka", "company-a.keka.com", h_keka, step_kind="form") is None

    rows = form_layouts.list_layouts(ats="keka")
    assert len(rows) == 1 and rows[0]["fail_count"] == 2


def test_prefer_by_recipe_reorders_without_dropping():
    cands = [
        {"i": "b1", "tag": "a", "selector_hint": "", "shadow": False},
        {"i": "b2", "tag": "ukg-button", "selector_hint": "data-automation=apply-now-button", "shadow": True},
    ]
    ordered = form_layouts.prefer_by_recipe(
        cands, {"recipe": {"tag": "ukg-button", "selector_hint": "data-automation=apply-now-button", "shadow": True}}
    )
    assert [c["i"] for c in ordered] == ["b2", "b1"]


def test_workday_manual_link_allows_encoded_comma_in_location_only():
    assert cab._workday_manual_link(
        "https://nextracker.wd5.myworkdayjobs.com/nextpower_careers/job/Hyderabad-Telangana---IND/Cloud-Engineer_NX-2922",
        "https://nextracker.wd5.myworkdayjobs.com/en-US/nextpower_careers/job/Hyderabad%2C-Telangana---IND/Cloud-Engineer_NX-2922/apply/applyManually",
    )
    assert cab._workday_manual_link(
        "https://atsg.wd108.myworkdayjobs.com/XTIUMCareers/job/Islamabad-Pakistan---Office/Cloud-Engineer_JR100316",
        "https://atsg.wd108.myworkdayjobs.com/en-US/XTIUMCareers/job/Islamabad%2C-Pakistan---Office/Cloud-Engineer_JR100316/apply/applyManually",
    )
    # Reject mismatched requisition ID, mismatched site, query string, encoded slash, or traversal.
    base = "https://nextracker.wd5.myworkdayjobs.com/nextpower_careers/job/Hyderabad-Telangana---IND/Cloud-Engineer_NX-2922"
    assert not cab._workday_manual_link(
        base, "https://nextracker.wd5.myworkdayjobs.com/en-US/nextpower_careers/job/Hyderabad%2C-Telangana---IND/Cloud-Engineer_NX-9999/apply/applyManually"
    )
    assert not cab._workday_manual_link(
        base, "https://nextracker.wd5.myworkdayjobs.com/en-US/other_site/job/Hyderabad%2C-Telangana---IND/Cloud-Engineer_NX-2922/apply/applyManually"
    )
    assert not cab._workday_manual_link(
        base, "https://nextracker.wd5.myworkdayjobs.com/en-US/nextpower_careers/job/Hyderabad%2C-Telangana---IND/Cloud-Engineer_NX-2922/apply/applyManually?source=bad"
    )
    assert not cab._workday_manual_link(
        base, "https://nextracker.wd5.myworkdayjobs.com/en-US/nextpower_careers/job/Hyderabad%2F..%2Fevil/Cloud-Engineer_NX-2922/apply/applyManually"
    )


def test_phenom_job_seq_no_collapses_similar_jobs():
    url = "https://careers.cisco.com/global/en/job/CISCISGLOBAL2032930EXTERNALENGLOBAL/Cloud-Engineer"
    cands = [
        {"i": "b1", "tag": "a", "text": "Apply Now", "href": "https://careers.cisco.com/global/en/hvhapply?jobSeqNo=CISCISGLOBAL2032930EXTERNALENGLOBAL"},
        {"i": "b2", "tag": "a", "text": "Apply now", "href": "https://careers.cisco.com/global/en/hvhapply?jobSeqNo=CISCISGLOBAL2032930EXTERNALENGLOBAL"},
        {"i": "b3", "tag": "a", "text": "Apply Now", "href": "https://careers.cisco.com/global/en/hvhapply?jobSeqNo=CISCISGLOBAL2034686EXTERNALENGLOBAL"},
        {"i": "b4", "tag": "a", "text": "Apply Now", "href": "https://careers.cisco.com/global/en/hvhapply?jobSeqNo=CISCISGLOBAL2029845EXTERNALENGLOBAL"},
    ]
    filtered = cab._match_posting_seq_links(url, cands)
    assert [c["i"] for c in filtered] == ["b1", "b2"]
    assert cab._unique_apply(filtered) is not None


def test_ukg_portal_detection_and_identity():
    u1 = "https://xactus.rec.pro.ukg.net/xac1500xacs/JobBoard/c34514f0-649f-4130-97f6-c62b5b03a088/OpportunityDetail?opportunityId=4706f920-4cf9-44b3-8b6f-7f80a44e08a2"
    u2 = "https://xactus.rec.pro.ukg.net/xac1500xacs/JobBoard/c34514f0-649f-4130-97f6-c62b5b03a088/OpportunityDetail?opportunityId=99999999-4cf9-44b3-8b6f-7f80a44e08a2"
    u3 = "https://xactus.rec.pro.ukg.net/xac1500xacs/JobBoard/aaaaaaaa-649f-4130-97f6-c62b5b03a088/OpportunityDetail?opportunityId=4706f920-4cf9-44b3-8b6f-7f80a44e08a2"
    assert portals.detect(urlsplit(u1)) == "ukg"
    assert portals.identity("ukg", u1) == (
        "xactus.rec.pro.ukg.net:c34514f0-649f-4130-97f6-c62b5b03a088",
        "4706f920-4cf9-44b3-8b6f-7f80a44e08a2",
    )
    assert portals.consistent(u1, u1)
    assert not portals.consistent(u1, u2)
    assert not portals.consistent(u1, u3)


def test_ukg_shadow_dom_button_and_aria_fallback_chromium():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        page.set_content("""
        <html><body>
          <h1>Cloud Engineer</h1>
          <react-ko-es6-bridge>
            <ukg-button class="apply-now-button" data-automation="apply-now-button">Apply now</ukg-button>
          </react-ko-es6-bridge>
          <div id="out"></div>
          <script>
            const host = document.querySelector('ukg-button');
            const shadow = host.attachShadow({mode: 'open'});
            shadow.innerHTML = '<button role="button" type="button" style="width:140px;height:44px;display:block"><slot></slot></button>';
            host.style.display = 'inline-block';
            host.style.width = '140px';
            host.style.height = '44px';
            shadow.querySelector('button').addEventListener('click', () => {
              document.getElementById('out').textContent = 'CLICKED_SHADOW';
            });
          </script>
        </body></html>
        """)
        cands = cab._apply_candidates(page, "career")
        assert len(cands) == 1
        assert cands[0]["tag"] == "ukg-button"
        assert cands[0]["shadow"] is True
        assert cands[0]["selector_hint"] == "data-automation=apply-now-button"
        assert cands[0]["text"] == "Apply now"
        cab._open_apply(ctx, page, cands)
        assert page.locator("#out").inner_text() == "CLICKED_SHADOW"

        # aria_snapshot fallback scrubs emails & long numbers.
        page.set_content("""
        <html><body>
          <div role="button">Apply via test.user@example.com 9876543210</div>
        </body></html>
        """)
        hints = cab._aria_fallback_hints(page)
        assert hints
        joined = " ".join(hints)
        assert "test.user@example.com" not in joined
        assert "9876543210" not in joined
        assert "<email>" in joined and "<num>" in joined
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass
