"""Round 9 browser-runner fixes (review area 3 fixes 1-2, area 1-8 fixes 4-5), adapted from the RV-5 / RV-1 fixtures.

LinkedIn pages are served from ctx.route on linkedin.com URLs (nothing leaves the machine). Synthetic profile only."""
import json
import re
import time
from pathlib import Path

import pytest

import career_apply as ca
import career_apply_browser as cb
import core
import notify
from test_career_apply import _batch_rig, _chrome

PROFILE = {
    "applicant": {"name": "Test Applicant", "email": "test.applicant@example.invalid", "phone": "+15550101234",
                  "experience_years": "4", "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True,
                  "willing_to_relocate": "Yes", "headline": "Backend Engineer",
                  "linkedin": "https://linkedin.com/in/test-applicant",
                  "location": {"city": "Austin", "state": "Texas", "country": "United States", "postal_code": "78701"},
                  "education": {"highest_level": "Bachelor's", "degree": "B.S.", "university": "UT Austin",
                                "graduation_year": "2022"}},
    "experience": {"current_company": "Alpha Inc", "current_title": "Backend Engineer"},
    "compensation": {"expected_ctc_inr": 0, "current_ctc_inr": 0, "notice_period_days": 30},
    "search": {"skills": ["Python", "Playwright", "SQL"]},
}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "Test_Applicant_Resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%synthetic\n")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Built Python and SQL services at Alpha Inc.")


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    exe = _chrome()
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=True, executable_path=exe) if exe else p.chromium.launch(headless=True)
        except Exception as e:  # noqa: BLE001 - no browser installed on this machine
            pytest.skip(f"no Chromium available ({type(e).__name__})")
        yield b
        b.close()


def _ctx(browser, pages):
    """Context that serves `pages` (url -> html) and aborts everything else. The page stays open after apply_one."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})

    def handle(route):
        base = route.request.url.split("?")[0].split("#")[0]
        body = pages.get(route.request.url) or pages.get(base)
        route.fulfill(status=200, content_type="text/html", body=body) if body else route.abort()
    ctx.route("**/*", handle)
    kept = {}
    orig = ctx.new_page

    def keep():
        kept["p"] = orig()
        kept["p"].close = lambda: None
        return kept["p"]
    ctx.new_page = keep
    return ctx, kept


def _step(extra="", script="function goNext() { window.presses = (window.presses || 0) + 1; }", company="Acme Corp",
          head=""):
    return f"""<!doctype html><html><head>{head}</head><body>
    <h1>Backend Engineer</h1><p>{company}</p>
    <dialog data-testid="dialog" open id="ea-modal">
      <div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">
      <h2 id="stepTag">Additional Questions</h2>
      <label for="q1">Email*</label><input id="q1" type="email" required>
      {extra}
      <footer><button type="button" id="nxt" data-easy-apply-next-button onclick="goNext()">Next</button></footer>
      </div>
    </dialog>
    <script>{script}</script></body></html>"""


JOB = {"id": 55, "title": "Backend Engineer", "company": "Acme Corp"}


def _run(browser, F, tmp_path, html, job_id="200001", job=None, **kw):
    url = f"https://www.linkedin.com/jobs/view/{job_id}/"
    ctx, kept = _ctx(browser, {url: html, **kw.pop("pages", {})})
    try:
        res = cb.apply_one(ctx, {**JOB, "url": url, **(job or {})}, F, dry=True, platform="linkedin",
                           shot_dir=tmp_path / "shots", step_pause_ms=20, **kw)
        presses = kept["p"].evaluate("window.presses || 0")
        clicked = kept["p"].evaluate("window.applyClicks || 0")
    finally:
        ctx.close()
    return res, presses, clicked


# ---------------------------------------------------------------- fix 1: evidence on step_stuck
UNREAD = '<div id="err" style="color:red"></div>'
UNREAD_JS = ('function goNext() { window.presses = (window.presses || 0) + 1;'
             ' document.getElementById("err").textContent = "Please enter a valid answer"; }')


@pytest.mark.parametrize("extra,script", [("", None), (UNREAD, UNREAD_JS)], ids=["next_noop", "unread_validation_element"])
def test_step_stuck_saves_a_screenshot_named_by_ids_only(browser, F, tmp_path, extra, script):
    html = _step(extra, script) if script else _step(extra)
    res, presses, _ = _run(browser, F, tmp_path, html)
    assert res["status"] == "unresolved" and res.get("reason_code") == "step_stuck", res
    shot = Path(res["screenshot"])
    assert shot.exists() and shot.parent == tmp_path / "shots"
    assert re.fullmatch(r"step-stuck-55-step1-\d+\.png", shot.name), shot.name
    assert not re.search(r"acme|backend|engineer|applicant", shot.name, re.I)
    assert presses == 1
    assert res["submission_attempted"] is False


def test_step_stuck_counts_required_controls_the_collector_missed(browser, F, tmp_path):
    widget = ('<div><span id="lbl">Work city*</span>'
              '<div role="combobox" aria-required="true" aria-labelledby="lbl" tabindex="0">Select</div></div>'
              '<div style="display:none"><label for="hid">Code*</label><input id="hid" required></div>')
    res, _, _ = _run(browser, F, tmp_path, _step(widget))
    assert res.get("reason_code") == "step_stuck", res
    diag = res["step_diagnostics"]
    assert diag["uncollected_required"] == 1  # the visible combobox; the hidden input is not counted
    assert diag["step"] == 1 and diag["errors"] == 0  # Astra's fields stay


def test_step_stuck_keeps_inline_error_text_without_field_values(browser, F, tmp_path):
    extra = '<span id="live" aria-live="polite"></span><div class="artdeco-inline-feedback" id="fb"></div>'
    script = ('function goNext() { window.presses = (window.presses || 0) + 1;'
              ' live.textContent = "Please make a selection"; fb.textContent = "Enter a whole number between 0 and 99"; }')
    res, _, _ = _run(browser, F, tmp_path, _step(extra, script))
    assert res.get("reason_code") == "step_stuck", res
    diag = res["step_diagnostics"]
    assert "Please make a selection" in diag["inline_errors"]
    assert "Enter a whole number between 0 and 99" in diag["inline_errors"]
    assert len(diag["inline_errors"]) <= 200
    assert "example.invalid" not in json.dumps(diag)  # the email typed into the form is not kept
    assert diag["uncollected_required"] == 0


def test_inline_error_text_is_cut_to_200_characters(browser, F, tmp_path):
    script = ('function goNext() { window.presses = (window.presses || 0) + 1;'
              ' live.textContent = "x".repeat(500); }')
    res, _, _ = _run(browser, F, tmp_path, _step('<span id="live" aria-live="polite"></span>', script))
    assert res.get("reason_code") == "step_stuck", res
    assert len(res["step_diagnostics"]["inline_errors"]) == 200


# ---------------------------------------------------------------- fix 2: one bounded re-check, never a second press
SLOW_JS = """function goNext() {
  window.presses = (window.presses || 0) + 1;
  setTimeout(() => {
    document.querySelector('dialog').innerHTML = '<div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">'
      + '<h2>Review your application</h2><footer><button type="button" data-easy-apply-submit-button>Submit application</button></footer></div>';
  }, 2600);
}"""


def test_slow_step_gets_one_more_wait_and_advances(browser, F, tmp_path):
    res, presses, _ = _run(browser, F, tmp_path, _step(script=SLOW_JS))
    assert res["status"] == "dry_filled", res
    assert presses == 1
    assert res["submission_attempted"] is False


def test_step_still_stuck_after_the_recheck_is_pressed_once(browser, F, tmp_path):
    started = time.monotonic()
    res, presses, _ = _run(browser, F, tmp_path, _step())
    elapsed = time.monotonic() - started
    assert res.get("reason_code") == "step_stuck", res
    assert presses == 1
    assert cb.STEP_RECHECK_MS == 5000
    assert elapsed >= (1200 + cb.STEP_RECHECK_MS) / 1000 - 0.5
    assert elapsed < 40


# ---------------------------------------------------------------- fix 3: fail closed on a mismatched posting
def test_company_mismatch_is_refused_before_filling(browser, F, tmp_path):
    res, presses, _ = _run(browser, F, tmp_path, _step(company="OtherCorp"))
    assert res["status"] == "no_form" and res.get("reason_code") == "posting_mismatch", res
    assert res["filled"] == 0 and presses == 0
    assert "company" in res["reason"]


def test_canonical_job_id_mismatch_is_refused(browser, F, tmp_path):
    head = '<link rel="canonical" href="https://www.linkedin.com/jobs/view/999999/">'
    res, presses, _ = _run(browser, F, tmp_path, _step(head=head), job_id="111116")
    assert res["status"] == "no_form" and res.get("reason_code") == "posting_mismatch", res
    assert res["filled"] == 0 and presses == 0


def test_page_url_job_id_mismatch_is_refused(browser, F, tmp_path):
    head = "<script>history.replaceState(null, '', '/jobs/view/999998/');</script>"
    res, _, _ = _run(browser, F, tmp_path, _step(head=head), job_id="111117")
    assert res["status"] == "no_form" and res.get("reason_code") == "posting_mismatch", res


def test_description_page_of_another_company_is_refused_before_easy_apply(browser, F, tmp_path):
    html = """<!doctype html><html><body><h1>Backend Engineer</h1><p>OtherCorp</p>
    <button onclick="window.applyClicks=(window.applyClicks||0)+1;wizard.hidden=false">Easy Apply</button>
    <dialog id="wizard" hidden open><div data-sdui-screen="com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply">
    <h2>Contact info</h2><label for="em">Email*</label><input id="em" type="email" required>
    <footer><button type="button" data-easy-apply-submit-button>Submit application</button></footer></div></dialog>
    </body></html>"""
    res, _, clicked = _run(browser, F, tmp_path, html)
    assert res["status"] == "no_form" and res.get("reason_code") == "posting_mismatch", res
    assert clicked == 0


def test_matching_company_and_job_id_still_fill(browser, F, tmp_path):
    head = '<link rel="canonical" href="https://www.linkedin.com/jobs/view/backend-engineer-at-acme-corp-111118/">'
    html = _step(head=head, script="function goNext() {}").replace(
        '<button type="button" id="nxt" data-easy-apply-next-button onclick="goNext()">Next</button>',
        '<button type="button" data-easy-apply-submit-button>Submit application</button>')
    res, _, _ = _run(browser, F, tmp_path, html, job_id="111118")
    assert res["status"] == "dry_filled", res
    assert res["filled"] >= 1


# ---------------------------------------------------------------- fix 4: owner help recorded truthfully
def test_interrupted_visible_retry_does_not_claim_hands_free(monkeypatch, tmp_path):
    import automation_progress
    rig = _batch_rig(monkeypatch, tmp_path)
    first = ca.apply_one

    def apply_one(ctx, job, *a, **k):
        if ctx.mode == "visible" and job["id"] == "c":
            raise RuntimeError("visible browser closed")
        out = first(ctx, job, *a, **k)
        return {**out, "owner_help": False, "dry_run": False}
    monkeypatch.setattr(ca, "apply_one", apply_one)
    out = ca.run_batch(PROFILE, [{"id": "c", "url": "https://jobs.b.example/2", "title": "SRE", "company": "B"}], False,
                       **rig["kw"])
    r = out[0]
    assert r["status"] == "unconfirmed" and r["submission_attempted"] is True
    assert r["owner_help"] is True
    confirmed = {**r, "status": "applied", "submission_confirmed": True}
    assert automation_progress._category("applied", confirmed) != "hands_free"


def _task(result):
    with core.db() as db:
        return db.execute(
            "INSERT INTO application_tasks(batch_id, job_id, method, target_url, previous_status, state, dry_run, created_at,"
            " updated_at, result) VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("b1", 9001, "career", "https://jobs.b.example/2", "scored", "form_unconfirmed", 0, core.now_iso(),
             core.now_iso(), json.dumps(result))).lastrowid


@pytest.mark.parametrize("result", [
    {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "owner_help": True,
     "dry_run": False, "reason": "no confirmation after Submit"},
    # A row written before this fix: the interrupted assisted retry still says owner_help False.
    {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "owner_help": False,
     "dry_run": False, "reason": "Assisted application interrupted; review before retrying."},
], ids=["owner_help_true", "historic_interrupted_assisted"])
def test_mail_confirmation_never_turns_owner_help_into_hands_free(result):
    import apply_confirm
    import automation_progress
    tid = _task(result)
    c = {"task_id": tid, "job_id": 9001, "state": "form_unconfirmed", "method": "career",
         "target_url": "https://jobs.b.example/2", "result": result}
    assert apply_confirm._confirm(c, {"sent_at": time.time(), "message_id": "<m1@example.invalid>"})
    with core.db() as db:
        state, raw = db.execute("SELECT state, result FROM application_tasks WHERE id=?", (tid,)).fetchone()
    stored = json.loads(raw)
    assert state == "applied" and stored["owner_help"] is True
    assert automation_progress._category(state, stored) == "assisted"


def test_mail_confirmation_keeps_a_hands_free_run_hands_free():
    import apply_confirm
    import automation_progress
    result = {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "owner_help": False,
              "dry_run": False, "reason": "no confirmation after Submit"}
    tid = _task(result)
    c = {"task_id": tid, "job_id": 9001, "state": "form_unconfirmed", "method": "career",
         "target_url": "https://jobs.b.example/2", "result": result}
    assert apply_confirm._confirm(c, {"sent_at": time.time(), "message_id": ""})
    with core.db() as db:
        state, raw = db.execute("SELECT state, result FROM application_tasks WHERE id=?", (tid,)).fetchone()
    assert automation_progress._category(state, json.loads(raw)) == "hands_free"


# ---------------------------------------------------------------- fix 5: STOP during an owner wait / before an account
HELP = {"human_help": {"enabled": True}, "attention": {"enabled": True}}


@pytest.fixture
def quiet_attention(monkeypatch):
    import attention
    monkeypatch.setattr(attention, "_notify", lambda *a, **k: True)
    return attention


def test_wait_value_returns_none_within_one_poll_after_stop(quiet_attention, tmp_path):
    attention = quiet_attention
    rid = attention.request("question", "Acme", "https://x.example", "Q?", "T @ Acme", HELP)
    stop_file = tmp_path / "data" / "STOP"
    polls = []

    def sleep(sec):
        polls.append(sec)
        stop_file.write_text("x")  # STOP arrives during the first poll
    out = attention.wait_value(rid, sleep=sleep, stop=stop_file.exists)
    assert out is None and len(polls) == 1
    assert attention.get(rid)["status"] != "open"


def test_wait_returns_false_within_one_poll_after_stop(quiet_attention, tmp_path):
    attention = quiet_attention
    rid = attention.request("login", "Acme", "https://x.example", "sign in", "T @ Acme", HELP)
    stop_file = tmp_path / "data" / "STOP"
    stop_file.write_text("x")
    polls = []
    assert attention.wait(rid, lambda: False, sleep=polls.append, stop=stop_file.exists) is False
    assert polls == []


def test_wait_without_stop_keeps_waiting_as_before(quiet_attention):
    attention = quiet_attention
    rid = attention.request("question", "Acme", "https://x.example", "Q?", "T @ Acme", HELP)
    t = [0.0]
    start = attention.get(rid)["expires"]

    def sleep(sec):
        t[0] += sec
        if t[0] >= 15:
            attention.answer(rid, "42")
    assert attention.wait_value(rid, sleep=sleep, now=lambda: start - 600 + t[0]) == "42"


def test_owner_asks_pass_a_stop_check(monkeypatch, tmp_path):
    import attention
    seen = {}
    monkeypatch.setattr(attention, "ask_value", lambda *a, stop=None, **k: seen.setdefault("ask_value", stop) and None)
    monkeypatch.setattr(attention, "ask_and_wait", lambda *a, stop=None, **k: seen.setdefault("ask_and_wait", stop) and False)
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    job = {"title": "Backend Engineer", "company": "Acme Corp", "url": "https://x.example/j"}
    cb.make_user_asker(PROFILE, dict(job))("Years?", [])

    class Page:
        url = "https://x.example/login"
    cb.make_human(PROFILE, job)(Page(), "login", "sign in")
    assert callable(seen["ask_value"]) and callable(seen["ask_and_wait"])
    assert not seen["ask_value"]() and not seen["ask_and_wait"]()
    (tmp_path / "data" / "STOP").write_text("x")
    assert seen["ask_value"]() and seen["ask_and_wait"]()


def test_account_step_is_skipped_under_stop(tmp_path):
    import account_step
    (tmp_path / "data" / "STOP").write_text("x")
    logged = []

    class Page:  # any page access would fail the test
        def __getattr__(self, name):
            raise AssertionError(f"page.{name} used under STOP")
    assert account_step.run(Page(), {}, "careers.acme.example", False, log=logged.append) == "skipped"
    assert logged and "STOP" in logged[0]
