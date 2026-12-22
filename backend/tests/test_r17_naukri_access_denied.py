"""R17: Naukri's HTTP 403 'Access Denied' is reported in plain words and is never an automatic retry."""
from unittest.mock import MagicMock

import core
import pytest


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    import career_apply_browser as browser
    monkeypatch.setattr(browser, "ROOT", tmp_path)
    monkeypatch.setattr(browser, "_blocked", lambda *a: False)


def _page(status):
    page = MagicMock()
    page.goto.return_value = MagicMock(status=status)
    return page


def test_naukri_403_explains_that_naukri_blocks_the_servers_browser():
    import career_apply_browser as browser
    res = {"submission_attempted": False, "submission_confirmed": False}
    page = _page(403)
    assert browser._navigate_initial(
        page, "https://www.naukri.com/job-listings-devops-engineer-acme-bengaluru-081226048920", res) is False
    assert res["status"] == "error" and res["reason_code"] == "access_denied"
    assert "Naukri" in res["reason"] and "apply yourself" in res["reason"].lower()
    assert "nothing was sent" in res["reason"].lower()
    assert page.goto.call_count == 1  # a refusal is not retried


def test_other_sites_keep_the_generic_403_wording():
    import career_apply_browser as browser
    res = {"submission_attempted": False, "submission_confirmed": False}
    assert browser._navigate_initial(_page(403), "https://jobs.example.test/apply/1", res) is False
    assert res["reason_code"] == "access_denied"
    assert res["reason"] == "Posting returned HTTP 403; no application action was taken"


def test_naukri_404_is_still_a_closed_posting():
    import career_apply_browser as browser
    res = {"submission_attempted": False, "submission_confirmed": False}
    assert browser._navigate_initial(_page(404), "https://www.naukri.com/job-listings-gone-1", res) is False
    assert res["status"] == "closed"
