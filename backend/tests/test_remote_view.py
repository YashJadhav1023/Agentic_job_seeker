import base64
import json
import os
import stat
import threading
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
    assert r_ok.status_code == 200 and r_ok.json() == {"ok": True, "seq": None, "queued": True, "type": "click"}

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


# --- live window: held requests, batches, richer input, change-driven frames ---------------------------------------


class _CastCdp(_FakeCdp):
    """Accepts the screencast calls and lets a test push frames."""

    def __init__(self, jpeg: bytes):
        super().__init__(jpeg)
        self.sent, self.handler = [], None

    def on(self, event, handler):
        assert event == "Page.screencastFrame"
        self.handler = handler

    def send(self, method, params=None):
        self.sent.append((method, params or {}))
        if method == "Page.captureScreenshot":
            return {"data": base64.b64encode(self.jpeg + str(params["quality"]).encode()).decode("ascii")}
        if method == "Page.getLayoutMetrics":
            return {"cssVisualViewport": {"pageX": 0, "pageY": 40}}
        return {}

    def push(self, data: bytes):
        data = data.ljust(20_000, b".")  # an ordinary frame: the size gives no reason to change the settings
        self.handler({"data": base64.b64encode(data).decode("ascii"), "sessionId": len(self.sent)})

    def count(self, method):
        return sum(1 for name, _ in self.sent if name == method)


def _cast_page(jpeg=b"\xff\xd8\xff\xe0shot"):
    page = _FakePage()
    page.cdp = _CastCdp(jpeg)
    return page


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(t=1000.0)
    monkeypatch.setattr(remote_view.time, "monotonic", lambda: now.t)
    return now


def _stream(rid):
    _activate(rid)
    page = _cast_page()
    return page, remote_view._Stream(rid, page, page.cdp)


@pytest.mark.parametrize("cmd,want", [
    ({"type": "dblclick", "x": 0.5, "y": 2}, {"type": "dblclick", "x": 0.5, "y": 1.0}),
    ({"type": "longpress", "x": 0, "y": 0.1}, {"type": "longpress", "x": 0.0, "y": 0.1}),
    ({"type": "drag", "x": 0.1, "y": 0.2, "x2": 0.3, "y2": 9, "js": "x"},
     {"type": "drag", "x": 0.1, "y": 0.2, "x2": 0.3, "y2": 1.0}),
    ({"type": "scroll", "x": 0.1, "y": 0.2, "dy": 5000}, {"type": "scroll", "x": 0.1, "y": 0.2, "dx": 0.0, "dy": 2000.0}),
    ({"type": "paste", "text": "abc"}, {"type": "paste", "text": "abc"}),
    ({"type": "clear"}, {"type": "clear"}),
    ({"type": "key", "key": "Shift+Tab"}, {"type": "key", "key": "Shift+Tab"}),
    ({"type": "nav", "action": "forward"}, {"type": "nav", "action": "forward"}),
])
def test_new_commands_are_validated_and_reduced_to_known_fields(cmd, want):
    assert remote_view.validate_command(cmd) == want


@pytest.mark.parametrize("bad", [
    {"type": "drag", "x": 0.1, "y": 0.2, "x2": 0.3},
    {"type": "scroll", "dx": 0, "dy": 10},
    {"type": "paste", "text": "a" * (remote_view.MAX_TEXT_LEN + 1)},
    {"type": "key", "key": "Ctrl+V"},
    {"type": "key", "key": "Control+a"},
])
def test_new_commands_reject_bad_input(bad):
    with pytest.raises(ValueError):
        remote_view.validate_command(bad)


def test_new_commands_reach_the_page():
    log = []

    def rec(name):
        return lambda *a, **k: log.append((name, *a, *k.values()))

    page = SimpleNamespace(
        mouse=SimpleNamespace(**{n: rec(n) for n in ("click", "dblclick", "move", "down", "up", "wheel")}),
        keyboard=SimpleNamespace(press=rec("press"), type=rec("type"), insert_text=rec("insert")),
        go_forward=lambda **k: log.append(("forward",)), wait_for_timeout=lambda ms: log.append(("hold", ms)))

    def run(**cmd):
        log.clear()
        remote_view.apply_command(page, remote_view.validate_command(cmd), width=1000, height=500)
        return list(log)

    assert run(type="dblclick", x=0.5, y=0.5) == [("dblclick", 500.0, 250.0)]
    assert run(type="longpress", x=0.1, y=0.1) == [("move", 100.0, 50.0), ("down",), ("hold", 700.0), ("up",)]
    assert run(type="drag", x=0.1, y=0.1, x2=0.2, y2=1) == [
        ("move", 100.0, 50.0), ("down",), ("move", 200.0, 499.0, 12), ("up",)]
    assert run(type="scroll", x=0.1, y=0.1, dy=80) == [("move", 100.0, 50.0), ("wheel", 0.0, 80.0)]
    assert run(type="clear") == [("press", "ControlOrMeta+a"), ("press", "Delete")]
    assert run(type="key", key="Ctrl+Z") == [("press", "ControlOrMeta+z")]
    assert run(type="nav", action="forward") == [("forward",)]
    # a code is typed key by key (one box per digit); other text is inserted
    assert run(type="paste", text="482913") == [("type", "482913")]
    assert run(type="paste", text="Pune 411001") == [("insert", "Pune 411001")]


def test_drag_releases_the_button_when_the_move_fails():
    ups = []

    def move(x, y, steps=0):
        if steps:
            raise RuntimeError("navigated")

    page = SimpleNamespace(mouse=SimpleNamespace(move=move, down=lambda: None, up=lambda: ups.append(1)))
    with pytest.raises(RuntimeError):
        remote_view.apply_command(page, {"type": "drag", "x": 0, "y": 0, "x2": 1, "y2": 1}, width=10, height=10)
    assert ups == [1]


def test_batch_keeps_order_and_a_resent_batch_is_applied_once():
    rid = 41
    _activate(rid)
    batch = [{"type": "text", "text": "line\u2028two \u0928\u092e"}, {"type": "key", "key": "Tab"}, {"type": "clear"}]
    assert remote_view.enqueue_batch(rid, batch, 7)["duplicate"] is False
    assert remote_view.enqueue_batch(rid, batch, 7)["duplicate"] is True  # its reply was lost, the app sent it again
    assert remote_view.enqueue_batch(rid, [{"type": "key", "key": "Enter"}], 8)["duplicate"] is False
    assert remote_view.drain_commands(rid) == [*batch, {"type": "key", "key": "Enter"}]
    assert remote_view.enqueue_batch(rid, batch, 7)["duplicate"] is True  # also after it was applied
    assert remote_view.drain_commands(rid) == []
    # A reopened window counts from the start again: other commands under a used number are new input.
    assert remote_view.enqueue_batch(rid, [{"type": "key", "key": "Home"}], 7)["duplicate"] is False


def test_batch_is_all_or_nothing_and_bounded():
    rid = 42
    d = _activate(rid)
    good = {"type": "key", "key": "Tab"}
    for bad, seq in (([], 1), ("x", 1), ([good] * 21, 1), ([good, {"type": "eval"}], 1), ([good], -1), ([good], True)):
        with pytest.raises(ValueError):
            remote_view.enqueue_batch(rid, bad, seq)
    assert not (d / "cmds.jsonl").exists()
    # the largest valid batch always fits an empty queue
    remote_view.enqueue_batch(rid, [{"type": "text", "text": "\U0001f600" * remote_view.MAX_TEXT_LEN}] * 20, 2)
    assert len(remote_view.drain_commands(rid)) == 20


def test_a_refused_batch_can_be_sent_again(monkeypatch):
    rid = 43
    _activate(rid)
    batch = [{"type": "key", "key": "Tab"}]
    real = remote_view._append_locked
    monkeypatch.setattr(remote_view, "_append_locked", lambda *a: (_ for _ in ()).throw(RuntimeError("busy")))
    with pytest.raises(RuntimeError):
        remote_view.enqueue_batch(rid, batch, 1)
    monkeypatch.setattr(remote_view, "_append_locked", real)
    assert remote_view.enqueue_batch(rid, batch, 1)["duplicate"] is False
    assert remote_view.drain_commands(rid) == batch


def test_input_rate_is_limited_and_recovers(clock):
    rid = 44
    _activate(rid)
    batch = [{"type": "key", "key": "Tab"}] * 20
    with pytest.raises(RuntimeError, match="too many"):
        for seq in range(10):
            remote_view.enqueue_batch(rid, batch, seq)
    assert len(remote_view.drain_commands(rid)) == 80
    clock.t += 2
    assert remote_view.enqueue_batch(rid, batch, 50)["duplicate"] is False


def test_typed_text_leaves_no_trace(capsys):
    rid = 45
    page = _FakePage()
    page.keyboard.insert_text = lambda _t: (_ for _ in ()).throw(RuntimeError("hunter2-secret"))
    with remote_view.session(rid, page) as tick:
        remote_view.enqueue_batch(rid, [{"type": "text", "text": "hunter2-secret"}], 1)
        assert tick() is True
        left = b"".join(p.read_bytes() for p in remote_view.session_dir(rid).iterdir() if p.is_file())
        assert b"hunter2" not in left
    assert "hunter2" not in capsys.readouterr().out


def test_nap_serves_input_and_ends_when_a_viewer_arrives():
    rid = 46
    page = _FakePage()
    waits = []

    def wait(ms):
        waits.append(ms)
        if len(waits) == 2:
            remote_view.enqueue_command(rid, {"type": "key", "key": "Enter"})

    page.wait_for_timeout = wait
    with remote_view.session(rid, page) as tick:
        started = time.monotonic()
        tick.nap(30)  # nobody watches yet: it returns as soon as the first input arrives
        assert time.monotonic() - started < 20 and max(waits) == 250
        assert page.pressed == []
        page.wait_for_timeout = lambda ms: time.sleep(ms / 1000)
        tick.nap(0.05)
        assert page.pressed == ["Enter"]


def test_attention_wait_uses_the_tick_nap():
    rid = attention.request("login", "Workday", "https://x.example", "sign in", profile=P)
    naps, states, checks = [], iter([True, False, True]), iter([False, False, True])

    @contextmanager
    def hook(_rid):
        def tick():
            return next(states)
        tick.nap = naps.append
        yield tick

    assert attention.wait(rid, lambda: next(checks), poll=5.0, sleep=lambda _s: pytest.fail("slept"), wait_hook=hook)
    assert naps == [0.7, 5.0]


def test_stream_costs_nothing_while_the_page_is_still(clock):
    page, stream = _stream(51)
    stream.start_viewing()
    stream.step_once()  # the stored frame may be old: one look at once
    page.cdp.push(b"A")
    clock.t += 0.05
    stream.step_once()
    assert stream.shown[0] == "cast"
    clock.t += 1.0
    stream.step_once()
    assert stream.shown[0] == "sharp"  # at rest: one clearer picture
    before = page.cdp.count("Page.captureScreenshot")
    for _ in range(200):  # four quiet seconds
        clock.t += 0.02
        stream.step_once()
    assert page.cdp.count("Page.captureScreenshot") == before
    stream.stop_viewing()
    assert page.cdp.sent[-1][0] == "Page.stopScreencast"


def test_stream_shows_a_change_at_once_and_looks_itself_when_the_stream_is_silent(clock):
    page, stream = _stream(52)
    stream.start_viewing()
    page.cdp.push(b"A")
    stream.step_once()
    stream.input_applied()
    page.cdp.push(b"B")
    clock.t += 0.03
    stream.step_once()
    assert remote_view.read_frame(52)["jpeg"].startswith(b"B.")
    assert stream.probe_at > clock.t + 1  # no extra screenshot
    clock.t += 2
    stream.step_once()
    assert stream.shown[0] == "sharp"
    page.cdp.jpeg = b"\xff\xd8\xff\xe0scrolled"
    stream.input_applied()
    clock.t += 0.3
    stream.step_once()
    assert remote_view.read_frame(52)["jpeg"].startswith(b"\xff\xd8\xff\xe0scrolled")


def test_blinking_cursor_is_not_sent_over_and_over(clock, monkeypatch):
    page, stream = _stream(53)
    writes = []
    monkeypatch.setattr(remote_view, "write_frame", lambda rid, jpeg, **k: writes.append(jpeg.rstrip(b".")))
    stream.start_viewing()
    for i in range(1500):  # 30 s, the picture flips every half second
        if i % 25 == 0:
            page.cdp.push(b"on" if (i // 25) % 2 else b"off")
        clock.t += 0.02
        stream.step_once()
    assert len(writes) <= 6
    # a picture seen before that stays is shown again
    page.cdp.push(b"new")
    clock.t += 0.02
    stream.step_once()
    page.cdp.push(b"on")
    for _ in range(50):
        clock.t += 0.02
        stream.step_once()
    assert writes[-2:][0] == b"on" or writes[-1] == b"on"


def test_moving_frames_shrink_to_the_budget_and_follow_the_viewer_wishes(clock):
    page, stream = _stream(54)
    stream.start_viewing()

    def cast():
        return [p for m, p in page.cdp.sent if m == "Page.startScreencast"][-1]

    first = cast()
    for i in range(8):
        page.cdp.push(b"x" * 90_000 + bytes([i]))
        clock.t += 0.1
        stream.step_once()
    assert cast()["maxWidth"] < first["maxWidth"] and cast()["quality"] < first["quality"]
    assert stream.step == len(remote_view._STEPS) - 1
    remote_view.read_frame(54, prefs=remote_view.view_prefs("high", 1000))
    stream.step_once()
    assert (cast()["maxWidth"], cast()["quality"]) == (1000, 55)
    clip = [p for m, p in page.cdp.sent if m == "Page.captureScreenshot"][-1]["clip"]
    assert clip["y"] == 40 and clip["scale"] == pytest.approx(1000 / 1280)
    # Chromium redraws the page at another scale for such a screenshot: the stream is off meanwhile, and the picture it
    # starts with again is not sent twice.
    page.cdp.push(b"now")
    clock.t += 0.1
    stream.step_once()
    stream.input_applied()
    clock.t += 0.3
    stream.step_once()
    assert stream.shown[0] == "fast"
    names = [m for m, _ in page.cdp.sent if "Ack" not in m]
    at = len(names) - 1 - names[::-1].index("Page.captureScreenshot")
    assert (names[at - 2], names[at + 1]) == ("Page.stopScreencast", "Page.startScreencast")
    shown = stream.shown
    page.cdp.push(b"now")
    clock.t += 0.1
    stream.step_once()
    assert stream.shown == shown


def test_view_prefs_are_bounded():
    assert remote_view.view_prefs("HIGH", 99999) == {"q": "high", "w": 4096}
    assert remote_view.view_prefs("nonsense", 5) == {"q": "auto", "w": 320}
    assert remote_view.view_prefs(None, -1) == {"q": "auto", "w": 0}


@pytest.fixture
def live(monkeypatch):
    client = TestClient(api.create_app(), headers=_auth())
    rid = attention.request("human_check", "Example", "https://example.com/j", "verify", profile=P)
    _activate(rid)
    etag = remote_view.write_frame(rid, b"one", width=1280, height=780)
    return SimpleNamespace(client=client, rid=rid, etag=etag, url=f"/api/v1/attention/{rid}/view")


def test_held_request_answers_when_a_newer_frame_is_written(live):
    timer = threading.Timer(0.4, lambda: remote_view.write_frame(live.rid, b"two", width=1280, height=780))
    timer.start()
    started = time.monotonic()
    r = live.client.get(live.url + "/frame?wait_ms=10000&q=low&w=700", headers={"If-None-Match": f'"{live.etag}"'})
    timer.join()
    assert r.status_code == 200 and r.content == b"two"
    assert 0.3 < time.monotonic() - started < 9
    assert r.headers["cache-control"] == "no-store"
    assert {"wait_ms", "batch", "seq", "drag"} <= set(r.headers["x-remote-features"].split(","))
    assert json.loads((remote_view.session_dir(live.rid) / "view.json").read_text()) == {"q": "low", "w": 700}


def test_held_request_ends_at_the_deadline_or_at_once_without_one(live):
    same = {"If-None-Match": f'"{live.etag}"'}
    started = time.monotonic()
    assert live.client.get(live.url + "/frame?wait_ms=600", headers=same).status_code == 304
    assert time.monotonic() - started >= 0.55
    assert live.client.get(live.url + "/frame", headers=same).status_code == 304  # an older app
    assert live.client.get(live.url + "/frame?wait_ms=10000").status_code == 200  # nothing known yet: no wait


def test_held_request_ends_when_the_owner_is_done_or_the_page_is_lost(live):
    same = {"If-None-Match": f'"{live.etag}"'}
    remote_view._set_capture_error(live.rid, "capture_failed")
    assert live.client.get(live.url + "/frame?wait_ms=9000", headers=same).status_code == 204
    remote_view.write_frame(live.rid, b"one", width=1280, height=780)
    timer = threading.Timer(0.3, lambda: attention.resolve(live.rid, "done"))
    timer.start()
    started = time.monotonic()
    r = live.client.get(live.url + "/frame?wait_ms=10000", headers=same)
    timer.join()
    assert r.status_code == 404 and "Completed" in r.json()["detail"]
    assert time.monotonic() - started < 9


def test_held_requests_are_capped(live, monkeypatch):
    monkeypatch.setattr(api, "MAX_VIEW_WAITERS", 0)
    started = time.monotonic()
    r = live.client.get(live.url + "/frame?wait_ms=10000", headers={"If-None-Match": f'"{live.etag}"'})
    assert r.status_code == 304 and time.monotonic() - started < 8


def test_input_endpoint_takes_batches_and_single_commands(live):
    body = {"commands": [{"type": "scroll", "x": 0.5, "y": 0.5, "dy": 200}, {"type": "key", "key": "Tab"}], "seq": 3}
    for _ in range(2):
        r = live.client.post(live.url + "/input", json=body)
        assert r.status_code == 200 and r.json()["ok"] is True and r.json()["seq"] == 3
        assert "batch" in r.headers["x-remote-features"]
    assert [c["type"] for c in remote_view.drain_commands(live.rid)] == ["scroll", "key"]
    assert live.client.post(live.url + "/input", json={"commands": [], "seq": 4}).status_code == 422
    assert live.client.post(live.url + "/input", json={"commands": [{"type": "eval", "js": "1"}]}).status_code == 422


BROWSER_PAGE = """<title>t</title><style>body{margin:0;height:3000px}</style>
<input id=a style="position:absolute;left:0;top:0;width:200px;height:40px">
<div id=b style="position:absolute;left:0;top:100px;width:200px;height:100px;background:blue"></div>
<p id=boxes style="position:absolute;left:300px;top:0"></p>
<script>for(let i=0;i<4;i++){const e=document.createElement('input');e.maxLength=1;e.size=1;
e.oninput=()=>e.nextSibling&&e.nextSibling.focus();boxes.append(e)}
window.seen=[];b.onclick=()=>seen.push('click');b.ondblclick=()=>seen.push('dbl');
b.onmousedown=e=>seen.push('down');b.onmousemove=e=>e.buttons&&seen.push('drag');</script>"""


def test_real_browser_input_changes_the_streamed_frame():
    from conftest import launch_chromium
    rid = 61
    for browser in launch_chromium():
        page = browser.new_context(viewport={"width": 800, "height": 600}).new_page()
        page.set_content(BROWSER_PAGE)
        with remote_view.session(rid, page) as tick:
            def send(*cmds):
                remote_view.enqueue_batch(rid, list(cmds))
                tick.nap(0.3)
                return remote_view.read_frame(rid)["meta"]["etag"]

            first = remote_view.read_frame(rid)
            assert first["jpeg"].startswith(b"\xff\xd8")
            tick()
            send({"type": "click", "x": 0.1, "y": 0.03}, {"type": "text", "text": "hello"})
            assert page.evaluate("a.value") == "hello"
            deadline = time.monotonic() + 20
            while remote_view.read_frame(rid)["meta"]["etag"] == first["meta"]["etag"] and time.monotonic() < deadline:
                tick.nap(0.2)
            assert remote_view.read_frame(rid)["meta"]["etag"] != first["meta"]["etag"]
            send({"type": "clear"})
            assert page.evaluate("a.value") == ""
            box = page.locator("#boxes input").first.bounding_box()
            send({"type": "click", "x": (box["x"] + 5) / 800, "y": (box["y"] + 5) / 600}, {"type": "paste", "text": "4829"})
            assert page.evaluate("[...boxes.children].map(e=>e.value).join('')") == "4829"
            send({"type": "dblclick", "x": 0.1, "y": 0.2},
                 {"type": "drag", "x": 0.05, "y": 0.2, "x2": 0.2, "y2": 0.25})
            seen = page.evaluate("seen")
            assert "dbl" in seen and "drag" in seen
            send({"type": "scroll", "x": 0.5, "y": 0.5, "dy": 400})
            page.wait_for_function("scrollY > 300")
