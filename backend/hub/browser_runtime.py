"""Resolve the installed Chromium for the host, including Windows development."""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent

_OPT_PW_BROWSERS = Path("/opt/pw-browsers")


def executable(playwright) -> str:
    explicit = os.environ.get("JOBHUB_CHROME")
    if explicit:
        candidate = Path(explicit).expanduser()
        if not candidate.is_file():
            raise RuntimeError("JOBHUB_CHROME does not point to an installed browser executable")
        return str(candidate)
    configured = Path(playwright.chromium.executable_path)
    if configured.is_file() and (os.name != "nt" or configured.suffix.lower() == ".exe"):
        return str(configured)
    revision = next((part for part in configured.parts if re.fullmatch(r"chromium-\d+", part)), "")
    if os.name == "nt":
        cache = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ms-playwright"
        suffixes = ("chrome-win64/chrome.exe", "chrome-win/chrome.exe")
    elif sys.platform == "darwin":
        cache = Path.home() / "Library" / "Caches" / "ms-playwright"
        suffixes = ("chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                    "chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                    "chrome-mac/Chromium.app/Contents/MacOS/Chromium")
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "ms-playwright"
        suffixes = ("chrome-linux64/chrome", "chrome-linux/chrome")
    if revision:
        for suffix in suffixes:
            candidate = cache / revision / suffix
            if candidate.is_file():
                return str(candidate)
    raise RuntimeError("Chromium is not installed for this host. Run python -m playwright install chromium in the backend environment, or set JOBHUB_CHROME.")


def installed_executable() -> str:
    """Inspect Playwright's configured revision without opening a browser window."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        return executable(playwright)


def subprocess_browsers_path(root: Path | None = None) -> str:
    """Preserve PLAYWRIGHT_BROWSERS_PATH when set (or /opt/pw-browsers in containers) instead of hardcoding .browsers."""
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if configured:
        return configured
    if _OPT_PW_BROWSERS.is_dir():
        return str(_OPT_PW_BROWSERS)
    base = root if root is not None else ROOT
    return str(Path(base) / ".browsers")


def launch_args(
    platform: str | None = None,
    *,
    base: tuple[str, ...] = ("--password-store=basic",),
    visible: bool = False,
    memory_saver: bool = False,
) -> list[str]:
    """Return Chromium launch flags; disables HTTP/2 for Naukri and keeps visible windows inside Xvfb 1280x900."""
    args = list(base)
    if (platform or "").strip().lower() == "naukri" and "--disable-http2" not in args:
        args.append("--disable-http2")
    if memory_saver and os.name != "nt":
        for flag in (
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-extensions",
            "--disable-background-networking",
            "--renderer-process-limit=2",
        ):
            if flag not in args:
                args.append(flag)
    if visible:
        for flag in ("--window-position=0,0", "--window-size=1280,870"):
            if not any(a.startswith(flag.split("=", 1)[0] + "=") for a in args):
                args.append(flag)
        if os.name != "nt" and "--disable-dev-shm-usage" not in args:
            args.append("--disable-dev-shm-usage")
    return args
