"""Tests for thread-safe smart_memory client lifecycle."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent / "hub"))
import smart_memory


class _FakeVec:
    def __init__(self, vals):
        self._vals = vals

    def tolist(self):
        return self._vals


class _FakeEmbedder:
    def __init__(self, model_name, cache_dir=None, local_files_only=False):
        self.model_name = model_name

    def embed(self, texts):
        return [_FakeVec([0.1, 0.2, 0.3, 0.4]) for _ in texts]


def test_concurrent_threads_index_search_remove_without_errors(monkeypatch):
    """Several threads calling index_answer, search_similar, and remove_answer never race on _client."""
    smart_memory.reset_cache()
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    monkeypatch.setattr(smart_memory, "TextEmbedding", _FakeEmbedder)

    state_lock = threading.Lock()
    active_clients = 0

    class _StrictClient:
        def __init__(self, path):
            self.closed = False
            self.path = path

        def _enter(self):
            nonlocal active_clients
            if self.closed:
                raise RuntimeError("used closed client")
            with state_lock:
                active_clients += 1
                if active_clients > 1:
                    raise RuntimeError("concurrent use of _client without lock")

        def _exit(self):
            nonlocal active_clients
            with state_lock:
                active_clients -= 1

        def get_collections(self):
            self._enter()
            try:
                time.sleep(0.002)
                return SimpleNamespace(collections=[SimpleNamespace(name=smart_memory.COLLECTION)])
            finally:
                self._exit()

        def create_collection(self, **kwargs):
            pass

        def upsert(self, **kwargs):
            self._enter()
            try:
                time.sleep(0.003)
            finally:
                self._exit()

        def delete(self, **kwargs):
            self._enter()
            try:
                time.sleep(0.003)
            finally:
                self._exit()

        def query_points(self, **kwargs):
            self._enter()
            try:
                time.sleep(0.003)
                return SimpleNamespace(points=[])
            finally:
                self._exit()

        def close(self):
            self.closed = True

    monkeypatch.setattr(smart_memory, "QdrantClient", _StrictClient)

    errors: list[BaseException] = []
    barrier = threading.Barrier(6)

    def worker(idx: int):
        try:
            barrier.wait(timeout=5.0)
            for j in range(5):
                qkey = f"k_{idx}_{j}"
                smart_memory.index_answer(qkey, f"Question {idx} {j}", "Answer", "", None)
                smart_memory.search_similar(f"Question {idx} {j}", "", 0.5, 3, None)
                smart_memory.remove_answer(qkey, None)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)

    assert not errors, f"Concurrent smart_memory calls raised: {errors}"
