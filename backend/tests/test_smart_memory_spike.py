"""Task 1: Spike offline fastembed + local qdrant (no LLM, no mem0)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hub"))
import smart_memory


def test_offline_add_search_delete(tmp_path, monkeypatch):
    """Test smart_memory add/search/delete with offline config (no network)."""
    # Point data_dir at tmp_path
    monkeypatch.setattr(
        "smart_memory.Path.home", lambda: tmp_path
    )
    
    # 1. Add a question
    smart_memory.index_answer("k1", "How many years of Python?", "5", "", None)
    
    # 2. Search for it
    hits = smart_memory.search_similar("Years of experience in Python?", "", 0.7, 5, None)
    assert len(hits) >= 1, f"Expected at least one hit, got {len(hits)}"
    assert hits[0]["score"] >= 0.7, f"Score too low: {hits[0]['score']}"
    assert hits[0]["metadata"]["qkey"] == "k1", f"Wrong qkey: {hits[0]['metadata']}"
    assert hits[0]["metadata"]["answer"] == "5"
    
    # 3. Re-init and confirm persistence (on_disk=True)
    smart_memory._client = None
    smart_memory._embedder = None
    hits2 = smart_memory.search_similar("Python experience?", "", 0.7, 1, None)
    assert len(hits2) >= 1, "Persistence check failed; no hits after re-init"
    
    # 4. Delete
    smart_memory.remove_answer("k1", None)
    hits3 = smart_memory.search_similar("Python experience?", "", 0.9, 1, None)
    # After delete, the hit should be gone or below threshold
    assert len(hits3) == 0 or hits3[0]["score"] < 0.9, "Delete did not remove the row"
