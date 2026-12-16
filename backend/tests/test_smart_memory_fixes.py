"""Tests for smart_memory fixes: stable IDs, store/cache paths, offline missing model,
cache invalidation, test isolation, and concurrent process lock handling.
"""
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

import core
import form_qa
import smart_memory


def test_point_id_is_stable_across_subprocesses():
    """Point IDs must not depend on Python's randomized per-process str hash."""
    hub_dir = str(Path(__file__).resolve().parent.parent / "hub")
    code = (
        f"import sys; sys.path.insert(0, {hub_dir!r}); "
        "import smart_memory; "
        "print(smart_memory.point_id('years_of_python'))"
    )
    env1 = {**os.environ, "PYTHONHASHSEED": "1"}
    env2 = {**os.environ, "PYTHONHASHSEED": "2"}
    p1 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env1, check=True)
    p2 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env2, check=True)
    id1 = p1.stdout.strip()
    id2 = p2.stdout.strip()
    assert id1 and id1 == id2


def test_remove_answer_deletes_item_indexed_by_another_process(tmp_path, monkeypatch):
    """An answer indexed by one process can be removed by another process."""
    store = tmp_path / "qdrant_store"
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(store))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    hub_dir = str(Path(__file__).resolve().parent.parent / "hub")
    index_code = (
        f"import sys; sys.path.insert(0, {hub_dir!r}); "
        "import smart_memory; "
        "smart_memory.index_answer('k_sub', 'How many years of Python?', '5', '', {'smart_answers': {'enabled': True}})"
    )
    env = {
        **os.environ,
        "PYTHONHASHSEED": "42",
        "JOBHUB_SMART_STORE": str(store),
        "JOBHUB_SMART_ANSWERS": "1",
    }
    subprocess.run([sys.executable, "-c", index_code], capture_output=True, text=True, env=env, check=True)

    prof = {"smart_answers": {"enabled": True}}
    hits_before = smart_memory.search_similar("How many years of Python?", "", 0.5, 5, prof)
    assert any(h["metadata"]["qkey"] == "k_sub" for h in hits_before)

    smart_memory.remove_answer("k_sub", prof)
    hits_after = smart_memory.search_similar("How many years of Python?", "", 0.5, 5, prof)
    assert not any(h["metadata"]["qkey"] == "k_sub" for h in hits_after)


def test_store_path_follows_core_db_path_and_env_override(tmp_path, monkeypatch):
    """Store defaults to core.DB_PATH.parent / 'form_qa_qdrant' and honors JOBHUB_SMART_STORE."""
    monkeypatch.delenv("JOBHUB_SMART_STORE", raising=False)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "custom_data" / "hub.db")
    assert smart_memory.store_dir() == tmp_path / "custom_data" / "form_qa_qdrant"

    override = tmp_path / "env_qdrant"
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(override))
    assert smart_memory.store_dir() == override


def test_missing_model_returns_none_without_network_call(tmp_path, monkeypatch):
    """When the fastembed model is missing from cache, get_memory returns None without network calls."""
    monkeypatch.setenv("JOBHUB_FASTEMBED_CACHE", str(tmp_path / "empty_cache"))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")

    def fail_network(*args, **kwargs):
        raise AssertionError("network call attempted when model missing")

    monkeypatch.setattr(socket, "create_connection", fail_network)
    mem = smart_memory.get_memory({"smart_answers": {"enabled": True}})
    assert mem is None


def test_conftest_disables_smart_answers_by_default_and_isolates_store(tmp_path):
    """By default in tests, smart_memory is disabled and store is isolated in tmp_path."""
    assert smart_memory.get_memory() is None
    store = os.environ.get("JOBHUB_SMART_STORE", "")
    assert store and Path(store).parent == tmp_path


def test_get_memory_rebuilds_when_store_or_model_changes(tmp_path, monkeypatch):
    """Changing store path or embedder_model rebuilds the cached client/embedder."""
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    store1 = tmp_path / "store1"
    store2 = tmp_path / "store2"
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(store1))

    mem1 = smart_memory.get_memory({"smart_answers": {"enabled": True, "embedder_model": "BAAI/bge-small-en-v1.5"}})
    assert mem1 is not None
    client1, _ = mem1

    monkeypatch.setenv("JOBHUB_SMART_STORE", str(store2))
    mem2 = smart_memory.get_memory({"smart_answers": {"enabled": True, "embedder_model": "BAAI/bge-small-en-v1.5"}})
    assert mem2 is not None
    client2, _ = mem2
    assert client2 is not client1
    assert store2.exists()


def test_second_process_fails_safely_with_one_warning_when_store_locked(tmp_path, monkeypatch, caplog):
    """If another process holds the local qdrant lock, the second process returns None with one warning."""
    store = tmp_path / "locked_store"
    store.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(store))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    prof_path = tmp_path / "profile.yaml"
    prof_path.write_text("smart_answers:\n  enabled: true\n", encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", prof_path)

    # Hold the qdrant lock in a child process
    holder_code = (
        "import sys; from qdrant_client import QdrantClient; "
        f"c = QdrantClient(path={str(store)!r}); "
        "print('READY', flush=True); "
        "sys.stdin.readline(); "
        "c.close()"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", holder_code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ready = proc.stdout.readline().strip()
        assert ready == "READY", f"holder failed: {proc.stderr.read()}"

        # Insert an authoritative row in SQLite so form_qa.semantic_match reaches smart_memory
        with form_qa._db() as c:
            c.execute(
                "INSERT INTO form_qa(qkey,question,answer,scope,options,seen,answered_at) VALUES (?,?,?,?,?,?,?)",
                ("highest_degree", "Highest education qualification", "Bachelor's", "", "[]", "2026-01-01", "2026-01-01"),
            )

        with caplog.at_level(logging.WARNING, logger="smart_memory"):
            assert form_qa.semantic_match("What is your highest degree?") is None
            assert smart_memory.get_memory({"smart_answers": {"enabled": True}}) is None

        warnings = [r for r in caplog.records if r.levelno == logging.WARNING and r.name == "smart_memory"]
        assert len(warnings) == 1
    finally:
        if proc.stdin:
            proc.stdin.write("\n")
            proc.stdin.flush()
        proc.wait(timeout=10)


def test_store_is_released_between_operations_so_another_process_can_use_it(tmp_path, monkeypatch):
    """The API server saves answers and bot runs (separate processes) search them: neither may keep the lock."""
    store = tmp_path / "shared_store"
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(store))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    prof = {"smart_answers": {"enabled": True}}
    smart_memory.index_answer("k_shared", "What is your highest degree?", "B.Tech", "", prof)
    hub_dir = str(Path(__file__).resolve().parent.parent / "hub")
    search_code = (
        f"import sys; sys.path.insert(0, {hub_dir!r}); import smart_memory; "
        "hits = smart_memory.search_similar('Highest education qualification', '', 0.5, 5, "
        "{'smart_answers': {'enabled': True}}); print(len(hits))"
    )
    env = {**os.environ, "JOBHUB_SMART_STORE": str(store), "JOBHUB_SMART_ANSWERS": "1"}
    child = subprocess.run([sys.executable, "-c", search_code], capture_output=True, text=True, env=env, timeout=180)
    assert child.stdout.strip().splitlines()[-1] == "1", child.stderr[-500:]
    # And this process can still use it afterwards.
    assert len(smart_memory.search_similar("Highest education qualification", "", 0.5, 5, prof)) == 1
