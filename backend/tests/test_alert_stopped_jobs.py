"""What the owner is told when a job stops or waits: a stop before anything was pressed is a retry, one clear message
after he answered, a retry only when it will happen, and what a job waits for."""
import json
import time

import pytest

import alerts
import attention
import autopilot
import core
import naukri_routes
import review_inbox
import selected_apply as sa
from flow_world import Killed, _undo, job, prof, run_until_killed, spawned, task  # noqa: F401

RUN = "run-1"


@pytest.fixture
def told(monkeypatch):
    out = []
    monkeypatch.setattr("notify.push", lambda p, title, text, *a, **k: out.append((title, text, k)) or True)
    return out


def shown(jid):
    with core.db() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
    return sa.decorate([row])[0]


def answer(n=1, run=RUN, kind="question", key="Have you led an on-call rotation?", status="done"):
    """What attention stores when the owner answered n requests of this run."""
    with attention._db() as c:
        for _ in range(n):
            c.execute("INSERT INTO attention(kind,site,url,job,reason,status,created,expires,run_id,qkey) VALUES(?,'Acme','','',?,?,?,?,?,?)",
                      (kind, key, status, time.time(), time.time() + 900, run, key))


def start(ids, prof, spawned, monkeypatch, execute):
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert sa.enqueue(prof, ids, False)["jobs"] == len(ids)
    return sa.run(json.loads(spawned[-1]["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)


# ---------------------------------------------------------------- a stopped run believes what was stored
def _opened_the_form(j):
    j["_apply_progress"] = {"submission_attempted": False, "filled": 0, "steps": 0}
    sa.report_stage(j, "navigation")
    sa.report_stage(j, "apply_click")  # the button that only leads to the form


@pytest.mark.parametrize("wait", [False, True], ids=["opening", "sign_in_open"])
def test_a_run_stopped_before_anything_was_pressed_stays_retryable(prof, spawned, monkeypatch, wait):
    jid = job(1)

    def at(j):
        _opened_the_form(j)
        if wait:
            with sa.owner_wait():
                raise Killed
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    t = task(jid)
    assert t["state"] == "retryable" and t["job_status"] == "scored" and t["result"]["submission_attempted"] is False
    with core.db() as db:
        assert sa._used_today(db) == 0
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert review_inbox.act("retry", [jid])["done"] == [jid]


def test_a_sign_in_on_a_page_without_any_entry_is_not_a_possible_submission(prof, spawned, monkeypatch):
    jid = job(1)

    def at(j):
        j["_apply_progress"] = {"submission_attempted": False, "filled": 0, "steps": 0}
        sa.report_stage(j, "form_scan")
        with sa.owner_wait():
            raise Killed
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    assert task(jid)["state"] == "retryable" and "waited for you" in task(jid)["result"]["reason"]


def _filled(j):
    j["_apply_progress"] = {"submission_attempted": False, "filled": 6, "steps": 1}
    sa.report_stage(j, "form_scan")
    with sa.owner_wait():
        raise Killed


def _pressed(j):
    _opened_the_form(j)
    sa.report_stage(j, "form_scan")
    j["_apply_progress"]["submission_attempted"] = True
    sa.report_stage(j, "apply_click")


def _after_the_wait(j):
    j["_apply_progress"] = {"submission_attempted": False, "filled": 0, "steps": 0}
    sa.report_stage(j, "form_scan")
    with sa.owner_wait():
        pass


def test_a_check_on_a_job_boards_own_form_stays_uncertain(prof, spawned, monkeypatch):
    """The board knows the owner's data: he could have sent that form himself while he had the page."""
    jid = job(1)

    def at(j):
        j["_apply_progress"] = {"submission_attempted": False, "filled": 0, "steps": 0, "application_method": "linkedin"}
        sa.report_stage(j, "form_scan")
        with sa.owner_wait():
            raise Killed
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    assert task(jid)["state"] == "needs_review"


@pytest.mark.parametrize("at", [_filled, _pressed, _after_the_wait], ids=["filled_form_with_the_owner", "submit", "form_open_again"])
def test_what_the_owner_or_the_bot_could_have_sent_stays_uncertain(prof, spawned, monkeypatch, at):
    jid = job(1)
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    assert task(jid)["state"] == "needs_review" and task(jid)["job_status"] == "form_unconfirmed"


def test_no_click_when_the_step_after_opening_the_form_cannot_be_stored(prof, spawned, monkeypatch):
    """Else the record would go on saying that nothing was pressed."""
    jid, clicked = job(1), []

    def execute(j, m, d):
        _opened_the_form(j)
        monkeypatch.setattr(sa.durable, "set_stage", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
        sa.report_stage(j, "form_scan")
        clicked.append(1)
    start([jid], prof, spawned, monkeypatch, execute)
    assert not clicked and task(jid)["state"] == "retryable"


# ---------------------------------------------------------------- one message after his answers
REFUSED = {"status": "error", "reason_code": "http_error", "submission_attempted": False, "submission_confirmed": False,
           "reason": 'The site said "This vacancy is no longer taking applications." Nothing was sent.'}


def test_one_message_says_everything(prof, spawned, monkeypatch, told):
    jid = job(1)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: answer(3) or dict(REFUSED))
    assert len(told) == 1
    title, text, extra = told[0]
    assert title == "Stopped after your answers: DevOps Engineer 1" and extra == {"kind": "review", "job_id": jid}
    assert 'The site said: "This vacancy is no longer taking applications."' in text and "Nothing was sent." in text
    assert "Your 3 answers are kept." in text and "You can retry, open it on your phone or skip it." in text
    note = shown(jid)["stopped"]
    assert note["answered"] == 3 and note["sent"] == "no" and note["options"] == ["retry", "open_on_phone", "skip"]
    assert note["site_words"] == "This vacancy is no longer taking applications." and note["answers_kept"] is True


def test_the_words_the_form_filler_hands_over_win(prof, spawned, monkeypatch, told):
    jid = job(1)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: answer() or {
        **REFUSED, "status": "unresolved", "reason_code": "input_required", "reason": "The form was refused.", "site_message": "Pick a street from the list"})
    assert len(told) == 1 and 'The site said: "Pick a street from the list". Nothing was sent. Your answer is kept.' in told[0][1]
    assert review_inbox.items()[0]["stopped"]["site_words"] == "Pick a street from the list"


def test_a_possible_submission_is_never_offered_as_a_retry(prof, spawned, monkeypatch, told):
    jid = job(1)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: answer(2) or {
        "status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "reason": "no confirmation after Submit"})
    text = told[0][1]
    assert "It may have been sent" in text and "retry" not in text and "mark it as sent or mark it as not sent" in text
    assert shown(jid)["stopped"]["sent"] == "maybe" and "retry" not in shown(jid)["stopped"]["options"]


def test_a_job_that_cannot_be_retried_says_why(prof, spawned, monkeypatch, told):
    jid = job(1)

    def execute(j, m, d):
        answer()
        monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
        return dict(REFUSED)
    start([jid], prof, spawned, monkeypatch, execute)
    assert "You can open it on your phone or skip it. It is not tried again by itself: Location is outside" in told[0][1]


def test_an_id_number_is_not_called_kept(prof, spawned, monkeypatch, told):
    jid = job(1)
    monkeypatch.setattr(attention, "_owner_only", lambda r, value="": True)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: answer(2) or dict(REFUSED))
    assert "an ID number is asked again" in told[0][1]


@pytest.mark.parametrize("answered,result", [(0, REFUSED), (2, {"status": "applied", "submission_attempted": True, "submission_confirmed": True})],
                         ids=["he_answered_nothing", "applied"])
def test_no_message_when_there_is_nothing_to_say(prof, spawned, monkeypatch, told, answered, result):
    jid = job(1)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: answer(answered) or dict(result))
    assert not [t for t in told if "Stopped after" in t[0]] and "stopped" not in shown(jid)


def test_a_run_that_died_after_his_answers_says_so_once(prof, spawned, monkeypatch, told):
    jid = job(1)

    def at(j):
        _opened_the_form(j)
        answer(2)
    run_until_killed([jid], prof, spawned, monkeypatch, at)
    sa.reconcile()
    alerts.deliver(prof)
    alerts.deliver(prof)
    assert [t[0] for t in told] == ["Stopped after your answers: DevOps Engineer 1"] and "Nothing was sent" in told[0][1]


# ---------------------------------------------------------------- a retry is promised only when it will happen
def _answered_job(prof):
    import form_qa
    from test_answered_requeue import stop
    stop(fields=("Have you led an on-call rotation?",), attempts=1)
    form_qa.remember("Have you led an on-call rotation?", "Yes", "Acme", location="Pune, India")
    assert sa.requeue_answered_jobs(prof) == [1]
    return 1


def test_an_eligible_job_is_promised_a_retry(prof):
    jid = _answered_job(prof)
    assert task(jid)["result"]["reason"].endswith("It is tried again in the next run.")
    assert shown(jid)["retry"]["automatic"] is True and shown(jid)["display"]["label"] == "Will retry later"


def test_a_job_outside_the_search_preferences_is_not(prof, monkeypatch):
    why = "Location is outside your search preferences."
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: why)
    jid = _answered_job(prof)
    j = shown(jid)
    assert "next run" not in task(jid)["result"]["reason"] and why in task(jid)["result"]["reason"]
    assert j["retry"] == {"automatic": False, "possible": False, "text": f"It is not tried again by itself: {why}"}
    assert j["display"]["label"] == "Not retried by itself" and j["display"]["action"] == "view_reason"


def test_an_old_promise_is_corrected_where_it_is_shown(prof, monkeypatch):
    jid = _answered_job(prof)
    with core.db() as db:
        result = {**task(jid)["result"], "reason": "Your saved answers now cover every question this form asked. It will be retried in the next run."}
        db.execute("UPDATE application_tasks SET result=?", (json.dumps(result),))
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
    assert shown(jid)["application_outcome"]["reason"] == (
        "Your saved answers now cover every question this form asked. It is not tried again by itself: Location is outside your search preferences.")


@pytest.mark.parametrize("change,words", [
    ("UPDATE jobs SET jd_emails='[\"jobs@acme.example\"]'", "asks for an email"),
    ("UPDATE jobs SET status='skip'", "you skipped this job"),
    ("INSERT INTO form_attempts(job_id,at,status,dry) VALUES(1,'2026-01-01','unresolved',0),(1,'2026-01-02','unresolved',0)", "already tried 2 times"),
])
def test_other_true_reasons(prof, change, words):
    jid = _answered_job(prof)
    with core.db() as db:
        db.execute(change)
    assert words in shown(jid)["retry"]["text"] and not shown(jid)["retry"]["automatic"]


def test_a_pause_is_a_wait_not_an_end(prof, monkeypatch):
    jid = job(1)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda name: "HTTP 429")
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES('b',?,'linkedin',(SELECT url FROM jobs),0,'retryable','scored',?,?,?)", (jid, core.now_iso(), core.now_iso(), json.dumps(REFUSED)))
    j = shown(jid)
    assert j["retry"]["automatic"] and j["waiting_for"]["kind"] == "pause" and "cooldown" in j["waiting_for"]["text"]


def test_a_late_answer_promises_nothing_for_a_job_that_is_out(prof, monkeypatch):
    jid = _answered_job(prof)
    row = {"run_id": "r", "job": "DevOps Engineer @ Acme"}
    assert attention._still_unsent(row) is True
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
    assert attention._still_unsent(row) is False and jid


def test_review_offers_no_retry_that_would_be_refused(prof, spawned, monkeypatch):
    jid = job(1)
    start([jid], prof, spawned, monkeypatch, lambda j, m, d: {
        "status": "unresolved", "reason_code": "step_stuck", "submission_attempted": False, "submission_confirmed": False, "reason": "x"})
    assert "retry_blocked_reason" not in review_inbox.items()[0]
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a, **k: "Location is outside your search preferences.")
    item = review_inbox.items()[0]
    assert item["retry_blocked_reason"] == "Location is outside your search preferences." and "retry_after" not in item


# ---------------------------------------------------------------- waiting for what
def test_a_job_that_waits_says_for_what(prof, spawned, monkeypatch):
    ids, seen = [job(n) for n in range(1, 4)], []

    def execute(j, m, d):
        if not seen:
            seen.append([shown(i).get("waiting_for") for i in ids])
            answer(status="open")
            seen.append(shown(ids[0])["waiting_for"])
        return dict(REFUSED)
    start(ids, prof, spawned, monkeypatch, execute)
    first, second, third = seen[0]
    assert first is None and second["kind"] == third["kind"] == "other_job" and second["job_id"] == ids[0]
    assert second["text"] == "Waits until the app is done with DevOps Engineer 1 at Acme 1."
    assert third["text"].endswith("1 more job is before it.")
    assert seen[1]["kind"] == "your_answer" and "on-call rotation" in seen[1]["text"]


@pytest.mark.parametrize("kind,expected", [("login", "your_sign_in"), ("human_check", "your_check"), ("otp", "your_code")])
def test_what_the_owner_must_do_is_named(prof, spawned, monkeypatch, kind, expected):
    jid, seen = job(1), []

    def execute(j, m, d):
        answer(kind=kind, status="open")
        seen.append(shown(jid)["waiting_for"])
        return dict(REFUSED)
    start([jid], prof, spawned, monkeypatch, execute)
    assert seen[0]["kind"] == expected and "Acme" in seen[0]["text"]


def test_a_run_in_the_queue_says_how_many_are_ahead(prof, spawned, monkeypatch):
    jid = job(1)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"queued": True, "state": "queued"})
    sa.enqueue(prof, [jid], False)
    with core.db() as db:
        for rid in ("run-0", RUN):
            db.execute("INSERT INTO run_queue(id,kind) VALUES(?,'applications-selected')", (rid,))
    assert shown(jid)["waiting_for"] == {"kind": "queue", "position": 2, "text": "Waits for a free browser. 1 other run is ahead of it."}


# ---------------------------------------------------------------- Naukri does not open for the server
def naukri(n):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('naukri',?,?,?,'Pune, India','scored',80,'[]')",
                          (f"https://www.naukri.com/job-listings-engineer-acme-{n}00123", f"Engineer {n}", f"Acme {n}")).lastrowid


def test_a_blocked_naukri_job_is_on_the_phone_list_at_once(prof, spawned, monkeypatch, told):
    monkeypatch.setattr(sa, "NAUKRI_OPEN_LIMIT_SEC", 0.4)
    ids, opened, began = [naukri(n) for n in range(1, 4)], [], time.monotonic()

    def execute(j, m, d):
        opened.append(j["id"])
        sa.report_stage(j, "navigation")
        while time.monotonic() - began < 30:
            time.sleep(0.02)
    start(ids, prof, spawned, monkeypatch, execute)
    assert time.monotonic() - began < 15 and opened == ids[:1]
    items = {i["job_id"]: i for i in review_inbox.items()}
    assert set(items) == set(ids) and all(i["need"] == "company_site" and i["handoff_url"] for i in items.values())
    assert all(naukri_routes.posting_url(i["handoff_url"]) and task(i["job_id"])["result"]["submission_attempted"] is False for i in items.values())


def test_a_naukri_form_that_opened_keeps_its_full_time(prof, spawned, monkeypatch):
    monkeypatch.setattr(sa, "NAUKRI_OPEN_LIMIT_SEC", 0.5)
    jid, left = naukri(1), []

    def execute(j, m, d):
        sa.report_stage(j, "navigation")
        sa.report_stage(j, "form_scan")
        left.append(sa.job_time_left())
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            time.sleep(0.02)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}
    start([jid], prof, spawned, monkeypatch, execute)
    assert task(jid)["state"] == "applied" and 140 < left[0] <= 150
