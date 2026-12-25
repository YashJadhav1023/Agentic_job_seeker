"""Tests for b46-captcha:
A. Text-box captcha: picture-only crop, bearer-token image endpoint, deleted on close,
   never read/computed/solved/LLM/saved/reused, reload/timeout -> needs review "Captcha not answered in time".
B. Interactive checks (reCAPTCHA, hCaptcha, Turnstile, drag puzzle): no text question,
   hand-over to live screen else needs review "Human check: apply by hand" with link.
C. Checkbox/radio groups: one question with group title and all options (multi for checkboxes,
   single for radio), tick exact chosen ones; single consent stays Yes/No; never auto-pick salary range.
"""
from __future__ import annotations

import json
import os
import struct
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs

import pytest

import account_step
import attention
import career_apply as ca
import form_qa
import notify
import review_inbox
from conftest import launch_chromium


def _tiny_png(rgb=(10, 120, 220), w=40, h=16) -> bytes:
    """Create a valid minimal PNG without external dependencies."""
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _parse_png_rgb_samples(data: bytes):
    """Minimal PNG header + pure-Python pixel decode (non-interlaced 8-bit RGB/RGBA)."""
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    idat = b""
    w = h = color_type = 0
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, bit_depth, color_type = struct.unpack(">IIBB", body[:10])
            assert bit_depth == 8
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(idat)
    bpp = 4 if color_type == 6 else 3
    stride = w * bpp
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(h):
        flt = raw[i]
        i += 1
        cur = bytearray(raw[i:i + stride])
        i += stride
        if flt == 1:
            for x in range(bpp, stride):
                cur[x] = (cur[x] + cur[x - bpp]) & 0xFF
        elif flt == 2:
            for x in range(stride):
                cur[x] = (cur[x] + prev[x]) & 0xFF
        elif flt == 3:
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                cur[x] = (cur[x] + ((a + prev[x]) // 2)) & 0xFF
        elif flt == 4:
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[x] = (cur[x] + pr) & 0xFF
        rows.append(cur)
        prev = cur
    return w, h, bpp, rows


def _has_rgb_near(png_bytes: bytes, target: tuple[int, int, int], tol: int = 25) -> bool:
    w, h, bpp, rows = _parse_png_rgb_samples(png_bytes)
    tr, tg, tb = target
    for row in rows:
        for x in range(0, w * bpp, bpp):
            if abs(row[x] - tr) <= tol and abs(row[x + 1] - tg) <= tol and abs(row[x + 2] - tb) <= tol:
                return True
    return False


@pytest.fixture
def F(tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    return {
        "name": "Asha Test",
        "first": "Asha",
        "last": "Test",
        "email": "asha@example.invalid",
        "phone": "+919999988888",
        "city": "Pune",
        "country": "India",
        "years": 3,
        "notice_days": 30,
        "expected_ctc": 1800000,
        "resume_path": str(resume),
        "cover_note": "Hello.",
        "skills": "Azure, Terraform",
        "qa": {},
    }


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def local_site(monkeypatch):
    import career_apply_browser as _cab
    _orig_refusal = _cab._navigation_url_refusal
    monkeypatch.setattr(_cab, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else _orig_refusal(u))
    pages: dict[str, str] = {}
    received: list[dict] = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in pages:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(pages[path].encode("utf-8"))
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(ln).decode("utf-8", "replace")
            received.append(parse_qs(body, keep_blank_values=True))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<h1>Thank you for applying</h1><p>Your application has been received.</p>")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    t = Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}", pages, received
    srv.shutdown()


@pytest.fixture
def no_notify(monkeypatch):
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)


@pytest.fixture
def api_token(monkeypatch):
    tok = "a" * 40
    monkeypatch.setenv("JOBHUB_API_TOKEN", tok)
    return tok


# ------------------------------------------------------------------ A. Text-box captcha
def test_captcha_intent_and_never_auto_answered(F):
    assert "captcha" in ca.NO_LLM
    for label in (
        "Captcha",
        "Captcha *",
        "Enter the captcha",
        "Security check",
        "Anti-bot verification",
        "What is 4 + 3?",
        "7 + 5 = ?",
    ):
        d = {"kind": "text", "label": label, "required": True, "name": "q"}
        assert ca.intent(d) == "captcha", f"expected captcha for {label!r}, got {ca.intent(d)!r}"

    # Named input with plain label must also classify as captcha.
    assert ca.intent({"kind": "text", "label": "Code", "name": "captcha_code", "required": True}) == "captcha"

    llm_calls = []

    def fake_llm(q, opts, kind):
        llm_calls.append((q, opts, kind))
        return "SOLVED"

    Fx = dict(F, qa={form_qa.answer_key("Captcha"): "SAVED123"})
    d = {"kind": "text", "label": "Captcha *", "required": True, "name": "captcha", "value": ""}
    act, val, _ = ca.decide(d, Fx, {"company": "Coditude"}, ask=fake_llm)
    assert act == "unresolved" and val is None
    assert llm_calls == [], "LLM must never be called for captcha"

    # Even optional captcha must not be skipped silently.
    d_opt = {"kind": "text", "label": "Captcha", "required": False, "name": "captcha", "value": ""}
    assert ca.decide(d_opt, Fx, {"company": "Coditude"}, ask=fake_llm)[0] == "unresolved"
    assert llm_calls == []

    # form_qa must never store captcha questions or answers.
    form_qa.record_unanswered("Captcha", [], "Coditude")
    form_qa.remember("Captcha", "SAVED123", "Coditude")
    assert form_qa.all_questions() == []


def test_captcha_image_api_requires_token_and_deletes_on_close(api_token, no_notify, monkeypatch):
    from fastapi.testclient import TestClient
    import api as hub_api

    monkeypatch.setattr(hub_api.core, "load_profile", lambda: {"human_help": {"enabled": True, "wait_minutes": 15}})
    png = _tiny_png((20, 180, 90))
    with attention.question_meta(key="", qtype="captcha"):
        rid = attention.request(
            "question",
            "Coditude",
            "https://example.invalid/job",
            "Type the characters shown in the captcha image",
            job="Azure Cloud Engineer @ Coditude",
            profile={"human_help": {"enabled": True, "wait_minutes": 15}},
            image=png,
        )

    assert attention.image_path(rid).exists()

    import server_alarms
    listed = server_alarms.attention_list({})["requests"]
    row = next(r for r in listed if r["id"] == rid)
    assert row["has_image"] is True
    assert row["image_url"] == f"/api/v1/attention/{rid}/image"
    assert row["qtype"] == "captcha"

    client = TestClient(hub_api.create_app())
    # No token -> rejected
    assert client.get(f"/api/v1/attention/{rid}/image").status_code in (401, 403)
    # Wrong token -> rejected
    assert client.get(f"/api/v1/attention/{rid}/image", headers={"Authorization": "Bearer wrong"}).status_code == 401
    # Valid token -> returns PNG with no-store
    ok = client.get(f"/api/v1/attention/{rid}/image", headers={"Authorization": f"Bearer {api_token}"})
    assert ok.status_code == 200
    assert ok.headers["content-type"].startswith("image/png")
    assert "no-store" in ok.headers.get("cache-control", "")
    assert ok.content == png

    # Unauthenticated signed answer page must NOT expose the captcha image.
    k = attention.sign(rid, attention.get(rid)["expires"], "answer")
    page_resp = client.get(f"/api/v1/attention/answer?id={rid}&k={k}")
    assert page_resp.status_code == 200
    assert f"/attention/{rid}/image" not in page_resp.text
    assert "data:image/" not in page_resp.text

    # Answering closes the question and DELETES the image file immediately.
    assert attention.answer(rid, "K7M2P") is True
    assert not attention.image_path(rid).exists()
    after = client.get(f"/api/v1/attention/{rid}/image", headers={"Authorization": f"Bearer {api_token}"})
    assert after.status_code == 404


def test_captcha_image_deleted_on_skip_and_expire(api_token, no_notify):
    png = _tiny_png()
    with attention.question_meta(key="", qtype="captcha"):
        rid1 = attention.request("question", "Co", "https://example.invalid", "Captcha", image=png)
    assert attention.image_path(rid1).exists()
    assert attention.resolve(rid1, "skipped") is True
    assert not attention.image_path(rid1).exists()

    with attention.question_meta(key="", qtype="captcha"):
        rid2 = attention.request(
            "question", "Co", "https://example.invalid", "Captcha",
            profile={"human_help": {"enabled": True, "wait_minutes": 0}}, image=png,
        )
    assert attention.image_path(rid2).exists()
    assert attention.pending() == []
    assert not attention.image_path(rid2).exists()


def test_captcha_late_answer_never_saved_to_form_qa(api_token, no_notify):
    png = _tiny_png()
    with attention.question_meta(key="", qtype="captcha"):
        rid = attention.request(
            "question", "Coditude", "https://example.invalid/j", "Captcha",
            job="Azure Cloud Engineer @ Coditude",
            profile={"human_help": {"enabled": True, "wait_minutes": 0}},
            image=png,
        )
    res = attention.answer_or_remember(rid, "XYZ99")
    assert res["closed"] is False
    assert res["saved_for_next_time"] is False
    assert form_qa.all_questions() == []
    assert not attention.image_path(rid).exists()


def test_captcha_text_box_crops_only_captcha_block_and_types_owner_answer(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    # Bright red swatch sits right beside Name/Email/Phone; bright green SVG sits inside the captcha block.
    svg = (
        "data:image/svg+xml;utf8,"
        "<svg xmlns='http://www.w3.org/2000/svg' width='180' height='60'>"
        "<rect width='180' height='60' fill='%2300c832'/>"
        "<text x='20' y='40' font-size='28' fill='%23000000'>K7M2P</text></svg>"
    )
    pages["/captcha_text.html"] = f"""<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <div style="background:#dc0000;padding:24px;margin-bottom:40px">
          <label>Full name * <input name=name required></label><br>
          <label>Email * <input type=email name=email required></label><br>
          <label>Phone * <input type=tel name=phone required></label>
        </div>
        <div class="captcha-block" style="padding:12px;margin-top:40px;display:inline-block">
          <img src="{svg}" alt="captcha" width="180" height="60"><br>
          <label for=cap>Captcha *</label>
          <input id=cap name=captcha type=text required>
        </div>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    captured = []

    def ask_user(question, options, **kwargs):
        meta = attention._QUESTION_META.get() or {}
        captured.append({"question": question, "options": options, "meta": dict(meta), "kwargs": dict(kwargs)})
        return "K7M2P"

    ask_user.accepts_image = True

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 1, "url": base + "/captcha_text.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert len(captured) == 1, captured
    img = captured[0]["kwargs"].get("image") or captured[0]["meta"].get("image")
    assert isinstance(img, (bytes, bytearray)) and img.startswith(b"\x89PNG"), "captcha question must carry a PNG image"
    assert _has_rgb_near(img, (0, 200, 50)), "crop must include the captcha image"
    assert not _has_rgb_near(img, (220, 0, 0)), "crop must NOT include filled name/email/phone block"
    assert captured[0]["meta"].get("qtype") == "captcha"

    assert r["status"] == "applied", r
    assert received and received[0].get("captcha") == ["K7M2P"]
    assert form_qa.all_questions() == [], "captcha answer must never be saved"


def test_captcha_math_puzzle_captures_block_and_never_computes(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    pages["/math.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <div style="background:#dc0000;padding:24px;margin-bottom:40px">
          <label>Full name * <input name=name required></label><br>
          <label>Email * <input type=email name=email required></label><br>
          <label>Phone * <input type=tel name=phone required></label>
        </div>
        <div style="background:#0064dc;padding:16px;margin-top:40px;display:inline-block">
          <label for=mp>What is 4 + 3? *</label>
          <input id=mp name=math_captcha type=text required>
        </div>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    captured = []

    def ask_user(question, options, **kwargs):
        meta = attention._QUESTION_META.get() or {}
        captured.append({"question": question, "img": kwargs.get("image") or meta.get("image")})
        return "7"

    ask_user.accepts_image = True

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 2, "url": base + "/math.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert len(captured) == 1
    assert captured[0]["img"] and captured[0]["img"].startswith(b"\x89PNG")
    assert _has_rgb_near(captured[0]["img"], (0, 100, 220))
    assert not _has_rgb_near(captured[0]["img"], (220, 0, 0))
    assert r["status"] == "applied", r
    assert received and received[0].get("math_captcha") == ["7"]
    assert form_qa.all_questions() == []


def test_captcha_reload_during_wait_does_not_type_stale_answer(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    pages["/reload_cap.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        <div class="cap"><label for=c>Captcha *</label><input id=c name=captcha required></div>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    page_ref = []

    def ask_user(question, options, **kwargs):
        page_ref[0].reload(wait_until="domcontentloaded")
        return "STALE1"

    ask_user.accepts_image = True

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    orig_new_page = ctx.new_page

    def track_page(*a, **k):
        p = orig_new_page(*a, **k)
        page_ref.append(p)
        return p

    ctx.new_page = track_page
    try:
        r = ca.apply_one(
            ctx,
            {"id": 3, "url": base + "/reload_cap.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert r["status"] == "captcha", r
    assert r["reason_code"] == "captcha_timeout"
    assert "Captcha not answered in time" in r["reason"]
    assert received == [], "must not submit after reload with stale captcha answer"


def test_captcha_skip_moves_to_needs_review(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    pages["/skip_cap.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        <div class="cap"><label for=c>Captcha *</label><input id=c name=captcha required></div>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    def ask_user(question, options, **kwargs):
        return None

    ask_user.accepts_image = True

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 4, "url": base + "/skip_cap.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert r["status"] == "captcha"
    assert r["reason_code"] == "captcha_timeout"
    assert "Captcha not answered in time" in r["reason"]
    assert review_inbox._plain_reason("requires_input", r, [], r["reason"]) == "Captcha not answered in time"
    assert form_qa.all_questions() == []
    assert received == []


def test_account_step_detects_text_captcha_and_never_treats_it_as_otp(browser, local_site, F):
    base, pages, _ = local_site
    pages["/acct_cap.html"] = """<!doctype html><html><body>
      <h1>Create account</h1>
      <form>
        <input type=email name=email placeholder=Email>
        <input type=password name=pw placeholder=Password>
        <input type=password name=pw2 placeholder="Confirm password">
        <label for=c>Captcha verification code</label>
        <input id=c type=text name=captcha>
        <button type=submit>Create account</button>
      </form>
    </body></html>"""
    assert account_step._role({"name": "captcha", "id": "c", "ac": "", "label": "Captcha verification code", "type": "text"}) == "captcha"
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(base + "/acct_cap.html", wait_until="domcontentloaded")
        asked = []
        st = account_step.run(page, F, "127.0.0.1", dry=False, ask_value=lambda *a: asked.append(a))
    finally:
        ctx.close()
    assert st == "captcha"
    assert asked == []


# ------------------------------------------------------------------ B. Interactive checks
@pytest.mark.parametrize("name,widget", [
    ("recaptcha", "<div class='g-recaptcha' style='width:300px;height:80px;border:1px solid #888'></div>"),
    ("hcaptcha", "<div class='h-captcha' style='width:300px;height:80px;border:1px solid #888'></div>"),
    ("turnstile", "<div class='cf-turnstile' style='width:300px;height:80px;border:1px solid #888'></div>"),
    ("drag_puzzle", "<div class='geetest_widget' style='width:300px;height:120px'>Slide to verify</div>"),
])
def test_interactive_checks_no_text_question_and_review_message(browser, local_site, F, tmp_path, name, widget):
    base, pages, received = local_site
    path = f"/inter_{name}.html"
    pages[path] = f"""<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        {widget}
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    asked = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 10, "url": base + path, "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30,
            human=None, ask_user=lambda *a, **k: asked.append(a),
        )
    finally:
        ctx.close()

    assert asked == [], f"{name} must never open a text question"
    assert r["status"] == "captcha"
    assert r["reason_code"] == "human_verification"
    assert "Human check: apply by hand" in r["reason"]
    assert base + path in r["reason"]
    assert review_inbox._plain_reason("requires_input", r, [], r["reason"]) == "Human check: apply by hand"
    assert received == []


# ------------------------------------------------------------------ C. Checkbox / radio groups
def test_checkbox_group_asks_one_question_and_ticks_exact_choices(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    pages["/comp_group.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        <fieldset>
          <legend>What is your desired annual compensation range? (US Dollars) *</legend>
          <label><input type=checkbox name=comp value="16k_25k" required> $16,000 to $25,000 per year</label><br>
          <label><input type=checkbox name=comp value="26k_35k"> $26,000 to $35,000 per year</label><br>
          <label><input type=checkbox name=comp value="36k_45k"> $36,000 to $45,000 per year</label>
        </fieldset>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    asked = []

    def ask_user(question, options):
        meta = attention._QUESTION_META.get() or {}
        asked.append((question, list(options), dict(meta)))
        return json.dumps(["$16,000 to $25,000 per year", "$36,000 to $45,000 per year"])

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 20, "url": base + "/comp_group.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert len(asked) == 1, f"expected 1 group question, got {asked}"
    q, opts, meta = asked[0]
    assert "desired annual compensation range" in q.lower()
    assert opts == [
        "$16,000 to $25,000 per year",
        "$26,000 to $35,000 per year",
        "$36,000 to $45,000 per year",
    ]
    assert meta.get("multi") is True
    assert r["status"] == "applied", r
    assert received and received[0].get("comp") == ["16k_25k", "36k_45k"]


def test_checkbox_group_without_fieldset_asks_one_question(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    pages["/div_group.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        <div class="qblock">
          <label>Which clouds have you used? *</label><br>
          <label><input type=checkbox name="clouds[]" value="azure" required> Azure</label>
          <label><input type=checkbox name="clouds[]" value="aws"> AWS</label>
          <label><input type=checkbox name="clouds[]" value="gcp"> GCP</label>
        </div>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""

    asked = []

    def ask_user(question, options):
        asked.append((question, list(options), dict(attention._QUESTION_META.get() or {})))
        return json.dumps(["Azure", "GCP"])

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 21, "url": base + "/div_group.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=ask_user,
        )
    finally:
        ctx.close()

    assert len(asked) == 1, asked
    assert "clouds" in asked[0][0].lower()
    assert asked[0][1] == ["Azure", "AWS", "GCP"]
    assert asked[0][2].get("multi") is True
    assert r["status"] == "applied", r
    assert received and received[0].get("clouds[]") == ["azure", "gcp"]


def test_radio_group_asks_one_question_and_single_consent_stays_yes_no(F):
    radio = {
        "kind": "radio",
        "label": "Preferred shift? *",
        "required": True,
        "options": [{"text": "Day"}, {"text": "Night"}, {"text": "Flexible"}],
    }
    single_consent = {
        "kind": "checkbox",
        "label": "I accept the custom background screening policy *",
        "required": True,
        "options": [],
    }
    asked = []

    def ask_user(q, opts):
        meta = dict(attention._QUESTION_META.get() or {})
        asked.append((q, list(opts), meta))
        return "Night" if "shift" in q.lower() else "Yes"

    Fx = dict(F, qa={})
    assert ca._ask_missing([radio, single_consent], Fx, {"company": "Coditude"}, ask_user, budget={"left": 3}) == 2
    assert asked[0][0] == "Preferred shift? *"
    assert asked[0][1] == ["Day", "Night", "Flexible"]
    assert not asked[0][2].get("multi")
    assert asked[1][0] == single_consent["label"]
    assert asked[1][1] == ["Yes", "No"]
    assert not asked[1][2].get("multi")


def test_salary_range_never_auto_picked(F):
    llm_calls = []

    def fake_llm(q, opts, kind):
        llm_calls.append((q, opts, kind))
        return "$16,000 to $25,000 per year"

    group_title = "What is your desired annual compensation range? (US Dollars) *"
    d_cb = {
        "kind": "checkbox",
        "label": "$16,000 to $25,000 per year",
        "group": group_title,
        "required": True,
        "options": [],
    }
    d_rad = {
        "kind": "radio",
        "label": group_title,
        "required": True,
        "options": [
            {"text": "$16,000 to $25,000 per year"},
            {"text": "$26,000 to $35,000 per year"},
        ],
    }
    assert ca.intent(d_rad) == "expected_ctc"
    assert ca.decide(d_cb, F, {"company": "Coditude", "location": "US"}, ask=fake_llm)[0] == "unresolved"
    assert ca.decide(d_rad, F, {"company": "Coditude", "location": "US"}, ask=fake_llm)[0] == "unresolved"
    assert llm_calls == [], "LLM must never pick a salary range"


def test_attention_multi_select_late_answer(api_token, no_notify):
    opts = ["$16,000 to $25,000 per year", "$26,000 to $35,000 per year", "$36,000 to $45,000 per year"]
    title = "What is your desired annual compensation range? (US Dollars) *"
    with attention.question_meta(key=title, choices=opts, multi=True):
        rid = attention.request(
            "question", "Coditude", "https://example.invalid/j", title,
            job="Azure Cloud Engineer @ Coditude",
            profile={"human_help": {"enabled": True, "wait_minutes": 0}},
        )
    # Invalid choice rejected
    bad = attention.answer_or_remember(rid, json.dumps(["$999,000"]))
    assert bad.get("invalid") is True
    # Two valid choices containing commas accepted
    chosen = ["$16,000 to $25,000 per year", "$36,000 to $45,000 per year"]
    ok = attention.answer_or_remember(rid, json.dumps(chosen))
    assert ok.get("saved_for_next_time") is True
    saved = form_qa.answers("Coditude")[form_qa.answer_key(title)]
    assert json.loads(saved) == chosen


def test_skipped_checkbox_group_recorded_once_as_multi_in_form_qa(browser, local_site, F, tmp_path):
    base, pages, _ = local_site
    pages["/skip_group.html"] = """<!doctype html><html><body>
      <h1>Azure Cloud Engineer</h1>
      <form method=post>
        <label>Full name * <input name=name required></label>
        <label>Email * <input type=email name=email required></label>
        <label>Phone * <input type=tel name=phone required></label>
        <fieldset>
          <legend>Which regions can you work in? *</legend>
          <label><input type=checkbox name=reg value=us required> United States</label>
          <label><input type=checkbox name=reg value=eu> Europe</label>
          <label><input type=checkbox name=reg value=in> India</label>
        </fieldset>
        <button type=submit>Submit application</button>
      </form>
    </body></html>"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 22, "url": base + "/skip_group.html", "title": "Azure Cloud Engineer", "company": "Coditude"},
            dict(F, qa={}), False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30, ask_user=None,
        )
    finally:
        ctx.close()
    assert r["status"] == "unresolved"
    qs = form_qa.pending()
    assert len(qs) == 1, qs
    assert "regions" in qs[0]["question"].lower()
    assert qs[0]["options"] == ["United States", "Europe", "India"]
    assert qs[0].get("multi") is True

