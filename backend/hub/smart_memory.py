"""Smart answer memory using fastembed + qdrant (no LLM, no network)."""
import logging
import os
import time
import uuid
from pathlib import Path
from threading import RLock
from typing import Any

import core

IMPORT_ERROR = ""
try:
    from fastembed import TextEmbedding
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    AVAILABLE = True
except ImportError as _exc:
    AVAILABLE = False
    IMPORT_ERROR = str(_exc)  # reported once by get_memory, so a broken install is not silent


log = logging.getLogger(__name__)
DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
COLLECTION = "form_qa"

_LOCK = RLock()
_client = None
_client_dir: Path | None = None
_embedder = None
_embedder_model: str | None = None
_embedder_cache: Path | None = None
_warned_keys: set[tuple[str, str]] = set()


def _warn_once(key: tuple[str, str], msg: str, *args: Any) -> None:
    if key not in _warned_keys:
        _warned_keys.add(key)
        log.warning(msg, *args)


def reset_cache() -> None:
    """Close any open local Qdrant client and clear cached embedder and warnings."""
    global _client, _client_dir, _embedder, _embedder_model, _embedder_cache
    with _LOCK:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
        _client = None
        _client_dir = None
        _embedder = None
        _embedder_model = None
        _embedder_cache = None
        _warned_keys.clear()
        _indexed.clear()


def point_id(qkey: str) -> str:
    """Return a deterministic UUID5 point ID for qkey (stable across processes)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"form_qa:{qkey}"))


def store_dir() -> Path:
    """Return the local Qdrant store directory (env override or next to core.DB_PATH)."""
    override = os.environ.get("JOBHUB_SMART_STORE")
    if override:
        return Path(override)
    return Path(core.DB_PATH).parent / "form_qa_qdrant"


def cache_dir() -> Path:
    """Return the fastembed model cache directory."""
    override = os.environ.get("JOBHUB_FASTEMBED_CACHE")
    if override:
        return Path(override)
    return Path.home() / ".cache" / "job-seeker" / "fastembed"


def is_enabled(profile: dict | None = None) -> bool:
    """Check whether smart answers are enabled via profile or JOBHUB_SMART_ANSWERS env."""
    prof = profile or {}
    smart = prof.get("smart_answers") or {}
    if "enabled" in smart:
        return bool(smart["enabled"])
    return os.environ.get("JOBHUB_SMART_ANSWERS", "1") not in ("0", "false", "False", "no")


def get_memory(profile: dict | None = None) -> tuple | None:
    """Return (client, embedder) or None if disabled/unavailable."""
    global _client, _client_dir, _embedder, _embedder_model, _embedder_cache
    if not is_enabled(profile):
        return None
    if not AVAILABLE:
        _warn_once(("import", IMPORT_ERROR), "Smart answers disabled: could not import fastembed or qdrant_client (%s)",
                   IMPORT_ERROR or "unknown error")
        return None

    prof = profile or {}
    smart = prof.get("smart_answers") or {}
    model = smart.get("embedder_model", DEFAULT_MODEL)
    cdir = cache_dir()
    sdir = store_dir()

    # Build or rebuild embedder when model or cache_dir changes (offline only; never download at runtime)
    if _embedder is None or _embedder_model != model or _embedder_cache != cdir:
        try:
            _embedder = TextEmbedding(model_name=model, cache_dir=str(cdir), local_files_only=True)
            _embedder_model = model
            _embedder_cache = cdir
        except Exception as exc:
            _warn_once(
                ("embedder", f"{model}:{cdir}"),
                "Smart answers disabled: fastembed model %s unavailable offline in %s (%s)",
                model,
                cdir,
                exc,
            )
            return None

    # Build or rebuild qdrant client when store_dir changes
    if _client is None or _client_dir != sdir:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
            _client = None
            _client_dir = None
        try:
            sdir.mkdir(parents=True, exist_ok=True)
            client = _open_store(sdir)
            collections = {c.name for c in client.get_collections().collections}
            if COLLECTION not in collections:
                dim = 768 if "base" in model or "large" in model else 384
                client.create_collection(
                    collection_name=COLLECTION,
                    vectors_config=VectorParams(size=dim, distance=Distance.COSINE, on_disk=True),
                )
            _client = client
            _client_dir = sdir
        except Exception as exc:
            _warn_once(
                ("qdrant", str(sdir)),
                "Smart answers disabled: could not open local qdrant store at %s (%s)",
                sdir,
                exc,
            )
            return None

    return (_client, _embedder)


OPEN_TRIES = 20  # local qdrant allows one process at a time; wait up to ~2 s for another one to finish
OPEN_WAIT_SEC = 0.1


def _open_store(sdir: Path):
    """Open the local store, waiting briefly while another process (API server or a bot run) holds it."""
    for attempt in range(OPEN_TRIES):
        try:
            return QdrantClient(path=str(sdir))
        except RuntimeError:
            if attempt == OPEN_TRIES - 1:
                raise
            time.sleep(OPEN_WAIT_SEC)


def _release_store() -> None:
    """Close the store after each operation so other processes can use it; the embedder stays cached."""
    global _client, _client_dir
    if _client is not None:
        try:
            _client.close()
        except Exception:
            pass
    _client = None
    _client_dir = None


def index_answer(
    qkey: str, question: str, answer: str, scope: str, profile: dict | None = None
) -> None:
    """Index a question-answer pair."""
    with _LOCK:
        mem = get_memory(profile)
        if not mem:
            return

        client, embedder = mem
        try:
            vec = list(embedder.embed([question]))[0].tolist()
            point = PointStruct(
                id=point_id(qkey),
                vector=vec,
                payload={"qkey": qkey, "question": question, "answer": answer, "scope": scope},
            )
            client.upsert(collection_name=COLLECTION, points=[point])
        finally:
            _release_store()


_indexed: set[tuple[str, str]] = set()  # (store, qkey) pairs known to be in the index


def index_missing(rows: list[dict], profile: dict | None = None) -> int:
    """Add answered rows that are not in the index yet; each is looked up once per process. -> how many were added."""
    with _LOCK:
        store = str(store_dir())
        todo = [r for r in rows if (store, r["qkey"]) not in _indexed]
        if not todo:
            return 0
        mem = get_memory(profile)
        if not mem:
            return 0
        client, embedder = mem
        try:
            known = {str(p.id) for p in client.retrieve(COLLECTION, ids=[point_id(r["qkey"]) for r in todo],
                                                        with_payload=False)}
            new = [r for r in todo if point_id(r["qkey"]) not in known]
            if new:
                vectors = embedder.embed([r["question"] for r in new])
                client.upsert(collection_name=COLLECTION, points=[
                    PointStruct(id=point_id(r["qkey"]), vector=v.tolist(),
                                payload={k: r[k] for k in ("qkey", "question", "answer", "scope")})
                    for r, v in zip(new, vectors)])
            _indexed.update((store, r["qkey"]) for r in todo)
            return len(new)
        finally:
            _release_store()


def remove_answer(qkey: str, profile: dict | None = None) -> None:
    """Remove a question by qkey."""
    with _LOCK:
        mem = get_memory(profile)
        if not mem:
            return

        client, _ = mem
        _indexed.discard((str(store_dir()), qkey))
        try:
            client.delete(collection_name=COLLECTION, points_selector=[point_id(qkey)])
        finally:
            _release_store()


def search_similar(
    question: str,
    company_scope: str = "",
    min_score: float = 0.86,
    limit: int = 5,
    profile: dict | None = None,
) -> list[dict[str, Any]]:
    """Search for similar questions."""
    with _LOCK:
        mem = get_memory(profile)
        if not mem:
            return []

        client, embedder = mem
        try:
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
        finally:
            _release_store()

        return [
            {
                "score": r.score,
                "metadata": r.payload,
            }
            for r in results
        ]
