"""TDD tests for Naukri Chromium --disable-http2 compatibility flag."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))

import browser_runtime
import session_check


def test_launch_args_disables_http2_only_for_naukri():
    assert "--disable-http2" in browser_runtime.launch_args("naukri")
    assert "--disable-http2" in browser_runtime.launch_args("Naukri")
    assert "--password-store=basic" in browser_runtime.launch_args("naukri")
    assert browser_runtime.launch_args("naukri", base=()) == ["--disable-http2"]
    assert "--disable-http2" not in browser_runtime.launch_args("linkedin")
    assert "--disable-http2" not in browser_runtime.launch_args("indeed")
    assert "--disable-http2" not in browser_runtime.launch_args(None)


def test_session_check_passes_disable_http2_for_naukri(monkeypatch, tmp_path):
    captured = {}

    class FakePage:
        url = "https://www.naukri.com/mnjuser/homepage"
        def goto(self, *a, **k):
            return type("R", (), {"status": 200})()
        def wait_for_timeout(self, *a, **k):
            pass
        def title(self):
            return "Home | Mynaukri"

    class FakeCtx:
        pages = [FakePage()]
        def new_page(self):
            return self.pages[0]
        def close(self):
            pass

    class FakeChromium:
        def launch_persistent_context(self, path, **kwargs):
            captured["args"] = kwargs.get("args")
            return FakeCtx()

    class FakePW:
        chromium = FakeChromium()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass

    import playwright.sync_api as pw_sync
    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: FakePW())
    monkeypatch.setattr(browser_runtime, "executable", lambda p: "/usr/bin/chromium")
    monkeypatch.setattr(session_check, "_profile_dir", lambda platform: tmp_path / platform)

    out = session_check._open_page("naukri", "https://www.naukri.com/mnjuser/homepage", timeout_ms=5000)
    assert out["status"] == 200
    assert "--disable-http2" in (captured.get("args") or [])
    assert "--password-store=basic" in (captured.get("args") or [])


def test_login_helper_passes_disable_http2_for_naukri(monkeypatch, tmp_path):
    import login_helper
    captured = {}

    class FakeProc:
        returncode = 0
        def poll(self):
            return 0
        def wait(self, timeout=None):
            return 0

    class FakePW:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass

    import playwright.sync_api as pw_sync
    monkeypatch.setattr(pw_sync, "sync_playwright", lambda: FakePW())
    monkeypatch.setattr(browser_runtime, "executable", lambda p: "/usr/bin/chromium")
    monkeypatch.setattr(login_helper, "ROOT", tmp_path)
    monkeypatch.setattr(login_helper, "has_cookie", lambda *a, **k: True)
    monkeypatch.setattr(login_helper, "saved", lambda d: True)
    monkeypatch.setattr(
        login_helper.subprocess,
        "Popen",
        lambda args, **kw: (captured.setdefault("args", list(args)), FakeProc())[1],
    )

    rc = login_helper.main("naukri")
    assert rc == 0
    assert "--disable-http2" in captured["args"]
    assert login_helper.URLS["naukri"] in captured["args"]
