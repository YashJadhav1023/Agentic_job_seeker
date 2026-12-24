import base64
import json
import os
import stat
import time
from contextlib import contextmanager
from types import SimpleNamespace

import api
import attention
import core
import pytest
import remote_view
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setenv("JOBHUB_REMOTE_BROWSER_URL", "https://jobs.example.com/browser/vnc.html")
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setattr(core, "RUNS", tmp_path / "runs")


def _auth():
    return {"Authorization": f"Bearer {'t' * 40}"}


def _activate(rid: int):
    d = remote_view._ensure_dir(rid)
    remote_view._atomic_write(remote_view._active_marker(d), b"1")
    return d


P = {"human_help": {"enabled": True, "wait_minutes": 1}, "notifications": {}}


class _FakeCdp:
    def __init__(self, jpeg: bytes, fail: bool = False):
        self.jpeg = jpeg
        self.fail = fail
        self.detached = False
        self.calls = 0

    def send(self, method: str, params: dict | None = None):
        self.calls += 1
        assert method == "Page.captureScreenshot"
        if self.fail:
            raise RuntimeError("cdp boom")
        return {"data": base64.b64encode(self.jpeg).decode("ascii")}

    def detach(self):
        self.detached = True


class _FakePage:
    def __init__(self, jpeg: bytes = b"\xff\xd8\xff\xe0fakejpeg", cdp_fail: bool = False):
        self.url = "https://user:pw@portal.example.com/apply?apikey=secret123&sid=abc#frag"
        self.viewport_size = {"width": 1280, "height": 780}
        self._title = "Apply for john.doe@example.com — code 482913"
        self._jpeg = jpeg
        self.cdp = _FakeCdp(jpeg, fail=cdp_fail)
        self.context = SimpleNamespace(new_cdp_session=lambda _p: self.cdp)
        self.clicks = []
        self.wheels = []
        self.typed = []
        self.pressed = []
        self.navs = []
        self.screenshots = 0
        self.mouse = SimpleNamespace(
            click=lambda x, y: self.clicks.append((x, y)),
            wheel=lambda dx, dy: self.wheels.append((dx, dy)),
        )
        self.keyboard = SimpleNamespace(
            insert_text=lambda t: self.typed.append(t),
            press=lambda k: self.pressed.append(k),
        )

    def title(self):
        return self._title

    def go_back(self, wait_until="commit", timeout=5000):
        self.navs.append(("back", wait_until, timeout))

    def reload(self, wait_until="commit", timeout=5000):
        self.navs.append(("reload", wait_until, timeout))

    def screenshot(self, type="jpeg", quality=60, timeout=3000):
        self.screenshots += 1
        return self._jpeg


def test_session_dir_rejects_invalid_rid():
    for bad in (0, -1, "1", True, None):
        with pytest.raises(ValueError):
            remote_view.session_dir(bad)  # type: ignore[arg-type]


def test_write_and_read_frame_versioned_etag_and_redaction():
    rid = 11
    d = _activate(rid)
    jpeg1 = b"\xff\xd8\xff\xe0abc123"
    etag1 = remote_view.write_frame(
        rid,
        jpeg1,
        width=1280,
        height=780,
        url="https://alice:hunter2@portal.example.com/login?sid=mysecret&next=home#tok",
        title="Sign In alice@example.com — OTP 918273",
    )
    assert (d / f"frame-{etag1}.jpg").exists()
    if os.name != "nt":
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
        assert stat.S_IMODE((d / f"frame-{etag1}.jpg").stat().st_mode) == 0o600
        assert stat.S_IMODE((d / "meta.json").stat().st_mode) == 0o600

    first = remote_view.read_frame(rid)
    assert first is not None and not first["unchanged"]
    assert first["jpeg"] == jpeg1
    assert first["meta"]["etag"] == etag1
    assert first["meta"]["url"] == "https://portal.example.com/login"
    assert "hunter2" not in first["meta"]["url"]
    assert "mysecret" not in first["meta"]["url"]
    assert "alice@example.com" not in first["meta"]["title"]
    assert "918273" not in first["meta"]["title"]

    same = remote_view.read_frame(rid, if_none_match=f'"{etag1}"')
    assert same is not None and same["unchanged"] is True

    # Writing a new frame replaces old versioned file atomically.
    jpeg2 = b"\xff\xd8\xff\xe0secondframe"
    etag2 = remote_view.write_frame(rid, jpeg2, width=1280, height=780, url="https://portal.example.com/ok", title="OK")
    assert etag2 != etag1
    assert not (d / f"frame-{etag1}.jpg").exists()
    assert (d / f"frame-{etag2}.jpg").exists()

    headers = remote_view.frame_headers(first["meta"])
    headers["X-Page-Title"].encode("latin-1")


def test_toctou_cleanup_refuses_to_recreate_ipc_dir():
    rid = 21
    d = _activate(rid)
    remote_view.cleanup(rid)
    assert not d.exists()

    assert remote_view.read_frame(rid) is None
    assert not d.exists()

    with pytest.raises(LookupError):
        remote_view.enqueue_command(rid, {"type": "text", "text": "never-persist-me"})
    assert not d.exists()


def test_sweep_stale_removes_old_session_dirs():
    old_dir = _activate(31)
    fresh_dir = _activate(32)
    old_ts = time.time() - (remote_view.STALE_SESSION_SEC + 60)
    os.utime(old_dir, (old_ts, old_ts))
    assert remote_view.sweep_stale() == 1
    assert not old_dir.exists()
    assert fresh_dir.exists()


@pytest.mark.parametrize(
    "bad_cmd",
    [
        "not-a-dict",
        {"type": "eval", "js": "alert(1)"},
        {"type": "click", "x": float("nan"), "y": 0.5},
        {"type": "click", "x": True, "y": 0.5},
        {"type": "text", "text": ""},
        {"type": "text", "text": "a" * (remote_view.MAX_TEXT_LEN + 1)},
        {"type": "key", "key": "Control+Alt+Delete"},
        {"type": "nav", "action": "https://evil.example.com"},
    ],
)
def test_validate_command_rejects_invalid_inputs(bad_cmd):
    with pytest.raises(ValueError):
        remote_view.validate_command(bad_cmd)


def test_enqueue_clamps_coordinates_and_enforces_exact_queue_cap():
    rid = 12
    d = _activate(rid)
    cmd = remote_view.enqueue_command(rid, {"type": "click", "x": 1.8, "y": -0.2})
    assert cmd == {"type": "click", "x": 1.0, "y": 0.0}
    w = remote_view.enqueue_command(rid, {"type": "wheel", "dx": 9999, "dy": -9999})
    assert w == {"type": "wheel", "dx": 2000.0, "dy": -2000.0}
    drained = remote_view.drain_commands(rid)
    assert drained == [cmd, w]
    assert remote_view.drain_commands(rid) == []

    # Even 1 byte below MAX_QUEUE_BYTES must reject a command whose serialized size crosses the cap.
    (d / "cmds.jsonl").write_bytes(b"x" * (remote_view.MAX_QUEUE_BYTES - 1))
    with pytest.raises(RuntimeError):
        remote_view.enqueue_command(rid, {"type": "key", "key": "Enter"})


def test_session_applies_commands_falls_back_from_cdp_and_cleans_up():
    rid = 13
    page = _FakePage(cdp_fail=True)
    with remote_view.session(rid, page) as tick:
        assert page.screenshots == 1
        assert (remote_view.session_dir(rid) / "session.active").exists()

        assert tick() is False
        assert page.screenshots == 1

        remote_view.enqueue_command(rid, {"type": "click", "x": 0.5, "y": 0.25})
        remote_view.enqueue_command(rid, {"type": "wheel", "dx": 0, "dy": 320})
        remote_view.enqueue_command(rid, {"type": "text", "text": "hello@example.com"})
        remote_view.enqueue_command(rid, {"type": "key", "key": "Space"})
        remote_view.enqueue_command(rid, {"type": "key", "key": "Enter"})
        remote_view.enqueue_command(rid, {"type": "nav", "action": "back"})
        remote_view.enqueue_command(rid, {"type": "nav", "action": "reload"})

        assert tick() is True
        assert page.clicks == [(640.0, 195.0)]
        assert page.wheels == [(0.0, 320.0)]
        assert page.typed == ["hello@example.com"]
        assert page.pressed == [" ", "Enter"]
        assert page.navs == [("back", "commit", 5000), ("reload", "commit", 5000)]
        assert page.screenshots == 2

        meta = json.loads((remote_view.session_dir(rid) / "meta.json").read_text(encoding="utf-8"))
        assert meta["url"] == "https://portal.example.com/apply"
        assert "secret123" not in meta["url"]
        assert "john.doe@example.com" not in meta["title"]
        assert "482913" not in meta["title"]

    assert page.cdp.detached is True
    assert not remote_view.session_dir(rid).exists()


def test_session_cleans_up_on_exception():
    rid = 14
    page = _FakePage()
    with pytest.raises(RuntimeError, match="stop"), remote_view.session(rid, page):
        assert remote_view.session_dir(rid).exists()
        raise RuntimeError("stop")
    assert page.cdp.detached is True
    assert not remote_view.session_dir(rid).exists()


def test_attention_wait_does_not_call_tick_after_done_or_expired():
    rid = attention.request("login", "Workday", "https://x.example", "sign in", profile=P)
    attention.resolve(rid, "done")
    tick_calls = 0

    def hook(_rid):
        @contextmanager
        def _cm():
            def _tick():
                nonlocal tick_calls
                tick_calls += 1
                return True

            yield _tick

        return _cm()

    assert attention.wait(rid, lambda: False, poll=5.0, sleep=lambda _s: None, wait_hook=hook) is True
    assert tick_calls == 0

    rid2 = attention.request("login", "Workday", "https://x.example", "sign in", profile=P)
    assert attention.wait(
        rid2,
        lambda: False,
        poll=5.0,
        sleep=lambda _s: None,
        now=lambda: time.time() + 3600,
        wait_hook=hook,
    ) is False
    assert tick_calls == 0


def test_attention_wait_hook_fast_polls_and_survives_hook_errors():
    rid = attention.request("login", "Workday", "https://x.example", "sign in", profile=P)
    sleeps = []
    states = iter([True, False, True])
    ticks = 0

    def hook(_rid):
        @contextmanager
        def _cm():
            nonlocal ticks

            def _tick():
                nonlocal ticks
                ticks += 1
                if ticks == 2:
                    raise RuntimeError("transient viewer glitch")
                return next(states)

            yield _tick

        return _cm()

    checks = iter([False, False, False, True])
    assert attention.wait(
        rid,
        lambda: next(checks),
        poll=5.0,
        sleep=sleeps.append,
        wait_hook=hook,
    )
    assert sleeps == [0.35, 5.0, 5.0]


def test_api_endpoints_auth_204_200_304_422_429_404(monkeypatch):
    client = TestClient(api.create_app())
    rid = attention.request("human_check", "Example", "https://example.com/j", "verify", profile=P)
    otp_rid = attention.request("otp", "Example", "https://example.com/j", "code", profile=P)

    assert client.get(f"/api/v1/attention/{rid}/view/frame").status_code == 401
    assert client.post(f"/api/v1/attention/{rid}/view/input", json={"type": "key", "key": "Enter"}).status_code == 401
    assert client.get(f"/api/v1/attention/{otp_rid}/view/frame", headers=_auth()).status_code == 404
    assert client.get("/api/v1/attention/999999/view/frame", headers=_auth()).status_code == 404

    # 204 before session or frame exists
    r204 = client.get(f"/api/v1/attention/{rid}/view/frame", headers=_auth())
    assert r204.status_code == 204
    assert r204.headers["x-session-state"] == "waiting"

    # Input returns 404 before active session exists
    assert client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "key", "key": "Enter"},
    ).status_code == 404

    d = _activate(rid)
    r_starting = client.get(f"/api/v1/attention/{rid}/view/frame", headers=_auth())
    assert r_starting.status_code == 204
    assert r_starting.headers["x-session-state"] == "starting"
    remote_view._set_capture_error(rid, "capture_failed")
    r_err = client.get(f"/api/v1/attention/{rid}/view/frame", headers=_auth())
    assert r_err.status_code == 204
    assert r_err.headers["x-capture-error"] == "capture_failed"
    jpeg = b"\xff\xd8\xff\xe0framebytes"
    etag = remote_view.write_frame(
        rid,
        jpeg,
        width=1280,
        height=780,
        url="https://user:pw@example.com/form?token=topsecret",
        title="Security — Check",
    )
    r200 = client.get(f"/api/v1/attention/{rid}/view/frame", headers=_auth())
    assert r200.status_code == 200
    assert r200.headers["content-type"] == "image/jpeg"
    assert r200.content == jpeg
    assert r200.headers["etag"] == f'"{etag}"'
    remote_view._set_capture_error(rid, "capture_failed")
    failed = client.get(
        f"/api/v1/attention/{rid}/view/frame",
        headers={**_auth(), "If-None-Match": f'"{etag}"'},
    )
    assert failed.status_code == 204
    assert failed.headers["x-session-state"] == "active"
    assert failed.headers["x-capture-error"] == "capture_failed"
    remote_view.write_frame(rid, jpeg, width=1280, height=780,
                            url="https://example.com/form", title="Security — Check")
    assert remote_view.session_state(rid)["capture_error"] == ""
    assert r200.headers["x-page-url"] == "https://example.com/form"

    r304 = client.get(
        f"/api/v1/attention/{rid}/view/frame",
        headers={**_auth(), "If-None-Match": f'"{etag}"'},
    )
    assert r304.status_code == 304

    assert client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "nav", "action": "javascript:alert(1)"},
    ).status_code == 422

    r_ok = client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "click", "x": 0.25, "y": 0.75},
    )
    assert r_ok.status_code == 200 and r_ok.json() == {"queued": True, "type": "click"}

    (d / "cmds.jsonl").write_bytes(b"a" * remote_view.MAX_QUEUE_BYTES)
    assert client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "key", "key": "Enter"},
    ).status_code == 429

    def _timeout(*_a, **_kw):
        raise TimeoutError("lock busy")

    monkeypatch.setattr(remote_view, "enqueue_command", _timeout)
    assert client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "key", "key": "Enter"},
    ).status_code == 429

    assert attention.resolve(rid, "done")
    r_done = client.get(f"/api/v1/attention/{rid}/view/frame", headers=_auth())
    assert r_done.status_code == 404
    assert "Completed" in r_done.json()["detail"]
    assert client.post(
        f"/api/v1/attention/{rid}/view/input",
        headers=_auth(),
        json={"type": "key", "key": "Enter"},
    ).status_code == 404

    rid_skip = attention.request("human_check", "Example", "https://example.com/j2", "verify", profile=P)
    assert attention.resolve(rid_skip, "skipped")
    r_skip = client.get(f"/api/v1/attention/{rid_skip}/view/frame", headers=_auth())
    assert r_skip.status_code == 404
    assert "skipped" in r_skip.json()["detail"]


def test_viewer_active_respects_max_age():
    rid = 15
    assert remote_view.viewer_active(rid) is False
    remote_view.touch_viewer(rid)
    assert remote_view.viewer_active(rid, max_age=10.0) is True
    ts = remote_view.session_dir(rid) / "viewer.ts"
    old = time.time() - 30
    os.utime(ts, (old, old))
    assert remote_view.viewer_active(rid, max_age=10.0) is False
