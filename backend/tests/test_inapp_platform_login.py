"""Unit & API tests for in-app platform sign-in via RemoteViewScreen (no VNC required)."""
from __future__ import annotations

import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import api  # noqa: E402
import attention  # noqa: E402
import core  # noqa: E402
import login_helper  # noqa: E402
import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _tmp_env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "data" / "hub.db")
    monkeypatch.setattr(core, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)


def test_ctx_signed_in_filters_expired_and_unrelated_cookies():
    class FakeCtx:
        def cookies(self):
            return [
                {"name": "li_at", "value": "fresh_tok", "expires": 9_999_999_999},
                {"name": "li_at", "value": "expired_tok", "expires": 100},
                {"name": "other", "value": "x", "expires": 9_999_999_999},
                {"name": "nauk_at", "value": "", "expires": 0},
            ]

    assert login_helper._ctx_signed_in(FakeCtx(), ("li_at", "nauk_at")) == {("li_at", "fresh_tok")}


def test_browser_session_inapp_and_attention_lookup_keep_vnc_default(tmp_path, monkeypatch):
    _tmp_env(tmp_path, monkeypatch)
    spawned = []

    def fake_spawn(kind, argv, cwd, env_extra, dry_run, args):
        spawned.append({"kind": kind, "argv": argv, "args": args})
        return {"run_id": f"{kind}-r1", "queued": False}

    monkeypatch.setattr(core, "spawn", fake_spawn)
    monkeypatch.setattr(server, "ROOT", tmp_path, raising=False)
    monkeypatch.setattr(core, "run_status", lambda rid, tail=1: {"running": False})
    monkeypatch.setattr(api.browser_access, "new_ticket", lambda p: "tok_vnc_1")

    client = TestClient(api.create_app(), headers={"Authorization": f"Bearer {'t' * 40}"})

    # 1. Default (legacy) call keeps VNC ticket response untouched
    r_vnc = client.post("/api/v1/browser/session", json={"platform": "linkedin"})
    assert r_vnc.status_code == 200
    assert "url" in r_vnc.json()
    assert "--inapp" not in spawned[0]["argv"]

    # 2. mode='inapp' passes --inapp, returns mode='inapp', mints no VNC URL
    r_inapp = client.post("/api/v1/browser/session", json={"platform": "naukri", "mode": "inapp"})
    assert r_inapp.status_code == 200
    body = r_inapp.json()
    assert body["mode"] == "inapp"
    assert "url" not in body
    assert "--inapp" in spawned[1]["argv"]
    run_id = body["run_id"]

    # 3. Before attention row is created -> attention_id is None
    assert client.get(f"/api/v1/browser/session/{run_id}/attention").json()["attention_id"] is None

    # 4. Once login_helper creates attention row bound to run_id (with notify=False), lookup returns it
    rid = attention.request("login", "naukri", login_helper.URLS["naukri"], "Sign in", run_id=run_id, notify=False, profile={})
    got = client.get(f"/api/v1/browser/session/{run_id}/attention")
    assert got.status_code == 200
    assert got.json()["attention_id"] == rid
    assert got.json()["status"] == "open"
    assert got.json()["site"] == "naukri"
    assert attention.get(rid)["notified"] == 1
    assert not attention._notify(rid, {})

    # 5. Rejects invalid mode
    assert client.post("/api/v1/browser/session", json={"platform": "naukri", "mode": "bogus"}).status_code == 422


@pytest.mark.parametrize("current,stored,status,ok", [
    ("old", True, "done", False), ("new", False, "done", False),
    ("new", True, "skipped", False), ("new", True, "done", True),
])
def test_inapp_requires_new_persisted_login(tmp_path, monkeypatch, current, stored, status, ok):
    import playwright.sync_api
    import remote_view
    values = iter(["old", current])
    def cookies(sites):
        assert sites == [login_helper.URLS["linkedin"]]
        return [{"name": "li_at", "value": next(values), "expires": -1}]
    page = SimpleNamespace(goto=lambda *a, **kw: None)
    ctx = SimpleNamespace(pages=[page], cookies=cookies, close=lambda: None)
    pw = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=lambda **kw: ctx))
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: nullcontext(pw))
    monkeypatch.setattr(login_helper, "ROOT", tmp_path)
    monkeypatch.setattr(login_helper.browser_runtime, "executable", lambda p: "test")
    monkeypatch.setattr(login_helper.browser_runtime, "launch_args", lambda *a, **kw: [])
    monkeypatch.setattr(attention, "request", lambda *a, **kw: 12)
    monkeypatch.setattr(attention, "get", lambda rid: {"status": status})
    monkeypatch.setattr(remote_view, "session", lambda *a: nullcontext(lambda: True))
    monkeypatch.setattr(login_helper, "has_cookie", lambda d, names, since: stored and since > 0)
    monkeypatch.setattr(login_helper, "saved", lambda d: True)
    finished = []
    monkeypatch.setattr(login_helper, "_finish_login_success", finished.append)
    assert login_helper.run_inapp("linkedin") == (0 if ok else 1)
    assert finished == (["linkedin"] if ok else [])
