"""A selection compares its jobs with the history before it locks the database, and stays as strict as before."""
import json
import sqlite3
import threading
import time

import pytest

import autopilot
import core
import selected_apply as sa
from test_r9_dupes import add_job, add_task
from test_selected_apply import candidate, tasks  # noqa: F401 - pytest fixture

PLACE = "Pune, Maharashtra, India"
SENT = {"status": "unconfirmed", "submission_attempted": True}
UNSENT = {"status": "unresolved", "submission_attempted": False}


def linkedin(n):
    return f"https://www.linkedin.com/jobs/view/{4000000000 + n}"


def greenhouse(n, host="boards.greenhouse.io"):
    return f"https://{host}/acme/jobs/{5000000 + n}"


@pytest.fixture
def roomy(candidate):  # noqa: F811
    candidate["limits"].update(max_applies_per_day_total=None, max_applies_per_run_per_platform=None)
    candidate["autopilot"].update(career_apply_max_per_run=1000, career_apply_max_per_day=None)
    return candidate


def once_prepared(monkeypatch, action):
    """Run `action` after the comparison with the history and before the lock, where another process could write."""
    real = sa._used_today

    def used(db, **kw):
        action()
        return real(db, **kw)
    monkeypatch.setattr(sa, "_used_today", used)


def old_answers(job_id, dry=False):
    """The checks without the prepared rows: every one of them reads the whole history."""
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        return sa.job_ineligible_reason(db, job, sa.route(job), autopilot.cfg(core.load_profile()), dry, profile=core.load_profile())


# What another process may write while the selection is prepared. Each one must still block the job.
def _other_listing(state, result):
    return lambda: add_task(add_job(linkedin(2), company="Other", title="Other", apply_url=greenhouse(1, "job-boards.greenhouse.io")),
                            state, result, method="career", target=greenhouse(1, "job-boards.greenhouse.io"))


def _old_attempt_learned_the_address(job_id):
    def write():
        with core.db() as db:  # same row, same time stamp: only the result says more
            db.execute("UPDATE application_tasks SET result=? WHERE job_id=?",
                       (json.dumps({**SENT, "external_url": greenhouse(1)}), job_id))
    return write


@pytest.mark.parametrize("change", ["applied elsewhere", "maybe sent elsewhere", "queued elsewhere", "same vacancy by name",
                                    "ledger", "own status", "old attempt changed", "closed"])
def test_what_changes_while_the_selection_is_prepared_still_blocks(roomy, monkeypatch, change):
    jid = add_job(greenhouse(1), source="career", title="DevOps Engineer", company="Acme", location=PLACE)
    old = add_job(linkedin(3), company="Third", title="Third")
    add_task(old, "failed", UNSENT)
    other = add_job(linkedin(4), title="DevOps Engineer", company="Acme", location=PLACE)

    def status(value, job):
        def write():
            with core.db() as db:
                db.execute("UPDATE jobs SET status=? WHERE id=?", (value, job))
        return write

    def ledger():
        with core.db() as db:
            db.execute("INSERT INTO applications(platform,url,status,at) VALUES('career',?,'applied','2020-01-01T00:00:00+00:00')", (greenhouse(1),))
    once_prepared(monkeypatch, {
        "applied elsewhere": _other_listing("applied", {"status": "applied"}),
        "maybe sent elsewhere": _other_listing("form_unconfirmed", SENT),
        "queued elsewhere": _other_listing("queued", {}),
        "same vacancy by name": status("applied", other),
        "ledger": ledger,
        "own status": status("applied", jid),
        "old attempt changed": _old_attempt_learned_the_address(old),
        "closed": status("closed", jid),
    }[change])
    before = len(tasks())
    out = sa.enqueue(roomy, [jid], False)
    assert "error" in out and out["skipped"][0]["job_id"] == jid, out
    assert not [t for t in tasks()[before:] if t["job_id"] == jid]
    assert old_answers(jid)[0] == out["skipped"][0]["reason"]


def test_stop_and_skip_win_while_the_selection_is_prepared(roomy, monkeypatch):
    skipped, wanted = add_job(linkedin(1), company="A"), add_job(linkedin(2), company="B")

    def skip():
        with core.db() as db:
            db.execute("UPDATE jobs SET status='skip' WHERE id=?", (skipped,))
    once_prepared(monkeypatch, skip)
    out = sa.enqueue(roomy, [skipped, wanted], False)
    assert [r["job_id"] for r in out["routes"]] == [wanted] and [s["job_id"] for s in out["skipped"]] == [skipped]
    third = add_job(linkedin(3), company="C")
    once_prepared(monkeypatch, lambda: monkeypatch.setattr(autopilot, "stopped", lambda: True))
    assert "paused" in sa.enqueue(roomy, [third], False)["error"]
    assert [t["job_id"] for t in tasks()] == [wanted]


def test_the_owner_may_still_choose_a_job_he_skipped_earlier(roomy):
    jid = add_job(linkedin(1), status="skip")
    assert sa.enqueue(roomy, [jid], False)["jobs"] == 1


def test_copies_inside_one_selection_are_queued_once(roomy):
    ids = [add_job(linkedin(1), title="SRE", company="Acme", location=PLACE),
           add_job("https://www.naukri.com/job-listings-sre-acme-1", title="SRE", company="ACME", location="Pune"),
           add_job(greenhouse(9), title="Reliability", company="Acme Inc"),
           add_job(linkedin(5), title="Other name", company="Board", apply_url=greenhouse(9, "job-boards.greenhouse.io"))]
    out = sa.enqueue(roomy, ids, False)
    assert [r["job_id"] for r in out["routes"]] == [ids[0], ids[2]]
    assert [(s["job_id"], s["blocking_job_id"]) for s in out["skipped"] if "blocking_job_id" in s] == [(ids[1], ids[0])]
    assert len(tasks()) == 2


def test_the_prepared_rows_give_the_same_answer_as_the_whole_history(roomy):
    """Every kind of record against every kind of job, with and without the prepared rows."""
    states = [("applied", {"status": "applied"}), ("already_applied", {}), ("form_unconfirmed", SENT), ("needs_review", {}),
              ("needs_review", UNSENT), ("failed", UNSENT), ("failed", {"submission_attempted": True}), ("queued", {}),
              ("running", {}), ("reviewed_not_submitted", SENT), ("cancelled", {"external_url": greenhouse(300), **SENT})]
    for n, (state, result) in enumerate(states):
        for dry in (0, 1):
            k = n * 2 + dry
            add_task(add_job(linkedin(k), title=f"Role {k}", company="Acme", location=PLACE, apply_url=greenhouse(k)), state, result,
                     dry=dry, method="career", target=greenhouse(k))
    for k, status in enumerate(("applied", "form_unconfirmed", "form_submitted", "closed", "skip"), 100):
        add_job(linkedin(k), title=f"Role {k}", company="Acme", location=PLACE, status=status)
    with core.db() as db:
        for k, status in enumerate(("applied", "already_applied", "unconfirmed", "error"), 200):
            db.execute("INSERT INTO applications(platform,url,status,at) VALUES('career',?,?,'2020-01-01T00:00:00+00:00')", (greenhouse(k), status))
    fresh = []
    for k in [*range(22), *range(100, 105), *range(200, 204), 300, 400]:
        fresh.append(add_job(linkedin(1000 + k), title=f"Role {k}", company="ACME", location="Pune"))              # by name
        fresh.append(add_job(linkedin(2000 + k), title="Else", company=f"B{k}", apply_url=greenhouse(k, "job-boards.greenhouse.io")))  # by address
        fresh.append(add_job(f"https://careers.example.com/{k}?gh_jid={5000000 + k}", title="Else", company=f"C{k}"))
    blocked = 0
    with core.db() as db:
        near = sa._Near(db)
        assert near.refresh(db) == 0  # nothing changed, so nothing is worked out again
        for row in db.execute("SELECT * FROM jobs").fetchall():
            job = dict(row)
            chosen = sa.route(job)
            for dry in (False, True):
                args = (db, job, chosen, autopilot.cfg(roomy), dry)
                full = sa.job_ineligible_reason(*args, profile=roomy)
                assert sa.job_ineligible_reason(*args, profile=roomy, near=near) == full, job
                blocked += bool(full[0]) and job["id"] in fresh
    assert 40 < blocked < 2 * len(fresh)  # the list holds both kinds


def test_two_selections_at_the_same_moment_queue_every_vacancy_once(roomy):
    """The same jobs, and copies of them on another board, chosen on two devices at once."""
    left = [add_job(linkedin(n), title=f"Role {n}", company="Acme", location=PLACE) for n in range(20)]
    left += [add_job(greenhouse(n), title=f"G {n}", company="Beta") for n in range(20)]
    right = left[:10] + [add_job(f"https://www.naukri.com/job-listings-role-{n}", title=f"Role {n}", company="ACME", location="Pune")
                         for n in range(10, 20)]
    right += left[20:30] + [add_job(linkedin(500 + n), title=f"Other name {n}", company="Board",
                                    apply_url=greenhouse(n, "job-boards.greenhouse.io")) for n in range(10, 20)]
    real, together, out = sa._used_today, threading.Barrier(2, timeout=60), {}

    def used(db, **kw):  # both have compared everything and neither has locked
        together.wait()
        return real(db, **kw)
    sa._used_today = used
    try:
        threads = [threading.Thread(target=lambda k=k, ids=ids: out.update({k: sa.enqueue(roomy, ids, False)}))
                   for k, ids in (("left", left), ("right", right))]
        [t.start() for t in threads]
        [t.join(120) for t in threads]
    finally:
        sa._used_today = real
    assert set(out) == {"left", "right"}
    assert len(tasks()) == 40
    vacancies = {}
    with core.db() as db:
        for r in db.execute("SELECT j.* FROM application_tasks t JOIN jobs j ON j.id=t.job_id"):
            number = sa.requisition(r["apply_url"] or r["url"])
            vacancies.setdefault(number or r["title"], []).append(r["id"])
    assert len(vacancies) == 40, {k: v for k, v in vacancies.items() if len(v) > 1}
    assert sorted(o.get("jobs", 0) for o in out.values()) == [0, 40]


def test_the_lock_is_short_with_a_long_history(roomy, monkeypatch):
    now = "2026-01-01T00:00:00+00:00"
    with core.db() as db:
        for n in range(3000):
            applied = n % 5 == 0
            url = greenhouse(n)
            jid = db.execute("INSERT INTO jobs(source,url,title,company,location,description,status,score) VALUES('x',?,?,?,?,?,?,80)",
                             (url, "DevOps Engineer", f"Company {n}", PLACE, "text " * 300, "applied" if applied else "scored")).lastrowid
            db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                       "VALUES(?,?,'career',?,0,?,'scored',?,?,?)", (f"b{n}", jid, url, "applied" if applied else "failed", now, now,
                                                                      json.dumps({"submission_attempted": applied, "reason": "x" * 1000})))
    ids = [add_job(linkedin(n), title="DevOps Engineer", company=f"New {n}", location=PLACE) for n in range(100)]
    locks, real = [], core.db

    def db():
        c, began = real(), []

        def trace(sql):
            if sql.startswith("BEGIN IMMEDIATE"):
                began.append(time.thread_time())
            elif began and sql.startswith(("COMMIT", "ROLLBACK")):
                locks.append(time.thread_time() - began.pop())
        c.set_trace_callback(trace)
        return c
    monkeypatch.setattr(core, "db", db)
    assert sa.enqueue(roomy, ids, False)["jobs"] == 100
    assert locks and max(locks) < 3, locks  # processor time, so a busy machine does not decide; 15 s before


def test_a_cooldown_lookup_uses_the_index():
    with core.db() as db:
        plan = " ".join(r[3] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT result FROM application_tasks WHERE target_url=? AND method=? AND dry_run=? "
            "AND state IN ('failed','closed') ORDER BY id DESC LIMIT 1", ("u", "career", 0)))
    assert "application_task_target" in plan and isinstance(db, sqlite3.Connection)
