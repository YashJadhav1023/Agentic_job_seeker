import json
import subprocess

import pytest

import obscura_client as oc


def test_disabled_env(monkeypatch):
    monkeypatch.setenv("JOBHUB_DISABLE_OBSCURA", "1")
    assert oc.is_obscura_available() is False
    assert oc.is_cli_available() is False


def test_offline_tcp_check(monkeypatch):
    monkeypatch.delenv("JOBHUB_DISABLE_OBSCURA", raising=False)
    def refuse(*a, **k):
        raise OSError("refused")
    monkeypatch.setattr(oc.socket, "create_connection", refuse)
    assert oc.is_obscura_available() is False


def test_cli_available(monkeypatch):
    monkeypatch.delenv("JOBHUB_DISABLE_OBSCURA", raising=False)
    monkeypatch.setattr(oc.shutil, "which", lambda b: "/usr/local/bin/obscura")
    assert oc.is_cli_available() is True
    monkeypatch.setattr(oc.shutil, "which", lambda b: None)
    assert oc.is_cli_available() is False


def test_storage_state_missing_platform():
    assert oc.get_storage_state_path("nonexistent_platform_xyz") is None


def test_storage_state_existing_and_chmod(tmp_path, monkeypatch):
    monkeypatch.setattr(oc, "ROOT", tmp_path)
    profiles = tmp_path / ".profiles"
    profiles.mkdir()
    state = profiles / "testplat_state.json"
    state.write_text(json.dumps({"cookies": [{"name": "t", "value": "1"}]}))
    state.chmod(0o644)
    assert oc.get_storage_state_path("testplat") == state
    if oc.os.name != "nt":
        assert state.stat().st_mode & 0o777 == 0o600


def test_sync_context_fallback_when_disabled(monkeypatch):
    monkeypatch.setenv("JOBHUB_DISABLE_OBSCURA", "1")
    assert oc.sync_obscura_context(object(), "naukri") is None


def test_sync_context_fallback_on_cdp_error(monkeypatch):
    monkeypatch.setattr(oc, "is_obscura_available", lambda: True)
    class P:
        class chromium:
            @staticmethod
            def connect_over_cdp(url):
                raise RuntimeError("cdp down")
    assert oc.sync_obscura_context(P(), "naukri") is None


@pytest.mark.anyio
async def test_async_context_fallback_when_disabled(monkeypatch):
    monkeypatch.setenv("JOBHUB_DISABLE_OBSCURA", "1")
    assert await oc.async_obscura_context(object(), "linkedin") is None


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://10.0.0.5/jobs", "http://169.254.169.254/", "http://user:pw@example.com/",
    "file:///etc/passwd", "ftp://example.com/",
])
def test_fetch_rejects_unsafe_urls_without_running_cli(monkeypatch, url):
    monkeypatch.setattr(oc.subprocess, "run", lambda *a, **k: pytest.fail("CLI must not run"))
    with pytest.raises(RuntimeError):
        oc.fetch_rendered_html(url)


def test_fetch_invokes_cli_without_stealth(monkeypatch):
    import career_scan
    monkeypatch.setattr(career_scan, "_resolve_public_ip", lambda u: "93.184.216.34")
    monkeypatch.setattr(oc, "is_cli_available", lambda: True)
    seen = {}

    class _FakeProc:
        def __init__(self, cmd, stdout=None, stderr=None):
            seen["cmd"] = cmd
            import io
            self.stdout = io.BytesIO(b"<html>ok</html>")
            self.stderr = io.BytesIO(b"")
        def wait(self, timeout=None):
            seen["timeout"] = timeout
            return 0
        def kill(self): pass

    monkeypatch.setattr(oc.subprocess, "Popen", _FakeProc)
    assert oc.fetch_rendered_html("https://example.com/careers", timeout=7) == "<html>ok</html>"
    cmd = seen["cmd"]
    assert cmd[1] == "fetch" and cmd[2] == "--proxy" and cmd[3].startswith("http://127.0.0.1:")
    assert cmd[4:] == ["--dump", "html", "https://example.com/careers"]
    assert not any("stealth" in a for a in cmd)
    assert seen["timeout"] == 7


def test_ssrf_proxy_blocks_loopback_and_metadata():
    import urllib.parse
    with oc._ephemeral_ssrf_proxy() as proxy_url:
        port = urllib.parse.urlsplit(proxy_url).port
        for target in ("127.0.0.1:9222", "169.254.169.254:80", "10.0.0.5:443"):
            with oc.socket.create_connection(("127.0.0.1", port), timeout=3) as s:
                s.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode("ascii"))
                resp = s.recv(1024).decode("latin-1", "replace")
            assert resp.startswith("HTTP/1.1 403"), (target, resp)


def test_fetch_errors_become_runtime_error(monkeypatch):
    import career_scan
    import io
    monkeypatch.setattr(career_scan, "_resolve_public_ip", lambda u: "93.184.216.34")
    monkeypatch.setattr(oc, "is_cli_available", lambda: True)

    class _TimeoutProc:
        def __init__(self, cmd, stdout=None, stderr=None):
            self.stdout = io.BytesIO(b"")
            self.stderr = io.BytesIO(b"")
            self.killed = False
        def wait(self, timeout=None):
            if not self.killed:
                raise subprocess.TimeoutExpired("obscura", 1)
            return -9
        def kill(self):
            self.killed = True

    monkeypatch.setattr(oc.subprocess, "Popen", _TimeoutProc)
    with pytest.raises(RuntimeError):
        oc.fetch_rendered_html("https://example.com/")

    class _FailProc:
        def __init__(self, cmd, stdout=None, stderr=None):
            self.stdout = io.BytesIO(b"")
            self.stderr = io.BytesIO(b"bad\n")
        def wait(self, timeout=None):
            return 2
        def kill(self): pass

    monkeypatch.setattr(oc.subprocess, "Popen", _FailProc)
    with pytest.raises(RuntimeError):
        oc.fetch_rendered_html("https://example.com/")


def test_cdp_endpoint_info_is_loopback(monkeypatch):
    monkeypatch.setattr(oc, "is_obscura_available", lambda: True)
    info = oc.cdp_endpoint_info()
    assert info["loopback_only"] is True
    assert info["ws_url"].startswith("ws://127.0.0.1:")


def test_screencast_spec_and_start():
    assert oc.screencast_frame_spec() == {"format": "jpeg", "quality": 60, "maxWidth": 720, "maxHeight": 1280}
    calls = []
    class Session:
        def send(self, method, params):
            calls.append((method, params))
    spec = oc.start_screencast_cdp(Session())
    assert spec == {"format": "jpeg", "quality": 60, "maxWidth": 720, "maxHeight": 1280}
    assert calls == [("Page.startScreencast", spec)]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/123", True),
        ("https://jobs.icims.com/jobs/1234", True),
        ("https://career4.successfactors.com/career?company=acme", True),
        ("https://jobs.smartrecruiters.com/Acme/123", True),
        ("https://docs.google.com/forms/d/e/123/viewform", True),
        ("https://forms.gle/abc123", True),
        ("https://boards.greenhouse.io/acme/jobs/1", False),
        ("https://jobs.lever.co/acme/1", False),
        ("https://docs.google.com/document/d/123", False),
        ("https://evilworkday.com.example.org/jobs", False),
    ],
)
def test_career_apply_requires_chromium(url, expected):
    import career_apply

    assert career_apply.requires_chromium(url) is expected


def test_memory_saver_launch_args_are_opt_in(monkeypatch):
    import browser_runtime

    monkeypatch.setattr(browser_runtime.os, "name", "posix")
    default_args = browser_runtime.launch_args()
    assert "--renderer-process-limit=2" not in default_args
    saver_args = browser_runtime.launch_args(memory_saver=True)
    for flag in (
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-background-networking",
        "--renderer-process-limit=2",
    ):
        assert flag in saver_args


def test_run_batch_routes_complex_ats_and_retries_obscura_failures(monkeypatch, tmp_path):
    import career_apply
    import obscura_client
    import selected_apply
    import playwright.sync_api as pw_sync

    launches = []

    class DummyCtx:
        def set_default_timeout(self, _): pass
        def set_default_navigation_timeout(self, _): pass
        def close(self): pass

    class DummyBrowser:
        def __init__(self, use_obscura):
            self.use_obscura = use_obscura
        def new_context(self, **kw):
            return DummyCtx()
        def close(self): pass

    class DummyPW:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        class chromium:
            @staticmethod
            def connect_over_cdp(url):
                launches.append("obscura")
                return DummyBrowser(True)
            @staticmethod
            def launch(**kw):
                launches.append("chromium")
                return DummyBrowser(False)

    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: DummyPW())
    monkeypatch.setattr(obscura_client, "is_obscura_available", lambda: True)
    monkeypatch.setattr(career_apply, "make_human", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_account", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda *a: None)
    monkeypatch.setattr(selected_apply, "clear_job_marks", lambda *a: None)
    monkeypatch.setattr(career_apply.time, "sleep", lambda *a: None)

    import browser_runtime
    monkeypatch.setattr(browser_runtime, "executable", lambda p: "chromium")

    seen = []
    def fake_apply_one(ctx, j, *a, **kw):
        seen.append(j["url"])
        # First pass on greenhouse fails with unsupported_control (no submit attempt) -> retry on Chromium
        if len(seen) == 1:
            return {"job_id": j["id"], "status": "unresolved", "reason_code": "unsupported_control", "submission_attempted": False}
        return {"job_id": j["id"], "status": "dry_filled", "submission_attempted": False}

    monkeypatch.setattr(career_apply, "apply_one", fake_apply_one)
    monkeypatch.setattr(career_apply, "ROOT", tmp_path)

    jobs = [
        {"id": "g1", "url": "https://boards.greenhouse.io/acme/jobs/1", "title": "SRE", "company": "Acme"},
        {"id": "w1", "url": "https://acme.wd5.myworkdayjobs.com/en-US/jobs/1", "title": "DevOps", "company": "Acme"},
    ]
    recorded = []
    out = career_apply.run_batch(
        {"applicant": {}},
        jobs,
        dry=True,
        pause=(0, 0),
        emit=lambda *_: None,
        on_result=lambda j, r: recorded.append((j["id"], r["status"])),
    )
    assert launches == ["obscura", "chromium"]
    assert seen == [
        "https://boards.greenhouse.io/acme/jobs/1",
        "https://boards.greenhouse.io/acme/jobs/1",
        "https://acme.wd5.myworkdayjobs.com/en-US/jobs/1",
    ]
    assert [r["status"] for r in out] == ["dry_filled", "dry_filled"]
    assert recorded == [("g1", "dry_filled"), ("w1", "dry_filled")]
