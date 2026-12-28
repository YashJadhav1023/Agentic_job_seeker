"""Regression test for Build 67: visible empty [role=dialog] toast must not hide a full-page form
(live Cisco Phenom Step 1 had 52 visible inputs including 'Legal Given Name(s)' and 'Legal Family Name')."""
from __future__ import annotations

import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab


def test_empty_visible_dialog_does_not_hide_full_page_application():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    try:
        page.set_content("""
        <html><body>
          <div role="dialog" style="position:fixed;bottom:0;left:0;width:588px;height:120px;display:block">
            <p>Cookie preferences notice</p>
          </div>
          <ul><li class="slide slick-slide slick-active" role="button">Review</li></ul>
          <form>
            <input id="cntryFields.firstName" type="text" aria-label="Legal Given Name(s)" style="width:200px;height:32px;display:block">
            <input id="cntryFields.lastName" type="text" aria-label="Legal Family Name" style="width:200px;height:32px;display:block">
            <input id="email" type="text" aria-label="Email Address" style="width:200px;height:32px;display:block">
            <button type="submit">Next</button>
          </form>
        </body></html>
        """)
        descs = cab._collect(page)
        assert len(descs) == 3
        assert cab._looks_like_application(descs) is True
        labels = [d["label"] for d in descs]
        assert "Legal Given Name(s)" in labels
        assert "Legal Family Name" in labels
        assert "Email Address" in labels
        for popup in ("", "<a href='/privacy'>Privacy Statement</a><button>Close</button>"):
            page.locator('[role=dialog]').evaluate("(e, html) => e.innerHTML = html", popup)
            nav = [b for b in cab._buttons(page) if cab._nav_kind(b)]
            assert [(b["text"], b["form"], b["disabled"]) for b in nav] == [("Next", True, False)]
            assert len(cab._collect(page)) == 3
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass
