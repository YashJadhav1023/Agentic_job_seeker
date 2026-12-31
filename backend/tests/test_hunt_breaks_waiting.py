"""Break points while the bot waits for the owner, and when clocks, services or files misbehave. Invented people only."""
import json
import threading
import time

import pytest

import attention
import core
import durable
import form_qa
import scheduler
import selected_apply as sa
import services
from flow_world import _undo, job, prof, pushes, spawned, task, world  # noqa: F401


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    monkeypatch.setattr(core, "load_profile", lambda: {"human_help": {"enabled": True, "wait_minutes": 15}})


def _ticket(age=0.0):
    with attention._db() as c:
        return c.execute("INSERT INTO attention_queue(run_id,heartbeat) VALUES('',?)", (time.time() - age,)).lastrowid


# ---------------------------------------------------------------- clocks
def test_a_clock_correction_does_not_close_the_question_the_owner_is_answering(quiet, monkeypatch):
    """The server's clock is set two minutes forward (after a pause of the machine): the worker that asks is alive."""
    first = _ticket()
    rid = attention.request("question", "Acme", "https://acme.example/1", "Notice period?")
    with attention._db() as c:
        c.execute("UPDATE attention_queue SET rid=? WHERE id=?", (rid, first))
    second, real = _ticket(), time.time
    monkeypatch.setattr(attention.time, "time", lambda: real() + 120)
    attention._poll_turn(second, 0)
    assert attention.get(rid)["status"] == "open"


def test_a_clock_set_back_does_not_let_a_dead_worker_block_all_questions(quiet, monkeypatch):
    _ticket()  # its worker dies right after this
    real = time.time
    monkeypatch.setattr(attention.time, "time", lambda: real() - 3600)
    mine = _ticket(age=0)
    monkeypatch.setattr(attention.time, "time", lambda: real() - 3600 + 200)  # more than QUEUE_STALE_SEC later
    assert attention._poll_turn(mine, 0) == "go"


# ---------------------------------------------------------------- answers
def test_a_dead_worker_does_not_block_the_next_form(quiet):
    _ticket(age=attention.QUEUE_STALE_SEC + 5)
    assert attention._poll_turn(_ticket(), 0) == "go"


@pytest.mark.parametrize("value", ["Ja, gerne \U0001F44D", "\u0939\u093e\u0901", "\u662f\u7684", "a" * 1000], ids=["emoji", "hindi", "chinese", "1000"])
def test_any_script_reaches_the_form_unchanged(quiet, value):
    rid = attention.request("question", "Acme", "https://acme.example/1", "Anything else?")
    assert attention.answer_or_remember(rid, value)["closed"] and attention.wait_value(rid, sleep=lambda s: None) == value


def test_a_longer_answer_is_refused_not_cut(quiet):
    """A form can allow far more than 1000 characters (motivation, cover letter)."""
    text = "I build platforms. " * 80 + "END"
    rid = attention.request("question", "Acme", "https://acme.example/1", "Why do you want to work here?")
    import review_inbox
    try:
        review_inbox.answer_live(rid, text)  # the app's question list, which sets no limit of its own
    except ValueError:
        return
    assert attention.wait_value(rid, sleep=lambda s: None) == text


def test_an_answer_in_the_last_second_is_not_lost(quiet, monkeypatch):
    with attention.question_meta("Notice period?"):
        rid = attention.request("question", "Acme", "https://acme.example/1", "Notice period?")
    with attention._db() as c:
        c.execute("UPDATE attention SET expires=? WHERE id=?", (time.time() - 1, rid))
    assert attention.answer_or_remember(rid, "30 days")["saved_for_next_time"]


def test_two_phones_answer_at_the_same_moment(quiet):
    rid = attention.request("question", "Acme", "https://acme.example/1", "Notice period?")
    out = []
    ts = [threading.Thread(target=lambda v=v: out.append((v, attention.answer_or_remember(rid, v)["closed"]))) for v in ("30 days", "60 days")]
    [t.start() for t in ts], [t.join() for t in ts]
    won = [v for v, ok in out if ok]
    assert len(won) == 1 and attention.wait_value(rid, sleep=lambda s: None) == won[0]


def test_the_question_list_does_not_open_the_database_once_per_question(quiet, monkeypatch):
    """13 ms per question on the laptop: 500 open questions took 6 s, 2000 took 28 s; the app gives up after 30 s."""
    form_qa.record_unanswered("Question number 0 about your work?", [], company="Acme")
    with form_qa._db() as c:
        row = dict(c.execute("SELECT * FROM form_qa").fetchone())
        for i in range(1, 100):
            new = {k: (v.replace("0", str(i)) if k in ("key", "question", "qkey") and v else v) for k, v in row.items() if k != "id"}
            c.execute(f"INSERT INTO form_qa({','.join(new)}) VALUES({','.join('?' * len(new))})", tuple(new.values()))
    opened, real = [], core.db
    monkeypatch.setattr(core, "db", lambda: opened.append(1) or real())
    assert len(form_qa.pending()) == 100 and len(opened) < 20


# ---------------------------------------------------------------- database and disk
def test_a_full_disk_before_the_press_sends_nothing(prof, spawned, monkeypatch):
    import sqlite3
    jid = job(1)
    sa.enqueue(prof, [jid], False)
    batch, real, pressed = json.loads(spawned[-1]["argv"][2])["task_id"], durable.set_stage, []

    def full(tid, stage, **k):
        if stage == "form_scan":
            raise sqlite3.OperationalError("database or disk is full")
        return real(tid, stage, **k)
    monkeypatch.setattr(durable, "set_stage", full)

    def fill(j, method, dry):
        sa.report_stage(j, "navigation")
        sa.report_stage(j, "form_scan")
        pressed.append(1)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}
    sa.run(batch, profile=prof, execute=fill, emit=lambda *a, **k: None)
    assert not pressed and task(jid)["state"] == "retryable"


def test_a_damaged_task_row_does_not_stop_the_others_from_continuing(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, ids, False)
    with core.db() as db:
        db.execute("UPDATE application_tasks SET stage='{broken' WHERE job_id=?", (ids[0],))
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "failed"})
    assert ids[1] in sa.continue_selected(prof)["continued"]


def test_no_result_of_the_disk_check_is_no_alarm(world, pushes, monkeypatch):
    monkeypatch.setattr(services, "disk_free_mb", lambda: None)
    services.check_disk({})
    assert not pushes
