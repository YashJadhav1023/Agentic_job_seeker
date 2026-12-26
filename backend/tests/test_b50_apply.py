"""B50 (owner, 26 Dec 2026): answered every question and captcha, and still nothing was sent.

1. Keka (10decoders, job 1021): Apply Now stays disabled until the data-processing consent box is ticked. The box has
   no <label> (the text is a sibling span) and no required mark, so the bot left it alone: 'Submit is disabled'.
2. Naukri (TCS, job 1028): the 150 s job limit counted the time the owner spent on the human check and the questions,
   so the last question was cut off. Time spent waiting for the owner must not use up the job limit.
"""
from __future__ import annotations

import time

import pytest

import attention
import career_apply as ca
import selected_apply
from test_b46_captcha_groups import F, browser, local_site  # noqa: F401 - shared fixtures

@pytest.fixture(autouse=True)
def fresh_owner_budget(monkeypatch):
    monkeypatch.setattr(selected_apply, "_OWNER_WAIT_USED", 0.0, raising=False)


KEKA_FORM = """<!doctype html><html><body>
  <h1>DevOps Engineer 01</h1>
  <form method=post id=EEOSurveyForm>
    <label for=fn>First Name *</label><input id=fn name=firstName required>
    <label for=ln>Last Name *</label><input id=ln name=lastName required>
    <label for=em>Email *</label><input id=em type=email name=email required>
    <label for=ph>Mobile Phone *</label><input id=ph type=tel name=phone required>
    %s
    <div class="d-flex align-items-start mt-3">
      <input type="checkbox" class="mt-1" id="candidateConsent" name="candidateConsent" value="1">
      <span id="candidateConsentLabel" class="ml-2 cursor-pointer">By applying, you hereby accept the data processing
        terms under the <a href="https://www.keka.com/privacy-policy">Privacy Policy</a> and give consent to processing
        of the data as part of this job application.</span>
    </div>
    <button id="jobApplicationSubmitButton" type=submit disabled>Apply Now</button>
  </form>
  <script>
    function update() {
      const ok = document.getElementById('candidateConsent').checked %s;
      document.getElementById('jobApplicationSubmitButton').disabled = !ok;
    }
    document.querySelectorAll('input').forEach(e => { e.addEventListener('change', update); e.addEventListener('input', update); });
  </script>
</body></html>"""


def _run(browser, base, path, F):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        return ca.apply_one(ctx, {"id": 1021, "url": base + path, "title": "DevOps Engineer 01", "company": "10decoders"},
                            dict(F, qa={}), False, ask=None, step_pause_ms=30)
    finally:
        ctx.close()


def test_keka_consent_box_without_label_is_ticked_so_apply_now_enables(browser, local_site, F, tmp_path):  # noqa: F811
    base, pages, received = local_site
    pages["/keka.html"] = KEKA_FORM % ("", "")
    r = _run(browser, base, "/keka.html", F)
    assert r["status"] == "applied", (r["status"], r["reason"])
    assert received and received[0].get("candidateConsent") == ["1"]


def test_submit_still_disabled_names_the_field_that_holds_it(browser, local_site, F, tmp_path):  # noqa: F811
    base, pages, received = local_site
    pages["/keka2.html"] = KEKA_FORM % ('<label><input type=checkbox id=nr name=jd value=yes> I have read the job description</label>',
                                        "&& document.getElementById('nr').checked")
    r = _run(browser, base, "/keka2.html", F)
    assert r["status"] == "unresolved" and not received, r
    assert r["reason"].startswith("Submit is disabled after filling the form"), r["reason"]
    assert "I have read the job description" in r["reason"], r["reason"]


def test_owner_wait_does_not_use_up_the_job_limit():
    start = time.monotonic()
    with selected_apply.job_deadline(0.6):
        with selected_apply.owner_wait():
            time.sleep(1.0)  # the owner solves a human check
        time.sleep(0.2)  # the bot's own work after the answer
    assert time.monotonic() - start >= 1.2


def test_job_limit_still_ends_the_bots_own_work_after_an_owner_wait():
    with pytest.raises(selected_apply.JobTimedOut):
        with selected_apply.job_deadline(0.5):
            with selected_apply.owner_wait():
                time.sleep(0.3)
            for _ in range(40):
                time.sleep(0.05)  # 2 s of bot work: past the 0.5 s limit


def test_question_asked_in_the_app_pauses_the_job_limit(monkeypatch):
    import career_apply_browser as cab
    monkeypatch.setattr(attention, "ask_value", lambda *a, **k: time.sleep(1.0) or "Chennai")
    ask_user = cab.make_user_asker({}, {"title": "AWS DevOps + SRE", "company": "TCS", "url": "https://x.invalid/j"})
    with selected_apply.job_deadline(0.5):
        assert ask_user("Please select the city", ["Chennai", "Kolkata"]) == "Chennai"


def test_human_check_hand_over_pauses_the_job_limit(monkeypatch):
    import career_apply_browser as cab
    import remote_view  # noqa: F401
    monkeypatch.setattr(attention, "available", lambda profile: True)
    monkeypatch.setattr(attention, "ask_and_wait", lambda *a, **k: time.sleep(1.0) or True)

    class P:
        url = "https://www.naukri.com/job-listings-x"

        def bring_to_front(self):
            pass

    human = cab.make_human({}, {"title": "AWS DevOps + SRE", "company": "TCS"})
    with selected_apply.job_deadline(0.5):
        assert human(P(), "human_check", "Human check") is True


from test_build42_safety import _add_job, _tasks, safety_env  # noqa: E402,F401 - shared fixture and helpers


def test_naukri_page_that_never_opens_hands_this_and_the_rest_to_the_phone_at_once(safety_env, monkeypatch):  # noqa: F811
    """PDF pages 5-6: Naukri never opened the posting for the server (150 s stall). Do not keep retrying the board:
    show 'Apply on your phone' with the link now, and pause Naukri server applies for the cooldown."""
    import autopilot
    import json as _json
    n1 = _add_job("https://www.naukri.com/job-listings-sre-acme-801", source="naukri", company="NaukriCo1")
    n2 = _add_job("https://www.naukri.com/job-listings-sre-acme-802", source="naukri", company="NaukriCo2")
    monkeypatch.setattr("login_helper.has_cookie", lambda *a: True)
    queued = selected_apply.enqueue(safety_env.profile, [n1, n2], False)
    calls = []

    def stalls_while_opening(job, method, dry):
        calls.append(job["id"])
        selected_apply.report_stage(job, "navigation")
        raise selected_apply.JobTimedOut()

    selected_apply.run(queued["task_id"], profile=safety_env.profile, execute=stalls_while_opening,
                       emit=lambda *a, **kw: None, session_ok=lambda *a: True)
    assert calls == [n1]
    first = _json.loads(_tasks(n1)[-1]["result"])
    assert first["reason_code"] == "apply_yourself" and first["job_url"].endswith("-801"), first
    assert _tasks(n1)[-1]["state"] != "retryable"
    second = _json.loads(_tasks(n2)[-1]["result"])
    assert second["reason_code"] == "apply_yourself", second
    assert autopilot.platform_blocked("naukri")

def test_owner_who_never_answers_still_ends_the_job_after_the_owner_budget(monkeypatch):
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 0.5)
    start = time.monotonic()
    with pytest.raises(selected_apply.JobTimedOut):
        with selected_apply.job_deadline(0.3):
            with selected_apply.owner_wait():
                for _ in range(100):
                    time.sleep(0.05)  # 5 s: nobody answers
    assert time.monotonic() - start < 2.0

# ---------------------------------------------------------------- B50 review of e69dcb6
KEKA_CONSENT = ("By applying, you hereby accept the data processing terms under the Privacy Policy and give consent "
                "to processing of the data as part of this job application.")
NOT_TICKED = [
    "By submitting this application you certify you are legally authorized to work in India and consent to processing "
    "of your personal data per our Privacy Policy",
    "By applying you agree to a background check and our Privacy Policy",
    "By applying you consent to the processing of your personal data for this application and to be contacted about "
    "future roles",
    "By submitting this application you agree that we may keep your data in our talent pool under our Privacy Policy",
    "By applying, I accept the Terms and Conditions",
    "By submitting this application I agree to the Terms of Use and the Privacy Policy",
]


def _box(label):
    return {"kind": "checkbox", "type": "checkbox", "tag": "input", "label": label, "name": "consent", "id": "c",
            "required": False, "value": "1", "checked": False, "maxlength": 0, "role": "", "autocomplete": "",
            "options": [], "i": "e1"}


def test_unmarked_application_only_data_consent_is_ticked(F):  # noqa: F811
    import career_apply_decide as cad
    assert cad.decide(_box(KEKA_CONSENT), dict(F, qa={}), {"company": "10decoders"}, None)[0] == "check"


@pytest.mark.parametrize("label", NOT_TICKED)
def test_unmarked_consent_that_bundles_anything_else_is_never_ticked(F, label):  # noqa: F811
    import career_apply_decide as cad
    act, _, note = cad.decide(_box(label), dict(F, qa={}), {"company": "Acme"}, None)
    assert act != "check", (label, note)


SIMILAR_APPLIED = """<!doctype html><title>DevOps Engineer</title><body><h1>DevOps Engineer</h1>
  <button id=apply-button class=apply-button>Apply</button>
  <section class="styles_similar-jobs__x"><h2>Similar jobs</h2>
    <article class="srp-jobtuple-wrapper"><a>SRE @ Other</a><button class="styles_applied">Applied</button></article>
  </section>
  <div class="recommended-jobs"><div class="jobTuple"><button>Applied</button></div></div>
</body>"""


def test_applied_on_a_similar_job_card_does_not_mark_this_job_applied(browser, local_site):  # noqa: F811
    import career_apply_browser as cab
    base, pages, _ = local_site
    pages["/similar.html"] = SIMILAR_APPLIED
    ctx = browser.new_context()
    try:
        res = {"status": "unconfirmed", "submission_attempted": True}
        shown = cab._naukri_posting_shows_applied(ctx.new_page(), {"url": base + "/similar.html"}, res)
    finally:
        ctx.close()
    assert shown is False and res["status"] == "unconfirmed", res


def test_owner_wait_budget_is_shared_by_the_whole_process(monkeypatch):
    """Two owner waits in one career run (each up to 15 min) must not stop the job clock for more than the process
    budget, or autopilot's 25 min run timeout kills the run and loses its summary."""
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 1.0)
    with selected_apply.job_deadline(0.3):  # first job: this 0.9 s wait is inside the budget and does not count
        with selected_apply.owner_wait():
            for _ in range(18):
                time.sleep(0.05)
    start = time.monotonic()
    with pytest.raises(selected_apply.JobTimedOut):
        # second job: 0.1 s of budget left, then its 0.3 s clock runs (a per-job budget would give 1.0 s again)
        with selected_apply.job_deadline(0.3):
            with selected_apply.owner_wait():
                for _ in range(60):  # 3 s, in short polls like attention.wait_value (Windows timer path)
                    time.sleep(0.05)
    assert time.monotonic() - start < 0.8

def test_job_limit_firing_during_an_owner_wait_fires_once_and_lets_cleanup_finish(monkeypatch):
    """The owner never answers: the job clock fires inside owner_wait. Its finally must not re-arm a 1 ms timer, or a
    second JobTimedOut cuts off the cleanup that runs while the first one unwinds."""
    monkeypatch.setattr(selected_apply, "OWNER_WAIT_BUDGET_SEC", 0.1)
    cleaned = []
    with pytest.raises(selected_apply.JobTimedOut):
        with selected_apply.job_deadline(0.2):
            try:
                with selected_apply.owner_wait():
                    for _ in range(60):  # 3 s: nobody answers
                        time.sleep(0.05)
            finally:
                for _ in range(10):  # 0.5 s of cleanup (closing tabs, recording the result)
                    time.sleep(0.05)
                cleaned.append(True)
    assert cleaned == [True]