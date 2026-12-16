"""Task 2: smart_memory wrapper tests."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hub"))
import smart_memory


def test_build_config_supports_multilingual_switch(tmp_path, monkeypatch):
    """Test embedder model switch to BAAI/bge-base-en-v1.5."""
    class FakeEmbedder:
        def __init__(self, model_name, cache_dir=None, local_files_only=False):
            self.model_name = model_name
            self.cache_dir = cache_dir
            self.local_files_only = local_files_only

    monkeypatch.setattr(smart_memory, "TextEmbedding", FakeEmbedder)

    profile = {"smart_answers": {"enabled": True, "embedder_model": "BAAI/bge-base-en-v1.5"}}
    mem = smart_memory.get_memory(profile)

    assert mem is not None, "get_memory returned None"
    client, embedder = mem

    # Check embedder config
    assert "bge-base-en-v1.5" in embedder.model_name, f"Wrong model: {embedder.model_name}"
    assert embedder.local_files_only is True

    # Check collection exists
    collections = {c.name for c in client.get_collections().collections}
    assert smart_memory.COLLECTION in collections


def test_index_search_and_remove_respects_scope(monkeypatch):
    """Test scope filtering: global and company-specific rows."""
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "1")
    smart_memory.reset_cache()

    # Index global and Acme rows
    smart_memory.index_answer("global1", "Years of Python?", "5", "", None)
    smart_memory.index_answer("acme1", "Years of Java?", "3", "acme", None)

    # Search with no scope: should return both
    hits = smart_memory.search_similar("Years of Python?", "", 0.5, 10, None)
    assert len(hits) >= 1, f"Expected at least one hit, got {len(hits)}"

    # Search with beta scope: should NOT return Acme row
    hits_beta = smart_memory.search_similar("Years of Java?", "beta", 0.5, 10, None)
    for h in hits_beta:
        assert h["metadata"]["scope"] != "acme", f"beta search returned acme row: {h}"

    # Remove acme1
    smart_memory.remove_answer("acme1", None)
    hits_after = smart_memory.search_similar("Years of Java?", "acme", 0.5, 10, None)
    # Should be gone
    for h in hits_after:
        assert h["metadata"]["qkey"] != "acme1", "acme1 not removed"


def test_disabled_smart_answers_returns_empty():
    """Test disabled smart_answers returns empty list."""
    smart_memory.reset_cache()

    profile = {"smart_answers": {"enabled": False}}
    hits = smart_memory.search_similar("Anything?", "", 0.7, 5, profile)
    assert hits == [], f"Expected empty list, got {len(hits)} hits"
