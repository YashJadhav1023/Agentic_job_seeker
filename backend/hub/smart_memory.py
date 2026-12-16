"""Smart answer memory using fastembed + qdrant (no LLM, no network)."""
import os
from pathlib import Path
from typing import Any

try:
    from fastembed import TextEmbedding
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    AVAILABLE = True
except ImportError:
    AVAILABLE = False


COLLECTION = "form_qa"
_client = None
_embedder = None


def get_memory(profile: dict | None = None) -> tuple | None:
    """Return (client, embedder) or None if disabled/unavailable."""
    global _client, _embedder
    if not AVAILABLE:
        return None
    
    prof = profile or {}
    smart = prof.get("smart_answers", {})
    if not smart.get("enabled", True):
        return None
    
    # Already initialized
    if _client and _embedder:
        return (_client, _embedder)
    
    # Build embedder
    model = smart.get("embedder_model", "BAAI/bge-small-en-v1.5")
    cache_dir = Path.home() / ".cache" / "job-seeker" / "fastembed"
    _embedder = TextEmbedding(model_name=model, cache_dir=str(cache_dir))
    
    # Build qdrant client (local only)
    data_dir = Path.home() / ".local" / "share" / "job-seeker" / "qdrant"
    data_dir.mkdir(parents=True, exist_ok=True)
    _client = QdrantClient(path=str(data_dir))
    
    # Create collection if missing
    collections = {c.name for c in _client.get_collections().collections}
    if COLLECTION not in collections:
        dim = 768 if "base" in model or "large" in model else 384
        _client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE, on_disk=True),
        )
    
    return (_client, _embedder)


def index_answer(
    qkey: str, question: str, answer: str, scope: str, profile: dict | None = None
) -> None:
    """Index a question-answer pair."""
    mem = get_memory(profile)
    if not mem:
        return
    
    client, embedder = mem
    vec = list(embedder.embed([question]))[0].tolist()
    point = PointStruct(
        id=hash(qkey) % (2**63 - 1),  # stable ID per qkey
        vector=vec,
        payload={"qkey": qkey, "question": question, "answer": answer, "scope": scope},
    )
    client.upsert(collection_name=COLLECTION, points=[point])


def remove_answer(qkey: str, profile: dict | None = None) -> None:
    """Remove a question by qkey."""
    mem = get_memory(profile)
    if not mem:
        return
    
    client, _ = mem
    point_id = hash(qkey) % (2**63 - 1)
    client.delete(collection_name=COLLECTION, points_selector=[point_id])


def search_similar(
    question: str,
    company_scope: str = "",
    min_score: float = 0.86,
    limit: int = 5,
    profile: dict | None = None,
) -> list[dict[str, Any]]:
    """Search for similar questions."""
    mem = get_memory(profile)
    if not mem:
        return []
    
    client, embedder = mem
    vec = list(embedder.embed([question]))[0].tolist()
    
    # Build filter: global (scope="") OR exact company match
    filter_dict = None
    if company_scope:
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        
        filter_dict = Filter(
            should=[
                FieldCondition(key="scope", match=MatchValue(value="")),
                FieldCondition(key="scope", match=MatchValue(value=company_scope.lower())),
            ]
        )
    
    results = client.query_points(
        collection_name=COLLECTION,
        query=vec,
        limit=limit,
        score_threshold=min_score,
        query_filter=filter_dict,
    ).points
    
    return [
        {
            "score": r.score,
            "metadata": r.payload,
        }
        for r in results
    ]
