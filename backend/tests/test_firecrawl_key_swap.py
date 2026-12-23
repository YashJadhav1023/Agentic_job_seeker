"""Verify Firecrawl and Jina API key replacement clears cooldowns and never exposes values."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import core
import keys
import server


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    import api

    secrets_dir = tmp_path / "secrets"
    secrets_dir.mkdir(mode=0o700)
    monkeypatch.setattr(core, "SECRETS", secrets_dir)

    token = "t" * 42
    monkeypatch.setenv("JOBHUB_API_TOKEN", token)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=5, window=60, ban=60))
    return TestClient(api.create_app(), headers={"Authorization": f"Bearer {token}"}), secrets_dir


@pytest.mark.parametrize(
    ("logical", "secret_name", "secret_val", "env_var"),
    [
        ("firecrawl", "firecrawl_api_key", "fc-test-swap-key-1234567890", "FIRECRAWL_API_KEY"),
        ("jina", "jina_api_key", "jina_testswapkey12345678901234567890123456", "JINA_API_KEY"),
    ],
)
def test_swap_scraper_key_clears_cooldown_and_never_leaks(
    api_client, monkeypatch, logical, secret_name, secret_val, env_var
):
    client, secrets_dir = api_client
    for var in ("JOBHUB_FIRECRAWL_API_KEY", "FIRECRAWL_API_KEY", "JOBHUB_JINA_API_KEY", "JINA_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    keys.mark_failed(logical, "credits", hours=6.0, profile={})
    status_before = server.hub_status({})
    assert status_before["credentials"][secret_name] is False
    assert status_before["key_env_overrides"][logical] is False
    assert "credits exhausted" in status_before["key_cooldowns"][logical]

    resp = client.put(f"/api/v1/secrets/{secret_name}", json={"value": secret_val})
    assert resp.status_code == 200
    assert resp.json() == {"saved": secret_name}

    saved = secrets_dir / secret_name
    assert saved.exists()
    assert saved.read_text(encoding="utf-8").strip() == secret_val
    if os.name != "nt":
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600

    listing = client.get("/api/v1/secrets").json()
    assert listing["secrets"][secret_name] is True
    assert logical not in listing["cooldowns"]
    assert secret_val not in str(listing)

    status_after = server.hub_status({})
    assert status_after["credentials"][secret_name] is True
    assert status_after["key_env_overrides"][logical] is False
    assert logical not in status_after["key_cooldowns"]
    assert secret_val not in str(status_after)

    # Env override takes precedence over secret file and must be flagged without leaking the value.
    env_val = f"{secret_val}-env"
    monkeypatch.setenv(env_var, env_val)
    status_env = server.hub_status({})
    assert status_env["key_env_overrides"][logical] is True
    assert env_val not in str(status_env)
