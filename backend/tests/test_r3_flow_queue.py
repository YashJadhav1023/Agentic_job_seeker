"""Round 3, hunter apply-flow: many jobs in one run, limits, a browser that dies, and "I submitted" on the phone. No browser is
started and no site is contacted. Every employer is invented."""
import json

import pytest

import copilot
import core
import review_inbox
import selected_apply as sa
from flow_world import _undo, prof, spawned  # noqa: F401

NOT_SENT = {"submission_attempted": False, "submission_confirmed": False}
SENT = {"status": "applied", "reason": "confirmed", "submission_attempted": True, "submission_confirmed": True, "evidence": "Thank you"}


def board(n):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('linkedin',?,?,?,'Pune, India','scored',80,'[]')",
                          (f"https://www.linkedin.com/jobs/view/77001{n:03d}", f"Platform Engineer {n}", f"Ostrel{n}")).lastrowid


def employer(n, score=80):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES('career',?,?,?,'Pune, India','scored',?,'[]')",
                          (f"https://careers.ostrel{n}.com/jobs/{4000 + n}/platform-engineer", f"Platform Engineer {n}", f"Ostrel{n}", score)).lastrowid


def last(jid):
    with core.db() as db:
        r = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,)).fetchone())
        r["job_status"] = db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    return {**r, "result": json.loads(r["result"] or "{}")}


def live(monkeypatch):
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})


def run_all(prof, spawned, execute, since=0):  # noqa: F811
    for call in spawned[since:]:
        sa.run(json.loads(call["argv"][2])["task_id"], profile=prof, execute=execute, emit=lambda *a, **k: None)


def over(monkeypatch):
    """The run ended: nothing is alive any more."""
    monkeypatch.undo_status()
    sa.reconcile()


def another_run_applied(n):
    with core.db() as db:
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career','Other','Other Co','',?,'applied',?)",
                   (f"https://careers.other.example/{n}", core.now_iso()))


def tomorrow():
    """The day's applications are yesterday's now, and every pause of the continuation is over."""
    with core.db() as db:
        db.execute("UPDATE applications SET at=datetime('now','-2 day')")
        db.execute("DELETE FROM kv WHERE key='continue_selected:after'")


# ---------------------------------------------------------------- jobs he chose that a run put aside without opening them
def _put_aside(prof, spawned, monkeypatch, jobs, execute):  # noqa: F811
    live(monkeypatch)
    started = sa.enqueue(prof, jobs, False, by_owner=True)
    assert started["jobs"] == len(jobs), started
    run_all(prof, spawned, execute)
    over(monkeypatch)
    return last(jobs[-1])


def test_the_days_limit_is_reached_inside_the_run_and_the_chosen_job_goes_on_tomorrow(prof, spawned, monkeypatch):  # noqa: F811
    prof["limits"]["max_applies_per_day_total"] = 2
    jobs = [board(1), board(2)]

    def execute(job, method, dry):
        another_run_applied(1), another_run_applied(2)
        return {"status": "error", "reason": "the page did not open", **NOT_SENT}
    left = _put_aside(prof, spawned, monkeypatch, jobs, execute)
    assert left["state"] == "cancelled" and "cap" in left["result"]["reason"], left
    tomorrow()
    live(monkeypatch)
    assert jobs[1] in (sa.continue_selected(prof).get("continued") or []), last(jobs[1])


def test_the_board_pauses_inside_the_run_and_the_chosen_job_goes_on_after_the_pause(prof, spawned, monkeypatch):  # noqa: F811
    jobs = [board(1), board(2)]

    def execute(job, method, dry):
        return {"status": "error", "reason_code": "rate_limited", "reason": "Too many requests. Try again later.", **NOT_SENT}
    left = _put_aside(prof, spawned, monkeypatch, jobs, execute)
    assert left["state"] == "cancelled" and left["result"]["reason"] == "Platform on cooldown", left
    with core.db() as db:
        db.execute("UPDATE platform_state SET blocked_until='2020-01-01T00:00:00'")
    live(monkeypatch)
    assert jobs[1] in (sa.continue_selected(prof).get("continued") or []), last(jobs[1])


def test_the_browser_does_not_start_and_the_job_that_stays_in_line_is_in_line(prof, spawned, monkeypatch):  # noqa: F811
    """The owner reads "it stays in line for the next run"."""
    jobs = [board(1), board(2), board(3)]

    def execute(job, method, dry):
        return {"status": "error", "reason_code": "browser_start_failed", "reason": "The browser could not start.", "filled": 0, **NOT_SENT}
    left = _put_aside(prof, spawned, monkeypatch, jobs, execute)
    assert "stays in line for the next run" in left["result"]["reason"], left
    live(monkeypatch)
    assert jobs[2] in (sa.continue_selected(prof).get("continued") or []), last(jobs[2])


def test_control_a_run_that_died_goes_on(prof, spawned, monkeypatch):  # noqa: F811
    jobs = [board(1), board(2)]
    live(monkeypatch)
    assert sa.enqueue(prof, jobs, False, by_owner=True)["jobs"] == 2
    over(monkeypatch)
    live(monkeypatch)
    assert sorted(sa.continue_selected(prof).get("continued") or []) == jobs


def test_more_jobs_than_one_run_takes_are_kept_for_the_next_run(prof, spawned, monkeypatch):  # noqa: F811
    """He marks 12 employer jobs and presses Apply once; one run takes 10."""
    jobs = [employer(n) for n in range(1, 13)]
    live(monkeypatch)
    started = sa.enqueue(prof, jobs, False, by_owner=True)
    assert started["jobs"] == 10, started
    left = [s["job_id"] for s in started["skipped"]]
    run_all(prof, spawned, lambda j, m, d: dict(SENT))
    over(monkeypatch)
    live(monkeypatch)
    assert sorted(sa.continue_selected(prof).get("continued") or []) == sorted(left), started["skipped"]


# ---------------------------------------------------------------- a browser that dies
class _Ctx:
    def __init__(self):
        self.dead, self.pages = False, []

    def __getattr__(self, name):
        def act(*a, **k):
            if self.dead and name not in ("close", "on", "remove_listener"):
                raise RuntimeError("Target page, context or browser has been closed")
            return []
        return act


class _Playwright:
    def __init__(self):
        self.made, self.chromium = [], self

    def start(self):
        return self

    def stop(self):
        pass

    def launch_persistent_context(self, *a, **k):
        self.made.append(_Ctx())
        return self.made[-1]


@pytest.mark.parametrize("dies_in", [1, 2])
def test_the_browser_dies_in_one_job_and_the_next_ones_are_still_sent(prof, spawned, monkeypatch, tmp_path, dies_in):  # noqa: F811
    """Chromium runs out of memory on one heavy page. Every later job must get a fresh browser."""
    import browser_runtime
    import career_apply
    import playwright.sync_api
    machine, done = _Playwright(), []
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: machine)
    monkeypatch.setattr(browser_runtime, "executable", lambda p: "chromium")
    monkeypatch.setattr(sa, "executor_profile_dir", lambda method, lane="": tmp_path / "browser" / (lane or method))
    monkeypatch.setattr("ats_preflight.check", lambda url: {"state": "unknown"})
    monkeypatch.setattr("composer.resume_text", lambda path: "Platform Engineer")
    monkeypatch.setattr(career_apply, "facts", lambda p, t: {})
    monkeypatch.setattr(career_apply, "tailored_cover", lambda F, j: "")
    monkeypatch.setattr(career_apply, "make_asker", lambda F, j: None)
    monkeypatch.setattr(career_apply, "make_human", lambda p, j: None)
    monkeypatch.setattr(career_apply, "make_account", lambda p, F, j: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda p, j: None)

    def apply_one(ctx, job, *a, **k):  # like the real one: it never raises, a dead browser becomes an error result
        job["_emit_stage"]("navigation")
        done.append(job["id"])
        if len(done) == dies_in:
            ctx.dead = True
        try:
            ctx.new_page()
        except RuntimeError as exc:
            return {"status": "error", "reason": str(exc), "filled": 0, **NOT_SENT}
        return dict(SENT)
    monkeypatch.setattr(career_apply, "apply_one", apply_one)
    prof["limits"]["delay_between_jobs_sec"] = 0
    live(monkeypatch)
    jobs = [employer(n) for n in range(1, 11)]
    sa.enqueue(prof, jobs, False)
    first = json.loads(spawned[0]["argv"][2])["task_id"]  # one lane holds four of them
    sa.run(first, profile=prof, emit=lambda *a, **k: None)
    with core.db() as db:
        states = [r[0] for r in db.execute("SELECT state FROM application_tasks WHERE batch_id=? ORDER BY id", (first,))]
    assert len(states) == 4, states
    assert states.count("applied") == 3, (states, f"browsers started: {len(machine.made)}")


# ---------------------------------------------------------------- "I submitted" on the phone
def test_he_sent_it_on_the_phone_while_the_same_job_waits_in_line(prof, spawned, monkeypatch):  # noqa: F811
    """He pressed Apply for ten jobs, opens the ninth himself and sends it there. The server must not send it again."""
    jid = board(1)
    live(monkeypatch)
    sa.enqueue(prof, [jid], False, by_owner=True)
    try:
        said = copilot.mark_submitted(jid)
    except ValueError as exc:
        said = {"refused": str(exc)}
    opened = []
    run_all(prof, spawned, lambda j, m, d: opened.append(j["id"]) or dict(SENT))
    assert not opened, f"he sent it himself and the server applied again; the phone was told: {said}"


def test_control_mark_applied_in_review_takes_the_waiting_job_out_of_line(prof, spawned, monkeypatch):  # noqa: F811
    jid, opened = board(1), []
    live(monkeypatch)
    sa.enqueue(prof, [jid], False, by_owner=True)
    review_inbox.act("mark_applied", [jid])
    run_all(prof, spawned, lambda j, m, d: opened.append(j["id"]) or dict(SENT))
    assert not opened and last(jid)["job_status"] == "applied", last(jid)


def test_he_sent_it_on_the_phone_while_the_server_fills_the_same_form(prof, spawned, monkeypatch):  # noqa: F811
    """The server is still filling (nothing was pressed): his word must stop it before Submit."""
    jid, stopped = board(1), []
    live(monkeypatch)
    sa.enqueue(prof, [jid], False, by_owner=True)

    def execute(job, method, dry):
        job["_emit_stage"]("filling")
        try:
            copilot.mark_submitted(jid)
        except ValueError as exc:
            stopped.append(str(exc))
        job["_emit_stage"]("confirmation")  # his decisions are read here, right before Submit is pressed
        stopped.append("SUBMIT PRESSED")
        return dict(SENT)
    run_all(prof, spawned, execute)
    assert "SUBMIT PRESSED" not in stopped, stopped


def test_control_he_says_it_twice(prof, spawned):  # noqa: F811
    jid = board(1)
    assert copilot.mark_submitted(jid)["state"] == "form_unconfirmed"
    assert copilot.mark_submitted(jid)["ok"] is True
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM application_tasks WHERE job_id=?", (jid,)).fetchone()[0] == 1


# ---------------------------------------------------------------- limits and settings
@pytest.mark.parametrize("value", [[2, 6], "8", None, "", "soon", -4])
def test_control_a_pause_between_jobs_in_any_shape_never_ends_the_run(prof, value):  # noqa: F811
    import profile_settings
    prof["limits"]["delay_between_jobs_sec"] = value
    assert int(sa.run_timeout_sec(profile_settings.effective(prof), [{"application_method": "career"}])) >= 2700


@pytest.mark.parametrize("city,country,zone", [("San Jose", "United States", "America/Los_Angeles"), ("Pune", "India", "Asia/Kolkata"), ("Auckland", "New Zealand", "Pacific/Auckland")])
def test_the_day_of_the_limits_is_the_owners_day(monkeypatch, city, country, zone):
    """A new user does not live where the server stands: his day's limit must start again at his own midnight. The server's image
    fixes one time zone for everybody (backend/Dockerfile: TZ)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"location": {"city": city, "country": country}}})
    start = datetime.fromisoformat(core.start_of_today_iso()).astimezone(ZoneInfo(zone))
    assert (start.hour, start.minute) == (0, 0), f"his day starts at {start:%H:%M} his time"
