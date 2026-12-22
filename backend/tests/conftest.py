import sys
from pathlib import Path

import os

import pytest

os.environ.setdefault("JOBHUB_SCHEDULER", "0")  # no background scheduler thread in tests
os.environ.setdefault("JOBHUB_CAREEROPS", "0")  # autopilot runs in tests must not scan real job boards

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import core  # noqa: E402


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    """Every test gets its own empty hub DB and run dir; the real data/hub.db is never touched."""
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "RUNS", tmp_path)
    monkeypatch.setattr(core, "TOOLS", tmp_path)  # core.sync_applications must not import a local legacy bot DB
    return tmp_path


@pytest.fixture(autouse=True)
def isolate_smart_memory(tmp_path, monkeypatch):
    """Isolate smart_memory store to tmp_path, reset cached handles, and disable smart answers by default."""
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(tmp_path / "form_qa_qdrant"))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "0")
    import smart_memory
    smart_memory.reset_cache()
    yield
    smart_memory.reset_cache()


@pytest.fixture
def profile():
    """Real candidate profile. Point JOBHUB_PROFILE at your profile.yaml to run the resume-based tests;
    with only profile.example.yaml (no resume PDF, e.g. in CI) they are skipped."""
    p = core.load_profile()
    if not Path(p["applicant"]["resume_path"]).exists():
        pytest.skip("resume PDF not available (set JOBHUB_PROFILE to a profile with a real resume_path)")
    return p


def _find_chrome() -> str:
    root = Path(__file__).resolve().parent.parent
    cands = [os.environ.get("JOBHUB_CHROME", "")]
    cands += [str(p) for p in (root / ".browsers").glob("chromium-*/chrome-linux*/chrome")]
    pb_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    # Fall back to host-level caches only when PLAYWRIGHT_BROWSERS_PATH wasn't overridden to a custom dir.
    if not pb_path or Path(pb_path) == root / ".browsers":
        cands += [str(p) for p in (Path.home() / "Personal/job-hub/.browsers").glob("chromium-*/chrome-linux*/chrome")]
        cands += [str(p) for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright").glob("chromium-*/chrome-win*/chrome.exe")]
    return next((c for c in cands if c and Path(c).exists()), "")


def launch_chromium():
    """Yield a headless Chromium browser for tests; under CI, fail instead of skipping on launch error."""
    exe = _find_chrome()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=True, executable_path=exe) if exe else p.chromium.launch(headless=True)
        except Exception as e:  # noqa: BLE001 - no browser installed on this machine
            msg = f"no Chromium available ({type(e).__name__}); run `playwright install chromium` or set JOBHUB_CHROME"
            if os.environ.get("CI", "").lower() in ("1", "true", "yes"):
                pytest.fail(msg)
            pytest.skip(msg)
        try:
            yield b
        finally:
            b.close()
