"""Tests for build and server commit provenance (R-26)."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import core  # noqa: E402
import scheduler  # noqa: E402
import server  # noqa: E402


class _FakeThread:
    def __init__(self, alive: bool = True):
        self._alive = alive

    def is_alive(self) -> bool:
        return self._alive


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    monkeypatch.setenv("JOBHUB_SCHEDULER", "0")
    return TestClient(api.create_app())


@pytest.fixture
def tmp_hub_env(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text(encoding="utf-8")
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "data" / "resume.pdf"))
    p = tmp_path / "profile.yaml"
    p.write_text(src, encoding="utf-8")
    db_path = tmp_path / "hub.db"
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setenv("JOBHUB_DB", str(db_path))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "DB_PATH", db_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "secrets").mkdir()
    (tmp_path / "data").mkdir(exist_ok=True)
    return tmp_path


def test_health_commit_defaults_to_unknown(client, monkeypatch):
    monkeypatch.delenv("JOBHUB_GIT_SHA", raising=False)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["commit"] == "unknown"

    monkeypatch.setenv("JOBHUB_GIT_SHA", "   ")
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["commit"] == "unknown"


def test_health_commit_truncates_to_12_chars(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_GIT_SHA", "0123456789abcdef0123456789abcdef01234567")
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["commit"] == "0123456789ab"


def test_health_503_preserved_when_scheduler_stalled(client, monkeypatch):
    monkeypatch.setenv("JOBHUB_SCHEDULER", "1")
    monkeypatch.setenv("JOBHUB_GIT_SHA", "0123456789abcdef0123456789abcdef01234567")
    now = time.monotonic()
    monkeypatch.setattr(scheduler, "_started_at", now - 1200)
    monkeypatch.setattr(scheduler, "_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_queue_thread", _FakeThread(True))
    monkeypatch.setattr(scheduler, "_tick_heartbeat", now - 605)
    monkeypatch.setattr(scheduler, "_queue_heartbeat", now - 2)

    r = client.get("/health")
    assert r.status_code == 503
    assert r.json()["ok"] is False


def test_hub_status_includes_commit(tmp_hub_env, monkeypatch):
    monkeypatch.delenv("JOBHUB_GIT_SHA", raising=False)
    assert server.hub_status({})["commit"] == "unknown"

    monkeypatch.setenv("JOBHUB_GIT_SHA", "fedcba9876543210fedcba9876543210fedcba98")
    assert server.hub_status({})["commit"] == "fedcba987654"
