"""One owner question at a time across workers sharing a DB (attention.ask_value(kind="question")).

Threads stand in for worker processes: every DB call opens its own SQLite connection and all queue state is in the DB.
"""
import threading
import time

import pytest

import attention
import core

_threads: list = []
_shutdown = threading.Event()


class Cancelled(BaseException):
    pass


@pytest.fixture(autouse=True)
def queue_db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "queue.db")
    monkeypatch.setattr(core, "RUNS", tmp_path)  # image cleanup must not touch real files
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    monkeypatch.delenv("JOBHUB_RUN_ID", raising=False)
    attention.pending()  # create the schema before threads start
    _shutdown.clear()
    yield
    _shutdown.set()  # no thread may outlive the temporary DB_PATH
    for t in _threads:
        t.join(10)
    _threads.clear()


def profile(**settings):
    base = {"enabled": True, "wait_minutes": 1, "question_grace_seconds": 0, "question_queue_seconds": 30}
    return {"human_help": {**base, **settings}}


def nap(_seconds):
    time.sleep(0.02)


class Asker(threading.Thread):
    def __init__(self, reason, settings=None, kind="question", stop=None, cancel=None, **kwargs):
        super().__init__(daemon=True)
        self.reason, self.kind, self.kwargs = reason, kind, kwargs
        self.settings = settings or profile()
        self.stop_event = stop or threading.Event()
        self.cancel = cancel or threading.Event()
        self.result = self.error = None
        _threads.append(self)
        self.start()

    def _sleep(self, seconds):
        if self.cancel.is_set():
            raise Cancelled()
        nap(seconds)

    def run(self):
        try:
            self.result = attention.ask_value(
                self.kind, "site", "https://example.test", self.reason, profile=self.settings, sleep=self._sleep,
                stop=lambda: self.stop_event.is_set() or _shutdown.is_set(), **self.kwargs)
        except BaseException as e:  # noqa: BLE001 - handed to the test
            self.error = e

    def finish(self):
        self.join(15)
        assert not self.is_alive()
        return self.result


def until(check, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition not met in time")


def shown(reason):
    """Wait until `reason` is on screen, and check it is the only open question."""
    def find():
        rows = [r for r in attention.pending() if r["kind"] == "question"]
        assert len(rows) <= 1, "two questions open at once"
        return rows[0] if rows and rows[0]["reason"] == reason else None
    return until(find)


def tickets():
    with attention._db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM attention_queue ORDER BY id")]


def queued(count):
    until(lambda: len(tickets()) == count)


def test_fifo_and_nothing_exists_before_a_turn(monkeypatch):
    notified = []
    monkeypatch.setenv("JOBHUB_API_TOKEN", "x" * 32)
    monkeypatch.setattr(attention, "_notify", lambda rid, p=None: notified.append(rid))
    a = Asker("A")
    first = shown("A")
    b = Asker("B")
    queued(2)
    c = Asker("C")
    queued(3)
    time.sleep(0.2)
    assert attention.history()["total"] == 1  # no row, so no expiry clock, for B or C
    assert notified == [first["id"]]

    answered = time.time()
    assert attention.answer(first["id"], "a")
    second = shown("B")
    assert second["created"] >= answered
    assert second["expires"] - second["created"] == pytest.approx(60)
    assert attention.answer(second["id"], "b")
    third = shown("C")
    assert attention.answer(third["id"], "c")

    assert [a.finish(), b.finish(), c.finish()] == ["a", "b", "c"]
    assert notified == [first["id"], second["id"], third["id"]]
    assert tickets() == []


def test_simultaneous_start_never_opens_two():
    askers = {name: Asker(name) for name in "ABCDE"}
    seen = set()

    def answer_next():
        rows = attention.pending()
        assert len(rows) <= 1, "two questions open at once"
        if rows and attention.answer(rows[0]["id"], rows[0]["reason"].lower()):
            seen.add(rows[0]["reason"])
        return len(seen) == len(askers)

    until(answer_next, timeout=20)
    assert {name: t.finish() for name, t in askers.items()} == {name: name.lower() for name in askers}
    assert attention.history()["total"] == 5


@pytest.mark.parametrize("settings, grace", [
    ({"human_help": {"enabled": True, "wait_minutes": 1}}, 3.0),
    (profile(question_grace_seconds=0.5), 0.5),
])
def test_grace_between_answer_and_next_question(settings, grace):
    a = Asker("A", settings)
    first = shown("A")
    b = Asker("B", settings)
    queued(2)
    answered = time.time()
    attention.answer(first["id"], "a")
    second = shown("B")
    assert second["created"] - answered >= grace
    attention.answer(second["id"], "b")
    assert [a.finish(), b.finish()] == ["a", "b"]


def test_skip_releases_the_next_question():
    a = Asker("A")
    first = shown("A")
    b = Asker("B")
    queued(2)
    attention.resolve(first["id"], "skipped")
    second = shown("B")
    assert a.finish() is None
    attention.answer(second["id"], "b")
    assert b.finish() == "b"


@pytest.mark.parametrize("victim", ["shown", "queued"])
def test_cancellation_releases_the_ticket(victim):
    a = Asker("A")
    first = shown("A")
    b = Asker("B")
    queued(2)
    target = a if victim == "shown" else b
    target.cancel.set()
    target.finish()
    assert isinstance(target.error, Cancelled)
    queued(1)
    if victim == "shown":
        assert attention.get(first["id"])["status"] == "expired"
        second = shown("B")
        attention.answer(second["id"], "b")
        assert b.finish() == "b"
    else:
        assert attention.history()["total"] == 1
        attention.answer(first["id"], "a")
        assert a.finish() == "a"


def test_error_after_the_row_is_created_leaves_nothing_open(monkeypatch):
    def fail(rid, data):
        raise OSError("disk full")

    monkeypatch.setattr(attention, "save_image", fail)
    with pytest.raises(OSError):
        attention.ask_value("question", "site", "https://example.test", "A", profile=profile(), image=b"x")
    assert attention.pending() == []
    assert tickets() == []


def test_answer_timeout_releases_the_next_question():
    a = Asker("A", profile(wait_minutes=0.02))
    shown("A")
    b = Asker("B")
    second = shown("B")
    assert a.finish() is None
    attention.answer(second["id"], "b")
    assert b.finish() == "b"


def test_queue_timeout_never_opens_a_question():
    a = Asker("A")
    first = shown("A")
    b = Asker("B", profile(question_queue_seconds=0.2))
    assert b.finish() is None
    assert b.error is None
    assert attention.history()["total"] == 1
    assert len(tickets()) == 1
    attention.answer(first["id"], "a")
    assert a.finish() == "a"


def test_stop_ends_a_queued_waiter_without_a_question():
    a = Asker("A")
    first = shown("A")
    b = Asker("B")
    queued(2)
    b.stop_event.set()
    assert b.finish() is None
    assert b.error is None
    assert attention.history()["total"] == 1
    attention.answer(first["id"], "a")
    assert a.finish() == "a"


def test_crashed_owner_is_cleared_and_its_question_closed():
    orphan = attention.request("question", "site", "https://example.test", "dead", profile=profile())
    old = time.time() - attention.QUEUE_STALE_SEC - 1
    with attention._db() as c:  # what a killed process leaves behind: one shown ticket, one still queued
        c.execute("INSERT INTO attention_queue(heartbeat, rid) VALUES(?,?)", (old, orphan))
        c.execute("INSERT INTO attention_queue(heartbeat) VALUES(?)", (old,))
    started = time.time()
    b = Asker("B", profile(question_grace_seconds=0.5))
    second = shown("B")
    assert second["created"] - started >= 0.5  # closing the orphan starts the grace period too
    assert attention.get(orphan)["status"] == "expired"
    assert len(tickets()) == 1
    attention.answer(second["id"], "b")
    assert b.finish() == "b"


def test_expiring_a_worker_run_releases_its_turn():
    a = Asker("A", run_id="worker-a")
    shown("A")
    b = Asker("B", run_id="worker-b")
    queued(2)
    assert attention.expire_run_requests("worker-a") == 1
    second = shown("B")
    assert a.finish() is None
    attention.answer(second["id"], "b")
    assert b.finish() == "b"


@pytest.mark.parametrize("kind, extra", [("otp", {}), ("question", {"qtype": "captcha"})])
def test_security_prompts_are_not_queued(kind, extra):
    a = Asker("A")
    first = shown("A")
    other = Asker("code", kind=kind, **extra)
    row = until(lambda: next((r for r in attention.pending() if r["reason"] == "code"), None))
    assert len(tickets()) == 1
    attention.answer(row["id"], "1234")
    assert other.finish() == "1234"
    attention.answer(first["id"], "a")
    assert a.finish() == "a"


def test_queue_stores_no_question_job_or_answer():
    with attention._db() as c:
        columns = {r[1] for r in c.execute("PRAGMA table_info(attention_queue)")}
    assert columns == {"id", "run_id", "heartbeat", "rid"}
