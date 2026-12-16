"""Tests for /health liveness and scheduler watchdog (R-03)."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import scheduler  # noqa: E402


class _FakeThread:
    def __init__(self, alive: bool = True):
        self._alive = alive

    def is_alive(self) -> bool:
        return self._alive


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    return TestClient(api.create_app())


@pytest.fixture(autouse=True)
def reset_scheduler_state(monkeypatch):
    monkeypatch.setattr(scheduler, "_thread", None)
    monkeypatch.setattr(scheduler, "_queue_thread", None)
    monkeypatch.setattr(scheduler, "_tick_heartbeat", None)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", None)
    monkeypatch.setattr(scheduler, "_started_at", None)
    monkeypatch.setattr(scheduler, "_watchdog_restarted", set())


def test_health_ok_when_scheduler_disabled(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "0")
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_health_ok_with_fresh_heartbeats(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    now = time.monotonic()
    monkeypatch.setattr(scheduler, "_started_at", now - 1200)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_tick_heartbeat", now - 10)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", now - 2)

    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "version" in body and "tools" in body


def test_health_503_with_stale_heartbeat(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    now = time.monotonic()
    monkeypatch.setattr(scheduler, "_started_at", now - 1200)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_tick_heartbeat", now - 605)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", now - 2)

    r = client.get("/health")
    assert r.status_code == 503
    body = r.json()
    assert body["ok"] is False
    assert "reason" in body and body["reason"]


def test_health_503_with_dead_thread(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    now = time.monotonic()
    monkeypatch.setattr(scheduler, "_started_at", now - 1200)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(False))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_tick_heartbeat", now - 5)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", now - 2)

    r = client.get("/health")
    assert r.status_code == 503
    body = r.json()
    assert body["ok"] is False
    assert "reason" in body and body["reason"]


def test_health_200_during_startup_grace_period(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    now = time.monotonic()
    monkeypatch.setattr(scheduler, "_started_at", now - 60)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_tick_heartbeat", None)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", None)

    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_watchdog_restarts_dead_tick_thread_once(monkeypatch, capsys):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    monkeypatch.setattr(scheduler, "_started_at", time.monotonic() - 10)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(False))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))

    started = []

    def fake_spawn_tick():
        t = _FakeThread(True)
        started.append(t)
        return t

    monkeypatch.setattr(scheduler, "_start_tick_thread", fake_spawn_tick)

    assert scheduler.watchdog() == ["tick"]
    assert len(started) == 1
    assert scheduler._thread is started[0]
    assert "restarting dead tick thread" in capsys.readouterr().out

    # If it dies a second time, watchdog must NOT restart it again
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(False))
    assert scheduler.watchdog() == []
    assert len(started) == 1
