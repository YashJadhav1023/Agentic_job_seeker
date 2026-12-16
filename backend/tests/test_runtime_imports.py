"""The server image has no test tools: runtime libraries must import without them.

qdrant-client 1.14.0 imported pytest inside qdrant_client/hybrid/formula.py, so on the server smart answers
were silently off, while CI (which installs pytest) passed.
"""
import subprocess
import sys


def test_smart_memory_libraries_import_without_pytest():
    code = ("import sys; sys.modules['pytest'] = None; "
            "from qdrant_client import QdrantClient; from fastembed import TextEmbedding; print('ok')")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr[-800:]


def test_smart_memory_reports_why_it_is_off(monkeypatch, caplog):
    import logging

    import smart_memory

    monkeypatch.setattr(smart_memory, "AVAILABLE", False)
    monkeypatch.setattr(smart_memory, "IMPORT_ERROR", "No module named 'pytest'")
    with caplog.at_level(logging.WARNING, logger="smart_memory"):
        assert smart_memory.get_memory({"smart_answers": {"enabled": True}}) is None
        assert smart_memory.get_memory({"smart_answers": {"enabled": True}}) is None
    warnings = [r.getMessage() for r in caplog.records if r.name == "smart_memory"]
    assert len(warnings) == 1 and "No module named 'pytest'" in warnings[0]
