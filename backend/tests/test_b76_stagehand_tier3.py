"""Tests for Build 76: guarded self-hosted Stagehand v4 Tier 3 fallback."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import form_layouts
import layout_fallback
import stagehand_fallback


SAMPLE_TREE = """[1-1] RootWebArea
  [1-5] scrollable, html
    [1-7] body
      [1-8] heading: Cloud Engineer
      [1-9] link: Contact hr@example.com
      [1-12] button: Start Application
      [1-14] Iframe
        [0-3] RootWebArea
          [0-15] scrollable, html
            [0-18] button: Apply Now
      [1-20] Iframe
        [2-1] RootWebArea
          [2-5] button: Submit Application
"""


def test_stagehand_env_toggle_and_url_ssrf_guard(monkeypatch):
    monkeypatch.setenv("JOBHUB_STAGEHAND_ENABLED", "0")
    assert stagehand_fallback.enabled() is False
    monkeypatch.delenv("JOBHUB_STAGEHAND_ENABLED", raising=False)

    for bad_url in (
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://127.0.0.1:8000/health",
        "http://localhost/jobs",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/apply",
        "",
    ):
        assert stagehand_fallback._is_safe_http_url(bad_url) is False, bad_url


def test_stagehand_scrub_parse_and_filter_guardrails():
    raw = "Contact hr@example.com or 9876543210 at https://secret.example/apply?tok=abc123"
    scrubbed = stagehand_fallback.scrub_a11y_tree(raw)
    assert "hr@example.com" not in scrubbed and "<email>" in scrubbed
    assert "9876543210" not in scrubbed and "<num>" in scrubbed
    assert "tok=abc123" not in scrubbed and "<redacted>" in scrubbed

    nodes = stagehand_fallback.parse_tree_nodes(SAMPLE_TREE)
    assert nodes["1-12"]["role"] == "button"
    assert nodes["1-12"]["name"] == "Start Application"
    assert nodes["1-12"]["in_iframe"] is False
    assert nodes["0-18"]["in_iframe"] is True and nodes["0-18"]["iframe_ordinal"] == 0
    assert nodes["2-5"]["in_iframe"] is True and nodes["2-5"]["iframe_ordinal"] == 1

    # Rejects unknown id, non-click method, Submit/Login/Cookie, accepts only grounded Apply control.
    kept = stagehand_fallback._filter_elements(
        {
            "elements": [
                {"elementId": "9-99", "description": "Apply Now", "method": "click"},
                {"elementId": "1-12", "description": "Start Application", "method": "fill"},
                {"elementId": "2-5", "description": "Submit Application", "method": "click"},
                {"elementId": "1-9", "description": "Contact", "method": "click"},
                {"elementId": "0-18", "description": "Apply Now button", "method": "click"},
            ]
        },
        nodes,
    )
    assert [e["elementId"] for e in kept] == ["0-18"]

    # Ambiguous multi-result is refused.
    assert stagehand_fallback._pick_from_kept(
        [{"elementId": "1-12"}, {"elementId": "0-18"}],
        nodes,
        [SimpleNamespace(selector="xpath=/html/body/div/button")],
    ) is None

    # Shadow DOM detection from xpath '//'.
    picked = stagehand_fallback._pick_from_kept(
        [{"elementId": "1-12"}],
        nodes,
        [SimpleNamespace(selector="xpath=/html[1]/body[1]/div[1]//button[1]")],
    )
    assert picked is not None and picked["shadow"] is True and picked["in_iframe"] is False
    assert picked["stagehand"] is True and picked["name"] == "Start Application"

    # form_layouts allows stagehand flag while dropping unknown/PII keys.
    rec = form_layouts.build_entry_recipe(
        {"tag": "button", "role": "button", "shadow": True, "email": "x@y.com"},
        hops=1,
        aria_fallback=True,
        stagehand=True,
    )
    assert rec["stagehand"] is True and rec["aria_fallback"] is True and rec["shadow"] is True
    assert "email" not in rec


def test_layout_fallback_prefers_aria_then_stagehand_iframe():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        # When aria_snapshot() succeeds, Stagehand must NOT be called.
        called = []
        page.set_content('<html><body><div role="button">Start Application</div></body></html>')
        prop = layout_fallback.propose_apply_control(
            page,
            llm_fn=lambda p: {"action": "click_apply", "role": "button", "name": "Start Application"},
            stagehand_fn=lambda url: called.append(url) or None,
        )
        assert prop is not None and prop["name"] == "Start Application" and called == []

        # When aria_snapshot() misses an iframe Apply button, Stagehand fallback resolves content_frame locator.
        page.set_content(
            '<html><body><h1>Role</h1>'
            '<iframe srcdoc="<button id=\'b\'>Apply Now</button>"></iframe>'
            '</body></html>'
        )
        prop_iframe = layout_fallback.propose_apply_control(
            page,
            llm_fn=lambda p: {"action": "none"},
            stagehand_fn=lambda url: {
                "role": "button",
                "name": "Apply Now",
                "in_iframe": True,
                "iframe_ordinal": 0,
                "shadow": False,
            },
        )
        assert prop_iframe is not None
        assert prop_iframe["stagehand"] is True and prop_iframe["in_iframe"] is True
        assert prop_iframe["locator"].is_visible()
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass


def test_stagehand_live_local_observe_shadow_and_iframe(monkeypatch):
    if not stagehand_fallback.enabled():
        return
    html = (
        "<!doctype html><html><body><h1>Cloud Engineer</h1>"
        "<div id='host'></div>"
        "<iframe srcdoc=\"<button id='i'>Apply Now</button>\"></iframe>"
        "<script>"
        "const r = document.getElementById('host').attachShadow({mode:'open'});"
        "r.innerHTML = \"<button id='s'>Start Application</button>\";"
        "</script></body></html>"
    ).encode("utf-8")

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, format, *args):  # noqa: A002
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Allow localhost strictly inside this isolated unit test.
        monkeypatch.setattr(stagehand_fallback, "_is_safe_http_url", lambda u: u.startswith("http://127.0.0.1:"))

        def fake_llm(prompt: str) -> dict:
            assert "Start Application" in prompt and "Apply Now" in prompt
            return {
                "elements": [
                    {
                        "elementId": next(
                            line.strip().split("]")[0].lstrip("[")
                            for line in prompt.splitlines()
                            if "button: Start Application" in line
                        ),
                        "description": "Start Application",
                        "method": "click",
                        "arguments": [],
                    }
                ]
            }

        res = stagehand_fallback.observe_apply_control(
            f"http://127.0.0.1:{port}/job",
            llm_fn=fake_llm,
            timeout_s=20.0,
        )
        assert res is not None
        assert res["role"] == "button"
        assert res["name"] == "Start Application"
        assert res["shadow"] is True
        assert res["in_iframe"] is False
        assert res["stagehand"] is True
    finally:
        srv.shutdown()
        srv.server_close()
