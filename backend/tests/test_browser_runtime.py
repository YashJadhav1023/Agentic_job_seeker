"""Native browser discovery stays offline and never accepts a different revision."""
from types import SimpleNamespace

import pytest

import browser_runtime


def runtime(path):
    return SimpleNamespace(chromium=SimpleNamespace(executable_path=str(path)))


def test_explicit_executable_is_checked(tmp_path, monkeypatch):
    custom = tmp_path / "chrome.exe"
    monkeypatch.setenv("JOBHUB_CHROME", str(custom))
    with pytest.raises(RuntimeError, match="JOBHUB_CHROME"):
        browser_runtime.executable(runtime(tmp_path / "missing"))
    custom.write_bytes(b"fixture")
    assert browser_runtime.executable(runtime(tmp_path / "missing")) == str(custom)


def test_windows_uses_matching_native_cache_when_bundle_is_linux(tmp_path, monkeypatch):
    bundled = tmp_path / "bundle" / "chromium-1248" / "chrome-linux64" / "chrome"
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b"linux fixture")
    native = tmp_path / "local" / "ms-playwright" / "chromium-1248" / "chrome-win64" / "chrome.exe"
    native.parent.mkdir(parents=True)
    native.write_bytes(b"windows fixture")
    monkeypatch.setattr(browser_runtime, "os", SimpleNamespace(name="nt", environ={"LOCALAPPDATA": str(tmp_path / "local")}))
    assert browser_runtime.executable(runtime(bundled)) == str(native)


def test_missing_revision_does_not_choose_an_unrelated_browser(tmp_path, monkeypatch):
    old = tmp_path / "ms-playwright" / "chromium-1000" / "chrome-win64" / "chrome.exe"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old fixture")
    monkeypatch.setattr(browser_runtime, "os", SimpleNamespace(name="nt", environ={"LOCALAPPDATA": str(tmp_path)}))
    with pytest.raises(RuntimeError, match="playwright install chromium"):
        browser_runtime.executable(runtime(tmp_path / "bundle" / "chromium-1248" / "chrome-win64" / "chrome.exe"))
