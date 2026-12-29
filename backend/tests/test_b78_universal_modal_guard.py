"""Tests for Build 78: universal post-upload / mid-form blocking-modal guard across all ATS portals."""
from __future__ import annotations

import sys
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply_browser as cab


def test_pure_privacy_modal_auto_confirmed_leaving_marketing_unchecked():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        page.set_content("""
        <!doctype html><html><body>
          <form id="app">
            <label for="title">Title *</label>
            <input id="title" type="text" role="combobox" aria-expanded="false" aria-controls="opts" style="width:200px;height:32px">
          </form>
          <ul id="opts" role="listbox" style="display:none;list-style:none">
            <li role="option">Mr.</li>
            <li role="option">Ms.</li>
          </ul>
          <div id="priv-modal" role="dialog" aria-modal="true"
               style="position:fixed;inset:0;z-index:2000;background:rgba(0,0,0,0.4);display:none;align-items:center;justify-content:center">
            <div style="background:#fff;padding:24px;width:420px">
              <h2>Data Privacy Agreement</h2>
              <p>Please confirm you agree to the Data Privacy Policy</p>
              <label for="mkt"><input id="mkt" type="checkbox">Opt-In to receive AI recommended job alerts</label>
              <div>
                <button type="button" id="cancel-btn">Cancel</button>
                <button type="button" id="agree-btn">I Agree</button>
              </div>
            </div>
          </div>
          <script>
            document.getElementById('agree-btn').addEventListener('click', () => {
              window.__agreed = true;
              window.__mkt = document.getElementById('mkt').checked;
              document.getElementById('priv-modal').style.display = 'none';
            });
            document.getElementById('cancel-btn').addEventListener('click', () => {
              window.__cancelled = true;
            });
            const cb = document.getElementById('title');
            const ul = document.getElementById('opts');
            cb.addEventListener('click', () => { cb.setAttribute('aria-expanded', 'true'); ul.style.display = 'block'; });
            ul.querySelectorAll('[role=option]').forEach(li => li.addEventListener('click', () => {
              cb.value = li.textContent.trim(); cb.setAttribute('aria-expanded', 'false'); ul.style.display = 'none';
            }));
          </script>
        </body></html>
        """)
        scope = page.locator("#app")
        descs = cab._collect(scope)
        t_d = next(d for d in descs if "Title" in (d.get("label") or ""))
        # Modal pops up AFTER the form was collected (just like post-upload Eightfold AI).
        page.evaluate("() => { document.getElementById('priv-modal').style.display = 'flex'; }")
        assert cab._apply_action(scope, t_d, "fill", "Mr.") is True
        assert page.locator("#title").input_value() == "Mr."
        assert page.evaluate("() => !!window.__agreed && !window.__cancelled && window.__mkt === false") is True
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_non_safe_modal_never_auto_confirmed_and_is_reported():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        for html in (
            # Broad Terms & Conditions modal
            """<div role="dialog" aria-modal="true" style="position:fixed;inset:0;width:400px;height:200px">
                 <h2>Terms and Conditions</h2>
                 <p>Please agree to the Data Privacy Policy and Terms and Conditions.</p>
                 <button type="button">I Agree</button>
               </div>""",
            # Background check modal
            """<div role="dialog" aria-modal="true" style="position:fixed;inset:0;width:400px;height:200px">
                 <h2>Data Privacy Agreement</h2>
                 <p>Please agree to a background check and Data Privacy Policy.</p>
                 <button type="button">I Agree</button>
               </div>""",
            # Required marketing opt-in
            """<div role="dialog" aria-modal="true" style="position:fixed;inset:0;width:400px;height:200px">
                 <h2>Data Privacy Agreement</h2>
                 <p>Please agree to the Data Privacy Policy.</p>
                 <label for="m"><input id="m" type="checkbox" required>Opt-In to job alerts</label>
                 <button type="button">I Agree</button>
               </div>""",
        ):
            page.set_content(f"<!doctype html><html><body>{html}</body></html>")
            assert cab._dismiss_blocking_modal(page) == ""
            assert cab._describe_blocking_modal(page) != ""
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass
