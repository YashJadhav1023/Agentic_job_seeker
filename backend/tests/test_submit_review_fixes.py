"""Review of the final-control detector and the answered-job retry: wrong form, stale button, false confirmations and
retry loops. Synthetic people, companies and pages only."""
import json
from datetime import date, datetime, timedelta

import pytest

import career_apply_browser as cb
import career_apply_decide
import core
import form_qa
import selected_apply as sa
from conftest import launch_chromium
from test_answered_requeue import Q1, Q2, URL as TASK_URL, eligible, env, last_task, stop  # noqa: F401
from test_r9_redirect import F, _run, isolated  # noqa: F401
from test_submit_detector import FIELDS, SENT, URL, form, page_html, quick  # noqa: F401


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


CONTACT = ("<form id=contact onsubmit=\"event.preventDefault();fetch('/__event/contact')\"><label for=q>Your question</label>"
           "<textarea id=q></textarea><input aria-label='Your e-mail'><button type=submit>Submit</button></form>")


def test_submit_of_another_form_is_never_pressed(browser, F, tmp_path):  # noqa: F811
    html = form('<button type="button">Lodge papers</button>', "<section><h2>Contact</h2>" + CONTACT + "</section>")
    res, events = _run(browser, F, tmp_path, URL, {URL: html}, dry=False)
    assert events == [] and res["submission_attempted"] is False and res["status"] == "no_form", res


def test_submit_of_another_frames_own_form_is_never_pressed(browser, F, tmp_path):  # noqa: F811
    html = form('<button type="button">Lodge papers</button>', '<iframe src="/contact" width="500" height="300"></iframe>')
    pages = {URL: html, "https://careers.acme.example/contact": page_html(CONTACT)}
    res, events = _run(browser, F, tmp_path, URL, pages, dry=False)
    assert events == [] and res["submission_attempted"] is False and res["status"] == "no_form", res


def test_a_page_slider_next_does_not_replace_a_late_submit(browser, F, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 5000)
    late = ("<script>setTimeout(()=>{const b=document.createElement('button');b.type='submit';b.textContent='Submit application';"
            "app.append(b)},2500)</script>")
    slider = "<div><button type=button onclick=\"fetch('/__event/slider')\">Next</button></div>"
    res, events = _run(browser, F, tmp_path, URL, {URL: form("", slider + late)}, dry=False)
    assert res["status"] == "applied" and events == ["sent"], res


def test_the_button_is_found_again_when_the_page_changed_before_the_click(browser, F, tmp_path, monkeypatch):  # noqa: F811
    draft = "<button type=button onclick=\"fetch('/__event/draft')\">Save draft</button>"
    real, calls = cb._ready_to_click, []

    def ready(page, scope, b, platform, kind):
        out = real(page, scope, b, platform, kind)
        page.evaluate("html => document.querySelector('#app button').insertAdjacentHTML('beforebegin', html)", draft)
        cb._buttons(scope)  # any helper that scans the page numbers its controls anew
        calls.append(1)
        return out
    monkeypatch.setattr(cb, "_ready_to_click", ready)
    res, events = _run(browser, F, tmp_path, URL, {URL: form('<button type="submit">Submit application</button>')}, dry=False)
    assert calls and events == ["sent"] and res["status"] == "applied", res


@pytest.mark.parametrize("text", [
    "ただいまご応募を受け付けております。", "応募が完了していません。", "지원이 완료되지 않았습니다.", "投递成功后我们会联系您",
    "Sobald Ihre Bewerbung eingegangen ist, melden wir uns.", "Dès que votre candidature a été reçue, nous vous écrirons.",
    "If we have received your job application twice, we keep the first one.",
    "Una vez que su solicitud enviada sea revisada, le escribiremos.",
])
def test_text_that_confirms_nothing_is_no_proof(text):
    assert cb.submission_evidence("DevOps Engineer", "DevOps Engineer\n" + text) == ""


@pytest.mark.parametrize("text", ["応募が完了しました。", "ご応募を受け付けました。", "ご応募いただきありがとうございます。", "지원이 완료되었습니다.", "投递成功！",
                                  "Ihre Bewerbung ist eingegangen."])
def test_real_confirmations_still_count(text):
    assert cb.submission_evidence("DevOps Engineer", "DevOps Engineer\n" + text)


def test_a_new_day_is_not_a_new_answer(env, monkeypatch):  # noqa: F811
    env["compensation"] = {"notice_period_days": 30}
    stop(fields=("What is your earliest start date?",))
    assert sa.requeue_answered_jobs(env) == []
    tomorrow = (date.today() + timedelta(days=31)).isoformat()
    monkeypatch.setattr(career_apply_decide, "_notice_start", lambda facts: tomorrow)
    core.kv_set(sa._SWEEP_KEY, "")
    assert sa.requeue_answered_jobs(env) == []


def test_a_wait_that_times_out_again_on_an_answered_question_is_not_retried_forever(env):  # noqa: F811
    stop()
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1]
    stop(attempts=1, reason_code="answer_pending")  # the form did not accept them and the owner was asked again
    assert sa.requeue_answered_jobs() == []
    form_qa.remember(Q2, "No", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1]


def test_a_connection_error_after_the_retry_does_not_block_the_job_for_good(env):  # noqa: F811
    stop()
    for q in (Q1, Q2):
        form_qa.remember(q, "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1] and eligible(env) == [1]

    def fail(seconds):
        at = (datetime.fromisoformat(core.now_iso()) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
        with core.db() as db:
            db.execute("INSERT INTO form_attempts(job_id,at,status,reason,screenshot,dry) VALUES(1,?,'error','','',0)", (at,))
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                       "VALUES(?,1,'r','career',?,0,'retryable','scored',?,?,?)",
                       (f"b{seconds}", TASK_URL, at, at,
                        json.dumps({"status": "error", "submission_attempted": False, "reason_code": "navigation_failed"})))
    fail(10)
    assert eligible(env) == []  # the normal pause between two tries still applies
    env["autopilot"]["career_apply_retry_days"] = -1  # the pause is over
    assert eligible(env) == [1]
    fail(20)
    assert eligible(env) == []  # and so does the normal limit, counted from the new answers


@pytest.fixture
def master(env, monkeypatch):  # noqa: F811
    """A configured model whose replies come from `known`; "down" stands for a provider that does not reply."""
    import llm
    import master_profile_qa
    known, calls = {}, []

    def answer(questions, **_):
        calls.append(questions[0]["question"])
        found = known.get(questions[0]["question"], "")
        if found == "down":
            return [{"status": "unresolved", "missing_reason": "AI request failed."}]
        return [{"status": "answered" if found else "unresolved", "answer": found, "missing_reason": "" if found else "not covered"}]
    monkeypatch.setattr(core, "load_profile", lambda: env)  # the browser tests' own profile is not used here
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    monkeypatch.setattr(master_profile_qa, "answer_questions", answer)
    env["applicant"]["master_prompt"] = "I am an engineer."
    return known, calls


def test_a_master_profile_that_now_answers_reopens_the_job_once(env, master):  # noqa: F811
    known, calls = master
    stop()
    assert sa.requeue_answered_jobs() == [] and calls == [Q1]
    core.kv_set(sa._SWEEP_KEY, "")
    assert sa.requeue_answered_jobs() == [] and calls == [Q1]  # the same Master Profile is not asked again
    env["applicant"]["master_prompt"] += " I led the on-call rotation and I like Grafana."
    known.update({Q1: "Yes", Q2: "Grafana"})
    assert sa.requeue_answered_jobs() == [1] and eligible(env) == [1]
    stop(attempts=1)
    core.kv_set(sa._SWEEP_KEY, "")
    assert sa.requeue_answered_jobs() == []
    used = len(calls)
    core.kv_set(sa._SWEEP_KEY, "")
    assert sa.requeue_answered_jobs() == [] and len(calls) == used


def test_a_silent_model_is_asked_again_in_the_next_run(env, master):  # noqa: F811
    known, calls = master
    known.update({Q1: "down"})
    stop()
    assert sa.requeue_answered_jobs() == [] and calls == [Q1]
    known.update({Q1: "Yes", Q2: "Grafana"})
    assert sa.requeue_answered_jobs() == [1]


@pytest.mark.parametrize("q", ["Will you require visa sponsorship to work in Germany?", "What is your expected salary?",
                               "Do you have a disability?"])
def test_the_model_never_answers_for_sponsorship_or_pay(env, master, q):  # noqa: F811
    known, calls = master
    known[q] = "Yes"
    stop(fields=(q,))
    assert sa.requeue_answered_jobs() == [] and calls == []


def test_model_questions_are_bounded_per_run(env, master, monkeypatch):  # noqa: F811
    known, calls = master
    monkeypatch.setattr(sa, "_SWEEP_MODEL_CALLS", 1)
    stop(1, fields=(Q1,))
    with core.db() as db:
        db.execute("UPDATE jobs SET url=url||'0'")  # the helper gives every job the same address
    stop(2, fields=(Q2,))
    assert sa.requeue_answered_jobs() == [] and len(calls) == 1
    assert sa.requeue_answered_jobs() == [] and len(calls) == 2


def test_the_same_submit_above_and_below_the_form_is_pressed_once(browser, F, tmp_path):  # noqa: F811
    inner = '<button type="submit">Submit application</button>' + FIELDS
    res, events = _run(browser, F, tmp_path, URL, {URL: form('<button type="submit">Submit application</button>', inner=inner)}, dry=False)
    assert res["status"] == "applied" and events == ["sent"], res


def test_different_submits_of_one_form_still_stop(browser, F, tmp_path):  # noqa: F811
    two = '<button type="submit">Submit application</button><button type="submit" formaction="/other">Submit application</button>'
    res, events = _run(browser, F, tmp_path, URL, {URL: form(two)}, dry=False)
    assert events == [] and res["submission_attempted"] is False and "Multiple active" in res["reason"], res


@pytest.mark.parametrize("text,kind", [("Continue - with Google", None), ("Next: Sign in", None),
                                       ("Next: Upload documents", "next"), ("Continue: Work experience", "next")])
def test_a_label_after_next_can_still_disqualify_it(text, kind):
    assert cb._site_nav_kind({"text": text, "tag": "button", "type": "button"}) == kind


def test_a_stop_of_the_automatic_career_lane_is_reopened(browser, F, tmp_path, env, monkeypatch):  # noqa: F811
    """career_apply.run_batch stores such a stop without a reason_code. The form itself supplies the result here."""
    q = "Have you led an on-call rotation?"
    html = form('<button type="submit">Submit application</button>', inner=FIELDS + f'<label for=oc>{q} *</label><input id=oc required>')
    res, events = _run(browser, F, tmp_path, URL, {URL: html}, dry=False)
    assert res["status"] == "unresolved" and not res.get("reason_code") and res["missing_fields"] and events == [], res
    monkeypatch.setattr(core, "load_profile", lambda: env)
    stop(**{k: v for k, v in res.items() if k not in ("missing_questions", "reason_code")}, reason_code="", missing_questions=[])
    assert sa.requeue_answered_jobs() == []
    form_qa.remember(res["missing_fields"][0]["label"], "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs() == [1] and eligible(env) == [1]
