"""Offline end-to-end Chromium regression tests for the Build 69 Phenom apply journey.

All traffic is intercepted via context.route("**/*", handler) against a fake
https://careers.example.com origin with synthetic applicant data and an isolated tmp ROOT.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import career_apply as ca
import career_apply_browser as cb

ORIGIN = "https://careers.example.com"
REQ_ID = "DEMO1GLOBALR234567EXTERNALENGLOBAL"
WRONG_REQ_ID = "DEMO1GLOBALR234568EXTERNALENGLOBAL"
DETAIL_PATH = f"/global/en/job/{REQ_ID}/Site-Reliability-Engineer"
APPLY_PATH = f"/global/en/hvhapply?jobSeqNo={REQ_ID}"
WRONG_APPLY_PATH = f"/global/en/hvhapply?jobSeqNo={WRONG_REQ_ID}"
SUBMIT_PATH = "/api/phenom/submit"

DETAIL_URL = ORIGIN + DETAIL_PATH
APPLY_URL = ORIGIN + APPLY_PATH
SUBMIT_URL = ORIGIN + SUBMIT_PATH

PROFILE = {
    "applicant": {
        "name": "Asha Rao",
        "email": "asha@example.com",
        "phone": "+919876543210",
    },
}

DETAIL_HTML = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Site Reliability Engineer - Example Corp</title></head>
<body>
  <div class="sticky-apply">
    <a id="apply-top" href="{APPLY_PATH}">Apply now</a>
  </div>
  <main style="padding:24px 24px 220px">
    <h1>Site Reliability Engineer</h1>
    <p>Join Example Corp's reliability engineering team.</p>
    <a id="apply-bottom" href="{APPLY_PATH}">Apply now</a>
    <section aria-label="Similar jobs">
      <h2>Other role</h2>
      <a id="apply-wrong" href="{WRONG_APPLY_PATH}">Apply now</a>
    </section>
  </main>
  <div id="PhenomChatbotWidgetWindow" role="dialog"
       style="position:fixed;bottom:16px;right:16px;width:300px;height:180px;display:block">
    <p>Career assistant</p>
    <input type="text" placeholder="Type your first name" required>
    <button id="chat-apply" type="button">Apply now</button>
    <button id="chat-submit" type="button">Submit</button>
  </div>
</body>
</html>"""

FORM_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Apply - Site Reliability Engineer</title></head>
<body>
  <div id="privacy-toast" role="dialog"
       style="position:fixed;bottom:0;left:0;width:588px;height:120px;display:block">
    <p>We use browser storage for site features.</p>
    <input type="hidden" name="toast_state" value="1">
    <a id="privacy-link" href="#privacy" style="display:inline-block">Privacy Statement</a>
    <button id="privacy-close" type="button" style="display:inline-block">Close</button>
  </div>
  <main style="padding:24px 24px 180px">
    <h1>Site Reliability Engineer</h1>
    <div class="slick-slider" aria-label="Application progress">
      <div class="slick-list">
        <div class="slick-track">
          <div class="slick-slide slick-active slick-current" data-index="0">Personal Information</div>
          <div class="slick-slide" data-index="1">Review</div>
        </div>
      </div>
    </div>
    <form id="phenom-form">
      <fieldset id="step-1">
        <label for="first-name">First name *</label>
        <input id="first-name" name="first_name" type="text" required>
        <label for="last-name">Last name *</label>
        <input id="last-name" name="last_name" type="text" required>
        <label for="email">Email *</label>
        <input id="email" name="email" type="email" required>
        <button id="next-btn" type="submit">Next</button>
      </fieldset>
      <fieldset id="step-2" hidden disabled>
        <label for="phone">Phone *</label>
        <input id="phone" name="phone" type="tel" required>
        <label for="device">Phone Device Type *</label>
        <select id="device" required>
          <option value="">Please Select</option>
          <option value="home">Home</option>
          <option value="personal">Personal Mobile</option>
        </select>
        <button id="submit-btn" type="submit">Submit Application</button>
      </fieldset>
    </form>
    <div id="receipt"></div>
  </main>
  <script>
    (() => {
      const form = document.getElementById("phenom-form");
      const step1 = document.getElementById("step-1");
      const step2 = document.getElementById("step-2");
      const slides = document.querySelectorAll(".slick-slide");
      const receipt = document.getElementById("receipt");
      let currentStep = 1;
      let draft = {};

      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (currentStep === 1) {
          draft = {
            jobSeqNo: new URLSearchParams(location.search).get("jobSeqNo") || "",
            first_name: document.getElementById("first-name").value,
            last_name: document.getElementById("last-name").value,
            email: document.getElementById("email").value,
          };
          currentStep = 2;
          step1.hidden = true;
          step1.disabled = true;
          step2.hidden = false;
          step2.disabled = false;
          slides[0].classList.remove("slick-active", "slick-current");
          slides[1].classList.add("slick-active", "slick-current");
          return;
        }
        const payload = Object.assign({}, draft, {
          phone: document.getElementById("phone").value,
          device: document.getElementById("device").value,
        });
        const resp = await fetch("/api/phenom/submit", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        form.hidden = true;
        receipt.innerHTML = data.receipt
          ? "<h2>Your application has been submitted.</h2><p>Reference: " + data.receipt + "</p>"
          : "<p>Thank you for your interest.</p>";
      });
    })();
  </script>
</body>
</html>"""


@pytest.fixture(autouse=True)
def isolated_form_environment(monkeypatch, tmp_path):
    import core
    import notify

    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 700)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    orig_refusal = cb._navigation_url_refusal
    monkeypatch.setattr(
        cb,
        "_navigation_url_refusal",
        lambda u: "" if str(u).startswith(ORIGIN + "/") else orig_refusal(u),
    )


@pytest.fixture
def facts(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    profile = dict(PROFILE)
    profile["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(profile, "Site Reliability Engineer at Beta Corp")


@pytest.fixture
def browser():
    from conftest import launch_chromium

    yield from launch_chromium()


def _run_phenom_journey(browser, facts, tmp_path, *, receipt_id: str | None, reply="Personal Mobile"):
    seen = {"apply_routes": [], "submissions": [], "blocked": [], "questions": []}

    def ask_user(label, options):
        seen["questions"].append((label, options))
        return reply

    def handler(route):
        req = route.request
        url = req.url
        parsed = urlparse(url)
        if not url.startswith(ORIGIN + "/"):
            seen["blocked"].append(url)
            route.abort()
            return
        if parsed.path == "/favicon.ico":
            route.fulfill(status=204, body="")
            return
        if req.method == "GET" and parsed.path == DETAIL_PATH:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=DETAIL_HTML)
            return
        if req.method == "GET" and parsed.path == "/global/en/hvhapply":
            seen["apply_routes"].append(url)
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=FORM_HTML)
            return
        if req.method == "POST" and url == SUBMIT_URL:
            seen["submissions"].append(json.loads(req.post_data or "{}"))
            body = {"ok": True, "receipt": receipt_id} if receipt_id else {"ok": True}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            return
        seen["blocked"].append(f"{req.method} {url}")
        route.abort()

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)
    try:
        ctx.route("**/*", handler)
        result = ca.apply_one(
            ctx,
            {
                "id": 69,
                "url": DETAIL_URL,
                "title": "Site Reliability Engineer",
                "company": "Example Corp",
            },
            facts,
            dry=False,
            ask=None,
            ask_user=ask_user,
            shot_dir=tmp_path / "shots",
            step_pause_ms=50,
        )
    finally:
        ctx.close()
    return result, seen


EXPECTED_PAYLOAD = {
    "device": "personal",
    "jobSeqNo": REQ_ID,
    "first_name": "Asha",
    "last_name": "Rao",
    "email": "asha@example.com",
    "phone": "+919876543210",
}


def test_phenom_journey_applies_once_with_receipt(browser, facts, tmp_path):
    result, seen = _run_phenom_journey(browser, facts, tmp_path, receipt_id="APP-DEMO-0001")

    assert [options for _, options in seen["questions"]] == [["Home", "Personal Mobile"]]
    assert seen["blocked"] == []
    assert seen["apply_routes"] == [APPLY_URL]
    assert seen["submissions"] == [EXPECTED_PAYLOAD]
    assert result["status"] == "applied", result
    assert result["steps"] == 2
    assert result["submission_attempted"] is True
    assert result["submission_confirmed"] is True


def test_verified_phenom_link_skips_intercepting_widget(browser, facts, tmp_path, monkeypatch):
    # A live Phenom header and sticky Apply both link to hvhapply. Their JS
    # can intercept clicks and present an email lead form on the detail page.
    detail = DETAIL_HTML.replace(
        '<a id="apply-', """<a data-ph-at-id="apply-link" role="button"
        onclick="event.preventDefault();document.body.innerHTML=document.getElementById('lead').innerHTML"
        id="apply-""") + """
        <template id="lead"><div class="application-modal" role="dialog" aria-modal="true">
        <h2>Apply now</h2><form><input type=email><button>I'm interested</button></form>
        </div></template>"""
    monkeypatch.setattr(sys.modules[__name__], "DETAIL_HTML", detail)
    result, seen = _run_phenom_journey(browser, facts, tmp_path, receipt_id="APP-DEMO-0002")
    assert seen["apply_routes"] == [APPLY_URL], result
    assert not seen["blocked"]
    assert seen["submissions"] == [EXPECTED_PAYLOAD]
    assert result["status"] == "applied" and result["submission_confirmed"]


def test_missing_device_choice_stops_before_submit(browser, facts, tmp_path):
    result, seen = _run_phenom_journey(browser, facts, tmp_path, receipt_id=None, reply=None)
    assert seen["blocked"] == []
    assert [options for _, options in seen["questions"]] == [["Home", "Personal Mobile"]]
    assert seen["submissions"] == []
    assert result["status"] == "unresolved"
    assert result["submission_attempted"] is False


def test_phenom_journey_missing_confirmation_is_unconfirmed_without_resubmit(browser, facts, tmp_path):
    result, seen = _run_phenom_journey(browser, facts, tmp_path, receipt_id=None)

    assert seen["blocked"] == []
    assert seen["apply_routes"] == [APPLY_URL]
    assert seen["submissions"] == [EXPECTED_PAYLOAD]
    assert result["status"] == "unconfirmed", result
    assert result["submission_attempted"] is True
    assert result["submission_confirmed"] is False
