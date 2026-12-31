"""Tests for b46-followup:
1. Reuse pre-Build-46 per-option saved answers for checkbox groups when one or more options say "Yes";
   ask the grouped question only when no option has a saved "Yes".
2. When every checkbox in a required group has `required` (fieldset or same-name non-fieldset),
   the rule is "at least one", not "each one" (no false "Please check this box if you want to proceed"
   or "select at least one option" once any box is checked).
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs

import pytest

import attention
import career_apply as ca
import career_apply_decide as cad
from career_apply_js import FIELD_ERRORS_JS
import form_qa
from conftest import launch_chromium


# Real Particle41 Greenhouse form shape (job 4499380008?questions=true)
PARTICLE41_USD_PROMPT = (
    "Our compensation is based on experience, expertise, and skills. "
    "To offer a competitive package, what is your desired annual compensation range? (US Dollars)"
)
PARTICLE41_USD_OPTIONS = [
    "$5,000 to $15,000 per year",
    "$16,000 to $25,000 per year",
    "$26,000 to $35,000 per year",
    "$36,000 to $45,000 per year",
    "$46,000 or more per year",
]

PARTICLE41_INR_PROMPT = (
    "Our compensation is based on experience, expertise, and skills. "
    "To offer a competitive package, what is your desired annual compensation range? (INR)"
)
PARTICLE41_INR_OPTIONS = [
    "INR 4,00,000 to 6,00,000 per year",
    "INR 6,00,000 to 10,00,000 per year",
    "INR 10,00,000 to 15,00,000 per year",
    "INR 15,00,000 to 20,00,000 per year",
    "INR 20,00,000 to 25,00,000 per year",
    "INR 25,00,000 or more per year",
]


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


def _make_group_descs(prompt: str, options: list[str], name: str = "question_9616367008[]"):
    return [
        {
            "kind": "checkbox",
            "type": "checkbox",
            "label": opt,
            "group": prompt,
            "group_key": name,
            "name": name,
            "required": True,
            "checked": False,
            "options": [],
        }
        for opt in options
    ]


def test_saved_per_option_yes_ticks_exact_particle41_usd_and_inr_ranges(F):
    # Owner previously answered per-option Yes/No cards for both Particle41 jobs.
    for opt in PARTICLE41_INR_OPTIONS:
        ans = "Yes" if opt == "INR 15,00,000 to 20,00,000 per year" else "No"
        form_qa.remember(opt, ans, "Particle41", group=PARTICLE41_INR_PROMPT)
    for opt in PARTICLE41_USD_OPTIONS:
        ans = "Yes" if opt == "$26,000 to $35,000 per year" else "No"
        form_qa.remember(opt, ans, "Particle41", group=PARTICLE41_USD_PROMPT)

    qa = form_qa.answers("Particle41")
    Fx = dict(F, qa=qa)
    job = {"company": "Particle41", "location": "Argentina - Remote"}

    usd_descs = _make_group_descs(PARTICLE41_USD_PROMPT, PARTICLE41_USD_OPTIONS)
    usd_plan = cad._with_group_saved_yes(Fx, usd_descs)
    usd_actions = {d["label"]: ca.decide(d, usd_plan, job)[0] for d in usd_descs}
    assert usd_actions == {
        opt: ("check" if opt == "$26,000 to $35,000 per year" else "uncheck")
        for opt in PARTICLE41_USD_OPTIONS
    }

    inr_descs = _make_group_descs(PARTICLE41_INR_PROMPT, PARTICLE41_INR_OPTIONS)
    inr_plan = cad._with_group_saved_yes(Fx, inr_descs)
    inr_actions = {d["label"]: ca.decide(d, inr_plan, job)[0] for d in inr_descs}
    assert inr_actions == {
        opt: ("check" if opt == "INR 15,00,000 to 20,00,000 per year" else "uncheck")
        for opt in PARTICLE41_INR_OPTIONS
    }


def test_saved_per_option_yes_with_missing_siblings_does_not_reask(F):
    # Only the chosen option has a saved "Yes"; the other 5 options have no saved row.
    chosen = "INR 15,00,000 to 20,00,000 per year"
    form_qa.remember(chosen, "Yes", "Particle41", group=PARTICLE41_INR_PROMPT)
    Fx = dict(F, qa=form_qa.answers("Particle41"))
    job = {"company": "Particle41", "location": "India - Remote"}

    descs = _make_group_descs(PARTICLE41_INR_PROMPT, PARTICLE41_INR_OPTIONS)
    asked = []
    answered = ca._ask_missing(descs, Fx, job, lambda q, o: asked.append((q, o)), {"left": 3}, all_descs=descs)
    assert answered == 0
    assert asked == [], f"must not re-ask when saved Yes exists, asked={asked}"

    plan = cad._with_group_saved_yes(Fx, descs)
    actions = {d["label"]: ca.decide(d, plan, job)[0] for d in descs}
    assert actions == {opt: ("check" if opt == chosen else "uncheck") for opt in PARTICLE41_INR_OPTIONS}


def test_saved_per_option_only_no_asks_grouped_question_once(F):
    for opt in ("Azure", "AWS", "GCP"):
        form_qa.remember(opt, "No", "Coditude", group="Which clouds have you used? *")
    Fx = dict(F, qa=form_qa.answers("Coditude"))
    job = {"company": "Coditude"}
    descs = _make_group_descs("Which clouds have you used? *", ["Azure", "AWS", "GCP"], name="clouds[]")

    asked = []

    def ask_user(q, opts):
        asked.append((q, list(opts), dict(attention._QUESTION_META.get() or {})))
        return json.dumps(["Azure"])

    assert ca._ask_missing(descs, Fx, job, ask_user, {"left": 3}, all_descs=descs) == 1
    assert len(asked) == 1
    assert asked[0][1] == ["Azure", "AWS", "GCP"]
    assert asked[0][2].get("multi") is True


def test_saved_per_option_salary_only_no_asks_grouped_question_once(F):
    for opt in PARTICLE41_USD_OPTIONS:
        form_qa.remember(opt, "No", "Particle41", group=PARTICLE41_USD_PROMPT)
    Fx = dict(F, qa=form_qa.answers("Particle41"))
    job = {"company": "Particle41"}
    descs = _make_group_descs(PARTICLE41_USD_PROMPT, PARTICLE41_USD_OPTIONS)

    asked = []

    def ask_user(q, opts):
        asked.append((q, list(opts)))
        return json.dumps(["$36,000 to $45,000 per year"])

    assert ca._ask_missing(descs, Fx, job, ask_user, {"left": 3}, all_descs=descs) == 1
    assert len(asked) == 1
    assert asked[0][1] == PARTICLE41_USD_OPTIONS


def test_saved_per_option_other_company_never_reused_for_salary(F):
    form_qa.remember("$26,000 to $35,000 per year", "Yes", "Particle41", group=PARTICLE41_USD_PROMPT)
    Fx = dict(F, qa=form_qa.answers("OtherCo"))
    job = {"company": "OtherCo"}
    descs = _make_group_descs(PARTICLE41_USD_PROMPT, PARTICLE41_USD_OPTIONS)

    plan = cad._with_group_saved_yes(Fx, descs)
    assert all(ca.decide(d, plan, job)[0] == "unresolved" for d in descs)


def test_saved_per_option_multiple_yes_ticks_all_yes_for_non_salary_group(F):
    form_qa.remember("Azure", "Yes", "Coditude", group="Which clouds have you used? *")
    form_qa.remember("GCP", "Yes", "Coditude", group="Which clouds have you used? *")
    # with the question each option was saved under, as every caller loads it (contract 4.5: the context belongs to the key)
    Fx = dict(F, qa=form_qa.answers("Coditude"), qa_context=form_qa.answer_contexts("Coditude"))
    job = {"company": "Coditude"}
    descs = _make_group_descs("Which clouds have you used? *", ["Azure", "AWS", "GCP"], name="clouds[]")

    plan = cad._with_group_saved_yes(Fx, descs)
    actions = {d["label"]: ca.decide(d, plan, job)[0] for d in descs}
    assert actions == {"Azure": "check", "AWS": "uncheck", "GCP": "check"}


def test_required_on_every_checkbox_in_fieldset_group_accepts_at_least_one(browser, local_site):
    base, pages, _ = local_site
    boxes_html = "\n".join(
        f'<label><input type="checkbox" name="question_9616367008[]" value="{i}" required> {opt}</label><br>'
        for i, opt in enumerate(PARTICLE41_USD_OPTIONS)
    )
    pages["/all_req_fieldset.html"] = f"""<!doctype html><html><body>
      <h1>Devops Engineer (Azure)</h1>
      <form method="post" novalidate>
        <fieldset>
          <legend>{PARTICLE41_USD_PROMPT} *</legend>
          {boxes_html}
        </fieldset>
        <button type="submit">Submit application</button>
      </form>
    </body></html>"""

    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(base + "/all_req_fieldset.html", wait_until="domcontentloaded")
        # None checked -> one group error ("select at least one option ...")
        errs_none = page.evaluate(FIELD_ERRORS_JS)
        assert len(errs_none) == 1, errs_none
        assert "select at least one option" in errs_none[0].lower(), errs_none

        # One checked -> group satisfied despite `required` on every other checkbox
        page.locator('input[type="checkbox"][value="2"]').check()
        errs_one = page.evaluate(FIELD_ERRORS_JS)
        assert errs_one == [], f"expected no errors once one box is checked, got {errs_one}"
    finally:
        ctx.close()


def test_required_on_every_checkbox_in_non_fieldset_group_accepts_at_least_one(browser, local_site):
    base, pages, _ = local_site
    boxes_html = "\n".join(
        f'<label><input type="checkbox" name="question_9616367008[]" value="{i}" required> {opt}</label><br>'
        for i, opt in enumerate(PARTICLE41_USD_OPTIONS)
    )
    pages["/all_req_div.html"] = f"""<!doctype html><html><body>
      <h1>Devops Engineer (Azure)</h1>
      <form method="post" novalidate>
        <div class="qblock">
          <label>{PARTICLE41_USD_PROMPT} *</label><br>
          {boxes_html}
        </div>
        <button type="submit">Submit application</button>
      </form>
    </body></html>"""

    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(base + "/all_req_div.html", wait_until="domcontentloaded")
        # None checked -> single group error, NOT "Please check this box if you want to proceed"
        errs_none = page.evaluate(FIELD_ERRORS_JS)
        assert len(errs_none) == 1, errs_none
        assert "select at least one option" in errs_none[0].lower(), errs_none

        # One checked -> satisfied
        page.locator('input[type="checkbox"][value="2"]').check()
        errs_one = page.evaluate(FIELD_ERRORS_JS)
        assert errs_one == [], f"expected no errors once one box is checked, got {errs_one}"
    finally:
        ctx.close()


def test_end_to_end_particle41_saved_yes_ticks_and_submits_without_asking(browser, local_site, F, tmp_path):
    base, pages, received = local_site
    chosen = "$26,000 to $35,000 per year"
    for opt in PARTICLE41_USD_OPTIONS:
        form_qa.remember(opt, "Yes" if opt == chosen else "No", "Particle41", group=PARTICLE41_USD_PROMPT)

    boxes_html = "\n".join(
        f'<label><input type="checkbox" name="question_9616367008[]" value="{13516220008 + i}" required> {opt}</label><br>'
        for i, opt in enumerate(PARTICLE41_USD_OPTIONS)
    )
    pages["/p41.html"] = f"""<!doctype html><html><body>
      <h1>Devops Engineer (Azure)</h1>
      <form method="post" novalidate>
        <label>Full name * <input name="name" required></label>
        <label>Email * <input type="email" name="email" required></label>
        <label>Phone * <input type="tel" name="phone" required></label>
        <div class="qblock">
          <label>{PARTICLE41_USD_PROMPT} *</label><br>
          {boxes_html}
        </div>
        <button type="submit">Submit application</button>
      </form>
    </body></html>"""

    asked = []
    Fx = dict(F, qa=form_qa.answers("Particle41"))
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        r = ca.apply_one(
            ctx,
            {"id": 4499380008, "url": base + "/p41.html", "title": "Devops Engineer (Azure)", "company": "Particle41"},
            Fx, False, ask=None, shot_dir=tmp_path / "shots", step_pause_ms=30,
            ask_user=lambda q, o: asked.append((q, o)),
        )
    finally:
        ctx.close()

    assert asked == [], f"must reuse saved per-option Yes without asking, got {asked}"
    assert r["status"] == "applied", r
    assert received and received[0].get("question_9616367008[]") == [str(13516220008 + 2)]
