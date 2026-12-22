"""Verify Naukri discovery and resume sync run headed when DISPLAY is set (Akamai blocks headless Chromium with 403)."""
from pathlib import Path

HUB = Path(__file__).resolve().parents[1] / "hub"


def test_naukri_discover_uses_display_instead_of_hardcoded_headless():
    src = (HUB / "naukri_discover.py").read_text(encoding="utf-8")
    assert "headless=True" not in src
    assert 'headless=not bool(os.environ.get("DISPLAY"))' in src


def test_naukri_resume_uses_display_instead_of_hardcoded_headless():
    src = (HUB / "naukri_resume.py").read_text(encoding="utf-8")
    assert "headless=True" not in src
    assert 'headless=not bool(os.environ.get("DISPLAY"))' in src
